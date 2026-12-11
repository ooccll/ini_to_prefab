from collections import OrderedDict
from pathlib import Path
import copy
import pytest

from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.layout import collect_layout,rect_geometry,compare_local_layout
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.validation import inspect_layout_refresh


class Resolver:
    def resolve(self,*args):return None


def facts(status='final'):
    return {'clipOwners':['Content'],'snapshots':[{'coordinateSpace':{'root':'Root'}}],
        'nodes':{'Root':{'status':'final','rect':{'x':100,'y':200,'w':200,'h':100},'parentRect':None},
        'Content':{'status':status,'rect':{'x':125,'y':210,'w':150,'h':80},
        'parentRect':{'x':100,'y':200,'w':200,'h':100}}}}


def sections():
    return OrderedDict({'Root':{'._WndType':'WndFrame','Width':'200','Height':'100'},
       'Content':{'._WndType':'Handle','._Parent':'Root','Width':'1','Height':'2','Left':'999',
                  'Top':'999','AnchorDst':'../','AnchorArgs':'TOPLEFT,TOPLEFT,25,10','StretchAnchorDst':'../'}})


def test_effective_geometry_and_clipping_survive_native_layout_evaluation(tmp_path):
    report={'warnings':[],'errors':[]}
    objects=PrefabBuilder('Root',sections(),report,Resolver(),layout_facts=facts()).build()
    path=tmp_path/'effective.prefab'
    call_json('prefab_tool','create',str(path),'--plan','-','--force','--allow-unknown',request=symbolic_plan(objects,'fixture'))
    state=call_json('prefab_render','state',str(path),'--canvas-w','1000','--canvas-h','600')
    check=compare_local_layout(facts(),state)
    assert check['ok'] and check['checked']==2
    content=next(n for n in state['nodes'] if n['name']=='Content')
    assert {c['type'] for c in content['components']}=={'cc.Mask'}
    assert content['position']['x']==0 and content['position']['y']==0


def test_hidden_prepass_is_not_used_as_final_geometry():
    report={'warnings':[],'errors':[]}
    objects=PrefabBuilder('Root',sections(),report,Resolver(),layout_facts=facts('hidden-prepass')).build()
    assert any(w['code']=='layout_not_final' for w in report['warnings'])
    assert rect_geometry(facts('hidden-prepass')['nodes']['Content']) is None
    assert next(n for n in objects if n.get('_name')=='Content')['_contentSize']['width']==1


def test_legitimate_final_zero_size_is_preserved():
    fact={'status':'final','rect':{'x':0,'y':0,'w':0,'h':0},'parentRect':{'x':0,'y':0,'w':100,'h':100}}
    assert rect_geometry(fact)==(0,0,-50,50)


def test_keeps_measured_size_and_declared_position_when_parent_placement_is_unknown():
    source = sections()
    source['Content'] = {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '1', 'Height': '2',
                         'Left': '15', 'Top': '5'}
    layout = facts('parent-not-final')
    layout['nodes']['Root']['status'] = 'runtime-unknown'
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', source, report, Resolver(), layout_facts=layout)
    objects = builder.build()
    child = objects[builder.node_ids['Content']]
    assert child['_contentSize'] == {'__type__': 'cc.Size', 'width': 150, 'height': 80}
    assert child['_trs']['array'][:2] == [-10, 5]
    assert {'code': 'layout_not_final', 'node': 'Content', 'status': 'parent-not-final'} in report['warnings']


@pytest.mark.parametrize('parent_status', ['runtime-unknown', 'final'])
@pytest.mark.parametrize('alignment, expected, position', [
    (None, {'_left': 21, '_top': 16}, (-79, 29)),
    (1, {'_horizontalCenter': -29, '_verticalCenter': 12}, (-29, 12)),
    (2, {'_right': 79, '_bottom': 40}, (71, -20)),
    ('CENTER,CENTER,-29,-12', {'_horizontalCenter': -29, '_verticalCenter': 12}, (-29, 12)),
    ('BOTTOMRIGHT,BOTTOMRIGHT,-79,-40', {'_right': 79, '_bottom': 40}, (21, -5)),
    ('TOPLEFT,TOPLEFT,21,16', {'_left': 21, '_top': 16, '_right': 79, '_bottom': 40}, (-29, 12)),
])
def test_widget_preserves_measured_margins_with_a_different_emitted_parent_size(
        parent_status, alignment, expected, position):
    source = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '300', 'Height': '120'},
        'Parent': {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '300', 'Height': '120'},
        'Child': {'._WndType': 'Handle', '._Parent': 'Parent', 'Left': '91', 'Top': '93'},
    })
    if isinstance(alignment, int):
        source['Child'].update({'._WndType': 'Text', 'HAlign': str(alignment), 'VAlign': str(alignment)})
    if isinstance(alignment, str):
        source['Child'].update({'._WndType': 'WndWindow', 'AnchorDst': '../', 'AnchorArgs': alignment})
        if alignment.startswith('TOPLEFT'):
            source['Child'].update(StretchAnchorDst='../', StretchAnchorArgs='true,-100,true,-56')
    root = {'x': 5, 'y': 13, 'w': 300, 'h': 120}
    measured_parent = dict(root, w=200, h=86)
    measured_child = {'x': 26, 'y': 29, 'w': 100, 'h': 30}
    # The parent either falls back to its INI size or is measured in a different visibility state.
    parent_rect = measured_parent if parent_status == 'runtime-unknown' else root
    layout = {'clipOwners': [], 'nodes': {
        'Root': {'status': 'final', 'rect': root},
        'Parent': {'status': parent_status, 'rect': parent_rect, 'parentRect': root, 'snapshot': 0},
        'Child': {'status': 'final', 'rect': measured_child, 'parentRect': measured_parent, 'snapshot': 1},
    }}
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', source, report, Resolver(), layout_facts=layout)
    objects = builder.build()
    add_position_widgets(objects, source, 'Root', report, layout)
    node_id = builder.node_ids['Child']
    child = objects[node_id]
    parent = objects[builder.node_ids['Parent']]
    widget = next(o for o in objects if o['__type__'] == 'cc.Widget' and o['node']['__id__'] == node_id)
    assert {field: widget[field] for field in expected} == expected
    assert parent['_contentSize'] == {'__type__': 'cc.Size', 'width': 300, 'height': 120}
    assert tuple(child['_trs']['array'][:2]) == position


def test_probe_records_page_and_visibility_state_without_editing_source(monkeypatch,tmp_path):
    import ini_to_prefab.layout as layout
    s=OrderedDict({'Root':{'._WndType':'WndFrame'},'Pages':{'._WndType':'WndPageSet','._Parent':'Root'},
      'Page':{'._WndType':'WndPage','._Parent':'Pages','LockShowAndHide':'1'}})
    requests=[]
    def query(*args,request):
        requests.append(request)
        activated=bool(request.get('state'))
        nodes=[]
        for name,cfg in s.items():
            final=name!='Page' or activated
            nodes.append({'name':name,'layoutStatus':'final' if final else 'not-in-final-layout',
                'stableRect':{'x':0,'y':0,'w':100,'h':100} if final else None,'layoutSources':{},
                'visibility':{'blockingAncestor':'Page' if not final else None,'clipChain':[]}})
        return {'data':{'coordinateSpace':{'origin':'layout-world','root':'Root'},'nodes':nodes},'diagnostics':[]}
    monkeypatch.setattr(layout,'call_json',query)
    result=collect_layout(tmp_path/'root.ini',s,probe_hidden=True)
    assert result['statusCounts']=={'final':3}
    assert requests[1]['state']==[{'section':'Page','field':'visible','value':'1'},
                                 {'section':'Pages','field':'page','value':'Page'}]
    assert not (tmp_path/'root.ini').exists()


@pytest.mark.parametrize('draw_style', ['0', '1'])
@pytest.mark.parametrize('locked', ['0', '1'])
def test_scroll_content_clip_chain_does_not_mask_the_scroll_window(tmp_path, draw_style, locked):
    source = OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '160'},
        'Scroll': {'._WndType': 'WndScroll', '._Parent': 'Root', 'Width': '100', 'Height': '100',
                   'ScrollContainer': 'List', 'LockShowAndHide': locked},
        'List': {'._WndType': 'WndContainer', '._Parent': 'Scroll', 'Top': '7',
                 'Width': '100', 'Height': '85', 'DrawStyle': draw_style},
        'Row': {'._WndType': 'WndWindow', '._Parent': 'List', 'Width': '100', 'Height': '20'},
        'Arrow': {'._WndType': 'WndButton', '._Parent': 'Scroll', 'Top': '-4', 'Width': '15', 'Height': '10'},
    })
    ini = tmp_path / 'ui' / 'Config' / 'Default' / 'Root.ini'
    ini.parent.mkdir(parents=True)
    lines = []
    for name, fields in source.items():
        lines.append(f'[{name}]')
        lines.extend(f'{key}={value}' for key, value in fields.items())
    ini.write_text('\n'.join(lines) + '\n', encoding='ascii')

    layout = collect_layout(ini, source, probe_hidden=True)
    expected_mask_nodes = ['List'] if draw_style == '1' else []
    assert layout['nodes']['Row']['visibility']['clipChain'] == ['Scroll', *expected_mask_nodes]
    assert layout['nodes']['Row']['snapshot'] == int(locked)
    assert layout['clipOwners'] == expected_mask_nodes

    saved_layout = dict(layout, clipOwners=['Scroll', *expected_mask_nodes])
    for layout_facts in (layout, saved_layout, None):
        builder = PrefabBuilder('Root', source, {'warnings': [], 'errors': []}, Resolver(), layout_facts=layout_facts)
        objects = builder.build()
        assert [objects[component['node']['__id__']]['_name'] for component in objects
                if component['__type__'] == 'cc.Mask'] == expected_mask_nodes
        scroll = next(component for component in objects if component['__type__'] == 'cc.ScrollView')
        assert scroll['_N$content'] == {'__id__': builder.node_ids['List']}
        assert objects[builder.node_ids['Arrow']]['_parent'] == {'__id__': builder.node_ids['Scroll']}


@pytest.mark.parametrize('show_all', ['0', '1'])
def test_label_show_all_size_changes_are_reported_after_refresh(tmp_path, show_all):
    report={'warnings':[],'errors':[]}
    s=sections();s['Content']['._WndType']='Text';s['Content']['OrgText']='1';s['Content']['$Text']='Short'
    s['Content']['ShowAll']=show_all
    f=facts();f['clipOwners']=[]
    objects=PrefabBuilder('Root',s,report,Resolver(),layout_facts=f).build()
    graph=symbolic_plan(objects,'label-fixture')
    path=tmp_path/'label.prefab'
    call_json('prefab_tool','create',str(path),'--plan','-','--force','--allow-unknown',request=graph)
    state=call_json('prefab_render','state',str(path),'--canvas-w','1000','--canvas-h','600')
    refresh=inspect_layout_refresh(path,graph)
    if show_all=='0':
        assert compare_local_layout(f,state)['ok']
        assert refresh['status']=='not_needed'
    else:
        assert not compare_local_layout(f,state)['ok']
        assert refresh['status']=='needs_review'
        assert {d['node'] for d in refresh['differences']}=={'Content'}


def test_layout_probes_do_not_make_hidden_pages_and_dialogs_visible():
    s=OrderedDict({'Root':{'._WndType':'WndFrame'},
      'Hidden':{'._WndType':'WndWindow','._Parent':'Root'},
      'Child':{'._WndType':'WndWindow','._Parent':'Hidden'},
      'Shown':{'._WndType':'WndPage','._Parent':'Root'}})
    rectangle={'x':0,'y':0,'w':100,'h':100}
    base=[{'name':'Root','visibility':{'paintEligible':True,'blockingAncestor':None}},
      {'name':'Hidden','visibility':{'paintEligible':False,'blockingAncestor':'Hidden'}},
      {'name':'Child','visibility':{'paintEligible':False,'blockingAncestor':'Hidden'}},
      {'name':'Shown','visibility':{'paintEligible':True,'blockingAncestor':None}}]
    layout={'clipOwners':[],'snapshots':[{'nodes':base}],
      'nodes':{n:{'status':'final','rect':rectangle,'parentRect':rectangle if n!='Root' else None} for n in s}}
    objects=PrefabBuilder('Root',s,{'warnings':[],'errors':[]},Resolver(),layout_facts=layout).build()
    nodes={o['_name']:o for o in objects if o.get('__type__')=='cc.Node'}
    assert nodes['Hidden']['_active'] is False
    assert nodes['Child']['_active'] is True  # its invisibility is inherited, not a permanent own hide
    assert nodes['Shown']['_active'] is True


@pytest.mark.parametrize('lock_hide', ['0', '1'])
def test_transparent_button_keeps_its_own_visibility_and_child_text(lock_hide):
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'Alpha': '0', 'LockShowAndHide': lock_hide},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Button'},
        'Text': {'._WndType': 'Text', '._Parent': 'Handle', 'Alpha': '220'},
    }
    rectangle = {'x': 0, 'y': 0, 'w': 100, 'h': 20}
    blocked = {'blockingAncestor': 'Button', 'paintEligible': False, 'reason': 'alpha-zero'}
    layout = {
        'clipOwners': [],
        'snapshots': [{'nodes': [{'name': name, 'visibility': blocked} for name in ('Button', 'Handle', 'Text')]}],
        'nodes': {name: {'status': 'final', 'rect': rectangle, 'parentRect': rectangle if name != 'Root' else None}
                  for name in sections},
    }
    builder = PrefabBuilder('Root', sections, {'warnings': []}, Resolver(), layout_facts=layout)
    objects = builder.build()
    nodes = {obj['_name']: obj for obj in objects if obj['__type__'] == 'cc.Node'}

    assert nodes['Button']['_active'] is (lock_hide == '0')
    assert builder.source_active('Button') == nodes['Button']['_active']
    assert nodes['Button']['_opacity'] == 255
    assert nodes['Image_Bg']['_active'] and nodes['Image_Bg']['_opacity'] == 0
    assert nodes['Handle']['_active'] and nodes['Text']['_active']
    assert nodes['Text']['_opacity'] == 220


@pytest.mark.parametrize('base_visibility', [
    {'paintEligible': False, 'blockingAncestor': 'HiddenPage'},
    {'paintEligible': False, 'blockingAncestor': 'Wnd_Shadow'},
    {'paintEligible': True, 'blockingAncestor': None},
    {},
])
def test_declared_window_hide_survives_parent_blocking_and_visible_probes(base_visibility):
    s = OrderedDict({
        'Root': {'._WndType': 'WndFrame'},
        'HiddenPage': {'._WndType': 'WndPage', '._Parent': 'Root'},
        'Wnd_Shadow': {'._WndType': 'WndWindow', '._Parent': 'HiddenPage', 'LockShowAndHide': '1'},
        'Handle_Shadow': {'._WndType': 'Handle', '._Parent': 'Wnd_Shadow'},
        'OrdinaryWindow': {'._WndType': 'WndWindow', '._Parent': 'HiddenPage'},
    })
    rectangle = {'x': 0, 'y': 0, 'w': 100, 'h': 100}
    base = [{'name': name, 'visibility': {'paintEligible': False, 'blockingAncestor': 'HiddenPage'}}
            for name in s if name != 'Root']
    next(n for n in base if n['name'] == 'Wnd_Shadow')['visibility'] = base_visibility
    visible = {'paintEligible': True, 'blockingAncestor': None}
    layout = {'clipOwners': [], 'snapshots': [{'nodes': base}, {
        'request': {'state': [{'section': 'HiddenPage', 'field': 'visible', 'value': '1'},
                              {'section': 'Wnd_Shadow', 'field': 'visible', 'value': '1'}]},
        'nodes': [{'name': name, 'visibility': visible} for name in s]}],
        'nodes': {name: {'status': 'final', 'rect': rectangle,
                        'parentRect': rectangle if name != 'Root' else None,
                        'snapshot': 1, 'visibility': visible} for name in s}}
    objects = PrefabBuilder('Root', s, {'warnings': [], 'errors': []}, Resolver(), layout_facts=layout).build()
    nodes = {o['_name']: o for o in objects if o.get('__type__') == 'cc.Node'}
    assert nodes['HiddenPage']['_active'] is False
    assert nodes['Wnd_Shadow']['_active'] is False
    assert nodes['Handle_Shadow']['_active'] is True
    assert nodes['OrdinaryWindow']['_active'] is True
