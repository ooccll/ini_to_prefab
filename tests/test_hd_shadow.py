from PIL import Image
import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.hd_shadow import BLACK_TEXTURE, prepare_shadow_fill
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


def _prepare(tmp_path, rgba=(0, 0, 0, 255)):
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    uuid = _black_asset(project / 'assets', rgba)
    visual = {'inputs': []}
    prepare_shadow_fill(HdCreator(project, visual, None), visual, [_sections()])
    return visual, uuid


def _build(visual, **fields):
    report = {'warnings': []}
    sections = _sections(**fields)
    builder = PrefabBuilder('Panel', sections, report, None, colors={'yellow2': (255, 255, 0)}, visual_assets=visual)
    objects = builder.build()
    node = objects[builder.node_ids['Shadow_Fill']]
    components = [objects[ref['__id__']] for ref in node['_components']]
    return builder, node, components, report


@pytest.mark.parametrize('fields, opacity', [({}, 128), ({'Alpha': '70', 'LockShowAndHide': '1'}, 70)])
def test_initial_black_shadow_uses_existing_sprite(tmp_path, fields, opacity):
    visual, uuid = _prepare(tmp_path)
    assert len(visual['inputs']) == 2
    builder, node, components, report = _build(visual, **fields)
    sprite, = [item for item in components if item['__type__'] == 'cc.Sprite']
    assert sprite['_spriteFrame'] == {'__uuid__': uuid}
    assert sprite['_sizeMode'] == 0
    assert (node['_contentSize']['width'], node['_contentSize']['height'], node['_opacity']) == (48, 80, opacity)
    assert node['_active'] == ('LockShowAndHide' not in fields)
    assert builder.visual_bindings['Shadow_Fill']['shadowFill']['asset'] == BLACK_TEXTURE.as_posix()
    assert {w['code'] for w in report['warnings']} == {'hd_shadow_runtime_partial'}


def test_rejects_nonopaque_fill_and_preserves_source_color(tmp_path):
    visual, _ = _prepare(tmp_path, (0, 0, 0, 128))
    assert 'shadowBlackFrame' not in visual
    _, _, components, report = _build(visual, Alpha='20', ShadowColor='black')
    assert all(item['__type__'] != 'cc.Sprite' for item in components)
    warning, = report['warnings']
    assert warning['code'] == 'hd_shadow_unmapped' and warning['source'] == {'Alpha': '20', 'ShadowColor': 'black'}


def test_black_texture_cannot_replace_known_nonblack_shadow(tmp_path):
    visual, _ = _prepare(tmp_path)
    _, _, components, report = _build(visual, ShadowColor='yellow2')
    assert all(item['__type__'] != 'cc.Sprite' for item in components)
    warning, = report['warnings']
    assert warning['code'] == 'hd_shadow_unmapped' and warning['rgb'] == [255, 255, 0]


def test_unknown_color_uses_legacy_black_and_records_source(tmp_path):
    visual, _ = _prepare(tmp_path)
    _, _, components, report = _build(visual, ShadowColor='Unknown')
    assert any(item['__type__'] == 'cc.Sprite' for item in components)
    warning = next(row for row in report['warnings'] if row['code'] == 'shadow_color_default_black')
    assert warning['source'] == {'ShadowColor': 'Unknown'}
