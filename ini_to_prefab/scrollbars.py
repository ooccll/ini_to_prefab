"""Bind the existing Cocos Scrollbar only for compatible thumb geometry."""
import math

from .hd_scroll_motion import _transform_ok


def bind_native_scrollbars(b):
    if b.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar'):
        from .hd_scrollbars import bind_hd_scrollbars
        bind_hd_scrollbars(b)
        return
    from .core import _bool, _int
    bound=set()
    def comp(node_id,kind):
        return next((r['__id__'] for r in b.objects[node_id]['_components']
                     if b.objects[r['__id__']]['__type__']==kind),None)
    for owner, owner_id in b.node_ids.items():
        sid=comp(owner_id,'cc.ScrollView')
        if sid is None or not b.objects[sid].get('content'):continue
        content_id=b.objects[sid]['content']['__id__']
        content=b.objects[content_id]
        for field,vertical in [('VerScrollBar',True),('HorScrollBar',False)]:
            name=b.sections[owner].get(field)
            if not name:continue
            cfg=b.sections.get(name,{})
            bid=b.node_ids.get(name); thumb=cfg.get('SlideBtn'); tid=b.node_ids.get(thumb)
            render_id = b.sprite_targets.get(thumb)
            sprite_id = comp(render_id, 'cc.Sprite') if render_id is not None else None
            separate_image = render_id != tid
            reason=None
            if cfg.get('._WndType')!='WndNewScrollBar' or bid is None or tid is None:
                reason='Unresolved scrollbar or explicit SlideBtn'
            elif name in bound or b.sections[thumb].get('._Parent')!=name or name not in b._subtree_names(owner):
                reason='Scrollbar ownership or thumb hierarchy is ambiguous'
            elif bool(_int(cfg.get('Type')))!=vertical or content.get('_parent')!={'__id__':owner_id}:
                reason='Axis or viewport hierarchy does not match native ScrollView'
            elif not _bool(cfg.get('AutoResizeSlideButton')):
                reason='Native Scrollbar always resizes its thumb; source keeps a fixed size'
            elif sprite_id is None:
                reason='Native scrollbar requires a thumb Sprite'
            elif not _compatible_thumb_image(b.objects, tid, render_id):
                reason='Native thumb must have one leaf Sprite matching its authored geometry'
            elif b.objects[bid]['_opacity']!=255 or b.objects[tid]['_opacity']!=255:
                reason='Native Scrollbar controls both bar and thumb opacity; source alpha requires review'
            else:
                axis='height' if vertical else 'width'
                cross='width' if vertical else 'height'
                view=b.objects[owner_id]['_contentSize'][axis];length=content['_contentSize'][axis]
                track=b.objects[bid]['_contentSize'][axis];handle=b.objects[tid]['_contentSize'][axis]
                steps=math.ceil(max(0,length-view)/10);page=max(0,_int(cfg.get('PageStepCount')))
                ratio=page/(steps+page) if page>0 else (1/steps if steps>0 else 1)
                if min(view,length,track)<=0 or length<=view or abs(ratio-view/length)>1e-6 or abs(handle-track*ratio)>1e-6:
                    reason='Source step-based thumb size is not equivalent to native viewport/content ratio'
                else:
                    n=b.objects[tid]
                    coord=n['_trs']['array'][0 if vertical else 1]
                    anchor=n['_anchorPoint']['x' if vertical else 'y']
                    center=coord+(.5-anchor)*n['_contentSize'][cross]
                    if abs(center)>1e-6:reason='Native Scrollbar centers the thumb on the cross axis'
                    current=bid
                    while current is not None:
                        node=b.objects[current]
                        if node['_trs']['array'][7:9]!=[1,1] or node['_eulerAngles']['z'] or node.get('_skewX'):
                            reason='Transformed scrollbar hierarchy requires review';break
                        current=node['_parent']['__id__'] if node.get('_parent') else None
            if reason:
                b.report['warnings'].append({'code':'native_scrollbar_unmapped','node':name,'reason':reason});continue
            cid=b.add({'__type__':'cc.Scrollbar','_name':'','_objFlags':0,'node':{'__id__':bid},'_enabled':True,
                '_N$handle':{'__id__':sprite_id},'_N$direction':1 if vertical else 0,
                '_scrollView':{'__id__':sid},'enableAutoHide':False,'autoHideTime':1,'_id':''})
            b.objects[bid]['_components'].append({'__id__':cid})
            b.objects[sid]['_N$verticalScrollBar' if vertical else '_N$horizontalScrollBar']={'__id__':cid}
            b.objects[sid]['vertical' if vertical else 'horizontal']=True
            if not b.sections[owner].get('HorScrollBar' if vertical else 'VerScrollBar'):
                b.objects[sid]['horizontal' if vertical else 'vertical']=False
            binding={'scroll':owner,'thumb':thumb,
                'interactionMapped':False,'reason':'Existing component synchronizes display only; no new drag or button handlers'}
            if separate_image:
                binding['limitations'] = ['Scrollbar moves and resizes the thumb Sprite; its Button hit area stays in place']
                b.report['warnings'].append({'code': 'native_scrollbar_partial', 'node': name,
                                             'scroll': owner, 'limitations': binding['limitations']})
            b.visual_bindings.setdefault(name,{})['nativeScrollbar']=binding
            bound.add(name)


def _compatible_thumb_image(objects, thumb_id, render_id):
    thumb, render = objects[thumb_id], objects[render_id]
    if render['_children']:
        return False
    if thumb_id == render_id:
        return True
    return (thumb['_children'] == [{'__id__': render_id}] and
            render.get('_migrationOrigin', {}).get('kind') == 'internal' and
            _transform_ok(thumb) and _transform_ok(render) and
            render['_trs']['array'][:2] == [0, 0] and
            all(render[key] == thumb[key] for key in ('_anchorPoint', '_contentSize', '_opacity')))
