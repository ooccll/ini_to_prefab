"""Shared frame-count rules for icon and item_pic UITex assets."""
from __future__ import annotations

import copy
from pathlib import Path

from .atlas import SUFFIXES, asset_file
from .toolkit import read_json


OBSOLETE_SUFFIXES = ('.plist', '.plist.meta', '.json', '.json.meta', '.ktx', '.ktx.meta')
SINGLE_FRAME_DIRECTORIES = frozenset({'icon', 'item_pic'})


def is_icon_uitex(source: Path) -> bool:
    """Select the icon/item_pic directories that share single-frame conversion."""
    source = Path(source)
    return source.suffix.casefold() == '.uitex' and any(p.name.casefold() in SINGLE_FRAME_DIRECTORIES for p in source.parents)


def is_single_icon(source: Path) -> bool:
    if not is_icon_uitex(source):
        return False
    try:
        with source.open('rb') as stream:
            header = stream.read(16)
    except OSError:
        return False  # The ordinary conversion path reports missing/unreadable inputs.
    return len(header) == 16 and header[:2] == b'UI' and int.from_bytes(header[12:16], 'little') == 1


def installed_icon_base(atlas: Path, texture: Path, *, present=Path.exists) -> Path | None:
    """Find the installed format in split HD directories, detecting conflicting bundles."""
    if atlas == texture:
        return None
    found = [base for base in (atlas, texture) if any(present(asset_file(base, suffix)) for suffix in SUFFIXES)]
    if len(found) > 1:
        raise ValueError(f'图集和独立图片目录同时存在同名资源：{atlas}、{texture}')
    return found[0] if found else None


def crop_icon(source: Path, output: Path, *, publication=None) -> bool:
    from PIL import Image
    from .batch_atlas_packing import _read_uitex, companion_texture
    details = _read_uitex(source)
    if len(details['frames']) != 1:
        raise ValueError(f'单图 UITex 必须只有 1 帧，实际为 {len(details["frames"])} 帧：{source}')
    frame = details['frames'][0]
    x, y, width, height = (frame[key] for key in ('nLeft', 'nTop', 'nWidth', 'nHeight'))
    if width == 0 or height == 0:
        return False
    texture = companion_texture(source, details['header']['tga_filename'])
    if publication:
        publication.watch(texture)
    with Image.open(texture) as image:
        if min(x, y, width, height) < 0 or x + width > image.width or y + height > image.height:
            raise ValueError(f'UITex 第 0 帧超出配套 TGA 尺寸：{source}')
        rgba = image.convert('RGBA').crop((x, y, x + width, y + height))
    output.parent.mkdir(parents=True, exist_ok=True)
    rgba.save(output)
    return True


def previous_icon_meta(existing: Path, *, identities=None) -> dict:
    texture_path = asset_file(existing, '.png')
    texture = identities.read(texture_path) if identities else (
        read_json(asset_file(existing, '.png.meta')) if asset_file(existing, '.png.meta').is_file() else {})
    atlas_path = asset_file(existing, '.plist')
    if not asset_file(existing, '.plist.meta').is_file():
        return texture
    from .frame_mapping import read_frame_mapping
    atlas = identities.read(atlas_path) if identities else read_json(asset_file(existing, '.plist.meta'))
    frames = atlas.get('subMetas', {})
    mapping = read_frame_mapping(existing, frames)
    matches = [name for name, key in mapping.items() if key == (0, None)]
    if len(matches) != 1:
        raise ValueError(f'已有图集不是可唯一映射的第 0 帧，保留原有资源：{existing}')
    texture = copy.deepcopy(texture)
    texture['subMetas'] = {existing.name: copy.deepcopy(frames[matches[0]])}
    return texture


def remove_icon_companions(publication, existing: Path) -> None:
    for suffix in OBSOLETE_SUFFIXES:
        target = asset_file(existing, suffix)
        if target.is_symlink() or target.resolve() != target.absolute():
            raise ValueError(f'旧图集文件指向链接：{target}')
        publication.remove(target)
