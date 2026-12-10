import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.script_scroll_graph import apply_script_scrolls
from test_native_mapping import Resolver


MATCH = {'handle': 'Handle_BulletinMessage', 'track': 'Scroll_Bulletin', 'thumb': 'Btn_Split',
         'decrement': 'Btn_Up', 'increment': 'Btn_Down', 'pixelStep': 10}


def sections():
    def child(kind, parent, x, y, w, h, **extra):
        return {'._WndType': kind, '._Parent': parent, 'Left': str(x), 'Top': str(y),
                'Width': str(w), 'Height': str(h), **extra}
    return {
        'Handle_BulletinMessage': child('Handle', 'Root', 1, 0, 208, 153, EventID='2048'),
        'Text_Bulletin_Content': child('Text', MATCH['handle'], 0, 0, 208, 80, HAlign='0'),
        'Text_Bulletin_Data': child('Text', MATCH['handle'], 0, 90, 208, 80, HAlign='2'),
        'Scroll_Bulletin': child('WndNewScrollBar', 'Root', 218, 5, 15, 134, Type='1'),
        'Btn_Split': child('WndButton', MATCH['track'], 0, 0, 14, 89),
        'Btn_Up': child('WndButton', 'Root', 215, -7, 0, 0),
        'Btn_Down': child('WndButton', 'Root', 215, 133, 0, 0),
    }


def graph(source, hd=True, name='LoginPassword'):
    root = {'._WndType': 'WndFrame', 'Width': '208', 'Height': '153'}
    sections_by_name = {name: root}
    for section, cfg in source.items():
        sections_by_name[section] = dict(cfg)
        if cfg['._Parent'] == 'Root':
            sections_by_name[section]['._Parent'] = name
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder(name, sections_by_name, report, Resolver(),
                            visual_assets={'hdCapabilities': {'interactiveScrollbar': hd}})
    return builder, builder.build(), report


def world_rect(objects, node_id):
    """Accumulate the unrotated, positive scales and translations in these fixtures."""
    node = objects[node_id]
    size, anchor = node['_contentSize'], node['_anchorPoint']
    left, bottom = -size['width'] * anchor['x'], -size['height'] * anchor['y']
    right, top = left + size['width'], bottom + size['height']
    while node is not None:
        trs = node['_trs']['array']
        x, y, sx, sy = trs[0], trs[1], trs[7], trs[8]
        left, right = x + sx * left, x + sx * right
        bottom, top = y + sy * bottom, y + sy * top
        node = objects[node['_parent']['__id__']] if node['_parent'] else None
    return left, bottom, right, top


def test_script_bound_arrows_keep_binding_and_authored_state():
    src = sections()
    for name in (MATCH['decrement'], MATCH['increment']):
        src[name].update(ButtonDisable='1', LockShowAndHide='1', Alpha='0')
    builder, objects, report = graph(src)
    initial = {name: world_rect(objects, builder.node_ids[name])
               for name in (MATCH['decrement'], MATCH['increment'])}
    apply_script_scrolls(builder, [MATCH])
    bar, = [o for o in objects if o['__type__'] == 'cc.Scrollbar']
    for field, role in [('decrementButton', 'decrement'), ('incrementButton', 'increment')]:
        name = MATCH[role]
        button = objects[bar[field]['__id__']]
        node = objects[builder.node_ids[name]]
        assert button['node'] == {'__id__': builder.node_ids[name]}
        assert node['_parent'] == {'__id__': builder.node_ids[MATCH['track']]}
        assert not node['_active'] and not button['_N$interactable']
        assert objects[button['_N$target']['__id__']]['_opacity'] == 0
        assert world_rect(objects, builder.node_ids[name]) == pytest.approx(initial[name])


def fixed_rects(builder):
    return {role: world_rect(builder.objects, builder.node_ids[MATCH[role]])
            for role in ('handle', 'track', 'thumb', 'decrement', 'increment')}


def test_bulletin_scroll_hierarchy_positions_and_component_refs():
    builder, objects, report = graph(sections())
    before = fixed_rects(builder)
    original_labels = {name: world_rect(objects, builder.node_ids[name])
                       for name in ('Text_Bulletin_Content', 'Text_Bulletin_Data')}
    physical_scale = 232 / 208
    # A source layout probe can already have installed the rectangle mask.
    handle_id = builder.node_ids[MATCH['handle']]
    mask_id = builder._mask(MATCH['handle'], handle_id, {})
    objects[handle_id]['_components'].append({'__id__': mask_id})
    apply_script_scrolls(builder, [MATCH])
    add_position_widgets(objects, builder.sections, builder.root_name, report)
    nodes = {obj['_name']: obj for obj in objects if obj['__type__'] == 'cc.Node'}

    def children(name):
        return [objects[r['__id__']]['_name'] for r in nodes[name]['_children']]

    def components(name):
        return {objects[r['__id__']]['__type__']: objects[r['__id__']] for r in nodes[name]['_components']}

    assert children(builder.root_name) == [MATCH['handle']]
    assert children(MATCH['handle']) == ['Scroll_BulletinContent']
    assert children('Scroll_BulletinContent') == ['MashView', MATCH['track']]
    assert children('MashView') == ['BulletinContent']
    assert children(MATCH['track']) == ['Btn_Split', 'Btn_Up', 'Btn_Down']
    assert set(components(MATCH['handle'])) == {'cc.Widget'}
    assert set(components('Scroll_BulletinContent')) == {'cc.ScrollView', 'cc.Widget'}
    clip = nodes['MashView']
    assert set(components('MashView')) == {'cc.Mask', 'cc.Widget'}
    assert objects[components('MashView')['cc.Mask']['node']['__id__']] is clip
    assert sum(o['__type__'] == 'cc.Mask' for o in objects) == 1
    clip_widget = components('MashView')['cc.Widget']
    clip_widget_target = clip_widget['_target'] or clip['_parent']
    assert clip_widget['_alignFlags'] == 13 and objects[clip_widget_target['__id__']] is nodes['Scroll_BulletinContent']
    assert all(clip_widget[k] == 0 for k in ('_left', '_top', '_bottom'))
    assert clip['_trs']['array'][:2] == [0, 0]
    assert clip['_trs']['array'][7:9] == [1, 1]
    assert clip['_contentSize']['width'] == pytest.approx(208 / physical_scale)
    assert clip['_contentSize']['height'] == 153
    assert clip['_anchorPoint'] == nodes['Scroll_BulletinContent']['_anchorPoint']
    assert world_rect(objects, nodes['BulletinContent']['_parent']['__id__']) == pytest.approx(before['handle'])
    assert not components('BulletinContent')
    assert nodes['Scroll_BulletinContent']['_trs']['array'][:2] == [-104, -76.5]
    assert nodes['BulletinContent']['_trs']['array'][:2] == [0, 0]
    scroll_node = nodes['Scroll_BulletinContent']
    assert scroll_node['_contentSize'] == nodes[MATCH['handle']]['_contentSize']
    assert scroll_node['_trs']['array'][7:9] == pytest.approx([physical_scale, 1])
    outer = world_rect(objects, nodes[MATCH['track']]['_parent']['__id__'])
    assert outer == pytest.approx((before['handle'][0], before['handle'][1], before['track'][2], before['handle'][3]))
    assert nodes[MATCH['track']]['_trs']['array'][:2] == pytest.approx([224.5 / physical_scale, 81])
    assert nodes[MATCH['track']]['_trs']['array'][7:9] == pytest.approx([1 / physical_scale, 1])
    for role, rect in fixed_rects(builder).items():
        assert rect == pytest.approx(before[role])
    assert before['track'][0] - before['handle'][2] == 9
    assert nodes['Btn_Up']['_trs']['array'][:2] == [-10.5, 79]
    assert nodes['Btn_Down']['_trs']['array'][:2] == [-10.5, -61]
    for name, xy, align in (('Text_Bulletin_Content', [0, 153], 0), ('Text_Bulletin_Data', [0, 63], 2)):
        assert nodes[name]['_trs']['array'][:2] == xy
        assert nodes[name]['_anchorPoint']['x'] == 0 and nodes[name]['_anchorPoint']['y'] == 1
        assert nodes[name]['_trs']['array'][7:9] == pytest.approx([1 / physical_scale, 1])
        assert world_rect(objects, builder.node_ids[name]) == pytest.approx(original_labels[name])
        label = components(name)['cc.Label']
        assert 'cc.Widget' not in components(name)
        assert label['_N$horizontalAlign'] == align and label['_N$verticalAlign'] == 0
        assert label['_N$overflow'] == 3 and label['_enableWrapText']
        assert label['_lineHeight'] == label['_fontSize'] + 5
    view = components('Scroll_BulletinContent')['cc.ScrollView']
    bar = components(MATCH['track'])['cc.Scrollbar']
    assert view['vertical'] and not view['horizontal'] and not view['elastic'] and view['showScrollBar']
    assert not view['cancelInnerEvents']
    assert objects[view['_N$verticalScrollBar']['__id__']] is bar
    assert objects[view['_N$content']['__id__']] is nodes['BulletinContent']
    assert objects[bar['_scrollView']['__id__']] is view
    assert bar['fixedHandleLength'] and not bar['enableAutoHide']
    assert (bar['scrollStep'], bar['wheelScrollStep']) == (20, 10)
    for field, match_key in [('handleButton', 'thumb'), ('decrementButton', 'decrement'), ('incrementButton', 'increment')]:
        assert objects[bar[field]['__id__']] is components(MATCH[match_key])['cc.Button']
    widget = components('Scroll_BulletinContent')['cc.Widget']
    assert widget['_alignFlags'] == 13 and objects[widget['_target']['__id__']] is nodes[MATCH['handle']]
    assert all(widget[k] == 0 for k in ('_left', '_top', '_bottom'))
    plan = symbolic_plan(objects, 'bulletin')
    assert sum(c['type'] == 'cc.Button' for c in plan['components']) == 3
    assert all(c['node'] != 'n/source/Handle_BulletinMessage' for c in plan['components'] if c['type'] == 'cc.Button')
    assert next(n['key'] for n in plan['nodes'] if n['name'] == 'BulletinContent').startswith('n/internal/')
    binding = builder.visual_bindings[MATCH['track']]['nativeScrollbar']
    assert binding['sourcePaths']['Btn_Up'] == 'LoginPassword/Btn_Up'
    assert binding['targetPaths']['Btn_Up'].endswith('/Scroll_BulletinContent/Scroll_Bulletin/Btn_Up')
    assert not any(w['code'] == 'item_events_partial' for w in report['warnings'])


def test_bulletin_compensates_nonzero_label_x_without_changing_its_source_width():
    src = sections()
    src['Text_Bulletin_Data'].update(Left='11', Width='190')
    builder, objects, _ = graph(src)
    date_id = builder.node_ids['Text_Bulletin_Data']
    before = world_rect(objects, date_id)
    apply_script_scrolls(builder, [MATCH])
    date = objects[date_id]
    assert date['_trs']['array'][0] == pytest.approx(11 * 208 / 232)
    assert date['_contentSize']['width'] == 190
    assert world_rect(objects, date_id) == pytest.approx(before)


@pytest.mark.parametrize('case', ['auto_width', 'third_item', 'non_label', 'left_track', 'above_viewport'])
def test_horizontal_compensation_requires_two_labels_fixed_width_and_right_side_overflow(case):
    src = sections()
    if case == 'auto_width':
        src[MATCH['handle']]['AutoSize'] = '1'
    elif case == 'third_item':
        src['Extra'] = {'._Parent': MATCH['handle'], '._WndType': 'Text'}
    elif case == 'non_label':
        src['Text_Bulletin_Data']['._WndType'] = 'Handle'
    elif case == 'left_track':
        src[MATCH['track']]['Left'] = '-25'
    elif case == 'above_viewport':
        src[MATCH['track']]['Top'] = '-10'
    builder, objects, _ = graph(src)
    before = fixed_rects(builder)
    apply_script_scrolls(builder, [MATCH])
    scroll, = (o for o in objects if o['__type__'] == 'cc.ScrollView')
    owner = objects[scroll['node']['__id__']]
    assert owner['_contentSize']['width'] == 208 and owner['_trs']['array'][7] == 1
    assert fixed_rects(builder) == before


@pytest.mark.parametrize(('control', 'left', 'inside'), [
    ('track', 194, True),       # Flush with the right edge, still entirely inside.
    ('track', 195, False),      # A single pixel outside the mask.
    ('track', 400, False),      # Detached track at source coordinates.
    ('track', -20, False),      # Track to the left of the text.
    ('decrement', 206, False),  # Only an arrow crosses the edge.
    ('thumb', 22, False),       # The track fits; its local thumb extends beyond the view.
])
def test_content_mask_excludes_only_exterior_fixed_controls(control, left, inside):
    src = sections()
    src[MATCH['track']]['Left'] = '185'
    src[MATCH['decrement']].update(Left='183', Top='1', Width='8', Height='8')
    src[MATCH['increment']].update(Left='183', Top='142', Width='8', Height='8')
    src[MATCH[control]]['Left'] = str(left)
    builder, objects, _ = graph(src, name='OtherScreen')
    before = fixed_rects(builder)
    apply_script_scrolls(builder, [MATCH])

    scroll, = (o for o in objects if o['__type__'] == 'cc.ScrollView')
    mask, = (o for o in objects if o['__type__'] == 'cc.Mask')
    bar, = (o for o in objects if o['__type__'] == 'cc.Scrollbar')
    assert fixed_rects(builder) == before
    assert objects[scroll['node']['__id__']]['_trs']['array'][7] == 1
    assert objects[builder.node_ids[MATCH['track']]]['_parent'] == scroll['node']
    assert objects[scroll['_N$verticalScrollBar']['__id__']] is bar
    content = objects[scroll['_N$content']['__id__']]
    mask_id = mask['node']['__id__']
    assert world_rect(objects, mask_id) == before['handle']
    if inside:
        assert mask_id == builder.node_ids[MATCH['handle']]
        assert content['_parent'] == scroll['node']
    else:
        assert objects[mask_id]['_name'] == 'MashView'
        assert objects[mask_id]['_parent'] == scroll['node']
        assert content['_parent'] == mask['node']


@pytest.mark.parametrize('panel_name', ['LoginPassword', 'OtherPanel'])
def test_external_track_uses_authored_viewport_anchor_and_preserves_existing_view_node(panel_name):
    src = sections()
    src[MATCH['handle']].update(PivotX='0.25', PivotY='0.75')
    src['MashView'] = {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '8', 'Height': '8'}
    builder, objects, _ = graph(src, name=panel_name)
    before = fixed_rects(builder)
    existing_view_id = builder.node_ids['MashView']
    original_parent = objects[existing_view_id]['_parent']
    apply_script_scrolls(builder, [MATCH])

    for role, rect in fixed_rects(builder).items():
        assert rect == pytest.approx(before[role])
    assert objects[existing_view_id]['_name'] == 'MashView'
    assert objects[existing_view_id]['_parent'] == original_parent
    mask, = (o for o in objects if o['__type__'] == 'cc.Mask')
    clip_id = mask['node']['__id__']
    assert clip_id != existing_view_id and objects[clip_id]['_name'] == 'MashView'
    assert world_rect(objects, clip_id) == pytest.approx(before['handle'])
    assert world_rect(objects, builder.node_ids[MATCH['track']])[0] == pytest.approx(before['handle'][2] + 9)


def test_script_scroll_uses_final_paths_even_when_moved_items_share_generated_names():
    src = sections()
    for name in ('Scroll_BulletinContent', 'BulletinContent'):
        src[name] = {'._WndType': 'Text', '._Parent': MATCH['handle'], 'Width': '8', 'Height': '8'}
    builder, objects, report = graph(src)
    apply_script_scrolls(builder, [MATCH])
    assert not any(w['code'] == 'script_scroll_unmapped' for w in report['warnings'])
    binding = builder.visual_bindings[MATCH['track']]['nativeScrollbar']
    for name, role in [('Scroll_BulletinContent', 'script-scroll-view'), ('BulletinContent', 'script-scroll-content')]:
        assert binding['targetPaths'][name].endswith('/MashView/BulletinContent/' + name)
        assert binding['internalTargetPaths'][role].endswith('/' + name)
        assert binding['internalTargetPaths'][role] != binding['targetPaths'][name]
    content_ref = next(o for o in objects if o['__type__'] == 'cc.ScrollView')['_N$content']
    assert objects[content_ref['__id__']]['_migrationOrigin']['role'] == 'script-scroll-content'


def test_clip_avoids_track_when_they_become_siblings():
    src = sections()
    src['MashView'] = src.pop(MATCH['track'])
    src[MATCH['thumb']]['._Parent'] = 'MashView'
    builder, objects, _ = graph(src)
    apply_script_scrolls(builder, [{**MATCH, 'track': 'MashView'}])
    mask = next(o for o in objects if o['__type__'] == 'cc.Mask')
    clip = objects[mask['node']['__id__']]
    track = objects[builder.node_ids['MashView']]
    assert (clip['_name'], track['_name']) == ('MashView_', 'MashView')
    assert clip['_parent'] == track['_parent']


def test_generic_content_height_and_top_edge_follow_source_items():
    src = sections()
    src['Other'] = src.pop('Text_Bulletin_Data')
    src['Other'].update(Top='200', Height='50')
    src['Scroll_Bulletin']['Left'] = '185'
    builder, objects, _ = graph(src)
    apply_script_scrolls(builder, [MATCH])
    content = next(o for o in objects if o.get('_name') == 'BulletinContent')
    assert content['_contentSize']['height'] == 250
    assert content['_trs']['array'][:2] == [0, -97]
    assert objects[builder.node_ids['Other']]['_trs']['array'][:2] == [104, 25]
    assert objects[builder.node_ids[MATCH['track']]]['_trs']['array'][:2] == [191.5, 81]


def test_other_screen_with_the_same_node_names_uses_its_own_geometry_step_and_label_style():
    src = sections()
    src[MATCH['track']]['Left'] = '185'
    builder, objects, _ = graph(src, name='AnotherPanel')
    label = next(o for o in objects if o['__type__'] == 'cc.Label')
    original_label = dict(label)
    apply_script_scrolls(builder, [{**MATCH, 'pixelStep': 7}])
    bar = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    assert bar['wheelScrollStep'] == bar['scrollStep'] == 7
    assert label == original_label
    assert objects[builder.node_ids[MATCH['track']]]['_trs']['array'][:2] == [191.5, 81]


@pytest.mark.parametrize(('hd', 'change', 'reason'), [
    (False, {}, 'HD'),
    (True, {'EventID': '2049'}, '滚轮以外'),
])
def test_unrepresentable_scroll_keeps_the_complete_original_graph(hd, change, reason):
    src = sections()
    src[MATCH['handle']].update(change)
    builder, objects, report = graph(src, hd=hd)
    old = symbolic_plan(objects, 'unsupported-scroll')
    apply_script_scrolls(builder, [MATCH])
    assert symbolic_plan(objects, 'unsupported-scroll') == old
    assert any(w['code'] == 'script_scroll_unmapped' and reason in w['reason'] for w in report['warnings'])


@pytest.mark.parametrize(('change', 'reason'), [
    ('hidden_handle', '显隐独立'), ('hidden_track', '显隐独立'),
    ('scale', '旋转、缩放'), ('anchor', 'Widget'), ('stretch', 'Widget'), ('locked', '显隐约束'),
    ('parent_layout', 'Layout'), ('interposed', '原绘制顺序'), ('zero_thumb', '点击区域'), ('no_travel', '行程'),
])
def test_graph_conflicts_are_reported_before_reparenting(change, reason):
    src = sections()
    src[MATCH['track']]['Left'] = '185'
    if change == 'anchor':
        src['Text_Bulletin_Data']['AnchorDst'] = 'OtherNode'
    elif change == 'stretch':
        src[MATCH['increment']]['StretchAnchorDst'] = 'OtherNode'
    elif change == 'locked':
        src[MATCH['track']]['LockShowAndHide'] = '1'
    elif change == 'zero_thumb':
        src[MATCH['thumb']]['Width'] = '0'
    elif change == 'no_travel':
        src[MATCH['thumb']]['Height'] = '134'
    builder, objects, report = graph(src, name='OtherRoot')
    node_id = builder.node_ids
    if change in ('hidden_handle', 'hidden_track'):
        objects[node_id[MATCH['handle' if change == 'hidden_handle' else 'track']]]['_active'] = False
    elif change == 'scale':
        objects[node_id[MATCH['decrement']]]['_trs']['array'][7] = 2
    elif change == 'parent_layout':
        root = node_id[builder.root_name]
        objects[root]['_components'].append({'__id__': builder._layout(builder.root_name, root, {})})
    elif change == 'interposed':
        # A source label between the mask and the track can change drawing order.
        peer = node_id['Text_Bulletin_Content']
        objects[node_id[MATCH['handle']]]['_children'].remove({'__id__': peer})
        root = node_id[builder.root_name]
        objects[root]['_children'].insert(1, {'__id__': peer})
        objects[peer]['_parent'] = {'__id__': root}
    before = symbolic_plan(objects, 'conflict')
    apply_script_scrolls(builder, [MATCH])
    assert symbolic_plan(objects, 'conflict') == before
    assert any(w.get('code') == 'script_scroll_unmapped' and reason in w['reason'] for w in report['warnings'])
