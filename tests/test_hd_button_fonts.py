import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import simplify
from test_visual import Resolver


NORMAL = '0367ddad-800f-43e1-84af-0c19d206589f'
HOVER = 'e80d2723-e567-41ba-b981-98feb0bce197'


def build(button=None, text=None, extra=None, *, enabled=True, font_file=True, text_name='Title'):
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Btn': {'._WndType': 'WndButton', '._Parent': 'Root', **(button or {})},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Btn'},
        text_name: {'._WndType': 'Text', '._Parent': 'Handle', 'OrgText': '1', '$Text': 'Button',
                    **(text or {})},
        **(extra or {}),
    }
    styles = {'22': {'uuid': NORMAL, 'color': [240, 240, 240]},
              '31': {'uuid': HOVER, 'color': [255, 27, 27]}}
    assets = {'images': {}, 'hdCapabilities': {'buttonFonts': enabled},
              'targetFontSchemes': {'schemes': styles, 'rejected': {'999': 'Not in target table'}},
              'fonts': {}, 'fontStyles': {}}
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), visual_assets=assets,
                            font_uuid=NORMAL if font_file else None)
    builder.build()
    return builder, next(c for c in builder.objects if c.get('__type__') == 'cc.Button')


@pytest.mark.parametrize('interactive_text', [False, True])
def test_native_button_state_fonts_and_colors_survive_handle_folding(interactive_text):
    builder, button = build({'NormalFont': '22', 'MouseOverFont': '31'},
                            {'EventID': '1'} if interactive_text else {})
    assert button['normalFontSchemeId'] == 22
    assert button['hoverFontSchemeId'] == 31
    assert button['pressedFontSchemeId'] == button['disabledFontSchemeId'] == -1
    assert button['_labelTextColor_hover']['r'] == 255
    assert button['_labelTextColor_click']['r'] == 240
    assert button['_labelTextColor_normal']['a'] == 255
    assert not any(w['code'] == 'hd_button_fonts_static' for w in builder.report['warnings'])
    target_name = 'Title__text' if interactive_text else 'Title'
    assert builder.objects[button['labelTransTarget']['__id__']]['_name'] == target_name

    objects, _, _ = simplify(builder.objects, {'sections': builder.sections, 'lua': {'evidence': []}},
                             {'collapseHandles': [{'section': 'Handle', 'luaReviewed': True, 'reason': 'test'}]})
    post = next(c for c in objects if c.get('__type__') == 'cc.Button')
    assert objects[post['labelTransTarget']['__id__']]['_name'] == target_name
    assert not any(o.get('_name') == 'Handle' for o in objects)


def test_unset_normal_is_preserved_when_hover_is_valid():
    builder, button = build({'NormalFont': '-2', 'MouseOverFont': '31'})
    assert button['normalFontSchemeId'] == -1
    assert button['hoverFontSchemeId'] == 31
    assert button['pressedFontSchemeId'] == -1
    assert builder.visual_bindings['Btn']['buttonFonts']['source']['NormalFont'] == '-2'


def test_explicit_unknown_state_does_not_become_a_fallback_to_normal():
    builder, button = build({'NormalFont': '22', 'MouseOverFont': '999'})
    assert 'labelTransTarget' not in button
    warning = next(w for w in builder.report['warnings'] if w['code'] == 'hd_button_fonts_static')
    assert warning['unmappedStates'] == {'MouseOverFont': 'Not in target table'}


@pytest.mark.parametrize('condition', ['second_item', 'bad_path', 'old_target', 'no_ttf', 'nested_text'])
def test_ineligible_button_keeps_static_label(condition):
    builder, button = build(
        {'NormalFont': '22'},
        {'._Parent': 'Inner'} if condition == 'nested_text' else {},
        {'Currency': {'._WndType': 'Text', '._Parent': 'Handle'}} if condition == 'second_item' else
        {'Inner': {'._WndType': 'Handle', '._Parent': 'Handle'}} if condition == 'nested_text' else {},
        enabled=condition != 'old_target', font_file=condition != 'no_ttf',
        text_name='Title/Overlay' if condition == 'bad_path' else 'Title')
    assert 'labelTransTarget' not in button
    assert any(c.get('_string') == 'Button' and c.get('__type__') == 'cc.Label' for c in builder.objects)
    assert any(w['code'] == 'hd_button_fonts_static' for w in builder.report['warnings'])
