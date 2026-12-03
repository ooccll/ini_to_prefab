from collections import OrderedDict

import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.hd_anchor_geometry import cross_widget_specs, frame_anchor_offsets
from ini_to_prefab.hd_widget_graph import bind_cross_widgets
from ini_to_prefab.planning import symbolic_plan
from test_visual import Resolver


def _cfg(parent=None, rect=(0, 0, 100, 100), *, kind='WndWindow', **extra):
    left, top, width, height = map(str, rect)
    return {'._WndType': kind, '._Parent': parent, 'Left': left, 'Top': top,
            'Width': width, 'Height': height, **extra}


def _graph(sections, *, finalize=True, measured=None, cross_widgets=True):
    sections = OrderedDict(Root={**_cfg(), '._WndType': 'WndFrame'}, **sections)
    measured = measured or {}
    rectangles = {}
    for name, cfg in sections.items():
        parent = rectangles.get(cfg['._Parent'])
        left, top, width, height = (float(cfg[key]) for key in ('Left', 'Top', 'Width', 'Height'))
        if name in measured:
            (left, top, width, height), _ = measured[name]
        rect = {'x': left + (parent['x'] if parent else 0), 'y': top + (parent['y'] if parent else 0),
                'w': width, 'h': height}
        rectangles[name] = rect
    layout = {'nodes': {name: {'status': 'final', 'rect': rect, 'parentRect': rectangles.get(sections[name]['._Parent'])}
                        for name, rect in rectangles.items()},
              'snapshots': [{'nodes': []}], 'clipOwners': []}
    for name, (_, sources) in measured.items():
        layout['nodes'][name]['sources'] = sources
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), layout_facts=layout,
                            visual_assets={'hdCapabilities': {'crossWidgets': cross_widgets}})
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report)
    if finalize:
        specs = cross_widget_specs(objects, sections, layout, cross_widgets=cross_widgets,
                                   frame_offsets=builder.frame_anchor_offsets)
        bind_cross_widgets(objects, sections, layout, report, specs=specs, frame_offsets=builder.frame_anchor_offsets)
    return objects, sections, layout, report


def _node(objects, name):
    return next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == name)


def _widget(objects, name):
    return next((objects[r['__id__']] for r in _node(objects, name)['_components']
                 if objects[r['__id__']]['__type__'] == 'cc.Widget'), None)


def _target(objects, name):
    return objects[_widget(objects, name)['_target']['__id__']]['_name']


def _frame_image(parent, target, args):
    return _cfg(parent, (0, 0, 90, 26), kind='Image', AutoSize='1', AnchorDst=target, AnchorArgs=args)


def _frame_sources(target):
    return {'x': {'source': 'anchor', 'known': True, 'target': target},
            'y': {'source': 'anchor', 'known': True, 'target': target},
            'width': {'source': 'image-frame', 'known': True},
            'height': {'source': 'image-frame', 'known': True}}


@pytest.mark.parametrize('background_width', [556, 557], ids=['message-box', 'odd-width'])
def test_frame_sized_ornaments_and_their_follower_use_the_corrected_first_frame(background_width):
    target = '../Image_Bg'
    sections = {
        'Handle_Total': _cfg('Root', (0, 0, 400, 120), kind='Handle'),
        'Image_Bg': _cfg('Handle_Total', (0, 0, background_width, 86), kind='Image'),
        'Upper': _frame_image('Handle_Total', target, 'TOPCENTER,TOPCENTER,80,0'),
        # The dependent is intentionally declared before its target.
        'Follower': _cfg('Handle_Total', (237, 65, 10, 10), kind='Image',
                         AnchorDst='../Lower', AnchorArgs='TOPLEFT,TOPLEFT,4,5'),
        'Lower': _frame_image('Handle_Total', target, 'BOTTOMCENTER,BOTTOMCENTER,0,0'),
    }
    measured = {'Upper': ((313, 0, 104, 16), _frame_sources(target)),
                'Lower': ((233, 60, 340, 28), _frame_sources(target))}
    objects, sections, layout, report = _graph(sections, measured=measured)
    half_pixel = (background_width % 2) / 2
    offsets = {'Upper': (-7 + half_pixel, 0), 'Lower': (-125 + half_pixel, -2)}
    assert frame_anchor_offsets(sections, layout) == offsets
    positioning = {row['node']: row for row in report['positioning']['nodes']}
    for name, flags, center, edge in [('Upper', 17, 80, '_top'), ('Lower', 20, 0, '_bottom')]:
        widget = _widget(objects, name)
        assert _target(objects, name) == 'Image_Bg'
        assert (widget['_alignFlags'], widget['_horizontalCenter'], widget[edge]) == (flags, center, 0)
        assert widget['alignMode'] == 2
        assert positioning[name]['frameAnchorOffset'] == dict(zip(('x', 'y'), offsets[name]))
    assert _node(objects, 'Upper')['_trs']['array'][:2] == [158 + half_pixel, 52]
    assert _node(objects, 'Lower')['_trs']['array'][:2] == [78 + half_pixel, -12]
    assert _target(objects, 'Follower') == 'Lower'
    assert _node(objects, 'Follower')['_trs']['array'][:2] == [-83 + half_pixel, -8]
    assert not any(w['code'] == 'hd_cross_widget_static' for w in report['warnings'])


def test_frame_sized_ornament_can_align_to_its_direct_parent():
    objects, _, _, _ = _graph({
        'Bg': _cfg('Root', (0, 0, 556, 86), kind='Handle'),
        'Lower': _frame_image('Bg', '../', 'BOTTOMCENTER,BOTTOMCENTER,0,0'),
    }, measured={'Lower': ((233, 60, 340, 28), _frame_sources('../'))})
    assert _target(objects, 'Lower') == 'Bg'
    assert _widget(objects, 'Lower')['_alignFlags'] == 20
    assert _node(objects, 'Lower')['_trs']['array'][:2] == [0, -29]


@pytest.mark.parametrize('case', ['no-size-evidence', 'different-position-target', 'unexplained-position',
                                  'integer-position', 'no-capability'])
def test_frame_offsets_require_corresponding_evidence_and_a_capable_target(case):
    target = '../Image_Bg'
    sources = _frame_sources(target)
    if case == 'no-size-evidence':
        del sources['height']
    elif case == 'different-position-target':
        sources['x']['target'] = 'Handle_Total'
    left = 234 if case == 'unexplained-position' else 233
    lower = _frame_image('Handle_Total', target, 'BOTTOMCENTER,BOTTOMCENTER,0,0')
    width = 556
    if case == 'integer-position':
        lower['IntPos'] = '1'
        width = 557
    objects, _, _, report = _graph({
        'Handle_Total': _cfg('Root', (0, 0, 400, 120), kind='Handle'),
        'Image_Bg': _cfg('Handle_Total', (0, 0, width, 86), kind='Image'),
        'Lower': lower,
    }, measured={'Lower': ((left, 60, 340, 28), sources)}, cross_widgets=case != 'no-capability')
    assert _target(objects, 'Lower') == 'Handle_Total'
    assert _widget(objects, 'Lower')['_alignFlags'] == 9
    assert _widget(objects, 'Lower')['alignMode'] == 1
    assert _node(objects, 'Lower')['_trs']['array'][:2] == [left - 30, -14]
    assert any(w.get('node') == 'Lower' and w['code'] in ('hd_cross_widget_static', 'anchor_mapping_partial')
               for w in report['warnings'])


def _close_button_preview():
    objects, sections, layout, report = _graph({
        'Wnd_All': _cfg('Root', (10, 20, 80, 60)),
        'Btn_Close': _cfg('Wnd_All', (57, -13, 30, 30), kind='WndButton',
                          AnchorDst='root', AnchorArgs='TOPRIGHT,TOPRIGHT,-3,7'),
    }, finalize=False)
    layout['nodes']['Root']['status'] = 'runtime-unknown'
    layout['nodes']['Btn_Close']['sources'] = {
        axis: {'source': 'anchor', 'known': True, 'target': 'root'} for axis in ('x', 'y')}
    return objects, sections, layout, report


def test_close_button_tracks_measured_prefab_root_across_a_shifted_wrapper():
    objects, sections, layout, report = _close_button_preview()
    # Root size is available at design time. A runtime-controlled intermediate
    # window can still be serialized at a different position than in the probe.
    _node(objects, 'Wnd_All')['_trs']['array'][:2] = [6, -17]
    bind_cross_widgets(objects, sections, layout, report)
    widget = _widget(objects, 'Btn_Close')
    assert _target(objects, 'Btn_Close') == 'Root'
    assert (widget['_alignFlags'], widget['_right'], widget['_top']) == (33, 3, 7)
    assert widget['alignMode'] == 2
    assert _node(objects, 'Btn_Close')['_trs']['array'][:2] == [26, 45]
    assert not any(w['code'] == 'hd_cross_widget_static' for w in report['warnings'])


@pytest.mark.parametrize('case', ['missing-anchor-source', 'inconsistent-rectangle'])
def test_unknown_root_requires_evidence_for_the_close_button_position(case):
    objects, sections, layout, report = _close_button_preview()
    close = layout['nodes']['Btn_Close']
    if case == 'missing-anchor-source':
        del close['sources']['y']
    else:
        close['rect']['x'] += 1
    bind_cross_widgets(objects, sections, layout, report)
    assert _target(objects, 'Btn_Close') == 'Wnd_All'
    assert _widget(objects, 'Btn_Close')['_alignFlags'] == 9
    assert _node(objects, 'Btn_Close')['_trs']['array'][:2] == [32, 28]
    assert any(w['code'] == 'hd_cross_widget_static' and w['node'] == 'Btn_Close' for w in report['warnings'])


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
