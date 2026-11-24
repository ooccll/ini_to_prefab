from uuid import UUID
from types import SimpleNamespace

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab import hd_toggle_images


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
          image=IMAGE, record=None, client=None):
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
    resolver = Resolver(missing, image)
    if client is not None:
        resolver.options = SimpleNamespace(client_root=client)
    builder = PrefabBuilder('Root', {'Root': {'._WndType': 'WndFrame'}, 'Remember': checkbox},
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


@pytest.mark.parametrize(('updates', 'missing'), (({'UnChecking': '99'}, ()), ({}, (2,))))
def test_invalid_state_leaves_a_static_initial_background_without_fabricated_slot(updates, missing):
    toggle, sprite, builder = build(checked=True, updates=updates, missing=missing)
    assert not toggle.get('_N$enableCheckedSprites') and toggle['transition'] == 0
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert not builder.visual_bindings['Remember']['toggleImages']['mapped']
    warning = next(w for w in builder.report['warnings'] if w['code'] == 'hd_toggle_images_static')
    assert warning['missingStates'] == ['UnChecking']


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

    def source_groups(path):
        calls.append(path)
        return {i: [{'frame_index': i, 'interval_ms': 100}] for i in range(8)}

    monkeypatch.setattr(hd_toggle_images, 'animation_groups', source_groups)
    toggle, sprite, builder = build(checked=True, record={'rawPath': IMAGE}, client=tmp_path)
    assert toggle['_N$enableCheckedSprites']
    assert sprite['_spriteFrame'] == {'__uuid__': frame_uuid(0)}
    assert calls == [source]
    assert str(source) in builder.report['resourceInputs']
