import plistlib
from uuid import UUID
from types import SimpleNamespace

from PIL import Image
import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab import hd_toggle_images
from ini_to_prefab.target_creator import HdCreator
from ini_to_prefab.toolkit import sha256, write_json


IMAGE = 'ui/Image/UItimate/UICommon/Button4.UITex'
ATLAS_UUID = str(UUID(int=99))


def frame_uuid(index):
    return str(UUID(int=100 + index))


class Resolver:
    def __init__(self, missing=(), image=IMAGE):
        self.missing = set(missing)
        self.image = image

    def resolve(self, image, frame, image_type=0):
        assert image == self.image
        if frame not in self.missing:
            return {'uuid': frame_uuid(frame), 'atlas_uuid': ATLAS_UUID, 'width': 16, 'height': 16}


def build(checked=False, disabled=False, *, updates=None, groups=None, missing=(), enabled=True,
          image=IMAGE, record=None, client=None, page_tab=False, transparent_frame=None, diced=None):
    checkbox = {
        '._WndType': 'WndCheckBox', '._Parent': 'Root', 'Width': '20', 'Height': '16', 'Image': image,
        'CheckedWhenCreate': str(int(checked)), 'DisableCheck': str(int(disabled)),
        'UnCheckAndEnable': '4', 'UnCheckedAndEnableWhenMouseOver': '5', 'Checking': '6',
        'UnCheckAndDisable': '7', 'UnCheckedAndDisableWhenMouseOver': '7',
        'CheckAndEnable': '0', 'CheckedAndEnableWhenMouseOver': '1', 'UnChecking': '2',
        'CheckAndDisable': '3', 'CheckedAndDisableWhenMouseOver': '3',
    }
    for key, value in (updates or {}).items():
        if value is None:
            checkbox.pop(key)
        else:
            checkbox[key] = value
    if groups is None:
        groups = {str(i): [{'frame_index': i, 'interval_ms': 100}] for i in range(8)}
    assets = {
        'hdCapabilities': {'toggleImages': enabled},
        'images': {'atlas': {'rawPath': image, 'groups': groups, 'emptyFrames': []} if record is None else record},
    }
    if transparent_frame:
        assets['transparentPageFrame'] = transparent_frame
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Remember': checkbox}
    if page_tab:
        sections.update(PageSet={'._WndType': 'WndPageSet', '._Parent': 'Root', 'Page_0': 'Page',
                                 'CheckBox_0': 'Remember'},
                        Page={'._WndType': 'WndPage', '._Parent': 'PageSet'})
        checkbox['._Parent'] = 'PageSet'
    resolver = Resolver(missing, image)
    if client is not None:
        resolver.options = SimpleNamespace(client_root=client)
    if diced is not None:
        resolver.source_uitex_is_diced = lambda image: diced
    builder = PrefabBuilder('Root', sections,
                            {'warnings': [], 'errors': []}, resolver, visual_assets=assets,
                            visual_facts={'nodes': {'Remember': {'state': {'checked': checked, 'disabled': disabled}}}})
    objects = builder.build()
    toggle = next(o for o in objects if o.get('__type__') == 'cc.Toggle')
    background = objects[toggle['_N$target']['__id__']]
    sprite = objects[background['_components'][0]['__id__']]
    return toggle, sprite, builder


@pytest.mark.parametrize(('checked', 'disabled', 'initial'), (
    (False, False, 4), (False, True, 7), (True, False, 0), (True, True, 3),
))
def test_eight_states_and_independent_initial_background(checked, disabled, initial):
    toggle, sprite, builder = build(checked, disabled)
    assert toggle['_N$enableCheckedSprites'] is toggle['enableCheckedSprites'] is True
    assert toggle['_N$transition'] == toggle['transition'] == 2
    fields = ('normalSprite', 'hoverSprite', 'pressedSprite', 'disabledSprite', 'checkedNormalSprite',
              'checkedHoverSprite', 'checkedPressedSprite', 'checkedDisabledSprite')
    for field, index in zip(fields, (4, 5, 6, 7, 0, 1, 2, 3)):
        assert toggle[field] == toggle['_N$' + field] == {'__uuid__': frame_uuid(index)}
    assert toggle['_N$target'] != toggle['node']
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(initial)}
    assert sprite['_atlas'] == {'__uuid__': ATLAS_UUID}
    binding = builder.visual_bindings['Remember']['toggleImages']
    assert binding['mapped'] and binding['initialFrame'] == initial
    assert binding['sourceStates']['CheckedAndDisableWhenMouseOver']['equivalentTo'] == 'CheckAndDisable'
    assert not any(warning['code'].startswith('hd_toggle_') for warning in builder.report['warnings'])


def test_omitted_group_uses_frame_at_start_of_group_zero():
    groups = {str(i): [{'frame_index': 40 + i, 'interval_ms': 100}] for i in range(8)}
    toggle, sprite, builder = build(updates={'UnCheckAndEnable': None}, groups=groups)
    assert toggle['_N$normalSprite'] == sprite['_spriteFrame'] == {'__uuid__': frame_uuid(40)}
    source = builder.visual_bindings['Remember']['toggleImages']['sourceStates']['UnCheckAndEnable']
    assert source['group'] == 0 and source['source'] is None


def test_distinct_disabled_hover_retains_source_and_never_occupies_disabled_slot():
    toggle, _, builder = build(updates={'CheckedAndDisableWhenMouseOver': '4'})
    assert toggle['_N$checkedDisabledSprite'] == {'__uuid__': frame_uuid(3)}
    source = builder.visual_bindings['Remember']['toggleImages']['sourceStates']['CheckedAndDisableWhenMouseOver']
    assert source['firstFrameUuid'] == frame_uuid(4) and 'equivalentTo' not in source
    assert any(warning['code'] == 'hd_toggle_disabled_hover_image_unmapped'
               for warning in builder.report['warnings'])


def test_multiframe_group_keeps_sequence_and_maps_only_first_frame():
    groups = {str(i): [{'frame_index': i, 'interval_ms': 100}] for i in range(8)}
    groups['1'].append({'frame_index': 8, 'interval_ms': 75})
    toggle, _, builder = build(groups=groups)
    assert toggle['_N$checkedHoverSprite'] == {'__uuid__': frame_uuid(1)}
    source = builder.visual_bindings['Remember']['toggleImages']['sourceStates']['CheckedAndEnableWhenMouseOver']
    assert source['frames'] == groups['1']
    assert any(warning['code'] == 'hd_toggle_image_animation_partial'
               for warning in builder.report['warnings'])


@pytest.mark.parametrize(('updates', 'missing', 'reason'), (
    ({'UnChecking': '99'}, (), 'source_group_out_of_range'),
    ({'UnChecking': '-1'}, (), 'source_keeps_previous_group'),
    ({}, (2,), 'sprite_frame_unresolved'),
))
def test_invalid_state_leaves_a_static_initial_background_without_fabricated_slot(updates, missing, reason):
    toggle, sprite, builder = build(checked=True, updates=updates, missing=missing)
    assert not toggle.get('_N$enableCheckedSprites') and toggle['transition'] == 0
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert not builder.visual_bindings['Remember']['toggleImages']['mapped']
    warning = next(w for w in builder.report['warnings'] if w['code'] == 'hd_toggle_images_static')
    assert warning['missingStates'] == ['UnChecking']
    assert warning['unavailableStates'] == {'UnChecking': reason}


def test_explicit_out_of_range_disabled_groups_do_not_substitute_group_zero():
    toggle, sprite, builder = build(updates={
        'UnCheckAndDisable': '99', 'CheckAndDisable': '99',
        'UnCheckedAndDisableWhenMouseOver': '99', 'CheckedAndDisableWhenMouseOver': '99',
    })
    assert toggle['transition'] == 0
    assert toggle['_N$disabledSprite'] is None and 'checkedDisabledSprite' not in toggle
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(4)}
    warning = next(w for w in builder.report['warnings'] if w['code'] == 'hd_toggle_images_static')
    assert warning['unavailableStates'] == {
        'UnCheckAndDisable': 'source_group_out_of_range',
        'CheckAndDisable': 'source_group_out_of_range',
    }


@pytest.mark.parametrize('control', ('page', 'button'))
def test_transparent_page_frame_resolves_to_staged_atlas_when_present(tmp_path, control):
    asset_path = hd_toggle_images.TRANSPARENT_ATLAS
    frame_name = hd_toggle_images.TRANSPARENT_FRAME

    def make_atlas(base, index):
        base.parent.mkdir(parents=True)
        png = base.with_suffix('.png')
        Image.new('RGBA', (3, 3)).save(png)
        rect = {'x': 1, 'y': 1, 'w': 1, 'h': 1}
        base.with_suffix('.plist').write_bytes(plistlib.dumps({
            'frames': {frame_name: {'rotated': False, 'frame': '{{1,1},{1,1}}'}},
            'metadata': {'textureFileName': png.name},
        }))
        texture_uuid = frame_uuid(index + 2)
        write_json(base.with_suffix('.png.meta'), {'uuid': texture_uuid})
        write_json(base.with_suffix('.plist.meta'), {
            'uuid': frame_uuid(index + 1), 'rawTextureUuid': texture_uuid,
            'subMetas': {frame_name: {'uuid': frame_uuid(index), 'importer': 'sprite-frame',
                                     'rawTextureUuid': texture_uuid, 'trimX': 1, 'trimY': 1,
                                     'width': 1, 'height': 1}},
        })
        write_json(base.with_suffix('.json'), [{'name': frame_name, 'rotated': False, 'rect': rect}])

    project = tmp_path / 'Tools/CocosCreator/project_hd'
    assets = tmp_path / 'package/project/assets'
    make_atlas(project / 'assets' / asset_path, 40)
    make_atlas(assets / asset_path, 50)
    manifest = {'assetsRoot': str(assets), 'hdCapabilities': {'toggleImages': control == 'page'}, 'inputs': []}
    creator = HdCreator(project, manifest, None)
    sections = ({'Tabs': {'._WndType': 'WndPageSet', 'CheckBox_0': 'Remember'}} if control == 'page' else
                {'Button': {'._WndType': 'WndButton', 'Image': IMAGE, 'DisableGroup': '999'}})

    hd_toggle_images.prepare_transparent_page_frame(creator, manifest, [sections])

    assert manifest['transparentPageFrame'] == {
        'uuid': frame_uuid(50), 'atlasUuid': frame_uuid(51),
        'asset': asset_path.with_suffix('.plist').as_posix() + '@' + frame_name,
    }
    assert len(creator.snapshots) == 5
    assert all(path.is_relative_to(assets.resolve()) for path in creator.snapshots)


@pytest.mark.parametrize(('alpha', 'diced', 'key', 'group', 'mapped'), (
    (0, False, 'DisableGroup', '999', True),
    (0, False, 'NormalGroup', '999', True),
    (255, False, 'DisableGroup', '999', False),
    (0, True, 'DisableGroup', '999', False),
    (255, True, 'DisableGroup', '-1', True),
    (0, False, 'DisableGroup', '-2', False),
))
def test_button_uses_verified_transparency_for_out_of_range_groups(tmp_path, alpha, diced, key, group, mapped):
    path = tmp_path / 'Source.tga'
    Image.new('RGBA', (1, 1), (255, 255, 255, alpha)).save(path)
    transparent = {'uuid': frame_uuid(72), 'atlasUuid': ATLAS_UUID,
                   'asset': 'UIAtlas/UICommon/CommonPanel.plist@transparent'}
    record = {'rawPath': IMAGE, 'sourceTextures': {str(path): sha256(path)},
              'groups': {'0': [{'frame_index': 2, 'interval_ms': 0}]}}
    cfg = {'._WndType': 'WndButton', '._Parent': 'Root', 'Image': IMAGE, 'Width': '20', 'Height': '16',
           'NormalGroup': '0', 'DisableGroup': '0', 'ButtonDisable': '1', key: group}
    resolver = Resolver()
    resolver.source_uitex_is_diced = lambda image: diced
    builder = PrefabBuilder('Root', {'Root': {'._WndType': 'WndFrame'}, 'Button': cfg}, {'warnings': []},
                            resolver, visual_facts={'nodes': {}},
                            visual_assets={'transparentPageFrame': transparent, 'images': {'atlas': record}})
    objects = builder.build()
    button = next(obj for obj in objects if obj['__type__'] == 'cc.Button')
    background = objects[button['_N$target']['__id__']]
    sprite = objects[background['_components'][0]['__id__']]

    field = '_N$disabledSprite' if key == 'DisableGroup' else '_N$normalSprite'
    assert button[field] == ({'__uuid__': transparent['uuid']} if mapped else None)
    if key == 'DisableGroup':
        assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(2)}
    elif mapped:
        assert sprite['_spriteFrame'] == {'__uuid__': transparent['uuid']}
    assert ('transparentButtonStates' in builder.visual_bindings['Button']) is mapped
    assert any(w['code'] == 'button_state_group_unresolved' for w in builder.report['warnings']) is not mapped


@pytest.mark.parametrize(('page_tab', 'origin_alpha', 'diced', 'updates', 'disabled', 'mapped'), (
    (True, 0, False, {}, False, True),
    (True, 0, False, {}, True, True),
    (False, 0, False, {}, False, False),
    (True, 255, False, {}, False, False),
    (True, 0, True, {}, False, False),
    (True, 0, False, {'CheckedAndDisableWhenMouseOver': '3'}, False, False),
    (True, 0, False, {'UnChecking': '99'}, False, False),
))
def test_verified_transparent_frame_only_replaces_empty_page_disabled_states(
    tmp_path, page_tab, origin_alpha, diced, updates, disabled, mapped,
):
    tga = tmp_path / 'Source.tga'
    Image.new('RGBA', (1, 1), (255, 255, 255, origin_alpha)).save(tga)
    record = {
        'rawPath': IMAGE,
        'groups': {str(i): [{'frame_index': i, 'interval_ms': 100}] for i in range(8)},
        'sourceTextures': {str(tga): sha256(tga)},
        'emptyFrames': [],
    }
    transparent = {'uuid': frame_uuid(72), 'atlasUuid': ATLAS_UUID,
                   'asset': 'UIAtlas/UICommon/CommonPanel.plist@transparent'}
    toggle, sprite, builder = build(disabled=disabled, page_tab=page_tab, record=record, diced=diced,
                                    transparent_frame=transparent, updates={
        'UnCheckAndDisable': '99', 'CheckAndDisable': '99',
        'UnCheckedAndDisableWhenMouseOver': '101', 'CheckedAndDisableWhenMouseOver': '99', **updates,
    })
    binding = builder.visual_bindings['Remember']['toggleImages']
    assert binding['mapped'] is mapped
    assert binding['sourceStates']['UnCheckAndDisable']['source'] == '99'
    if mapped:
        assert toggle['_N$disabledSprite'] == toggle['_N$checkedDisabledSprite'] == {'__uuid__': transparent['uuid']}
        assert toggle['_N$normalSprite'] == {'__uuid__': frame_uuid(4)}
        assert toggle['_N$checkedNormalSprite'] == {'__uuid__': frame_uuid(0)}
        assert sprite['_spriteFrame'] == {'__uuid__': transparent['uuid'] if disabled else frame_uuid(0)}
        assert binding['transparentDisabledStates']['asset'] == transparent['asset']
        assert builder.report['resourceInputs'][str(tga)] == sha256(tga)
    else:
        assert toggle['transition'] == 0 and not toggle.get('_N$enableCheckedSprites')
        assert 'transparentDisabledStates' not in binding


def test_legacy_target_does_not_write_hd_fields():
    toggle, _, builder = build(enabled=False)
    assert '_N$enableCheckedSprites' not in toggle
    assert 'toggleImages' not in builder.visual_bindings['Remember']


def test_standalone_image_keeps_existing_frame_and_ignores_group_slots():
    toggle, sprite, builder = build(image='ui/Image/check.png',
                                    record={'rawPath': 'ui/Image/check.png', 'directImage': True})
    assert toggle['transition'] == 0
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert builder.visual_bindings['Remember']['toggleImages']['reason'] == 'Standalone image has no animation groups'
    assert not any(w['code'] == 'hd_toggle_disabled_hover_image_unmapped' for w in builder.report['warnings'])


def test_cli_without_asset_manifest_reads_source_group_table(tmp_path, monkeypatch):
    source = tmp_path / IMAGE
    source.parent.mkdir(parents=True)
    source.write_bytes(b'test original')
    calls = []

    def source_groups(path, *, merge_tga=None):
        calls.append(path)
        return {i: [{'frame_index': i, 'interval_ms': 100}] for i in range(8)}

    monkeypatch.setattr('ini_to_prefab.visual.animation_groups', source_groups)
    toggle, sprite, builder = build(checked=True, record={'rawPath': IMAGE}, client=tmp_path)
    assert toggle['_N$enableCheckedSprites']
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert calls == [source]
    assert str(source) in builder.report['resourceInputs']
