from collections import OrderedDict
import struct

import pytest

from ini_to_prefab.audit import audit_ini
from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder, create_migration_plan
from ini_to_prefab.planning import EXISTING_COMPONENT_TYPES, symbolic_plan
from ini_to_prefab.target_creator import HdCreator


SLICED_BORDERS = {
    17: (12, 12, 8, 8),
    18: (12, 12, 0, 0),
    19: (0, 0, 8, 8),
}


class Resolver(AtlasResolver):
    def __init__(self, options, report, borders):
        super().__init__(options, report)
        self.borders = borders
        self.requests = []

    def is_empty_frame(self, image, frame):
        return frame == 2

    def missing_image_reason(self, image, frame):
        # These tests substitute sprite resources to isolate blur mapping.
        return None

    def resolve(self, image, frame, image_type=0):
        self.requests.append((image, frame, image_type))
        if frame in (0, 3):
            return {'uuid': 'frame-zero' if frame == 0 else 'frame-three', 'width': 36, 'height': 24,
                    'borders': list(self.borders if self.borders is not None else
                                    SLICED_BORDERS.get(image_type, (0, 0, 0, 0)))}
        return None


def build(tmp_path, overrides=None, *, supported=True, borders=None):
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '100'},
        'Glass': {'._WndType': 'Image', '._Parent': 'Root', 'Width': '100', 'Height': '50',
                  'Image': 'ui/Image/glass.tga', 'ImageType': '16', 'Blur': '0'},
    })
    sections['Glass'].update(overrides or {})
    report = {'warnings': [], 'errors': []}
    resolver = Resolver(ConversionOptions(tmp_path / 'Scene.ini', tmp_path, tmp_path), report, borders)
    builder = PrefabBuilder('Root', sections, report, resolver,
                            visual_assets={'hdCapabilities': {'spriteBackgroundBlur': supported}})
    return builder, builder.build(), report


def components(node, objects):
    return [objects[ref['__id__']] for ref in node['_components']]


def write_atlas(tmp_path, diced):
    atlas = tmp_path / 'ui/Image/glass.UITex'
    atlas.parent.mkdir(parents=True)
    sizes = [(36, 24), (36, 24), (0, 0), (36, 24)]
    frames = b''.join(struct.pack('<5i', index, 0, 0, width, height)
                      for index, (width, height) in enumerate(sizes))
    layout = struct.pack('<i', diced)
    if diced:
        layout += struct.pack('<2i', 36, 24)
        layout += b''.join(struct.pack('<2i', 1, 0) if width else struct.pack('<i', 0) for width, _ in sizes)
        layout += struct.pack('<5i', 1, 0, 0, 36, 24)
    header = struct.Struct('<6I32s32s')
    length = header.size + len(frames) + len(layout)
    atlas.write_bytes(header.pack(0x24955, 36, 24, len(sizes), 0, length, b'glass.tga', b'') + frames + layout)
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
    assert any(row['code'] == 'sprite_mode_partial' and 'diced' in row['reason'] for row in report['warnings'])


@pytest.mark.parametrize('image_type', [17, 18, 19])
def test_sliced_uitex_blur_uses_existing_spriteframe_and_default_frame(tmp_path, image_type):
    atlas = write_atlas(tmp_path, diced=0)
    image = 'ui/Image/glass.UITex'
    builder, objects, report = build(tmp_path, {'Image': image, 'ImageType': str(image_type)})
    owner_id = builder.node_ids['Glass']
    sprite, extension = components(objects[owner_id], objects)
    assert sprite['_type'] == 1
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-zero'}
    assert (image, 0, image_type) in builder.resolver.requests
    assert extension['__type__'] == 'cc.SpriteExt'
    assert extension['node'] == {'__id__': owner_id}
    assert extension['bBackgroundBlur'] is True
    assert builder.visual_bindings['Glass']['backgroundBlur']['imageType'] == image_type
    assert not report['warnings']
    assert str(atlas) in report['resourceInputs']


@pytest.mark.parametrize('image_type', [16, 17, 18, 19])
def test_interactive_blur_exports_its_sprite_separately_from_the_button(tmp_path, image_type):
    config = {'EventID': '4', 'ImageType': str(image_type), 'Alpha': '180'}
    if image_type != 16:
        write_atlas(tmp_path, diced=0)
        config['Image'] = 'ui/Image/glass.UITex'
    builder, objects, report = build(tmp_path, config)
    owner_id = builder.node_ids['Glass']
    owner = objects[owner_id]
    button, = components(owner, objects)
    assert button['__type__'] == 'cc.Button' and button['transition'] == 0
    render_id = owner['_children'][0]['__id__']
    sprite, extension, widget = components(objects[render_id], objects)
    assert sprite['__type__'] == 'cc.Sprite'
    assert sprite['_type'] == (0 if image_type == 16 else 1)
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-zero'}
    assert extension['__type__'] == 'cc.SpriteExt'
    assert extension['node'] == {'__id__': render_id} and extension['bBackgroundBlur']
    assert widget['__type__'] == 'cc.Widget' and widget['_target'] == {'__id__': owner_id}
    assert objects[render_id]['_contentSize'] == owner['_contentSize']
    assert objects[render_id]['_opacity'] == 255 and owner['_opacity'] == 180
    assert not report['warnings']


@pytest.mark.parametrize(('image_type', 'expected_type'), [(0, 0), (10, 1), (11, 1), (12, 1)])
def test_other_image_modes_keep_existing_sprite_behavior(tmp_path, image_type, expected_type):
    builder, objects, report = build(tmp_path, {'ImageType': str(image_type), 'Frame': '0'})
    sprite, = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == expected_type
    assert not report['warnings']


def test_sliced_blur_reports_shared_border_and_small_target_differences(tmp_path):
    write_atlas(tmp_path, diced=0)
    builder, objects, report = build(tmp_path, {'Image': 'ui/Image/glass.UITex', 'ImageType': '18', 'Width': '15'},
                                     borders=(12, 12, 8, 8))
    sprite, extension = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == 1 and extension['bBackgroundBlur'] is True
    assert any(w['code'] == 'nine_slice_small_target_review' for w in report['warnings'])
    difference = next(w for w in report['warnings'] if w['code'] == 'sprite_slice_borders_mismatch')
    assert tuple(difference['expectedBorders']) == (12, 12, 0, 0)
    assert tuple(difference['actualBorders']) == (12, 12, 8, 8)


@pytest.mark.parametrize(('image_type', 'width', 'height', 'warning'), [
    (17, 32, 50, True),
    (18, 100, 22, False),
    (19, 100, 22, True),
])
def test_non_diced_blur_warns_when_kgui_compresses_fixed_thirds(tmp_path, image_type, width, height, warning):
    write_atlas(tmp_path, diced=0)
    builder, objects, report = build(tmp_path, {'Image': 'ui/Image/glass.UITex', 'ImageType': str(image_type),
                                                'Width': str(width), 'Height': str(height)})
    sprite, extension = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == 1 and extension['bBackgroundBlur']
    assert any(w['code'] == 'nine_slice_small_target_review' for w in report['warnings']) is warning


def test_sliced_blur_requires_drawable_frame_dimensions(tmp_path, monkeypatch):
    monkeypatch.setattr(Resolver, 'resolve', lambda *args: {'uuid': 'empty', 'width': 0, 'height': 24})
    builder, objects, report = build(tmp_path, {'ImageType': '19'})
    assert not any(obj['__type__'] == 'cc.SpriteExt' for obj in objects)
    assert 'backgroundBlur' not in builder.visual_bindings.get('Glass', {})
    assert any(w['code'] == 'sprite_mode_partial' and 'nonempty SpriteFrame' in w['reason']
               for w in report['warnings'])


@pytest.mark.parametrize(('image_type', 'overrides', 'supported', 'frame', 'reason'), [
    (17, {}, False, {'__uuid__': 'frame-zero'}, 'Target SpriteExt'),
    (18, {'Frame': '2'}, True, None, 'nonempty SpriteFrame'),
    (19, {'Frame': '1'}, True, None, 'nonempty SpriteFrame'),
    (17, {'Image': ''}, True, None, 'nonempty SpriteFrame'),
])
def test_unsupported_sliced_blur_keeps_static_sprite(tmp_path, image_type, overrides, supported, frame, reason):
    write_atlas(tmp_path, diced=0)
    config = {'Image': 'ui/Image/glass.UITex', 'ImageType': str(image_type), **overrides}
    builder, objects, report = build(tmp_path, config, supported=supported)
    sprite, = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == 1
    assert sprite['_spriteFrame'] == frame
    assert 'backgroundBlur' not in builder.visual_bindings.get('Glass', {})
    assert any(w['code'] == 'sprite_mode_partial' and reason in w['reason'] for w in report['warnings'])


@pytest.mark.parametrize(('image_type', 'source_kind', 'limitation'), [
    (17, 'direct', 'direct texture'),
    (18, 'diced', 'diced uitex'),
    (19, 'unknown', 'could not be verified'),
])
def test_sliced_blur_keeps_resolved_mask_and_records_source_geometry_difference(
        tmp_path, image_type, source_kind, limitation):
    if source_kind == 'diced':
        write_atlas(tmp_path, diced=1)
    image = 'ui/Image/glass.tga' if source_kind == 'direct' else 'ui/Image/glass.UITex'
    cfg = {'Image': image, 'ImageType': str(image_type), 'Frame': '3'}
    builder, objects, report = build(tmp_path, cfg)
    sprite, extension = components(objects[builder.node_ids['Glass']], objects)
    assert sprite['_type'] == 1
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-zero' if source_kind == 'direct' else 'frame-three'}
    assert extension['bBackgroundBlur'] is True
    assert builder.visual_bindings['Glass']['backgroundBlur']['enabled']
    warning, = [w for w in report['warnings'] if w['code'] == 'sprite_mode_partial']
    assert warning['imageType'] == image_type
    assert any(limitation in text.lower() for text in warning['limitations'])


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


@pytest.mark.parametrize('supports_sprite_ext', [True, False])
def test_plan_pairs_sprites_after_button_background_merge(tmp_path, supports_sprite_ext):
    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/Screen.ini'
    ini.parent.mkdir(parents=True)
    ini.write_text(
        '[Screen]\n._WndType=WndFrame\nWidth=200\nHeight=100\n'
        '[Button]\n._WndType=WndButton\n._Parent=Screen\nWidth=60\nHeight=30\n'
        '[Background]\n._WndType=Image\n._Parent=Button\nWidth=60\nHeight=30\n'
        '[Picture]\n._WndType=Image\n._Parent=Screen\nWidth=40\nHeight=20\n'
        '[Input]\n._WndType=WndEdit\n._Parent=Screen\nWidth=60\nHeight=20\n',
        encoding='ascii',
    )
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    project.mkdir(parents=True)
    (project / 'project.json').write_text('{"version":"2.4.9","ui_solution":"hd"}', encoding='ascii')
    engine = project.parent / 'engine'
    engine.mkdir()
    (engine / 'package.json').write_text('{"version":"2.4.9"}', encoding='ascii')
    if supports_sprite_ext:
        script = engine / 'cocos2d/core/components/CCSpriteExt.js'
        script.parent.mkdir(parents=True)
        script.write_text(
            "name: 'cc.SpriteExt', sync: {}, flippedX: {}, flippedY: {}, bBackgroundBlur: {}",
            encoding='ascii',
        )
    options = ConversionOptions(ini, project / 'assets/Prefab', client)
    plan = create_migration_plan(options, audit_ini(ini), automatic=True)
    assert [row['operation'] for row in plan['simplifications']] == ['merge_button_background']

    graph = plan['graphPlan']
    sprites = {c['node']: c for c in graph['components'] if c['type'] == 'cc.Sprite'}
    assert {n['name'] for n in graph['nodes'] if n['key'] in sprites} == {'Image_Btn', 'Picture', 'BACKGROUND_SPRITE'}
    assert all(sprite['attrs']['_spriteFrame'] is None for sprite in sprites.values())
    extensions = [c for c in graph['components'] if c['type'] == 'cc.SpriteExt']
    if supports_sprite_ext:
        assert len(extensions) == len(sprites)
        assert {c['node'] for c in extensions} == sprites.keys()
        for extension in extensions:
            assert extension['attrs']['_enabled'] is True
            assert all(extension['attrs'][key] is False for key in ('sync', 'flippedX', 'flippedY', 'bBackgroundBlur'))
    else:
        assert not extensions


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
