from collections import OrderedDict
from pathlib import Path
import copy

import pytest

from ini_to_prefab.audit import graph_facts
from ini_to_prefab.core import PrefabBuilder, AtlasResolver, ConversionOptions
from ini_to_prefab.planning import simplify, symbolic_plan, execute_plan
from ini_to_prefab.toolkit import call_json, sha256, verify_tools, write_json


class Resolver:
    def resolve(self, image, frame):
        return {'uuid': 'frame', 'atlas_uuid': 'atlas', 'width': 100, 'height': 40}


def source():
    return OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '200', 'Height': '100'},
        'Btn': {'._WndType': 'WndButton', '._Parent': 'Root', 'Width': '100', 'Height': '40', 'Left': '20'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Btn', 'Width': '100', 'Height': '40'},
        'Bg': {'._WndType': 'Image', '._Parent': 'Handle', 'Width': '100', 'Height': '40', 'Image': 'test.UITex', 'Frame': '0'},
        'Label': {'._WndType': 'Text', '._Parent': 'Handle', 'Width': '80', 'Height': '20', 'Left': '10', 'Top': '10', '$Text': 'OK', 'OrgText': '1'},
    })


def build(sections):
    report = {'warnings': [], 'errors': []}
    return PrefabBuilder('Root', sections, report, Resolver()).build(), report


def audit_for(sections):
    return {'sections': sections, 'lua': {'evidence': []}}


def position(objects, name):
    i = next(i for i,o in enumerate(objects) if o.get('__type__') == 'cc.Node' and o['_name'] == name)
    x = y = 0
    while i is not None:
        n = objects[i]; x += n['_trs']['array'][0]; y += n['_trs']['array'][1]
        i = n['_parent']['__id__'] if n['_parent'] else None
    return x,y


def op(section, **extra):
    return {'section': section, 'luaReviewed': True, 'reason': 'fixture contains only a static container', **extra}


def test_fold_handle_preserves_world_positions_and_sibling_order():
    sections = source(); sections['Handle']['Left'] = '7'
    objects, _ = build(sections)
    folded, changes, bindings = simplify(objects, audit_for(sections), {'collapseHandles': [op('Handle')]})
    assert position(objects, 'Bg') == position(folded, 'Bg')
    assert position(objects, 'Label') == position(folded, 'Label')
    btn = next(o for o in folded if o.get('_name') == 'Btn')
    assert [folded[r['__id__']]['_name'] for r in btn['_children']] == ['Image_Btn', 'Bg', 'Label']
    assert len(symbolic_plan(folded, 'test')['nodes']) == 5
    assert bindings['Handle']['runtimeAlias'] is False


def test_merge_button_background_and_label_property_generate_valid_native_prefab(tmp_path):
    sections = source(); objects, _ = build(sections)
    decisions = {'collapseHandles': [op('Handle')],
                 'buttonBackgrounds': [op('Bg', button='Btn', image='Bg')],
                 'buttonLabels': [{'button': 'Btn', 'label': 'Label'}]}
    folded, changes, bindings = simplify(objects, audit_for(sections), decisions)
    plan = symbolic_plan(folded, 'test')
    output = tmp_path / 'test.prefab'
    call_json('prefab_tool', 'create', str(output), '--force', '--allow-unknown', '--plan', '-', request=plan)
    assert call_json('prefab_tool', 'validate', str(output))['errors'] == 0
    tree = call_json('prefab_tool', 'tree', str(output))['root']
    assert len(tree['children']) == 1
    btn = tree['children'][0]
    assert [n['name'] for n in btn['children']] == ['Image_Btn', 'Label']
    assert {c['type'] for c in btn['components']} == {'cc.Button'}
    assert {c['type'] for c in btn['children'][0]['components']} == {'cc.Sprite'}
    btn_node = next(o for o in folded if o.get('_name') == 'Btn')
    button = folded[btn_node['_components'][0]['__id__']]
    target = folded[button['_N$target']['__id__']]
    assert target['_name'] == 'Image_Btn'
    assert position(folded, 'Image_Btn') == position(objects, 'Bg')
    assert bindings['Bg']['renderNode'] == 'Image_Btn'
    assert bindings['Label']['renderNodeRequired'] is True
    assert output.with_suffix('.prefab.meta').exists()


@pytest.mark.parametrize('hazard', ['lua', 'reference', 'layout', 'unknown', 'unreviewed'])
def test_fold_refuses_independent_or_unknown_behavior(hazard):
    sections = source(); audit = audit_for(sections); operation = op('Handle')
    if hazard == 'lua': audit['lua']['evidence'] = [{'sections': ['Handle'], 'line': 1}]
    if hazard == 'reference': sections['Root']['ScrollHandle'] = 'Handle'
    if hazard == 'layout': sections['Handle']['HandleType'] = '3'
    if hazard == 'unknown': sections['Handle']['EventID'] = '1'
    if hazard == 'unreviewed': operation['luaReviewed'] = False
    objects,_ = build(sections)
    with pytest.raises(ValueError): simplify(objects, audit, {'collapseHandles': [operation]})


def test_translated_background_is_not_merged():
    sections = source(); sections['Bg']['Left'] = '3'
    objects,_=build(sections)
    with pytest.raises(ValueError, match='transform'):
        simplify(objects, audit_for(sections), {'collapseHandles': [op('Handle')], 'buttonBackgrounds':[op('Bg',button='Btn',image='Bg')]})


def test_merge_keeps_an_existing_button_state_sprite():
    sections = source()
    objects, _ = build(sections)
    button, = [obj for obj in objects if obj['__type__'] == 'cc.Button']
    button['pressedSprite'] = {'__uuid__': 'pressed-frame'}
    decisions = {'collapseHandles': [op('Handle')],
                 'buttonBackgrounds': [op('Bg', button='Btn', image='Bg')]}
    with pytest.raises(ValueError, match='already has state sprites'):
        simplify(objects, audit_for(sections), decisions)
    assert objects[button['_N$target']['__id__']]['_components'] == []


def test_widget_forward_reference_resolves_after_all_nodes():
    sections = source(); sections['Btn']['AnchorDst']='Label'; sections['Btn']['AnchorArgs']='CENTER,CENTER,0,0'
    objects, report=build(sections)
    widget=next(o for o in objects if o.get('__type__')=='cc.Widget')
    assert objects[widget['_target']['__id__']]['_name']=='Label'
    assert not any(w['code']=='widget_target_missing' for w in report['warnings'])


def test_explicit_scroll_content_wins_over_first_child_and_no_false_missing():
    sections=OrderedDict({'Root':{'._WndType':'WndFrame','Width':'100','Height':'100'},
        'Scroll':{'._WndType':'WndScroll','._Parent':'Root','ScrollHandle':'Content'},
        'Decoration':{'._WndType':'Image','._Parent':'Scroll'},
        'Content':{'._WndType':'Handle','._Parent':'Scroll'}})
    objects, report=build(sections)
    scroll=next(o for o in objects if o.get('__type__')=='cc.ScrollView')
    assert objects[scroll['content']['__id__']]['_name']=='Content'
    assert not any(w['code']=='scroll_content_missing' for w in report['warnings'])
    assert not any(o.get('__type__')=='cc.Layout' for o in objects)


def test_graph_reports_cycle_and_missing_parent():
    result=graph_facts({'A':{'._Parent':'B'},'B':{'._Parent':'A'},'C':{'._Parent':'Missing'}})
    assert result['cycles']==[['A','B']]
    assert result['missingParents']==[{'section':'C','parent':'Missing'}]


def test_frame_resolver_does_not_guess_by_submeta_order(tmp_path):
    root=tmp_path/'atlas';root.mkdir()
    import plistlib
    from PIL import Image
    Image.new('RGBA',(1,1)).save(root/'test.png')
    from ini_to_prefab.core import _write_atlas_meta
    packed = {'metadata': {'textureFileName': 'test.png', 'realTextureFileName': 'test.png', 'size': '{1,1}'},
              'frames': {'unrelated.png': {'frame': '{{0,0},{1,1}}', 'offset': '{0,0}', 'sourceSize': '{1,1}'}}}
    (root/'test.plist').write_bytes(plistlib.dumps(packed))
    _write_atlas_meta(root/'test', packed, 'test')
    report={'warnings':[]}
    resolver = AtlasResolver(ConversionOptions(tmp_path/'x.ini', tmp_path, tmp_path, root,
        visual_assets={'images': {'test': {'rawPath': 'test.UITex', 'emptyFrames': []}}}), report)
    assert resolver.resolve('test.UITex',0) is None
    assert any(w['code']=='atlas_meta_invalid' for w in report['warnings'])


def test_execute_rejects_changed_source_before_creating_output(tmp_path):
    source_file=tmp_path/'source.lua';write_json(source_file,{'initial':True})
    inputs=[{'path':str(source_file),'sha256':sha256(source_file)}]
    write_json(source_file,{'changed':True})
    plan={'kind':'ini-migration-plan','inputs':inputs,'resources':[]}
    with pytest.raises(ValueError,match='changed'):
        execute_plan(plan,tmp_path/'out.prefab',tmp_path/'report.json')
    assert not (tmp_path/'out.prefab').exists()


def test_validation_failure_is_recorded_and_not_reported_as_success(tmp_path,monkeypatch):
    import ini_to_prefab.planning as planning
    objects,_=build(source())
    plan={'kind':'ini-migration-plan','inputs':[],'resources':[],
          'toolHashes':{r['path']:r['actual'] for r in verify_tools()['files']},
          'graphPlan':symbolic_plan(objects,'validation-failure'), 'simplifications':[], 'bindings':{},
          'warnings':[], 'adapterContract':{'required':False}}
    real=planning.call_json
    def call(name,*args,**kwargs):
        if args[0]=='validate': raise RuntimeError('injected validation failure')
        return real(name,*args,**kwargs)
    monkeypatch.setattr(planning,'call_json',call)
    result=execute_plan(plan,tmp_path/'out.prefab',tmp_path/'report.json')
    assert result['ok'] is False and result['status']=='failed'
    assert result['stages']['structuralValidation']=='failed'


def test_normal_is_a_reserved_top_level_parent_only_for_frame_types():
    facts=graph_facts({'Screen':{'._WndType':'WndFrame','._Parent':'Normal'},'Child':{'._WndType':'Handle','._Parent':'Screen'}})
    assert facts['roots']==['Screen'] and facts['missingParents']==[]
    assert graph_facts({'Child':{'._WndType':'Handle','._Parent':'Normal'}})['missingParents']


def test_flex_does_not_implicitly_become_a_scrollview():
    sections=OrderedDict({'Root':{'._WndType':'WndFrame'},'Flex':{'._WndType':'WndFlexContainer','._Parent':'Root'}})
    objects,report=build(sections)
    assert not any(o.get('__type__')=='cc.ScrollView' for o in objects)
    assert any(w['code']=='container_mapping_requires_decision' for w in report['warnings'])


def test_default_label_font_is_an_explicit_preview_fallback():
    objects,report=build(source())
    label=next(o for o in objects if o.get('__type__')=='cc.Label')
    assert label['_N$file'] is None and label['_isSystemFontUsed'] is True
    assert any(w['code']=='font_mapping_unresolved' for w in report['warnings'])


@pytest.mark.parametrize('declared,expected', [('1', False), ('0', True), (None, True)])
def test_initial_visibility_survives_prefab_serialization(tmp_path, declared, expected):
    sections = OrderedDict({
        'Root': {'._WndType': 'WndFrame'},
        'Window': {'._WndType': 'WndWindow', '._Parent': 'Root'},
        'Button': {'._WndType': 'WndButton', '._Parent': 'Window'},
        'CheckBox': {'._WndType': 'WndCheckBox', '._Parent': 'Window'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Window'},
        'Image': {'._WndType': 'Image', '._Parent': 'Handle'},
        'Text': {'._WndType': 'Text', '._Parent': 'Handle'},
    })
    if declared is not None:
        for cfg in sections.values():
            cfg['LockShowAndHide'] = declared
    objects, report = build(sections)
    assert not any(w['code'] == 'wnd_visibility_lifecycle_review' for w in report['warnings'])
    path = tmp_path / 'Visibility.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'visibility-fixture'))
    assert call_json('prefab_tool', 'validate', path)['errors'] == 0
    matches = call_json('prefab_tool', 'find', path, '--name', '.*')['matches']
    assert {n['name'] for n in matches} == set(sections) | {'Image_Btn'}
    for match in matches:
        node = call_json('prefab_tool', 'info', path, '--id', match['id'])['object']
        assert node['_active'] is (True if match['name'] == 'Image_Btn' else expected), match['name']


def test_render_validation_requires_explicit_coordinate_origins(tmp_path):
    from ini_to_prefab.validation import validate_renders
    with pytest.raises(ValueError,match='origins'):
        validate_renders(tmp_path/'source.ini',tmp_path/'out.prefab',tmp_path/'renders',canvas=(100,100),mode='canvas')
    assert not (tmp_path/'renders').exists()
