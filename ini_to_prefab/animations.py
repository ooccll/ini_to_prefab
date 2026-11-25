"""Native cc.AnimationClip assets only; no generated scripts or event handlers."""
import hashlib
import json
import math
from pathlib import Path
import uuid

from .toolkit import read_json, write_json
from .visual import image_key


def clip_spec(data):
    content=json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(',',':'))
    digest=hashlib.sha256(content.encode('utf-8')).hexdigest()
    return {'path':f'Animation/IniConverted/{digest}.anim','data':data,
            'uuid':str(uuid.uuid5(uuid.NAMESPACE_URL,'ini-native-animation/'+digest))}


def add_animations(b):
    from .core import _int
    for name,cfg in b.sections.items():
        if cfg.get('._WndType')!='Animate' or not cfg.get('Image'):continue
        record = b.image_records.get(image_key(cfg['Image']), {})
        group={int(k):v for k,v in record.get('groups',{}).items()}.get(_int(cfg.get('Group')),[])
        if not group:continue
        loops=_int(cfg.get('LoopCount'),-1)
        fact=(b.visual_facts or {}).get('nodes',{}).get(name,{}).get('resource',{})
        selected=fact.get('selectedFrame')
        start=next((i for i,f in enumerate(group) if f['frame_index']==selected),0)
        if loops==0:
            b.visual_bindings[name].update(playbackMode='stopped',playbackImplemented=True)
            b.report['warnings'][:]=[w for w in b.report['warnings'] if not(w.get('node')==name and w['code']=='animate_static_frame_only')]
            continue
        reverse=_int(cfg.get('Reverse'))!=0
        if loops<0:
            order=[(start+(-i if reverse else i))%len(group) for i in range(len(group))]
        else:
            order=list(range(start,-1,-1)) if reverse else list(range(start,len(group)))
            cycle=list(range(len(group)-1,-1,-1)) if reverse else list(range(len(group)))
            if len(order)+(loops-1)*len(cycle)>10000:
                b.report['warnings'].append({'code':'animation_clip_too_large','node':name});continue
            order+=cycle*(loops-1)
        if any(not math.isfinite(float(f['interval_ms'])) or float(f['interval_ms'])<=0 for f in group):
            b.report['warnings'].append({'code':'animation_zero_interval_unmapped','node':name});continue
        frames=[]; t=0.; missing=False
        for i in order:
            index = group[i]['frame_index']
            data=b._resolve_frame(name,cfg['Image'],index,int(fact.get('imageType',cfg.get('ImageType',0))))
            if (not data or not data.get('uuid')) and not (
                b._is_empty_frame(cfg['Image'], index) or b._missing_image_reason(cfg['Image'], index)
            ):
                missing=True;break
            frames.append({'frame':t,'value':b._frame_reference(data)})
            t=round(t+float(group[i]['interval_ms'])/1000,9)
        if missing:continue
        frames.append({'frame':t,'value':frames[0 if loops<0 else -1]['value']})
        asset=clip_spec({'__type__':'cc.AnimationClip','_name':'INI_'+name,'_objFlags':0,'_native':'',
            '_duration':t,'sample':1000,'speed':1,'wrapMode':2 if loops<0 else 1,
            'curveData':{'comps':{'cc.Sprite':{'spriteFrame':frames}}},'events':[]})
        b.animation_assets.append(asset)
        owner=b.sprite_targets[name]
        cid=b.add({'__type__':'cc.Animation','_name':'','_objFlags':0,'node':{'__id__':owner},
            '_enabled':True,'_defaultClip':{'__uuid__':asset['uuid']},'_clips':[{'__uuid__':asset['uuid']}],
            'playOnLoad':True,'playOnLoadDelay':-1,'_id':''})
        b.objects[owner]['_components'].append({'__id__':cid})
        b.visual_bindings[name].update(playbackImplemented=True,animationClip=asset['uuid'],
            playbackMode='native_animation',timingMode='cocos_continuous_time')
        b.report['warnings'][:]=[w for w in b.report['warnings'] if not(w.get('node')==name and w['code']=='animate_static_frame_only')]
        b.report['warnings'].append({'code':'native_animation_timing_review','node':name,
            'reason':'Native continuous-time playback; KGUI drops excess elapsed time and advances hidden animations globally'})


def materialize_clips(specs, output, *, dry_run=False):
    if not specs:return []
    assets=next((p for p in output.parents if p.name.lower()=='assets'),None)
    if assets is None:raise ValueError('Animation clips require a Prefab inside Creator assets')
    targets=[]
    for spec in specs:
        data=spec.get('data',{})
        if spec!=clip_spec(data) or data.get('__type__')!='cc.AnimationClip' or data.get('events')!=[]:
            raise ValueError('Invalid native animation asset')
        if set(data.get('curveData',{}))!={'comps'} or set(data['curveData']['comps'])!={'cc.Sprite'}:
            raise ValueError('Only native Sprite animation curves are generated')
        # clip_spec recomputes the complete relative filename: path traversal or
        # script extensions cannot be smuggled into the asset-writing entry point.
        p=assets/spec['path'];meta=Path(str(p)+'.meta')
        if p.exists() and read_json(p)!=data:raise ValueError(f'Animation asset conflict: {p}')
        if meta.exists() and read_json(meta).get('uuid')!=spec['uuid']:raise ValueError(f'Animation UUID conflict: {meta}')
        targets.append((p,meta,spec))
    if not dry_run:
        for p,meta,spec in targets:
            if not meta.exists():write_json(meta,{'ver':'2.1.2','uuid':spec['uuid'],'importer':'animation-clip','subMetas':{}})
            if not p.exists():write_json(p,spec['data'])
    return [str(p) for path,meta,_ in targets for p in (path,meta)]


def preserve_clip(source,target):
    if not target.exists():return
    if target.suffix=='.meta':
        if read_json(source).get('uuid')!=read_json(target).get('uuid'):raise ValueError(f'Animation UUID conflict: {target}')
        source.write_bytes(target.read_bytes())
    elif read_json(source)!=read_json(target):raise ValueError(f'Animation asset conflict: {target}')


def clip_dependencies(prefab, refs):
    """Resolve UUIDs inside animation resources, which prefab-only scans miss."""
    import tempfile
    from .toolkit import call_json
    assets=next((p for p in Path(prefab).resolve().parents if p.name.lower()=='assets'),None)
    paths=sorted({str(assets/r['asset']) for r in refs if assets is not None
                  and str(r.get('asset','')).lower().endswith('.anim')})
    if not paths:return {'ok':True,'clips':0,'references':0,'missing':[]}
    payload=[{'animation':read_json(Path(p))} for p in paths]
    with tempfile.TemporaryDirectory(prefix='ini_animation_refs_') as folder:
        probe=Path(folder)/'references.prefab'
        write_json(probe,[{'__type__':'cc.Prefab','data':{'__id__':1}},
            {'__type__':'cc.Node','_name':'AnimationReferences','_parent':None,'_children':[],
             '_components':[],'animationResources':payload}])
        checked=call_json('prefab_tool','uuid',probe,'--resolve','--assets',assets)
        from .asset_identity import include_embedded_textures
        checked = include_embedded_textures(probe, checked, assets_root=assets)
    missing=[dict(r,clip=paths[int(r['field'].split('.')[1])]) for r in checked['refs'] if r.get('asset')=='(未找到)']
    return {'ok':not missing,'clips':len(paths),'references':checked['count'],'missing':missing}
