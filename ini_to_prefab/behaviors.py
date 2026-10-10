"""Generate runtime behavior adapters from audited INI facts."""
from __future__ import annotations

import json
import re

from .runtime_assets import runtime_asset


def attach(builder, name, node_id, script, **attrs):
    names = ['Yoga', script] if script == 'LegacyFlexLayout' else [script]
    for item in names:
        asset = runtime_asset(item)
        if not any(s['path'] == asset['path'] for s in builder.runtime_assets): builder.runtime_assets.append(asset)
    cid = builder.add({'__type__': asset['classId'], '_name': '', '_objFlags': 0,
        'node': {'__id__': node_id}, '_enabled': True, '_id': '', **attrs})
    builder.objects[node_id]['_components'].append({'__id__': cid})
    builder.visual_bindings.setdefault(name, {}).setdefault('runtimeAdapters', []).append(script)
    return cid


def find_component(b, node_id, typ):
    return next((r['__id__'] for r in b.objects[node_id]['_components']
                 if b.objects[r['__id__']].get('__type__') == typ), None)


def finalize(b):
    from .core import _num, _int, _bool
    flex_types = {'WndFlexContainer', 'FlexHandle', 'WndList', 'WndTreeList'}
    for name, node_id in list(b.node_ids.items()):
        cfg = b.sections[name]; typ = cfg.get('._WndType'); node = b.objects[node_id]
        if typ == 'Animate':
            image_record=next((v for v in b.visual_assets['images'].values()
                               if v['rawPath'].casefold()==cfg.get('Image','').casefold()),{})
            groups={int(k):v for k,v in image_record.get('groups',{}).items()}
            if not groups.get(_int(cfg.get('Group'))): continue
            sequence = b._visual_states(name, cfg).get('normal', [])
            image_type = _int(str((b.visual_facts or {}).get('nodes', {}).get(name, {}).get('resource', {}).get('imageType', 0)))
            records = [b.resolver.resolve(cfg['Image'], f['frame_index'], image_type) for f in sequence] if cfg.get('Image') else []
            sprite = find_component(b, b.sprite_targets.get(name, node_id), 'cc.Sprite')
            if sprite is not None and records and all(r and r.get('uuid') for r in records):
                reverse = _bool(cfg.get('Reverse'))
                selected = (b.visual_facts or {}).get('nodes', {}).get(name, {}).get('resource', {}).get('selectedFrame')
                start = next((i for i,f in enumerate(sequence) if f['frame_index']==selected),0)
                b.objects[sprite]['_spriteFrame'] = {'__uuid__': records[start]['uuid']}
                attach(b,name,node_id,'LegacyAnimate',sprite={'__id__':sprite},
                    frames=[{'__uuid__':r['uuid']} for r in records],
                    intervals=[max(0,_num(f.get('interval_ms')))/1000 for f in sequence],
                    loopCount=max(-1,_int(cfg.get('LoopCount'),-1)),reverse=reverse,startFrame=start)
                b.visual_bindings[name]['playbackImplemented'] = True
                b.report['warnings'][:] = [w for w in b.report['warnings'] if not(w.get('node')==name and w['code']=='animate_static_frame_only')]
        if typ == 'Text' and _bool(cfg.get('AutoEtc')):
            label_id = find_component(b,node_id,'cc.Label'); label = b.objects[label_id]
            text_fact=(b.visual_facts or {}).get('nodes',{}).get(name,{}).get('text',{})
            if not re.search(r'<[^>]+>',label['_string']) and not (_bool(cfg.get('Vertical')) or text_fact.get('vertical')):
                attach(b,name,node_id,'LegacyTextOverflow',label={'__id__':label_id},fullText=label['_string'],multiline=_bool(cfg.get('MultiLine')))
            else:
                b.report['warnings'].append({'code':'text_overflow_special_layout','node':name})
        elif typ == 'Text' and b.layout_facts and b._layout_resize(cfg):
            label_id=find_component(b,node_id,'cc.Label')
            attach(b,name,node_id,'LegacyTextSizing',label={'__id__':label_id},initialText=b.objects[label_id]['_string'])
        if typ == 'Text' and _bool(cfg.get('AutoTip')):
            b.report['warnings'].append({'code':'text_tooltip_requires_ui_service','node':name})
        if typ == 'WndEdit':
            edit = find_component(b,node_id,'cc.EditBox')
            attach(b,name,node_id,'LegacyEditPadding',edit={'__id__':edit},
                left=_num(cfg.get('PaddingLeft')),right=_num(cfg.get('PaddingRight')),
                top=_num(cfg.get('PaddingTop')),bottom=_num(cfg.get('PaddingBottom')),
                placeholderX=_num(cfg.get('PlaceholderLeft')),placeholderY=_num(cfg.get('PlaceholderTop')),
                textAlign=_int(cfg.get('HAlign')),textVAlign=_int(cfg.get('ContentVAlign',cfg.get('VAlign'))),
                placeholderAlign=_int(cfg.get('PlaceholderHAlign')),placeholderVAlign=_int(cfg.get('PlaceholderVAlign'),1))
        if typ == 'Handle' and 1 <= _int(cfg.get('HandleType')) <= 5:
            # Explicit scroll layout is a user-selected override and remains native.
            if any(s.get('content')==name and s.get('layout','none')!='none' for s in b.scroll_specs.values()): continue
            ht=_int(cfg['HandleType']); children=b.children.get(name,[])
            if ht==5: children=[n for n in children if b.sections[n].get('._WndType')=='TreeLeaf']
            else: children=[n for n in children if not b.sections[n].get('._WndType','').startswith('Wnd')]
            layout=find_component(b,node_id,'cc.Layout')
            if layout is not None: b.objects[layout]['_enabled']=False
            rich=[n for n in children if b.sections[n].get('._WndType')=='Text' and _bool(b.sections[n].get('RichText'),True)]
            attach(b,name,node_id,'LegacyHandleLayout',items=[{'__id__':b.node_ids[n]} for n in children],
                richItems=[{'__id__':b.node_ids[n]} for n in rich],
                handleType=ht,minRowHeight=max(0,_num(cfg.get('MinRowHeight'))) if ht in {1,2} else 0,
                maxRowHeight=max(0,_num(cfg.get('MaxRowHeight'))) if ht==2 else 1048575,
                rowSpacing=_num(cfg.get('RowSpacing')),rowReverse=_bool(cfg.get('RowReverse')),
                hAlign=min(2,max(0,_int(cfg.get('HAlign')))),vAlign=min(2,max(0,_int(cfg.get('VAlign')))),
                contentVAlign=min(2,max(0,_int(cfg.get('ContentVAlign')))),autoSize=bool(b._layout_resize(cfg)),
                ignoreInvisibleChild=True if ht==5 else _bool(cfg.get('IgnoreInvisibleChild')))
            b.report['warnings'][:]=[w for w in b.report['warnings'] if not(w.get('node')==name and w['code']=='layout_component_partial')]
            if rich: b.report['warnings'].append({'code':'handle_text_fragments_partial','node':name,'children':rich,
                'reason':'Whole text nodes are arranged; per-fragment inline reflow and tab stops require a rich-text adapter'})
        if typ in flex_types:
            if any(s.get('content')==name and s.get('layout','none')!='none' for s in b.scroll_specs.values()): continue
            children=[n for n in b.children.get(name,[]) if (b.sections[n].get('._WndType','').startswith('Wnd') if typ!='FlexHandle' else not b.sections[n].get('._WndType','').startswith('Wnd'))]
            attrs=[]
            for n in children:
                c=b.sections[n]; w,h=b._node_size(n)
                props={k:v for k,v in c.items() if k.startswith(('Flex','Min','Max')) or k=='AspectRatio'}
                for k in ('MinWidth','MinHeight','MaxWidth','MaxHeight'):
                    if 'Flex'+k in c: props[k]=c['Flex'+k]
                props.update(Width=_num(c.get('Width'),w),Height=_num(c.get('Height'),h));attrs.append(props)
            settings=dict(cfg)
            for k in ('MinWidth','MinHeight','MaxWidth','MaxHeight'):
                if 'Flex'+k in cfg:settings[k]=cfg['Flex'+k]
            attach(b,name,node_id,'LegacyFlexLayout',items=[{'__id__':b.node_ids[n]} for n in children],
                settings=json.dumps(settings,ensure_ascii=False),itemSettings=json.dumps(attrs,ensure_ascii=False))
            b.report['warnings'][:]=[w for w in b.report['warnings'] if not(w.get('node')==name and w['code']=='container_mapping_requires_decision')]
    bind_scrollbars(b)


def bind_scrollbars(b):
    from .core import _int, _bool
    bound=set()
    for owner, owner_id in b.node_ids.items():
        scroll_id=find_component(b,owner_id,'cc.ScrollView')
        if scroll_id is None or not b.objects[scroll_id].get('content'): continue
        cfg=b.sections[owner]
        axes=[]
        for field,vertical,prev,next_ in [('VerScrollBar',True,'ScrollButtonUp','ScrollButtonDown'),('HorScrollBar',False,'ScrollButtonLeft','ScrollButtonRight')]:
            name=cfg.get(field)
            if not name: continue
            if name not in b.node_ids or b.sections[name].get('._WndType')!='WndNewScrollBar':
                b.report['warnings'].append({'code':'scrollbar_binding_unresolved','node':owner,'target':name});continue
            bar=b.sections[name]; thumb=bar.get('SlideBtn'); bar_id=b.node_ids[name]
            if bool(_int(bar.get('Type'))) != vertical or name not in b._subtree_names(owner):
                b.report['warnings'].append({'code':'scrollbar_direction_or_hierarchy_mismatch','node':name,'owner':owner});continue
            if name in bound or thumb not in b.node_ids or b.sections[thumb].get('._Parent')!=name:
                b.report['warnings'].append({'code':'scrollbar_thumb_or_owner_unresolved','node':name,'thumb':thumb});continue
            bound.add(name)
            def button(key):
                target=cfg.get(key)
                if not target:return None
                if target not in b.node_ids:
                    b.report['warnings'].append({'code':'scrollbar_button_unresolved','node':owner,'target':target});return None
                return {'__id__':b.node_ids[target]}
            attach(b,name,bar_id,'LegacyScrollBar',scroll={'__id__':scroll_id},thumb={'__id__':b.node_ids[thumb]},
                previous=button(prev),next=button(next_),vertical=vertical,
                interactable=b._interactable(name,bar,'Disable'),
                autoHide=_bool(bar.get('AutoHideSlideButton')),autoResize=_bool(bar.get('AutoResizeSlideButton')),
                stepSize=10,pageSteps=max(0,_int(bar.get('PageStepCount'))),initialStep=max(0,_int(bar.get('ScrollPos'))))
            axes.append('vertical' if vertical else 'horizontal')
        if axes:
            b.objects[scroll_id]['horizontal']='horizontal' in axes
            b.objects[scroll_id]['vertical']='vertical' in axes
    for name,cfg in b.sections.items():
        if cfg.get('._WndType')=='WndNewScrollBar' and name not in bound:
            b.report['warnings'].append({'code':'scrollbar_requires_scrollview_binding','node':name})
