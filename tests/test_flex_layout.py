import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.hd_size_widget_graph import bind_size_widgets


def build(*, list_fields=None, item_fields=None, mismatched=False):
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'List': {'._Parent': 'Root', '._WndType': 'FlexHandle', 'Width': '101', 'Height': '80',
                 'FlexPaddingLeft': '1', **(list_fields or {})},
        'Row': {'._Parent': 'List', '._WndType': 'FlexHandle', 'Width': '50', 'Height': '20',
                'StretchAnchorDst': 'Title', 'StretchAnchorArgs': 'false,0,true,10'},
        'Title': {'._Parent': 'Row', '._WndType': 'Text', 'AutoSize': '1', 'OrgText': '1', '$Text': 'A'},
        'Value': {'._Parent': 'Row', '._WndType': 'Text', 'AutoSize': '1', 'FlexMarginBottom': '6'},
        'Side': {'._Parent': 'List', '._WndType': 'Image', **(item_fields or {})},
        'Note': {'._Parent': 'List', '._WndType': 'Text', 'Width': '75', 'Height': '35',
                 'AutoSize': '0', 'MultiLine': '1', 'FlexMarginBottom': '6',
                 'StretchAnchorDst': '../Row', 'StretchAnchorArgs': 'true,25,false,0'},
    }
    bounds = {'Root': (0, 0, 101, 80), 'List': (0, 0, 101, 80), 'Row': (1, 0, 50, 20),
              'Title': (1, 0, 10, 10), 'Value': (11, 0, 12, 10), 'Side': (51, 0, 50, 17),
              'Note': (1, 22 if mismatched else 20, 75, 35)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in bounds.items()}
    facts = {name: {'status': 'final', 'rect': r, 'parentRect': rects.get(sections[name].get('._Parent'))}
             for name, r in rects.items()}
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, None,
        layout_facts={'nodes': facts, 'snapshots': [{}], 'clipOwners': []},
        visual_assets={'hdCapabilities': {'widgetSizeAnchor': True}})
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report)
    bind_size_widgets(objects, sections, report, builder.size_anchors)
    components = {name: {component['__type__']: component for ref in objects[i]['_components']
                         for component in [objects[ref['__id__']]]} for name, i in builder.node_ids.items()}
    return components, report


def test_flex_grids_preserve_wrap_footprints_and_independent_size_widgets():
    nodes, _ = build()
    for name in ('List', 'Row'):
        layout = nodes[name]['cc.Layout']
        assert (layout['_N$layoutType'], layout['_N$startAxis'], layout['_resize']) == (3, 0, 0)
        assert (layout['_N$horizontalDirection'], layout['_N$verticalDirection']) == (0, 1)
    assert nodes['List']['cc.Layout']['_N$paddingLeft'] == 1
    assert nodes['Value']['cc.Label']['_N$overflow'] == 0
    assert 'cc.Widget' not in nodes['Value']
    assert nodes['Note']['cc.Label']['_N$overflow'] == 1 and nodes['Note']['cc.Label']['_enableWrapText']
    for name, axis, offset in (('Row', 'Height', 10), ('Note', 'Width', 25)):
        widget = nodes[name]['cc.Widget']
        assert widget['_alignFlags'] == 0 and widget['sizeAnchor' + axis]
        assert widget['sizeAnchor' + axis + 'Offset'] == offset


@pytest.mark.parametrize('options', [
    {'list_fields': {'JustifyContent': '1'}}, {'list_fields': {'AutoLength': '1'}},
    {'list_fields': {'Wrap': '0'}}, {'list_fields': {'FlexDirection': '0'}},
    {'list_fields': {'Direction': '2'}}, {'list_fields': {'FlexMaxWidth': '90'}},
    {'list_fields': {'FlexPaddingRight': '60'}}, {'item_fields': {'FlexGrow': '1'}},
    {'item_fields': {'FlexMarginBottom': '6'}}, {'mismatched': True},
])
def test_unsupported_flex_keeps_static_layout_and_reports_reason(options):
    nodes, report = build(**options)
    assert 'cc.Layout' not in nodes['List']
    assert any(w['node'] == 'List' and w['code'] == 'container_mapping_requires_decision'
               and w['reason'] for w in report['warnings'] if 'node' in w)
