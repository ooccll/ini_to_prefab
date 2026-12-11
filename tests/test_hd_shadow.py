import plistlib

from PIL import Image
import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.creator_atlas import game_frames, merge_metas
from ini_to_prefab.hd_shadow import BLACK_TEXTURE, WHITE_ATLAS, WHITE_FRAME, prepare_shadow_fill
from ini_to_prefab.single_image import image_meta
from ini_to_prefab.target_creator import HdCreator
from ini_to_prefab.toolkit import write_json


def _sections(**fields):
    return {
        'Panel': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '200'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Panel', 'Width': '200', 'Height': '200'},
        'Shadow_Fill': {'._WndType': 'Shadow', '._Parent': 'Handle', 'Width': '48', 'Height': '80', **fields},
    }


def _black_asset(root, rgba):
    texture = root / BLACK_TEXTURE
    texture.parent.mkdir(parents=True)
    Image.new('RGBA', (2, 2), rgba).save(texture)
    meta = texture.with_suffix('.png.meta')
    data = image_meta(texture.with_suffix(''), 2, 2, {})
    write_json(meta, data)
    return data['subMetas'][texture.stem]['uuid']


def _white_asset(root, rgba=(255, 255, 255, 255), *, rotated=False):
    base = root / WHITE_ATLAS
    base.parent.mkdir(parents=True)
    png = Image.new('RGBA', (4, 4))
    png.paste(rgba, (1, 1, 4, 3) if rotated else (1, 1, 3, 4))
    png.save(base.with_suffix('.png'))
    packed = {'metadata': {'size': '{4,4}', 'textureFileName': base.name + '.png'}, 'frames': {
        WHITE_FRAME: {'frame': '{{1,1},{2,3}}', 'sourceSize': '{2,3}', 'offset': '{0,0}', 'rotated': rotated}}}
    base.with_suffix('.plist').write_bytes(plistlib.dumps(packed))
    texture, atlas = merge_metas(packed, 4, 4, {}, {})
    write_json(base.with_suffix('.png.meta'), texture)
    write_json(base.with_suffix('.plist.meta'), atlas)
    write_json(base.with_suffix('.json'), game_frames(atlas))
    return atlas['subMetas'][WHITE_FRAME]['uuid']


def _prepare(project, **manifest):
    visual = {'inputs': [], **manifest}
    prepare_shadow_fill(HdCreator(project, visual, None), visual, [_sections()])
    return visual


def _build(visual, **fields):
    report = {'warnings': []}
    sections = _sections(**fields)
    builder = PrefabBuilder('Panel', sections, report, None, colors={'yellow2': (255, 255, 0)}, visual_assets=visual)
    objects = builder.build()
    node = objects[builder.node_ids['Shadow_Fill']]
    components = [objects[ref['__id__']] for ref in node['_components']]
    return builder, node, components, report


@pytest.mark.parametrize('fields, rgb, opacity', [
    ({}, (0, 0, 0), 128),
    ({'ShadowColor': 'black', 'Alpha': '70'}, (0, 0, 0), 70),
    ({'ShadowColor': 'YeLLoW2', 'Alpha': '255', 'LockShowAndHide': '1'}, (255, 255, 0), 255),
    ({'ShadowColor': 'yellow2', 'Alpha': '0'}, (255, 255, 0), 0),
])
def test_shadow_uses_sliced_white_frame_with_node_tint(tmp_path, fields, rgb, opacity):
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    _black_asset(project / 'assets', (0, 0, 0, 255))
    uuid = _white_asset(project / 'assets')
    visual = _prepare(project)
    builder, node, components, report = _build(visual, **fields)
    sprite, = [item for item in components if item['__type__'] == 'cc.Sprite']
    assert sprite['_spriteFrame'] == {'__uuid__': uuid}
    assert (sprite['_type'], sprite['_sizeMode'], sprite['_atlas']) == (1, 0, None)
    assert tuple(node['_color'][key] for key in 'rgba') == (*rgb, opacity)
    assert (node['_contentSize']['width'], node['_contentSize']['height'], node['_opacity']) == (48, 80, opacity)
    assert node['_active'] == ('LockShowAndHide' not in fields)
    assert builder.visual_bindings['Shadow_Fill']['shadowFill']['asset'] == WHITE_ATLAS.as_posix() + '.plist@' + WHITE_FRAME
    assert {w['code'] for w in report['warnings']} == {'hd_shadow_runtime_partial'}


def test_white_frame_uses_staged_atlas_identity(tmp_path):
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    _white_asset(project / 'assets')
    staged = tmp_path / 'stage/assets'
    uuid = _white_asset(staged, rotated=True)
    visual = _prepare(project, assetsRoot=str(staged))
    assert visual['shadowWhiteFrame']['uuid'] == uuid
    assert len(visual['inputs']) == 5
    assert all(str(staged) in row['path'] for row in visual['inputs'])


@pytest.mark.parametrize('rgba', [(255, 255, 254, 255), (255, 255, 255, 254)])
def test_nonwhite_or_translucent_staged_frame_is_rejected(tmp_path, rgba):
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    _white_asset(project / 'assets')
    staged = tmp_path / 'stage/assets'
    _white_asset(staged, rgba)
    visual = _prepare(project, assetsRoot=str(staged))
    assert 'shadowWhiteFrame' not in visual
    _, node, components, report = _build(visual, ShadowColor='yellow2')
    assert all(item['__type__'] != 'cc.Sprite' for item in components)
    assert tuple(node['_color'][key] for key in 'rgba') == (255, 255, 0, 128)
    assert report['warnings'][0]['code'] == 'hd_shadow_unmapped'


def test_rejects_nonopaque_fill_and_preserves_source_color(tmp_path):
    _black_asset(tmp_path / 'assets', (0, 0, 0, 128))
    visual = _prepare(tmp_path)
    assert 'shadowBlackFrame' not in visual
    _, _, components, report = _build(visual, Alpha='20', ShadowColor='black')
    assert all(item['__type__'] != 'cc.Sprite' for item in components)
    warning, = report['warnings']
    assert warning['code'] == 'hd_shadow_unmapped' and warning['source'] == {'Alpha': '20', 'ShadowColor': 'black'}


def test_black_texture_cannot_replace_known_nonblack_shadow(tmp_path):
    _black_asset(tmp_path / 'assets', (0, 0, 0, 255))
    visual = _prepare(tmp_path)
    _, _, components, report = _build(visual, ShadowColor='yellow2')
    assert all(item['__type__'] != 'cc.Sprite' for item in components)
    warning, = report['warnings']
    assert warning['code'] == 'hd_shadow_unmapped' and warning['rgb'] == [255, 255, 0]


def test_unknown_color_uses_legacy_black_and_records_source(tmp_path):
    _white_asset(tmp_path / 'assets')
    visual = _prepare(tmp_path)
    _, node, components, report = _build(visual, ShadowColor='Unknown')
    assert any(item['__type__'] == 'cc.Sprite' for item in components)
    assert tuple(node['_color'][key] for key in 'rgb') == (0, 0, 0)
    warning = next(row for row in report['warnings'] if row['code'] == 'shadow_color_default_black')
    assert warning['source'] == {'ShadowColor': 'Unknown'}


def test_black_only_project_keeps_legacy_fill_and_warns(tmp_path):
    uuid = _black_asset(tmp_path / 'assets', (0, 0, 0, 255))
    _, node, components, report = _build(_prepare(tmp_path), Alpha='70')
    sprite, = [item for item in components if item['__type__'] == 'cc.Sprite']
    assert sprite['_spriteFrame'] == {'__uuid__': uuid} and sprite['_type'] == 0
    assert tuple(node['_color'][key] for key in 'rgba') == (255, 255, 255, 70)
    assert any(w['code'] == 'hd_shadow_black_fallback' for w in report['warnings'])
