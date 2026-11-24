import pytest

from test_native_mapping import build


def toggle_effects(state, effects, *, supported=True):
    inputs = {
        'Toggle': {'._WndType': 'WndCheckBox', '._Parent': 'Root', **state},
        'Items': {'._WndType': 'Handle', '._Parent': 'Toggle'},
        'Group': {'._WndType': 'Handle', '._Parent': 'Items'},
    }
    inputs.update({name: {'._WndType': 'SFX', '._Parent': 'Group',
                          'SFXFile': 'ui/effect.pss'} for name in effects})
    builder, objects, report = build(inputs, visual_assets={
        'hdCapabilities': {'toggleSfx': supported}, 'fonts': {}, 'images': {},
    })
    toggle = next(obj for obj in objects if obj['__type__'] == 'cc.Toggle')
    return builder, toggle, report


def test_toggle_owns_eight_sfx_slots_and_keeps_equivalent_disabled_hover_facts():
    states = {
        'SfxUnCheckAndEnable': 'Idle', 'SfxUnCheckAndEnableOver': 'Hover',
        'SfxChecking': 'Down', 'SfxUnCheckAndDisable': 'Off',
        'SfxCheckAndEnable': 'CheckedIdle', 'SfxCheckAndEnableOver': 'CheckedHover',
        'SfxUnChecking': 'CheckedDown', 'SfxCheckAndDisable': 'CheckedOff',
        'SfxUnCheckAndDisableOver': 'Off', 'SfxCheckAndDisableOver': 'CheckedOff',
    }
    builder, toggle, report = toggle_effects(states, dict.fromkeys(states.values()))
    assert toggle['stateSFXEnabled'] is True
    expected = {
        'uncheckedNormalSFX': 'Idle', 'uncheckedHoverSFX': 'Hover',
        'uncheckedPressedSFX': 'Down', 'uncheckedDisabledSFX': 'Off',
        'checkedNormalSFX': 'CheckedIdle', 'checkedHoverSFX': 'CheckedHover',
        'checkedPressedSFX': 'CheckedDown', 'checkedDisabledSFX': 'CheckedOff',
    }
    assert {field: builder.objects[toggle[field]['__id__']]['_name'] for field in expected} == expected
    assert 'checkedDisabledHoverSFX' not in toggle
    assert 'uncheckedDisabledHoverSFX' not in toggle
    assert 'buttonSFXEnabled' not in toggle
    assert not [w for w in report['warnings'] if 'sfx' in w['code']]
    bindings = builder.visual_bindings['Toggle']['stateSFX']
    assert {key: value['source'] for key, value in bindings.items()} == states
    assert bindings['SfxUnCheckAndDisableOver']['sameAs'] == 'SfxUnCheckAndDisable'
    assert bindings['SfxCheckAndDisableOver']['targetNode'] == 'CheckedOff'


@pytest.mark.parametrize(('hover', 'disabled'), [('Extra', 'Off'), ('Extra', ''), ('', 'Off')])
def test_different_disabled_hover_source_is_recorded_without_writing_reserved_slot(hover, disabled):
    builder, toggle, report = toggle_effects(
        {'SfxCheckAndDisableOver': hover, 'SfxCheckAndDisable': disabled}, ['Extra', 'Off'],
    )
    assert 'checkedDisabledHoverSFX' not in toggle
    assert bool(toggle.get('stateSFXEnabled')) == bool(disabled)
    assert ('checkedDisabledSFX' in toggle) == bool(disabled)
    warnings = [w for w in report['warnings'] if w['code'] == 'toggle_state_sfx_disabled_hover_unmapped']
    assert [(w['key'], w['source'], w['disabledSource']) for w in warnings] == [
        ('SfxCheckAndDisableOver', hover, disabled)]
    assert builder.visual_bindings['Toggle']['stateSFX']['SfxUnCheckAndDisableOver']['empty']


def test_unresolved_state_does_not_discard_a_valid_toggle_state():
    builder, toggle, report = toggle_effects(
        {'SfxUnCheckAndEnable': 'Good', 'SfxChecking': 'Missing'}, ['Good'],
    )
    assert toggle['uncheckedNormalSFX'] == {'__id__': builder.node_ids['Good']}
    assert 'uncheckedPressedSFX' not in toggle
    assert any(w['code'] == 'toggle_state_sfx_unmapped' and w['key'] == 'SfxChecking'
               for w in report['warnings'])


def test_toggle_capability_is_required_and_matching_missing_slots_are_not_claimed():
    builder, toggle, report = toggle_effects(
        {'SfxUnCheckAndDisable': 'Off', 'SfxUnCheckAndDisableOver': 'Off'}, ['Off'], supported=False,
    )
    assert 'stateSFXEnabled' not in toggle
    assert 'uncheckedDisabledSFX' not in toggle
    bindings = builder.visual_bindings['Toggle']['stateSFX']
    assert 'reason' in bindings['SfxUnCheckAndDisableOver']
    assert 'sameAs' not in bindings['SfxUnCheckAndDisableOver']
    assert any(w['code'] == 'toggle_state_sfx_unmapped' for w in report['warnings'])
