from collections import OrderedDict

import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.validation import inspect_layout_refresh


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return None


def aligned_handle(align='1', handle_type='3', multiline=False, evidence='final', overflow='0'):
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '300', 'Height': '100'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '222',
                   'Height': '50' if multiline else '21', 'HandleType': handle_type,
                   'HAlign': align, 'VAlign': '1'},
        'A': {'._WndType': 'Text', '._Parent': 'Handle', 'Width': '70', 'Height': '16',
              'OrgText': '1', '$Text': 'Pets:', 'ShowAll': overflow},
        'B': {'._WndType': 'Text', '._Parent': 'Handle', 'Width': '24', 'Height': '16',
              'OrgText': '1', '$Text': '123', 'ShowAll': overflow},
    })
    left = (222 - 94) / (2 if align == '1' else 1)
    rects = {
        'Root': {'x': 0, 'y': 0, 'w': 300, 'h': 100},
        'Handle': {'x': 20, 'y': 10, 'w': 222, 'h': 50 if multiline else 21},
        'A': {'x': 20 + left, 'y': 10, 'w': 70, 'h': 16},
        'B': {'x': 20 + left + 70, 'y': 10, 'w': 24, 'h': 16},
    }
    if multiline:
        rects['A']['x'] = 20 + (222 - 70) / (2 if align == '1' else 1)
        rects['B'].update(x=20 + (222 - 24) / (2 if align == '1' else 1), y=35)
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        name: {'status': 'final', 'rect': rect,
               'parentRect': rects.get(sections[name].get('._Parent'))}
        for name, rect in rects.items()}}
    if evidence == 'missing-child':
        facts['nodes']['B'].update(status='missing', rect=None)
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(),
                            layout_facts=None if evidence == 'none' else facts)
    objects = builder.build()
    nodes = {o['_name']: o for o in objects if o.get('__type__') == 'cc.Node'}
    before = {n: (dict(nodes[n]['_anchorPoint']), list(nodes[n]['_trs']['array']),
                  dict(nodes[n]['_contentSize'])) for n in ('A', 'B')}
    positioning = add_position_widgets(objects, sections, 'Root', report)
    return objects, nodes, before, report, positioning


@pytest.mark.parametrize('align', ['1', '2'])
@pytest.mark.parametrize('handle_type', ['1', '2', '3', '4'])
@pytest.mark.parametrize('multiline', [False, True])
def test_aligned_handle_survives_native_layout_refresh(tmp_path, align, handle_type, multiline):
    objects, nodes, before, report, positioning = aligned_handle(align, handle_type, multiline)
    assert not any(o.get('__type__') == 'cc.Layout' for o in objects)
    assert set(nodes) == {'Root', 'Handle', 'A', 'B'}
    for name in ('A', 'B'):
        node = nodes[name]
        assert (node['_anchorPoint'], node['_trs']['array'], node['_contentSize']) == before[name]
        assert all(objects[r['__id__']]['__type__'] != 'cc.Widget' for r in node['_components'])
        assert next(r for r in positioning['nodes'] if r['node'] == name)['mode'] == 'static_handle_alignment'
    warning = next(w for w in report['warnings'] if w['code'] == 'handle_alignment_static')
    assert warning['layoutStatus'] == 'final' and warning['unresolvedNodes'] == []
    assert warning['sourceAlignment']['HAlign'] == align
    assert warning['dynamicLayoutImplemented'] is False
    graph = symbolic_plan(objects, 'handle-alignment')
    path = tmp_path / 'aligned.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-', request=graph)
    assert inspect_layout_refresh(path, graph)['status'] == 'matched'
    state = {n['name']: n for n in call_json('prefab_render', 'state', path)['nodes']}
    if not multiline:
        left = state['A']['position']['x'] - 35 + 111
        right = 111 - state['B']['position']['x'] - 12
        assert (left, right) == pytest.approx((64, 64) if align == '1' else (128, 0))


@pytest.mark.parametrize('evidence,unresolved', [('none', ['Handle', 'A', 'B']), ('missing-child', ['B'])])
def test_missing_final_evidence_is_not_claimed_as_restored(evidence, unresolved):
    objects, _, _, report, _ = aligned_handle(evidence=evidence)
    assert not any(o.get('__type__') == 'cc.Layout' for o in objects)
    warning = next(w for w in report['warnings'] if w['code'] == 'handle_alignment_static')
    assert warning['layoutStatus'] == 'unresolved'
    assert warning['unresolvedNodes'] == unresolved


def test_autosized_labels_report_size_changes_without_grid_reflow(tmp_path):
    objects, _, before, _, _ = aligned_handle(overflow='1')
    graph = symbolic_plan(objects, 'handle-alignment')
    path = tmp_path / 'measured.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-', request=graph)
    refresh = inspect_layout_refresh(path, graph)
    assert {'A', 'B'} & {d['node'] for d in refresh['differences']}
    state = {n['name']: n for n in call_json('prefab_render', 'state', path)['nodes']}
    for name in ('A', 'B'):
        assert state[name]['position']['x'] == pytest.approx(before[name][1][0])
        assert state[name]['position']['y'] == pytest.approx(before[name][1][1])
