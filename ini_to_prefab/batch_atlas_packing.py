"""Read legacy atlas facts and pack a standalone Cocos2d texture sheet."""
from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
from posixpath import splitext
import struct
import subprocess

from .atlas import asset_file, validate_ktx
from .toolkit import RUNTIME_ROOT, tool
from .workspace import filesystem_path


PAGE_SIZE = 2048


def _read_uitex(source: Path) -> dict:
    data = source.read_bytes()
    if len(data) < 88:
        raise ValueError('UITex 文件头不完整')
    flag, width, height, frame_count, animation_count = struct.unpack_from('<I4i', data)
    if flag & 0xFFFF != 0x4955 or min(width, height) <= 0:
        raise ValueError('UITex 文件标记或图集尺寸无效')
    if not 0 <= frame_count < 4096 or not 0 <= animation_count < 4096:
        raise ValueError('UITex 帧数或动画组数无效')
    if len(data) < 88 + 20 * frame_count:
        raise ValueError('UITex 帧表不完整')
    for index in range(frame_count):
        w, h = struct.unpack_from('<2i', data, 88 + 20 * index + 12)
        if min(w, h) < 0:
            raise ValueError(f'UITex 第 {index} 帧的尺寸无效（{w} × {h}）')

    result = subprocess.run([str(tool('MergeTgaCli')), '--json', 'inspect', str(source)],
                            capture_output=True, timeout=30,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    try:
        details = json.loads(result.stdout.decode('utf-8'))
    except (UnicodeError, ValueError) as exc:
        raise ValueError('无法读取 UITex 帧和动画信息') from exc
    if result.returncode or details.get('status') != 'ok':
        raise ValueError(f"无法读取 UITex 帧和动画信息（{details.get('message', details)}）")
    if len(details['frames']) != frame_count or len(details['animations']) != animation_count:
        raise ValueError('UITex 帧数或动画组数与文件头不一致')
    return details


def companion_texture(source: Path, texture_name: str | None = None) -> Path:
    if texture_name is None:
        with source.open('rb') as stream:
            header = stream.read(88)
        if len(header) < 88 or header[:2] != b'UI':
            raise ValueError(f'UITex 文件头无效：{source}')
        texture_name = header[24:56].split(b'\0', 1)[0].decode('gbk', errors='replace')
    candidates = []
    if texture_name:
        named = source.parent / texture_name
        candidates.extend((named, named.with_suffix('.tga')))
    candidates.extend(source.with_suffix(ext) for ext in ('.tga', '.Tga', '.TGA'))
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f'找不到配套 TGA（UITex 中记录为 {texture_name or "空"}）')


def _frame_names(source: Path, frame_count: int, prefix: str, warn) -> dict[int, str]:
    from pypinyin import lazy_pinyin

    hints = {}
    table = source.with_suffix('.txt')
    try:
        lines = table.read_text(encoding='gbk', errors='replace').split('\n')
    except FileNotFoundError:
        lines = []
    except OSError as exc:
        warn(f'读取帧名表失败，图素名采用帧号（{exc}）')
        lines = []
    for line in lines:
        columns = line.split('\t')
        if len(columns) < 6 or not columns[5].strip(' '):
            continue
        try:
            index = int(columns[0])
        except ValueError:
            continue
        filename = columns[5].strip(' ').replace('\\', '/').rsplit('/', 1)[-1]
        hints[index] = ''.join(lazy_pinyin(splitext(filename)[0]))

    names = {}
    used = set()
    # The official tool reserves names before cropping a frame. Empty slots
    # therefore affect the collision suffixes of later frames as well.
    for index in range(frame_count):
        stem = f'{prefix}_{hints.get(index) or index}'
        name = stem + '.png'
        if name in used:
            stem += f'_{index}'
            name = stem + '.png'
            # A source file may already have the same numeric suffix.
            suffix = 1
            while name in used:
                name = f'{stem}_{suffix}.png'
                suffix += 1
            warn(f'第 {index} 帧的图素名重复，改为 {name}')
        used.add(name)
        names[index] = name
    return names


def _layout(frames: list[tuple[int, int, int, int]], warn) -> tuple[dict, tuple[int, int]]:
    from rectpack import MaxRectsBaf, MaxRectsBssf, SORT_AREA, SORT_LSIDE, newPacker

    # Reserve the gap after each frame in the bin, but omit the unused gap
    # along the right/bottom edges when calculating the output size.
    for border, gap in ((2, 2), (0, 2), (0, 1), (0, 0)):
        limit = PAGE_SIZE - 2 * border
        size = limit + gap
        if any(max(w, h) > limit for _, _, w, h in frames):
            continue
        if sum((w + gap) * (h + gap) for _, _, w, h in frames) > size * size:
            continue
        for algorithm, order in ((MaxRectsBssf, SORT_AREA), (MaxRectsBaf, SORT_LSIDE),
                                 (MaxRectsBssf, SORT_LSIDE)):
            packer = newPacker(pack_algo=algorithm, sort_algo=order, rotation=False)
            packer.add_bin(size, size)
            for frame in frames:
                _, _, w, h = frame
                packer.add_rect(w + gap, h + gap, rid=frame)
            packer.pack()
            boxes = packer.rect_list()
            if len(boxes) != len(frames):
                continue
            positions = {frame: (x + border, y + border) for _, x, y, _, _, frame in boxes}
            width = max(x + w for _, x, _, w, _, _ in boxes) + 2 * border - gap
            height = max(y + h for _, _, y, _, h, _ in boxes) + 2 * border - gap
            if (border, gap) != (2, 2):
                warn(f'图集接近单页尺寸限制，边缘留 {border} 像素，图素间留 {gap} 像素')
            return positions, (width, height)
    # Source rectangles may reuse part of the same texture region. An
    # independent rectangle pack cannot capture such overlap, but a cropped
    # copy of the original layout still preserves every frame's exact pixels.
    left = min(frame[0] for frame in frames)
    top = min(frame[1] for frame in frames)
    width = max(x + w for x, _, w, _ in frames) - left
    height = max(y + h for _, y, _, h in frames) - top
    if max(width, height) <= PAGE_SIZE:
        warn('重新排列无法装入单页，采用源图集中各帧的相对位置')
        return {frame: (frame[0] - left, frame[1] - top) for frame in frames}, (width, height)
    raise ValueError(f'无法将全部图素放入单张 {PAGE_SIZE} × {PAGE_SIZE} 图集')


def _animation_entries(animations: list, frame_count: int, warn) -> dict:
    groups = {}
    for index, group in enumerate(animations):
        frames = []
        for frame in group:
            frame_index = frame['frame_index']
            if not 0 <= frame_index < frame_count:
                warn(f'动画组 {index} 的帧号 {frame_index} 越界，已跳过该条目')
                continue
            frames.append({'frame': frame_index, 'interval': frame['interval_ms']})
        groups[str(index)] = frames
    return {'name': 'animates', 'animates': groups}


def _encode_texture(base: Path, size: tuple[int, int]) -> None:
    encoder = RUNTIME_ROOT / 'tools/atlas/astcenc-sse2.exe'
    png = asset_file(base, '.png')
    ktx = asset_file(base, '.ktx')
    result = subprocess.run([str(encoder), '-cl', png.name, ktx.name, '6x6', '-exhaustive'],
                            cwd=base.parent, capture_output=True, timeout=600,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if result.returncode:
        message = (result.stdout + result.stderr).decode('utf-8', errors='replace').strip()
        raise RuntimeError(f'ASTC 压缩失败（{result.returncode}）：{message}')
    validate_ktx(ktx, *size)


def pack_uitex(source: Path, source_root: Path, work: Path, *, warn) -> dict:
    """Stage one atlas; do not alter the original UITex, TGA or name table."""
    from PIL import Image

    details = _read_uitex(source)
    frames = {}
    empty_frames = []
    for index, frame in enumerate(details['frames']):
        x, y, w, h = (frame[key] for key in ('nLeft', 'nTop', 'nWidth', 'nHeight'))
        if w and h:
            frames[index] = x, y, w, h
        else:
            empty_frames.append(index)
    if not frames:
        return {'empty': True, 'empty_frames': empty_frames}

    texture = companion_texture(source, details['header']['tga_filename'])
    with Image.open(texture) as image:
        original = image.convert('RGBA')
    for index, (x, y, w, h) in frames.items():
        if min(x, y) < 0 or x + w > original.width or y + h > original.height:
            raise ValueError(f'UITex 第 {index} 帧（{x}, {y}, {w}, {h}）超出 TGA 尺寸 '
                             f'{original.width} × {original.height}')

    prefix = '_'.join(source.relative_to(source_root).with_suffix('').parts)
    names = _frame_names(source, len(details['frames']), prefix, warn)
    active_names = {}
    for index in frames:
        name = names[index]
        if any(char in '<>:"/\\|?*' or ord(char) < 32 for char in name):
            raise ValueError(f'第 {index} 帧的图素文件名含 Windows 非法字符：{name!r}')
        key = PureWindowsPath(name)
        if key in active_names:
            previous = active_names[key]
            raise ValueError(f'第 {previous} 帧 {names[previous]!r} 和第 {index} 帧 {name!r} '
                             '仅大小写不同，无法同时保存')
        active_names[key] = index
    positions, size = _layout(list(dict.fromkeys(frames.values())), warn)
    sheet = Image.new('RGBA', size)
    for (x, y, w, h), (left, top) in positions.items():
        sheet.paste(original.crop((x, y, x + w, y + h)), (left, top))
    cut_directory = work / 'slices'
    filesystem_path(cut_directory).mkdir(parents=True)
    cuts = []
    packed_frames = {}
    entries = []
    for index, frame in frames.items():
        name = names[index]
        x, y, w, h = frame
        cut = cut_directory / name
        try:
            with filesystem_path(cut).open('xb') as output:
                original.crop((x, y, x + w, y + h)).save(output, format='PNG')
        except FileExistsError as exc:
            raise ValueError(f'第 {index} 帧 {name!r} 与 {filesystem_path(cut).resolve().name!r} 共用同一文件路径') from exc
        cuts.append(cut)
        left, top = positions[frame]
        packed_frames[name] = {
            'frame': f'{{{{{left},{top}}},{{{w},{h}}}}}', 'offset': '{0,0}', 'rotated': False,
            'sourceColorRect': f'{{{{0,0}},{{{w},{h}}}}}', 'sourceSize': f'{{{w},{h}}}',
        }
        entries.append({
            'name': name, 'frame': index,
            'rect': {'x': left, 'y': top, 'w': w, 'h': h}, 'offset': {'x': 0, 'y': 0},
            'rotated': False, 'originalSize': {'w': w, 'h': h},
            'centerRect': {'x': 0, 'y': 0, 'w': w, 'h': h},
        })
    entries.append(_animation_entries(details['animations'], len(details['frames']), warn))
    texture_file = source.stem + '.png'
    packed = {'frames': packed_frames, 'metadata': {
        'format': 2, 'realTextureFileName': texture_file,
        'size': f'{{{size[0]},{size[1]}}}', 'textureFileName': texture_file,
    }}
    base = work / 'atlas'
    sheet.save(asset_file(base, '.png'))
    _encode_texture(base, size)
    return {'empty': False, 'empty_frames': empty_frames, 'packed': packed, 'entries': entries, 'base': base,
            'cuts': cuts}
