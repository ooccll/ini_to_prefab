"""Standalone Creator PNG assets: no atlas, PLIST, JSON or KTX companions."""
from __future__ import annotations

import shutil
from pathlib import Path

from .atlas import asset_file, png_size
from .creator_atlas import merge_metas, write_meta
from .official_resources import run_converter, tool_fingerprint, report_warnings
from .toolkit import sha256, read_json, write_json
from .icon_single_image import is_single_icon, crop_icon, previous_icon_meta, remove_icon_companions, OBSOLETE_SUFFIXES

SUFFIXES = ('.png', '.png.meta')
IMAGE_EXTENSIONS = {'.tga', '.png', '.jpg', '.jpeg', '.bmp'}


def fingerprint(source: Path, client: Path) -> dict:
    if is_single_icon(source):
        import PIL
        from .resource_identity import source_fingerprint
        return {'kind': 'icon-single-image', 'version': 1, **source_fingerprint(source),
                'converter': {'backend': 'UITex-frame-0', 'Pillow': PIL.__version__}}
    result = {'kind': 'single-image', 'version': 1, 'source': sha256(source)}
    if source.suffix.lower() == '.tga':
        cfg = source.with_suffix('.cfg')
        companion = source.with_suffix('.uitex')
        result.update(converter=tool_fingerprint(client, False), cfgPath=str(cfg),
                      cfg=sha256(cfg) if cfg.is_file() else None,
                      atlasCompanion=sha256(companion) if companion.is_file() else None)
    else:
        import PIL
        result['converter'] = {'backend': 'copy' if source.suffix.lower() == '.png' else 'Pillow', 'version': PIL.__version__}
    return result


def image_meta(base: Path, width: int, height: int, old: dict) -> dict:
    name = base.name
    raw = {'frame': '{{0,0},{%d,%d}}' % (width, height), 'sourceSize': '{%d,%d}' % (width, height),
           'offset': '{0,0}', 'rotated': False}
    packed = {'frames': {name: raw}, 'metadata': {'size': '{%d,%d}' % (width, height)}}
    texture, atlas = merge_metas(packed, width, height, old, old)
    texture['type'] = 'sprite'
    sub = atlas['subMetas'][name]
    sub.pop('spriteType', None)  # Texture importer omits the atlas-only default.
    sub.update(trimType='custom')
    texture['subMetas'] = {name: sub}
    return texture


def validate(base: Path) -> dict:
    width, height = png_size(asset_file(base, '.png'))
    meta = read_json(asset_file(base, '.png.meta'))
    frame = meta['subMetas'][base.name]
    if (meta.get('type') != 'sprite' or (meta.get('width'), meta.get('height')) != (width, height) or
            any(not isinstance(value, str) or not value for value in (meta.get('uuid'), frame.get('uuid'))) or
            frame.get('rawTextureUuid') != meta['uuid'] or
            any(frame.get(key) != value for key, value in
                dict(width=width, height=height, rawWidth=width, rawHeight=height,
                     trimX=0, trimY=0, offsetX=0, offsetY=0, rotated=False).items())):
        raise ValueError(f'单图 SpriteFrame 元数据无效: {base}')
    return meta


def prepare(source: Path, dest: Path, client: Path, work: Path, *, existing: Path | None = None,
            cache: Path | None = None, identities=None, publication=None, image_types=(), remove_obsolete=True) -> dict:
    fp = fingerprint(source, client)
    icon = is_single_icon(source)
    watched = [source]
    if icon:
        watched += [Path(path) for path in fp['sourceTextures']] + [Path(fp['sourceFrameTable'])]
        expected = [fp['source'], *fp['sourceTextures'].values(), fp['sourceFrameTableHash']]
    elif source.suffix.lower() == '.tga':
        watched += [source.with_suffix('.cfg'), source.with_suffix('.uitex')]
        expected = [fp['source'], fp['cfg'], fp['atlasCompanion']]
    else:
        expected = [fp['source']]
    if publication:
        for path, digest in zip(watched, expected):
            if publication.watch(path) != digest:
                raise RuntimeError(f'单图输入准备期间发生变化: {path}')
        if existing:
            for suffix in (*SUFFIXES, *OBSOLETE_SUFFIXES) if icon else SUFFIXES:
                publication.watch(asset_file(existing, suffix))
                publication.add_lock(asset_file(existing, suffix))
        if cache:
            publication.watch(cache)
    old_cache = {}
    if cache and cache.is_file():
        try:
            old_cache = read_json(cache)
            if not isinstance(old_cache, dict): old_cache = {}
        except (ValueError, OSError):
            pass
    reused = bool(existing and old_cache.get('fingerprint') == fp and asset_file(existing, '.png').is_file()
                  and old_cache.get('png') == sha256(asset_file(existing, '.png')))
    warnings = old_cache.get('warnings', []) if reused else []
    if reused:
        png = asset_file(existing, '.png')
    elif icon:
        from .workspace import scratch_directory
        png = scratch_directory(work, 'icon_') / (source.stem + '.png')
        if not crop_icon(source, png, publication=publication):
            return {'kind': 'single-image', 'directImage': True, 'source': str(source),
                    'target': str(dest), 'finalTarget': str(existing or dest), 'groups': {},
                    'sourceFrameCount': 1, 'emptyFrames': [0], 'packingStatus': 'empty',
                    'metadataRefreshed': False, 'inputs': [{'path': str(p), 'sha256': value}
                        for p, value in zip(watched, expected) if value is not None],
                    'outputs': [], 'warnings': []}
    elif source.suffix.lower() == '.tga':
        converted, log = run_converter(source, client, work, atlas=False)
        png = asset_file(converted, '.png')
        warnings = report_warnings(log, source)
    else:
        from .workspace import scratch_directory
        png = scratch_directory(work, 'single_') / (source.stem + '.png')
        if source.suffix.lower() == '.png':
            shutil.copy2(source, png)
        else:
            from PIL import Image
            with Image.open(source) as image:
                image.convert('RGBA').save(png)
    width, height = png_size(png)
    for path, digest in zip(watched, expected):
        if (sha256(path) if path.is_file() else None) != digest:
            raise RuntimeError(f'Single-image source changed during conversion: {path}')
    identity_base = existing or dest
    old = previous_icon_meta(identity_base, identities=identities) if icon else identities.read(asset_file(identity_base, '.png')) if identities else {}
    if not icon and not identities and existing and asset_file(existing, '.png.meta').is_file():
        old = read_json(asset_file(existing, '.png.meta'))
    meta = image_meta(dest, width, height, old)
    from .resource_slices import apply_frame_slices
    apply_frame_slices(meta['subMetas'][dest.name], image_types)
    dest.parent.mkdir(parents=True, exist_ok=True)
    for suffix in SUFFIXES:
        if asset_file(dest, suffix).exists(): raise FileExistsError(asset_file(dest, suffix))
    shutil.copy2(png, asset_file(dest, '.png'))
    write_meta(asset_file(dest, '.png.meta'), meta)
    validate(dest)
    if icon and existing and publication and remove_obsolete:
        remove_icon_companions(publication, existing)
    if identities:
        identities.remember(asset_file(identity_base, '.png'), meta)
    if cache:
        staged = work / 'cache' / cache.name
        write_json(staged, {'fingerprint': fp, 'png': sha256(asset_file(dest, '.png')),
                           'meta': sha256(asset_file(dest, '.png.meta')), 'warnings': warnings})
        if publication: publication.add(staged, cache)
    return {'kind': 'single-image', 'directImage': True, 'groups': {}, 'emptyFrames': [],
            **({'sourceFrameCount': 1} if icon else {}),
            'target': str(dest), 'finalTarget': str(identity_base), 'source': str(source),
            'packingStatus': 'reused' if reused else 'rebuilt', 'width': width, 'height': height,
            'warnings': warnings, 'inputs': [{'path': str(p), 'sha256': digest} for p, digest in zip(watched, expected) if digest is not None],
            'outputs': [{'path': str(asset_file(dest, s)), 'sha256': sha256(asset_file(dest, s))} for s in SUFFIXES],
            'metadataRefreshed': reused and old_cache.get('meta') != sha256(asset_file(dest, '.png.meta'))}


def resolve(base: Path, image_type: int) -> dict:
    meta = validate(base)
    sub = meta['subMetas'][base.name]
    result = {'uuid': sub['uuid'], 'atlas_uuid': None, 'texture_uuid': meta['uuid'],
              'path': str(asset_file(base, '.png')), 'width': sub['rawWidth'], 'height': sub['rawHeight'],
              'borders': [sub.get('border' + side, 0) for side in ('Left', 'Right', 'Top', 'Bottom')]}
    return result
