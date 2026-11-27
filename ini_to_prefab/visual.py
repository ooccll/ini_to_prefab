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
from .icon_single_image import installed_icon_base, is_icon_uitex, is_single_icon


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


def icon_reference(cfg: dict, fact: dict) -> tuple[str | None, int, int] | None:
    if cfg.get('._WndType') == 'WndButton':
        return None
    raw = cfg.get('Image', '')
    alias = raw.casefold() == 'fromiconid'
    if not alias and (raw or cfg.get('._WndType') != 'Box'):
        return None
    try:
        icon_id = int(cfg.get('Frame' if alias else 'IconID', '0'))
    except (ValueError, TypeError):
        icon_id = 0
    resource = fact.get('resource', {})
    path = resource.get('resolvedPath') if resource.get('kind') == 'icon' else None
    frame = resource.get('selectedFrame')
    if frame is None:
        frame = resource.get('frame')
    return path, int(frame) if frame is not None else -1, icon_id


def animation_groups(path: Path, *, merge_tga=None) -> dict[int,list[dict]]:
    p=subprocess.run([str(merge_tga or tool('MergeTgaCli')),'--json','list-animations',str(path)],capture_output=True,timeout=30)
    d=json.loads(p.stdout.decode('utf-8'))
    if p.returncode or d.get('status')!='ok':raise RuntimeError(f'cannot read UITex groups: {path}')
    return {int(g['original_index']):g['frames'] for g in d['animations']}


def control_animation_group(cfg, key, groups):
    # KGUI defaults omitted or blank control state groups to group zero.
    raw = cfg.get(key)
    try:
        group = int(raw or '0')
    except (TypeError, ValueError):
        group = None
    frames = groups.get(group, []) if group is not None and group >= 0 else []
    return {'source': raw, 'group': group, 'frames': frames}


def slice_borders(width: int,height: int,image_type: int) -> tuple[int,int,int,int]:
    # Same integer rule as source ini_render resize_with_slice, not a heuristic quarter-border.
    horizontal=image_type in {10,11,17,18}
    vertical=image_type in {10,12,17,19}
    x=min(max(width//3,1),width//2) if horizontal else 0
    y=min(max(height//3,1),height//2) if vertical else 0
    return x,x,y,y


def resource_frames(cfg: dict, fact: dict, groups: dict[int,list[dict]], *, checkbox_defaults=False) -> dict:
    resource=fact.get('resource',{})
    kind = cfg.get('._WndType')
    def group(key, default=None):
        raw=cfg.get(key) or default
        if raw is None or raw=='':return None
        try:
            frames=groups.get(int(raw))
        except (ValueError, TypeError):
            return []
        return copy.deepcopy(frames) if frames else []
    states={}
    if kind == 'Animate':
        # The probe's selectedFrame is only the current image, not the animation.
        raw = cfg.get('Group', '0')
        if int(raw) >= 0:
            frames = groups.get(int(raw), [])
            if frames: return {'normal': copy.deepcopy(frames)}
    for state,key in [('normal','NormalGroup'),('hover','MouseOverGroup'),('pressed','MouseDownGroup'),('disabled','DisableGroup')]:
        default = '0' if kind == 'WndButton' and state in {'normal', 'hover'} and 0 in groups else None
        frames=group(key, default)
        if frames is not None:states[state]=frames
    if kind == 'WndButton':
        # The legacy button reads state groups. The probe can fall back to the unused Frame field.
        return states
    if kind == 'WndCheckBox':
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
            elif kind == 'Image':
                mode = str(resource.get('imageType', cfg.get('ImageType', ''))).strip()
                if mode.isdecimal() and int(mode) in BACKGROUND_BLUR_TYPES:
                    selected = 0  # KItemImage's default must also receive its slice borders.
        if selected is not None and selected>=0:states['normal']=[{'frame_index':selected,'interval_ms':0}]
    return states


def _missing_source(manifest, publication, source, uses, direct, details):
    reason = details['missingReason']
    textures = details.get('sourceTextures', {})
    expected = {str(source): details['source'], **textures}
    for path, digest in expected.items():
        if publication and publication.watch(Path(path)) != digest:
            raise RuntimeError(f'Image source changed during preparation: {path}')
        manifest['inputs'].append({'path': str(path), 'sha256': digest} if digest is not None
                                  else {'path': str(path), 'absent': True})
    manifest['images'][path_key(source)] = {
        'rawPath': uses[0][1]['Image'], 'source': str(source), 'directImage': direct,
        'groups': {}, 'emptyFrames': [], 'packingStatus': 'missing',
        'missingSource': True, 'missingReason': reason,
    }
    for name, cfg, fact in uses:
        warning = {'code': 'missing_image_reference', 'node': name, 'image': cfg['Image'], 'reason': reason}
        resource = fact.get('resource', {})
        if not direct and cfg.get('._WndType') != 'WndButton':
            frame = resource.get('selectedFrame')
            if frame is None and cfg.get('Frame'):
                frame = int(cfg['Frame'])
            if frame is not None and frame != -1:
                warning['frame'] = frame
        if textures:
            warning['texture'] = next(iter(textures))
        manifest['warnings'].append(warning)


def _referenced_atlas_frames(uses, groups, catalog, warnings, *, checkbox_defaults):
    used_frames, missing_frames = set(), set()
    for name, cfg, fact in uses:
        states = resource_frames(cfg, fact, groups, checkbox_defaults=checkbox_defaults)
        by_frame = {}
        for state, frames in states.items():
            for frame in frames:
                by_frame.setdefault(int(frame['frame_index']), set()).add(state)
        if cfg.get('._WndType') == 'Image' and 'normal' not in states and cfg.get('Frame'):
            declared = int(cfg['Frame'])
            if declared < -1:
                by_frame[declared] = {'normal'}
        for index, state_names in by_frame.items():
            if 0 <= index < len(catalog):
                used_frames.add(index)
                continue
            missing_frames.add(index)
            warning = {'code': 'missing_image_reference', 'node': name, 'image': cfg['Image'],
                       'frame': index, 'reason': 'frame_out_of_range'}
            if len(state_names) == 1:
                warning['state'] = next(iter(state_names))
            else:
                warning['states'] = sorted(state_names)
            warnings.append(warning)
    return used_frames, sorted(missing_frames)


def _stage_target_image(manifest, source, uses, existing, dest, direct, files, publication,
                        *, checkbox_defaults):
    from .atlas import check_texture_links, frame_catalog
    from .frame_mapping import frame_mapping
    from .resource_slices import apply_frame_slices, slice_requirements
    from .single_image import validate as validate_single

    raw = uses[0][1]['Image']
    record = {'rawPath': raw, 'source': str(source), 'target': str(dest), 'finalTarget': str(existing),
              'directImage': direct, 'packingStatus': 'reused', 'groups': {}, 'emptyFrames': []}
    dest.parent.mkdir(parents=True, exist_ok=True)
    for suffix, (path, digest) in files.items():
        staged = asset_file(dest, suffix)
        if not staged.is_file():
            shutil.copy2(path, staged)
        if sha256(staged) != digest:
            raise RuntimeError(f'复用资源在准备期间发生变化：{path}')
        manifest['inputs'].append({'path': str(path), 'sha256': digest})
        manifest['outputs'].append({'path': str(staged), 'sha256': digest})
        manifest['reusedFiles'][str(path)] = str(staged)

    if direct:
        meta = validate_single(dest)
        frames = {0: meta['subMetas'][dest.name]}
    else:
        meta = check_texture_links(dest)
        entries = read_json(asset_file(dest, '.json'))
        mapping = frame_mapping(meta['subMetas'], entries)
        frames = {index: meta['subMetas'][name] for name, (index, alias) in mapping.items() if alias is None}
        animations = next((entry['animates'] for entry in entries if entry.get('name') == 'animates'), {})
        groups = {int(key): [{'frame_index': frame['frame'], 'interval_ms': frame['interval']} for frame in group]
                  for key, group in animations.items()}
        digest = publication.watch(source) if publication else sha256(source) if source.is_file() else None
        if digest is not None:
            manifest['inputs'].append({'path': str(source), 'sha256': digest})
            try:
                catalog = frame_catalog(source)
                groups = animation_groups(source)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                manifest['warnings'].append({'code': 'source_atlas_metadata_unavailable', 'image': raw,
                                             'reason': str(exc)})
            else:
                record['sourceFrameCount'] = len(catalog)
                record['emptyFrames'] = [f['index'] for f in catalog
                                         if (not f['width'] or not f['height']) and f['index'] not in frames]
        record.update(groups=groups, availableFrames=sorted(frames))
        for extra_meta in (read_json(asset_file(dest, '.png.meta')), read_json(asset_file(dest, '.json.meta'))):
            if not isinstance(extra_meta.get('uuid'), str) or not extra_meta['uuid']:
                raise ValueError(f'已有图集资源 UUID 无效：{existing}')
    if any(not isinstance(value.get('uuid'), str) or not value['uuid'] for value in (meta, *frames.values())):
        raise ValueError(f'已有图集资源 UUID 无效：{existing}')
    borders = ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')
    for index, image_types in slice_requirements(uses, record['groups'], direct=direct,
                                                 checkbox_defaults=checkbox_defaults).items():
        if index not in frames:
            continue
        current = frames[index]
        expected = dict(current)
        apply_frame_slices(expected, image_types)
        if any(expected.get(key, 0) and not current.get(key, 0) for key in borders):
            manifest['warnings'].append({'code': 'target_slice_borders_missing', 'image': raw, 'frame': index})
    manifest['images'][path_key(source)] = record
    manifest['cacheSummary']['packedReused'] += 1


def prepare_visual_assets(audits: list[dict], client: Path, atlas_root: Path, assets_root: Path,
                          imported_font_root: Path | None=None, *, work_root: Path | None=None,
                          atlas_destination: Path | None=None, state_root: Path | None=None, publication=None,
                          atlas_asset_subdir: str | Path | None=None, project_root: Path | None=None,
                          reuse_target_assets: bool=False) -> dict:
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
              'cacheSummary':{'packedReused':0,'metadataRefreshed':0,'rebuilt':0}, 'reusedFiles': {}}
    hd = load_hd_project(authoring_project, manifest, publication)
    font_paths=set();images={}
    from .toolkit import read_ini
    elem=client/'ui/Scheme/Elem'
    schemes=read_ini(elem/'Font.ini');definitions=read_ini(elem/'fontlist.ini')
    from .resource_identity import (inspect_image_source, cache_file, packing_fingerprint, reusable, preserve_atlas,
                                    atlas_cache_record, prepare_cached_atlas, metadata_reusable, source_frames)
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
            if (icon := icon_reference(cfg, fact)) is not None:
                resolved_path, frame, icon_id = icon
                raw = None
                if resolved_path:
                    resolved = Path(resolved_path).resolve()
                    if not resolved.is_relative_to(client.resolve()):
                        raise ValueError('resolved icon is outside source client')
                    raw = resolved.relative_to(client.resolve()).as_posix()
                    effective = dict(cfg, Image=raw, Frame=str(frame))
                elif icon_id > 0:
                    manifest['warnings'].append({'code': 'missing_image_reference', 'node': name,
                        'image': cfg.get('Image') or 'IconID', 'reason': 'icon_unresolved', 'iconId': icon_id})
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
    from .single_image import IMAGE_EXTENSIONS, SUFFIXES as SINGLE_SUFFIXES, prepare as prepare_image
    from .publication import digest as file_digest
    from .official_resources import convert_atlas, report_warnings
    from .resource_slices import slice_requirements, apply_atlas_slices
    state_root = state_root or PROJECT_ROOT / 'state/atlases'
    target_project = project_root or client.parent / 'tools/CocosCreator/project'
    destinations = resource_directories(atlas_asset_subdir, atlas_destination or atlas_stage_root)
    observe = publication.watch if publication else file_digest
    output_roots = {}
    for subdir, destination in destinations.items():
        root = destination.resolve()
        for _ in subdir.parts[1:]:
            root = root.parent
        output_roots[subdir.parts[0]] = root
    sources = []
    has_atlas_source = False
    checkbox_defaults = manifest.get('hdCapabilities', {}).get('toggleImages', False)
    for uses in images.values():
        raw = uses[0][1]['Image']
        source = source_asset(client, raw)
        relative = Path(re.sub(r'^ui[/\\]image[/\\]', '', raw, flags=re.I).replace('\\', '/')).with_suffix('')
        if relative.anchor or '..' in relative.parts:
            raise ValueError(f'Image path escapes its output directory: {raw}')
        direct = source.suffix.lower() in IMAGE_EXTENSIONS
        icon = is_icon_uitex(source)
        single = direct or is_single_icon(source)
        subdir = texture_subdir if single else atlas_asset_subdir
        existing = destinations[subdir] / relative if atlas_destination else None
        installed = None
        if icon and atlas_destination:
            installed = installed_icon_base(destinations[atlas_asset_subdir] / relative,
                                            destinations[texture_subdir] / relative,
                                            present=lambda path: observe(path) is not None)
        if existing and (reuse_target_assets or installed is not None and installed != existing):
            if installed is not None:
                existing = installed
                single = existing == destinations[texture_subdir] / relative
                subdir = texture_subdir if single else atlas_asset_subdir
            expected_suffixes = SINGLE_SUFFIXES if direct else SUFFIXES
            files = {}
            for suffix in expected_suffixes:
                path = asset_file(existing, suffix)
                digest = observe(path)
                if digest is not None:
                    files[suffix] = (path, digest)
            if files:
                if icon and texture_subdir == atlas_asset_subdir:
                    single = files.keys() <= set(SINGLE_SUFFIXES)
                if single and files.keys() - set(SINGLE_SUFFIXES):
                    raise ValueError(f'独立图片目录内存在同名图集文件：{existing}')
                required = SINGLE_SUFFIXES if single else SUFFIXES
                missing = [suffix for suffix in required if suffix not in files]
                if missing:
                    names = ', '.join(asset_file(existing, suffix).name for suffix in missing)
                    raise ValueError(f'已有资源文件不齐全：{existing}，缺少 {names}')
                _stage_target_image(manifest, source, uses, existing, assets_root / subdir / relative,
                                    single, files, publication, checkbox_defaults=checkbox_defaults)
                continue
        cache = cache_file(state_root, existing) if existing and not reuse_target_assets else None
        source_details = inspect_image_source(source, cache)
        if source_details.get('missingReason'):
            _missing_source(manifest, publication, source, uses, single, source_details)
            continue
        sources.append((uses, source, relative, subdir, single, existing, cache, source_details))
        if source.suffix.casefold() == '.uitex' and not single:
            has_atlas_source = True

    game_publication = None
    if publication and project_root is not None and has_atlas_source:
        from .atlas_publication import AtlasPublication
        game_atlas_root = output_roots[atlas_asset_subdir.parts[0]] if texture_subdir != atlas_asset_subdir else None
        game_publication = AtlasPublication(client, target_project, work_root or assets_root.parent,
                                            publication, game_atlas_root=game_atlas_root)
    identities = IdentityStore(state_root.parent, target_project) if sources else None
    if publication and identities:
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
                final_meta = Path(str(folder_identity) + '.meta')
                if not (reuse_target_assets and final_meta.is_file()):
                    folder_value = folder_meta(identities.read(folder_identity))
                    write_meta(folder_output, folder_value)
                    identities.remember(folder_identity, folder_value)
                    if publication:
                        publication.add_lock(final_meta)
                        publication.add(folder_output, final_meta)
                    manifest['outputs'].append({'path': str(folder_output), 'sha256': sha256(folder_output)})
            folder = folder.parent
    for uses, source, relative, subdir, single, existing, cache, source_details in sources:
        raw = uses[0][1]['Image']
        dest = assets_root / subdir / relative
        if single:
            record = prepare_image(source, dest, client, work_root or assets_root.parent,
                                   existing=existing, cache=cache, identities=identities, publication=publication,
                                   image_types=slice_requirements(uses, direct=True).get(0, ()),
                                   remove_obsolete=not reuse_target_assets)
            record['rawPath'] = raw
            manifest['images'][path_key(source)] = record
            manifest['inputs'].extend(record['inputs'])
            manifest['outputs'].extend(record['outputs'])
            manifest['warnings'].extend(record['warnings'])
            if record['packingStatus'] == 'empty':
                continue
            manifest['cacheSummary']['packedReused' if record['packingStatus'] == 'reused' else 'rebuilt'] += 1
            manifest['cacheSummary']['metadataRefreshed'] += int(record['metadataRefreshed'])
            prepare_folders(dest)
            continue
        base = atlas_root / relative
        cut_directory = assets_root.parent / atlas_asset_subdir / relative
        final_cuts = target_project / atlas_asset_subdir / relative
        if publication:
            publication.add_destination(final_cuts)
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
        catalog = frame_catalog(source)
        empty_frames = [f['index'] for f in catalog if f['width'] == 0 or f['height'] == 0]
        groups = animation_groups(source)
        used_frames, missing_frames = _referenced_atlas_frames(uses, groups, catalog, manifest['warnings'],
                                                               checkbox_defaults=checkbox_defaults)
        # Use the source groups for Prefab binding. The official JSON drops out-of-range
        # entries, which must remain as null frames with their original timing in Prefab clips.
        record = {'rawPath': raw, 'groups': groups, 'target': str(dest), 'source': str(source),
                  'directImage': False, 'emptyFrames': empty_frames, 'missingFrames': missing_frames,
                  'sourceFrameCount': len(catalog),
                  'finalTarget': str(existing or dest), 'sourceDirectory': str(final_cuts),
                  'sourceTextures': source_details.get('sourceTextures', {})}
        if len(empty_frames) == len(catalog):
            record['packingStatus'] = 'empty'
            manifest['images'][path_key(source)] = record
            manifest['inputs'].append({'path': str(source), 'sha256': source_details['source']})
            continue
        if cache and source_details:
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
            if cache:
                publication.watch(cache)
        can_reuse = bool(cache and fingerprint and reusable(existing, cache, fingerprint))
        if existing:
            base = existing if can_reuse else assets_root.parent / 'uncached' / relative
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
        if not all(path.is_file() for path in paths):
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
                prepared_entries = read_json(asset_file(generated, '.json'))
                cuts = [Path(p) for entry in resource_report['resources'] for p in entry.get('sourceFrames', [])] or None
            else:
                manifest['unknowns'].extend(resource_report['warnings'])
        if not all(path.is_file() for path in paths):
            manifest['unknowns'].append({'code': 'atlas_source_or_target_missing', 'image': raw, 'sourceExists': True})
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
                if not (reuse_target_assets and cut_baseline.get(cut.name) is not None):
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
        auxiliary = {'json': identities.read(asset_file(existing, '.json'))} if existing else None
        outputs = publish_atlas(paths[0], plist, texture, meta, dest, client,
                                work_root=work_root, asset_metas=auxiliary,
                                existing_json=asset_file(existing, '.json') if existing else None,
                                prepared_entries=prepared_entries if prepared_entries and any(e.get('name') == 'animates' for e in prepared_entries) else None)
        identity_base = existing or dest
        for suffix in ('.png', '.plist', '.json'):
            identities.remember(asset_file(identity_base, suffix), read_json(asset_file(dest, suffix + '.meta')))
        prepare_folders(dest)
        if cache:
            cache_stage = assets_root.parent / 'cache' / cache.name
            cache_record = atlas_cache_record(dest, fingerprint)
            cache_record['sourceFrames'] = {cut.name: sha256(cut) for cut in staged_cuts}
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
    if identities:
        identities.stage(work_root or assets_root.parent, publication)
    if game_publication and game_publication.atlases:
        game_publication.stage_index()
        manifest['gameIndex'] = {'target': str(game_publication.index_output), 'status': 'prepared',
                                 'atlases': len(game_publication.atlases)}
    # Preserve per-scheme styles for explicit runtime font-state bindings.
    from .toolkit import read_ini
    from .core import _load_colors
    elem=client/'ui/Scheme/Elem'
    colors=_load_colors(elem/'Color.txt')
    from .hd_fonts import used_scheme_ids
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
    if hd:
        hd.prepare_bindings(client, [audit['sections'] for audit in audits], used_schemes)
    return manifest
