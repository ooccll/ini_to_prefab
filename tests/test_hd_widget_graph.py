from collections import OrderedDict

import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.hd_widget_graph import bind_cross_widgets
from ini_to_prefab.planning import symbolic_plan
from test_visual import Resolver


def _cfg(parent=None, rect=(0, 0, 100, 100), **extra):
    left, top, width, height = map(str, rect)
    return {'._WndType': 'WndWindow', '._Parent': parent, 'Left': left, 'Top': top,
            'Width': width, 'Height': height, **extra}


def _graph(sections, *, finalize=True):
    sections = OrderedDict(Root={**_cfg(), '._WndType': 'WndFrame'}, **sections)
    rectangles = {}
    for name, cfg in sections.items():
        parent = rectangles.get(cfg['._Parent'])
        left, top, width, height = (float(cfg[key]) for key in ('Left', 'Top', 'Width', 'Height'))
        rect = {'x': left + (parent['x'] if parent else 0), 'y': top + (parent['y'] if parent else 0),
                'w': width, 'h': height}
        rectangles[name] = rect
    layout = {'nodes': {name: {'status': 'final', 'rect': rect, 'parentRect': rectangles.get(sections[name]['._Parent'])}
                        for name, rect in rectangles.items()},
              'snapshots': [{'nodes': []}], 'clipOwners': []}
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), layout_facts=layout,
                            visual_assets={'hdCapabilities': {'crossWidgets': True}})
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report)
    if finalize:
        bind_cross_widgets(objects, sections, layout, report)
    return objects, sections, layout, report


def _node(objects, name):
    return next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == name)


def _widget(objects, name):
    return next((objects[r['__id__']] for r in _node(objects, name)['_components']
                 if objects[r['__id__']]['__type__'] == 'cc.Widget'), None)


def _target(objects, name):
    return objects[_widget(objects, name)['_target']['__id__']]['_name']


def test_sibling_widget_preserves_design_geometry_and_keeps_single_axis():
    g, _, _, report = _graph({
        'A': _cfg('Root', (20, 20, 20, 20)),
        'B': _cfg('Root', (14, 40, 30, 20), AnchorDst='A', AnchorArgs='RIGHT,RIGHT,4,0'),
    })
    assert _target(g, 'B') == 'A'
    assert _widget(g, 'B')['_alignFlags'] == 32
    assert _widget(g, 'B')['_right'] == -4
    assert not any(w['code'] == 'hd_cross_widget_static' for w in report['warnings'])


def test_client_anchors_use_root_margins_with_unresolved_source_layout_and_nested_owners():
    g, sections, layout, report = _graph({
        'Group': _cfg('Root', (4, 3, 50, 40), AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,8,-10'),
        'Logo': _cfg('Group', (5, 7, 30, 10), AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,30,-20'),
        'Bottom': _cfg('Group', (7, 2, 10, 8), AnchorDst='client', AnchorArgs='BOTTOM,BOTTOM,999,-12'),
    }, finalize=False)
    for fact in layout['nodes'].values():
        fact['status'] = 'parent-not-final'
    # Bind the child before its parent in the input to exercise coordinate conversion order.
    reordered = {name: sections[name] for name in ('Logo', 'Bottom', 'Group', 'Root')}
    bind_cross_widgets(g, reordered, layout, report)
    assert all(_target(g, name) == 'Root' for name in ('Logo', 'Bottom', 'Group'))
    logo = _widget(g, 'Logo')
    assert (logo['_alignFlags'], logo['_left'], logo['_bottom']) == (12, 30, 20)
    assert _node(g, 'Group')['_trs']['array'][:2] == [-17, -20]
    assert _node(g, 'Logo')['_trs']['array'][:2] == [12, -5]
    assert _widget(g, 'Bottom')['_alignFlags'] == 4
    assert _node(g, 'Bottom')['_trs']['array'][:2] == [-13, -14]
    row = next(r for r in report['positioning']['nodes'] if r['node'] == 'Logo')
    assert (row['mode'], row['target'], row['source']['AnchorDst']) == ('widget_client_as_root', 'Root', 'client')
    assert {r['node'] for r in report['warnings'] if r['code'] == 'client_anchor_as_root'} == {'Logo', 'Bottom', 'Group'}


def test_disabled_window_client_anchor_keeps_static_position_and_warning():
    g, _, _, report = _graph({
        'Logo': _cfg('Root', (5, 7, 30, 10), AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,30,-20',
                     AnchorDefault='1'),
    })
    assert _widget(g, 'Logo')['_alignFlags'] == 9
    assert _node(g, 'Logo')['_trs']['array'][:2] == [-30, 38]
    assert any(w['code'] == 'hd_cross_widget_static' and 'AnchorDefault' in w['reason']
               for w in report['warnings'])


def test_parent_to_grandchild_records_baseline_and_preserves_independent_child_widgets():
    g, _, _, report = _graph({
        'P': _cfg('Root', (12, 14, 40, 40), AnchorDst='Mid/Child', AnchorArgs='TOPLEFT,TOPLEFT,-10,-10'),
        'Mid': _cfg('P', (8, 9, 25, 25)),
        'Child': _cfg('Mid', (2, 1, 12, 12)),
        'Other': _cfg('P', (5, 6, 1, 1)),
    })
    assert _target(g, 'P') == 'Child'
    assert _widget(g, 'P')['_descendantBaseline'] == {'x': -18, 'y': 16, 'width': 40, 'height': 40}
    assert _target(g, 'Mid') == 'P'
    assert _target(g, 'Other') == 'P'
    assert _target(g, 'Child') == 'Mid'
    graph = symbolic_plan(g, 'grandchild')
    assert any(c['node'] == 'n/source/Mid' for c in graph['components'] if c['type'] == 'cc.Widget')
    assert not any(w['code'] == 'hd_cross_widget_static' for w in report['warnings'])


def test_parent_to_direct_text_child_removes_synthetic_backlink_and_compacts_component_refs():
    g, sections, layout, report = _graph({
        'P': _cfg('Root', (12, 14, 40, 40), AnchorDst=',T', AnchorArgs='TOPLEFT,TOPLEFT,-10,-10'),
        'T': {**_cfg('P', (10, 10, 20, 20)), '._WndType': 'Text'},
        'After': _cfg('Root', (1, 2, 20, 20)),
    }, finalize=False)
    # Supply geometry directly here to isolate compaction from KGUI's item path syntax.
    attrs = {'_alignFlags': 9, '_left': -10, '_top': -10}
    bind_cross_widgets(g, sections, layout, report, specs={'P': ('T', attrs, None)})
    assert _target(g, 'P') == 'T'
    assert _widget(g, 'T') is None
    assert _target(g, 'After') == 'Root'
    graph = symbolic_plan(g, 'child')
    assert [c['type'] for c in graph['components'] if c['node'] == 'n/source/T'] == ['cc.Label']
    assert next(p for p in report['positioning']['nodes'] if p['node'] == 'T')['mode'] == 'static_for_cross_anchor'


@pytest.mark.parametrize('issue', ['cycle', 'explicit', 'transformed', 'hidden_by_scroll', 'scroll_track', 'nested_tracks'])
def test_blocked_paths_keep_existing_synthetic_or_explicit_widgets(issue):
    if issue == 'cycle':
        g, _, _, report = _graph({
            'A': _cfg('Root', AnchorDst='B', AnchorArgs='TOPLEFT,TOPLEFT,0,0'),
            'B': _cfg('Root', AnchorDst='A', AnchorArgs='TOPLEFT,TOPLEFT,0,0'),
        })
        assert _target(g, 'A') == _target(g, 'B') == 'Root'
        assert len([w for w in report['warnings'] if w['code'] == 'hd_cross_widget_static']) == 2
        return
    if issue == 'explicit':
        g, _, _, report = _graph({
            'A': _cfg('Root', AnchorDst='B', AnchorArgs='TOPLEFT,TOPLEFT,-10,-10'),
            'B': _cfg('A', (10, 10, 20, 20), AnchorDst='parent', AnchorArgs='TOPLEFT,TOPLEFT,10,10'),
        })
        assert _target(g, 'B') == 'A'
        assert _target(g, 'A') == 'Root'
    elif issue == 'transformed':
        g, _, _, report = _graph({
            'A': _cfg('Root', PivotScaleX='2'),
            'B': _cfg('Root', AnchorDst='A', AnchorArgs='TOPLEFT,TOPLEFT,0,0'),
        })
        assert _target(g, 'B') == 'Root'
    else:
        g, sections, layout, report = _graph({
            'A': _cfg('Root', AnchorDst='Scroll/Track', AnchorArgs='TOPLEFT,TOPLEFT,0,0'),
            'Scroll': {**_cfg('Root'), '._WndType': 'WndScroll', 'ScrollHandle': 'Content'},
            'Content': _cfg('Scroll'),
            'Track': _cfg('Scroll'),
        }, finalize=False)
        if issue != 'hidden_by_scroll':
            scroll = next(o for o in g if o.get('__type__') == 'cc.ScrollView')
            track = _node(g, 'Track')
            track_id = g.index(track)
            track['_components'].append({'__id__': len(g)})
            g.append({'__type__': 'cc.Scrollbar', 'node': {'__id__': track_id}})
            scroll['showScrollBar'] = True
            scroll['_N$verticalScrollBar'] = {'__id__': len(g) - 1}
            if issue == 'nested_tracks':
                scroll['_N$horizontalScrollBar'] = {'__id__': len(g) - 1}
        bind_cross_widgets(g, sections, layout, report)
        if issue == 'scroll_track':
            assert _target(g, 'A') == 'Track'
            return
        assert _target(g, 'A') == 'Root'
    assert any(w['code'] == 'hd_cross_widget_static' for w in report['warnings'])


def test_cycle_keeps_other_link_static_even_if_one_geometry_cannot_map():
    g, _, _, report = _graph({
        'A': _cfg('Root', AnchorDst='B', AnchorArgs='TOPLEFT,TOPLEFT,0,0'),
        'B': _cfg('Root', AnchorDst='A', AnchorArgs='TOPLEFT,TOPLEFT,12,12'),
    })
    assert _target(g, 'A') == _target(g, 'B') == 'Root'
    assert len([w for w in report['warnings'] if w['code'] == 'hd_cross_widget_static']) == 2
