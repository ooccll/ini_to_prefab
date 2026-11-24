import pytest

from test_native_mapping import build


def button_effects(button_cfg, effects, *, supported=True):
    builder, objects, report = build({
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', **button_cfg},
        'Items': {'._WndType': 'Handle', '._Parent': 'Button'},
        'Group': {'._WndType': 'Handle', '._Parent': 'Items'},
        **effects,
    }, visual_assets={'hdCapabilities': {'buttonSfx': supported}, 'fonts': {}, 'images': {}})
    button = next(obj for obj in objects if obj['__type__'] == 'cc.Button')
    return builder, button, report


def item(parent='Group', **fields):
    return {'._WndType': 'SFX', '._Parent': parent, 'SFXFile': 'ui/effect.pss', **fields}


def test_button_binds_four_slots_to_its_own_item_handle():
    builder, button, report = button_effects(
        {'SfxNormal': 'Normal', 'SfxMouseOver': 'Hover',
         'SfxMouseDown': 'Normal', 'SfxDisable': 'Disabled'},
        {'Normal': item('Items'), 'Hover': item(), 'Disabled': item()},
    )
    assert button['buttonSFXEnabled'] is True
    assert {name: button[name]['__id__'] for name in
            ('normalSFX', 'hoverSFX', 'pressedSFX', 'disabledSFX')} == {
        'normalSFX': builder.node_ids['Normal'],
        'hoverSFX': builder.node_ids['Hover'],
        'pressedSFX': builder.node_ids['Normal'],
        'disabledSFX': builder.node_ids['Disabled'],
    }
    assert not [w for w in report['warnings'] if w['code'] == 'button_state_sfx_unmapped']


@pytest.mark.parametrize(('effect', 'reason'), [
    ({}, 'does not identify'),
    ({'Miss': item('Root')}, 'outside'),
    ({'NestedWindow': {'._WndType': 'WndWindow', '._Parent': 'Button'},
      'NestedItems': {'._WndType': 'Handle', '._Parent': 'NestedWindow'},
      'Miss': item('NestedItems')}, 'outside'),
    ({'Miss': {'._WndType': 'WndSFX', '._Parent': 'Button', 'SFXFile': 'effect.pss'}}, 'does not identify'),
    ({'Miss': item(SFXFile='')}, 'no effect asset'),
    ({'Miss': item(LockShowAndHide='1', Scale='3')}, 'locked visibility'),
    ({'Miss': item(EventID='273', Scale='3')}, 'mouse hit area'),
])
def test_keeps_valid_slots_and_reports_invalid_targets(effect, reason):
    builder, button, report = button_effects(
        {'SfxNormal': 'Miss', 'SfxDisable': 'FallbackEffect'},
        {'FallbackEffect': item(), **effect},
    )
    assert button['buttonSFXEnabled'] is True
    assert 'normalSFX' not in button
    assert button['disabledSFX'] == {'__id__': builder.node_ids['FallbackEffect']}
    assert next(w for w in report['warnings'] if w['code'] == 'button_state_sfx_unmapped')['key'] == 'SfxNormal'
    states = builder.visual_bindings['Button']['stateSFX']
    assert states['SfxNormal']['source'] == 'Miss'
    assert reason in states['SfxNormal']['reason']


def test_when_scaled_effect_is_split_uses_rendering_node_reference():
    builder, button, _ = button_effects(
        {'SfxNormal': 'Effect'},
        {'Effect': item(Scale='5'), 'Content': {'._WndType': 'Handle', '._Parent': 'Effect'}},
    )
    assert builder.objects[button['normalSFX']['__id__']]['_name'] == 'Effect__sfx'


def test_never_enables_state_sfx_on_incompatible_target():
    builder, button, report = button_effects(
        {'SfxNormal': 'Effect'}, {'Effect': item()}, supported=False,
    )
    assert 'buttonSFXEnabled' not in button
    assert 'normalSFX' not in button
    assert builder.visual_bindings['Button']['stateSFX']['SfxNormal']['source'] == 'Effect'
    assert any(w['code'] == 'button_state_sfx_unmapped' for w in report['warnings'])
