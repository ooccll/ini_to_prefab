import copy
import json
import os
import plistlib
import subprocess
import uuid
from pathlib import Path

import pytest

from ini_to_prefab.creator_atlas import (
    IdentityStore, asset_meta, folder_meta, game_frames, game_json_text, merge_metas,
    meta_text, parse_numbers, plist_text, validate_geometry, write_meta,
)
from ini_to_prefab.publication import Publication


def packed_frame(*, frame='{{2,3},{8,6}}', source='{12,10}', offset='{-1,2}', rotated=False):
    return {'frames': {'Panel_0000.tga': {'frame': frame, 'sourceSize': source,
            'offset': offset, 'rotated': rotated}}, 'metadata': {'size': '{32,16}',
            'textureFileName': 'Panel.png', 'realTextureFileName': 'Panel.png'}}


def test_meta_defaults_match_creator_and_preserve_supported_settings():
    texture = {'uuid': 'texture', 'filterMode': 'nearest', 'customField': 'remove',
               'platformSettings': {'wechatgame': {'format': 1}}}
    old_frame = {'uuid': 'frame', 'trimType': 'custom', 'trimThreshold': 4, 'spriteType': 'normal',
                 'borderLeft': 2, 'borderRight': 3, 'borderTop': 1, 'borderBottom': 2,
                 'customField': 'remove', 'offsetX': 40}
    atlas = {'uuid': 'atlas', 'importer': 'sprite-atlas', 'customField': 'remove',
             'subMetas': {'Panel_0000.tga': old_frame, 'removed': {'uuid': 'gone'}}}
    original = copy.deepcopy((texture, atlas))
    png, sheet = merge_metas(packed_frame(), 32, 16, texture, atlas)
    assert (texture, atlas) == original
    assert png['uuid'] == 'texture' and png['filterMode'] == 'nearest'
    assert png['platformSettings'] == {'minigame': {'format': 1}}
    assert png['type'] == 'raw' and png['ver'] == '2.3.7' and png['subMetas'] == {}
    assert png['wrapMode'] == 'clamp' and png['premultiplyAlpha'] is False
    assert png['genMipmaps'] is False and png['packable'] is True
    assert sheet['uuid'] == 'atlas' and sheet['importer'] == 'sprite-atlas'
    assert sheet['rawTextureUuid'] == png['uuid'] and sheet['size'] == {'width': 32, 'height': 16}
    assert set(sheet['subMetas']) == {'Panel_0000.tga'}
    sub = sheet['subMetas']['Panel_0000.tga']
    assert sub['uuid'] == 'frame' and sub['trimType'] == 'custom' and sub['trimThreshold'] == 4
    assert sub['offsetX'] == -1 and sub['offsetY'] == 2
    assert sub['borderLeft'] == 2 and sub['borderRight'] == 3
    assert all('customField' not in item for item in (png, sheet, sub))
    assert game_frames(sheet)[0]['centerRect'] == {'x': 2, 'y': 1, 'w': 3, 'h': 3}


def test_new_resources_and_new_frames_have_independent_uuid_v4():
    first = merge_metas(packed_frame(), 32, 16, {}, {})
    second = merge_metas(packed_frame(), 32, 16, {}, {})
    identities = [item['uuid'] for pair in (first, second) for item in pair]
    identities.extend(pair[1]['subMetas']['Panel_0000.tga']['uuid'] for pair in (first, second))
    assert len(set(identities)) == len(identities)
    assert all(uuid.UUID(value).version == 4 for value in identities)
    assert first[1]['importer'] == 'asset'
    assert merge_metas(packed_frame(), 32, 16, {}, {'oldField': 1})[1]['importer'] == 'sprite-atlas'


def test_meta_text_has_creator_order_numbers_and_exact_ending(tmp_path):
    meta = {'subMetas': {}, 'width': 32.0, 'uuid': 'texture', 'importer': 'texture',
            'ver': '2.3.7', 'platformSettings': {}, 'height': 16.0, 'type': 'raw'}
    expected = ('{\n  "ver": "2.3.7",\n  "uuid": "texture",\n  "importer": "texture",\n'
                '  "type": "raw",\n  "width": 32,\n  "height": 16,\n'
                '  "platformSettings": {},\n  "subMetas": {}\n}')
    assert meta_text(meta) == expected
    target = tmp_path / '中文' / 'Panel.png.meta'
    write_meta(target, meta)
    assert target.read_bytes() == expected.encode('utf-8')


def test_plist_serialization_matches_reference_xml_and_roundtrips():
    document = {'frames': {'a&b\'"<>': {'rotated': False, 'size': '{1,2}'}},
                 'metadata': {'format': 2}, 'array': [True, 3.5]}
    text = plist_text(document)
    assert '<key>a&amp;b&apos;&quot;&lt;&gt;</key><dict>\n' in text
    assert '<key>rotated</key><false/>\n' in text
    assert '<key>format</key><integer>2</integer>\n' in text
    assert text.endswith('</dict>\n</plist>\n') and '\t' not in text
    assert plistlib.loads(text.encode()) == document


@pytest.mark.parametrize('value,count', [('{-0.5,1}', 2), ('{1e2,3}', 2), ('{1,2,3}', 2),
                                         (None, 2), ('{2147483648,0}', 2)])
def test_plist_coordinates_never_silently_truncate(value, count):
    with pytest.raises(ValueError, match='PLIST'):
        parse_numbers(value, count)


def test_rotated_geometry_checks_actual_packed_footprint():
    # Rotated 8x6 frame occupies 6x8 pixels in the atlas.
    validate_geometry(packed_frame(frame='{{26,8},{8,6}}', rotated=True), 32, 16)
    with pytest.raises(ValueError, match='geometry'):
        validate_geometry(packed_frame(frame='{{27,8},{8,6}}', rotated=True), 32, 16)
    with pytest.raises(ValueError, match='geometry'):
        validate_geometry(packed_frame(frame='{{26,9},{8,6}}', rotated=True), 32, 16)


@pytest.mark.parametrize('change', [
    {'frame': '{{-1,0},{8,6}}'}, {'frame': '{{0,0},{0,6}}'},
    {'source': '{7,10}'}, {'offset': '{0.5,2}'},
])
def test_invalid_frame_geometry_is_rejected(change):
    with pytest.raises(ValueError):
        validate_geometry(packed_frame(**change), 32, 16)
    with pytest.raises(ValueError, match='dimensions'):
        validate_geometry(packed_frame(), 64, 16)


def test_game_json_preserves_plugin_optional_fields_and_javascript_key_order():
    base = {'trimX': 0, 'trimY': 1, 'width': 8, 'height': 6, 'offsetX': -0.5,
            'offsetY': 1, 'rotated': False, 'rawWidth': 12, 'rawHeight': 10,
            'borderLeft': 0, 'borderRight': 0, 'borderTop': 0, 'borderBottom': 0}
    meta = {'subMetas': {'ordinary': dict(base, texture_path='UIAtlas\\中文图集.png'),
                         '10': dict(base, borderRgith=0), '2': {}, '01': dict(base, texture_path=None)}}
    frames = game_frames(meta)
    assert [frame['name'] for frame in frames] == ['2', '10', 'ordinary', '01']
    assert frames[0]['rect'] == {} and frames[0]['centerRect'] == {'w': None, 'h': None}
    assert 'centerRect' not in frames[1]
    assert frames[2]['offset']['x'] == -0.5 and frames[3]['texturePath'] is None
    text = game_json_text(frames)
    assert '\n\t{' in text and not text.endswith('\n')
    assert 'UIAtlas/中文图集.png' in text


def test_game_json_matches_reference_number_notation_and_existing_indentation(tmp_path):
    values = [{'small': 1e-6, 'tiny': 1e-7, 'large': 1e20, 'huge': 1e21,
                'integer': 2.0, 'zero': -0.0, 'name': '1e-06'}]
    text = game_json_text(values)
    assert '"small": 0.000001' in text and '"tiny": 1e-7' in text
    assert '"large": 100000000000000000000' in text and '"huge": 1e+21' in text
    assert '"integer": 2' in text and '"zero": 0' in text and '"name": "1e-06"' in text
    previous = tmp_path / 'old.json'
    previous.write_text('[\n    {}\n]', encoding='utf-8')
    assert game_json_text(values, previous).startswith('[\n    {')


def test_asset_and_folder_metas_keep_valid_ids_and_creator_fields_only():
    for kind, version, importer in [('json', '1.0.2', 'json'), ('ktx', '1.0.3', 'asset')]:
        meta = asset_meta({'uuid': 'old', 'custom': True}, kind)
        assert meta == {'uuid': 'old', 'ver': version, 'importer': importer, 'subMetas': {}}
    folder = folder_meta({'uuid': 'folder', 'isBundle': True, 'bundleName': 'ui', 'custom': 1})
    assert folder['uuid'] == 'folder' and folder['isBundle'] is True and folder['bundleName'] == 'ui'
    assert folder['priority'] == 1 and folder['ver'] == '1.1.3' and folder['importer'] == 'folder'
    assert 'custom' not in folder
    assert all(folder[key] == {} for key in ('compressionType', 'optimizeHotUpdate',
                                            'inlineSpriteFrames', 'isRemoteBundle', 'subMetas'))
    with pytest.raises(ValueError):
        folder_meta({'uuid': 'old', 'compressionType': []})


def test_identity_store_reads_existing_metadata_without_publishing_early(tmp_path):
    project = tmp_path / 'project'
    asset = project / 'assets' / 'UIAtlas2' / 'Panel.png'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'image')
    write_meta(Path(str(asset) + '.meta'), {'uuid': 'existing', 'filterMode': 'nearest'})
    store = IdentityStore(tmp_path / 'state', project)
    first = store.read(asset)
    first['uuid'] = 'caller mutation'
    assert store.read(asset)['uuid'] == 'existing' and not store.path.exists()
    staged = store.stage(tmp_path / 'work')
    assert staged.is_file() and not store.path.exists()


def test_missing_metadata_recovers_creator_top_identity_and_not_raw_texture_reference(tmp_path):
    project = tmp_path / 'project'
    asset = project / 'assets' / 'UIAtlas2' / 'Panel.png'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'image')
    database = project / 'library' / 'uuid-to-mtime.json'
    write_meta(database, {'database-id': {'relativePath': 'UIAtlas2/Panel.png', 'meta': 100}})
    store = IdentityStore(tmp_path / 'state', project)
    assert store.read(asset) == {'uuid': 'database-id'}
    assert store.read(asset) == {'uuid': 'database-id'}
    cold_asset = asset.with_name('Cold.png')
    cold_asset.write_bytes(b'image')
    write_meta(Path(str(cold_asset) + '.meta'), {'rawTextureUuid': 'must-not-recover'})
    cold = store.read(cold_asset)
    assert cold['uuid'] != 'must-not-recover' and uuid.UUID(cold['uuid']).version == 4


def test_invalid_metadata_backup_reset_and_numeric_uuid_rejection(tmp_path):
    store = IdentityStore(tmp_path / 'state', tmp_path / 'project')
    asset = tmp_path / 'project' / 'assets' / 'Panel.plist'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'plist')
    meta_path = Path(str(asset) + '.meta')
    meta_path.write_bytes(b'{broken json')
    recreated = store.read(asset)
    assert set(recreated) == {'uuid'}
    assert list((tmp_path / 'state' / 'atlas-meta-backup').glob('*.meta'))[0].read_bytes() == b'{broken json'
    other = asset.with_name('Other.plist')
    other.write_bytes(b'plist')
    write_meta(Path(str(other) + '.meta'), {'subMetas': {'old': {'uuid': 'frame'}}})
    assert store.read(other)['importer'] == 'sprite-atlas'
    invalid = asset.with_name('Numeric.png')
    write_meta(Path(str(invalid) + '.meta'), {'uuid': 42})
    with pytest.raises(ValueError, match='UUID'):
        store.read(invalid)


def test_corrupt_metadata_recovers_creator_uuid_through_linked_atlas_root(tmp_path):
    project = tmp_path / 'project_hd'
    assets = project / 'assets'
    assets.mkdir(parents=True)
    physical = tmp_path / 'JX3Native/ui/UIAtlas'
    physical.mkdir(parents=True)
    alias = assets / 'UIAtlas'
    if os.name == 'nt':
        subprocess.run(['cmd', '/c', 'mklink', '/J', str(alias), str(physical)],
                       check=True, capture_output=True)
    else:
        alias.symlink_to(physical, target_is_directory=True)
    asset = physical / 'Panel.png'
    asset.write_bytes(b'image')
    broken_meta = Path(str(asset) + '.meta')
    broken_meta.write_bytes(b'{broken json')
    write_meta(project / 'library/uuid-to-mtime.json', {
        'creator-uuid': {'relativePath': r'UIAtlas\Panel.png', 'meta': 100},
    })
    store = IdentityStore(tmp_path / 'state', project)
    assert store.read(asset) == {'uuid': 'creator-uuid'}
    assert store.read(alias / 'Panel.png') == {'uuid': 'creator-uuid'}
    assert broken_meta.read_bytes() == b'{broken json'
    backups = (tmp_path / 'state/atlas-meta-backup').glob('*.meta')
    assert [backup.read_bytes() for backup in backups] == [b'{broken json']


def test_identity_database_commits_and_rolls_back_with_resources(tmp_path):
    project = tmp_path / 'project'
    asset = project / 'assets' / 'Panel.png'
    asset.parent.mkdir(parents=True)
    asset.write_bytes(b'image')
    store = IdentityStore(tmp_path / 'state', project)
    identifier = store.read(asset)['uuid']
    work = tmp_path / 'work'
    publication = Publication(work, tmp_path / 'journals', [project / 'assets'])
    store.stage(work, publication)
    assert not store.path.exists()
    publication.commit(lambda: None)
    assert IdentityStore(tmp_path / 'state', project).read(asset)['uuid'] == identifier
    store.remember(asset, {'uuid': 'next-id'})
    second_work = tmp_path / 'second'
    second = Publication(second_work, tmp_path / 'journals', [project / 'assets'])
    store.stage(second_work, second)
    before = store.path.read_bytes()
    with pytest.raises(RuntimeError, match='injected'):
        second.commit(lambda: (_ for _ in ()).throw(RuntimeError('injected')))
    assert store.path.read_bytes() == before


def test_recreated_missing_resource_does_not_reuse_stale_identity(tmp_path):
    project = tmp_path / 'project'
    asset = project / 'assets' / 'Panel.png'
    store = IdentityStore(tmp_path / 'state', project)
    store.records = store.pending = {str(asset.resolve()).replace('/', '\\').casefold(): {'uuid': 'deleted-id'}}
    assert store.read(asset)['uuid'] != 'deleted-id'
