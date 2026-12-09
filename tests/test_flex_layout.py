import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.hd_size_widget_graph import bind_size_widgets


def build(*, list_fields=None, item_fields=None, mismatched=False, margin_capable=False):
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
        visual_assets={'hdCapabilities': {'widgetSizeAnchor': True, 'layoutCellMargin': margin_capable}})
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


def test_dx_preserves_final_item_bottom_margin_and_keeps_size_widgets():
    nodes, report = build(margin_capable=True)
    for name in ('Value', 'Note'):
        assert nodes[name]['cc.LayoutCellMargin']['_N$marginBottom'] == 6
    assert nodes['List']['cc.Layout']['_resize'] == 0
    assert nodes['Note']['cc.Widget']['sizeAnchorWidth']
    assert nodes['Row']['cc.Widget']['sizeAnchorHeight']
    assert not any('lastItemBottomMargin' in warning for warning in report['warnings'])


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


def arranged_flex(*, container_type, justify, wrap, bounds, vertical=False, capable=True, margin_capable=False,
                  container_fields=None, child_fields=None, scroll_layout=None, source_axes=None):
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Options': {'._Parent': 'Root', '._WndType': container_type,
                    'Width': str(bounds[0][2]), 'Height': str(bounds[0][3]),
                    'JustifyContent': str(justify),
                    **({'Wrap': str(wrap)} if wrap is not None else {}),
                    'FlexDirection': '0' if vertical else '2', **(container_fields or {})},
    }
    item_type = 'WndButton' if container_type.startswith('Wnd') else 'Image'
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box))
             for name, box in zip(('Options', *(f'Item{i}' for i in range(1, len(bounds)))), bounds)}
    for name, rect in rects.items():
        if name != 'Options':
            sections[name] = {'._Parent': 'Options', '._WndType': item_type,
                              'Width': str(rect['w']), 'Height': str(rect['h']),
                              **((child_fields or {}).get(name, {}))}
    rects['Root'] = rects['Options']
    scroll_specs = None
    if scroll_layout:
        sections['Viewport'] = {'._Parent': 'Root', '._WndType': 'WndScroll',
                                'ScrollHandle': 'Options'}
        sections['Options']['._Parent'] = 'Viewport'
        rects['Viewport'] = rects['Options']
        scroll_specs = {'Viewport': {'content': 'Options', 'layout': scroll_layout}}
    facts = {name: {'status': 'final', 'rect': r, 'snapshot': 0,
                    'parentRect': rects.get(sections[name].get('._Parent')),
                    'sources': (source_axes or {}).get(name, {})} for name, r in rects.items()}
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, None, scroll_specs=scroll_specs,
                            layout_facts={'nodes': facts, 'snapshots': [{}], 'clipOwners': []},
                            visual_assets={'hdCapabilities': {'layoutArrangement': capable, 'layoutAutoLength': capable,
                                                              'layoutCellMargin': margin_capable}})
    objects = builder.build()
    option_node = objects[builder.node_ids['Options']]
    layouts = [objects[ref['__id__']] for ref in option_node['_components']
               if objects[ref['__id__']]['__type__'] == 'cc.Layout']
    return layouts, report['warnings'], builder.visual_bindings.get('Options', {})


@pytest.mark.parametrize('kind', ['WndFlexContainer', 'FlexHandle'])
def test_auto_length_wrap_measures_container_height(kind):
    boxes = [(0, 0, 100, 29), (2, 0, 48, 12), (52, 0, 48, 8), (2, 15, 48, 11)]
    layouts, _, bindings = arranged_flex(container_type=kind, justify=0, wrap=None, bounds=boxes,
        container_fields={'AutoLength': '1', 'FlexPaddingBottom': '-8'}, margin_capable=True,
        child_fields={f'Item{i}': {'FlexMarginLeft': '2', 'FlexMarginBottom': '3'} for i in (1, 2, 3)})
    layout, = layouts
    assert (layout['_N$layoutType'], layout['_N$startAxis'], layout['_resize']) == (3, 0, 1)
    assert layout['_N$paddingBottom'] == 0
    assert bindings['layoutArrangement']['maxInitialOffset'] == 0
    assert bindings['layoutArrangement']['autoLengthAxis'] == 'height'


def build_fixed_body_flex(*, body_fields=None, handle_align='0', declared=True):
    sections = {
        'Root': {'._WndType': 'WndFrame', 'Width': '500', 'Height': '120'},
        'Card': {'._Parent': 'Root', '._WndType': 'WndWindow', 'Width': '500', 'Height': '120',
                 'StretchAnchorDst': 'Flow', 'StretchAnchorArgs': 'true,0,true,20'},
        'Flow': {'._Parent': 'Card', '._WndType': 'WndFlexContainer', 'Width': '500', 'Height': '400',
                 'AutoLength': '1', 'FlexDirection': '2', 'Wrap': '1', 'JustifyContent': '1'},
        'Body': {'._Parent': 'Flow', '._WndType': 'WndWindow', 'Width': '367', 'Height': '0',
                 'StretchAnchorDst': ',', 'StretchAnchorArgs': 'true,0,true,0',
                 'FlexMarginTop': '20', 'FlexMarginBottom': '18', **(body_fields or {})},
        'BodyHandle': {'._Parent': 'Body', '._WndType': 'Handle', 'Width': '500', 'Height': '50',
                       'HandleType': '3', 'HAlign': handle_align, 'RowSpacing': '1', 'ExportToLua': 'bodyHandle'},
        'Options': {'._Parent': 'Flow', '._WndType': 'WndWindow', 'Width': '300', 'Height': '28'},
    }
    bounds = {'Root': (0, 0, 500, 120), 'Card': (0, 0, 500, 86), 'Flow': (0, 0, 500, 66),
              'Body': (66, 20, 367, 0), 'BodyHandle': (66, 20, 500, 50), 'Options': (100, 38, 300, 28)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in bounds.items()}
    facts = {name: {'status': 'final', 'snapshot': 0, 'rect': rect,
                    'parentRect': rects.get(sections[name].get('._Parent'))} for name, rect in rects.items()}
    report = {'warnings': []}
    if declared:
        facts['BodyHandle']['sources'] = {key: {'known': True, 'source': 'declared'} for key in ('width', 'height')}
    builder = PrefabBuilder('Root', sections, report, None,
        layout_facts={'nodes': facts, 'snapshots': [{}], 'clipOwners': []},
        visual_assets={'hdCapabilities': {'layoutArrangement': True, 'layoutAutoLength': True,
                                         'layoutCellMargin': True, 'widgetSizeAnchor': True}})
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report, flex_layouts=builder.flex_row_grids)
    bind_size_widgets(objects, sections, report, builder.size_anchors)
    nodes = {name: objects[index] for name, index in builder.node_ids.items()}
    components = {name: {objects[ref['__id__']]['__type__']: objects[ref['__id__']]
                         for ref in node['_components']} for name, node in nodes.items()}
    return nodes, components, objects, report, builder.visual_bindings


@pytest.mark.parametrize(('handle_align', 'direction'), [('0', 0), ('1', 2)])
def test_auto_length_flex_keeps_declared_handle_size(handle_align, direction):
    nodes, components, objects, report, bindings = build_fixed_body_flex(handle_align=handle_align)
    for name, children in [('Flow', ['Body', 'Options']), ('BodyHandle', [])]:
        layout = components[name]['cc.Layout']
        assert (layout['_N$layoutType'], layout['_N$startAxis']) == (3, 0)
        assert [objects[ref['__id__']]['_name'] for ref in nodes[name]['_children']] == children
    assert components['Flow']['cc.Layout']['_N$horizontalDirection'] == 2
    assert components['Flow']['cc.Layout']['_resize'] == 1
    assert nodes['Flow']['_anchorPoint']['y'] == 1
    assert components['BodyHandle']['cc.Layout']['_resize'] == 0
    assert nodes['BodyHandle']['_contentSize']['height'] == 50
    assert components['BodyHandle']['cc.Layout']['_N$horizontalDirection'] == direction
    assert components['BodyHandle']['cc.Layout']['_N$spacingY'] == 1
    assert nodes['BodyHandle']['_contentSize']['width'] == 500
    margin = components['Body']['cc.LayoutCellMargin']
    assert (margin['_N$marginTop'], margin['_N$marginBottom']) == (20, 18)
    assert bindings['Flow']['layoutCellMargin']['source'] == {
        'Body': {'FlexMarginTop': '20', 'FlexMarginBottom': '18'},
    }
    body = components['Body']['cc.Widget']
    assert body['_alignFlags'] == 0 and body['sizeAnchorWidth'] and body['sizeAnchorHeight']
    assert objects[body['sizeAnchorTarget']['__id__']] is nodes['BodyHandle']
    card = components['Card']['cc.Widget']
    assert card['sizeAnchorHeightOffset'] == 20
    assert objects[card['sizeAnchorTarget']['__id__']] is nodes['Flow']
    assert not any(w['code'] == 'container_mapping_requires_decision' and w['node'] == 'Flow'
                   for w in report['warnings'])


@pytest.mark.parametrize('options', [
    {'declared': False},
    {'handle_align': '2'},
    {'body_fields': {'AnchorDst': 'Flow', 'AnchorArgs': 'TOPLEFT,TOPLEFT,0,0'}},
])
def test_fixed_body_does_not_override_unverified_flex_rules(options):
    _, components, _, report, _ = build_fixed_body_flex(**options)
    assert 'cc.Layout' not in components['Flow']
    assert components['BodyHandle']['cc.Layout']['_resize'] == 0
    assert any(w['code'] == 'container_mapping_requires_decision' and w['node'] == 'Flow'
               for w in report['warnings'])


def test_auto_length_grid_accepts_a_measured_body_widget_and_populated_handle():
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Flow': {'._Parent': 'Root', '._WndType': 'WndFlexContainer', 'Width': '513', 'Height': '400',
                 'AutoLength': '1', 'Wrap': '1', 'JustifyContent': '1'},
        'Body': {'._Parent': 'Flow', '._WndType': 'WndWindow', 'Width': '514', 'Height': '100',
                 'StretchAnchorDst': ',', 'StretchAnchorArgs': 'true,0,true,0', 'FlexMarginBottom': '20'},
        'Handle': {'._Parent': 'Body', '._WndType': 'Handle', 'HandleType': '3', 'Width': '514', 'Height': '100',
                   'HAlign': '1', 'ContentVAlign': '1', 'RowSpacing': '5', 'ExportToLua': 'bodyHandle'},
        'Block': {'._Parent': 'Handle', '._WndType': 'Handle', 'HandleType': '3', 'Width': '514', 'Height': '70'},
        'Caption': {'._Parent': 'Handle', '._WndType': 'Text', 'HAlign': '1', 'MultiLine': '1', 'OrgText': '1',
                    '$Text': 'Caption', 'Width': '514', 'Height': '20'},
        'Spacer': {'._Parent': 'Flow', '._WndType': 'WndContainer', 'LockShowAndHide': '1'},
        'Options': {'._Parent': 'Flow', '._WndType': 'WndWindow'},
    }
    bounds = {'Root': (0, 0, 600, 300), 'Flow': (40, 50, 513, 168), 'Body': (39, 50, 514, 100),
              'Handle': (39, 60, 514, 100), 'Block': (39, 64.5, 514, 70), 'Caption': (184, 139.5, 224, 16),
              'Spacer': (39, 170, 514, 20), 'Options': (39, 170, 514, 48)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in bounds.items()}
    facts = {name: {'status': 'final', 'snapshot': int(name == 'Spacer'), 'rect': rect,
                    'parentRect': rects.get(sections[name].get('._Parent'))} for name, rect in rects.items()}
    facts['Flow']['status'] = 'parent-not-final'
    report = {'warnings': []}
    capabilities = dict.fromkeys(('layoutArrangement', 'layoutAutoLength', 'layoutCellMargin', 'widgetSizeAnchor',
                                  'labelResizeHeight'), True)
    builder = PrefabBuilder('Root', sections, report, None,
        layout_facts={'nodes': facts, 'snapshots': [{}], 'clipOwners': []},
        visual_assets={'hdCapabilities': capabilities}, visual_facts={'nodes': {'Caption': {'text': {
            'resolved': 'Caption', 'fontSize': 14, 'color': [255, 255, 255, 255], 'measurementKnown': True}}}},
        script_handle_heights={'Handle': {'container': 'Flow'}})
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report, flex_layouts=builder.flex_row_grids)
    bind_size_widgets(objects, sections, report, builder.size_anchors)
    nodes = {name: objects[index] for name, index in builder.node_ids.items()}
    components = {name: {objects[ref['__id__']]['__type__']: objects[ref['__id__']]
                         for ref in node['_components']} for name, node in nodes.items()}

    assert components['Flow']['cc.Layout']['_resize'] == 1
    assert builder.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] == 1
    assert any(w.get('node') == 'Flow' and w['code'] == 'hd_layout_initial_offset' for w in report['warnings'])
    body = components['Body']['cc.Widget']
    assert body['_alignFlags'] == 0 and body['sizeAnchorWidth'] and body['sizeAnchorHeight']
    assert objects[body['sizeAnchorTarget']['__id__']] is nodes['Handle']
    assert components['Body']['cc.LayoutCellMargin']['_N$marginBottom'] == 20
    assert not nodes['Spacer']['_active']
    assert components['Handle']['cc.Layout']['_resize'] == 0
    assert components['Handle']['cc.Layout']['_N$spacingY'] == 5
    assert components['Block']['cc.Layout']['_N$layoutType'] == 3
    assert components['Caption']['cc.Label']['_N$overflow'] == 3
    assert nodes['Caption']['_contentSize']['width'] == 514
    caption = components['Caption']['cc.Widget']
    assert caption['_alignFlags'] == 0 and caption['sizeAnchorWidth'] and not caption['sizeAnchorHeight']
    assert objects[caption['sizeAnchorTarget']['__id__']] is nodes['Handle']


@pytest.mark.parametrize(('width', 'known', 'mapped'), [(500, True, True), (501, True, False), (500, False, False)])
def test_zero_height_window_follows_fixed_handle_in_auto_height_row(width, known, mapped):
    sections = {
        'Flow': {'._WndType': 'WndFlexContainer', 'Width': '500', 'Height': '400',
                 'AutoLength': '1', 'Wrap': '1', 'JustifyContent': '1'},
        'Window': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': '367', 'Height': '0',
                   'StretchAnchorDst': ',', 'FlexMarginTop': '28', 'FlexMarginBottom': '8',
                   'StretchAnchorArgs': 'true,0,true,0'},
        'Items': {'._WndType': 'Handle', '._Parent': 'Window', 'Width': str(width), 'Height': '45',
                  'HandleType': '3', 'HAlign': '1'},
        'Item': {'._WndType': 'Box', '._Parent': 'Items', 'Width': '45', 'Height': '45'},
    }
    bounds = {'Flow': (0, 0, 500, 36), 'Window': (66, 28, 367, 0),
              'Items': (66, 28, width, 45), 'Item': (66 + (width - 45) / 2, 28, 45, 45)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in bounds.items()}
    facts = {name: {'status': 'final', 'snapshot': 0, 'rect': rect,
                    'parentRect': rects.get(sections[name].get('._Parent'))} for name, rect in rects.items()}
    facts['Items']['sources'] = {key: {'known': known, 'source': 'declared'} for key in ('width', 'height')}
    report = {'warnings': []}
    caps = dict.fromkeys(('layoutArrangement', 'layoutAutoLength', 'layoutCellMargin', 'widgetSizeAnchor'), True)
    builder = PrefabBuilder('Flow', sections, report, None, layout_facts={'nodes': facts, 'clipOwners': []},
                            visual_assets={'hdCapabilities': caps})
    objects = builder.build()
    layouts = {objects[c['node']['__id__']]['_name']: c for c in objects if c['__type__'] == 'cc.Layout'}
    assert layouts['Items']['_resize'] == 0
    assert ('Flow' in layouts) == mapped
    if mapped:
        assert layouts['Flow']['_resize'] == 1
        warning, = (w for w in report['warnings'] if w['code'] == 'hd_size_widget_initial_mismatch')
        assert (warning['node'], warning['target'], warning['sourceSize'], warning['targetSize']) == (
            'Window', 'Items', [367, 0], [500, 45])


def test_empty_auto_length_retains_padding_and_can_reflow():
    layouts, _, binding = arranged_flex(container_type='WndFlexContainer', justify=0, wrap=1,
        bounds=[(0, 0, 100, 7)], container_fields={'AutoLength': '1', 'FlexPaddingBottom': '7'})
    assert layouts[0]['_resize'] == 1 and binding['layoutArrangement']['autoLengthAxis'] == 'height'


@pytest.mark.parametrize('kind', ['FlexHandle', 'WndFlexContainer', 'WndList', 'WndTreeList'])
def test_column_auto_length_computes_width_and_preserves_height(kind):
    bounds = [(0, 0, 65, 50), (0, 0, 40, 30), (40, 0, 25, 30)]
    layouts, _, binding = arranged_flex(container_type=kind, justify=0, wrap=1, vertical=True, bounds=bounds,
                                         container_fields={'AutoLength': '1'})
    layout, = layouts
    assert (layout['_N$startAxis'], layout['_resize'], layout['_N$horizontalDirection']) == (1, 1, 2)
    assert binding['layoutArrangement']['autoLengthAxis'] == 'width'


@pytest.mark.parametrize('extent', [30, 81])
def test_single_no_wrap_overflow_remains_one_column(extent):
    layouts, _, binding = arranged_flex(container_type='WndList', justify=0, wrap=0, vertical=True,
        bounds=[(0, 0, 40, 50), (0, 0, 40, extent)], container_fields={'AutoLength': '1'})
    assert len(layouts) == 1
    assert binding['layoutArrangement']['singleBandChildren'] == ['Item1']


@pytest.mark.parametrize('second,expected', [(20, True), (21, False)])
def test_nowrap_checks_all_declared_children_even_when_hidden(second, expected):
    layouts, warnings, _ = arranged_flex(container_type='WndList', justify=0, wrap=0, vertical=True,
        bounds=[(0, 0, 40, 50), (0, 0, 40, 30), (0, 30, 20, second)],
        child_fields={'Item2': {'LockShowAndHide': '1'}}, container_fields={'AutoLength': '1'})
    assert bool(layouts) == expected
    if not expected:
        assert any('Wrap=0' in w.get('reason', '') for w in warnings)


@pytest.mark.parametrize('level,mapped', [(0, True), (1, False)])
def test_tree_list_only_maps_independent_levels(level, mapped):
    fields = {k: {'._WndType': 'WndTreeNode', 'Level': str(v)} for k, v in [('Item1', 0), ('Item2', level)]}
    layouts, warnings, _ = arranged_flex(container_type='WndTreeList', justify=0, wrap=1, vertical=True,
        bounds=[(0, 0, 40, 50), (0, 0, 40, 20), (0, 20, 40, 20)],
        container_fields={'AutoLength': '1'}, child_fields=fields)
    assert bool(layouts) == mapped
    if not mapped:
        assert any(w.get('treeNodes', {}).get('Item2') == {'Level': '1'} for w in warnings)


@pytest.mark.parametrize('fields,reason', [
    ({'StretchAnchorDst': 'Root', 'StretchAnchorArgs': 'false,0,true,0'}, '尺寸挂靠'),
    ({'PivotRotate': '.5'}, '轴心'), ({'FlexMaxHeight': '10'}, '尺寸限制'),
])
def test_auto_length_conflicts_preserve_source(fields, reason):
    layouts, warnings, _ = arranged_flex(container_type='WndFlexContainer', justify=0, wrap=1,
        bounds=[(0, 0, 100, 20), (0, 0, 50, 20)], container_fields={'AutoLength': '1', **fields})
    assert not layouts
    conflict, = (w for w in warnings if w.get('node') == 'Options' and 'source' in w)
    assert reason in conflict['reason'] and fields.items() <= conflict['source'].items()


def test_inferred_scroll_content_keeps_scrollview_size_authority():
    sections = {
        'View': {'._WndType': 'WndScroll', 'Width': '100', 'Height': '50'},
        'Items': {'._WndType': 'WndFlexContainer', '._Parent': 'View',
                  'AutoLength': '1', 'Width': '100', 'Height': '20'},
    }
    report = {'warnings': []}
    builder = PrefabBuilder('View', sections, report, None, visual_assets={'hdCapabilities': {
        'layoutArrangement': True, 'layoutAutoLength': True}})
    objects = builder.build()
    scroll, = (o for o in objects if o['__type__'] == 'cc.ScrollView')
    assert scroll['_N$content'] == {'__id__': builder.node_ids['Items']}
    assert all(o['__type__'] != 'cc.Layout' for o in objects)
    assert any('ScrollView' in w.get('reason', '') and w.get('node') == 'Items' for w in report['warnings'])


@pytest.mark.parametrize(('container_type', 'justify', 'wrap', 'vertical', 'bounds', 'expected', 'delta'), [
    ('WndFlexContainer', 4, None, False,
     [(0, 0, 514, 48), (80, 0, 98, 32), (337, 0, 98, 32)], (3, 0, 0, 1, 1, 0), .5),
    ('WndFlexContainer', 4, None, False,
     [(0, 0, 300, 28), (6, 0, 88, 28), (106, 0, 88, 28), (206, 0, 88, 28),
      (31, 28, 88, 28), (181, 28, 88, 28)], (3, 0, 0, 1, 1, 0), None),
    ('FlexHandle', 1, 1, False,
     [(0, 0, 300, 80), (18, 0, 88, 28), (106, 0, 88, 28), (194, 0, 88, 28),
      (62, 28, 88, 28), (150, 28, 88, 28)], (3, 0, 2, 1, 0, 0), None),
    ('FlexHandle', 4, 0, True,
     [(0, 0, 48, 514), (0, 80, 32, 98), (0, 337, 32, 98)], (2, 1, 0, 1, 0, 1), .5),
])
def test_dx_flex_arrangement(container_type, justify, wrap, vertical, bounds, expected, delta):
    layouts, warnings, bindings = arranged_flex(container_type=container_type, justify=justify, wrap=wrap,
                                                vertical=vertical, bounds=bounds)
    layout, = layouts
    assert layout['_resize'] == 0
    assert tuple(layout.get('_N$' + key, 0) for key in
                 ('layoutType', 'startAxis', 'horizontalDirection', 'verticalDirection',
                  'spacingModeX', 'spacingModeY')) == expected
    assert bindings['layoutArrangement']['source']['JustifyContent'] == str(justify)
    deltas = [warning['maxPositionDelta'] for warning in warnings if warning['code'] == 'hd_flex_layout_rounding']
    assert deltas == ([] if delta is None else [delta])
    assert not any(warning['code'] == 'container_mapping_requires_decision' and warning['node'] == 'Options'
                   for warning in warnings)


def test_dx_flex_arrangement_skips_initially_hidden_items():
    layouts, _, bindings = arranged_flex(container_type='WndFlexContainer', justify=4, wrap=1,
                                         bounds=[(0, 0, 514, 48), (208, 0, 98, 32), (0, 0, 98, 32)],
                                         child_fields={'Item2': {'LockShowAndHide': '1'}})
    layout, = layouts
    assert layout['_N$spacingModeX'] == 1
    assert bindings['layoutArrangement']['source']['JustifyContent'] == '4'


@pytest.mark.parametrize(('container_type', 'justify', 'wrap', 'expected_type'), [
    ('WndFlexContainer', 4, 0, 1), ('FlexHandle', 1, 1, 3), ('FlexHandle', 0, 1, 3),
])
def test_empty_flex_preserves_declared_layout(container_type, justify, wrap, expected_type):
    layouts, warnings, _ = arranged_flex(container_type=container_type, justify=justify, wrap=wrap,
                                         bounds=[(0, 0, 300, 80)])
    layout, = layouts
    assert layout['_enabled'] and layout['_N$layoutType'] == expected_type
    assert not any(w['code'] == 'container_mapping_requires_decision' for w in warnings)


def test_plain_flex_with_only_hidden_items_waits_for_them_to_be_shown():
    layouts, _, _ = arranged_flex(container_type='FlexHandle', justify=0, wrap=1,
        bounds=[(0, 0, 300, 80), (75, 50, 40, 20)], child_fields={'Item1': {'LockShowAndHide': '1'}})
    layout, = layouts
    assert layout['_enabled'] and layout['_N$layoutType'] == 3


def test_dx_grid_keeps_margins_when_items_start_hidden():
    layouts, _, bindings = arranged_flex(container_type='FlexHandle', justify=0, wrap=1, margin_capable=True,
        bounds=[(0, 0, 70, 70), (0, 0, 35, 20)],
        child_fields={'Item1': {'LockShowAndHide': '1', 'FlexMarginLeft': '3', 'FlexMarginBottom': '5'}})
    layout, = layouts
    assert layout['_enabled'] and layout['_N$layoutType'] == 3
    margin = bindings['layoutCellMargin']
    assert margin['target'] == {'Item1': {'Left': 3, 'Bottom': 5}}
    assert margin['maxInitialOffset'] is None


@pytest.mark.parametrize(('raw', 'justify', 'capability', 'x', 'reason'), [
    ('-1', 0, True, 0, '旧端自动边距'),
    ('inf', 0, True, 0, '有限'),
    ('1e100', 0, True, 0, '外边距'),
    ('5', 4, True, 5, '关闭自动均分'),
    ('5', 0, False, 5, 'FlexMarginLeft'),
    ('5', 0, True, 3, '换行结果不同'),
])
def test_ineligible_cell_margin_preserves_source_and_static_layout(raw, justify, capability, x, reason):
    layouts, warnings, bindings = arranged_flex(container_type='FlexHandle', justify=justify, wrap=1,
        margin_capable=capability, bounds=[(0, 0, 70, 70), (x, 0, 35, 20)],
        child_fields={'Item1': {'FlexMarginLeft': raw}})
    assert not layouts and 'layoutCellMargin' not in bindings
    warning, = [w for w in warnings if w['code'] == 'container_mapping_requires_decision']
    assert reason in warning['reason']
    assert warning['childMargins'] == {'Item1': {'FlexMarginLeft': raw}}


def test_dx_flex_reports_initial_offset_separately_from_rounding():
    layouts, warnings, bindings = arranged_flex(container_type='FlexHandle', justify=4, wrap=1,
        bounds=[(0, 0, 514, 48), (82, 0, 98, 32), (337, 0, 98, 32)])
    layout, = layouts
    assert layout['_enabled'] and layout['_N$spacingModeX'] == 1
    assert bindings['layoutArrangement']['maxInitialOffset'] == 2.5
    assert any(w['code'] == 'hd_layout_initial_offset' for w in warnings)
    assert not any(w['code'] == 'hd_flex_layout_rounding' for w in warnings)


@pytest.mark.parametrize('options', [
    {'capable': False},
    {'capable': False, 'container_type': 'WndFlexContainer'},
    {'container_fields': {'AutoLength': '1'}},
    {'container_fields': {'Direction': '2'}},
    {'container_fields': {'AlignItems': '2'}},
    {'container_fields': {'Wrap': '2'}},
    {'child_fields': {'Item1': {'FlexMarginLeft': '5'}}},
    {'child_fields': {'Item1': {'FlexShrink': '1'}}},
    {'source_axes': {'Item1': {'x': {'known': True, 'source': 'anchor', 'target': 'Options'}}}},
    {'container_type': 'WndFlexContainer', 'justify': 5},
])
def test_dx_flex_arrangement_preserves_ineligible_source(options):
    defaults = {'container_type': 'FlexHandle', 'justify': 4, 'wrap': 1,
                'bounds': [(0, 0, 514, 48), (80, 0, 98, 32), (337, 0, 98, 32)]}
    layouts, warnings, bindings = arranged_flex(**(defaults | options))
    assert layouts == []
    assert 'layoutArrangement' not in bindings
    report, = [warning for warning in warnings if warning['code'] == 'container_mapping_requires_decision']
    assert report['source']['JustifyContent'] == str(options.get('justify', 4)) and report['reason']


def test_explicit_scroll_layout_takes_precedence_over_dx_flex_arrangement():
    layouts, warnings, bindings = arranged_flex(container_type='FlexHandle', justify=4, wrap=1,
                                                bounds=[(0, 0, 514, 48), (80, 0, 98, 32), (337, 0, 98, 32)],
                                                scroll_layout='horizontal')
    layout, = layouts
    assert layout['_N$layoutType'] == 1 and not layout.get('_N$spacingModeX')
    assert 'layoutArrangement' not in bindings
    report, = [warning for warning in warnings if warning['code'] == 'container_mapping_requires_decision']
    assert report['source']['JustifyContent'] == '4' and '滚动' in report['reason']


@pytest.mark.parametrize('container_type', ['FlexHandle', 'WndFlexContainer'])
@pytest.mark.parametrize('vertical', [False, True])
@pytest.mark.parametrize('wrap', [0, None])
def test_start_alignment_preserves_axis_and_default_wrap(container_type, vertical, wrap):
    boxes = [(0, 0, 70, 70), (3, 4, 30, 30)]
    layouts, warnings, _ = arranged_flex(container_type=container_type, justify=0, vertical=vertical,
        wrap=wrap, bounds=boxes, container_fields={'FlexPaddingLeft': '3', 'FlexPaddingTop': '4'})
    layout, = layouts
    assert layout['_N$layoutType'] == (3 if wrap is None else (2 if vertical else 1))
    assert layout['_N$startAxis'] == int(vertical)
    assert layout['_resize'] == 0 and not layout.get('_N$spacingModeX') and not layout.get('_N$spacingModeY')
    assert not any(w['code'] == 'container_mapping_requires_decision' for w in warnings)


@pytest.mark.parametrize('vertical', [False, True])
def test_centered_grid_counts_asymmetric_margins_on_both_axes(vertical):
    # Two 40-pixel footprints exactly fill the first line. The last cell centers alone.
    boxes = [(0, 0, 80, 80), (3, 2, 30, 10), (41, 5, 37, 12), (30, 23, 20, 8)]
    margins = [(3, 2, 7, 4), (1, 5, 2, 3), (0, 3, 0, 1)]
    if vertical:
        boxes = [(y, x, h, w) for x, y, w, h in boxes]
        margins = [(t, l, b, r) for l, t, r, b in margins]
    children = {f'Item{i}': {'FlexMargin' + edge: str(value)
                             for edge, value in zip(('Left', 'Top', 'Right', 'Bottom'), cell)}
                for i, cell in enumerate(margins, 1)}
    layouts, _, bindings = arranged_flex(container_type='WndFlexContainer', justify=1, wrap=1, vertical=vertical,
        bounds=boxes, child_fields=children, margin_capable=True)
    assert layouts[0]['_resize'] == 0
    assert layouts[0]['_N$verticalDirection' if vertical else '_N$horizontalDirection'] == 2
    assert bindings['layoutCellMargin']['maxInitialOffset'] == 0
    assert set(bindings['layoutCellMargin']['target']) == set(children)


@pytest.mark.parametrize('vertical', [False, True])
def test_linear_flex_proves_equal_shares_including_yoga_edge_rounding(vertical):
    boxes = [(0, 0, 101, 80), (2, 0, 50, 20), (52, 0, 49, 20)]
    if vertical:
        boxes = [(y, x, h, w) for x, y, w, h in boxes]
    dimension = 'Height' if vertical else 'Width'
    fields = {dimension: '35', 'FlexBasis': '0', 'FlexGrow': '1', 'FlexShrink': '1'}
    layouts, _, bindings = arranged_flex(container_type='FlexHandle', justify=0, wrap=0, vertical=vertical,
        bounds=boxes, container_fields={'FlexPaddingTop' if vertical else 'FlexPaddingLeft': '2'},
        child_fields={'Item1': fields, 'Item2': fields})
    assert layouts[0]['_resize'] == 2
    assert bindings['layoutArrangement']['maxInitialOffset'] == .5
    assert bindings['layoutArrangement']['childSizing']['Item1'][dimension] == '35'


def test_explicit_basis_can_prove_equal_shares_despite_different_authored_widths():
    fields = {'FlexBasis': '25', 'FlexGrow': '2', 'FlexShrink': '1'}
    options = dict(container_type='WndFlexContainer', justify=1, wrap=0,
                   child_fields={'Item1': fields | {'Width': '60'}, 'Item2': fields | {'Width': '100'}})
    layouts, _, _ = arranged_flex(**options, bounds=[(0, 0, 300, 40), (0, 0, 150, 20), (150, 0, 150, 20)])
    assert layouts[0]['_resize'] == 2
    layouts, warnings, _ = arranged_flex(**options, bounds=[(0, 0, 300, 40), (0, 0, 147, 20), (150, 0, 150, 20)])
    assert not layouts and any(w['code'] == 'container_mapping_requires_decision' for w in warnings)


@pytest.mark.parametrize('changes,wrap', [
    ({'Width': '40'}, 0), ({'FlexShrink': '0'}, 0), ({'FlexGrow': '2'}, 0),
    ({'FlexGrow': '.5'}, 0), ({'FlexMinWidth': '20'}, 0), ({'AspectRatio': '2'}, 0),
    ({'AutoSize': '1'}, 0), ({'LockShowAndHide': '1', 'FlexGrow': '0'}, 0), ({}, 1),
])
def test_equal_initial_sizes_alone_do_not_enable_children(changes, wrap):
    fields = {'Width': '35', 'FlexGrow': '1', 'FlexShrink': '1'}
    layouts, warnings, _ = arranged_flex(container_type='FlexHandle', justify=0, wrap=wrap,
        bounds=[(0, 0, 100, 40), (0, 0, 50, 20), (50, 0, 50, 20)],
        child_fields={'Item1': fields, 'Item2': fields | changes})
    assert not layouts
    assert any(w['code'] == 'container_mapping_requires_decision' and 'childSizing' in w for w in warnings)


@pytest.mark.parametrize('justify,wrap,margin,y', [(0, 0, None, 5), (1, 0, 4, 0), (1, 1, 4, 0)])
def test_unverified_cross_axis_or_margin_keeps_static_layout(justify, wrap, margin, y):
    layouts, warnings, _ = arranged_flex(container_type='FlexHandle', justify=justify, wrap=wrap,
        bounds=[(0, 0, 100, 40), (0, y, 20, 20)], margin_capable=True,
        child_fields={'Item1': {'FlexMarginLeft': str(margin)} if margin else {}})
    assert not layouts and any(w['code'] == 'container_mapping_requires_decision' for w in warnings)
