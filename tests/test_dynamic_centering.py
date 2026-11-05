from collections import OrderedDict
import copy

import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json, read_json, write_json


class Resolver:
    def resolve(self, *args):
        return None


def fixture():
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '500', 'Height': '400'},
        'Column': {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '224', 'Height': '171', 'HandleType': '3'},
        'Row': {'._WndType': 'Handle', '._Parent': 'Column', 'Width': '222', 'Height': '21',
                'HandleType': '3', 'HAlign': '1', 'VAlign': '1'},
        'Title': {'._WndType': 'Text', '._Parent': 'Row', 'Width': '70', 'Height': '16',
                  'OrgText': '1', '$Text': 'Pets:'},
        'Value': {'._WndType': 'Text', '._Parent': 'Row', 'Width': '24', 'Height': '16',
                  'OrgText': '1', '$Text': '123'},
    })
    rects = {'Root': (0, 0, 500, 400), 'Column': (20, 30, 224, 171), 'Row': (20, 30, 222, 21),
             'Title': (84, 30, 70, 16), 'Value': (154, 30, 24, 16)}
    y = 51
    for i, (width, height) in enumerate([(222, 49), (206, 38), (206, 38), (206, 38), (206, 38)]):
        name = f'Other{i}'
        sections[name] = {'._WndType': 'Handle', '._Parent': 'Column', 'Width': str(width), 'Height': str(height)}
        rects[name] = (20, y, width, height)
        y += height
    rects = {n: dict(zip(('x', 'y', 'w', 'h'), r)) for n, r in rects.items()}
    facts = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        n: {'status': 'final', 'rect': r, 'parentRect': rects.get(sections[n].get('._Parent'))}
        for n, r in rects.items()}}
    return sections, facts


def build(sections, facts):
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), layout_facts=facts)
    objects = builder.build()
    add_position_widgets(objects, sections, 'Root', report)
    return builder, objects, report


def test_mapping_preserves_identity_hierarchy_and_center():
    sections, facts = fixture()
    before = copy.deepcopy((sections, facts))
    b, objects, report = build(sections, facts)
    assert (sections, facts) == before
    graph = symbolic_plan(objects, 'centered')
    assert {n['name'] for n in graph['nodes']} == set(sections)
    for n in graph['nodes']:
        parent = sections[n['name']].get('._Parent')
        assert n['parent'] == (f'n/source/{parent}' if parent else None)
    layouts = {c['node']: c['attrs'] for c in graph['components'] if c['type'] == 'cc.Layout'}
    assert layouts['n/source/Column']['_N$layoutType'] == 2
    assert layouts['n/source/Column']['_resize'] == 0
    assert layouts['n/source/Row']['_N$layoutType'] == 1
    assert layouts['n/source/Row']['_resize'] == 1
    row = objects[b.node_ids['Row']]
    assert row['_contentSize']['width'] == 94
    assert row['_contentSize']['height'] == 21
    assert row['_anchorPoint']['x'] == .5
    assert row['_trs']['array'][:2] == [-1, 75]
    assert all(c['node'] not in {'n/source/Row', 'n/source/Title', 'n/source/Value'}
               for c in graph['components'] if c['type'] == 'cc.Widget')
    assert any(w['code'] == 'handle_dynamic_centering' and w['sourceWidth'] == 222 for w in report['warnings'])


@pytest.mark.parametrize('title,value', [('Pets:', '1'), ('Pets:', '123456789012345678901234567890'),
                                       ('Pets:', ''), ('Longer title:', '123'), ('', ''), ('Pets:', '123')])
def test_native_refresh_reflows_labels_without_moving_siblings(tmp_path, title, value):
    sections, facts = fixture()
    _, objects, _ = build(sections, facts)
    path = tmp_path / 'centered.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--plan', '-', request=symbolic_plan(objects, 'centered'))
    baseline = {n['name']: n for n in call_json('prefab_render', 'state', path)['nodes']}
    data = read_json(path)
    for obj in data:
        if obj.get('__type__') == 'cc.Label':
            name = data[obj['node']['__id__']]['_name']
            obj['_string'] = obj['_N$string'] = title if name == 'Title' else value
    write_json(path, data)
    state = {n['name']: n for n in call_json('prefab_render', 'state', path)['nodes']}
    a, b, row = (state[n] for n in ('Title', 'Value', 'Row'))
    left = a['position']['x'] - a['contentSize']['width'] / 2
    right = b['position']['x'] + b['contentSize']['width'] / 2
    assert left + right == pytest.approx(0)
    assert a['position']['x'] + a['contentSize']['width'] / 2 == pytest.approx(
        b['position']['x'] - b['contentSize']['width'] / 2)
    assert row['contentSize']['width'] == pytest.approx(right - left)
    assert row['contentSize']['height'] == 21
    for name in ['Row', *[f'Other{i}' for i in range(5)]]:
        assert state[name]['position'] == baseline[name]['position']


@pytest.mark.parametrize('conflict', ['missing', 'multicolumn', 'gap', 'pivot', 'hidden', 'multiline', 'scroll', 'anchor'])
def test_unproven_flow_keeps_static_positions(conflict):
    sections, facts = fixture()
    if conflict == 'missing': facts['nodes']['Value']['status'] = 'missing'
    if conflict == 'multicolumn': facts['nodes']['Other0']['rect']['y'] = 30
    if conflict == 'gap': facts['nodes']['Value']['rect']['x'] += 4
    if conflict == 'pivot': sections['Column']['PivotScaleX'] = '2'
    if conflict == 'hidden': sections['Title']['LockShowAndHide'] = '1'
    if conflict == 'multiline': sections['Value']['$Text'] = '1\n2'
    if conflict == 'scroll': sections['Root'].update({'._WndType': 'WndScroll', 'ScrollHandle': 'Column'})
    if conflict == 'anchor': sections['Value']['PivotX'] = '0'
    b, objects, report = build(sections, facts)
    row = objects[b.node_ids['Row']]
    assert not any(objects[r['__id__']]['__type__'] == 'cc.Layout' for r in row['_components'])
    assert row['_contentSize']['width'] == 222
    assert any(w['code'] == 'handle_centering_static' for w in report['warnings'])
    for name in ('Title', 'Value'):
        assert not any(objects[r['__id__']]['__type__'] == 'cc.Widget'
                       for r in objects[b.node_ids[name]]['_components'])
