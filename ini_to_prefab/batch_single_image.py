"""Stage a standalone Creator texture without the external client tools."""
from __future__ import annotations

import configparser
from pathlib import Path
import shutil
from typing import Callable

from PIL import Image

from .atlas import asset_file
from .creator_atlas import write_meta
from .single_image import IMAGE_EXTENSIONS, image_meta, validate
from .toolkit import read_json
from .workspace import scratch_directory


def _pre_size(source: Path, warn: Callable[[str], None]) -> tuple[int, int] | None:
    cfg = source.with_suffix('.cfg')
    if not cfg.is_file():
        return None
    try:
        settings = configparser.ConfigParser()
        with cfg.open(encoding='utf-8-sig') as stream:
            settings.read_file(stream)
        return settings.getint('PreSize', 'Width'), settings.getint('PreSize', 'Height')
    except (configparser.Error, ValueError, OSError) as exc:
        warn(f'警告：{cfg} 的 PreSize 读取失败（{exc}），按 TGA 实际尺寸输出。')
        return None


def build_image(source: Path, work: Path, existing: Path, *,
                warn: Callable[[str], None] = print, publication=None) -> Path | None:
    """Write PNG and PNG META in work, using existing only to preserve Creator identities."""
    extension = source.suffix.casefold()
    from .icon_single_image import is_single_icon, crop_icon, previous_icon_meta
    icon = is_single_icon(source)
    if extension not in IMAGE_EXTENSIONS and not icon:
        raise ValueError(f'不支持的单图格式：{source}')
    candidate = scratch_directory(work, 'image_') / existing.name
    png = asset_file(candidate, '.png')
    if icon:
        if not crop_icon(source, png, publication=publication):
            return None
        with Image.open(png) as image:
            width, height = image.size
    elif extension == '.png':
        shutil.copyfile(source, png)
        with Image.open(png, formats=['PNG']) as image:
            width, height = image.size
            image.verify()
    else:
        with Image.open(source) as image:
            rgba = image.convert('RGBA')
        size = _pre_size(source, warn) if extension == '.tga' else None
        if size is not None:
            if min(size) <= 0:
                raise ValueError(f'TGA 的 PreSize 尺寸必须为正数：{size[0]} × {size[1]}')
            if size != rgba.size:
                rgba = rgba.resize(size, Image.Resampling.LANCZOS)
        width, height = rgba.size
        rgba.save(png)

    previous = asset_file(existing, '.png.meta')
    old = previous_icon_meta(existing) if icon else read_json(previous) if previous.is_file() else {}
    sub_metas = old.get('subMetas') if isinstance(old, dict) else None
    if isinstance(sub_metas, dict) and len(sub_metas) == 1 and existing.name not in sub_metas:
        previous_name = next(iter(sub_metas))
        if previous_name.casefold() == existing.name.casefold():
            old['subMetas'] = {existing.name: sub_metas[previous_name]}
    write_meta(asset_file(candidate, '.png.meta'), image_meta(candidate, width, height, old))
    validate(candidate)
    return candidate
