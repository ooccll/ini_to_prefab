import pytest

from ini_to_prefab.core import add_position_widgets
from ini_to_prefab.hd_size_widget_graph import bind_size_widgets
from ini_to_prefab.planning import simplify, symbolic_plan
from ini_to_prefab.toolkit import call_json
from test_native_mapping import build


HD = {'hdCapabilities': {'layoutArrangement': True}}


def scene(count=2, *, width=310, height=40, w=112, h=36, **options):
    return {
        'Group': {'._WndType': 'WndContainer', '._Parent': 'Root', 'ContainerType': '1',
                  'Width': str(width), 'Height': str(height), 'HAlign': '1', **options},
        'Art': {'._WndType': 'Handle', '._Parent': 'Group', 'HandleType': '0',
                'Width': '0', 'Height': '0', 'Left': '-7', 'Top': '-192'},
        **{f'Item{i}': {'._WndType': 'WndCheckBox', '._Parent': 'Group',
                       'Width': str(w), 'Height': str(h)} for i in range(count)},
    }


def grid(objects):
    layout, = [o for o in objects if o['__type__'] == 'cc.Layout']
    return layout, objects[layout['node']['__id__']]


@pytest.mark.parametrize('count', [0, 1, 12])
def test_vertical_scroll_grid_grows_from_top_and_preserves_item_positions(count):
    sections = scene(count, width=440, height=238, w=218, h=50, HAlign='0')
    del sections['Art']
    root = {'._WndType': 'WndScroll', 'Width': '456', 'Height': '238'}
    _, original, _ = build(sections, root=root)
    builder, objects, _ = build(sections, root={**root, 'ScrollContainer': 'Group'})
    layout, content = grid(objects)
    assert layout['_resize'] == builder.visual_bindings['Group']['layoutArrangement']['target']['resize'] == 1
    assert content['_anchorPoint']['y'] == 1
    assert content['_trs']['array'][:2] == [-8, 119]
    old_layout, old_content = grid(original)
    assert old_layout['_resize'] == 0 and old_content['_anchorPoint']['y'] == 0.5
    for ref in content['_children']:
        child = ref['__id__']
        assert objects[child]['_trs']['array'][1] + 119 == original[child]['_trs']['array'][1]


@pytest.mark.parametrize('kind,anchor', [('1', 0), ('2', 0), ('3', 1), ('4', 1)])
@pytest.mark.parametrize('count', [0, 6])
def test_horizontal_grid_pins_leading_edge_and_preserves_positions(kind, anchor, count):
    sections = scene(count, width=300, height=80, Column='1', ContainerType=kind,
                     HAlign='0', PivotX='0.25', PivotY='0.75', Left='10')
    del sections['Art']
    root = {'._WndType': 'WndScroll', 'Width': '320', 'Height': '80', 'HorScrollBar': 'Track'}
    assets = {'hdCapabilities': {'interactiveScrollbar': True}}
    _, before, _ = build(sections, root=root, visual_assets=assets)
    builder, objects, _ = build(sections, root={**root, 'ScrollContainer': 'Group'}, visual_assets=assets)
    layout, content = grid(objects)
    assert layout['_resize'] == builder.visual_bindings['Group']['layoutArrangement']['target']['resize'] == 1
    assert layout['_N$startAxis'] == 1 and layout['_N$horizontalDirection'] == anchor
    assert content['_anchorPoint']['x'] == anchor and content['_anchorPoint']['y'] == 0.25
    assert content['_trs']['array'][:2] == [300 * anchor - 150, -20]
    old_layout, original = grid(before)
    assert old_layout['_resize'] == 0 and original['_anchorPoint']['x'] == 0.25
    for ref in content['_children']:
        child = ref['__id__']
        for axis in (0, 1):
            assert (content['_trs']['array'][axis] + objects[child]['_trs']['array'][axis]
                    == original['_trs']['array'][axis] + before[child]['_trs']['array'][axis])


def test_horizontal_grid_compensates_rotated_scaled_origin():
    sections = scene(1, width=200, Column='1', HAlign='0', PivotRotate='1.5707963267948966',
                     PivotScaleX='2')
    del sections['Art']
    root = {'._WndType': 'WndScroll', 'Horizontal': '1', 'Width': '200', 'Height': '40'}
    _, objects, _ = build(sections, root={**root, 'ScrollContainer': 'Group'})
    _, content = grid(objects)
    assert content['_trs']['array'][:2] == pytest.approx([0, 200])
    assert objects[content['_children'][0]['__id__']]['_trs']['array'][0] == 56


def test_centered_horizontal_grid_keeps_center_origin():
    sections = scene(Column='1', HAlign='1')
    del sections['Art']
    _, objects, _ = build(sections, visual_assets=HD,
                          root={'._WndType': 'WndScroll', 'Horizontal': '1', 'ScrollContainer': 'Group'})
    layout, content = grid(objects)
    assert layout['_N$horizontalDirection'] == 2
    assert layout['_resize'] == 0 and content['_anchorPoint']['x'] == 0.5


def test_explicit_horizontal_layout_pins_left_edge():
    sections = scene()
    del sections['Art']
    _, objects, _ = build(sections, root={'._WndType': 'WndScroll', 'Horizontal': '1'},
                          scroll_specs={'Root': {'content': 'Group', 'layout': 'horizontal'}})
    layout, content = grid(objects)
    assert layout['_N$layoutType'] == 1 and layout['_resize'] == 1
    assert content['_anchorPoint']['x'] == 0


@pytest.mark.parametrize('scroll,group', [
    ({'Horizontal': '1'}, {}), ({}, {'Column': '1'}), ({}, {'ContainerType': '2'}),
    ({'VerScrollBar': 'V', 'HorScrollBar': 'H'}, {}),
    ({'VerScrollBar': 'V', 'HorScrollBar': 'H'}, {'Column': '1'}),
])
def test_other_scroll_directions_keep_fixed_grid(scroll, group):
    sections = scene(**group)
    del sections['Art']
    _, objects, _ = build(sections, root={'._WndType': 'WndScroll', 'ScrollContainer': 'Group', **scroll},
                          visual_assets={'hdCapabilities': {'interactiveScrollbar': True}})
    layout, content = grid(objects)
    assert layout['_resize'] == 0 and content['_anchorPoint']['y'] == content['_anchorPoint']['x'] == 0.5


def test_handle_is_separate_and_keeps_its_coordinates_and_identity():
    sections = scene()
    builder, objects, report = build(sections, visual_assets=HD)
    owner = objects[builder.node_ids['Group']]
    layout, layer = grid(objects)
    assert layout['_N$layoutType'] == 3 and layout['_resize'] == 0
    assert (layout['_N$horizontalDirection'], layout['_N$verticalDirection']) == (2, 1)
    assert layer['_contentSize'] == owner['_contentSize'] == layout['_layoutSize']
    assert layer['_trs']['array'][:2] == [0, 0]
    assert [objects[r['__id__']]['_name'] for r in owner['_children']] == ['Art', 'Layout']
    assert [objects[r['__id__']]['_name'] for r in layer['_children']] == ['Item0', 'Item1']
    assert objects[builder.node_ids['Art']]['_trs']['array'][:2] == [-162, 212]
    widget, = [objects[r['__id__']] for r in layer['_components']
               if objects[r['__id__']]['__type__'] == 'cc.Widget']
    assert widget['_alignFlags'] == 45 and widget['_target'] == layer['_parent']
    mapping = builder.visual_bindings['Group']['windowLayout']
    assert mapping['decorations'] == ['Art'] and mapping['targetPaths']['Item0'] == 'Layout/Item0'
    with pytest.raises(ValueError, match='独立 Handle'):
        simplify(objects, {'sections': builder.sections, 'lua': {'evidence': []}},
                 {'collapseHandles': [{'section': 'Art', 'luaReviewed': True, 'reason': 'test'}]})
    positioning = add_position_widgets(objects, builder.sections, 'Root', report)
    modes = {row['node']: row['mode'] for row in positioning['nodes']}
    assert modes['Item0'] == modes['Item1'] == 'component_controlled'
    assert modes['Art'] == 'widget_left_top'
    graph = symbolic_plan(objects, 'test')
    item = next(n for n in graph['nodes'] if n['name'] == 'Item0')
    assert item['key'] == 'n/source/Item0' and item['parent'] == 'n/internal/Group/wnd-container-layout'


@pytest.mark.parametrize('kind', ['1', '2', '3', '4'])
@pytest.mark.parametrize('column', ['0', '1'])
def test_auto_size_and_reverse_directions_keep_the_layout(kind, column):
    _, objects, _ = build(scene(ContainerType=kind, Column=column, AutoSize='1', HAlign='0'))
    layout, layer = grid(objects)
    assert layer['_name'] == 'Layout'
    assert layout['_N$startAxis'] == int(column)
    assert layout['_N$horizontalDirection'] == int(kind in ('3', '4'))
    assert layout['_N$verticalDirection'] == int(kind in ('1', '3'))
    assert layout['_resize'] == 0


def test_manual_is_untouched_and_empty_or_hidden_window_flows_remain_dynamic():
    sections = scene(0, ContainerType='0')
    _, manual, _ = build(sections, visual_assets=HD)
    assert not any(o['__type__'] == 'cc.Layout' or o.get('_name') == 'Layout' for o in manual)
    for count in (0, 1):
        sections = scene(count)
        if count:
            sections['Item0']['LockShowAndHide'] = '1'
        _, objects, _ = build(sections, visual_assets=HD)
        layout, layer = grid(objects)
        assert layout['_N$horizontalDirection'] == 2 and len(layer['_children']) == count


@pytest.mark.parametrize('kind', ['WndContainer', 'WndFlexContainer'])
def test_explicit_scroll_layout_is_isolated_and_keeps_one_content_reference(kind):
    sections = scene()
    sections['Group'].update({'._WndType': kind, 'DrawStyle': '1'})
    builder, objects, report = build(sections, root={'._WndType': 'WndScroll', 'ScrollContainer': 'Group'},
                                     scroll_specs={'Root': {'content': 'Group', 'layout': 'vertical'}})
    layout, layer = grid(objects)
    assert layout['_N$layoutType'] == 2 and layout['_resize'] == 1
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    mask, = [o for o in objects if o['__type__'] == 'cc.Mask']
    assert mask['node'] == scroll['content'] == scroll['_N$content'] == layer['_parent']
    assert layer['_parent'] == {'__id__': builder.node_ids['Group']}
    assert all(o['_alignFlags'] == 41 for o in objects if o['__type__'] == 'cc.Widget')
    assert any(w['code'] == 'layout_explicit_override' or '显式指定的 Layout' in w.get('reason', '')
               for w in report['warnings'])


def test_independent_handle_anchor_is_preserved_while_mask_and_grid_are_separate():
    sections = scene(1, HAlign='0')
    sections['Art'].update(AnchorDst='Group', AnchorArgs='TOPLEFT,TOPLEFT,-7,-192')
    rects = {'Root': (0, 0, 310, 40), 'Group': (0, 0, 310, 40),
             'Art': (-7, -192, 0, 0), 'Item0': (0, 0, 112, 36)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), rect)) for name, rect in rects.items()}
    facts = {'clipOwners': ['Group'], 'snapshots': [{'nodes': []}], 'nodes': {
        name: {'rect': rect, 'parentRect': rects.get(sections.get(name, {}).get('._Parent')), 'status': 'final'}
        for name, rect in rects.items()}}
    builder, objects, _ = build(sections, layout_facts=facts, visual_assets=HD)
    art = objects[builder.node_ids['Art']]
    widget, = [objects[r['__id__']] for r in art['_components']]
    assert widget['__type__'] == 'cc.Widget' and widget['_target'] == art['_parent']
    assert (widget['_left'], widget['_top']) == (-7, -192)
    del sections['Art']
    _, objects, _ = build(sections, layout_facts=facts, visual_assets=HD)
    _, layer = grid(objects)
    mask, = [o for o in objects if o['__type__'] == 'cc.Mask']
    assert mask['node'] == layer['_parent']
    assert objects[mask['node']['__id__']]['_name'] == 'Group'


def test_layer_name_collision_and_non_center_pivot_preserve_world_position():
    sections = scene(1, PivotX='0', PivotY='0')
    sections['Layout'] = sections.pop('Art')
    builder, objects, _ = build(sections, visual_assets=HD)
    _, layer = grid(objects)
    assert layer['_name'] == 'Layout_'
    assert layer['_trs']['array'][:2] == [155, -20]
    assert objects[builder.node_ids['Layout']]['_trs']['array'][:2] == [-7, 192]


@pytest.mark.parametrize('column', [False, True])
def test_incomplete_last_line_aligns_with_the_entire_block(column):
    sections = scene(19, width=937 if column else 260, height=260 if column else 937,
                     w=87, h=87, AutoSize='1', VAlign='1', Column=str(int(column)))
    builder, objects, report = build(sections, visual_assets=HD)
    layout, layer = grid(objects)
    edges = ('Top', 'Bottom') if column else ('Left', 'Right')
    assert [layout['_N$padding' + edge] for edge in edges] == [43, 43]
    assert layout['_N$horizontalDirection'] == (2 if column else 0)
    assert layout['_N$verticalDirection'] == (1 if column else 2)
    assert len(layer['_children']) == 19
    assert builder.visual_bindings['Group']['layoutArrangement']['source']['AutoSize'] == '1'
    assert any(w['code'] == 'wnd_container_layout_partial' for w in report['warnings'])


def test_non_dx_alignment_and_trailing_alignment_use_padding_without_reversing_order():
    for align, expected in [('1', 43), ('2', 86)]:
        _, objects, _ = build(scene(HAlign=align))
        layout, _ = grid(objects)
        assert layout['_N$paddingLeft'] == expected and layout['_N$horizontalDirection'] == 0


def test_dx_refresh_after_hiding_a_route_recenters_the_other_and_leaves_art_still(tmp_path):
    builder, objects, report = build(scene(), visual_assets=HD)
    add_position_widgets(objects, builder.sections, 'Root', report)
    path = tmp_path / 'assets/Prefab/Root.prefab'
    path.parent.mkdir(parents=True)
    (tmp_path / 'project.json').write_text('{"version":"2.4.9","ui_solution":"hd"}', encoding='utf8')
    call_json('prefab_tool', 'create', path, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'route'))
    assert call_json('prefab_tool', 'validate', path, '--force')['errors'] == 0
    request = {'trial': [{'id': 'hide', 'node': {'path': 'Root/Group/Layout/Item1'},
                          'property': '_active', 'value': False}]}
    trial = call_json('prefab_render', 'query', path, '--request', '-', request=request)['data']['trial']
    assert trial['applied']
    assert not any(change['path'] == 'Root/Group/Art' for change in trial['layoutChanges'])
    moved, = [c for c in trial['layoutChanges']
              if c['path'] == 'Root/Group/Layout/Item0' and c['field'] == 'position.x']
    assert (moved['before'], moved['after']) == (-56, 0)


def flex_scene(sections, boxes, *, size_anchor=True):
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in boxes.items()}
    rects['Root'] = rects['Group']
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        name: {'status': 'final', 'snapshot': 0, 'rect': rect,
               'parentRect': rects.get(sections.get(name, {}).get('._Parent'))}
        for name, rect in rects.items()}}
    capabilities = {'layoutArrangement': True, 'layoutCellMargin': True, 'layoutWrap': True,
                    'layoutAutoLength': True, 'widgetSizeAnchor': size_anchor}
    builder, objects, report = build(sections, layout_facts=facts, visual_assets={'hdCapabilities': capabilities})
    add_position_widgets(objects, builder.sections, 'Root', report, facts, flex_layouts=builder.flex_row_grids)
    bind_size_widgets(objects, builder.sections, report, builder.size_anchors)
    return builder, objects, report


def search_scene(centered=False):
    width, icon_height, basis, edit_width, left = (192, 20, 114, 142, 6) if centered else (190, 24, 102, 137, 5)
    sections = {
        'Group': {'._Parent': 'Root', '._WndType': 'WndFlexContainer', 'Width': str(width), 'Height': '24',
                  **({'AlignContent': '2'} if centered else {})},
        'Art': {'._Parent': 'Group', '._WndType': 'Handle', 'Width': '128', 'Height': '23',
                'AnchorDst': 'Group', 'AnchorArgs': 'TOPLEFT,TOPLEFT,-1,0', 'FlexMarginLeft': '-1'},
        'Icon': {'._Parent': 'Group', '._WndType': 'WndWindow', 'Width': '28', 'Height': str(icon_height)},
        'Edit': {'._Parent': 'Group', '._WndType': 'WndEdit', 'Width': str(basis), 'Height': '18',
                 'FlexGrow': '1', 'FlexShrink': '1', 'FlexMarginTop': '1' if centered else '3'},
        'Clear': {'._Parent': 'Group', '._WndType': 'WndButton', 'Width': '16', 'Height': '16',
                  'FlexMarginLeft': str(left), 'FlexMarginTop': '2' if centered else '4',
                  'FlexMarginRight': '0' if centered else '4'},
    }
    boxes = {'Group': (0, 0, width, 24), 'Art': (-1, 0, 128, 23), 'Icon': (0, 2 if centered else 0, 28, icon_height),
             'Edit': (28, 3, edit_width, 18), 'Clear': (28 + edit_width + left, 4, 16, 16)}
    return sections, boxes


@pytest.mark.parametrize('centered', [False, True])
def test_search_layout_excludes_art_and_only_edit_follows_available_width(centered):
    sections, boxes = search_scene(centered)
    builder, objects, report = flex_scene(sections, boxes)
    layout, layer = grid(objects)
    owner = objects[builder.node_ids['Group']]
    assert [objects[r['__id__']]['_name'] for r in owner['_children']] == ['Art', 'Layout']
    assert [objects[r['__id__']]['_name'] for r in layer['_children']] == ['Icon', 'Edit', 'Clear']
    assert layout['_N$layoutType'] == (4 if centered else 3) and layout['_resize'] == 0
    assert layer['_contentSize'] == owner['_contentSize']
    widgets = {objects[c['node']['__id__']]['_name']: c for c in objects if c['__type__'] == 'cc.Widget'}
    assert widgets['Layout']['_alignFlags'] == 45 and widgets['Art']['_left'] == -1
    assert widgets['Edit']['_alignFlags'] == 0 and widgets['Edit']['sizeAnchorWidth']
    assert widgets['Edit']['sizeAnchorTarget'] == layer['_parent']
    assert widgets['Edit']['sizeAnchorWidthOffset'] == (-50 if centered else -53)
    assert 'Icon' not in widgets and 'Clear' not in widgets
    margins = builder.visual_bindings['Group']['layoutCellMargin']
    assert margins['maxInitialOffset'] == 0 and set(margins['target']) == {'Edit', 'Clear'}
    assert not any(w['code'] in {'container_mapping_requires_decision', 'anchor_mapping_partial'}
                   for w in report['warnings'])
    fill, = [w for w in report['warnings'] if w['code'] == 'hd_flex_fill_partial']
    assert fill['minRowWidth'] == (164 if centered else 155)
    assert fill['childSizing']['Edit']['FlexGrow'] == '1'
    assert builder.visual_bindings['Group']['windowLayout']['targetPaths']['Edit'] == 'Layout/Edit'


@pytest.mark.parametrize('case', ['unsupported', 'multiple', 'hidden', 'mismatch', 'basis', 'anchor', 'wrapping'])
def test_rejected_flex_does_not_leave_a_layer_or_synthetic_size_binding(case):
    sections, boxes = search_scene()
    if case == 'multiple':
        sections['Icon']['FlexGrow'] = '1'
    if case == 'hidden':
        sections['Clear']['LockShowAndHide'] = '1'
    if case == 'mismatch':
        boxes['Clear'] = (171, 4, 16, 16)
    if case == 'basis':
        sections['Edit']['FlexBasis'] = '100'
    if case == 'anchor':
        sections['Edit']['StretchAnchorDst'] = 'Group'
    if case == 'wrapping':
        sections['Edit']['Width'] = '150'
    builder, objects, report = flex_scene(sections, boxes, size_anchor=case != 'unsupported')
    assert not any(o['__type__'] in {'cc.Layout', 'cc.LayoutCellMargin'} or o.get('_name') == 'Layout'
                   for o in objects)
    assert ('Edit' in builder.size_anchors) == (case == 'anchor')
    assert any(w['code'] == 'container_mapping_requires_decision' and 'Edit' in w['childSizing']
               for w in report['warnings'])


def test_linear_flex_uses_layer_for_cross_axis_and_keeps_hidden_windows():
    sections = scene(2, width=240, h=30)
    sections['Group'] = {'._WndType': 'WndFlexContainer', '._Parent': 'Root', 'Width': '240',
                         'Height': '40', 'Wrap': '0', 'FlexPaddingTop': '3'}
    sections['layout'] = sections.pop('Art')
    sections['Item1']['LockShowAndHide'] = '1'
    builder, objects, _ = flex_scene(sections, {'Group': (0, 0, 240, 40), 'Item0': (0, 3, 112, 30),
                                               'Item1': (0, 0, 112, 30), 'layout': (-7, -192, 0, 0)})
    layout, layer = grid(objects)
    assert layer['_name'] == 'Layout_' and layout['_N$layoutType'] == 1
    assert len(layer['_children']) == 2 and not objects[builder.node_ids['Item1']]['_active']
    for name in ('Item0', 'Item1'):
        node = objects[builder.node_ids[name]]
        widget, = [objects[ref['__id__']] for ref in node['_components']
                   if objects[ref['__id__']]['__type__'] == 'cc.Widget']
        assert widget['_alignFlags'] == 1 and widget['_top'] == 3 and widget['_target'] == layout['node']


def test_empty_window_flex_keeps_an_insertion_layer_outside_handle_flow():
    sections = scene(0)
    sections['Group']['._WndType'] = 'WndFlexContainer'
    sections['Art']['HandleType'] = '5'
    builder, objects, _ = build(sections, visual_assets=HD)
    layouts = {objects[obj['node']['__id__']]['_name']: obj for obj in objects if obj['__type__'] == 'cc.Layout'}
    assert {name: obj['_N$layoutType'] for name, obj in layouts.items()} == {'Art': 2, 'Layout': 3}
    assert builder.visual_bindings['Group']['windowLayout']['windows'] == []


@pytest.mark.parametrize('column', [False, True])
def test_split_auto_length_uses_one_writer_per_axis(column):
    sections = scene(1, width=100, height=30, w=100, h=30)
    sections['Group'] = {'._WndType': 'WndFlexContainer', '._Parent': 'Root', 'Width': '100', 'Height': '30',
                         'FlexDirection': '0' if column else '2', 'AutoLength': '1'}
    boxes = {'Group': (0, 0, 100, 30), 'Art': (-7, -192, 0, 0), 'Item0': (0, 0, 100, 30)}
    builder, objects, report = flex_scene(sections, boxes)
    layout, layer = grid(objects)
    assert layout['_resize'] == 1
    owner = objects[builder.node_ids['Group']]
    assert owner['_anchorPoint'] == layer['_anchorPoint']
    assert layer['_trs']['array'][:2] == [0, 0]
    widgets = {objects[c['node']['__id__']]['_name']: c for c in objects if c['__type__'] == 'cc.Widget'}
    assert widgets['Layout']['_alignFlags'] == (5 if column else 40)
    assert widgets['Group']['sizeAnchorTarget'] == layout['node']
    assert widgets['Group']['sizeAnchorWidth'] == column and widgets['Group']['sizeAnchorHeight'] != column
    assert not any(w['code'] == 'hd_size_widget_static' for w in report['warnings'])
    _, fallback, _ = flex_scene(sections, boxes, size_anchor=False)
    assert not any(o['__type__'] == 'cc.Layout' for o in fallback)
