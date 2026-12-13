import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.validation import inspect_layout_refresh


def centered_handle(*, enabled=True, updates=None, child_updates=None, displaced=False, scroll=None,
                    window_container=False, initially_hidden=False, empty=False, all_hidden=False):
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Flow': {'._WndType': 'Handle', '._Parent': 'Root', 'HandleType': '3',
                 'Width': '100', 'Height': '65', 'HAlign': '1', 'ContentVAlign': '1',
                 'RowSpacing': '5', 'IgnoreInvisibleChild': '1', **(updates or {})},
        **{name: {'._WndType': 'Image', '._Parent': 'Flow'} for name in ('A', 'B', 'C')},
    }
    sections['B'].update(child_updates or {})
    bounds = {'Root': (0, 0, 300, 200), 'Flow': (10, 20, 100, 65),
              'A': (27.5, 30, 30, 20), 'B': (57.5, 34 if displaced else 30, 35, 20),
              'C': (22.5, 55, 75, 20)}
    if scroll:
        sections['Root']['._WndType'] = 'WndScroll'
    if window_container:
        sections['Flow'].update({'._WndType': 'WndContainer', 'ContainerType': '1', 'HAlign': '0', 'VAlign': '1'})
        for name in ('A', 'B', 'C'):
            sections[name]['._WndType'] = 'WndButton'
        bounds.update({'A': (10, 30, 30, 20), 'B': (40, 30, 35, 20), 'C': (10, 55, 75, 20)})
    for name in ('A', 'B', 'C'):
        if empty:
            del sections[name], bounds[name]
        elif all_hidden:
            sections[name]['LockShowAndHide'] = '1'
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), rect)) for name, rect in bounds.items()}
    nodes = {name: {'status': 'final', 'snapshot': 0, 'rect': rect,
                    'parentRect': rects.get(sections[name].get('._Parent'))} for name, rect in rects.items()}
    base = [{'name': 'B', 'visibility': {'blockingAncestor': 'B', 'paintEligible': False}}] if initially_hidden else []
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, None,
                            layout_facts={'nodes': nodes, 'clipOwners': [], 'snapshots': [{'nodes': base}]},
                            scroll_specs=scroll,
                            visual_assets={'hdCapabilities': {'layoutArrangement': enabled}})
    return symbolic_plan(builder.build(), 'layout'), builder.visual_bindings, report['warnings']


def test_dx_centered_handle_can_wrap_with_the_original_fixed_box():
    graph, bindings, _ = centered_handle()
    layout, = [c for c in graph['components'] if c['type'] == 'cc.Layout']
    assert layout['node'] == 'n/source/Flow'
    assert layout['attrs']['_N$layoutType'] == 4
    assert layout['attrs']['_resize'] == 0
    assert layout['attrs']['_N$horizontalDirection'] == layout['attrs']['_N$verticalDirection'] == 2
    assert layout['attrs']['_N$spacingY'] == 5
    assert {n['name'] for n in graph['nodes'] if n['parent'] == 'n/source/Flow'} == {'A', 'B', 'C'}
    flow = next(n for n in graph['nodes'] if n['name'] == 'Flow')
    assert flow['attrs']['_contentSize']['width'] == 100
    assert bindings['Flow']['layoutArrangement']['source']['ContentVAlign'] == '1'


@pytest.mark.parametrize('options', [
    {'updates': {'RowReverse': '1'}},
    {'updates': {'IgnoreInvisibleChild': '0'}, 'child_updates': {'LockShowAndHide': '1'}},
    {'updates': {'IgnoreInvisibleChild': '0'}, 'initially_hidden': True},
    {'child_updates': {'StretchAnchorArgs': 'true,5,false,0'}},
])
def test_centered_handle_retains_wrap_for_reversal_visibility_and_size_constraints(options):
    graph, bindings, warnings = centered_handle(**options)
    layout, = [c['attrs'] for c in graph['components'] if c['type'] == 'cc.Layout']
    assert layout['_N$layoutType'] == 4 and layout['_N$horizontalDirection'] == 2
    assert layout['_wrapRowReverse'] == int(options.get('updates', {}).get('RowReverse', 0))
    assert bindings['Flow']['layoutArrangement']['source']['HAlign'] == '1'
    if options.get('updates', {}).get('IgnoreInvisibleChild') == '0':
        assert any(w['code'] == 'hd_layout_hidden_space_partial' for w in warnings)
    if 'StretchAnchorArgs' in options.get('child_updates', {}):
        assert any(w['code'] == 'hd_wrap_partial' for w in warnings)


@pytest.mark.parametrize('all_hidden', [False, True])
def test_message_handle_keeps_declared_layout_until_items_are_added_or_shown(all_hidden):
    graph, bindings, warnings = centered_handle(
        empty=not all_hidden, all_hidden=all_hidden,
        updates={'ContentVAlign': '0', 'IgnoreInvisibleChild': '0', 'RowSpacing': '1'})
    layout, = [c['attrs'] for c in graph['components'] if c['type'] == 'cc.Layout' and c['node'] == 'n/source/Flow']
    assert layout['_enabled'] and layout['_resize'] == 0
    assert (layout['_N$layoutType'], layout['_N$startAxis'], layout['_N$spacingY']) == (4, 0, 1)
    assert (layout['_N$horizontalDirection'], layout['_N$verticalDirection']) == (2, 1)
    assert bindings['Flow']['layoutArrangement']['maxInitialOffset'] is None
    assert not any(w['code'] == 'hd_wrap_static' for w in warnings)


def test_declared_wrap_reports_initial_position_difference():
    graph, bindings, warnings = centered_handle(displaced=True)
    layout, = [c for c in graph['components'] if c['type'] == 'cc.Layout']
    assert layout['attrs']['_enabled']
    assert bindings['Flow']['layoutArrangement']['maxInitialOffset'] == 4
    assert any(w['code'] == 'hd_layout_initial_offset' and w['maxPositionDelta'] == 4 for w in warnings)


@pytest.mark.parametrize('empty', [False, True])
def test_handle_alignment_is_independent_of_grid_capability(empty):
    graph, _, warnings = centered_handle(enabled=False, empty=empty)
    layout, = [c['attrs'] for c in graph['components'] if c['type'] == 'cc.Layout']
    assert layout['_enabled'] and layout['_N$layoutType'] == 4
    assert layout['_N$horizontalDirection'] == 2
    assert not any(w['code'] == 'layout_component_partial' for w in warnings)


def test_empty_handle_with_manual_layout_stays_manual():
    graph, _, _ = centered_handle(empty=True, updates={'HandleType': '0'})
    assert not any(c['type'] == 'cc.Layout' for c in graph['components'])


@pytest.mark.parametrize('empty', [False, True])
def test_wndcontainer_centers_the_block_on_the_grid_cross_axis(empty):
    graph, bindings, _ = centered_handle(window_container=True, empty=empty)
    layout, = [c for c in graph['components'] if c['type'] == 'cc.Layout']
    assert layout['attrs']['_N$verticalDirection'] == 2
    assert layout['attrs']['_N$horizontalDirection'] == 0
    assert bindings['Flow']['layoutArrangement']['source']['VAlign'] == '1'


@pytest.mark.parametrize('override', ['none', 'vertical'])
def test_scroll_layout_respects_an_explicit_choice(override):
    graph, bindings, _ = centered_handle(scroll={'Root': {'content': 'Flow', 'layout': override}})
    layout, = [c for c in graph['components'] if c['type'] == 'cc.Layout']
    if override == 'none':
        assert layout['attrs']['_N$layoutType'] == 4
        assert layout['attrs']['_N$verticalDirection'] == 2
        assert bindings['Flow']['layoutArrangement']
    else:
        assert layout['attrs']['_N$layoutType'] == 2
        assert layout['attrs']['_N$verticalDirection'] == 1
        assert not bindings


@pytest.mark.parametrize('hd_without_capability', [False, True])
def test_static_preview_skips_arrangement_without_dx_profile_or_capability(tmp_path, monkeypatch, hd_without_capability):
    graph, _, _ = centered_handle(window_container=True)
    nodes = []
    paths = {}
    for node in graph['nodes']:
        path = paths.get(node['parent'], '')
        path = f'{path}/{node["name"]}' if path else node['name']
        paths[node['key']] = path
        size = node['attrs']['_contentSize']
        x, y = node['attrs']['_trs']['array'][:2]
        nodes.append({'path': path, 'contentSize': size,
                      'position': {'x': 0 if node['parent'] == 'n/source/Flow' else x, 'y': y}})
    monkeypatch.setattr('ini_to_prefab.validation.call_json', lambda *args: {'nodes': nodes})
    prefab = tmp_path / 'assets/Prefab/Temp.prefab'
    if hd_without_capability:
        (tmp_path / 'project.json').write_text('{"version":"2.4.9","ui_solution":"hd"}', encoding='utf8')
        monkeypatch.setattr('ini_to_prefab.validation.preview_layout_capabilities', lambda: {'layoutCellMargin'})
    refresh = inspect_layout_refresh(prefab, graph)
    assert refresh['status'] == 'static_only'
    assert not refresh['differences']
    assert not refresh['dxLayouts']
    assert {x['node'] for x in refresh['skipped']
            if x['reason'] == 'dx_layout_arrangement_requires_engine'} == {'A', 'B', 'C'}
