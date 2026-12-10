"""Create native SpriteFrame timelines from the original UITex group."""
from collections import Counter
from contextlib import ExitStack, contextmanager
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re
import uuid

from .toolkit import read_json, sha256


def _valid_filename(name):
    if not name or name.endswith((' ', '.')) or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return False
    if hasattr(ntpath, 'isreserved'):
        return not ntpath.isreserved(name)
    return not PureWindowsPath(name).is_reserved()


def generated_clip_uuid(asset):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'ini-to-prefab/' + asset.as_posix().casefold()))


def _checked_uuid(value):
    if not isinstance(value, str):
        raise ValueError('Invalid Creator UUID')
    uuid.UUID(value)
    return value


def _sequence(builder, name, cfg):
    from .core import _int
    from .visual import control_animation_group, image_key

    image = cfg.get('Image', '')
    record = builder.image_records.get(image_key(image), {})
    if record.get('packingStatus') == 'reused' and 'sourceFrameCount' not in record:
        raise ValueError('缺少原始 UITex 动画组数据')
    groups, reason = builder._control_image_groups(image) if image else ({}, None)
    group = control_animation_group(cfg, 'Group', groups)['frames']
    if not group:
        raise ValueError(reason or '源动画组缺失或为空')
    loops = _int(cfg.get('LoopCount'), -1)
    reverse = _int(cfg.get('Reverse')) != 0
    # KItemAnimate starts at group index zero even in reverse. Crossing zero
    # backwards completes the first (partial) iteration of a finite animation.
    first_count = 1 if reverse else len(group)
    count = len(group) if loops == -1 else first_count + (loops - 1) * len(group)
    if count <= 0 or (loops > 1 and count > 10000):
        raise ValueError('循环次数无效或有限循环展开超过 10000 帧')
    mode = (builder.visual_facts or {}).get('nodes', {}).get(name, {}).get('resource', {})
    image_type = _int(mode.get('imageType', cfg.get('AnimateType')))
    sequence = []
    for i in range(count):
        frame = group[(-i if reverse else i) % len(group)]
        interval = frame['interval_ms']
        if type(interval) is not int or interval <= 0:
            raise ValueError(f"源帧 {frame['frame_index']} 没有正的毫秒间隔")
        data = builder._resolve_frame(name, image, frame['frame_index'], image_type)
        if not data or not data.get('uuid') or data.get('embeddedFrame'):
            raise ValueError(f"源帧 {frame['frame_index']} 缺少可导出的 SpriteFrame")
        sequence.append((_checked_uuid(data['uuid']), interval))
    return sequence, loops == -1


def plan_missing_clips(builder, prefab, lookup_warnings):
    assets = next((p for p in prefab.parents if p.name.casefold() == 'assets'), None)
    names = Counter(n.casefold() for n, cfg in builder.sections.items() if cfg.get('._WndType') == 'Animate')
    clips = {}
    for warning in lookup_warnings:
        name = warning['node']
        if assets is None or warning['reason'] != 'not_found':
            builder.report['warnings'].append(warning)
            continue
        try:
            if not _valid_filename(name) or names[name.casefold()] != 1:
                raise ValueError('节点名无法对应唯一的动画文件名')
            sequence, loop = _sequence(builder, name, builder.sections[name])
            folders = prefab.relative_to(assets).parts[1:-1]
            asset = Path('Animation', *folders, prefab.stem, name + '.anim')
            path = assets / asset
            if path.exists():
                raise ValueError('动画输出路径已被占用')
            meta = path.with_suffix('.anim.meta')
            identifier = generated_clip_uuid(asset)
            meta_hash = None
            if meta.exists():
                meta_hash = sha256(meta)
                old = read_json(meta)
                if not isinstance(old, dict) or old.get('importer') != 'animation-clip':
                    raise ValueError('已有 META 不是动画资源')
                identifier = _checked_uuid(old['uuid'])
            builder.report.setdefault('resourceInputs', {}).update({str(path): None, str(meta): meta_hash})
            clips[name] = dict(asset=asset.as_posix(), uuid=identifier, sequence=sequence,
                               loop=loop, metaHash=meta_hash)
        except (ValueError, TypeError, KeyError, OSError) as exc:
            builder.report['warnings'].append(dict(warning, detail=str(exc)))
    return clips


def _clip_data(name, spec):
    keys, elapsed = [], 0
    for identifier, interval in spec['sequence']:
        if type(interval) is not int or interval <= 0:
            raise ValueError('Invalid animation frame interval')
        keys.append({'frame': elapsed / 1000, 'value': {'__uuid__': _checked_uuid(identifier)}})
        elapsed += interval
    if not keys or type(spec['loop']) is not bool:
        raise ValueError('Invalid animation sequence')
    # Creator samples the end of the clip at an exact loop boundary.
    keys.append({'frame': elapsed / 1000, 'value': keys[0 if spec['loop'] else -1]['value']})
    return {'__type__': 'cc.AnimationClip', '_name': name, '_duration': elapsed / 1000,
            'sample': 1000, 'speed': 1, 'wrapMode': 2 if spec['loop'] else 1,
            'curveData': {'comps': {'cc.Sprite': {'spriteFrame': keys}}}, 'events': []}


def _folder_metas(asset):
    return [p.with_name(p.name + '.meta') for p in reversed(asset.parents) if p.name]


def publish_clip_files(clips, staged_prefab, final_prefab, publication):
    if not clips or publication is None:
        return
    staged = next(p for p in staged_prefab.parents if p.name.casefold() == 'assets')
    final = next(p for p in final_prefab.parents if p.name.casefold() == 'assets')
    for spec in clips.values():
        asset = Path(spec['asset'])
        source = staged / asset
        target = final / asset
        meta = target.with_suffix('.anim.meta')
        if publication.watch(target) is not None or publication.watch(meta) != spec['metaHash']:
            raise RuntimeError(f'动画资源在转换期间发生变化: {target}')
        if spec['metaHash'] is None:
            publication.add(source.with_suffix('.anim.meta'), meta)
        else:
            # Preserve the original META's importer fields and include its UUID
            # in the same identity validation as newly generated metadata.
            publication.add(meta, meta)
        for relative in _folder_metas(asset):
            if publication.watch(final / relative) is None:
                publication.add(staged / relative, final / relative)
        publication.add(source, target)


@contextmanager
def create_clip_files(clips, output, dry_run):
    """Write only new animation files; roll them back if Prefab creation fails."""
    from .creator_atlas import folder_meta

    with ExitStack() as cleanup:
        for name, spec in clips.items():
            assets = next((p for p in output.parents if p.name.casefold() == 'assets'), None)
            if assets is None:
                raise ValueError('生成动画片段需要位于 Creator assets 内的输出目录')
            asset = Path(spec['asset'])
            if (len(asset.parts) < 3 or asset.parts[0] != 'Animation' or asset.name != name + '.anim'
                    or not all(_valid_filename(p) for p in asset.parts)):
                raise ValueError(f'Invalid animation path: {asset}')
            clip = assets / asset
            meta = clip.with_suffix('.anim.meta')
            if not all(p.resolve().is_relative_to((assets / 'Animation').resolve()) for p in (clip, meta)):
                raise ValueError(f'Animation path escapes the output directory: {asset}')
            if clip.exists() or (meta.exists() and sha256(meta) != spec['metaHash']):
                raise FileExistsError(f'Animation destination changed: {clip}')
            data = _clip_data(name, spec)
            metadata = {'ver': '2.1.2', 'uuid': _checked_uuid(spec['uuid']),
                        'importer': 'animation-clip', 'subMetas': {}}
            if not dry_run:
                files = [(assets / p, folder_meta({})) for p in _folder_metas(asset)
                         if not (assets / p).exists()]
                if not meta.exists():
                    files.append((meta, metadata))
                files.append((clip, data))
                for path, content in files:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open('x', encoding='utf-8', newline='\n') as stream:
                        cleanup.callback(path.unlink, missing_ok=True)
                        json.dump(content, stream, ensure_ascii=False, indent=2, allow_nan=False)
                        stream.write('\n')
        yield
        cleanup.pop_all()
