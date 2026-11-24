from collections import OrderedDict
from copy import deepcopy
from itertools import permutations

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return {'uuid': f'frame-{frame}', 'atlas_uuid': 'atlas', 'width': 20, 'height': 20}


def sections():
    return OrderedDict({
        'Root': {'._WndType': 'WndFrame'},
        'Main': {'._WndType': 'WndPageSet', '._Parent': 'Root',
                 'Page_0': 'Later', 'CheckBox_0': 'TabLater', 'Page_1': 'First', 'CheckBox_1': 'TabFirst'},
        'TabLater': {'._WndType': 'WndCheckBox', '._Parent': 'Main'},
        'TabFirst': {'._WndType': 'WndCheckBox', '._Parent': 'Main'},
        'First': {'._WndType': 'WndPage', '._Parent': 'Main'},
        'HiddenChild': {'._WndType': 'Handle', '._Parent': 'First', 'LockShowAndHide': '1'},
        'Grandchild': {'._WndType': 'Image', '._Parent': 'HiddenChild'},
        'Later': {'._WndType': 'WndPage', '._Parent': 'Main'},
        'Nested': {'._WndType': 'WndPageSet', '._Parent': 'Later',
                   'Page_0': 'InnerLater', 'CheckBox_0': 'TabInnerLater', 'Page_1': 'InnerFirst', 'CheckBox_1': 'TabInnerFirst'},
        'InnerFirst': {'._WndType': 'WndPage', '._Parent': 'Nested'},
        'InnerChild': {'._WndType': 'Handle', '._Parent': 'InnerFirst'},
        'InnerLater': {'._WndType': 'WndPage', '._Parent': 'Nested'},
        'TabInnerLater': {'._WndType': 'WndCheckBox', '._Parent': 'Nested'},
        'TabInnerFirst': {'._WndType': 'WndCheckBox', '._Parent': 'Nested'},
        'UnboundPage': {'._WndType': 'WndPage', '._Parent': 'Main'},
    })


def build(s, **kwargs):
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', s, report, Resolver(), **kwargs)
    objects = builder.build()
    nodes = {o['_name']: o for o in objects if o.get('__type__') == 'cc.Node'}
    toggles = {objects[o['node']['__id__']]['_name']: o for o in objects if o.get('__type__') == 'cc.Toggle'}
    return builder, objects, nodes, toggles, report


def test_nested_groups_follow_tree_order_and_only_page_roots_change(tmp_path):
    s = sections()
    for name in ['First', 'InnerFirst']:
        s[name]['LockShowAndHide'] = '1'
    s['HiddenWindow'] = {'._WndType': 'WndWindow', '._Parent': 'InnerFirst', 'LockShowAndHide': '1'}
    builder, objects, nodes, toggles, _ = build(s)
    assert nodes['HiddenWindow']['_active'] is False
    assert nodes['First']['_active'] and not nodes['Later']['_active']
    assert nodes['InnerFirst']['_active'] and not nodes['InnerLater']['_active']
    assert toggles['TabFirst']['_N$isChecked'] and not toggles['TabLater']['_N$isChecked']
    assert toggles['TabInnerFirst']['_N$isChecked'] and not toggles['TabInnerLater']['_N$isChecked']
    assert nodes['HiddenChild']['_active'] is False
    assert nodes['Grandchild']['_active'] is True
    assert nodes['InnerChild']['_active'] is True  # inherited hidden parent remains independent
    assert nodes['UnboundPage']['_active'] is True
    assert [g['defaultPage'] for g in builder.page_defaults] == ['First', 'InnerFirst']
    for obj in objects:
        if obj.get('__type__') == 'cc.ToggleObject':
            assert all(objects[r['__id__']]['_name'] in {'First','Later','InnerFirst','InnerLater'}
                       for r in obj['activateList'] + obj['deactivateList'])
    path = tmp_path / 'PageDefaults.prefab'
    call_json('prefab_tool','create',path,'--plan','-','--force','--allow-unknown',request=symbolic_plan(objects,'page-defaults'))
    assert call_json('prefab_tool','validate',path)['errors'] == 0


def test_page_defaults_run_after_source_visibility_restore():
    s = sections()
    rectangle = {'x':0,'y':0,'w':100,'h':100}
    base = [{'name': name, 'visibility': {'paintEligible': name not in {'First','HiddenChild'},
             'blockingAncestor': name if name in {'First','HiddenChild'} else None}} for name in s]
    layout = {'clipOwners': [], 'snapshots': [{'nodes': base}], 'nodes': {
        name: {'status':'final','rect':rectangle,'parentRect':rectangle if name!='Root' else None} for name in s}}
    builder, objects, nodes, toggles, _ = build(s, layout_facts=layout)
    assert nodes['First']['_active'] and not nodes['Later']['_active']
    assert not nodes['HiddenChild']['_active']
    assert builder.page_defaults[0]['sourceDefaultPage'] == 'Later'
    assert builder.page_defaults[0]['expectedStateAdjustment'] is True
    class BeforeDefaults(PrefabBuilder):
        def _apply_page_defaults(self): pass
    before = BeforeDefaults('Root',s,{'warnings':[],'errors':[]},Resolver(),layout_facts=layout).build()
    before_active = {o['_name']: o['_active'] for o in before if o.get('__type__')=='cc.Node'}
    bound = {'First','Later','InnerFirst','InnerLater'}
    assert all(n['_active']==before_active[name] for name,n in nodes.items() if name not in bound)


def test_editor_initialization_preserves_defaults_in_every_callback_order():
    s = sections()
    s['Main'].update(Page_2='Third', CheckBox_2='TabThird')
    s['Third'] = {'._WndType': 'WndPage', '._Parent': 'Main'}
    s['TabThird'] = {'._WndType': 'WndCheckBox', '._Parent': 'Main'}
    s['HiddenWindow'] = {'._WndType': 'WndWindow', '._Parent': 'InnerFirst', 'LockShowAndHide': '1'}
    _, objects, nodes, toggles, _ = build(s)
    bindings = [o for o in objects if o.get('__type__') == 'cc.ToggleObject']
    expected = {name: node['_active'] for name, node in nodes.items()}
    assert nodes['First']['_active'] and nodes['InnerFirst']['_active']
    assert not any(nodes[name]['_active'] for name in ['Later', 'Third', 'InnerLater'])
    assert all(toggle['checkEvents'] == [] for toggle in toggles.values())
    for binding in bindings:
        assert len(binding['activateList']) == 1
        own_page = objects[binding['activateList'][0]['__id__']]['_name']
        other_pages = [objects[ref['__id__']]['_name'] for ref in binding['deactivateList']]
        assert other_pages == {'InnerFirst': ['InnerLater'], 'InnerLater': ['InnerFirst']}.get(own_page, [])

    for order in permutations(bindings):
        for name, active in expected.items():
            nodes[name]['_active'] = active
        for binding in order:
            checked = objects[binding['_toggle']['__id__']]['_N$isChecked']
            # Match CCToggleObject.toggleCallback, including the unchecked branch.
            for field, active in [('activateList', checked), ('deactivateList', not checked)]:
                for ref in binding[field]:
                    objects[ref['__id__']]['_active'] = active
            assert {name: node['_active'] for name, node in nodes.items()} == expected


def test_two_tabs_keep_pages_exclusive_when_only_the_new_tab_emits_toggle():
    _, objects, nodes, toggles, _ = build(sections())
    bindings = {objects[obj['node']['__id__']]['_name']: obj for obj in objects
                if obj.get('__type__') == 'cc.ToggleObject'}
    assert nodes['First']['_active'] and not nodes['Later']['_active']
    assert not objects[toggles['TabFirst']['toggleGroup']['__id__']]['allowSwitchOff']

    for selected, other, shown, hidden in (
        ('TabLater', 'TabFirst', 'Later', 'First'),
        ('TabLater', 'TabFirst', 'Later', 'First'),
        ('TabFirst', 'TabLater', 'First', 'Later'),
    ):
        if not toggles[selected]['_N$isChecked']:
            toggles[selected]['_N$isChecked'] = True
            # CCToggleGroup clears the old checkmark without invoking its callback.
            toggles[other]['_N$isChecked'] = False
            for field, active in [('activateList', True), ('deactivateList', False)]:
                for ref in bindings[selected][field]:
                    objects[ref['__id__']]['_active'] = active
        assert nodes[shown]['_active'] and not nodes[hidden]['_active']
        assert nodes['HiddenChild']['_active'] is False
        assert nodes['InnerFirst']['_active'] and not nodes['InnerLater']['_active']


def test_tabs_inside_content_do_not_gain_inverse_visibility_bindings():
    s = sections()
    s['TabLater']['._Parent'] = 'First'
    _, objects, _, _, _ = build(s)
    outer_tabs = {'TabFirst', 'TabLater'}
    bindings = [obj for obj in objects if obj.get('__type__') == 'cc.ToggleObject'
                and objects[obj['node']['__id__']]['_name'] in outer_tabs]
    assert len(bindings) == 2
    assert all(binding['deactivateList'] == [] for binding in bindings)


def test_hd_button_extension_belongs_to_bound_tabs_only():
    s = sections()
    s['Standalone'] = {'._WndType': 'WndCheckBox', '._Parent': 'Root'}
    _, objects, _, _, _ = build(s, visual_assets={'hdCapabilities': {'buttonTouch': True, 'toggleImages': True}})
    assert {objects[obj['node']['__id__']]['_name'] for obj in objects if obj.get('__type__') == 'cc.ButtonExt'} == {
        'TabFirst', 'TabLater', 'TabInnerFirst', 'TabInnerLater',
    }


def test_missing_and_non_pageset_bindings_do_not_change_unrelated_nodes():
    s = sections()
    s['Main']['Page_0'] = 'DoesNotExist'
    s['Nested']['._WndType'] = 'WndWindow'
    builder, _, nodes, toggles, report = build(s)
    assert nodes['First']['_active']
    assert nodes['Later']['_active']  # no longer bound
    assert nodes['InnerFirst']['_active'] and nodes['InnerLater']['_active']
    assert [g['pageSet'] for g in builder.page_defaults] == ['Main']
    assert any(w['code']=='page_default_binding_invalid' for w in report['warnings'])
    s['Main']['CheckBox_1']='MissingToggle'
    builder, _, nodes, _, _ = build(s)
    assert builder.page_defaults[0]['status']=='skipped'
    assert nodes['First']['_active'] and nodes['Later']['_active']


def test_cross_group_and_ambiguous_bindings_are_diagnosed():
    s = sections()
    s['Main']['Page_0']='InnerFirst'
    builder, _, nodes, _, report = build(s)
    assert builder.page_defaults[0]['treeOrder']==['First']
    assert any(w['code']=='page_default_binding_invalid' for w in report['warnings'])
    s=sections();s['Main']['CheckBox_1']='TabLater'
    builder, _, nodes, _, report=build(s)
    assert builder.page_defaults[0]['reason']=='ambiguous_bindings'
    assert nodes['First']['_active'] and nodes['Later']['_active']


def test_toggle_and_render_sprite_use_new_default_state_without_mutating_facts():
    s=sections()
    for tab in ['TabFirst','TabLater']:
        s[tab].update(Image='ui/Image/Test.UITex',UnCheckAndEnable='1',CheckAndEnable='2',
                      UnCheckAndDisable='3',CheckAndDisable='4',CheckedAndEnableWhenMouseOver='5')
    facts={'nodes':{'TabFirst':{'state':{'checked':False}},'TabLater':{'state':{'checked':True,'disabled':True}}}}
    original=deepcopy(facts)
    assets={'fonts':{},'images':{'test':{'rawPath':'ui/Image/Test.UITex',
             'groups':{str(i):[{'frame_index':i+10,'interval_ms':0}] for i in range(1,6)}}}}
    builder,objects,nodes,toggles,_=build(s,visual_facts=facts,visual_assets=assets)
    assert toggles['TabFirst']['_N$normalSprite']=={'__uuid__':'frame-12'}
    assert toggles['TabFirst']['_N$hoverSprite']=={'__uuid__':'frame-15'}
    assert toggles['TabLater']['_N$normalSprite']=={'__uuid__':'frame-13'}
    for name in ['TabFirst','TabLater']:
        owner=objects[builder.sprite_targets[name]]
        sprite=next(objects[r['__id__']] for r in owner['_components'] if objects[r['__id__']]['__type__']=='cc.Sprite')
        assert sprite['_spriteFrame']==toggles[name]['_N$normalSprite']
    assert facts==original
    assert builder.visual_bindings['TabFirst']['targetState']['checked'] is True


def test_empty_pageset_does_not_activate_unbound_pages():
    s = OrderedDict({'Root':{'._WndType':'WndFrame'},
                     'Empty':{'._WndType':'WndPageSet','._Parent':'Root'},
                     'Page':{'._WndType':'WndPage','._Parent':'Empty'},
                     'Child':{'._WndType':'Handle','._Parent':'Page','LockShowAndHide':'1'}})
    builder, _, nodes, _, report=build(s)
    assert builder.page_defaults==[{'pageSet':'Empty','status':'skipped','reason':'no_resolved_pages'}]
    assert nodes['Page']['_active'] is True and nodes['Child']['_active'] is False
    assert any(w['code']=='page_default_no_resolved_pages' for w in report['warnings'])
