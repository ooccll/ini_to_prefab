from collections import OrderedDict
import json
from pathlib import Path
import subprocess

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.runtime_assets import runtime_asset, materialize_runtime_assets
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.visual import resource_frames


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return {'uuid': f'frame-{frame}', 'atlas_uuid': 'atlas', 'width': 20, 'height': 20}


def build(children, **kwargs):
    sections=OrderedDict({'Root': {'._WndType':'WndFrame','Width':'200','Height':'100'}, **children})
    report={'warnings':[],'errors':[]}
    b=PrefabBuilder('Root',sections,report,Resolver(),**kwargs)
    return b,b.build(),report


def components(objects,typ): return [o for o in objects if o.get('__type__')==typ]
def adapters(objects,name): return components(objects,runtime_asset(name)['classId'])


def test_animate_probe_current_frame_does_not_discard_sequence():
    frames=[{'frame_index':5,'interval_ms':100},{'frame_index':7,'interval_ms':200}]
    result=resource_frames({'._WndType':'Animate','Group':'2'},
        {'resource':{'frameKnown':True,'selectedFrame':5}}, {2:frames})
    assert result['normal']==frames


def test_animation_package_contains_reverse_order_start_and_interval_seconds(tmp_path):
    frames=[{'frame_index':5,'interval_ms':100},{'frame_index':7,'interval_ms':200}]
    b,objs,r=build({'A':{'._WndType':'Animate','._Parent':'Root','Image':'a','Group':'2','Reverse':'1','LoopCount':'3'}},
        visual_assets={'fonts':{},'images':{'a':{'rawPath':'a','groups':{'2':frames}}}})
    a=adapters(objs,'LegacyAnimate')[0]
    assert a['intervals']==[.1,.2] and a['reverse'] and a['loopCount']==3
    assert objs[a['sprite']['__id__']]['_spriteFrame']=={'__uuid__':'frame-5'}
    assert not any(w['code']=='animate_static_frame_only' for w in r['warnings'])
    out=tmp_path/'assets/Prefab/Test.prefab'
    materialize_runtime_assets(b.runtime_assets,out)
    out.parent.mkdir(parents=True,exist_ok=True)
    call_json('prefab_tool','create',out,'--plan','-','--force','--allow-unknown',request=symbolic_plan(objs,'animation'))
    assert call_json('prefab_tool','validate',out)['errors']==0


def test_editbox_component_references_padding_placeholder_font_and_private_strings():
    b,objs,_=build({'Edit':{'._WndType':'WndEdit','._Parent':'Root','Width':'100','Height':'40',
        'PaddingLeft':'4','PaddingRight':'6','PaddingTop':'3','PaddingBottom':'5',
        '$Text':'VALUE','TableType':'0','$Placeholder':'VALUE','OrgPlaceholder':'0','PlaceholderTableType':'1',
        'PlaceholderFontScheme':'2','PlaceholderFontColor':'red','PlaceholderAlpha':'123','PlaceholderLeft':'2',
        'PlaceholderHAlign':'2','PlaceholderVAlign':'0','Password':'1'}},
        string_tables={0:{'VALUE':'global'},1:{'VALUE':'private'}},colors={'red':(250,0,0)},
        visual_assets={'images':{},'fonts':{},'fontStyles':{'2':{'fontUuid':'font2','fontSize':24,'color':[0,0,0]}}})
    edit=components(objs,'cc.EditBox')[0]
    assert edit['_string']=='global' and edit['placeholder']=='private' and edit['inputFlag']==0
    label=objs[edit['placeholderLabel']['__id__']]; node=objs[label['node']['__id__']]
    assert label['__type__']=='cc.Label' and label['_string']=='private'
    assert label['_N$file']=={'__uuid__':'font2'} and label['_fontSize']==24
    assert label['_N$horizontalAlign']==2 and label['_N$verticalAlign']==0
    assert node['_contentSize']['width']==90 and node['_contentSize']['height']==32
    assert node['_trs']['array'][:2]==[-44,17] and node['_opacity']==123
    assert node['_color']['r']==250 and not node['_active']
    assert objs[edit['textLabel']['__id__']]['__type__']=='cc.Label'
    assert adapters(objs,'LegacyEditPadding')[0]['edit']=={'__id__':objs.index(edit)}


@pytest.mark.parametrize('cfg,overflow,ellipsis', [({'AutoSize':'1'},0,False), ({'AutoSize':'0'},1,False),
    ({'AutoSize':'1','AutoEtc':'1'},1,True), ({'Width':'100','Height':'20'},1,False)])
def test_text_size_and_ellipsis_config(cfg,overflow,ellipsis):
    _,objs,_=build({'Text':{'._WndType':'Text','._Parent':'Root','$Text':'long text','OrgText':'1',**cfg}})
    assert components(objs,'cc.Label')[0]['_N$overflow']==overflow
    assert bool(adapters(objs,'LegacyTextOverflow'))==ellipsis


def test_handle_adapter_owns_flow_without_competing_native_layout():
    _,objs,r=build({'H':{'._WndType':'Handle','._Parent':'Root','HandleType':'1','MinRowHeight':'17',
        'RowSpacing':'3','HAlign':'1','VAlign':'2','ContentVAlign':'1','IgnoreInvisibleChild':'0'},
        'Image':{'._WndType':'Image','._Parent':'H','Width':'20','Height':'10','LockShowAndHide':'1'},
        'Window':{'._WndType':'WndWindow','._Parent':'H'}})
    a=adapters(objs,'LegacyHandleLayout')[0]
    assert a['minRowHeight']==17 and a['hAlign']==1 and not a['ignoreInvisibleChild']
    assert [objs[v['__id__']]['_name'] for v in a['items']]==['Image']
    assert not components(objs,'cc.Layout')[0]['_enabled']
    assert not any(w['code']=='layout_component_partial' for w in r['warnings'])


def test_flex_package_includes_pinned_yoga_and_nested_settings(tmp_path):
    b,objs,_=build({'F':{'._WndType':'WndFlexContainer','._Parent':'Root','Width':'100','Height':'50','AutoLength':'1'},
        'N':{'._WndType':'WndFlexContainer','._Parent':'F','Width':'50','Height':'20','FlexGrow':'1','FlexMinWidth':'30'},
        'Decor':{'._WndType':'Image','._Parent':'F','Width':'40','Height':'40'}})
    aa=adapters(objs,'LegacyFlexLayout')
    assert len(aa)==2 and len(b.runtime_assets)==2
    assert [objs[v['__id__']]['_name'] for v in aa[0]['items']]==['N']
    assert json.loads(aa[0]['itemSettings'])[0]['MinWidth']=='30'
    out=tmp_path/'assets/Prefab/Test.prefab'
    materialize_runtime_assets(b.runtime_assets,out)
    file=tmp_path/'assets'/runtime_asset('LegacyFlexLayout')['path']
    yoga=runtime_asset('Yoga'); assert Path(tmp_path/'assets'/yoga['path']).is_file()
    assert Path(yoga['path']).stem in file.read_text()
    with pytest.raises(ValueError,match='missing its Yoga'):
        materialize_runtime_assets([runtime_asset('LegacyFlexLayout')],out,dry_run=True)


def test_scrollbar_explicit_references_are_bound_and_missing_thumb_reported():
    s={'Scroll':{'._WndType':'WndScroll','._Parent':'Root','ScrollHandle':'Content','VerScrollBar':'Bar',
        'ScrollButtonUp':'Up','ScrollButtonDown':'Down'},
        'Content':{'._WndType':'Handle','._Parent':'Scroll'},
        'Bar':{'._WndType':'WndNewScrollBar','._Parent':'Scroll','SlideBtn':'Thumb','Type':'1',
               'AutoHideSlideButton':'1','AutoResizeSlideButton':'1','PageStepCount':'4'},
        'Thumb':{'._WndType':'WndButton','._Parent':'Bar'},
        'Up':{'._WndType':'WndButton','._Parent':'Scroll'},'Down':{'._WndType':'WndButton','._Parent':'Scroll'}}
    _,objs,_=build(s)
    a=adapters(objs,'LegacyScrollBar')[0]
    assert a['vertical'] and a['autoHide'] and a['autoResize'] and a['pageSteps']==4
    assert objs[a['scroll']['__id__']]['__type__']=='cc.ScrollView'
    assert objs[a['thumb']['__id__']]['_name']=='Thumb'
    s['Bar']['SlideBtn']='Missing'
    _,objs,r=build(s)
    assert not adapters(objs,'LegacyScrollBar')
    assert any(w['code']=='scrollbar_thumb_or_owner_unresolved' for w in r['warnings'])


def test_horizontal_bar_enables_only_horizontal_scroll_and_respects_disable():
    _,objs,_=build({'Scroll':{'._WndType':'WndScroll','._Parent':'Root','ScrollHandle':'Content','HorScrollBar':'Bar'},
        'Content':{'._WndType':'Handle','._Parent':'Scroll'},
        'Bar':{'._WndType':'WndNewScrollBar','._Parent':'Scroll','SlideBtn':'Thumb','Type':'0','Disable':'1'},
        'Thumb':{'._WndType':'WndButton','._Parent':'Bar'}})
    scroll=components(objs,'cc.ScrollView')[0]
    assert scroll['horizontal'] and not scroll['vertical']
    assert not adapters(objs,'LegacyScrollBar')[0]['interactable']


def run_js(script,body):
    runtime=Path(__file__).resolve().parents[1]/'ini_to_prefab/runtime'
    harness=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert'),path=require('path');
let definition;
const cc={Component:function(){},Node:function(){},Label:{Overflow:{NONE:0,CLAMP:1,RESIZE_HEIGHT:3}},
Sprite:function(){},SpriteFrame:function(){},ScrollView:function(){},EditBox:function(){},Float:Number,
Class:d=>definition=d,v2:(x,y)=>({x,y})};
const runtime=process.argv[1], script=process.argv[2];
vm.runInNewContext(fs.readFileSync(path.join(runtime,script+'.js'),'utf8'),{
cc,require:name=>name==='./Yoga'?require(path.join(runtime,'vendor/Yoga.js')):require(name),Map,JSON,Math});
let count=0;
function node(w,h){return {uuid:'n'+(++count),width:w,height:h,x:0,y:0,anchorX:.5,anchorY:.5,active:true,children:[],
setContentSize(w,h){this.width=w;this.height=h;},setPosition(x,y){this.x=x;this.y=y;},setAnchorPoint(x,y){this.anchorX=x;this.anchorY=y;},
getComponent(){return this.flex||null;}};}
function instance(n,props){const defaults={};for(const [k,v] of Object.entries(definition.properties))defaults[k]=v&&typeof v==='object'&&'default' in v?v.default:v;
return Object.assign({},definition,defaults,{node:n,enabled:true},props);}
function child(p,w,h){const n=node(w,h);n.parent=p;p.children.push(n);return n;}
function near(a,b){assert(Math.abs(a-b)<.001,`${a} != ${b}`);}
'''
    result=subprocess.run(['node','-e',harness+body,str(runtime),script],capture_output=True,text=True)
    assert result.returncode==0,result.stderr


def test_animation_runtime_timing_loop_reverse_and_pause():
    run_js('LegacyAnimate',r'''
let a=instance(node(10,10),{sprite:{},frames:['a','b','c'],intervals:[.1,.2,.3],loopCount:1});
a.onLoad();assert.equal(a.sprite.spriteFrame,'a');a.update(.09);assert.equal(a.sprite.spriteFrame,'a');
a.update(.02);assert.equal(a.sprite.spriteFrame,'b');a.update(10);assert.equal(a.sprite.spriteFrame,'c');
a.update(.3);assert(a._finished);assert.equal(a.sprite.spriteFrame,'c');
a.reverse=true;a.loopCount=2;a.restart();assert.equal(a.sprite.spriteFrame,'a');
for(const dt of [.1,.3,.2,.1])a.update(dt);assert(a._finished);assert.equal(a.sprite.spriteFrame,'a');
a.loopCount=0;a.restart();a.update(100);assert.equal(a.sprite.spriteFrame,'a');
a.loopCount=-1;a.reverse=false;a.restart();for(let i=0;i<12;i++)a.update(1);assert(!a._finished);
''')


def test_handle_runtime_wrap_alignment_hidden_slots_and_resize():
    run_js('LegacyHandleLayout',r'''
const root=node(100,100),a=child(root,60,10),b=child(root,60,40);
const h=instance(root,{items:[a,b],minRowHeight:30,rowSpacing:5,hAlign:1,vAlign:1,contentVAlign:1});h.onEnable();h.reflow();
near(a.x,0);near(a.y,22.5);near(b.y,-17.5);
a.active=false;h.reflow();near(b.y,-17.5);
h.ignoreInvisibleChild=true;h.reflow();near(b.y,0);
h.autoSize=true;h.reflow();near(root.width,60);near(root.height,40);
h.autoSize=false;root.setContentSize(100,100);a.active=true;h.ignoreInvisibleChild=false;h.rowReverse=true;h.reflow();
near(a.y,-22.5);near(b.y,17.5);
''')


def test_flex_runtime_yoga_grow_nested_wrap_and_cross_axis_auto_length():
    run_js('LegacyFlexLayout',r'''
const root=node(100,60),a=child(root,20,10),b=child(root,20,10);
let f=instance(root,{items:[a,b],settings:JSON.stringify({FlexDirection:2,Wrap:0,FlexPaddingLeft:10}),
itemSettings:JSON.stringify([{Width:20,Height:10,FlexGrow:1},{Width:20,Height:10,FlexGrow:1}])});
root.flex=f;f.onEnable();f.reflow();near(a.width,45);near(b.width,45);near(a.x,-17.5);near(b.x,27.5);
const c=child(a,10,5);a.flex=instance(a,{items:[c],settings:'{}',itemSettings:'[{"Width":10,"Height":5}]'});
f._signature='';f.reflow();near(c.x,-17.5);near(c.y,2.5);
const wrap=node(50,100),x=child(wrap,40,10),y=child(wrap,40,20);
const w=instance(wrap,{items:[x,y],settings:'{"FlexDirection":2,"Wrap":1,"AutoLength":1}',itemSettings:'[{"Width":40,"Height":10},{"Width":40,"Height":20}]'});
w.onEnable();w.reflow();near(wrap.width,50);near(wrap.height,30);near(x.y,10);near(y.y,-5);
y.active=false;w.reflow();near(wrap.height,10);
''')


def test_scroll_runtime_drag_buttons_resize_and_no_scroll_hiding():
    run_js('LegacyScrollBar',r'''
let pos=0,max=200;
const scroll={node:node(100,100),content:{},getMaxScrollOffset:()=>({x:0,y:max}),getScrollOffset:()=>({x:0,y:pos}),
stopAutoScroll(){},scrollToOffset(v){pos=v.y;}};
const track=node(10,100),thumb=child(track,10,20);track.convertToNodeSpaceAR=p=>p;
const s=instance(track,{scroll,thumb,autoResize:true,autoHide:true,pageSteps:10});
s.sync();near(thumb.height,100/3);s.forward();near(pos,10);s.backward();near(pos,0);
s.beginDrag({getLocation:()=>({x:0,y:45}),stopPropagation(){}});
s.drag({getLocation:()=>({x:0,y:45-100/3}),stopPropagation(){}});near(pos,100);
max=0;s.sync();assert(!thumb.active);max=200;s.sync();assert(thumb.active);
s.autoResize=false;thumb.height=17;s.sync();near(thumb.height,17);
const old=pos;s.interactable=false;s.forward();near(pos,old);
''')


def test_handle_fixed_row_height_uses_actual_last_row_bounds_for_content_alignment():
    run_js('LegacyHandleLayout',r'''
const root=node(100,100),a=child(root,20,20);
const h=instance(root,{items:[a],handleType:1,minRowHeight:80,contentVAlign:1});
h.onEnable();h.reflow();near(a.y,0); // Occupied content is 20 pixels, not 80.
h.autoSize=true;h.reflow();near(root.height,20);
''')


def test_ellipsis_keeps_original_text_and_reacts_to_text_and_width_changes():
    run_js('LegacyTextOverflow',r'''
cc.Node=function(){this.width=0;this.height=0;};
cc.Node.prototype.addComponent=function(){const n=this;return {node:n,_forceUpdateRenderData(){n.width=Array.from(this.string).length*10;n.height=10;}};};
cc.Node.prototype.destroy=function(){};
const n=node(60,10),label={string:'abcdefghi',fontSize:10,lineHeight:10,spacingX:0,font:null};
const s=instance(n,{label,fullText:'abcdefghi'});s.lateUpdate();assert.equal(label.string,'abc...');assert.equal(s.fullText,'abcdefghi');
n.width=100;s.lateUpdate();assert.equal(label.string,'abcdefghi');label.string='new';s.lateUpdate();assert.equal(s.fullText,'new');
n.width=10;s.lateUpdate();assert.equal(label.string,'');s.onDestroy();
''')


def test_auto_size_preserves_audited_initial_rectangle_then_resizes_from_top_left():
    run_js('LegacyTextSizing',r'''
const n=node(20,17);n.x=10;n.y=30;
const label={string:'aa',fontSize:10,lineHeight:10,spacingX:0,font:null,
_forceUpdateRenderData(){n.setContentSize(this.string.length*12,19);}};
const s=instance(n,{label,initialText:'aa'});s.onEnable();s.lateUpdate();near(n.width,20);near(n.height,17);
label.string='aaaa';s.lateUpdate();near(n.width,48);near(n.height,19);near(n.x,24);near(n.y,29);
assert.equal(label.overflow,cc.Label.Overflow.CLAMP);s.lateUpdate();near(n.x,24);
''')


def test_edit_padding_is_restored_after_editbox_initialization():
    run_js('LegacyEditPadding',r'''
const n=node(100,40),t=child(n,100,40),p=child(n,100,40);
const edit={textLabel:{node:t},placeholderLabel:{node:p}};
const s=instance(n,{edit,left:4,right:6,top:3,bottom:5,placeholderX:2,placeholderY:1,placeholderAlign:2});
s.start();near(t.width,90);near(t.height,32);near(t.x,-46);near(t.y,17);near(p.x,-44);near(p.y,16);
p.setAnchorPoint(.5,.5);s.lateUpdate();near(p.anchorX,0);near(p.anchorY,1);assert.equal(edit.placeholderLabel.horizontalAlign,2);
n.width=200;s.lateUpdate();near(t.width,190);near(t.x,-96);
''')


def test_yoga_bundle_loads_without_node_filesystem_or_package_install():
    runtime=Path(__file__).resolve().parents[1]/'ini_to_prefab/runtime/vendor/Yoga.js'
    code=r'''
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const sandbox={module:{exports:{}},window:{},console,setTimeout,clearTimeout};
vm.runInNewContext(fs.readFileSync(process.argv[1],'utf8'),sandbox);
const n=sandbox.module.exports.Node.create();n.setWidth(33);n.calculateLayout();assert.equal(n.getComputedWidth(),33);n.free();
'''
    result=subprocess.run(['node','-e',code,str(runtime)],capture_output=True,text=True)
    assert result.returncode==0,result.stderr


def test_custom_layout_is_explicitly_unexecuted_in_static_validation(tmp_path):
    from ini_to_prefab.validation import inspect_layout_refresh
    b,objs,_=build({'F':{'._WndType':'FlexHandle','._Parent':'Root','Width':'100','Height':'20'}})
    graph=symbolic_plan(objs,'flex-validation')
    result=inspect_layout_refresh(tmp_path/'unused.prefab',graph)
    assert result['status']=='runtime_required' and result['customComponentsNotExecuted']
    assert not result['runtimeVerified']
