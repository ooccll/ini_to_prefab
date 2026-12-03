from ini_to_prefab.core import AtlasResolver, ConversionOptions, PrefabBuilder, prepare_atlases
from test_empty_frames import uitex
from test_native_mapping import build, component, node


def test_missing_images_have_null_references_but_preserve_nodes_and_valid_frames():
    atlas = 'ui/Image/Shared.UITex'
    standalone = 'ui/Image/Removed.png'
    picture = {'._WndType': 'Image', '._Parent': 'Root', 'Width': '40', 'Height': '20'}
    children = {
        'Valid': dict(picture, Image=atlas, Frame='0'),
        'Visible': dict(picture, Image=atlas, Frame='2'),
        'Hidden': dict(picture, Image=atlas, Frame='2', LockShowAndHide='1'),
        'Standalone': dict(picture, Image=standalone),
    }
    assets = {'fonts': {}, 'images': {
        atlas: {'rawPath': atlas, 'missingFrames': [2], 'emptyFrames': []},
        standalone: {'rawPath': standalone, 'missingSource': True, 'directImage': True},
    }}
    builder, objects, report = build(children, visual_assets=assets)
    for name in children:
        owner = objects[builder.sprite_targets[name]]
        sprite = next(objects[ref['__id__']] for ref in owner['_components']
                      if objects[ref['__id__']]['__type__'] == 'cc.Sprite')
        assert sprite['_spriteFrame'] == ({'__uuid__': 'frame-0'} if name == 'Valid' else None)
        assert sprite['_atlas'] == ({'__uuid__': 'atlas'} if name == 'Valid' else None)
    assert node(objects, 'Hidden')['_active'] is False
    assert node(objects, 'Visible')['_active'] is True
    warnings = {w['node']: w for w in report['warnings'] if w['code'] == 'missing_image_reference'}
    assert set(warnings) == {'Visible', 'Hidden', 'Standalone'}
    assert warnings['Visible']['frame'] == warnings['Hidden']['frame'] == 2
    assert warnings['Standalone']['image'] == standalone
    assert warnings['Standalone']['reason'] == 'source_missing'


def test_unbound_animation_keeps_static_frame_and_missing_button_state_is_null():
    image = 'ui/Image/Shared.UITex'
    frames = [{'frame_index': 1, 'interval_ms': 150}, {'frame_index': 9, 'interval_ms': 250}]
    assets = {'fonts': {}, 'images': {image: {'rawPath': image, 'missingFrames': [9],
        'groups': {'0': frames, '1': frames[1:]}}}}
    builder, objects, report = build({
        'Animation': {'._WndType': 'Animate', '._Parent': 'Root', 'Image': image, 'Group': '0'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'Image': image,
                   'NormalGroup': '0', 'MouseOverGroup': '1'},
    }, visual_assets=assets, visual_facts={'nodes': {}})
    animation_node = objects[builder.sprite_targets['Animation']]
    sprite = next(objects[ref['__id__']] for ref in animation_node['_components']
                  if objects[ref['__id__']]['__type__'] == 'cc.Sprite')
    assert sprite['_spriteFrame'] == {'__uuid__': 'frame-1'}
    assert not any(obj['__type__'] == 'cc.Animation' for obj in objects)
    assert builder.visual_bindings['Animation']['defaultFrames'] == frames
    button = component(objects, 'cc.Button')
    assert button['_N$normalSprite'] == {'__uuid__': 'frame-1'}
    assert button['_N$hoverSprite'] is None
    warnings = [w for w in report['warnings'] if w['code'] == 'missing_image_reference']
    assert [(w['node'], w['frame']) for w in warnings] == [('Button', 9)]


def test_hd_toggle_preserves_available_references_without_enabling_incomplete_transition():
    from test_hd_toggle_images import ATLAS_UUID, IMAGE, build as build_toggle, frame_uuid

    groups = {str(i): [{'frame_index': i, 'interval_ms': 100}] for i in range(8)}
    toggle, sprite, builder = build_toggle(checked=True, record={
        'rawPath': IMAGE, 'groups': groups, 'sourceFrameCount': 7, 'missingFrames': [7], 'emptyFrames': [],
    })
    assert toggle['transition'] == 0
    assert not toggle.get('_N$enableCheckedSprites')
    assert toggle['_N$disabledSprite'] is None
    assert toggle['_N$normalSprite'] == {'__uuid__': frame_uuid(4)}
    assert toggle['_N$checkedNormalSprite'] == {'__uuid__': frame_uuid(0)}
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert sprite['_atlas'] == {'__uuid__': ATLAS_UUID}
    assert any(w.get('frame') == 7 and w['code'] == 'missing_image_reference' for w in builder.report['warnings'])


def test_icon_alias_uses_probed_missing_image_path_and_box_skips_icon(tmp_path):
    from ini_to_prefab.visual import path_key

    icon = tmp_path / 'ui/Image/Icon/Removed.UITex'
    raw = 'ui/Image/Icon/Removed.UITex'
    fact = {'resource': {'kind': 'icon', 'status': 'missing', 'resolvedPath': str(icon), 'frame': 3}}
    children = {
        'Alias': {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'fromiconid', 'Frame': '6512'},
        'Box': {'._WndType': 'Box', '._Parent': 'Root', 'IconID': '6512'},
        'Unknown': {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'fromiconid', 'Frame': '6513'},
    }
    assets = {'fonts': {}, 'images': {path_key(icon): {'rawPath': raw, 'missingSource': True}}}
    builder, objects, report = build(children, visual_assets=assets,
                                     visual_facts={'nodes': {'Alias': fact, 'Box': fact}})
    assert set(builder.sprite_targets) == {'Alias', 'Unknown'}
    assert all(o['_spriteFrame'] is None for o in objects if o['__type__'] == 'cc.Sprite')
    warnings = {w['node']: w for w in report['warnings'] if w['code'] == 'missing_image_reference'}
    assert set(warnings) == {'Alias', 'Unknown'}
    assert warnings['Alias']['image'] == raw
    assert warnings['Alias']['frame'] == 3
    assert warnings['Unknown']['image'] == 'fromiconid'
    assert warnings['Unknown']['iconId'] == 6513


def test_plan_without_manifest_ignores_stale_image_bundle_and_tracks_missing_sources(tmp_path):
    client = tmp_path / 'client'
    options = ConversionOptions(tmp_path / 'Test.ini', tmp_path / 'Prefab', client, tmp_path / 'atlas')
    missing = 'ui/Image/Removed.UITex'
    missing_texture = 'ui/Image/MissingTexture.UITex'
    existing = 'ui/Image/Short.UITex'
    source = uitex(client / missing_texture, [(4, 4)])
    source.with_suffix('.Tga').unlink()
    uitex(client / existing, [(4, 4)])
    report = {'warnings': [], 'resources': []}
    resolver = AtlasResolver(options, report)
    for image, frame in [(missing, 0), (missing_texture, 0), (existing, 5)]:
        resolver.frames[(image.casefold(), frame, 0)] = {'uuid': 'stale-image'}
        assert resolver.resolve(image, frame) is None
    sections = {'Root': {'._WndType': 'WndFrame'},
        'Removed': {'._WndType': 'Image', '._Parent': 'Root', 'Image': missing, 'Frame': '0'},
        'MissingTexture': {'._WndType': 'Image', '._Parent': 'Root', 'Image': missing_texture, 'Frame': '0'},
        'Short': {'._WndType': 'Image', '._Parent': 'Root', 'Image': existing, 'Frame': '5'}}
    builder = PrefabBuilder('Root', sections, report, resolver)
    assert all(sprite['_spriteFrame'] is None for sprite in builder.build()
               if sprite['__type__'] == 'cc.Sprite')
    assert {w['node']: w['reason'] for w in report['warnings']} == {
        'Removed': 'source_missing', 'MissingTexture': 'source_texture_missing', 'Short': 'frame_out_of_range',
    }
    assert report['resourceInputs'][str(client / missing)] is None
    assert report['resourceInputs'][str(source.with_suffix('.Tga'))] is None
    assert report['resourceInputs'][str(source)]
    resource_report = {'warnings': [], 'resources': []}
    prepare_atlases(options, {key: sections[key] for key in ('Removed', 'MissingTexture')}, resource_report)
    assert not resource_report['warnings']
    assert [r['status'] for r in resource_report['resources']] == ['missing', 'missing']
