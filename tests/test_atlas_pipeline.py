"""Integration of cached preparation, source cuts, META and the real game index."""
import shutil
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from ini_to_prefab import resource_identity, toolkit, visual
from ini_to_prefab.asset_identity import verify_project_identities, verify_published_identities
from ini_to_prefab.atlas import SUFFIXES, asset_file, check_texture_links, publish_atlas
from ini_to_prefab.publication import Publication
from ini_to_prefab.resource_identity import atlas_cache_record, cache_file
from ini_to_prefab.toolkit import read_json, sha256, write_json
from test_atlas import make_source


@pytest.fixture
def live_atlas(tmp_path, monkeypatch):
    real_index = Path('G:/HD/sword3-products/tools/CocosCreator/project/Tools/SpriteNameToFile/SpriteNameToFile.exe')
    if not real_index.is_file():
        pytest.skip('The installed game index executable is required')
    client = tmp_path/'中文工程/client'
    project = tmp_path/'中文工程/tools/CocosCreator/project'
    mui = client/'mui'
    tools = project/'Tools/SpriteNameToFile'
    tools.mkdir(parents=True)
    shutil.copy2(real_index, tools/'SpriteNameToFile.exe')
    for name in ('UIAtlas', 'UIAtlas2', 'Resource', 'Lua/Tab'):
        (mui/name).mkdir(parents=True)
    (tools/'SpriteNameToFile.ini').write_text(
        '../../../../../client/mui/Lua/Tab\n../../../../../client/mui/UIAtlas\n'
        '../../../../../client/mui/UIAtlas2\n../../../../../client/mui/Resource\n', encoding='utf-8')
    assets = project/'assets'
    assets.mkdir()
    subprocess.run(['cmd', '/c', 'mklink', '/J', str(assets/'UIAtlas2'), str(mui/'UIAtlas2')],
                   check=True, capture_output=True)
    raw = 'ui/Image/Common/Test.UITex'
    source = client/raw
    source.parent.mkdir(parents=True)
    seed, packed, texture, meta, ktx = make_source(tmp_path)
    shutil.copy2(asset_file(seed, '.png'), source)
    destination = mui/'UIAtlas2/legacy/v1'
    base = destination/'Common/Test'
    publish_atlas(source, packed, texture, meta, base, client, prepared_ktx=ktx, work_root=tmp_path/'seed-work')
    cuts = project/'UIAtlas2/legacy/v1/Common/Test'
    cuts.mkdir(parents=True)
    shutil.copy2(source, cuts/'frame_0000.png')
    fingerprint = {'packing': 'fixture', 'source': sha256(source)}
    state = tmp_path/'tool/state/atlases'
    cache = cache_file(state, base)
    record = atlas_cache_record(base, fingerprint)
    record['sourceFrames'] = {'frame_0000.png': sha256(cuts/'frame_0000.png')}
    write_json(cache, record)
    # Existing unrelated resources must survive the global index refresh.
    write_json(mui/'Resource/Other.json', [{'name': 'unrelated-frame'}])
    monkeypatch.setattr(resource_identity, 'packing_fingerprint', lambda _: {'packing': 'fixture'})
    monkeypatch.setattr(toolkit, 'read_ini', lambda _: {})
    from atlas_backend_fixture import fake_backend
    fake_backend(monkeypatch, source, base, packed)
    audit = {'sections': {'Image': {'._WndType': 'Image', 'Image': raw, 'Frame': '0'}},
             'visual': {'nodes': {'Image': {'resource': {'selectedFrame': 0, 'frameKnown': True}}}}}
    data = dict(client=client, project=project, assets=assets, base=base, cuts=cuts,
                destination=destination, state=state, cache=cache, audit=audit, root=tmp_path)
    yield data
    (assets/'UIAtlas2').rmdir()


def prepare(data, name):
    work = data['root']/name
    work.mkdir()
    publication = Publication(work, data['root']/'journals', [data['destination'], data['assets']/'Prefab'])
    manifest = visual.prepare_visual_assets([data['audit']], data['client'], data['destination'],
        work/'project/assets', work_root=work, atlas_destination=data['destination'],
        state_root=data['state'], publication=publication, atlas_asset_subdir='UIAtlas2/legacy/v1',
        project_root=data['project'])
    for record in manifest['images'].values():
        for suffix in SUFFIXES:
            publication.add(asset_file(Path(record['target']), suffix), asset_file(data['base'], suffix))
    prefab = work/'panel.prefab'
    prefab.write_bytes(b'validated-prefab')
    publication.add(prefab, data['assets']/'Prefab/Panel.prefab')
    identities = verify_project_identities(publication.files, data['assets'])
    return publication, manifest, identities


def snapshot(data):
    paths = list(data['client'].rglob('*')) + list((data['project']/'UIAtlas2').rglob('*')) + list(data['state'].parent.rglob('*'))
    return {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths if p.is_file()}


def test_complete_cached_publish_and_repeat_preserve_every_resource(live_atlas):
    data = live_atlas
    # This repair must pass whole-project identity verification before publishing.
    asset_file(data['base'], '.ktx.meta').write_text('{broken meta', encoding='utf-8')
    pub, manifest, identities = prepare(data, 'first')
    assert manifest['cacheSummary'] == {'packedReused': 1, 'metadataRefreshed': 1, 'rebuilt': 0}
    pub.commit(lambda: verify_published_identities(identities))
    check_texture_links(data['base'])
    for folder in ('legacy', 'legacy/v1', 'legacy/v1/Common'):
        assert read_json(Path(str(data['client']/'mui/UIAtlas2'/folder) + '.meta'))['importer'] == 'folder'
    assert not Path(str(data['client']/'mui/UIAtlas2') + '.meta').exists()
    assert (data['cuts']/'frame_0000.png').is_file()
    index = Path(manifest['gameIndex']['target']).read_text(encoding='utf-8')
    assert 'legacy_0000.tga' in index and 'unrelated-frame' in index
    assert 'UIAtlas2/legacy/v1/Common/Test.' in index
    assert list((data['state'].parent/'atlas-identities').glob('*.json'))
    before = snapshot(data)
    pub, manifest, identities = prepare(data, 'second')
    assert manifest['cacheSummary'] == {'packedReused': 1, 'metadataRefreshed': 0, 'rebuilt': 0}
    pub.commit(lambda: verify_published_identities(identities))
    assert snapshot(data) == before


def test_index_phase_failure_rolls_back_cuts_folders_cache_and_identity(live_atlas):
    data = live_atlas
    cut = data['cuts']/'frame_0000.png'
    cut.unlink()  # Missing cuts are reconstructed without recompressing the atlas.
    before = snapshot(data)
    pub, _, _ = prepare(data, 'failed')
    def fail():
        assert cut.is_file()
        raise RuntimeError('injected index failure')
    for target in pub.generated:
        pub.generated[target] = fail
    with pytest.raises(RuntimeError, match='injected index'):
        pub.commit(lambda: None)
    assert snapshot(data) == before
    assert not (data['assets']/'Prefab/Panel.prefab').exists()
    assert read_json(pub.journal)['status'] == 'rolled_back'


def test_source_cut_change_during_copy_is_rejected(live_atlas, monkeypatch):
    data = live_atlas
    cut = data['cuts']/'frame_0000.png'
    original = shutil.copy2
    def race(source, target, *args, **kwargs):
        if Path(source) == cut:
            Image.new('RGBA', (12, 12), (0, 0, 255, 255)).save(cut)
        return original(source, target, *args, **kwargs)
    monkeypatch.setattr(shutil, 'copy2', race)
    with pytest.raises(RuntimeError, match='source cut changed'):
        prepare(data, 'race')
    assert not (data['assets']/'Prefab/Panel.prefab').exists()


def test_creator_folder_identity_created_during_preparation_is_not_overwritten(live_atlas, monkeypatch):
    from ini_to_prefab.creator_atlas import IdentityStore
    data = live_atlas
    folder = data['client']/'mui/UIAtlas2/legacy'
    meta = Path(str(folder) + '.meta')
    original = IdentityStore.read
    def race(store, asset):
        value = original(store, asset)
        if Path(asset) == folder:
            write_json(meta, {'uuid': 'external-creator-identity', 'importer': 'folder'})
        return value
    monkeypatch.setattr(IdentityStore, 'read', race)
    pub, _, _ = prepare(data, 'folder-race')
    with pytest.raises(RuntimeError, match='Target changed during conversion'):
        pub.commit(lambda: None)
    assert read_json(meta)['uuid'] == 'external-creator-identity'
    assert not (data['assets']/'Prefab/Panel.prefab').exists()
