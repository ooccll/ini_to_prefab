from __future__ import annotations

import copy
import json
import plistlib
import re
import shutil
import subprocess
from pathlib import Path

from .toolkit import call_json,read_json,sha256,tool,write_json
from .atlas import publish_atlas, asset_file, SUFFIXES
from .default_paths import DEFAULT_ATLAS_ASSET_SUBDIR, DEFAULT_FONT_ROOT, texture_root_for_atlas
from .workspace import filesystem_path


BACKGROUND_BLUR_TYPES = {16, 17, 18, 19}


def normalize_atlas_asset_subdir(value: str | Path | None = None) -> Path:
    """Return the assets-relative directory used to stage the selected atlas."""
    path = Path(value or DEFAULT_ATLAS_ASSET_SUBDIR)
    if path.anchor or not path.parts or path.parts[0].casefold() not in {'uiatlas', 'uiatlas2'}:
        raise ValueError('Atlas staging directory must be inside UIAtlas or UIAtlas2')
    if path.parts[0].casefold() == 'uiatlas2' and len(path.parts) == 1:
        raise ValueError('Legacy atlas staging directory must be a subdirectory of UIAtlas2')
    if any(part in {'.', '..'} for part in path.parts):
        raise ValueError('Atlas staging directory must not contain path traversal')
    return path


def resource_directories(atlas_subdir: Path, destination: Path) -> dict[Path, Path]:
    """Map staged directories to their final locations, including custom HD subdirectories."""
    destinations = {atlas_subdir: destination}
    texture_subdir = texture_root_for_atlas(atlas_subdir)
    if texture_subdir != atlas_subdir:
        atlas_root = destination.resolve()
        for _ in atlas_subdir.parts[1:]:
            atlas_root = atlas_root.parent
        destinations[texture_subdir] = atlas_root.parent / texture_subdir
    return destinations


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


def image_key(raw: str) -> str:
    return raw.replace('\\', '/').casefold()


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


def resource_frames(cfg: dict, fact: dict, groups: dict[int,list[dict]], *, checkbox_defaults=False) -> dict:
    resource=fact.get('resource',{})
    def group(key, default=None):
        raw=cfg.get(key) or default
        if raw is None or raw=='':return None
        try:
            frames=groups.get(int(raw))
        except (ValueError, TypeError):
            return []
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
            frames=group(key, '0' if checkbox_defaults else None)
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
            elif 'Frame' in cfg:
                selected = int(cfg['Frame'])
            elif cfg.get('._WndType') == 'Image':
                mode = str(resource.get('imageType', cfg.get('ImageType', ''))).strip()
                if mode.isdecimal() and int(mode) in BACKGROUND_BLUR_TYPES:
                    selected = 0  # KItemImage's default must also receive its slice borders.
        if selected is not None and selected>=0:states['normal']=[{'frame_index':selected,'interval_ms':0}]
    return states


def prepare_visual_assets(audits: list[dict], client: Path, atlas_root: Path, assets_root: Path,
                          imported_font_root: Path | None=None, *, work_root: Path | None=None,
                          atlas_destination: Path | None=None, state_root: Path | None=None, publication=None,
                          atlas_asset_subdir: str | Path | None=None, project_root: Path | None=None) -> dict:
    from .target_creator import creator_project_for_fonts, load_hd_project
    authoring_project = creator_project_for_fonts(project_root, imported_font_root)
    assets_root=assets_root.resolve();atlas_root=atlas_root.resolve()
    imported_font_root=imported_font_root.resolve() if imported_font_root else None
    atlas_asset_subdir = normalize_atlas_asset_subdir(atlas_asset_subdir)
    atlas_stage_root = assets_root / atlas_asset_subdir
    texture_subdir = texture_root_for_atlas(atlas_asset_subdir)
    texture_stage_root = assets_root / texture_subdir
    manifest={'kind':'ini-visual-assets','assetsRoot':str(assets_root),'fonts':{},'images':{},'inputs':[], 'outputs':[], 'unknowns':[],
              'atlasAssetRoot':str(atlas_stage_root), 'textureAssetRoot':str(texture_stage_root), 'warnings': [],
              'cacheSummary':{'packedReused':0,'metadataRefreshed':0,'rebuilt':0}}
    hd = load_hd_project(authoring_project, manifest, publication)
    font_paths=set();images={}
    from .toolkit import read_ini
    elem=client/'ui/Scheme/Elem'
    schemes=read_ini(elem/'Font.ini');definitions=read_ini(elem/'fontlist.ini')
    from .resource_identity import (cache_file, packing_fingerprint, reusable, preserve_atlas,
                                    atlas_cache_record, prepare_cached_atlas, metadata_reusable, source_frames, source_fingerprint)
    fingerprint_options = None
    if imported_font_root and publication:
        for existing in imported_font_root.glob('*'):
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
                images.setdefault(image_key(raw),[]).append((name,effective,fact))
    from .fonts import ExistingFonts
    font_root = imported_font_root or (project_root / 'assets/Fonts' if project_root else DEFAULT_FONT_ROOT)
    font_resolver = ExistingFonts(font_root, assets_root, manifest, publication)
    manifest['fontPolicy'] = 'existing-or-fzht'
    for src in sorted(font_paths):
        font_resolver.resolve(src, client)
    from .creator_atlas import IdentityStore, folder_meta, write_meta, parse_numbers
    from .toolkit import PROJECT_ROOT
    from .atlas import frame_catalog
    from .single_image import IMAGE_EXTENSIONS, prepare as prepare_image
    from .official_resources import convert_atlas, report_warnings
    state_root = state_root or PROJECT_ROOT / 'state/atlases'
    target_project = project_root or client.parent / 'tools/CocosCreator/project'
    destinations = resource_directories(atlas_asset_subdir, atlas_destination or atlas_stage_root)
    output_roots = {}
    for subdir, destination in destinations.items():
        root = destination.resolve()
        for _ in subdir.parts[1:]:
            root = root.parent
        output_roots[subdir.parts[0]] = root
    game_publication = None
    if publication and any(Path(raw).suffix.lower() == '.uitex' for raw in images) and project_root is not None:
        from .atlas_publication import AtlasPublication
        game_atlas_root = output_roots[atlas_asset_subdir.parts[0]] if texture_subdir != atlas_asset_subdir else None
        game_publication = AtlasPublication(client, target_project, work_root or assets_root.parent,
                                            publication, game_atlas_root=game_atlas_root)
    identities = IdentityStore(state_root.parent, target_project)
    if publication:
        if publication.watch(identities.path) != identities.snapshot:
            raise RuntimeError(f'Atlas identity database changed during preparation: {identities.path}')
        publication.add_lock(identities.path)
    manifest['sourceFrames'] = []
    folders = set()
    def prepare_folders(dest):
        root_name = dest.relative_to(assets_root).parts[0]
        stage_root = assets_root / root_name
        folder = dest.parent
        while folder != stage_root:
            folder_identity = output_roots[root_name] / folder.relative_to(stage_root)
            if folder_identity not in folders:
                folders.add(folder_identity)
                folder_output = Path(str(folder) + '.meta')
                if publication:
                    publication.watch(Path(str(folder_identity) + '.meta'))
                folder_value = folder_meta(identities.read(folder_identity))
                write_meta(folder_output, folder_value)
                identities.remember(folder_identity, folder_value)
                if publication:
                    publication.add_lock(Path(str(folder_identity) + '.meta'))
                    publication.add(folder_output, Path(str(folder_identity) + '.meta'))
                manifest['outputs'].append({'path': str(folder_output), 'sha256': sha256(folder_output)})
            folder = folder.parent
    checkbox_defaults = manifest.get('hdCapabilities', {}).get('toggleImages', False)
    for uses in images.values():
        raw = uses[0][1]['Image']
        from .resource_slices import slice_requirements, apply_atlas_slices
        source = source_asset(client, raw)
        relative = Path(re.sub(r'^ui[/\\]image[/\\]', '', raw, flags=re.I).replace('\\', '/')).with_suffix('')
        if relative.anchor or '..' in relative.parts:
            raise ValueError(f'Image path escapes its output directory: {raw}')
        single = source.suffix.lower() in IMAGE_EXTENSIONS
        subdir = texture_subdir if single else atlas_asset_subdir
        dest = assets_root / subdir / relative
        existing = destinations[subdir] / relative if atlas_destination else None
        cache = cache_file(state_root, existing) if existing else None
        if single:
            record = prepare_image(source, dest, client, work_root or assets_root.parent,
                                   existing=existing, cache=cache, identities=identities, publication=publication,
                                   image_types=slice_requirements(uses, direct=True).get(0, ()))
            record['rawPath'] = raw
            manifest['images'][path_key(source)] = record
            manifest['inputs'].extend(record['inputs'])
            manifest['outputs'].extend(record['outputs'])
            manifest['warnings'].extend(record['warnings'])
            manifest['cacheSummary']['packedReused' if record['packingStatus'] == 'reused' else 'rebuilt'] += 1
            manifest['cacheSummary']['metadataRefreshed'] += int(record['metadataRefreshed'])
            prepare_folders(dest)
            continue
        base = atlas_root / relative
        cut_directory = assets_root.parent / atlas_asset_subdir / relative
        final_cuts = target_project / atlas_asset_subdir / relative
        if publication:
            publication.add_destination(final_cuts)
        source_details = source_fingerprint(source, cache) if source.is_file() else {}
        if source_details.get('sourceFrameTable'):
            table = Path(source_details['sourceFrameTable'])
            table_hash = source_details['sourceFrameTableHash']
            if table_hash is not None:
                manifest['inputs'].append({'path': str(table), 'sha256': table_hash})
            if publication and publication.watch(table) != table_hash:
                raise RuntimeError(f'UITex TXT changed during preparation: {table}')
        fingerprint = None
        if publication and source_details and publication.watch(source) != source_details['source']:
            raise RuntimeError(f'Atlas source changed during preparation: {source}')
        for path, digest in source_details.get('sourceTextures', {}).items():
            manifest['inputs'].append({'path': path, 'sha256': digest})
            if publication:
                if publication.watch(Path(path)) != digest:
                    raise RuntimeError(f'Atlas source texture changed during preparation: {path}')
        direct = False
        catalog = frame_catalog(source) if source.is_file() and not direct else None
        empty_frames = [f['index'] for f in catalog or [] if f['width'] == 0 or f['height'] == 0]
        groups = animation_groups(source) if source.is_file() and not direct else {}
        used_frames = set()
        for name, cfg, fact in uses:
            for frames in resource_frames(cfg, fact, groups, checkbox_defaults=checkbox_defaults).values():
                for frame in frames:
                    index = int(frame['frame_index'])
                    used_frames.add(index)
                    if index < 0 or index >= (len(catalog) if catalog is not None else 1):
                        manifest['unknowns'].append({'code': 'atlas_frame_out_of_range', 'node': name,
                                                    'image': raw, 'frame': index})
        record = {'rawPath': raw, 'groups': groups, 'target': str(dest), 'source': str(source),
                  'directImage': direct, 'emptyFrames': empty_frames,
                  'finalTarget': str(existing or dest), 'sourceDirectory': str(final_cuts),
                  'sourceTextures': source_details.get('sourceTextures', {})}
        if catalog is not None and len(empty_frames) == len(catalog):
            record['packingStatus'] = 'empty'
            manifest['images'][path_key(source)] = record
            manifest['inputs'].append({'path': str(source), 'sha256': source_details['source']})
            continue
        if existing and source_details:
            if fingerprint_options is None:
                fingerprint_options = packing_fingerprint(client)
            fingerprint = dict(fingerprint_options, **source_details)
        if empty_frames and not existing:
            # Unverified pre-existing bundles can still contain obsolete empty slots.
            base = assets_root.parent / 'uncached' / relative
        cut_baseline = {}
        if publication and final_cuts.is_dir():
            cut_baseline = {path.name: publication.watch(path) for path in final_cuts.glob('*.png')}
        if existing and publication:
            for suffix in SUFFIXES:
                publication.watch(asset_file(existing, suffix))
                publication.add_lock(asset_file(existing, suffix))
            publication.watch(cache)
        can_reuse = bool(existing and fingerprint and reusable(existing, cache, fingerprint))
        if existing:
            base = existing if can_reuse else assets_root.parent / 'uncached' / relative
        prepared_ktx = asset_file(base, '.ktx') if can_reuse else None
        prepared_entries = read_json(asset_file(base, '.json')) if asset_file(base, '.json').is_file() else None
        paths = [asset_file(base, suffix) for suffix in ('.png', '.png.meta', '.plist', '.plist.meta')]
        refresh_metadata = bool(can_reuse and not metadata_reusable(existing, cache))
        if can_reuse:
            if refresh_metadata:
                paths = prepare_cached_atlas(existing, work_root or assets_root.parent, raw.replace('\\', '/').casefold())
            manifest['inputs'].extend({'path': str(asset_file(existing, suffix)), 'sha256': sha256(asset_file(existing, suffix))}
                                     for suffix in SUFFIXES if asset_file(existing, suffix).is_file())
        official_names = ({e['name'] for e in prepared_entries if e.get('name') != 'animates'}
                          if prepared_entries and any('frame' in e for e in prepared_entries) else None)
        cuts = source_frames(cache, final_cuts, expected_names=official_names) if can_reuse else None
        cut_digests = read_json(cache).get('sourceFrames', {}) if cuts is not None else {}
        if source.is_file() and not all(path.is_file() for path in paths):
            from .core import ConversionOptions, prepare_atlases
            build_root = (work_root or assets_root.parent) / 'atlas-build'
            resource_report = {'warnings': [], 'errors': [], 'resources': []}
            options = ConversionOptions(source, assets_root/'Prefab', client, build_root, work_root=work_root).resolve()
            prepare_atlases(options, {'image': {'Image': raw}}, resource_report, naming_root=atlas_stage_root)
            manifest['warnings'].extend(resource_report.get('converterWarnings', []))
            generated = build_root / relative
            candidate = [asset_file(generated, suffix) for suffix in ('.png', '.png.meta', '.plist', '.plist.meta')]
            if all(path.is_file() for path in candidate):
                paths = candidate
                prepared_ktx = asset_file(generated, '.ktx')
                prepared_entries = read_json(asset_file(generated, '.json'))
                cuts = [Path(p) for entry in resource_report['resources'] for p in entry.get('sourceFrames', [])] or None
            else:
                manifest['unknowns'].extend(resource_report['warnings'])
        if not source.is_file() or not all(path.is_file() for path in paths):
            manifest['unknowns'].append({'code': 'atlas_source_or_target_missing', 'image': raw, 'sourceExists': source.is_file()})
            continue
        # Only the official converter owns UITex slicing, including cache repair.
        if cuts is None:
            converted = convert_atlas(source, client, work_root or assets_root.parent, catalog=catalog)
            cuts = converted['cuts']
            manifest['warnings'].extend(report_warnings(converted['log'], source))
        filesystem_path(cut_directory).mkdir(parents=True, exist_ok=True)
        staged_cuts = []
        for cut in cuts:
            target = cut_directory / cut.name
            staged = filesystem_path(target)
            if cut.resolve() != target.resolve():
                shutil.copy2(filesystem_path(cut), staged)
            staged_hash = sha256(staged)
            if cut.name in cut_digests and staged_hash != cut_digests[cut.name]:
                raise RuntimeError(f'Atlas source cut changed during preparation: {cut}')
            final = final_cuts / cut.name
            if publication:
                if publication.watch(final) != cut_baseline.get(cut.name):
                    raise RuntimeError(f'Atlas source cut changed during preparation: {final}')
                publication.add_lock(final)
                publication.add(staged, final)
            manifest['sourceFrames'].append({'path': str(target), 'target': str(final), 'sha256': staged_hash})
            manifest['outputs'].append({'path': str(target), 'sha256': staged_hash})
            staged_cuts.append(staged)
        plist = plistlib.loads(paths[2].read_bytes())
        meta = read_json(paths[3])
        from .frame_mapping import frame_mapping, text_dependency
        if source_details.get('sourceFrameTable') and text_dependency(source) != (Path(source_details['sourceFrameTable']), source_details['sourceFrameTableHash']):
            raise RuntimeError(f'UITex TXT changed during preparation: {source}')
        mapping = frame_mapping(plist['frames'], prepared_entries)
        if set(meta['subMetas']) != set(plist['frames']):
            raise ValueError(f'Atlas META and PLIST frame names differ: {source}')
        # Drop converter-generated aliases from older packages/cache entries.
        plist['frames'] = {key: value for key, value in plist['frames'].items() if mapping[key][1] is None}
        meta['subMetas'] = {key: value for key, value in meta['subMetas'].items() if mapping[key][1] is None}
        if prepared_entries:
            prepared_entries = [e for e in prepared_entries if e.get('name') == 'animates' or e['name'] in plist['frames']]
        available_frames = {mapping[key][0] for key in meta['subMetas']}
        for frame in sorted(used_frames - set(empty_frames) - available_frames):
            manifest['unknowns'].append({'code': 'atlas_frame_missing', 'image': raw, 'frame': frame})
        for key, sub in meta['subMetas'].items():
            packed_frame = plist['frames'].get(key)
            if packed_frame:
                x, y, w, h = parse_numbers(packed_frame['frame'], 4)
                ox, oy = parse_numbers(packed_frame['offset'], 2)
                sub.update(trimX=x, trimY=y, width=w, height=h, offsetX=ox, offsetY=oy)
        texture = read_json(paths[1])
        if existing:
            plist, texture, meta = preserve_atlas(existing, plist, texture, meta, identity_store=identities,
                                                 empty_frames=empty_frames, entries=prepared_entries)
        apply_atlas_slices(meta, mapping, slice_requirements(uses, groups, checkbox_defaults=checkbox_defaults))
        auxiliary = {kind: identities.read(asset_file(existing, '.' + kind)) for kind in ('json', 'ktx')} if existing else None
        outputs = publish_atlas(paths[0], plist, texture, meta, dest, client, prepared_ktx=prepared_ktx,
                                work_root=work_root, asset_metas=auxiliary,
                                existing_json=asset_file(existing, '.json') if existing else None,
                                prepared_entries=prepared_entries if prepared_entries and any(e.get('name') == 'animates' for e in prepared_entries) else None)
        if prepared_entries:
            animated = next((e['animates'] for e in prepared_entries if e.get('name') == 'animates'), None)
            if animated is not None:
                record['groups'] = {int(k): [{'frame_index': f['frame'], 'interval_ms': f['interval']} for f in frames]
                                    for k, frames in animated.items()}
        identity_base = existing or dest
        for suffix in ('.png', '.plist', '.json', '.ktx'):
            identities.remember(asset_file(identity_base, suffix), read_json(asset_file(dest, suffix + '.meta')))
        prepare_folders(dest)
        if existing:
            cache_stage = assets_root.parent / 'cache' / cache.name
            cache_record = atlas_cache_record(dest, fingerprint)
            cache_record['sourceFrames'] = {cut.name: sha256(cut) for cut in staged_cuts}
            if catalog is not None:
                cache_record['emptyFrames'] = empty_frames
            write_json(cache_stage, cache_record)
            if publication:
                publication.add(cache_stage, cache)
        manifest['outputs'].extend({'path': str(path), 'sha256': sha256(path)} for path in outputs)
        manifest['inputs'].extend({'path': str(path), 'sha256': sha256(path)} for path in paths)
        manifest['images'][path_key(source)] = dict(record, packingStatus='reused' if can_reuse else 'rebuilt')
        if game_publication:
            game_publication.register_atlas(existing, asset_file(dest, '.json'))
        manifest['cacheSummary']['packedReused' if can_reuse else 'rebuilt'] += 1
        if refresh_metadata:
            manifest['cacheSummary']['metadataRefreshed'] += 1
        manifest['inputs'].append({'path': str(source), 'sha256': source_details['source']})
    if images:
        identities.stage(work_root or assets_root.parent, publication)
    if game_publication:
        game_publication.stage_index()
        manifest['gameIndex'] = {'target': str(game_publication.index_output), 'status': 'prepared',
                                 'atlases': sum(not r['directImage'] and r['packingStatus'] != 'empty' for r in manifest['images'].values())}
    # Preserve per-scheme styles for explicit runtime font-state bindings.
    from .toolkit import read_ini
    from .core import _load_colors
    elem=client/'ui/Scheme/Elem'
    colors=_load_colors(elem/'Color.txt')
    from .hd_fonts import used_scheme_ids, prepare_schemes
    used_schemes=set()
    for audit in audits:
        used_schemes.update(used_scheme_ids(audit['sections']))
    manifest['fontStyles']={}
    for key in sorted(used_schemes):
        scheme=schemes.get(key,{})
        definition=definitions.get(scheme.get('FontID','0'),{})
        raw_font=definition.get('File')
        source=source_asset(client,raw_font) if raw_font else None
        mapping=manifest['fonts'].get(path_key(source)) if source else None
        if mapping is None:
            mapping=font_resolver.resolve(source, client) if source else font_resolver.fallback()
            if source is None:
                manifest['warnings'].append({'code': 'font_fallback_to_fzht', 'fontScheme': key,
                    'reason': 'source_font_mapping_missing', 'fallback': mapping['path'], 'uuid': mapping['uuid']})
        manifest['fontStyles'][key]={'fontUuid':mapping['uuid'] if mapping else None,
            'fontPath':str(source) if source else None,
            'fontScale':max(0,float(scheme.get('FontScale','1'))),
            'fontSize':max(1,round(float(definition.get('Size','20'))*max(0,float(scheme.get('FontScale','1'))))),
            'color':list(colors.get(scheme.get('Color','white').lower(),(240,240,240))),
            'stroke':int(scheme.get('BorderSize','0')),'strokeColor':list(colors.get(scheme.get('BorderColor','black').lower(),(0,0,0))),
            'shadow':int(scheme.get('ProjectionSize','0')),'shadowColor':list(colors.get(scheme.get('ProjectionColor','black').lower(),(0,0,0)))}
    if hd and used_schemes:
        prepare_schemes(hd, manifest, client, used_schemes)
    if hd and manifest['hdCapabilities']['localization']:
        from .hd_localization import prepare_localization
        prepare_localization(hd, manifest, client, [audit['sections'] for audit in audits])
    if hd:
        from .hd_toggle_images import prepare_transparent_page_frame
        prepare_transparent_page_frame(hd, manifest, [audit['sections'] for audit in audits])
    return manifest
