import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.core import add_position_widgets
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.lua_bind import _remap_bindings
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.validation import inspect_layout_refresh
from test_hd_scrollbars import build_hd, scene
from test_native_mapping import build


def inset_handle(*, nested=True, vertical=True, layout=True, **overrides):
    data = scene(vertical, external_arrow=True,
        Content={'._Parent': 'Background' if nested else 'Scroll', 'Left': '3', 'Top': '7',
                 'Width': '80', 'Height': '85', 'HandleType': '3' if layout else '0', 'PixelScroll': '1'},
        Row={'._WndType': 'Handle', '._Parent': 'Content', 'Width': '30', 'Height': '20'},
        Background={'._WndType': 'Handle', '._Parent': 'Scroll', 'Width': '100', 'Height': '100'},
        Decoration={'._WndType': 'Handle', '._Parent': 'Background', 'Width': '10', 'Height': '10'})
    for name, attrs in overrides.items():
        data[name].update(attrs)
    return data


def world(objects, index):
    x = y = 0
    while index is not None:
        node = objects[index]
        x += node['_trs']['array'][0]
        y += node['_trs']['array'][1]
        index = (node.get('_parent') or {}).get('__id__')
    return x, y


@pytest.mark.parametrize('nested,vertical,layout', [(True, True, True), (False, True, True),
                                                    (True, False, True), (True, True, False)])
def test_normalized_handle_preserves_background_and_world_positions(tmp_path, nested, vertical, layout):
    sections = inset_handle(nested=nested, vertical=vertical, layout=layout)
    before, original, _ = build(sections)
    b, objects, report = build_hd(sections, layout_arrangement=True)
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    view = objects[scroll['node']['__id__']]
    assert view['_parent'] == {'__id__': b.node_ids['Scroll']}
    assert view['_name'] == 'ScrollView'
    assert objects[b.node_ids['Background']]['_parent'] == {'__id__': b.node_ids['Scroll']}
    assert not any(objects[r['__id__']]['__type__'] == 'cc.ScrollView'
                   for r in objects[b.node_ids['Scroll']]['_components'])
    content = objects[b.node_ids['Content']]
    assert content['_parent'] == scroll['node']
    assert content['_contentSize'] == view['_contentSize']
    assert scroll['showScrollBar'] and not scroll['cancelInnerEvents']
    bar = objects[scroll['_N$verticalScrollBar' if vertical else '_N$horizontalScrollBar']['__id__']]
    assert bar['handleButton'] and bar['incrementButton'] and bar['decrementButton']
    for name in ('Row', 'Background', 'Decoration', 'Track', 'Thumb', 'ArrowNext'):
        assert world(objects, b.node_ids[name]) == pytest.approx(world(original, before.node_ids[name]))
    masks = [objects[r['__id__']] for r in view['_components'] if objects[r['__id__']]['__type__'] == 'cc.Mask']
    assert len(masks) == 1 and masks[0]['node'] == scroll['node']
    assert not any(objects[r['__id__']]['__type__'] == 'cc.Mask' for r in content['_components'])
    binding = b.visual_bindings['Track']['nativeScrollbar']['handleViewport']
    assert binding['padding'] == {'left': 3, 'top': 7, 'right': 17, 'bottom': 8}
    assert binding['targetPaths']['ArrowNext'].endswith('/ScrollView/Track/ArrowNext')
    if layout:
        component, = [objects[r['__id__']] for r in content['_components']
                       if objects[r['__id__']]['__type__'] == 'cc.Layout']
        assert (component['_N$paddingLeft'], component['_N$paddingTop'],
                component['_N$paddingRight'], component['_N$paddingBottom']) == (3, 7, 17, 8)
    assert not any(w['code'] in ('native_scrollbar_unmapped', 'scroll_nested_viewport_review') for w in report['warnings'])
    add_position_widgets(objects, b.sections, 'Root', report)
    path = tmp_path / 'normalized.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'normalized'))
    assert call_json('prefab_tool', 'validate', path, '--force')['errors'] == 0
    assert inspect_layout_refresh(path, symbolic_plan(objects, 'normalized'))['differences'] == []


@pytest.mark.parametrize('overrides', [
    {'Thumb': {'PivotScaleX': '.8'}},
    {'Background': {'Alpha': '128'}},
    {'Content': {'Left': '-4'}},
    {'Content': {'AutoSize': '1'}},
    {'Content': {'Alpha': '128'}},
    {'Background': {'EventID': '1'}},
    {'Background': {'EventID': '512', 'LockShowAndHide': '1'}},
    {'Track': {'Type': '0'}},
])
def test_handle_normalization_is_optional_for_scrollbar_binding(overrides):
    b, objects, report = build_hd(inset_handle(**overrides), layout_arrangement=True)
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    bar = objects[scroll['_N$verticalScrollBar']['__id__']]
    assert objects[bar['node']['__id__']]['_parent'] == scroll['node']
    assert bar['handleButton'] and scroll['content'] == {'__id__': b.node_ids['Content']}
    if 'Content' in overrides or 'Background' in overrides:
        assert objects[b.node_ids['Content']]['_parent'] == {'__id__': b.node_ids['Background']}
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])


@pytest.mark.parametrize('hidden', [False, True], ids=['mouse-area', 'initially-hidden'])
def test_nested_menu_handle_binds_hidden_thumb_and_retains_content_geometry(hidden):
    sections = inset_handle(layout=not hidden, Background={} if hidden else {'EventID': '512', 'AutoSize': '1'},
                            Content={'LockShowAndHide': '1'} if hidden else {'EventID': '512'},
                            Track={'AutoResizeSlideButton': '0' if hidden else '1', 'PageStepCount': '1'},
                            Thumb={'LockShowAndHide': '1', 'Width': '14'})
    old, before, _ = build(sections)
    b, objects, report = build_hd(sections, layout_arrangement=True)
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    bar = objects[scroll['_N$verticalScrollBar']['__id__']]
    assert scroll['showScrollBar'] and objects[bar['_scrollView']['__id__']] is scroll
    for field, name in [('handleButton', 'Thumb'), ('decrementButton', 'ArrowPrev'), ('incrementButton', 'ArrowNext')]:
        assert objects[bar[field]['__id__']]['node'] == {'__id__': b.node_ids[name]}
    assert not objects[b.node_ids['Thumb']]['_active']
    assert world(objects, b.node_ids['Row']) == pytest.approx(world(before, old.node_ids['Row']))
    handle = objects[b.node_ids['Content']]
    assert handle['_active'] is (not hidden)
    binding = b.visual_bindings['Track']['nativeScrollbar']
    if hidden:
        inner = objects[scroll['content']['__id__']]
        assert scroll['content'] == scroll['_N$content'] == handle['_parent']
        assert inner['_active'] and inner['_parent'] == scroll['node']
        assert inner['_contentSize'] == objects[scroll['node']['__id__']]['_contentSize']
        assert inner['_children'] == [{'__id__': b.node_ids['Content']}]
        siblings = objects[scroll['node']['__id__']]['_children']
        assert siblings.index(scroll['content']) < siblings.index(bar['node'])
        assert handle['_contentSize'] == before[old.node_ids['Content']]['_contentSize']
        assert binding['handleViewport']['targetPaths']['Content'] == binding['handleViewport']['nativeContentPath'] + '/Content'
    else:
        assert scroll['content'] == {'__id__': b.node_ids['Content']}
        assert handle['_parent'] == scroll['node']
        assert objects[b.node_ids['Decoration']]['_parent'] == {'__id__': b.node_ids['Background']}
        for name in ('Content', 'Background'):
            assert any(objects[r['__id__']]['__type__'] == 'cc.Button' for r in objects[b.node_ids[name]]['_components'])
        assert any('冒泡路径' in line and 'Background' in line for line in binding['limitations'])
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])


def test_hidden_lua_type_does_not_redirect_a_binding_to_the_scroll_view():
    old_b, old, _ = build(inset_handle())
    root = old[0]['data']['__id__']
    values = []
    for kind in (0, 8):
        values.append({'__id__': len(old)})
        old.append({'__type__': 'cc.LuaVariable', 'name': 'scroll' if kind else 'host', 'type': kind,
                    '_node': {'__id__': old_b.node_ids['Scroll']}})
    old[root]['_components'].append({'__id__': len(old)})
    old.append({'__type__': 'cc.LuaBind', 'node': {'__id__': root}, 'scriptPath': 'UI/Panel', 'variables': values})
    _, new, _ = build_hd(inset_handle(), layout_arrangement=True)
    graph = symbolic_plan(new, 'normalized')
    merged, _ = _remap_bindings(old, graph)
    warnings = []
    merged.apply(graph, warnings)
    assert not warnings
    value_keys = {value['key'] for value in merged.values}
    assert all(ref['$ref'] in value_keys for ref in merged.components[0]['attrs']['variables'])
    assert any(c['node'] == 'n/internal/Scroll/handle-scroll-view' and c['type'] == 'cc.ScrollView'
               for c in graph['components'])
    nodes = {obj['attrs']['name']: (obj['attrs']['type'], obj['attrs']['_node']['$ref']) for obj in merged.values}
    assert nodes == {'host': (0, 'n/source/Scroll'), 'scroll': (8, 'n/source/Scroll')}


@pytest.mark.parametrize('vertical', [True, False])
@pytest.mark.parametrize('state', [{'ButtonDisable': '1'}, {'LockShowAndHide': '1'}, {'Alpha': '0'},
                                  {'ButtonDisable': '1', 'LockShowAndHide': '1', 'Alpha': '0'}])
def test_arrow_state_does_not_prevent_binding_when_view_is_normalized(vertical, state):
    sections = inset_handle(vertical=vertical, ArrowPrev=state, ArrowNext=state)
    old_b, old, _ = build(sections)
    b, objects, _ = build_hd(sections, layout_arrangement=True)
    bar, = [o for o in objects if o['__type__'] == 'cc.Scrollbar']
    for field, name in [('decrementButton', 'ArrowPrev'), ('incrementButton', 'ArrowNext')]:
        button = objects[bar[field]['__id__']]
        node = objects[b.node_ids[name]]
        previous = old[old_b.node_ids[name]]
        assert button['node'] == {'__id__': b.node_ids[name]}
        assert node['_parent'] == {'__id__': b.node_ids['ArrowContainer' if name == 'ArrowPrev' else 'Track']}
        assert node['_active'] == previous['_active']
        assert node['_opacity'] == previous['_opacity']
        assert button['_N$interactable'] is (state.get('ButtonDisable') != '1')
        image = objects[button['_N$target']['__id__']]
        assert image['_opacity'] == (0 if state.get('Alpha') == '0' else 255)
        assert world(objects, b.node_ids[name]) == pytest.approx(world(old, old_b.node_ids[name]))


@pytest.mark.parametrize('nested', [False, True])
def test_missing_second_track_does_not_cancel_first_axis(nested):
    sections = inset_handle() if nested else scene()
    sections['Scroll']['HorScrollBar'] = 'MissingTrack'
    b, objects, report = build_hd(sections, layout_arrangement=True)
    bars = [o for o in objects if o['__type__'] == 'cc.Scrollbar']
    assert len(bars) == 1
    assert any(w['code'] == 'native_scrollbar_unmapped' and w['node'] == 'MissingTrack' for w in report['warnings'])
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    assert scroll['horizontal'] and scroll['vertical'] and scroll['_N$verticalScrollBar']
    assert '_N$horizontalScrollBar' not in scroll


@pytest.mark.skipif(not DEFAULT_ASSETS_ROOT.is_dir() or not shutil.which('node'),
                    reason='requires the installed HD Creator project and Node.js')
@pytest.mark.parametrize('has_thumb', [True, False])
def test_hidden_scrollbar_exports_a_scrollable_view(has_thumb):
    sections = scene(Scroll={'ScrollButtonUp': ''}, Track={'LockShowAndHide': '1', 'Alpha': '0'})
    if not has_thumb:
        del sections['Thumb']
    _, objects, _ = build_hd(sections)
    result = subprocess.run(['node', str(Path(__file__).with_name('verify_hd_export.js')), '-',
                             str(DEFAULT_ASSETS_ROOT.parent)], input=json.dumps(objects),
                            capture_output=True, text=True, encoding='utf-8', timeout=60, check=True)
    scroll, = json.loads(result.stdout)['root']['children']
    view = scroll['object']
    assert view['direction'] == 'Vertical' and not view.get('showScrollBar')
    assert view['innerContainerSize']['h'] == 200
    if has_thumb:
        bar = view['verticalScrollBar']
        assert bar['handlePath'] == 'Thumb' and not bar.get('decrementButtonPath')
        assert bar['incrementButtonPath'] == 'ArrowContainer/ArrowNext'
        assert bar['track']['object']['enabled'] is False and not bar.get('wheelScrollStep')
    else:
        assert not view.get('verticalScrollBar')


@pytest.mark.skipif(not DEFAULT_ASSETS_ROOT.is_dir() or not shutil.which('node'),
                    reason='requires the installed HD Creator project and Node.js')
@pytest.mark.parametrize('special_state,hidden_content', [(False, False), (True, False), (True, True)])
def test_normalized_scroll_background_layout_and_controls_survive_hd_export(special_state, hidden_content):
    state = {'ButtonDisable': '1', 'LockShowAndHide': '1', 'Alpha': '0'} if special_state else {}
    sections = inset_handle(ArrowPrev=state, ArrowNext=state,
                            Content={'LockShowAndHide': str(int(hidden_content))},
                            Thumb={'LockShowAndHide': str(int(hidden_content))})
    b, objects, _ = build_hd(sections, layout_arrangement=True)
    # Export the actual generated graph through the installed parser and FlatBuffers.
    result = subprocess.run(['node', str(Path(__file__).with_name('verify_hd_export.js')), '-',
                             str(DEFAULT_ASSETS_ROOT.parent)], input=json.dumps(objects),
                            capture_output=True, text=True, encoding='utf-8', timeout=60, check=True)
    root = json.loads(result.stdout)['root']
    host, = root['children']
    background, scroll = host['children']
    assert background['object']['name'] == 'Background'
    assert background['children'][0]['object']['name'] == 'Decoration'
    assert scroll['object_type'] == 'ScrollView'
    view = scroll['object']
    assert view['showScrollBar'] and view['direction'] == 'Vertical'
    assert view['verticalScrollBar']['handlePath'] == 'Thumb'
    assert view['verticalScrollBar']['incrementButtonPath'] == 'ArrowNext'
    assert view['verticalScrollBar']['decrementButtonPath'] == 'ArrowContainer/ArrowPrev'
    if special_state:
        track = view['verticalScrollBar']['track']
        for field in ('decrementButtonPath', 'incrementButtonPath'):
            control = track
            for part in view['verticalScrollBar'][field].split('/'):
                control = next(child for child in control['children']
                               if child['object'].get('node', child['object'])['name'] == part)
            assert control['object']['node']['enabled'] is False
            assert control['children'][0]['object']['opacity'] == 0
    assert view['innerContainerSize'] == {'w': 100, 'h': 100}
    child, = scroll['children']
    if hidden_content:
        assert child['object_type'] == 'Layout'
        assert child['object']['node']['name'] == 'Content'
        assert child['object']['node']['enabled'] is False
        assert child['object']['node']['contentSize'] == {'w': 80, 'h': 85}
        assert child['children'][0]['object']['name'] == 'Row'
        thumb, = [c for c in view['verticalScrollBar']['track']['children']
                  if c['object'].get('node', c['object'])['name'] == 'Thumb']
        assert thumb['object']['node']['enabled'] is False
    else:
        assert child['object']['name'] == 'Row'
        assert child['object']['position'] == {'x': 18, 'y': 83}
