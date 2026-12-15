import math
from collections import OrderedDict

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json, read_json


class Resolver:
    def resolve(self,image,frame,image_type=0):
        return {'uuid':f'frame-{frame}','atlas_uuid':'atlas','width':60,'height':30}


def build(children, root=None, **kwargs):
    sections=OrderedDict({'Root':root or {'._WndType':'WndFrame','Width':'200','Height':'100'},**children})
    report={'warnings':[],'errors':[]}
    b=PrefabBuilder('Root',sections,report,Resolver(),**kwargs)
    return b,b.build(),report


def node(objects,name):return next(o for o in objects if o.get('__type__')=='cc.Node' and o['_name']==name)
def component(objects,typ):return next(o for o in objects if o.get('__type__')==typ)


@pytest.fixture
def button_visual_assets():
    return {'images': {'a': {'rawPath': 'a', 'groups': {
        '1': [{'frame_index': 0, 'interval_ms': 100}],
    }}}}


@pytest.mark.parametrize('visual_facts', [None, {'nodes': {'B': {'resource': {
    'frameKnown': True, 'selectedFrame': 17, 'frame': 17, 'groupKey': 'NormalGroup', 'group': -1,
}}}}], ids=['without-probe', 'probe-fallback'])
def test_button_standard_frame_does_not_create_sprite_or_supply_size(visual_facts):
    builder, objects, _ = build({'B': {
        '._WndType': 'WndButton', '._Parent': 'Root', 'Image': 'a', 'Frame': '17', 'NormalGroup': '-1',
    }}, visual_facts=visual_facts)

    button = node(objects, 'B')
    assert button['_contentSize'] == {'__type__': 'cc.Size', 'width': 0, 'height': 0}
    control = component(objects, 'cc.Button')
    assert control['node'] == {'__id__': builder.node_ids['B']}
    target = objects[control['_N$target']['__id__']]
    assert target['_name'] == 'Image_Bg' and target['_parent'] == control['node']
    assert not any(obj['__type__'] == 'cc.Sprite' for obj in objects)


@pytest.mark.parametrize('mode,axis,start',[(1,0,0),(2,0,.75),(3,1,.75),(4,1,0)])
def test_percentage_crop_uses_native_filled_sprite_without_resizing_hit_rect(mode,axis,start):
    _,objs,_=build({'Image':{'._WndType':'Image','._Parent':'Root','Width':'100','Height':'40',
        'Image':'a','Frame':'0','ImageType':str(mode),'ImagePercent':'.25'}})
    s=component(objs,'cc.Sprite')
    assert (s['_type'],s['_fillType'],s['_fillStart'],s['_fillRange'])==(3,axis,start,.25)
    assert node(objs,'Image')['_contentSize']['width']==100


@pytest.mark.parametrize('mode,extent', [(5, .75), (13, -.25), (14, -.75), (15, .25)])
def test_radial_fill_uses_signed_visible_arc_and_keeps_node_geometry(mode, extent):
    builder, objects, report = build({'Progress': {
        '._WndType': 'Image', '._Parent': 'Root', 'Image': 'a', 'Frame': '8',
        'Width': '80', 'Height': '40', 'ImageType': str(mode), 'ImagePercent': '.25',
        'AnimatePercent': '.9', 'TimeStartAngle': str(-math.pi / 2),
    }})
    sprite = component(objects, 'cc.Sprite')
    assert sprite['node'] == {'__id__': builder.node_ids['Progress']}
    assert node(objects, 'Progress')['_contentSize'] == {'__type__': 'cc.Size', 'width': 80, 'height': 40}
    assert (sprite['_type'], sprite['_fillType']) == (3, 2)
    assert sprite['_fillCenter'] == {'__type__': 'cc.Vec2', 'x': .5, 'y': .5}
    assert (sprite['_fillStart'], sprite['_fillRange']) == (.5, extent)
    assert not any(w['code'] == 'sprite_mode_partial' for w in report['warnings'])


@pytest.mark.parametrize('mode,attrs,start,extent', [
    (15, {}, .25, 1),
    (5, {}, .25, 0),
    (13, {'ImagePercent': '2', 'TimeStartAngle': str(math.pi)}, .75, -1),
    (14, {'ImagePercent': '-1', 'TimeStartAngle': str(2.5 * math.pi)}, 0, -1),
    (15, {'ImagePercent': '0', 'TimeStartAngle': str(-2 * math.pi)}, .25, 0),
])
def test_radial_defaults_clamping_and_wrapping(mode, attrs, start, extent):
    _, objects, _ = build({'Image_ACSJProgress': {
        '._WndType': 'Image', '._Parent': 'Root', 'Image': 'a', 'Frame': '8',
        'Width': '47', 'Height': '47', 'ImageType': str(mode), **attrs,
    }})
    sprite = component(objects, 'cc.Sprite')
    assert (sprite['_fillStart'], sprite['_fillRange']) == pytest.approx((start, extent))


@pytest.mark.parametrize('supported', [True, False])
def test_fill_start_export_warning_only_for_nonzero_starts(supported):
    base = {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'a', 'Frame': '0', 'ImagePercent': '.25'}
    _, objects, report = build({
        'Top': dict(base, ImageType='15'), 'Right': dict(base, ImageType='15', TimeStartAngle=str(math.pi / 2)),
        'Bar': dict(base, ImageType='2'), 'Left': dict(base, ImageType='1'),
    }, visual_assets={'hdCapabilities': {'spriteFillStartExport': supported}})
    warnings = [w for w in report['warnings'] if w['code'] == 'sprite_fill_start_not_exported']
    assert {w['node']: w['fillStart'] for w in warnings} == ({} if supported else {'Top': .25, 'Bar': .75})
    assert component(objects, 'cc.Sprite')['_fillStart'] == .25


def test_fill_start_export_requires_both_parser_and_schema(tmp_path):
    from ini_to_prefab.target_creator import HdCreator
    project = tmp_path / 'Tools/CocosCreator/project_hd'
    package = project / 'packages/creator-luacpp-support'
    parser = package / 'core/parser/Sprite.js'
    schema = package / 'CreatorReader.fbs'
    parser.parent.mkdir(parents=True)
    for reads_start, stores_start in [(True, False), (False, True), (True, True)]:
        parser.write_text('this._properties.fillStart = component._fillStart;' if reads_start else '', encoding='utf-8')
        schema.write_text('table Sprite { fillStart:float; }' if stores_start else '', encoding='utf-8')
        caps = HdCreator(project, {'inputs': []}, None).capabilities()
        assert caps['spriteFillStartExport'] == (reads_start and stores_start)


@pytest.mark.parametrize('mode,sx,sy',[(7,1,-1),(8,-1,1),(9,-1,-1)])
def test_flip_is_isolated_from_source_node_and_its_children(mode,sx,sy):
    b,objs,_=build({'Image':{'._WndType':'Image','._Parent':'Root','Width':'60','Height':'30',
        'Image':'a','Frame':'0','ImageType':str(mode)},
        'Child':{'._WndType':'Handle','._Parent':'Image','Width':'10','Height':'10','Left':'4','Top':'5'}})
    image=node(objs,'Image');child=node(objs,'Child');render=objs[b.sprite_targets['Image']]
    assert image['_trs']['array'][7:9]==[1,1]
    assert child['_trs']['array'][:2]==[-21,5]
    assert render['_trs']['array'][7:9]==[sx,sy]
    assert child['_parent']=={'__id__':b.node_ids['Image']}


def test_button_crop_does_not_crop_already_cropped_paint_rect_twice(button_visual_assets):
    r={'x':0,'y':0,'w':100,'h':40}
    facts={'clipOwners':[],'snapshots':[{'nodes':[]}],'nodes':{
        'Root':{'status':'final','rect':r,'parentRect':None},'B':{'status':'final','rect':r,'parentRect':r}}}
    b,objs,_=build({'B':{'._WndType':'WndButton','._Parent':'Root','Image':'a','NormalGroup':'1','ImagePercent':'.25'}},
        layout_facts=facts,visual_facts={'nodes':{'B':{'resource':{'imageType':1,'stablePaintRect':{'x':0,'y':0,'w':25,'h':40}}}}},
        visual_assets=button_visual_assets)
    assert objs[b.sprite_targets['B']]['_contentSize']['width']==100
    assert component(objs,'cc.Sprite')['_fillRange']==.25


def test_image_rotation_uses_radians_and_does_not_rotate_source_children():
    b,objs,_=build({'Image':{'._WndType':'Image','._Parent':'Root','Width':'60','Height':'30',
        'Image':'a','Frame':'0','ImageType':'6','ImagePercent':str(math.pi/2)}})
    assert objs[b.sprite_targets['Image']]['_eulerAngles']['z']==pytest.approx(-90)
    assert node(objs,'Image')['_eulerAngles']['z']==0


def test_nested_pivots_match_source_world_corners_in_native_renderer(tmp_path):
    root={'._WndType':'WndFrame','Width':'200','Height':'100','PivotX':'.2','PivotY':'.7',
          'PivotScaleX':'2','PivotScaleY':'.5','PivotRotate':'.3'}
    cfg={'._WndType':'Handle','._Parent':'Root','Left':'20','Top':'10','Width':'40','Height':'30',
         'PivotX':'.8','PivotY':'.2','PivotScaleX':'.6','PivotScaleY':'1.4','PivotRotate':'-.6'}
    _,objs,_=build({'Child':cfg},root=root)
    target=tmp_path/'pivot.prefab'
    call_json('prefab_tool','create',target,'--force','--plan','-',request=symbolic_plan(objs,'pivot'))
    state=call_json('prefab_render','state',target)
    child=next(n for n in state['nodes'] if n['name']=='Child')
    # Independent reference: KGUI transforms the parent first, then rotates/scales
    # the world result around the parent's transformed child pivot.
    def around(p,pivot,sx,sy,angle):
        x=(p[0]-pivot[0])*sx;y=(p[1]-pivot[1])*sy;c=math.cos(angle);s=math.sin(angle)
        return pivot[0]+c*x-s*y,pivot[1]+s*x+c*y
    parent=lambda p:around(p,(-60,20),2,.5,.3)
    pivot=parent((-48,-34))
    expected=[]
    for p in [(-80,-40),(-40,-40),(-40,-10),(-80,-10)]:
        x,y=around(parent(p),pivot,.6,1.4,-.6);expected.append((x,-y))
    actual=[(p['x'],p['y']) for p in child['world']['selfCorners']]
    for a,e in zip(sorted(actual),sorted(expected)):assert a==pytest.approx(e,abs=1e-6)
    assert node(objs,'Child')['_skewX']!=0  # noncommuting scales/rotations need native skew


def test_pivot_singular_parent_is_reported_without_nan():
    _,objs,r=build({'Child':{'._WndType':'Handle','._Parent':'Root','PivotRotate':'.4'}},
                  root={'._WndType':'WndFrame','PivotScaleX':'0'})
    assert any(w['code']=='pivot_singular_parent' for w in r['warnings'])
    assert all(math.isfinite(v) for o in objs if o.get('__type__')=='cc.Node' for v in o['_trs']['array'])


def test_font_fallback_keeps_hidden_text_and_applies_font_scale_once():
    _,objs,_=build({'T':{'._WndType':'Text','._Parent':'Root','FontScheme':'2','$Text':'literal','OrgText':'1','FontSpacing':'2'}},
        visual_facts={'nodes':{}},font_schemes={2:{'FontID':'1','FontScale':'1.5'}},font_defs={1:{'Size':'16'}})
    label=component(objs,'cc.Label')
    assert label['_string']=='literal' and label['_fontSize']==24 and label['_spacingX']==3


@pytest.mark.parametrize('show_all', [None, '1', '0'])
@pytest.mark.parametrize('measured_layout', [False, True])
def test_text_show_all_preserves_full_render_and_unchecked_clips(tmp_path, show_all, measured_layout):
    from PIL import Image
    cfg = {'._WndType': 'Text', '._Parent': 'Root', 'Width': '24', 'Height': '24',
           'Left': '80', 'Top': '20', 'OrgText': '1', '$Text': 'MMMMMMMMMM', 'AutoSize': '1'}
    if show_all is not None:
        cfg['ShowAll'] = show_all
    root = {'._WndType': 'WndFrame', 'Width': '400', 'Height': '120'}
    rect = {'x': 0, 'y': 0, 'w': 400, 'h': 120}
    layout = {'clipOwners': [], 'snapshots': [{'nodes': []}], 'nodes': {
        'Root': {'status': 'final', 'rect': rect, 'parentRect': None},
        'Text': {'status': 'final', 'rect': {'x': 80, 'y': 20, 'w': 24, 'h': 24}, 'parentRect': rect}}}
    _, objects, _ = build({'Text': cfg}, root=root, layout_facts=layout if measured_layout else None)
    assert node(objects, 'Text')['_contentSize'] == {'__type__': 'cc.Size', 'width': 24, 'height': 24}
    prefab = tmp_path / 'text.prefab'
    call_json('prefab_tool', 'create', prefab, '--force', '--plan', '-', request=symbolic_plan(objects, 'show-all'))
    generated = read_json(prefab)
    assert component(generated, 'cc.Label')['_N$overflow'] == (1 if show_all == '0' else 0)
    output = tmp_path / 'text.png'
    call_json('prefab_render', 'render', prefab, '--out', output, '--canvas-w', '400', '--canvas-h', '120')
    with Image.open(output) as image:
        bounds = image.convert('RGBA').getchannel('A').getbbox()
    assert bounds is not None
    visible_width = bounds[2] - bounds[0]
    if show_all == '0':
        assert visible_width <= 24
    else:
        assert visible_width > 72


@pytest.mark.parametrize('loop_count', ['1', '0'])
def test_authored_animation_binding_respects_stopped_source(loop_count):
    clip = {'uuid': '77f88c26-6cee-59ef-a4d5-0f72b1a22a54',
            'asset': 'Animation/Login/LoginPassword/Animate_OptionQuit.anim'}
    builder, objects, _ = build({'Animate_OptionQuit': {
        '._WndType': 'Animate', '._Parent': 'Root', 'Image': 'a', 'Group': '1', 'LoopCount': loop_count,
    }}, visual_assets={'images': {'a': {'rawPath': 'a', 'groups': {'1': [
        {'frame_index': 1, 'interval_ms': 0},
    ]}}}, 'existingAnimationClips': {'Animate_OptionQuit': clip}})

    binding = builder.visual_bindings['Animate_OptionQuit']
    assert component(objects, 'cc.Sprite')['_spriteFrame'] == {'__uuid__': 'frame-1'}
    if loop_count == '0':
        assert binding['playbackMode'] == 'stopped'
        assert not any(obj.get('__type__') == 'cc.Animation' for obj in objects)
    else:
        animation = component(objects, 'cc.Animation')
        reference = {'__uuid__': clip['uuid']}
        assert animation['_defaultClip'] == reference and animation['_clips'] == [reference]
        assert animation['playOnLoad'] is True
        assert binding['playbackImplemented'] is True and binding['animationSource'] == 'existing'
        assert binding['animationClip'] == clip['uuid'] and binding['animationAsset'] == clip['asset']


@pytest.mark.parametrize('resize,page,mapped',[('1','10',True),('0','10',False),('1','0',False)])
def test_native_scrollbar_uses_component_refs_only_when_thumb_geometry_matches(resize,page,mapped,button_visual_assets):
    _,objs,r=build({'Scroll':{'._WndType':'WndScroll','._Parent':'Root','Width':'100','Height':'100','ScrollHandle':'Content','VerScrollBar':'Bar'},
        'Content':{'._WndType':'Handle','._Parent':'Scroll','Width':'100','Height':'200'},
        'Bar':{'._WndType':'WndNewScrollBar','._Parent':'Scroll','Width':'10','Height':'100','Type':'1','SlideBtn':'Thumb',
               'AutoResizeSlideButton':resize,'AutoHideSlideButton':'1','PageStepCount':page},
        'Thumb':{'._WndType':'WndButton','._Parent':'Bar','Width':'10','Height':'50','Image':'a','NormalGroup':'1'}},
        visual_assets=button_visual_assets)
    bars=[o for o in objs if o.get('__type__')=='cc.Scrollbar']
    assert bool(bars)==mapped
    if mapped:
        sprite = objs[bars[0]['_N$handle']['__id__']]
        assert sprite['__type__'] == 'cc.Sprite'
        assert sprite['node'] == component(objs, 'cc.Button')['_N$target']
        assert objs[sprite['node']['__id__']]['_name'] == 'Image_Bg'
        assert any(w['code'] == 'native_scrollbar_partial' and 'hit area' in w['limitations'][0] for w in r['warnings'])
        assert bars[0]['_N$direction']==1 and not bars[0]['enableAutoHide']
        assert component(objs,'cc.ScrollView')['_N$verticalScrollBar']=={'__id__':objs.index(bars[0])}
    else: assert any(w['code']=='native_scrollbar_unmapped' for w in r['warnings'])


@pytest.mark.parametrize('mode', [1,2,3,4,5,8,13,14,15])
def test_native_renderer_pixels_for_crop_and_flip(tmp_path,mode):
    import plistlib
    from PIL import Image
    from ini_to_prefab.core import _write_atlas_meta
    assets=tmp_path/'assets';base=assets/'Atlas/a';base.parent.mkdir(parents=True)
    image=Image.new('RGBA',(8,4),(255,0,0,255))
    image.paste((0,0,255,255),(4,0,8,4));image.save(base.with_suffix('.png'))
    data={'metadata':{'size':'{8,4}','textureFileName':'a.png'},'frames':{'legacy_0000.png':{
        'frame':'{{0,0},{8,4}}','sourceSize':'{8,4}','offset':'{0,0}','rotated':False}}}
    base.with_suffix('.plist').write_bytes(plistlib.dumps(data));_write_atlas_meta(base,data,'pixels')
    meta=read_json(base.with_suffix('.plist.meta'));frame=meta['subMetas']['legacy_0000.png']
    class PixelResolver:
        def resolve(self,*args):return {'uuid':frame['uuid'],'atlas_uuid':meta['uuid'],'width':8,'height':4}
    sections=OrderedDict({'Root':{'._WndType':'WndFrame','Width':'8','Height':'4'},
        'Image':{'._WndType':'Image','._Parent':'Root','Width':'8','Height':'4','Image':'a','Frame':'0',
                 'ImageType':str(mode),'ImagePercent':'.25' if mode in {5,13,14,15} else '.5'}})
    objs=PrefabBuilder('Root',sections,{'warnings':[],'errors':[]},PixelResolver()).build()
    output=assets/'Prefab/A.prefab';output.parent.mkdir()
    call_json('prefab_tool','create',output,'--force','--allow-unknown','--plan','-',request=symbolic_plan(objs,'pixels'))
    png=tmp_path/'pixels.png'
    call_json('prefab_render','render',output,'--out',png,'--canvas-w','8','--canvas-h','4')
    with Image.open(png) as rendered:
        p=rendered.convert('RGBA')
        if mode==1: assert p.getpixel((1,1))==(255,0,0,255) and p.getpixel((6,1))[3]==0
        if mode==2: assert p.getpixel((1,1))[3]==0 and p.getpixel((6,1))==(0,0,255,255)
        if mode==3: assert p.getpixel((1,0))[3]==255 and p.getpixel((1,3))[3]==0
        if mode==4: assert p.getpixel((1,0))[3]==0 and p.getpixel((1,3))[3]==255
        if mode==8: assert p.getpixel((1,1))==(0,0,255,255) and p.getpixel((6,1))==(255,0,0,255)
        if mode in {5,13,14,15}:
            # Top left, top right, bottom left, bottom right. A quarter turn
            # distinguishes both the direction and the visible/hidden modes.
            alpha = tuple(p.getpixel(point)[3] for point in [(1,0), (6,0), (1,3), (6,3)])
            assert alpha == {5: (255,0,255,255), 13: (0,255,0,0),
                             14: (0,255,255,255), 15: (255,0,0,0)}[mode]


def test_transformed_button_does_not_reapply_transformed_paint_bounds(button_visual_assets):
    rect={'x':0,'y':0,'w':100,'h':40}
    layout={'clipOwners':[],'snapshots':[{'nodes':[]}],'nodes':{
        'Root':{'status':'final','rect':rect,'parentRect':None},'B':{'status':'final','rect':rect,'parentRect':rect}}}
    b,objs,_=build({'B':{'._WndType':'WndButton','._Parent':'Root','Image':'a','NormalGroup':'1','PivotScaleX':'2'}},
        layout_facts=layout,visual_facts={'nodes':{'B':{'resource':{'imageType':0,
            'stablePaintRect':{'x':-50,'y':0,'w':200,'h':40}}}}},visual_assets=button_visual_assets)
    render=objs[b.sprite_targets['B']]
    assert render['_contentSize']['width']==100
    assert node(objs,'B')['_trs']['array'][7]==2


def test_animation_dependency_check_detects_missing_frames_inside_clip(tmp_path):
    from ini_to_prefab.animations import clip_dependencies
    from ini_to_prefab.toolkit import write_json
    assets=tmp_path/'assets';out=assets/'Prefab/A.prefab'
    clip = 'Animation/A/Animate.anim'
    write_json(assets / clip, {'__type__':'cc.AnimationClip','events':[],
        'curveData':{'comps':{'cc.Sprite':{'spriteFrame':[{'frame':0,'value':{'__uuid__':'frame-1'}}]}}}})
    refs=[{'uuid':'existing-clip','asset':clip}]
    result=clip_dependencies(out,refs)
    assert not result['ok'] and result['missing'][0]['uuid']=='frame-1'
    write_json(assets/'Atlas/a.plist.meta',{'uuid':'atlas','subMetas':{'frame':{'uuid':'frame-1'}}})
    result=clip_dependencies(out,refs)
    assert result['ok'] and result['clips']==1 and result['references']==1


def test_small_nine_slice_target_is_reported_without_mutating_shared_borders():
    _,objs,report=build({'Small':{'._WndType':'Image','._Parent':'Root','Image':'a','Frame':'0',
        'Width':'8','Height':'4','ImageType':'10'}})
    assert component(objs,'cc.Sprite')['_type']==1
    assert node(objs,'Small')['_contentSize']['width']==8
    assert any(w['code']=='nine_slice_small_target_review' for w in report['warnings'])
