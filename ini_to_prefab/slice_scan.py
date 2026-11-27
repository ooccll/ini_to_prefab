"""Read declared slice uses without starting a layout or Prefab conversion."""
from __future__ import annotations

import codecs
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import tempfile

from .resource_slices import SLICE_TYPES
from .toolkit import tool


BUTTON_GROUPS = ('NormalGroup', 'MouseOverGroup', 'MouseDownGroup', 'DisableGroup')
CHECKBOX_GROUPS = ('UnCheckAndEnable', 'CheckAndEnable', 'UnCheckAndDisable', 'CheckAndDisable',
                   'Checking', 'UnChecking', 'CheckedAndEnableWhenMouseOver', 'UnCheckedAndEnableWhenMouseOver',
                   'CheckedAndDisableWhenMouseOver', 'UnCheckedAndDisableWhenMouseOver')
_LIST_FRAMES = ('NormalFrame', 'MouseOverFrame', 'MouseDownFrame', 'SelectedFrame')
# Image is last so paths may contain spaces, equals signs or even a column name.
_KEYS = ('ImageType', 'AnimateType', 'Frame', 'Group', 'IconID', *BUTTON_GROUPS, *CHECKBOX_GROUPS, *_LIST_FRAMES, 'Image')
_COLUMNS = re.compile(r' (' + '|'.join(_KEYS[:-1]) + r')=')
_ANIMATE_TYPES = {8: 10, 9: 11, 10: 12}


@dataclass(frozen=True)
class IniSliceUse:
    ini: Path
    section: str
    image: str
    image_type: int
    cfg: dict[str, str]
    fact: dict


def discover_ini_files(ini_root: Path) -> list[Path]:
    root = Path(ini_root).resolve()
    if not root.is_dir():
        raise ValueError(f'INI 目录不存在：{root}')

    def raise_error(error):
        raise error

    paths = [Path(base) / name for base, _, names in os.walk(root, onerror=raise_error)
             for name in names if name.casefold().endswith('.ini')]
    return sorted(paths, key=lambda path: (str(path).casefold(), str(path)))


def _snapshot_text(raw: bytes) -> str:
    if raw.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE)):
        return raw.decode('utf-16')
    if raw.startswith(codecs.BOM_UTF8):
        return raw.decode('utf-8-sig')
    # Source-client INIs and icon.txt are GBK, including when copied elsewhere.
    # UTF-8 that also decodes as GBK can be distinguished with a UTF-8 BOM.
    try:
        return raw.decode('gbk')
    except UnicodeDecodeError:
        return raw.decode('utf-8')


def _infer_client(path: Path) -> Path | None:
    for parent in path.parents:
        if tuple(part.casefold() for part in parent.parts[-3:]) == ('ui', 'config', 'default'):
            return parent.parents[2]
    return None


def _native_tree(executable: Path, text: str):
    # The native reader uses ANSI paths. Parse the exact hashed snapshot with an
    # ASCII relative filename, including when the original path is Unicode-only.
    with tempfile.TemporaryDirectory(prefix='ini-slice-') as directory:
        (Path(directory) / 'scan.ini').write_bytes(text.encode('utf-8'))
        result = subprocess.run([str(executable), 'tree', 'scan.ini', '--keys', ','.join(_KEYS)],
                                cwd=directory, capture_output=True, timeout=60,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        raise ValueError(result.stderr.decode('utf-8', errors='replace').strip() or '读取 INI 失败')
    lines = result.stdout.decode('utf-8').split('\n')
    if not lines[0].startswith('# declared raw values'):
        raise ValueError('INI 工具的分节列格式无法识别')
    for line in lines[1:]:
        if not line.strip():
            continue
        header, bracket, tail = line.lstrip().rstrip('\r').partition(']')
        prefix, sep, image = tail.partition(' Image=')
        parts = _COLUMNS.split(prefix)
        if not sep or not header.startswith('[') or not bracket or tuple(parts[1::2]) != _KEYS[:-1]:
            raise ValueError('INI 工具的分节或字段列有歧义')
        cfg = {key: value for key, value in zip(parts[1::2], parts[2::2]) if value != '-'}
        kind = parts[0]
        if kind.strip():
            cfg['._WndType'] = kind.strip()
        if image != '-':
            cfg['Image'] = image
        yield header[1:], cfg


def _read_file(executable: Path, path: Path, relative: Path):
    uses = []
    warnings = []
    digest = None
    try:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if (b'ImageType' not in raw and b'AnimateType' not in raw
                and not raw.startswith((codecs.BOM_UTF16_BE, codecs.BOM_UTF16_LE))):
            return digest, uses, warnings
        text = _snapshot_text(raw)
        if '\x00' in text:
            raise ValueError('INI 包含 NUL 或不支持的编码')
        for section, cfg in _native_tree(executable, text):
            kind = cfg.get('._WndType')
            animated = kind in {'WndButton', 'WndCheckBox', 'Animate'}
            key = 'AnimateType' if animated else 'ImageType'
            if key not in cfg:
                continue
            try:
                value = int(cfg[key])
            except ValueError:
                warnings.append({'code': 'invalid_slice_type', 'ini': relative.as_posix(), 'section': section,
                                 'message': f'{key} 的数值无效：{cfg[key]}'})
                continue
            mode = _ANIMATE_TYPES.get(value) if animated else value
            if mode not in SLICE_TYPES:
                continue
            cfg['ImageType'] = str(mode)
            if kind == 'WndButton':
                for state in BUTTON_GROUPS:
                    cfg.setdefault(state, '0')
            elif kind == 'Animate':
                # Animate uses Group, including its default of zero.
                cfg.pop('Frame', None)
            uses.append((section, cfg, mode))
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        warnings.append({'code': 'ini_read_failed', 'ini': relative.as_posix(), 'message': f'无法读取 INI：{exc}'})
        uses.clear()
    return digest, uses, warnings


def _icon_table(path: Path, inputs: dict):
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        inputs[path] = None
        raise
    inputs[path] = hashlib.sha256(raw).hexdigest()
    icons = {}
    for line in _snapshot_text(raw).splitlines()[1:]:
        cols = line.split('\t', 3)
        if len(cols) >= 3 and cols[0].strip() and cols[1].strip():
            icons[cols[0].strip()] = (cols[1].strip(), cols[2].strip())
    return icons


def _lookup_icon(identifier, client, tables, inputs):
    if client is None:
        raise ValueError('请指定含 ui/Scheme/Case/icon.txt 的源客户端目录')
    path = client / 'ui/Scheme/Case/icon.txt'
    if path not in tables:
        try:
            tables[path] = _icon_table(path, inputs)
        except (ValueError, OSError) as exc:
            tables[path] = f'无法读取图标表 {path}：{exc}'
    table = tables[path]
    if isinstance(table, str):
        raise ValueError(table)
    if identifier not in table:
        raise ValueError(f'图标表中找不到 ID {identifier}')
    filename, frame_text = table[identifier]
    name = PureWindowsPath(filename)
    if name.anchor or '..' in name.parts or ':' in filename:
        raise ValueError(f'图标表中路径无效：{filename}')
    return 'ui/Image/icon/' + name.as_posix(), int(frame_text)


def _section_uses(ini, section, cfg, mode, client, tables, inputs):
    image = cfg.get('Image', '')
    kind = cfg.get('._WndType')
    facts = {}
    if kind in {'Image', 'WndListNode', 'Box'}:
        for key in (*BUTTON_GROUPS, 'Group'):
            cfg.pop(key, None)
    if (kind == 'Image' and image.casefold() == 'fromiconid') or (kind == 'Box' and not image and 'IconID' in cfg):
        key = 'Frame' if image else 'IconID'
        try:
            identifier = str(int(cfg[key]))
            image, frame = _lookup_icon(identifier, client, tables, inputs)
        except (KeyError, ValueError) as exc:
            return [], [{'code': 'icon_unresolved', 'ini': ini.as_posix(), 'section': section,
                         'image': image, 'message': f'无法解析图标 {key}={cfg.get(key, "")}：{exc}'}]
        cfg.update(Image=image, Frame=str(frame))
        facts = {'resource': {'frameKnown': True, 'selectedFrame': frame}}
    elif not image:
        raise ValueError('宫格分节缺少 Image')
    elif kind == 'WndListNode':
        # InitWndListNode selects a frame number per state, independent of group tables.
        frames = {int(cfg[key]) for key in _LIST_FRAMES if key in cfg}
        uses = [IniSliceUse(ini, section, image, mode, dict(cfg, Frame=str(frame)),
                            {'resource': {'frameKnown': True, 'selectedFrame': frame}})
                for frame in sorted(frames) if frame >= 0]
        if not uses:
            raise ValueError('列表项没有可用的状态帧')
        return uses, []
    elif kind == 'Image':
        frame = int(cfg.setdefault('Frame', '0'))
        facts = {'resource': {'frameKnown': True, 'selectedFrame': frame}}
    return [IniSliceUse(ini, section, image, mode, cfg, facts)], []


def collect_ini_uses(ini_root: Path, *, client_root: Path | None = None, progress=None, inputs=None):
    """Collect uses in deterministic order. Inputs receives path -> exact SHA256."""
    root = Path(ini_root).resolve()
    client = Path(client_root).resolve() if client_root is not None else None
    paths = discover_ini_files(root)
    inputs = {} if inputs is None else inputs
    uses = []
    warnings = []
    tables = {}
    executable = tool('ini_tool')
    relatives = [path.relative_to(root) for path in paths]

    def read(path_and_relative):
        return _read_file(executable, *path_and_relative)

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = pool.map(read, zip(paths, relatives))
        for count, (path, ini, (digest, sections, issues)) in enumerate(zip(paths, relatives, results), 1):
            inputs[path] = digest
            warnings.extend(issues)
            inferred = client or _infer_client(path)
            for section, cfg, mode in sections:
                try:
                    rows, issues = _section_uses(ini, section, cfg, mode, inferred, tables, inputs)
                    uses.extend(rows)
                    warnings.extend(issues)
                except ValueError as exc:
                    warnings.append({'code': 'invalid_image_reference', 'ini': ini.as_posix(),
                                     'section': section, 'image': cfg.get('Image', ''),
                                     'message': f'无法解析资源引用：{exc}'})
            if progress:
                progress(count, len(paths), ini)
    return len(paths), uses, warnings
