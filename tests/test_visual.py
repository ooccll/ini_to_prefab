from collections import OrderedDict
from pathlib import Path

import pytest

from ini_to_prefab.visual import resource_frames,slice_borders,path_key,prepare_visual_assets
from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.toolkit import write_json,sha256


def test_animation_group_indices_are_not_frame_indices():
    groups={104:[{'frame_index':100,'interval_ms':100}],105:[{'frame_index':101,'interval_ms':100}]}
    result=resource_frames({'NormalGroup':'104','MouseOverGroup':'105','Frame':'999'},{},groups)
    assert result['normal'][0]['frame_index']==100
    assert result['hover'][0]['frame_index']==101


def test_empty_explicit_group_does_not_fall_back_to_an_unrelated_frame():
    assert resource_frames({'NormalGroup':'104','Frame':'17'},{}, {})=={'normal':[]}


@pytest.mark.parametrize('frame,resource', [
    ('17', {'frameKnown': True, 'selectedFrame': 17, 'frame': 17, 'groupKey': 'DisableGroup', 'group': -1}),
    ('invalid', {}),
], ids=['probe-fallback', 'invalid-frame'])
def test_button_resource_frames_ignore_standard_frame(frame, resource):
    cfg = {'._WndType': 'WndButton', 'Frame': frame, 'ButtonDisable': '1', 'DisableGroup': '-1'}
    fact = {'resource': resource, 'state': {'disabled': True}}

    assert not any(resource_frames(cfg, fact, {}).values())


def test_checkbox_state_matrix_preserves_checked_and_disabled_groups():
    cfg={'._WndType':'WndCheckBox','UnCheckAndEnable':'1','CheckAndEnable':'2',
         'UnCheckAndDisable':'3','CheckAndDisable':'4','CheckedAndEnableWhenMouseOver':'5'}
    groups={i:[{'frame_index':i+10,'interval_ms':100}] for i in range(1,6)}
    result=resource_frames(cfg,{'state':{'checked':True,'disabled':True}},groups)
    assert result['normal'][0]['frame_index']==14
    assert result['hover_checked'][0]['frame_index']==15
    assert result['unchecked'][0]['frame_index']==11


def test_slice_borders_follow_source_thirds_for_each_axis():
    assert slice_borders(44,24,10)==(14,14,8,8)
    assert slice_borders(44,24,11)==(14,14,0,0)
    assert slice_borders(44,24,12)==(0,0,8,8)
    assert slice_borders(1,1,10)==(0,0,0,0)


class Resolver:
    def resolve(self,image,frame,image_type=0):
        return {'uuid':f'frame-{frame}-slice-{image_type}','atlas_uuid':'atlas','width':44,'height':24}


def test_background_paint_rect_does_not_change_button_hit_rect():
    s=OrderedDict({'Root':{'._WndType':'WndFrame','Width':'200','Height':'100'},
      'Btn':{'._WndType':'WndButton','._Parent':'Root','Width':'90','Height':'24','Left':'0','Top':'0',
             'Image':'ui/Image/Test.UITex','Frame':'999','NormalGroup':'104','MouseOverGroup':'105',
             'MouseDownGroup':'106','DisableGroup':'107'}})
    visual={'nodes':{'Btn':{'resource':{'imageType':10,'stablePaintRect':{'x':0,'y':-3,'w':88,'h':24}},'state':{}}}}
    layout={'snapshots':[{'nodes':[]}],'nodes':{'Root':{'status':'final','rect':{'x':0,'y':0,'w':200,'h':100},'parentRect':None},
       'Btn':{'status':'final','rect':{'x':0,'y':0,'w':90,'h':24},'parentRect':{'x':0,'y':0,'w':200,'h':100}}},'clipOwners':[]}
    groups = {str(group): [{'frame_index': group - 4, 'interval_ms': 100}] for group in range(104, 108)}
    assets={'fonts':{},'images':{'source':{'rawPath':'ui/Image/Test.UITex','groups':groups}}}
    report={'warnings':[],'errors':[]}
    builder=PrefabBuilder('Root',s,report,Resolver(),layout_facts=layout,visual_facts=visual,visual_assets=assets)
    objects=builder.build();btn=objects[builder.node_ids['Btn']]
    assert btn['_contentSize']['width']==90
    bg=next(o for o in objects if o.get('_name')=='Image_Bg')
    assert bg['_contentSize']['width']==88 and bg['_trs']['array'][:2]==[-1,3]
    assert objects[bg['_components'][0]['__id__']]['_spriteFrame']=={'__uuid__':'frame-100-slice-10'}
    button=next(o for o in objects if o.get('__type__')=='cc.Button')
    assert objects[button['_N$target']['__id__']] is bg
    assert button['_N$normalSprite']['__uuid__']=='frame-100-slice-10'
    assert button['_N$hoverSprite']['__uuid__']=='frame-101-slice-10'
    assert button['_N$pressedSprite']['__uuid__']=='frame-102-slice-10'
    assert button['_N$disabledSprite']['__uuid__']=='frame-103-slice-10'


def test_button_hover_group_ignores_standard_frame_paint_rect():
    image = 'ui/Image/Test.UITex'
    sections = {'Button': {'._WndType': 'WndButton', 'Width': '90', 'Height': '24',
                           'Image': image, 'Frame': '17', 'NormalGroup': '-1', 'MouseOverGroup': '105'}}
    rect = {'x': 0, 'y': 0, 'w': 90, 'h': 24}
    layout = {'snapshots': [{'nodes': []}], 'clipOwners': [],
              'nodes': {'Button': {'status': 'final', 'rect': rect, 'parentRect': None}}}
    visual = {'nodes': {'Button': {'resource': {'group': -1, 'frame': 17, 'selectedFrame': 17,
                'frameKnown': True, 'stablePaintRect': {'x': 0, 'y': 0, 'w': 44, 'h': 24}}}}}
    assets = {'images': {image: {'rawPath': image, 'groups': {'105': [{'frame_index': 101, 'interval_ms': 100}]}}}}
    builder = PrefabBuilder('Button', sections, {'warnings': [], 'errors': []}, Resolver(),
                            layout_facts=layout, visual_facts=visual, visual_assets=assets)

    objects = builder.build()
    sprite, = (obj for obj in objects if obj['__type__'] == 'cc.Sprite')
    button, = (obj for obj in objects if obj['__type__'] == 'cc.Button')
    assert sprite['node'] == button['_N$target'] == {'__id__': builder.sprite_targets['Button']}
    target = objects[sprite['node']['__id__']]
    assert target['_name'] == 'Image_Bg' and target['_parent'] == button['node']
    assert (target['_contentSize']['width'], target['_contentSize']['height']) == (90, 24)
    assert sprite['_spriteFrame'] is None
    assert button['_N$normalSprite'] is None
    assert button['_N$hoverSprite'] == {'__uuid__': 'frame-101-slice-0'}


@pytest.mark.parametrize('kind,component', [('WndButton', 'cc.Button'), ('WndCheckBox', 'cc.Toggle')])
def test_control_render_target_avoids_existing_child_name(kind, component):
    sections = {
        'Control': {'._WndType': kind, 'Image': 'ui/Image/Test.png', 'Alpha': '128'},
        'Image_Bg': {'._WndType': 'Handle', '._Parent': 'Control'},
    }
    builder = PrefabBuilder('Control', sections, {'warnings': []}, Resolver())

    objects = builder.build()
    control, = (obj for obj in objects if obj['__type__'] == component)
    target = objects[control['_N$target']['__id__']]
    source_handle = objects[builder.node_ids['Image_Bg']]
    assert source_handle['_name'] == 'Image_Bg' and source_handle['_opacity'] == 255
    assert target['_name'] == 'Image_Bg_' and target['_opacity'] == 128
    sprite, = (obj for obj in objects if obj['__type__'] == 'cc.Sprite')
    assert sprite['node'] == control['_N$target']


@pytest.mark.parametrize('kind,component', [('WndButton', 'cc.Button'), ('WndCheckBox', 'cc.Toggle')])
@pytest.mark.parametrize('alpha', [None, 0, 128, 255])
@pytest.mark.parametrize('image', [None, 'ui/Image/Test.png'], ids=['no-image', 'with-image'])
def test_control_alpha_applies_only_to_its_image_target(kind, component, alpha, image):
    cfg = {'._WndType': kind, '._Parent': 'Root', 'Width': '90', 'Height': '24'}
    if alpha is not None:
        cfg['Alpha'] = str(alpha)
    if image:
        cfg['Image'] = image
    sections = {'Root': {'._WndType': 'WndFrame', 'Alpha': '200'}, 'Control': cfg,
                'Title': {'._WndType': 'Text', '._Parent': 'Control', 'Alpha': '175'}}
    builder = PrefabBuilder('Root', sections, {'warnings': []}, Resolver())
    objects = builder.build()
    control, = (obj for obj in objects if obj['__type__'] == component)
    owner = objects[control['node']['__id__']]
    target = objects[control['_N$target']['__id__']]
    title = objects[builder.node_ids['Title']]
    root = objects[builder.node_ids['Root']]
    assert target['_name'] == 'Image_Bg' and target['_parent'] == title['_parent'] == control['node']
    assert target['_opacity'] == target['_color']['a'] == (255 if alpha is None else alpha)
    assert owner['_opacity'] == owner['_color']['a'] == 255
    assert title['_opacity'] == title['_color']['a'] == 175
    assert root['_opacity'] == root['_color']['a'] == 200
    assert owner['_active'] and control['_N$interactable']
    assert (owner['_contentSize']['width'], owner['_contentSize']['height']) == (90, 24)


def test_text_uses_resolved_source_table_font_and_effects(tmp_path):
    font=tmp_path/'font.ttf'
    s=OrderedDict({'Root':{'._WndType':'WndFrame'},'Text':{'._WndType':'Text','._Parent':'Root','FontScheme':'18','$Text':'PRIVATE_KEY','OrgText':'0'}})
    text={'fontPath':str(font),'fontSize':15,'color':[240,230,220,255],'resolved':'准确中文',
          'raw':'PRIVATE_KEY','source':'local-table','lookupKey':'PRIVATE_KEY','found':True,'stroke':2,
          'strokeColor':[0,0,0,255],'shadow':1,'shadowColor':[38,38,38,255]}
    report={'warnings':[],'errors':[]}
    objects=PrefabBuilder('Root',s,report,Resolver(),strings={'PRIVATE_KEY':'wrong table'},
       visual_facts={'nodes':{'Text':{'text':text}}},visual_assets={'fonts':{path_key(font):{'uuid':'actual-font'}},'images':{}}).build()
    label=next(o for o in objects if o.get('__type__')=='cc.Label')
    assert label['_string']=='准确中文' and label['_fontSize']==15
    assert label['_N$file']=={'__uuid__':'actual-font'} and label['_isSystemFontUsed'] is False
    node=objects[label['node']['__id__']]
    assert {objects[r['__id__']]['__type__'] for r in node['_components']}=={'cc.Label','cc.LabelOutline','cc.LabelShadow'}
    assert not any(w['code'] in {'font_mapping_unresolved','string_missing'} for w in report['warnings'])


@pytest.mark.parametrize(('config', 'measurement', 'line_height', 'overflow', 'warning'), [
    pytest.param({}, {}, 17, 0, None, id='measured-single-line'),
    pytest.param({}, {'stroke': 2, 'strokeColor': [0, 0, 0, 255]}, 17, 0,
                 'text_autosize_outline_padding', id='outlined-single-line'),
    pytest.param({'AutoSize': '0'}, {}, 10, 0, None, id='fixed-source-size'),
    pytest.param({'ShowAll': '0'}, {}, 10, 1, None, id='fixed-target-overflow'),
    pytest.param({}, {'measurementKnown': False}, 10, 0, None, id='unmeasured'),
    pytest.param({}, {'lineCount': 2, 'resolved': 'first\nsecond', 'naturalRect': {'h': 29}}, 10, 0,
                 'text_autosize_row_spacing_partial', id='multiple-lines'),
])
def test_autosize_text_uses_measured_single_line_height(tmp_path, config, measurement, line_height, overflow, warning):
    font = tmp_path / 'font.ttf'
    sections = {'Root': {'._WndType': 'WndFrame'}, 'Text': {
        '._WndType': 'Text', '._Parent': 'Root', 'Width': '241', 'Height': '55',
        'FontScheme': '18', 'MultiLine': '1', 'AutoSize': '1', 'RowSpacing': '-5', **config,
    }}
    text = {
        'fontPath': str(font), 'fontSize': 15, 'color': [240, 240, 240, 255],
        'resolved': 'shader optimization', 'multiLine': True, 'measurementKnown': True, 'lineCount': 1,
        'naturalRect': {'x': 0, 'y': 0, 'w': 120, 'h': 17},
        'shadow': 1, 'shadowColor': [38, 38, 38, 255], **measurement,
    }
    report = {'warnings': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(),
                            visual_facts={'nodes': {'Text': {'text': text}}},
                            visual_assets={'fonts': {path_key(font): {'uuid': 'actual-font'}}})

    label, = (obj for obj in builder.build() if obj['__type__'] == 'cc.Label')

    assert label['_fontSize'] == 15
    assert label['_lineHeight'] == line_height
    assert label['_N$overflow'] == overflow
    warnings = [item['code'] for item in report['warnings'] if item['code'].startswith('text_autosize_')]
    assert warnings == ([warning] if warning else [])


@pytest.mark.parametrize('extension', ['.ttf', '.otf'])
def test_imported_font_reuse_requires_equal_content_not_filename(tmp_path,monkeypatch,extension):
    import ini_to_prefab.toolkit as toolkit
    client=tmp_path/'client';font=client/'ui/Font/test.ttf';font.parent.mkdir(parents=True)
    font.write_bytes(b'font-content-for-manifest')
    imported=tmp_path/'imported';imported.mkdir();same=imported/('different-name'+extension);same.write_bytes(font.read_bytes())
    write_json(Path(str(same)+'.meta'),{'ver':'1.1.2','uuid':'7b34a63f-547c-423a-9c0c-01aa89485770','importer':'ttf-font','subMetas':{}})
    def read_ini(path):
        return {'18':{'FontID':'0','Color':'white'}} if path.name=='Font.ini' else {'0':{'File':'ui/Font/test.ttf','Size':'15'}}
    monkeypatch.setattr(toolkit,'read_ini',read_ini)
    audit={'sections':{'Text':{'._WndType':'Text','FontScheme':'18'}},'visual':{'nodes':{'Text':{'text':{'fontPath':str(font)}}}}}
    result=prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'assets',imported)
    entry=result['fonts'][path_key(font)]
    assert entry['uuid']=='7b34a63f-547c-423a-9c0c-01aa89485770' and entry['reusedImportedUuid']
    assert sha256(Path(entry['path']))==sha256(font)


def test_final_reuses_top_level_fzht_font_and_skips_publish_when_duplicates_exist(tmp_path,monkeypatch):
    from ini_to_prefab.publication import Publication
    import ini_to_prefab.toolkit as toolkit
    client=tmp_path/'client';source=client/'ui/Font/fzht_GBK.ttf';source.parent.mkdir(parents=True)
    source.write_bytes(b'fzht-content')
    imported=tmp_path/'project/assets/Fonts';fallback=imported/'fzht_GBK.TTF';fallback.parent.mkdir(parents=True)
    fallback.write_bytes(source.read_bytes())
    write_json(Path(str(fallback)+'.meta'),{'ver':'1.1.2','uuid':'ef8a26b9-cbe0-45cd-ad34-21230a241cff','importer':'ttf-font','subMetas':{}})
    duplicate=imported/'duplicate_fzht_GBK.ttf';duplicate.write_bytes(source.read_bytes())
    write_json(Path(str(duplicate)+'.meta'),{'ver':'1.1.2','uuid':'24c1d6bf-8bd1-4f60-a000-65990e3b9772','importer':'ttf-font','subMetas':{}})
    nested=imported/'Base/fzht_GBK.TTF';nested.parent.mkdir()
    nested.write_bytes(source.read_bytes())
    write_json(Path(str(nested)+'.meta'),{'ver':'1.1.2','uuid':'7b34a63f-547c-423a-9c0c-01aa89485770','importer':'ttf-font','subMetas':{}})
    def read_ini(path):
        return {'18':{'FontID':'0','Color':'white'}} if path.name=='Font.ini' else {'0':{'File':'ui/Font/fzht_GBK.ttf','Size':'15'}}
    monkeypatch.setattr(toolkit,'read_ini',read_ini)
    work=tmp_path/'task';work.mkdir()
    publication=Publication(work,tmp_path/'journals',[imported])
    audit={'sections':{'Text':{'._WndType':'Text','FontScheme':'18'}},
           'visual':{'nodes':{'Text':{'text':{'fontPath':str(source)}}}}}
    result=prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'candidate/project/assets',imported,publication=publication)
    entry=result['fonts'][path_key(source)]
    assert entry['uuid']=='ef8a26b9-cbe0-45cd-ad34-21230a241cff'
    assert entry['path']==str(fallback.resolve()) and entry['publish'] is False
    assert entry['fallback'] is False
    staged_fonts=tmp_path/'candidate/project/assets/Fonts'
    assert Path(entry['stagedPath']) == staged_fonts/fallback.name
    assert sha256(Path(entry['stagedPath'])) == sha256(fallback)
    assert {target.relative_to(staged_fonts).as_posix() for target in staged_fonts.rglob('*') if target.is_file()} == {
        'fzht_GBK.TTF', 'fzht_GBK.TTF.meta'
    }


@pytest.mark.parametrize('broken', ['font', 'meta', 'uuid'])
def test_final_fzht_reuse_requires_valid_existing_asset(tmp_path,monkeypatch,broken):
    from ini_to_prefab.publication import Publication
    import ini_to_prefab.toolkit as toolkit
    client=tmp_path/'client';source=client/'ui/Font/fzht_GBK.ttf';source.parent.mkdir(parents=True)
    source.write_bytes(b'fzht-content')
    imported=tmp_path/'project/assets/Fonts';fallback=imported/'fzht_GBK.TTF';fallback.parent.mkdir(parents=True)
    fallback.write_bytes(source.read_bytes())
    write_json(Path(str(fallback)+'.meta'),{'ver':'1.1.2','uuid':'ef8a26b9-cbe0-45cd-ad34-21230a241cff','importer':'ttf-font','subMetas':{}})
    if broken=='font': fallback.unlink()
    elif broken=='meta': Path(str(fallback)+'.meta').unlink()
    elif broken=='uuid': write_json(Path(str(fallback)+'.meta'),{'ver':'1.1.2','uuid':'bad','importer':'ttf-font','subMetas':{}})
    def read_ini(path):
        return {'18':{'FontID':'0','Color':'white'}} if path.name=='Font.ini' else {'0':{'File':'ui/Font/fzht_GBK.ttf','Size':'15'}}
    monkeypatch.setattr(toolkit,'read_ini',read_ini)
    work=tmp_path/'task';work.mkdir()
    publication=Publication(work,tmp_path/'journals',[imported])
    audit={'sections':{'Text':{'._WndType':'Text','FontScheme':'18'}},
           'visual':{'nodes':{'Text':{'text':{'fontPath':str(source)}}}}}
    with pytest.raises((FileNotFoundError,ValueError)):
        prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'candidate/project/assets',imported,publication=publication)


def _fallback_font_fixture(tmp_path, monkeypatch):
    import ini_to_prefab.toolkit as toolkit
    client=tmp_path/'client';source=client/'ui/Font/other.ttf';source.parent.mkdir(parents=True)
    source.write_bytes(b'font-not-in-cocos')
    imported=tmp_path/'project/assets/Fonts';fallback=imported/'fzht_GBK.TTF';fallback.parent.mkdir(parents=True)
    fallback.write_bytes(b'fallback-font')
    write_json(Path(str(fallback)+'.meta'),{'ver':'1.1.2','uuid':'ef8a26b9-cbe0-45cd-ad34-21230a241cff','importer':'ttf-font','subMetas':{}})
    def read_ini(path):
        return {'18':{'FontID':'0','Color':'white'}} if path.name=='Font.ini' else {'0':{'File':'ui/Font/other.ttf','Size':'15'}}
    monkeypatch.setattr(toolkit,'read_ini',read_ini)
    audit={'sections':{'Text':{'._WndType':'Text','FontScheme':'18'}},
           'visual':{'nodes':{'Text':{'text':{'fontPath':str(source)}}}}}
    return client, source, imported, fallback, audit


def test_missing_cocos_font_stages_only_existing_fzht_without_publishing(tmp_path, monkeypatch):
    client, source, imported, fallback, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    result=prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'candidate/project/assets',imported)
    entry=result['fonts'][path_key(source)]
    assert entry['uuid']=='ef8a26b9-cbe0-45cd-ad34-21230a241cff'
    assert entry['path']==str(fallback.resolve()) and entry['publish'] is False and entry['fallback'] is True
    assert result['fallbackFont']['uuid']==entry['uuid']
    assert result['fontStyles']['18']['fontUuid']==entry['uuid']
    assert {p.name for p in (tmp_path/'candidate/project/assets/Fonts').rglob('*') if p.is_file()} == {'fzht_GBK.TTF', 'fzht_GBK.TTF.meta'}
    assert sha256(Path(entry['stagedPath'])) == sha256(fallback) != sha256(source)
    assert not (imported/'other.ttf').exists()
    assert any(w['code']=='font_fallback_to_fzht' for w in result['warnings'])
    sections=OrderedDict({'Root':{'._WndType':'WndFrame'},'Text':{'._WndType':'Text','._Parent':'Root','FontScheme':'18'}})
    report={'warnings':[],'errors':[]}
    objects=PrefabBuilder('Root',sections,report,Resolver(),visual_assets=result).build()
    label=next(o for o in objects if o.get('__type__')=='cc.Label')
    assert label['_N$file']=={'__uuid__':entry['uuid']} and label['_isSystemFontUsed'] is False


def test_all_unmatched_fonts_share_fzht_and_keep_styles(tmp_path, monkeypatch):
    client, source, imported, _, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    other=client/'ui/Font/second.ttf';other.write_bytes(b'another-font')
    audit['sections']['Other']={'._WndType':'Text','FontScheme':'18'}
    audit['visual']['nodes']['Other']={'text':{'fontPath':str(other)}}
    result=prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'candidate/project/assets',imported)
    assert result['fonts'][path_key(source)]['uuid']==result['fonts'][path_key(other)]['uuid']==result['fallbackFont']['uuid']
    assert result['fontStyles']['18']['fontSize']==15
    assert result['fontStyles']['18']['fontScale']==1


@pytest.mark.parametrize('broken', ['font', 'meta', 'uuid', 'importer'])
def test_fallback_requires_valid_existing_fzht(tmp_path, monkeypatch, broken):
    client, _, imported, fallback, audit = _fallback_font_fixture(tmp_path, monkeypatch)
    nested=imported/'Base/fzht_GBK.TTF';nested.parent.mkdir()
    nested.write_bytes(fallback.read_bytes())
    write_json(Path(str(nested)+'.meta'),{'uuid':'7b34a63f-547c-423a-9c0c-01aa89485770','importer':'ttf-font'})
    meta=Path(str(fallback)+'.meta')
    if broken=='font': fallback.unlink()
    elif broken=='meta': meta.unlink()
    elif broken=='uuid': write_json(meta,{'uuid':'bad','importer':'ttf-font'})
    else: write_json(meta,{'uuid':'ef8a26b9-cbe0-45cd-ad34-21230a241cff','importer':'sprite-frame'})
    with pytest.raises((FileNotFoundError,ValueError)):
        prepare_visual_assets([audit],client,tmp_path/'old',tmp_path/'candidate/project/assets',imported)


def test_box_icon_is_runtime_only_even_with_a_resolved_icon(tmp_path, monkeypatch):
    from PIL import Image
    from test_empty_frames import uitex

    monkeypatch.setattr('ini_to_prefab.toolkit.read_ini', lambda _: {})
    client = tmp_path / 'client'
    raw = 'ui/Image/icon/example.UITex'
    icon = uitex(client / raw, [(8, 8)])
    target = tmp_path / 'live'
    png = target / 'Texture/icon/example.png'
    png.parent.mkdir(parents=True)
    Image.new('RGBA', (8, 8)).save(png)
    sections = {
        'Root': {'._WndType': 'WndFrame'},
        'Box': {'._WndType': 'Box', '._Parent': 'Root', 'Width': '46', 'Height': '44', 'IconID': '0'},
    }
    fact = {'resource': {'kind': 'icon', 'status': 'resolved', 'resolvedPath': str(icon),
                         'selectedFrame': 0, 'frameKnown': True, 'imageType': 0}}
    visual = {'nodes': {'Box': fact}}
    manifest = prepare_visual_assets([{'sections': sections, 'visual': visual}], client, target / 'UIAtlas',
                                     tmp_path / 'stage/assets', tmp_path / 'Fonts',
                                     atlas_destination=target / 'UIAtlas', reuse_target_assets=True)
    assert not manifest['images'] and not manifest['warnings']

    sections['Picture'] = {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'FromIconID', 'Frame': '0'}
    visual['nodes']['Picture'] = fact
    assets = {'fonts': {}, 'images': {path_key(icon): {'rawPath': raw, 'groups': {}}}}
    report = {'warnings': [], 'errors': []}
    objects = PrefabBuilder('Root', sections, report, Resolver(), visual_facts=visual, visual_assets=assets).build()
    box = next(obj for obj in objects if obj.get('_name') == 'Box')
    assert box['_contentSize']['width'] == 46 and box['_contentSize']['height'] == 44
    assert not box['_components']
    sprite, = [obj for obj in objects if obj['__type__'] == 'cc.Sprite']
    assert sprite['_spriteFrame']['__uuid__'] == 'frame-0-slice-0'


def test_atlas_sprite_samples_packed_position_not_original_trim(tmp_path):
    import plistlib
    from PIL import Image
    from ini_to_prefab.core import _write_atlas_meta
    from ini_to_prefab.toolkit import read_json,call_json
    assets=tmp_path/'project/assets';base=assets/'Atlas/test';base.parent.mkdir(parents=True)
    atlas=Image.new('RGBA',(20,10),(255,0,0,255));atlas.paste((0,0,255,255),(10,0,20,10));atlas.save(Path(str(base)+'.png'))
    plist={'metadata':{'size':'{20,10}'},'frames':{'legacy_0000.tga':{
        'frame':'{{10,0},{10,10}}','sourceColorRect':'{{0,0},{10,10}}','sourceSize':'{10,10}','offset':'{0,0}'}}}
    Path(str(base)+'.plist').write_text(plistlib.dumps(plist).decode('utf-8'),encoding='utf-8',newline='')
    _write_atlas_meta(base,plist,'test/atlas')
    metadata=read_json(Path(str(base)+'.plist.meta'));frame=metadata['subMetas']['legacy_0000.tga']
    assert frame['trimX']==10 and frame['trimY']==0
    plan={'kind':'prefab-create-plan','root':'root','nodes':[{'key':'root','name':'Sample','parent':None,
        'attrs':{'_contentSize':{'__type__':'cc.Size','width':10,'height':10}}}],
        'components':[{'key':'sprite','type':'cc.Sprite','node':'root','attrs':{
          '_spriteFrame':{'__uuid__':frame['uuid']},'_sizeMode':0,'_type':0}}]}
    target=assets/'Prefab/Sample.prefab';target.parent.mkdir()
    call_json('prefab_tool','create',str(target),'--force','--plan','-',request=plan)
    output=tmp_path/'sample.png'
    call_json('prefab_render','render',str(target),'--out',str(output),'--canvas-w','20','--canvas-h','20')
    with Image.open(output) as image:
        assert image.convert('RGBA').getpixel((10,10))==(0,0,255,255)
