import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import simplify
from test_visual import Resolver


NORMAL = '0367ddad-800f-43e1-84af-0c19d206589f'
HOVER = 'e80d2723-e567-41ba-b981-98feb0bce197'


def build(button=None, text=None, extra=None, *, enabled=True, font_file=True, text_name='Title', button_touch=False):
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
    assets = {'images': {}, 'hdCapabilities': {'buttonFonts': enabled, 'buttonTouch': button_touch},
              'targetFontSchemes': {'schemes': styles, 'rejected': {'999': 'Not in target table'}},
              'fonts': {}, 'fontStyles': {}}
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), visual_assets=assets,
                            font_uuid=NORMAL if font_file else None)
    builder.build()
    return builder, next(c for c in builder.objects if c.get('__type__') == 'cc.Button')


@pytest.mark.parametrize('button_touch', [True, False])
def test_button_extension_is_added_only_to_the_native_button(button_touch):
    builder, _ = build(
        {'._Parent': 'Toggle', 'Image': 'ui/Image/close.png', 'Width': '22', 'Height': '22'},
        extra={
            'Toggle': {'._WndType': 'WndCheckBox', '._Parent': 'Root'},
            'HitArea': {'._WndType': 'Handle', '._Parent': 'Btn', 'Width': '40', 'Height': '40', 'EventID': '784'},
        },
        button_touch=button_touch,
    )
    owner_id = builder.node_ids['Btn']
    owner = builder.objects[owner_id]
    hit_area = builder.objects[builder.node_ids['HitArea']]
    owner_components = {builder.objects[ref['__id__']]['__type__']: builder.objects[ref['__id__']]
                        for ref in owner['_components']}
    hit_components = {builder.objects[ref['__id__']]['__type__'] for ref in hit_area['_components']}

    assert ('cc.ButtonExt' in owner_components) is button_touch
    assert hit_components.isdisjoint({'cc.Button', 'cc.ButtonExt'})
    assert hit_area['_parent'] == {'__id__': owner_id}
    assert (owner['_contentSize']['width'], owner['_contentSize']['height']) == (22, 22)
    assert (hit_area['_contentSize']['width'], hit_area['_contentSize']['height']) == (40, 40)
    assert owner_components.keys().isdisjoint({'cc.Sprite', 'cc.SpriteExt'})
    background = builder.objects[owner_components['cc.Button']['_N$target']['__id__']]
    assert background['_name'] == 'Image_Btn' and background['_parent'] == {'__id__': owner_id}
    assert builder.objects[background['_components'][0]['__id__']]['_spriteFrame']['__uuid__'] == 'frame-0-slice-0'
    assert builder.visual_bindings['HitArea']['itemEvents']['sourceEventID'] == 784
    if button_touch:
        extension = owner_components['cc.ButtonExt']
        assert extension['node'] == {'__id__': owner_id}
        assert extension['clickSound'] == ''
        assert extension['spriteTransTarget'] is None and extension.get('labelTransTarget') is None


def test_root_button_keeps_button_dispatch_when_only_touch_extension_is_supported():
    sections = {'Root': {'._WndType': 'WndButton', 'Image': 'ui/Image/close.png', 'Width': '22', 'Height': '22'}}
    builder = PrefabBuilder('Root', sections, {'warnings': []}, Resolver(),
                            visual_assets={'hdCapabilities': {'buttonTouch': True}})
    objects = builder.build()
    root = objects[builder.node_ids['Root']]
    components = [objects[ref['__id__']] for ref in root['_components']]
    assert [component['__type__'] for component in components] == ['cc.Button', 'cc.ButtonExt']
    background = objects[components[0]['_N$target']['__id__']]
    assert background['_name'] == 'Image_Btn'
    assert background['_parent'] == {'__id__': builder.node_ids['Root']}
    assert objects[background['_components'][0]['__id__']]['_spriteFrame']['__uuid__'] == 'frame-0-slice-0'


@pytest.mark.parametrize('interactive_text', [False, True])
def test_native_button_state_fonts_and_colors_survive_handle_folding(interactive_text):
    builder, button = build({'NormalFont': '22', 'MouseOverFont': '31'},
                            {'EventID': '1'} if interactive_text else {},
                            button_touch=True)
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
