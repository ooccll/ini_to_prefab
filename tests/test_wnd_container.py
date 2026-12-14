import pytest

from ini_to_prefab.core import add_position_widgets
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


def test_explicit_scroll_layout_is_isolated_and_keeps_one_content_reference():
    sections = scene()
    sections['Group'].update(DrawStyle='1')
    builder, objects, report = build(sections, root={'._WndType': 'WndScroll', 'ScrollContainer': 'Group'},
                                     scroll_specs={'Root': {'content': 'Group', 'layout': 'vertical'}})
    layout, layer = grid(objects)
    assert layout['_N$layoutType'] == 2 and layout['_resize'] == 1
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    mask, = [o for o in objects if o['__type__'] == 'cc.Mask']
    assert mask['node'] == scroll['content'] == scroll['_N$content'] == layer['_parent']
    assert layer['_parent'] == {'__id__': builder.node_ids['Group']}
    assert all(o['_alignFlags'] == 41 for o in objects if o['__type__'] == 'cc.Widget')
    assert any(w['code'] == 'layout_explicit_override' for w in report['warnings'])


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
