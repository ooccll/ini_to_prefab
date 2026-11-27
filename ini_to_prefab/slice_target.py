"""Plan metadata-only updates to existing Creator resources referenced by INI files."""
from __future__ import annotations

import codecs
from collections import defaultdict
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path, PureWindowsPath
import plistlib
import re
from xml.parsers.expat import ExpatError

from .atlas import SUFFIXES, asset_file, check_texture_links, png_size
from .creator_atlas import game_frames
from .frame_mapping import frame_mapping
from .icon_single_image import is_icon_uitex
from .publication import digest
from .resource_slices import apply_frame_slices, slice_requirements
from .single_image import IMAGE_EXTENSIONS
from .slice_scan import BUTTON_GROUPS, CHECKBOX_GROUPS
from .slice_target_publish import apply_slices
from .toolkit import read_json


__all__ = ['SlicePlan', 'plan_slices', 'apply_slices']
_BORDERS = ('borderLeft', 'borderRight', 'borderTop', 'borderBottom')
_SINGLE_FILES = ('.png', '.png.meta')
_ATLAS_MARKERS = ('.plist', '.plist.meta', '.json', '.json.meta')
_NAMED_ROOTS = {'uiatlas': 'atlas', 'uiatlas2': 'mixed', 'texture': 'single'}


@dataclass
class SlicePlan:
    target_root: Path
    allowed_roots: tuple[Path, ...]
    changes: list[dict] = field(default_factory=list)
    matching: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    expected: dict[Path, str | None] = field(default_factory=dict, repr=False)
    outputs: dict[Path, bytes] = field(default_factory=dict, repr=False)

    @property
    def unchanged(self):
        return len(self.matching)


@dataclass(frozen=True)
class _Root:
    path: Path
    kind: str
    prefix: Path = Path()


def _roots(selected):
    if not selected.is_dir():
        raise ValueError(f'Cocos 资源目录不存在：{selected}')
    for parent in (selected, *selected.parents):
        if (kind := _NAMED_ROOTS.get(parent.name.casefold())):
            return [_Root(selected.resolve(), kind, selected.relative_to(parent))]
    folder = selected
    if (folder / 'assets').is_dir() and (folder / 'project.json').is_file():
        folder = folder / 'assets'
    roots = [_Root((folder / name).resolve(), kind)
             for name, kind in [('UIAtlas', 'atlas'), ('Texture', 'single'), ('UIAtlas2', 'mixed')]
             if (folder / name).is_dir()]
    if not roots:
        return [_Root(folder.resolve(), 'mixed')]
    # UITexAtlasConverter can publish atlases directly into an arbitrary export
    # directory, with Texture as its only named child.
    if all(root.kind == 'single' for root in roots) and folder.name.casefold() not in ('assets', 'ui'):
        roots.append(_Root(folder.resolve(), 'atlas'))
    return roots


def _image_relative(image):
    normalized = image.strip().replace('\\', '/')
    if normalized[:2] == '//' or PureWindowsPath(normalized).drive:
        raise ValueError(f'图片路径不是相对客户端的资源路径：{image}')
    parts = PureWindowsPath(normalized.lstrip('/')).parts
    if tuple(part.casefold() for part in parts[:2]) == ('ui', 'image'):
        parts = parts[2:]
    if not parts or any(part == '..' or ':' in part for part in parts):
        raise ValueError(f'图片路径无效：{image}')
    relative = Path(*parts)
    if relative.suffix.casefold() not in (IMAGE_EXTENSIONS | {'.uitex'}):
        raise ValueError(f'无法识别源图片格式：{image}')
    return relative


def _safe_file(base, suffix, root):
    path = asset_file(base, suffix)
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError(f'资源文件指向所选目录之外或为文件链接：{path}')
    return path


def _candidates(relative, roots):
    single = relative.suffix.casefold() in IMAGE_EXTENSIONS
    icon = is_icon_uitex(relative)
    stem = relative.with_suffix('')
    candidates, absent = set(), set()
    for root in roots:
        # A child directory may be a subtree of the art paths or the export
        # root of a conversion. Match only entire relative paths in either layout.
        stems = {stem}
        if root.prefix.parts and stem.is_relative_to(root.prefix) and stem != root.prefix:
            stems.add(stem.relative_to(root.prefix))
        for suffix_path in sorted(stems):
            base = root.path / suffix_path
            markers = {s: _safe_file(base, s, root.path) for s in SUFFIXES}
            exists = {s for s, path in markers.items() if path.exists()}
            absent.update(path for s, path in markers.items() if s not in exists)
            if not exists:
                continue
            # The stem itself is not a file. Resolve the installed PNG so the
            # PLIST texture name is checked against the spelling on disk.
            if '.png' in exists:
                base = markers['.png'].resolve().with_suffix('')
            atlas_files = bool(exists.intersection(_ATLAS_MARKERS))
            if root.kind == 'mixed':
                kind = 'atlas' if atlas_files else 'single'
            else:
                kind = root.kind
            if kind == 'atlas' and not single:
                candidates.add((base.resolve(), False))
            elif kind == 'single' and (icon or single):
                if atlas_files:
                    raise ValueError(f'独立图目录内存在同名图集文件：{base}')
                candidates.add((base.resolve(), True))
    return candidates, absent


def _source(use):
    return {'ini': use.ini.as_posix(), 'section': use.section, 'imageType': use.image_type}


def _warning(plan, code, message, uses, **fields):
    plan.warnings.append(dict(code=code, message=str(message), image=uses[0].image,
                              sources=[_source(use) for use in uses], **fields))


def _animation_groups(entries):
    records = [row['animates'] for row in entries if row.get('name') == 'animates' and 'animates' in row]
    if len(records) > 1:
        raise ValueError('图集 JSON 的 animates 表重复')
    groups = {}
    for raw, frames in (records[0] if records else {}).items():
        number = int(raw)
        if number < 0 or number in groups or not isinstance(frames, list):
            raise ValueError(f'图集 JSON 动画组无效：{raw}')
        if any(not isinstance(item, dict) or type(item.get('frame')) is not int or item['frame'] < 0
               for item in frames):
            raise ValueError(f'图集 JSON 动画组包含无效帧号：{raw}')
        groups[number] = [{'frame_index': item['frame']} for item in frames]
    return groups


def _load_single(base):
    size = png_size(asset_file(base, '.png'))
    meta = read_json(asset_file(base, '.png.meta'))
    if meta.get('type') != 'sprite' or size != (meta.get('width'), meta.get('height')):
        raise ValueError(f'独立图纹理类型或尺寸无效：{base}')
    subs = meta['subMetas']
    if not isinstance(subs, dict) or len(subs) != 1:
        raise ValueError(f'独立图需要唯一的 SpriteFrame：{base}')
    name, sub = next(iter(subs.items()))
    if sub.get('rawTextureUuid') != meta['uuid']:
        raise ValueError(f'独立图的 SpriteFrame 指向其他纹理：{base}')
    return meta, {0: name}, [], {}


def _load_atlas(base):
    meta = check_texture_links(base)
    for suffix in ('.png.meta', '.json.meta'):
        uid = read_json(asset_file(base, suffix)).get('uuid')
        if not isinstance(uid, str) or not uid:
            raise ValueError(f'图集缺少有效的资源 UUID：{asset_file(base, suffix)}')
    entries = read_json(asset_file(base, '.json'))
    mapping = frame_mapping(meta['subMetas'], entries)
    names = {index: name for name, (index, alias) in mapping.items() if alias is None}
    return meta, names, entries, _animation_groups(entries)


def _used_frames(plan, uses, groups, direct):
    by_frame = defaultdict(list)
    for use in uses:
        cfg = dict(use.cfg)
        kind = cfg.get('._WndType')
        # A standalone UITex is still frame 0 of that original sheet. A
        # reference to frame 7 must never change its only PNG SpriteFrame.
        from_uitex = Path(use.image).suffix.casefold() == '.uitex'
        use_direct = direct and not from_uitex
        keys = ()
        if kind == 'WndButton':
            keys = BUTTON_GROUPS
        elif kind == 'WndCheckBox':
            keys = CHECKBOX_GROUPS
        elif kind == 'Animate':
            keys = ('Group',)
        try:
            if not use_direct:
                for key in keys:
                    cfg[key] = cfg.get(key) or '0'
                missing = {cfg[key] for key in keys if int(cfg[key]) >= 0 and not groups.get(int(cfg[key]))}
                if missing:
                    _warning(plan, 'group_missing', '缺少动画组或组内无帧：' + '、'.join(sorted(missing)), [use])
                if kind == 'Animate' and (missing or int(cfg['Group']) < 0):
                    continue
            frames = slice_requirements([(use.section, cfg, use.fact)], groups, direct=use_direct,
                                        checkbox_defaults=True)
        except (ValueError, TypeError) as exc:
            _warning(plan, 'invalid_reference', f'使用的帧号或组号无效：{exc}', [use])
            continue
        if not frames and not keys:
            _warning(plan, 'frame_unresolved', '没有可用的图片帧号', [use])
        for index in frames:
            by_frame[index].append(use)
    return by_frame


def _encode_json(value, original):
    # Keep key order, unknown fields, existing paths, and the original file's
    # indentation, newline style and BOM. The atlas generator also normalizes
    # strings as paths, which would change unrelated fields in an existing file.
    text = original.decode('utf-8-sig')
    indentation = re.search(r'\n([ \t]*)\S', text)
    if indentation:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=indentation[1])
    else:
        result = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    if text.endswith('\n'):
        result += '\n'
    if '\r\n' in text:
        result = result.replace('\n', '\r\n')
    return result.encode('utf-8-sig' if original.startswith(codecs.BOM_UTF8) else 'utf-8')


def _frame_change(use_list, index, name, sub, row, target):
    before = [sub.get(key, 0) for key in _BORDERS]
    if (any(type(n) is not int or n < 0 for n in before)
            or any(type(sub.get(k)) is not int or sub[k] <= 0 for k in ('width', 'height', 'rawWidth', 'rawHeight'))):
        raise ValueError('SpriteFrame 的尺寸或已有边距无效')
    types = {use.image_type for use in use_list}
    updated = sub.copy()
    apply_frame_slices(updated, types)
    after = [updated[key] for key in _BORDERS]
    notes = []
    if any(old and old != new for old, new in zip(before, after)):
        notes.append('已有自定义边距将按原图尺寸重算')
    axes = {10 if mode in (10, 17) else 11 if mode in (11, 18) else 12 for mode in types}
    if len(axes) > 1 and all(after):
        notes.append('多个方向的使用合并为九宫')
    if ((any(before[:2]) and axes == {12}) or (any(before[2:]) and axes == {11})):
        notes.append('保留资源已有方向，合并为九宫')
    left, right, top, bottom = after
    if (sub['width'] < left + right or sub['height'] < top + bottom
            or ((axes & {10, 11}) and not left) or ((axes & {10, 12}) and not top)):
        raise ValueError('图片太小或裁剪后帧尺寸不足，切片中心区域无效')
    if sub['width'] == left + right:
        notes.append('中心宽度为 0')
    if sub['height'] == top + bottom:
        notes.append('中心高度为 0')
    center = None
    if row is not None:
        center = game_frames({'subMetas': {name: updated}})[0]['centerRect']
        if before == after and row.get('centerRect') != center:
            notes.append('同步图集 JSON 的 centerRect')
    record = dict(image=use_list[0].image, frame=index, name=name, target=str(target), before=before, after=after,
                  sources=[_source(use) for use in use_list], notes=notes)
    return record, center


def _plan_asset(plan, base, direct, uses, absent):
    suffixes = _SINGLE_FILES if direct else SUFFIXES
    inputs = {asset_file(base, suffix): digest(asset_file(base, suffix)) for suffix in suffixes}
    missing = [path.name for path, value in inputs.items() if value is None]
    if missing:
        raise ValueError('所需资源文件不齐全：' + '、'.join(missing))
    meta, names, entries, groups = (_load_single if direct else _load_atlas)(base)
    if any(not isinstance(uid, str) or not uid for uid in (meta['uuid'], *(v.get('uuid') for v in meta['subMetas'].values()))):
        raise ValueError('SpriteFrame 或资源缺少 UUID')
    frames = _used_frames(plan, uses, groups, direct)
    rows = {e['name']: e for e in entries if not (e.get('name') == 'animates' and 'animates' in e)}
    meta_path = asset_file(base, '.png.meta' if direct else '.plist.meta')
    json_path = asset_file(base, '.json')
    changes, matching, dirty = [], [], {}
    for index, references in sorted(frames.items()):
        if index not in names:
            _warning(plan, 'frame_missing', '目标中没有该原始帧（空帧或越界）', references, frame=index, target=str(base))
            continue
        name = names[index]
        sub = meta['subMetas'][name]
        row = rows.get(name)
        try:
            change, center = _frame_change(references, index, name, sub, row, meta_path)
        except ValueError as exc:
            _warning(plan, 'invalid_slice', exc, references, frame=index, target=str(meta_path))
            continue
        border_changed = change['before'] != change['after']
        center_changed = row is not None and row.get('centerRect') != center
        if not border_changed and not center_changed:
            matching.append(change)
            continue
        if border_changed:
            sub.update(zip(_BORDERS, change['after']))
            dirty[meta_path] = meta
        if center_changed:
            row['centerRect'] = center
            dirty[json_path] = entries
        changes.append(change)
    outputs = {}
    for path, value in dirty.items():
        original = path.read_bytes()
        if hashlib.sha256(original).hexdigest() != inputs[path]:
            raise ValueError(f'预览期间资源发生变化，请重新扫描：{path}')
        outputs[path] = _encode_json(value, original)
    if outputs:
        plan.outputs.update(outputs)
        plan.expected.update(dict.fromkeys(absent))
        plan.expected.update(inputs)
    plan.changes.extend(changes)
    plan.matching.extend(matching)


def plan_slices(uses, target_root: Path, *, progress=None) -> SlicePlan:
    selected = Path(target_root).expanduser().absolute()
    roots = _roots(selected)
    plan = SlicePlan(selected, tuple(dict.fromkeys(root.path for root in roots)))
    by_source, by_target = defaultdict(list), defaultdict(list)
    absent_by_target = defaultdict(set)
    for use in uses:
        try:
            by_source[_image_relative(use.image)].append(use)
        except ValueError as exc:
            _warning(plan, 'invalid_path', exc, [use])
    for relative, references in by_source.items():
        try:
            found, absent = _candidates(relative, roots)
        except (OSError, ValueError) as exc:
            _warning(plan, 'invalid_target', exc, references)
            continue
        if len(found) != 1:
            if found:
                options = '、'.join(str(base) for base, direct in sorted(found))
                _warning(plan, 'ambiguous_target', f'匹配到多个资源：{options}', references)
            else:
                _warning(plan, 'target_missing', f'所选目录中找不到对应资源：{relative}', references)
            continue
        key = found.pop()
        by_target[key].extend(references)
        absent_by_target[key].update(absent)
    for i, ((base, direct), references) in enumerate(sorted(by_target.items()), 1):
        if progress and (i == 1 or i % 50 == 0 or i == len(by_target)):
            progress(f'核对 Cocos 资源 {i}/{len(by_target)}　{base.name}')
        try:
            _plan_asset(plan, base, direct, references, absent_by_target[base, direct])
        except (OSError, ValueError, KeyError, TypeError, AttributeError, ExpatError, plistlib.InvalidFileException) as exc:
            _warning(plan, 'invalid_resource', f'目标资源无法处理：{exc}', references, target=str(base))
    return plan
