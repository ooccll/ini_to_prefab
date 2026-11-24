from collections import OrderedDict
import struct

import pytest

from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder
from ini_to_prefab.planning import EXISTING_COMPONENT_TYPES, symbolic_plan
from ini_to_prefab.target_creator import HdCreator


class Resolver(AtlasResolver):
    def is_empty_frame(self, image, frame):
        return frame == 2

    def resolve(self, image, frame, image_type=0):
        if frame == 0:
            return {'uuid': 'frame-zero', 'width': 36, 'height': 24}
        return None


def build(tmp_path, overrides=None, *, supported=True):
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '100'},
        'Glass': {'._WndType': 'Image', '._Parent': 'Root', 'Width': '100', 'Height': '50',
                  'Image': 'ui/Image/glass.tga', 'ImageType': '16', 'Blur': '0'},
    })
    sections['Glass'].update(overrides or {})
    report = {'warnings': [], 'errors': []}
    resolver = Resolver(ConversionOptions(tmp_path / 'Scene.ini', tmp_path, tmp_path), report)
    builder = PrefabBuilder('Root', sections, report, resolver,
                            visual_assets={'hdCapabilities': {'spriteBackgroundBlur': supported}})
    return builder, builder.build(), report


def components(node, objects):
    return [objects[ref['__id__']] for ref in node['_components']]


def write_atlas(tmp_path, diced):
    atlas = tmp_path / 'ui/Image/glass.UITex'
    atlas.parent.mkdir(parents=True)
    atlas.write_bytes(struct.pack('<4I', 0x24955, 0, 0, 1) + bytes(92) + struct.pack('<i', diced))
    return atlas


def test_ordinary_blur_uses_the_existing_extension_on_the_sprite_owner(tmp_path):
    builder, objects, report = build(tmp_path, {'Alpha': '180'})
    owner_id = builder.node_ids['Glass']
    sprite, extension = components(objects[owner_id], objects)
    assert (sprite['__type__'], sprite['_type'], sprite['_spriteFrame']) == (
        'cc.Sprite', 0, {'__uuid__': 'frame-zero'})
    assert extension['__type__'] == 'cc.SpriteExt'
    assert extension['node'] == {'__id__': owner_id}
    assert extension['bBackgroundBlur'] is True
    assert objects[owner_id]['_opacity'] == 180
    assert builder.visual_bindings['Glass']['backgroundBlur']['enabled'] is True
    assert not report['warnings']
    assert all(component['type'] in EXISTING_COMPONENT_TYPES
               for component in symbolic_plan(objects, 'glass')['components'])


def test_ordinary_uitex_blur_reads_source_layout_and_default_frame(tmp_path):
    atlas = write_atlas(tmp_path, diced=0)
    builder, objects, report = build(tmp_path, {'Image': 'ui/Image/glass.UITex'})
    sprite, extension = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-zero'}
    assert extension['bBackgroundBlur'] is True
    assert not report['warnings']
    assert str(atlas) in report['resourceInputs']


def test_diced_uitex_retains_source_static_drawing(tmp_path):
    write_atlas(tmp_path, diced=1)
    builder, objects, report = build(tmp_path, {'Image': 'ui/Image/glass.UITex'})
    sprite, = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-zero'}
    assert any('diced' in row['reason'] for row in report['warnings'])


def test_interactive_blur_exports_its_sprite_separately_from_the_button(tmp_path):
    builder, objects, report = build(tmp_path, {'EventID': '4'})
    owner_id = builder.node_ids['Glass']
    owner = objects[owner_id]
    button, = components(owner, objects)
    assert button['__type__'] == 'cc.Button' and button['transition'] == 0
    render_id = owner['_children'][0]['__id__']
    sprite, extension, widget = components(objects[render_id], objects)
    assert sprite['__type__'] == 'cc.Sprite'
    assert extension['node'] == {'__id__': render_id} and extension['bBackgroundBlur']
    assert widget['__type__'] == 'cc.Widget' and widget['_target'] == {'__id__': owner_id}
    assert objects[render_id]['_contentSize'] == owner['_contentSize']
    assert not report['warnings']


@pytest.mark.parametrize(('image_type', 'expected_type'), [(0, 0), (17, 1), (18, 1), (19, 1)])
def test_other_image_modes_keep_existing_sprite_behavior(tmp_path, image_type, expected_type):
    builder, objects, report = build(tmp_path, {'ImageType': str(image_type)})
    sprite, = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == expected_type
    assert any(w['code'] == 'sprite_mode_partial' for w in report['warnings']) is bool(image_type)


@pytest.mark.parametrize(('overrides', 'supported', 'reason'), [
    ({}, False, 'Target SpriteExt'),
    ({'Image': ''}, True, 'nonempty SpriteFrame'),
    ({'Image': 'ui/Image/glass.UITex', 'Frame': '2'}, True, 'nonempty SpriteFrame'),
    ({'Image': 'ui/Image/glass.UITex'}, True, 'could not be verified'),
    ({'._WndType': 'WndButton'}, True, 'only verified for KGUI Image'),
])
def test_unsupported_blur_keeps_static_sprite_and_reports_reason(tmp_path, overrides, supported, reason):
    builder, objects, report = build(tmp_path, overrides, supported=supported)
    assert 'backgroundBlur' not in builder.visual_bindings.get('Glass', {})
    assert not any(obj['__type__'] == 'cc.SpriteExt' for obj in objects)
    assert any(w['code'] == 'sprite_mode_partial' and reason in w['reason'] for w in report['warnings'])


def test_blur_reports_source_color_and_global_alpha_limits(tmp_path):
    builder, _, report = build(tmp_path, {'Gray': '1', 'CommonAlpha': '1'})
    assert builder.visual_bindings['Glass']['backgroundBlur']['enabled']
    warning, = report['warnings']
    assert warning['code'] == 'sprite_mode_partial'
    assert warning['limitations'] == ['Gray grayscale rendering', 'CommonAlpha global opacity']


def test_interactive_blur_reports_the_exporters_initial_alignment_limit(tmp_path):
    builder, _, report = build(tmp_path, {'EventID': '4', 'StretchAnchorDst': '../'})
    assert builder.visual_bindings['Glass']['backgroundBlur']['enabled']
    assert any('render child stretch after initial HD Widget alignment' in warning.get('limitations', [])
               for warning in report['warnings'])


def test_blur_capability_requires_engine_parser_and_wire_schema(tmp_path):
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    package = project / 'packages/creator-luacpp-support'
    component = project.parent / 'engine/cocos2d/core/components/CCSpriteExt.js'
    parser = package / 'core/parser/Sprite.js'
    schema = package / 'CreatorReader.fbs'
    files = {
        component: "name: 'cc.SpriteExt', bBackgroundBlur: {}",
        parser: "'cc.SpriteExt'; this.add_property_bool('bBackgroundBlur', 'bBackgroundBlur', extComp);",
        schema: 'bBackgroundBlur:bool = false;',
    }
    for file, content in files.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content, encoding='utf-8')
    manifest = {'inputs': []}
    assert HdCreator(project, manifest, None).capabilities()['spriteBackgroundBlur']
    assert {entry['path'] for entry in manifest['inputs']} == {str(file) for file in files}
    schema.write_text('table Sprite {}', encoding='utf-8')
    assert not HdCreator(project, {'inputs': []}, None).capabilities()['spriteBackgroundBlur']
