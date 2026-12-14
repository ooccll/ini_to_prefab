"""Preview every SpriteFrame under selected resource directories without INI lookups."""
from dataclasses import dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
from time import monotonic

from .atlas import png_size
from .single_image import image_meta
from .slice_plan import SlicePlan, encode_json
from .slice_target_publish import apply_slices, pending_recovery, recover_slices

BORDERS = ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')


@dataclass
class Preview:
    target: SlicePlan
    recursive: bool
    overwrite: bool
    files: list[Path]
    recovery_pending: bool
    applied_frames: int = 0


def _discover(root, recursive):
    files = []

    def fail(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = [d for d in dirs if recursive and d not in ('.svn', '.git')
                   and not (base / d).is_junction() and not (base / d).is_symlink()]
        names_lower = {n.lower() for n in names}
        for name in names:
            lower = name.lower()
            if lower.endswith('.plist.meta'):
                files.append(base / name)
            elif lower.endswith('.plist') and lower + '.meta' not in names_lower:
                files.append(base / (name + '.meta'))
            elif (lower.endswith('.png') and lower + '.meta' not in names_lower
                  and not any(lower[:-4] + suffix in names_lower for suffix in ('.plist', '.plist.meta'))):
                files.append(base / name)
            elif lower.endswith('.png.meta') and not any(
                    lower[:-9] + suffix in names_lower for suffix in ('.plist', '.plist.meta')):
                files.append(base / name)
    return sorted(files)


def _rows(entries, subs):
    if not isinstance(entries, list):
        raise ValueError('图集 JSON 需要帧列表')
    rows = {}
    for row in entries:
        if 'animates' in row:
            continue
        name = row['name']
        if name in rows:
            raise ValueError(f'图集 JSON 帧名重复 {name}')
        rows[name] = row
    if rows.keys() != subs.keys():
        raise ValueError('JSON 与 META 的帧名不一致')
    return rows


def _inventory(roots, recursive):
    return sorted({path for root in roots for path in _discover(root, recursive)})


def _label(plan, path):
    if len(plan.allowed_roots) == 1:
        return str(path.relative_to(plan.target_root))
    root = next(r for r in plan.allowed_roots if path.is_relative_to(r))
    return str(Path(root.name) / path.relative_to(root))


def _asset(plan, path, overwrite):
    atlas = path.name.lower().endswith('.plist.meta')
    game = path.with_suffix('').with_suffix('.json')
    creating = path.suffix.lower() == '.png'
    inputs = {}
    for file in ([path, game] if atlas else [path]):
        if file.resolve() != file or not any(file.is_relative_to(root) for root in plan.allowed_roots):
            raise ValueError('跳过链接或越界文件')
        if not creating:
            inputs[file] = file.read_bytes()
    if creating:
        png = path
        path = png.with_name(png.name + '.meta')
        if path.is_symlink() or path.exists():
            raise ValueError('扫描期间 META 已出现，请重新扫描')
        size = png_size(png)
        meta = image_meta(png.with_suffix(''), *size, {})
    else:
        meta = json.loads(inputs[path])
    if not atlas and meta.get('type') != 'sprite':
        raise ValueError('独立 PNG 未配置为 Sprite')
    subs = meta['subMetas']
    if not isinstance(subs, dict) or not subs:
        raise ValueError('没有 SpriteFrame')
    entries = json.loads(inputs[game]) if atlas else []
    rows = _rows(entries, subs) if atlas else {}
    changes, matching = [], []
    meta_dirty, game_dirty = creating, False
    for index, (name, sub) in enumerate(subs.items()):
        row = rows.get(name)
        w, h = sub['width'], sub['height']
        if any(type(n) is not int or n <= 0 for n in (w, h)):
            raise ValueError(f'{name} 尺寸无效')
        if atlas and (row['rect']['w'], row['rect']['h']) != (w, h):
            raise ValueError(f'{name} 的 JSON 与 META 尺寸不一致')
        before = [sub.get(k, 0) for k in BORDERS]
        if any(type(n) is not int or n < 0 for n in before):
            raise ValueError(f'{name} 边距无效')
        after = [w // 3, w // 3, h // 3, h // 3]
        notes = [f'帧尺寸 {w} × {h}']
        if min(w, h) < 3:
            notes.append('不足 3 像素的方向保留整个中心区，边距为 0')
        keep = not overwrite and any(before)
        if keep:
            after = before
            notes.append('保留已有边距和中心区')
        if creating:
            notes.append('新建独立图片 META')
        changed = creating or before != after
        if changed:
            sub.update(zip(BORDERS, after))
            meta_dirty = True
        if atlas and not keep:
            x, _, y, _ = after
            center = dict(x=x, y=y, w=w - 2 * x, h=h - 2 * y)
            old = row.get('centerRect', {})
            if any(old.get(k) != v for k, v in center.items()):
                notes.append(f'centerRect {old} → {center}')
                row['centerRect'] = {**old, **center}
                game_dirty = changed = True
        (changes if changed else matching).append(dict(
            image=_label(plan, path), target=str(path),
            name=name, frame=row.get('frame', index) if atlas else index,
            before=before, after=after, notes=notes))
    outputs = {}
    if meta_dirty:
        if creating:
            outputs[path] = (json.dumps(meta, ensure_ascii=False, indent=2) + '\n').encode()
            plan.png_sizes[png] = size
            plan.expected[path] = None
        else:
            outputs[path] = encode_json(meta, inputs[path])
    if game_dirty:
        outputs[game] = encode_json(entries, inputs[game])
    plan.outputs.update(outputs)
    plan.expected.update({p: sha256(data).hexdigest() for p, data in inputs.items()})
    plan.changes.extend(changes)
    plan.matching.extend(matching)


def scan(cocos_dir, *, recursive=True, overwrite=True, log=None):
    selected = [cocos_dir] if isinstance(cocos_dir, (str, os.PathLike)) else cocos_dir
    roots = tuple(sorted({Path(p).expanduser().resolve() for p in selected}))
    if not roots:
        raise ValueError('请至少填写一个资源目录')
    for root in roots:
        if not root.is_dir():
            raise ValueError(f'资源目录不存在：{root}')
    plan = SlicePlan(roots[0], roots)
    files = _inventory(roots, recursive)
    last = 0
    for i, path in enumerate(files, 1):
        if log and (i == len(files) or monotonic() - last > .25):
            log(f'扫描资源 {i}/{len(files)}　{path.name}')
            last = monotonic()
        try:
            _asset(plan, path, overwrite)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            plan.warnings.append(dict(image=_label(plan, path), message=str(exc)))
    return Preview(plan, recursive, overwrite, files, any(pending_recovery(r) for r in roots))


def recover(plan):
    return sum(recover_slices(r, plan.target.allowed_roots) for r in plan.target.allowed_roots)


def apply(plan, *, log=None):
    target = plan.target
    if plan.recovery_pending or any(pending_recovery(r) for r in target.allowed_roots):
        raise ValueError('请先恢复中断的写入并重新扫描')
    if plan.applied_frames or not target.outputs:
        return 0
    if _inventory(target.allowed_roots, plan.recursive) != plan.files:
        raise ValueError('资源清单已变化，请重新扫描')
    if log:
        log(f'正在校验并备份 {len(target.outputs)} 个文件')

    def progress(done, total):
        if log and (done % 50 == 0 or done == total):
            log(f'写入资源 {done}/{total}')

    apply_slices(target, progress=progress)
    plan.applied_frames = len(target.changes)
    return plan.applied_frames


def report(plan):
    target = plan.target
    return dict(kind='ini-cocos-slices', cocosRoot=str(target.target_root),
                cocosRoots=[str(r) for r in target.allowed_roots],
                newMetaCount=sum(target.expected[p] is None for p in target.outputs),
                singleCount=sum(p.name.lower().endswith(('.png', '.png.meta')) for p in plan.files),
                recursive=plan.recursive, overwrite=plan.overwrite,
                atlasCount=sum(p.name.lower().endswith('.plist.meta') for p in plan.files),
                frameCount=len(target.changes) + target.unchanged,
                changes=target.changes, matching=target.matching, unchanged=target.unchanged,
                warnings=target.warnings, appliedFrames=plan.applied_frames,
                recoveryPending=plan.recovery_pending)
