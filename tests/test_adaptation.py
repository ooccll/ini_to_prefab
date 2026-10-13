from collections import OrderedDict
from pathlib import Path

import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.planning import symbolic_plan, simplify, execute_plan
from ini_to_prefab.toolkit import call_json, verify_tools, read_json
from ini_to_prefab.validation import inspect_layout_refresh


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return {'uuid': f'frame-{frame}', 'atlas_uuid': 'atlas', 'width': 20, 'height': 20}


def build(children, **kwargs):
    sections = OrderedDict({'Root': {'._WndType': 'WndFrame', 'Width': '100', 'Height': '80'}, **children})
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), **kwargs)
    return builder, builder.build(), report


def component(objects, kind):
    return next(o for o in objects if o.get('__type__') == kind)


@pytest.mark.parametrize('typ,key,kind', [('WndButton', 'ButtonDisable', 'cc.Button'),
                                       ('WndCheckBox', 'DisableCheck', 'cc.Toggle')])
@pytest.mark.parametrize('value', ['0', '1'])
def test_disabled_controls_and_initial_check_without_visual_probe(typ, key, kind, value):
    _, objects, _ = build({'Control': {'._WndType': typ, '._Parent': 'Root', key: value, 'CheckedWhenCreate': '1'}})
    c = component(objects, kind)
    assert c['_N$interactable'] == (value == '0')
    if kind == 'cc.Toggle': assert c['_N$isChecked']


def test_effective_disabled_state_and_window_disable_are_respected():
    for cfg, facts in [({'Disable': '1'}, {}), ({}, {'state': {'disabled': True}})]:
        _, objects, _ = build({'B': {'._WndType': 'WndButton', '._Parent': 'Root', **cfg}},
                              visual_facts={'nodes': {'B': facts}})
        assert not component(objects, 'cc.Button')['_N$interactable']


def test_explicit_scroll_layout_replaces_automatic_layout_and_keeps_children():
    builder, objects, report = build({
        'Scroll': {'._WndType': 'WndScroll', '._Parent': 'Root', 'ScrollHandle': 'Content'},
        'Content': {'._WndType': 'Handle', '._Parent': 'Scroll', 'HandleType': '3', 'Width': '70'},
        'Item': {'._WndType': 'Handle', '._Parent': 'Content', 'Width': '20', 'Height': '20'},
    }, scroll_specs={'Scroll': {'content': 'Content', 'layout': 'vertical'}})
    layouts = [o for o in objects if o.get('__type__') == 'cc.Layout']
    assert len(layouts) == 1 and layouts[0]['_N$layoutType'] == 2
    assert any(w['code'] == 'layout_explicit_override' for w in report['warnings'])
    audit = {'sections': builder.sections, 'lua': {'evidence': []}}
    with pytest.raises(ValueError, match='parent Layout'):
        simplify(objects, audit, {'collapseHandles': [{'section': 'Item', 'reason': 'test', 'luaReviewed': True}]})


def test_animate_uses_group_frame_and_preserves_playback_evidence():
    assets = {'fonts': {}, 'images': {'a': {'rawPath': 'ui/Image/A.UITex',
        'groups': {'7': [{'frame_index': 13, 'interval_ms': 80}, {'frame_index': 18, 'interval_ms': 90}]}}}}
    builder, objects, report = build({'A': {'._WndType': 'Animate', '._Parent': 'Root',
        'Image': 'ui/Image/A.UITex', 'Group': '7'}}, visual_facts={'nodes': {}}, visual_assets=assets)
    assert component(objects, 'cc.Sprite')['_spriteFrame'] == {'__uuid__': 'frame-13'}
    assert builder.visual_bindings['A']['defaultFrames'][1]['interval_ms'] == 90
    assert builder.visual_bindings['A']['playbackImplemented'] is True
    assert component(objects, 'cc.Animation')['playOnLoad']
    assert not any(w['code'] == 'animate_static_frame_only' for w in report['warnings'])


def anchor_fixture(anchor='TOPLEFT', dx=4, dy=6, stretch=False):
    from ini_to_prefab.responsive import ANCHORS
    ax, ay = ANCHORS[anchor]
    w, h = (90, 68) if stretch else (20, 10)
    r = {'x': ax * (100 - w) + dx, 'y': ay * (80 - h) + dy, 'w': w, 'h': h}
    parent = {'x': 0, 'y': 0, 'w': 100, 'h': 80}
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        'Root': {'status': 'final', 'rect': parent, 'parentRect': None},
        'Child': {'status': 'final', 'rect': r, 'parentRect': parent}}}
    cfg = {'._WndType': 'WndWindow', '._Parent': 'Root', 'AnchorDst': '../',
           'AnchorArgs': f'{anchor},{anchor},{dx},{dy}'}
    if stretch: cfg.update(StretchAnchorDst='Root', StretchAnchorArgs='true,-10,true,-12')
    return cfg, facts


@pytest.mark.parametrize('anchor', ['TOPLEFT', 'TOPCENTER', 'TOPRIGHT', 'LEFTCENTER', 'CENTER',
                                   'RIGHTCENTER', 'BOTTOMLEFT', 'BOTTOMCENTER', 'BOTTOMRIGHT'])
@pytest.mark.parametrize('stretch', [False, True])
def test_parent_widget_matches_source_and_responds_to_resize(tmp_path, anchor, stretch):
    cfg, facts = anchor_fixture(anchor, stretch=stretch)
    _, objects, report = build({'Child': cfg}, layout_facts=facts)
    widget = component(objects, 'cc.Widget')
    assert widget['alignMode'] == 1 and not report['warnings']
    graph = symbolic_plan(objects, 'anchors')
    path = tmp_path / 'anchor.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-', request=graph)
    assert inspect_layout_refresh(path, graph)['status'] == 'matched'
    # Native renderer reevaluates Widget after changing only the parent's size.
    root = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Root')
    root['_contentSize'].update(width=140, height=110)
    second = tmp_path / 'resized.prefab'
    call_json('prefab_tool', 'create', second, '--force', '--plan', '-', request=symbolic_plan(objects, 'anchors'))
    child = next(n for n in call_json('prefab_render', 'state', second)['nodes'] if n['name'] == 'Child')
    from ini_to_prefab.responsive import ANCHORS
    ax, ay = ANCHORS[anchor]
    w, h = (130, 98) if stretch else (20, 10)
    assert child['contentSize'] == {'width': w, 'height': h}
    assert child['position']['x'] == pytest.approx((ax - .5) * (140 - w) + 4)
    assert child['position']['y'] == pytest.approx((.5 - ay) * (110 - h) - 6)


@pytest.mark.parametrize('change', [{'AnchorDst': 'Sibling'}, {'AnchorArgs': 'LEFT,RIGHT,0,0'},
                                  {'AnchorArgs': 'TOPLEFT,TOPLEFT,99,0'},
                                  {'StretchAnchorDst': 'Root'}])
def test_unsupported_anchors_preserve_static_positions_and_report(change):
    cfg, facts = anchor_fixture()
    cfg.update(change)
    _, objects, report = build({'Child': cfg}, layout_facts=facts)
    assert not any(o.get('__type__') == 'cc.Widget' for o in objects)
    assert any(w['code'] == 'anchor_mapping_partial' for w in report['warnings'])


def test_ordinary_nodes_get_window_resize_left_top_widget():
    builder, objects, report = build({
        'Child': {'._WndType': 'WndWindow', '._Parent': 'Root',
                  'Left': '12', 'Top': '8', 'Width': '20', 'Height': '10'},
    })
    positioning = add_position_widgets(objects, builder.sections, 'Root', report)
    child = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Child')
    widget = next(objects[r['__id__']] for r in child['_components']
                  if objects[r['__id__']].get('__type__') == 'cc.Widget')
    assert widget['alignMode'] == 1
    assert widget['_alignFlags'] == 9
    assert widget['_left'] == pytest.approx(12)
    assert widget['_top'] == pytest.approx(8)
    record = next(item for item in positioning['nodes'] if item['node'] == 'Child')
    assert record['mode'] == 'widget_left_top'


@pytest.mark.parametrize('h_align, v_align, expected_anchor, expected_flags', [
    (0, 0, (0, 1), 9), (1, 0, (.5, 1), 17), (2, 0, (1, 1), 33),
    (0, 1, (0, .5), 10), (1, 1, (.5, .5), 18), (2, 1, (1, .5), 34),
    (0, 2, (0, 0), 12), (1, 2, (.5, 0), 20), (2, 2, (1, 0), 36),
])
def test_text_alignment_maps_anchor_and_widget_flags(h_align, v_align, expected_anchor, expected_flags):
    builder, objects, report = build({
        'Text': {'._WndType': 'Text', '._Parent': 'Root', 'Left': '12', 'Top': '8',
                 'Width': '20', 'Height': '10', 'HAlign': str(h_align),
                 'VAlign': str(v_align), '$Text': 'Test', 'OrgText': '1'},
    })
    positioning = add_position_widgets(objects, builder.sections, 'Root', report)
    text = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Text')
    widget = next(objects[r['__id__']] for r in text['_components']
                  if objects[r['__id__']].get('__type__') == 'cc.Widget')
    assert (text['_anchorPoint']['x'], text['_anchorPoint']['y']) == expected_anchor
    assert widget['alignMode'] == 1 and widget['_alignFlags'] == expected_flags
    record = next(item for item in positioning['nodes'] if item['node'] == 'Text')
    assert record['mode'] == 'widget_text_alignment'
    assert record['sourceAlignment']['hAlign'] == h_align
    assert record['sourceAlignment']['vAlign'] == v_align


def test_text_alignment_center_widget_survives_parent_resize(tmp_path):
    builder, objects, report = build({
        'Text': {'._WndType': 'Text', '._Parent': 'Root', 'Left': '12', 'Top': '8',
                 'Width': '20', 'Height': '10', 'HAlign': '1', 'VAlign': '1',
                 '$Text': 'Test', 'OrgText': '1'},
    })
    add_position_widgets(objects, builder.sections, 'Root', report)
    root = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Root')
    root['_contentSize'].update(width=140, height=110)
    path = tmp_path / 'text-center-resize.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-',
              request=symbolic_plan(objects, 'text-center-resize'))
    text = next(n for n in call_json('prefab_render', 'state', path)['nodes'] if n['name'] == 'Text')
    assert text['position']['x'] == pytest.approx(-28)
    assert text['position']['y'] == pytest.approx(27)


def test_text_parent_anchor_args_win_over_measurement_mismatch():
    cfg = {'._WndType': 'Text', '._Parent': 'Root', 'AnchorDst': 'Root',
           'AnchorArgs': 'CENTER,CENTER,0,0', 'HAlign': '1', 'VAlign': '1',
           'Width': '20', 'Height': '10', '$Text': 'Test', 'OrgText': '1'}
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        'Root': {'status': 'final', 'rect': {'x': 0, 'y': 0, 'w': 100, 'h': 80}, 'parentRect': None},
        'Text': {'status': 'final', 'rect': {'x': 12, 'y': 8, 'w': 20, 'h': 10},
                 'parentRect': {'x': 0, 'y': 0, 'w': 100, 'h': 80}},
    }}
    _, objects, report = build({'Text': cfg}, layout_facts=facts)
    widget = component(objects, 'cc.Widget')
    assert widget['_alignFlags'] == 18
    assert widget['_horizontalCenter'] == 0 and widget['_verticalCenter'] == 0
    assert any(w['code'] == 'anchor_measurement_mismatch' for w in report['warnings'])


def test_text_anchor_path_without_args_uses_inline_alignment():
    builder, objects, report = build({
        'Handle': {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '111', 'Height': '28'},
        'Text_Enchant_SwitchEquip': {
            '._WndType': 'Text', '._Parent': 'Handle', 'AnchorDst': '../',
            'HAlign': '1', 'VAlign': '1', 'Width': '111', 'Height': '28',
            '$Text': 'Test', 'OrgText': '1', 'AutoSize': '1',
        },
    })
    add_position_widgets(objects, builder.sections, 'Root', report)
    text = next(o for o in objects if o.get('__type__') == 'cc.Node'
                and o['_name'] == 'Text_Enchant_SwitchEquip')
    widget = next(objects[r['__id__']] for r in text['_components']
                  if objects[r['__id__']].get('__type__') == 'cc.Widget')
    assert widget['_alignFlags'] == 18
    assert widget['_left'] == 0 and widget['_top'] == 0


def test_ordinary_widget_reanchors_after_parent_resize(tmp_path):
    builder, objects, report = build({
        'Child': {'._WndType': 'WndWindow', '._Parent': 'Root',
                  'Left': '12', 'Top': '8', 'Width': '20', 'Height': '10'},
    })
    add_position_widgets(objects, builder.sections, 'Root', report)
    root = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Root')
    root['_contentSize'].update(width=140, height=110)
    path = tmp_path / 'ordinary-resize.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-',
              request=symbolic_plan(objects, 'ordinary-resize'))
    child = next(n for n in call_json('prefab_render', 'state', path)['nodes'] if n['name'] == 'Child')
    assert child['position']['x'] == pytest.approx(-48)
    assert child['position']['y'] == pytest.approx(42)


def test_layout_child_keeps_component_controlled_position():
    builder, objects, report = build({
        'Flow': {'._WndType': 'WndContainer', '._Parent': 'Root',
                 'ContainerType': '1', 'Width': '50', 'Height': '50'},
        'Child': {'._WndType': 'WndWindow', '._Parent': 'Flow',
                  'Width': '20', 'Height': '10'},
    })
    positioning = add_position_widgets(objects, builder.sections, 'Root', report)
    child = next(o for o in objects if o.get('__type__') == 'cc.Node' and o['_name'] == 'Child')
    assert not any(objects[r['__id__']].get('__type__') == 'cc.Widget'
                   for r in child['_components'])
    record = next(item for item in positioning['nodes'] if item['node'] == 'Child')
    assert record['mode'] == 'component_controlled'


def test_refresh_report_catches_reflow_and_skips_hidden_nodes(tmp_path):
    _, objects, _ = build({'Flow': {'._WndType': 'WndContainer', '._Parent': 'Root',
        'ContainerType': '1', 'Width': '50', 'Height': '50'},
        'A': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': '30', 'Height': '20', 'Left': '8'},
        'B': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': '30', 'Height': '20'},
        'Hidden': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'LockShowAndHide': '1'}})
    graph = symbolic_plan(objects, 'refresh')
    plan = {'kind': 'ini-migration-plan', 'inputs': [], 'resources': [], 'graphPlan': graph,
        'toolHashes': {r['path']: r['actual'] for r in verify_tools()['files']},
        'simplifications': [], 'bindings': {}, 'warnings': [], 'adapterContract': {'required': False}}
    result = execute_plan(plan, tmp_path / 'refresh.prefab', tmp_path / 'result.json')
    refresh = result['layoutRefresh']
    assert refresh['status'] == 'needs_review' and refresh['checked'] == 4
    assert {d['node'] for d in refresh['differences']} == {'A', 'B'}
    assert refresh['skipped'][0]['node'] == 'Hidden'
    assert result['status'] == 'needs_review'
    assert result['warnings'][0]['code'] == 'layout_refresh_changes_geometry'
    assert plan['warnings'] == []
