from __future__ import annotations

import copy
import json
import plistlib
import re
import shutil
import subprocess
import uuid
from pathlib import Path

from .toolkit import call_json,read_json,sha256,tool,write_json
from .atlas import publish_atlas, asset_file, SUFFIXES


DEFAULT_ATLAS_ASSET_SUBDIR = Path('UIAtlas2/dx')


def normalize_atlas_asset_subdir(value: str | Path | None = None) -> Path:
    """Return a safe Creator-assets-relative UIAtlas2 descendant path."""
    path = Path(value or DEFAULT_ATLAS_ASSET_SUBDIR)
    if path.is_absolute() or len(path.parts) < 2 or path.parts[0].casefold() != 'uiatlas2':
        raise ValueError('Atlas staging directory must be a subdirectory of UIAtlas2')
    if any(part in {'.', '..'} for part in path.parts):
        raise ValueError('Atlas staging directory must not contain path traversal')
    return path


SHARED_FZHT_FONT_NAME = 'fzht_gbk.ttf'
SHARED_FZHT_FONT_RELATIVE = Path('Base/fzht_GBK.TTF')


def path_key(path: str | Path) -> str:
    return Path(path).resolve().as_posix().casefold()


def collect_visual(ini: Path, sections: dict) -> dict:
    request={'ini':str(ini.resolve()),'select':{'all':[{'field':'name','op':'exists'}]},
             'include':['text','resource','state']}
    response=call_json('ini_render','query','--request','-',request=request)
    nodes={n['name']:{k:n[k] for k in ('text','resource','state') if k in n}
           for n in response['data']['nodes'] if n['name'] in sections}
    return {'request':request,'nodes':nodes,'diagnostics':response['diagnostics']}


def source_asset(client: Path, raw: str) -> Path:
    return client / raw.replace('\\','/').lstrip('/')


def animation_groups(path: Path) -> dict[int,list[dict]]:
    p=subprocess.run([str(tool('MergeTgaCli')),'--json','list-animations',str(path)],capture_output=True,timeout=30)
    d=json.loads(p.stdout.decode('utf-8'))
    if p.returncode or d.get('status')!='ok':raise RuntimeError(f'cannot read UITex groups: {path}')
    return {int(g['original_index']):g['frames'] for g in d['animations']}


def slice_borders(width: int,height: int,image_type: int) -> tuple[int,int,int,int]:
    # Same integer rule as source ini_render resize_with_slice, not a heuristic quarter-border.
    horizontal=image_type in {10,11,17,18}
    vertical=image_type in {10,12,17,19}
    x=min(max(width//3,1),width//2) if horizontal else 0
    y=min(max(height//3,1),height//2) if vertical else 0
    return x,x,y,y


def resource_frames(cfg: dict, fact: dict, groups: dict[int,list[dict]]) -> dict:
    resource=fact.get('resource',{})
    def group(key):
        raw=cfg.get(key)
        if raw is None or raw=='':return None
        frames=groups.get(int(raw))
        return copy.deepcopy(frames) if frames else []
    states={}
    if cfg.get('._WndType') == 'Animate':
        # The probe's selectedFrame is only the current image, not the animation.
        raw = cfg.get('Group', '0')
        if int(raw) >= 0:
            frames = groups.get(int(raw), [])
            if frames: return {'normal': copy.deepcopy(frames)}
    for state,key in [('normal','NormalGroup'),('hover','MouseOverGroup'),('pressed','MouseDownGroup'),('disabled','DisableGroup')]:
        frames=group(key)
        if frames is not None:states[state]=frames
    if cfg.get('._WndType')=='WndCheckBox':
        for state,key in [('unchecked','UnCheckAndEnable'),('checked','CheckAndEnable'),
            ('unchecked_disabled','UnCheckAndDisable'),('checked_disabled','CheckAndDisable'),
            ('hover_unchecked','UnCheckedAndEnableWhenMouseOver'),('hover_checked','CheckedAndEnableWhenMouseOver'),
            ('hover_checked_disabled','CheckedAndDisableWhenMouseOver'),('hover_unchecked_disabled','UnCheckedAndDisableWhenMouseOver'),
            ('checking','Checking'),('unchecking','UnChecking')]:
            frames=group(key)
            if frames is not None:states[state]=frames
        state=fact.get('state',{})
        key='checked' if state.get('checked') else 'unchecked'
        if state.get('disabled'):key+='_disabled'
        if key in states:states['normal']=states[key]
    if 'normal' not in states:
        selected=resource.get('selectedFrame') if resource.get('frameKnown') else None
        if selected is None:
            grouped=group('Group')
            if grouped:states['normal']=grouped
            elif int(cfg.get('Frame','-1'))>=0:selected=int(cfg['Frame'])
        if selected is not None and selected>=0:states['normal']=[{'frame_index':selected,'interval_ms':0}]
    return states


def prepare_visual_assets(audits: list[dict], client: Path, atlas_root: Path, assets_root: Path,
                          imported_font_root: Path | None=None, *, work_root: Path | None=None,
                          atlas_destination: Path | None=None, state_root: Path | None=None, publication=None,
                          atlas_asset_subdir: str | Path | None=None) -> dict:
    assets_root=assets_root.resolve();atlas_root=atlas_root.resolve()
    imported_font_root=imported_font_root.resolve() if imported_font_root else None
    atlas_asset_subdir = normalize_atlas_asset_subdir(atlas_asset_subdir)
    atlas_stage_root = assets_root / atlas_asset_subdir
    manifest={'kind':'ini-visual-assets','assetsRoot':str(assets_root),'fonts':{},'images':{},'inputs':[], 'outputs':[], 'unknowns':[],
              'atlasAssetRoot':str(atlas_stage_root),
              'cacheSummary':{'packedReused':0,'metadataRefreshed':0,'rebuilt':0}}
    font_paths=set();images={}
    from .toolkit import read_ini
    elem=client/'ui/Scheme/Elem'
    schemes=read_ini(elem/'Font.ini');definitions=read_ini(elem/'fontlist.ini')
    from .resource_identity import (cache_file, packing_fingerprint, reusable, preserve_atlas,
                                    atlas_cache_record, prepare_cached_atlas, metadata_reusable)
    fingerprint_options = packing_fingerprint(client) if atlas_destination else None
    if imported_font_root and publication:
        for existing in imported_font_root.rglob('*'):
            if existing.is_file(): publication.watch(existing)
    for audit in audits:
        for name,cfg in audit['sections'].items():
            fact=audit['visual']['nodes'].get(name,{})
            text=fact.get('text',{})
            if text.get('fontPath') and (cfg.get('._WndType')=='Text' or cfg.get('$Text')):
                font_paths.add(Path(text['fontPath']))
            if cfg.get('._WndType') == 'WndEdit':
                for key in ('FontScheme','PlaceholderFontScheme'):
                    scheme=schemes.get(cfg.get(key,'0'),{})
                    raw_font=definitions.get(scheme.get('FontID','0'),{}).get('File')
                    if raw_font: font_paths.add(source_asset(client,raw_font))
            raw=cfg.get('Image')
            effective=cfg
            resource=fact.get('resource',{})
            if not raw and cfg.get('._WndType')=='Box' and resource.get('kind')=='icon' and resource.get('status')=='resolved':
                resolved=Path(resource['resolvedPath']).resolve()
                if not resolved.is_relative_to(client.resolve()):raise ValueError('resolved icon is outside source client')
                raw=resolved.relative_to(client.resolve()).as_posix()
                effective=dict(cfg,Image=raw,Frame=str(resource['selectedFrame']))
            if raw:
                images.setdefault(raw,[]).append((name,effective,fact))
    imported={}
    if imported_font_root:
        for p in imported_font_root.rglob('*'):
            if p.is_file() and p.suffix.lower() in {'.ttf','.otf'} and Path(str(p)+'.meta').is_file():
                imported.setdefault(sha256(p),(p,read_json(Path(str(p)+'.meta'))))
    for src in sorted(font_paths):
        if not src.is_file():manifest['unknowns'].append({'code':'font_source_missing','path':str(src)});continue
        digest=sha256(src)
        direct_existing = None
        direct_meta = None
        # Final publication reuses the shared Creator font instead of selecting a
        # same-content generated copy (for example 204..._fzht_GBK.ttf).
        if publication and src.name.casefold() == SHARED_FZHT_FONT_NAME:
            if not imported_font_root:
                raise ValueError('最终发布模式缺少 Creator 字体目录，无法复用方正黑体')
            direct_existing = (imported_font_root / SHARED_FZHT_FONT_RELATIVE).resolve()
            direct_meta_path = Path(str(direct_existing) + '.meta')
            if not direct_existing.is_file():
                raise FileNotFoundError(f'方正黑体资源不存在: {direct_existing}')
            if not direct_meta_path.is_file():
                raise FileNotFoundError(f'方正黑体元数据不存在: {direct_meta_path}')
            direct_meta = read_json(direct_meta_path)
            try:
                uuid.UUID(str(direct_meta.get('uuid')))
            except (ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f'方正黑体元数据 UUID 无效: {direct_meta_path}') from exc
            publication.watch(direct_existing)
            publication.watch(direct_meta_path)
        matched=imported.get(digest) if direct_existing is None else (direct_existing, direct_meta)
        font_identity=src.relative_to(client).as_posix().casefold()
        stable_prefix=uuid.uuid5(uuid.NAMESPACE_URL,font_identity).hex[:12]
        relative_font = matched[0].relative_to(imported_font_root) if matched else Path(f'{stable_prefix}_{src.name}')
        target=assets_root/'Fonts'/relative_font
        existing_font = imported_font_root / relative_font if imported_font_root else None
        if publication and existing_font:
            publication.watch(existing_font); publication.watch(Path(str(existing_font)+'.meta'))
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists():raise FileExistsError(target)
        shutil.copy2(src,target)
        meta=copy.deepcopy(matched[1]) if matched else {'ver':'1.1.2','uuid':str(uuid.uuid5(uuid.NAMESPACE_URL,'legacy-font/'+font_identity)), 'importer':'ttf-font','subMetas':{}}
        if not matched and existing_font and Path(str(existing_font)+'.meta').is_file():
            meta = read_json(Path(str(existing_font)+'.meta'))
            if not meta.get('uuid'): raise ValueError(f'Invalid existing font identity: {existing_font}')
        write_json(Path(str(target)+'.meta'),meta)
        record={'uuid':meta['uuid'],'path':str(direct_existing or target),'source':str(src),
            'sourceIdentity':font_identity,'sourceSha256':digest,'reusedImportedUuid':bool(matched)}
        if direct_existing is not None:
            record.update({'publish':False,'stagedPath':str(target),'existingPath':str(direct_existing)})
        manifest['fonts'][path_key(src)]=record
        manifest['inputs'].append({'path':str(src),'sha256':digest})
    for raw,uses in images.items():
        source=source_asset(client,raw)
        relative=Path(re.sub(r'^ui[/\\]image[/\\]','',raw,flags=re.I).replace('\\','/')).with_suffix('')
        base=atlas_root/relative
        existing = atlas_destination / relative if atlas_destination else None
        cache = cache_file(state_root, existing) if existing else None
        fingerprint = dict(fingerprint_options, source=sha256(source)) if existing and source.is_file() else None
        if existing and publication:
            for suffix in SUFFIXES:
                publication.watch(asset_file(existing, suffix))
            publication.watch(cache)
        can_reuse = bool(existing and fingerprint and reusable(existing, cache, fingerprint))
        if existing:
            # Existing files without a matching source/tool fingerprint are identity inputs only.
            base = existing if can_reuse else assets_root.parent / 'uncached' / relative
        prepared_ktx=asset_file(base, '.ktx') if can_reuse else None
        paths=[Path(str(base)+s) for s in ('.png','.png.meta','.plist','.plist.meta')]
        refresh_metadata = bool(can_reuse and not metadata_reusable(existing, cache))
        if can_reuse:
            if refresh_metadata:
                paths=prepare_cached_atlas(existing, work_root or assets_root.parent, raw.replace('\\','/').casefold())
            manifest['inputs'].extend({'path':str(asset_file(existing,suffix)),
                                       'sha256':sha256(asset_file(existing,suffix))} for suffix in SUFFIXES)
        direct=source.suffix.lower() in {'.tga','.png','.jpg','.bmp'}
        if direct and source.is_file() and not all(p.is_file() for p in paths):
            from .core import _write_atlas_meta
            temp=(work_root or assets_root.parent)/'direct-image-build'/sha256(source)[:16]
            temp.mkdir(parents=True,exist_ok=True)
            # TexturePacker performs pixel conversion; source files and CLI frame indices are untouched.
            image=temp/('legacy_'+uuid.uuid5(uuid.NAMESPACE_URL,raw.casefold()).hex[:12]+'_0000'+source.suffix)
            if not image.exists():shutil.copy2(source,image)
            generated=temp/'atlas';png=Path(str(generated)+'.png');packed=Path(str(generated)+'.plist')
            packer=client.parent/'tools/CocosCreator/project/Tools/TexturePacker/bin/TexturePacker.exe'
            from .workspace import ascii_path
            with ascii_path(temp) as mapped:
                subprocess.run([str(packer),'--format','cocos2d','--texture-format','png','--disable-rotation',
                    '--sheet',str(mapped / png.name),'--data',str(mapped / packed.name),str(mapped / image.name)],capture_output=True,check=True,timeout=120)
            _write_atlas_meta(generated,plistlib.loads(packed.read_bytes()),raw.replace("\\","/").casefold())
            paths=[Path(str(generated)+s) for s in ('.png','.png.meta','.plist','.plist.meta')]
        if not direct and source.is_file() and not all(p.is_file() for p in paths):
            from .core import ConversionOptions,prepare_atlases
            build_root=(work_root or assets_root.parent)/'atlas-build'
            report={'warnings':[],'errors':[],'resources':[]}
            options=ConversionOptions(source,assets_root/'Prefab',client,build_root,work_root=work_root).resolve()
            prepare_atlases(options,{'image':{'Image':raw}},report)
            generated=build_root/relative
            candidate=[Path(str(generated)+s) for s in ('.png','.png.meta','.plist','.plist.meta')]
            if all(p.is_file() for p in candidate):
                paths=candidate
                prepared_ktx=asset_file(generated,'.ktx')
            else:manifest['unknowns'].extend(report['warnings'])
        if not source.is_file() or not all(p.is_file() for p in paths):
            manifest['unknowns'].append({'code':'atlas_source_or_target_missing','image':raw,'sourceExists':source.is_file()});continue
        groups={} if direct else animation_groups(source)
        plist=plistlib.loads(paths[2].read_bytes());meta=read_json(paths[3])
        used_slices=set()
        for name,cfg,fact in uses:
            image_type=int(fact.get('resource',{}).get('imageType',cfg.get('ImageType','0')))
            for frames in resource_frames(cfg,fact,groups).values():
                if image_type in {10,11,12,17,18,19}:
                    used_slices.update((int(f['frame_index']),image_type) for f in frames)
        # Retain accurate trim geometry from the actual packed atlas.
        for key,frame_meta in meta['subMetas'].items():
            packed=plist['frames'].get(key)
            if packed:
                atlas_rect=[int(v) for v in re.findall(r'-?\d+',str(packed.get('frame','')))]
                offset=[int(v) for v in re.findall(r'-?\d+',str(packed.get('offset','')))]
                if len(atlas_rect)==4:frame_meta['trimX'],frame_meta['trimY']=atlas_rect[:2]
                if len(offset)==2:frame_meta['offsetX'],frame_meta['offsetY']=offset
        for frame,image_type in sorted(used_slices):
            matches=[k for k in meta['subMetas'] if re.search(fr'_{frame:04d}\.(png|tga)$',k,re.I)]
            if len(matches)!=1:
                manifest['unknowns'].append({'code':'slice_frame_missing','image':raw,'frame':frame});continue
            original=matches[0];stem=Path(original)
            alias=stem.stem+f'__slice{image_type}'+stem.suffix
            clone=copy.deepcopy(meta['subMetas'][original])
            clone['uuid']=str(uuid.uuid5(uuid.NAMESPACE_URL,raw.casefold()+f'/{frame}/slice{image_type}'))
            left,right,top,bottom=slice_borders(clone['rawWidth'],clone['rawHeight'],image_type)
            clone.update(borderLeft=left,borderRight=right,borderTop=top,borderBottom=bottom)
            meta['subMetas'][alias]=clone;plist['frames'][alias]=copy.deepcopy(plist['frames'][original])
        dest=atlas_stage_root/relative
        texture = read_json(paths[1])
        if existing:
            plist, texture, meta = preserve_atlas(existing, plist, texture, meta)
        outputs=publish_atlas(paths[0],plist,texture,meta,dest,client,prepared_ktx=prepared_ktx,work_root=work_root)
        if existing:
            for suffix in ('.json.meta', '.ktx.meta'):
                old_path = asset_file(existing, suffix)
                if old_path.is_file():
                    old_meta = read_json(old_path)
                    if not old_meta.get('uuid'): raise ValueError(f'Invalid existing identity: {old_path}')
                    new_meta = read_json(asset_file(dest, suffix))
                    new_meta['uuid'] = old_meta['uuid']
                    write_json(asset_file(dest, suffix), new_meta)
            cache_stage = assets_root.parent / 'cache' / cache.name
            write_json(cache_stage, atlas_cache_record(dest, fingerprint))
            if publication: publication.add(cache_stage, cache)
        manifest['outputs'].extend({'path':str(p),'sha256':sha256(p)} for p in outputs)
        manifest['inputs'].extend({'path':str(p),'sha256':sha256(p)} for p in paths)
        manifest['images'][path_key(source)]={'rawPath':raw,'groups':groups,'target':str(dest),'source':str(source),'directImage':direct}
        manifest['images'][path_key(source)]['packingStatus']='reused' if can_reuse else 'rebuilt'
        manifest['cacheSummary']['packedReused' if can_reuse else 'rebuilt']+=1
        if refresh_metadata:manifest['cacheSummary']['metadataRefreshed']+=1
        manifest['inputs'].append({'path':str(source),'sha256':sha256(source)})
    # Preserve per-scheme styles for explicit runtime font-state bindings.
    from .toolkit import read_ini
    from .core import _load_colors
    elem=client/'ui/Scheme/Elem'
    colors=_load_colors(elem/'Color.txt')
    used_schemes=set()
    for audit in audits:
        for cfg in audit['sections'].values():
            for key in ('FontScheme','PlaceholderFontScheme','NormalFont','MouseOverFont','MouseDownFont','DisableFont','UncheckFont','CheckFont'):
                if cfg.get(key):used_schemes.add(cfg[key])
            if cfg.get('._WndType') == 'WndEdit': used_schemes.add(cfg.get('PlaceholderFontScheme','0'))
    manifest['fontStyles']={}
    for key in sorted(used_schemes):
        scheme=schemes.get(key,{})
        definition=definitions.get(scheme.get('FontID','0'),{})
        raw_font=definition.get('File')
        source=source_asset(client,raw_font) if raw_font else None
        mapping=manifest['fonts'].get(path_key(source)) if source else None
        manifest['fontStyles'][key]={'fontUuid':mapping['uuid'] if mapping else None,
            'fontPath':str(source) if source else None,
            'fontScale':max(0,float(scheme.get('FontScale','1'))),
            'fontSize':max(1,round(float(definition.get('Size','20'))*max(0,float(scheme.get('FontScale','1'))))),
            'color':list(colors.get(scheme.get('Color','white'),(240,240,240))),
            'stroke':int(scheme.get('BorderSize','0')),'strokeColor':list(colors.get(scheme.get('BorderColor','black'),(0,0,0))),
            'shadow':int(scheme.get('ProjectionSize','0')),'shadowColor':list(colors.get(scheme.get('ProjectionColor','black'),(0,0,0)))}
    return manifest
