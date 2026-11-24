import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import EXISTING_COMPONENT_TYPES
from test_visual import Resolver


def build(cfg, *, kind='WndCheckBox', parent='WndFrame', enabled=True, other_text=False):
    sections = {'Root': {'._WndType': parent},
                'Check': {'._Parent': 'Root', '._WndType': kind, **cfg},
                'Handle': {'._Parent': 'Check', '._WndType': 'Handle'},
                'Title': {'._Parent': 'Handle', '._WndType': 'Text', 'OrgText': '1', '$Text': 'check'}}
    if other_text:
        sections['Count'] = {'._Parent': 'Handle', '._WndType': 'Text'}
    schemes = {str(n): {'uuid': 'font-' + str(n), 'color': [n, n, n]} for n in range(1, 6)}
    report = {'warnings': []}
    assets = {'hdCapabilities': {'toggleFonts': enabled},
              'targetFontSchemes': {'schemes': schemes, 'colors': {}, 'rejected': {}}}
    builder = PrefabBuilder('Root', sections, report, Resolver(), font_uuid='font-1', visual_assets=assets)
    objects = builder.build()
    ext = next((o for o in objects if o.get('__type__') == 'cc.ButtonExt'), None)
    return builder, ext


def test_five_state_fonts_are_owned_by_the_toggle_extension():
    builder, ext = build({'UncheckFont': '1', 'CheckFont': '2', 'MouseOverFont': '3',
                          'MouseDownFont': '4', 'DisableFont': '5'})
    assert ext['node'] == {'__id__': builder.node_ids['Check']}
    assert ext['labelTransTarget'] == {'__id__': builder.node_ids['Title']}
    actual = {f: ext[f] for f in ('normalFontSchemeId', 'checkedNormalFontSchemeId', 'hoverFontSchemeId',
                                   'pressedFontSchemeId', 'disabledFontSchemeId')}
    assert list(actual.values()) == [1, 2, 3, 4, 5]
    assert not ext['stateSFXEnabled'] and ext['clickSound'] == ''
    assert 'cc.ButtonExt' in EXISTING_COMPONENT_TYPES
    assert builder.visual_bindings['Check']['toggleFonts']['schemeIds'] == actual
    assert 'normalFontSchemeId' not in next(o for o in builder.objects if o.get('__type__') == 'cc.Toggle')


def test_checked_font_can_be_the_only_configured_state():
    _, ext = build({'CheckFont': '2'})
    assert ext['checkedNormalFontSchemeId'] == 2 and ext['normalFontSchemeId'] == -1
    assert ext['hoverFontSchemeId'] == -1


@pytest.mark.parametrize('kwargs', [{'parent': 'WndCheckBox'}, {'parent': 'WndPage'}, {'parent': 'WndEdit'},
                                    {'kind': 'WndPage'}, {'enabled': False}, {'other_text': True}])
def test_ineligible_or_ambiguous_toggle_does_not_generate_an_extension(kwargs):
    builder, ext = build({'CheckFont': '2'}, **kwargs)
    assert ext is None
    if kwargs.get('kind') != 'WndPage':
        assert any(w['code'] == 'hd_toggle_fonts_static' for w in builder.report['warnings'])


def test_unavailable_checked_font_keeps_source_evidence():
    builder, ext = build({'UncheckFont': '1', 'CheckFont': '87'})
    assert ext is None
    binding = builder.visual_bindings['Check']['toggleFonts']
    assert binding['unmappedStates'] == {'CheckFont': 'Unverified scheme'}
    assert binding['source'] == {'UncheckFont': '1', 'CheckFont': '87'}
