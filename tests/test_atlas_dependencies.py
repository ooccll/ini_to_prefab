"""Regression coverage for source dependencies and repaired atlas identities."""
import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest

from ini_to_prefab import atlas, resource_identity, toolkit, visual
from ini_to_prefab.asset_identity import verify_project_identities
from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links
from ini_to_prefab.toolkit import read_json, sha256, write_json
from test_atlas_cache import cached_atlas


def info_tool(monkeypatch, name):
    """Replace just the external MergeTga info process, retaining real file hashing."""
    calls = []
    monkeypatch.setattr(resource_identity, 'tool', lambda _: Path('MergeTgaCli-test.exe'))

    def run(command, **kwargs):
        assert command[:3] == ['MergeTgaCli-test.exe', '--json', 'info']
        assert kwargs['check'] is True
        calls.append(Path(command[3]))
        return subprocess.CompletedProcess(command, 0,
            stdout=json.dumps({'tga_filename': name[0]}).encode('utf-8'), stderr=b'')

    monkeypatch.setattr(resource_identity.subprocess, 'run', run)
    return calls


def test_uitex_fingerprint_tracks_header_named_tga_and_reuses_header_lookup(tmp_path, monkeypatch):
    source = tmp_path / 'Panel.UITex'
    source.write_bytes(b'header referring to shared-pixels.tga')
    actual = tmp_path / 'shared-pixels.tga'
    actual.write_bytes(b'actual pixels')
    unrelated = source.with_suffix('.Tga')
    unrelated.write_bytes(b'not the header dependency')
    name = ['shared-pixels.tga']
    calls = info_tool(monkeypatch, name)
    cache = tmp_path / 'atlas-cache.json'

    first = resource_identity.source_fingerprint(source)
    assert first == {'source': sha256(source), 'sourceTextureName': actual.name,
                     'sourceFrameTable': str(source.with_suffix('.txt').resolve()), 'sourceFrameTableHash': None,
                     'sourceTextures': {str(actual.resolve()): sha256(actual)}}
    write_json(cache, {'fingerprint': first})
    assert resource_identity.source_fingerprint(source, cache) == first
    assert calls == [source]

    actual.write_bytes(b'updated pixels without changing UITex')
    changed = resource_identity.source_fingerprint(source, cache)
    assert changed['source'] == first['source']
    assert changed['sourceTextures'] != first['sourceTextures']
    assert changed['sourceTextures'] == {str(actual.resolve()): sha256(actual)}
    assert calls == [source], 'A pixel update must not repeat unchanged UITex header inspection'

    replacement = tmp_path / 'replacement.tga'
    replacement.write_bytes(actual.read_bytes())
    source.write_bytes(b'header now referring to replacement.tga')
    name[0] = replacement.name
    moved = resource_identity.source_fingerprint(source, cache)
    assert moved['sourceTextures'] == {str(replacement.resolve()): sha256(replacement)}
    assert moved['sourceTextureName'] == replacement.name and moved != changed
    assert calls == [source, source]


def test_uitex_missing_header_texture_falls_back_and_detects_new_dependency_path(tmp_path, monkeypatch):
    source = tmp_path / 'Panel.UITex'
    source.write_bytes(b'header with temporarily missing texture')
    fallback = source.with_suffix('.Tga')
    fallback.write_bytes(b'identical pixels')
    header_texture = tmp_path / 'real-texture.tga'
    calls = info_tool(monkeypatch, [header_texture.name])
    first = resource_identity.source_fingerprint(source)
    assert first['sourceTextureName'] == header_texture.name
    assert first['sourceTextures'] == {str(fallback.resolve()): sha256(fallback)}
    cache = tmp_path / 'cache.json'
    write_json(cache, {'fingerprint': first})

    # Even equal pixels need a new fingerprint when the real header dependency appears.
    header_texture.write_bytes(fallback.read_bytes())
    next_fingerprint = resource_identity.source_fingerprint(source, cache)
    assert next_fingerprint['source'] == first['source']
    assert next_fingerprint['sourceTextures'] == {str(header_texture.resolve()): sha256(header_texture)}
    assert next_fingerprint != first and calls == [source]
    header_texture.unlink()
    fallback.unlink()
    with pytest.raises(resource_identity.MissingAtlasTexture, match='source texture') as missing:
        resource_identity.source_fingerprint(source, cache)
    assert missing.value.texture_paths[0] == header_texture
    assert fallback in missing.value.texture_paths
    assert missing.value.source_hash == sha256(source)


def test_valid_candidate_can_replace_broken_meta_without_bypassing_uuid_conflicts(tmp_path):
    assets = tmp_path / 'project' / 'assets'
    assets.mkdir(parents=True)
    target = (assets / 'Panel.json.meta').resolve()
    target.write_bytes(b'{invalid old json')
    candidate = tmp_path / 'candidate.json.meta'
    identifier = str(uuid.uuid4())
    write_json(candidate, {'ver': '1.0.2', 'importer': 'json', 'uuid': identifier, 'subMetas': {}})
    outputs = {target: candidate}

    assert verify_project_identities(outputs, assets) == [
        {'uuid': identifier, 'meta': str(target), 'key': '$'}]
    assert target.read_bytes() == b'{invalid old json', 'Validation must not publish its candidate'
    conflicting = assets / 'Unrelated.png.meta'
    write_json(conflicting, {'uuid': str(uuid.uuid4()), 'subMetas': {'Other': {'uuid': identifier}}})
    with pytest.raises(ValueError, match='Creator UUID conflict'):
        verify_project_identities(outputs, assets)
    assert target.read_bytes() == b'{invalid old json'


def test_standalone_visual_preparation_removes_legacy_slice_aliases(
        cached_atlas, tmp_path, monkeypatch):
    client, raw, source, atlas_root, base, state, cache, fingerprint = cached_atlas
    old_meta = read_json(asset_file(base, '.plist.meta'))
    alias = 'legacy_0000__slice10.png'
    prior_id = str(uuid.uuid4())
    old_meta['subMetas'][alias].update(uuid=prior_id, trimType='custom', trimThreshold=7,
                                      spriteType='normal', subMetas={})
    write_json(asset_file(base, '.plist.meta'), old_meta)
    before = {suffix: asset_file(base, suffix).read_bytes() for suffix in SUFFIXES}
    monkeypatch.setattr(toolkit, 'read_ini', lambda path: {})
    monkeypatch.setattr(atlas, 'encoder_for', lambda _: Path('fake-astc.exe'))
    encodes = []

    def encode(command, **kwargs):
        assert command == ['fake-astc.exe', '-cl', 'input.png', 'output.ktx', '6x6', '-exhaustive']
        encodes.append(command)
        shutil.copy2(tmp_path / 'input.ktx', Path(kwargs['cwd']) / 'output.ktx')
        return subprocess.CompletedProcess(command, 0, stdout=b'', stderr=b'')

    monkeypatch.setattr(atlas.subprocess, 'run', encode)
    sections, nodes = {}, {}
    for label, image_type in [('ExistingSlice', 10), ('NewSlice', 11)]:
        sections[label] = {'._WndType': 'Image', 'Image': raw, 'Frame': '0', 'ImageType': str(image_type)}
        nodes[label] = {'resource': {'imageType': image_type, 'selectedFrame': 0, 'frameKnown': True}}
    manifest = visual.prepare_visual_assets([{'sections': sections, 'visual': {'nodes': nodes}}],
        client, atlas_root, tmp_path / 'standalone' / 'project' / 'assets',
        state_root=state, work_root=tmp_path / 'work', project_root=tmp_path / 'creator-project')
    assert not manifest['unknowns'] and len(encodes) == 1
    dest = Path(manifest['atlasAssetRoot']) / 'Common' / 'Test'
    prepared = check_texture_links(dest)
    assert set(prepared['subMetas']) == {'legacy_0000.png'}
    assert prepared['subMetas']['legacy_0000.png']['uuid'] == old_meta['subMetas']['legacy_0000.png']['uuid']
    assert {suffix: asset_file(base, suffix).read_bytes() for suffix in SUFFIXES} == before
