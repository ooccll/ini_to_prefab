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


def test_bulletin_scroll_hierarchy_positions_and_component_refs():
    builder, objects, report = graph(sections())
    apply_script_scrolls(builder, [MATCH])
    add_position_widgets(objects, builder.sections, builder.root_name, report)
    nodes = {obj['_name']: obj for obj in objects if obj['__type__'] == 'cc.Node'}

    def children(name):
        return [objects[r['__id__']]['_name'] for r in nodes[name]['_children']]

    def components(name):
        return {objects[r['__id__']]['__type__']: objects[r['__id__']] for r in nodes[name]['_components']}

    assert children(builder.root_name) == [MATCH['handle']]
    assert children(MATCH['handle']) == ['Scroll_BulletinContent']
    assert children('Scroll_BulletinContent') == ['BulletinContent', MATCH['track']]
    assert children(MATCH['track']) == ['Btn_Split', 'Btn_Up', 'Btn_Down']
    assert set(components(MATCH['handle'])) == {'cc.Mask', 'cc.Widget'}
    assert set(components('Scroll_BulletinContent')) == {'cc.ScrollView', 'cc.Widget'}
    assert not components('BulletinContent')
    assert nodes['Scroll_BulletinContent']['_trs']['array'][:2] == [-104, -76.5]
    assert nodes['BulletinContent']['_trs']['array'][:2] == [0, 0]
    assert nodes[MATCH['track']]['_trs']['array'][:2] == [120.5, 4.5]
    assert nodes['Btn_Up']['_trs']['array'][:2] == [-10.5, 79]
    assert nodes['Btn_Down']['_trs']['array'][:2] == [-10.5, -61]
    for name, xy, align in (('Text_Bulletin_Content', [0, 153], 0), ('Text_Bulletin_Data', [0, 63], 2)):
        assert nodes[name]['_trs']['array'][:2] == xy
        assert nodes[name]['_anchorPoint']['x'] == 0 and nodes[name]['_anchorPoint']['y'] == 1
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
    assert widget['_alignFlags'] == 45 and objects[widget['_target']['__id__']] is nodes[MATCH['handle']]
    plan = symbolic_plan(objects, 'bulletin')
    assert sum(c['type'] == 'cc.Button' for c in plan['components']) == 3
    assert all(c['node'] != 'n/source/Handle_BulletinMessage' for c in plan['components'] if c['type'] == 'cc.Button')
    assert next(n['key'] for n in plan['nodes'] if n['name'] == 'BulletinContent').startswith('n/internal/')
    binding = builder.visual_bindings[MATCH['track']]['nativeScrollbar']
    assert binding['sourcePaths']['Btn_Up'] == 'LoginPassword/Btn_Up'
    assert binding['targetPaths']['Btn_Up'].endswith('/Scroll_BulletinContent/Scroll_Bulletin/Btn_Up')
    assert not any(w['code'] == 'item_events_partial' for w in report['warnings'])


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
    ('clip', '裁剪区域之外'), ('hidden_handle', '显隐独立'), ('hidden_track', '显隐独立'),
    ('scale', '旋转、缩放'), ('anchor', 'Widget'), ('stretch', 'Widget'), ('locked', '显隐约束'),
    ('parent_layout', 'Layout'), ('interposed', '原绘制顺序'), ('zero_thumb', '点击区域'), ('no_travel', '行程'),
])
def test_graph_conflicts_are_reported_before_reparenting(change, reason):
    src = sections()
    src[MATCH['track']]['Left'] = '185'
    if change == 'clip':
        src[MATCH['track']]['Left'] = '400'
    elif change == 'anchor':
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
