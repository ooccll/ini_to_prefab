from __future__ import annotations

import json
import copy
import hashlib
import math
import os
import plistlib
import re
import shutil
import struct
import subprocess
import uuid
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .toolkit import read_ini, read_json, write_json, sha256, verify_tools
from .report_io import ReportStore, write_report
from .visual import BACKGROUND_BLUR_TYPES, image_key
from .atlas import SUFFIXES, asset_file, check_texture_links, publish_atlas, png_size
from .default_paths import (DEFAULT_ASSETS_ROOT, DEFAULT_ATLAS_ASSET_SUBDIR, DEFAULT_ATLAS_ROOT,
                            LEGACY_ATLAS_ASSET_SUBDIR, texture_root_for_atlas)
from .resource_identity import inspect_image_source
from .icon_single_image import installed_icon_base, is_icon_uitex, is_single_icon
from .node_identity import available_child_name, source_node_ids, source_section
from .layout import measured_size, rect_geometry


SPRITE_MATERIAL_UUID = "eca5d2f2-8ef6-41c2-bbe6-f9c79d09c432"
ALIGN = {"TOP": 1, "TOPCENTER": 1, "TOPLEFT": 1 | 8, "TOPRIGHT": 1 | 32,
         "CENTER": 2 | 16, "LEFTCENTER": 2 | 8, "RIGHTCENTER": 2 | 32,
         "BOTTOM": 4, "BOTTOMCENTER": 4, "BOTTOMLEFT": 4 | 8, "BOTTOMRIGHT": 4 | 32,
         "LEFT": 2 | 8, "RIGHT": 2 | 32}

# Default position refresh mode. HD size-following Widgets use ALWAYS.
WIDGET_ALIGN_MODE = 1

# cc.EditBox.InputMode values in the Creator 2.4.9 prefab format.
EDITBOX_ANY = 0
EDITBOX_NUMERIC = 2
EDITBOX_SINGLE_LINE = 6


@dataclass
class ConversionOptions:
    ini_path: Path
    prefab_root: Path
    client_root: Path
    atlas_root: Path | None = None
    merge_tga: Path | None = None
    texture_packer: Path | None = None
    report_path: Path | None = None
    prepare_resources: bool = False
    font_uuid: str | None = None
    visual_assets: dict | None = None
    identity_namespace: str = "legacy-ui"
    work_root: Path | None = None
    texture_root: Path | None = None

    def resolve(self) -> "ConversionOptions":
        self.ini_path = Path(self.ini_path).resolve()
        self.prefab_root = Path(self.prefab_root).resolve()
        self.client_root = Path(self.client_root).resolve()
        if self.atlas_root is None:
            assets = next((p for p in self.prefab_root.parents if p.name.casefold() == 'assets'), self.prefab_root.parent)
            self.atlas_root = DEFAULT_ATLAS_ROOT if assets == DEFAULT_ASSETS_ROOT else assets / DEFAULT_ATLAS_ASSET_SUBDIR
            legacy_root = assets / LEGACY_ATLAS_ASSET_SUBDIR
            if not self.atlas_root.is_dir() and legacy_root.is_dir():
                self.atlas_root = legacy_root
        if self.texture_root is None:
            self.texture_root = texture_root_for_atlas(self.atlas_root)
        self.texture_root = self.texture_root.resolve()
        self.atlas_root = self.atlas_root.resolve()
        if self.merge_tga is None:
            from .toolkit import tool
            self.merge_tga = tool("MergeTgaCli")
        if self.texture_packer is None:
            self.texture_packer = self.client_root.parent / "tools" / "CocosCreator" / "project" / "Tools" / "TexturePacker" / "bin" / "TexturePacker.exe"
        if self.report_path is None:
            self.report_path = self.prefab_root / (self.ini_path.stem + ".conversion.report.json")
        return self


@dataclass
class ConversionResult:
    ok: bool
    prefab_path: Path
    report_path: Path
    report: dict[str, Any]


def _read_gbk(path: Path) -> str:
    return path.read_text(encoding='gb18030')


def parse_ini(path: Path) -> OrderedDict[str, dict[str, str]]:
    return read_ini(path)


def _num(value: str | None, default: float = 0.0) -> float:
    try:
        return float(str(value or "").strip())
    except ValueError:
        return default


def _int(value: str | None, default: int = 0) -> int:
    return int(_num(value, default))


def _bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _literal_text_flag(value):
    try:
        return int(value) != 0
    except (TypeError, ValueError):
        return _bool(value)


def _vec2(x: float, y: float) -> dict[str, Any]:
    return {"__type__": "cc.Vec2", "x": x, "y": y}


def _vec3(x: float, y: float, z: float) -> dict[str, Any]:
    return {"__type__": "cc.Vec3", "x": x, "y": y, "z": z}


def _size(w: float, h: float) -> dict[str, Any]:
    return {"__type__": "cc.Size", "width": w, "height": h}


def _color(r: int, g: int, b: int, a: int = 255) -> dict[str, Any]:
    return {"__type__": "cc.Color", "r": r, "g": g, "b": b, "a": a}


def _trs(x: float, y: float, sx: float = 1.0, sy: float = 1.0, sz: float = 1.0) -> dict[str, Any]:
    return {"__type__": "TypedArray", "ctor": "Float64Array",
            "array": [x, y, 0, 0, 0, 0, 1, sx, sy, sz]}


def _sprite_extension(owner_id: int, *, background_blur: bool = False) -> dict[str, Any]:
    return {
        '__type__': 'cc.SpriteExt', '_name': '', '_objFlags': 0, 'node': {'__id__': owner_id},
        '_enabled': True, 'sync': False, 'flippedX': False, 'flippedY': False,
        'bBackgroundBlur': background_blur, '_id': '',
    }


def _file_id() -> str:
    raw = uuid.uuid4().bytes + uuid.uuid4().bytes
    alphabet = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz+/"
    value = int.from_bytes(raw, "big")
    out = ""
    while value:
        value, rem = divmod(value, len(alphabet))
        out += alphabet[rem]
    return (out or "0")[:22]


def _missing_image_reason(record: dict, frame: int | None) -> str | None:
    if record.get('missingSource'):
        return record.get('missingReason', 'source_missing')
    if frame is not None:
        available = record.get('availableFrames')
        if available is not None and frame in available:
            return None
        frame_count = record.get('sourceFrameCount')
        if frame in record.get('missingFrames', ()) or frame_count is not None and not 0 <= frame < frame_count:
            return 'frame_out_of_range'
        if available is not None and frame not in record.get('emptyFrames', ()):
            return 'target_frame_missing'
    return None


class AtlasResolver:
    def __init__(self, options: ConversionOptions, report: dict[str, Any]):
        self.options = options
        self.report = report
        self.frames: dict[tuple[str, int, int], dict[str, Any]] = {}
        self.source_missing_reasons: dict[str, str | None] = {}
        self.source_catalogs: dict[str, list[dict] | None] = {}
        self.empty_frames: dict[str, set[int]] = {}
        self.diced_sources: dict[str, bool | None] = {}
        self.image_records = {image_key(record['rawPath']): record
                              for record in (options.visual_assets or {}).get('images', {}).values()
                              if record.get('rawPath')}

    def _source_catalog(self, image: str) -> list[dict] | None:
        key = image_key(image)
        if key not in self.source_catalogs:
            from .atlas import frame_catalog
            source = _source_uitex(self.options.client_root, image)
            catalog = None
            if source.suffix.casefold() == '.uitex' and source.is_file():
                catalog = frame_catalog(source, merge_tga=self.options.merge_tga)
            self.source_catalogs[key] = catalog
        return self.source_catalogs[key]

    def missing_image_reason(self, image: str, frame: int | None) -> str | None:
        if image.casefold() == 'fromiconid':
            return None  # KGUI uses Frame as an icon ID for this Image value.
        key = image_key(image)
        record = self.image_records.get(key)
        if record is not None:
            return _missing_image_reason(record, frame)
        if key not in self.source_missing_reasons:
            source = _source_uitex(self.options.client_root, image)
            details = inspect_image_source(source, merge_tga=self.options.merge_tga)
            self.source_missing_reasons[key] = details.get('missingReason')
            if 'source' in details:
                inputs = self.report.setdefault('resourceInputs', {})
                inputs[str(source)] = details['source']
                inputs.update(details.get('sourceTextures', {}))
        if self.source_missing_reasons[key]:
            return self.source_missing_reasons[key]
        if frame is not None and (catalog := self._source_catalog(image)) is not None:
            if not 0 <= frame < len(catalog):
                return 'frame_out_of_range'
        return None

    def is_empty_frame(self, image: str, frame: int) -> bool:
        key = image_key(image)
        if key not in self.empty_frames:
            record = self.image_records.get(key, {})
            if 'emptyFrames' in record:
                empty = record['emptyFrames']
            else:
                empty = [f['index'] for f in self._source_catalog(image) or []
                         if f['width'] == 0 or f['height'] == 0]
            self.empty_frames[key] = set(empty)
        return frame in self.empty_frames[key]

    def source_uitex_is_diced(self, image: str) -> bool | None:
        key = image_key(image)
        if key in self.diced_sources:
            return self.diced_sources[key]
        source = _source_uitex(self.options.client_root, image)
        diced = None
        if source.is_file():
            raw = source.read_bytes()
            self.report.setdefault('resourceInputs', {})[str(source)] = hashlib.sha256(raw).hexdigest()
            if len(raw) >= 88:
                flag, _, _, frame_count = struct.unpack_from('<4I', raw)
                version = flag >> 16
                frame_table_end = 88 + 20 * frame_count
                if (flag & 0xFFFF) == 0x4955 and 0 < frame_count and frame_table_end <= len(raw):
                    if version < 2:
                        diced = False
                    elif version == 2 and frame_table_end + 4 <= len(raw):
                        diced = struct.unpack_from('<i', raw, frame_table_end)[0] != 0
        self.diced_sources[key] = diced
        return diced

    def resolve(self, image: str, frame: int, image_type: int = 0) -> dict[str, Any] | None:
        if (image.casefold() == 'fromiconid' or self.missing_image_reason(image, frame)
                or self.is_empty_frame(image, frame)):
            return None
        key = (image_key(image), frame, image_type)
        if key in self.frames:
            return self.frames[key]
        record = self.image_records.get(image_key(image), {})
        from .single_image import IMAGE_EXTENSIONS, resolve as resolve_image
        source = _source_uitex(self.options.client_root, image)
        if record.get('target'):
            base = Path(record['target'])
            direct = record.get('directImage')
            if direct is None:
                direct = source.suffix.casefold() in IMAGE_EXTENSIONS or is_single_icon(source)
        else:
            try:
                base, direct = _image_output(self.options, image, source)
            except ValueError as exc:
                self.report['warnings'].append({'code': 'image_output_conflict', 'image': image, 'error': str(exc)})
                self.frames[key] = {}
                return None
        if direct:
            try:
                result = resolve_image(base, image_type)
                for suffix in ('.png', '.png.meta'):
                    path = asset_file(base, suffix)
                    self.report.setdefault('resourceInputs', {})[str(path)] = sha256(path)
                self.frames[key] = result
                return result
            except (OSError, ValueError, KeyError) as exc:
                self.report['warnings'].append({'code': 'single_image_invalid', 'image': image, 'error': str(exc)})
                return None
        png, plist, meta = Path(str(base) + ".png"), Path(str(base) + ".plist"), Path(str(base) + ".plist.meta")
        if not (png.is_file() and plist.is_file() and meta.is_file()):
            self.report["warnings"].append({"code": "atlas_missing", "image": image, "frame": frame,
                                             "target": str(base)})
            self.frames[key] = {}
            return None
        try:
            data = check_texture_links(base)
            for resource in [asset_file(base, s) for s in SUFFIXES if asset_file(base, s).is_file()]:
                if not resource.is_file():
                    self.report["warnings"].append({"code": "atlas_texture_meta_missing", "path": str(resource)})
                    continue
                self.report.setdefault("resourceInputs", {})[str(resource)] = sha256(resource)
            from .frame_mapping import read_frame_mapping
            sub = data.get('subMetas', {})
            mapping = read_frame_mapping(base, sub)
            matches = [(name, sub[name]) for name, key in mapping.items() if key == (frame, None)]
            if len(matches) != 1:
                self.report["warnings"].append({"code": "atlas_frame_missing", "image": image, "frame": frame})
                self.frames[key] = {}
                return None
            frame_name, chosen = matches[0]
            result = {
                "uuid": chosen["uuid"],
                "atlas_uuid": data["uuid"],
                "path": str(plist),
                "frame_name": frame_name,
                "width": int(chosen.get("rawWidth", chosen.get("width", 0)) or 0),
                "height": int(chosen.get("rawHeight", chosen.get("height", 0)) or 0),
                "borders": [chosen.get('border' + side, 0) for side in ('Left', 'Right', 'Top', 'Bottom')],
            }
            self.frames[key] = result
            return result
        except (OSError, ValueError, KeyError, IndexError) as exc:
            self.report["warnings"].append({"code": "atlas_meta_invalid", "image": image, "error": str(exc)})
            self.frames[key] = {}
            return None


def _image_relative_path(image: str) -> Path:
    raw = Path(image.replace('\\', '/').lstrip('/'))
    if raw.anchor or '..' in raw.parts:
        raise ValueError(f'Image path escapes its output directory: {image}')
    parts = [part.casefold() for part in raw.parts]
    if parts[:2] == ['ui', 'image']:
        return Path(*raw.parts[2:])
    return raw if parts[:1] == ['ui'] else Path(raw.name)


def _source_uitex(client_root: Path, image: str) -> Path:
    fallback = _image_relative_path(image)
    relative = Path(image.replace('\\', '/').lstrip('/'))
    if len(relative.parts) > 1 and relative.parts[0].casefold() == 'ui':
        return client_root / relative
    return client_root / 'ui/Image' / fallback


def _image_output(options: ConversionOptions, image: str, source: Path) -> tuple[Path, bool]:
    from .single_image import IMAGE_EXTENSIONS
    relative = _image_relative_path(image).with_suffix('')
    atlas = options.atlas_root / relative
    texture = (options.texture_root or texture_root_for_atlas(options.atlas_root)) / relative
    if source.suffix.casefold() in IMAGE_EXTENSIONS:
        return texture, True
    if is_icon_uitex(source):
        installed = installed_icon_base(atlas, texture)
        if installed is not None:
            if installed == texture and any(asset_file(texture, suffix).exists() for suffix in SUFFIXES[2:]):
                raise ValueError(f'独立图片目录内存在同名图集文件：{texture}')
            return installed, installed == texture
        if is_single_icon(source):
            return texture, True
    return atlas, False


def _write_atlas_meta(base: Path, plist_data: dict[str, Any], identity: str) -> None:
    """Create Creator-compatible metadata; source paths never manufacture identity."""
    from .creator_atlas import merge_metas, parse_numbers, write_meta
    width, height = parse_numbers(plist_data["metadata"]["size"], 2)
    texture, atlas = merge_metas(plist_data, width, height, {}, {})
    write_meta(asset_file(base, ".png.meta"), texture)
    write_meta(asset_file(base, ".plist.meta"), atlas)


def prepare_atlases(options: ConversionOptions, sections: OrderedDict[str, dict[str, str]], report: dict[str, Any],
                    *, naming_root: Path | None = None) -> None:
    from .atlas import frame_catalog
    from .official_resources import convert_atlas, report_warnings
    from .single_image import prepare as prepare_image, validate as validate_image
    from .resource_slices import prepare_bundle_slices, slice_requirements
    image_sections = {name: cfg for name, cfg in sections.items() if cfg.get('._WndType') != 'Box'
                      and cfg.get('Image') and cfg['Image'].casefold() != 'fromiconid'}
    images = sorted({cfg['Image'] for cfg in image_sections.values()})
    for image in images:
        uses = [(name, cfg, {}) for name, cfg in image_sections.items() if cfg['Image'] == image]
        source = _source_uitex(options.client_root, image)
        if inspect_image_source(source, merge_tga=options.merge_tga).get('missingReason'):
            report['resources'].append({'image': image, 'source': str(source), 'status': 'missing'})
            continue
        try:
            base, direct = _image_output(options, image, source)
        except ValueError as exc:
            report['warnings'].append({'code': 'image_output_conflict', 'image': image, 'error': str(exc)})
            continue
        if direct and is_single_icon(source):
            try:
                from .publication import Publication
                from .workspace import scratch_directory
                work = scratch_directory(options.work_root, 'icon-publish_')
                publication = Publication(work, work / 'journal', [base.parent])
                staged = work / 'candidate' / base.name
                record = prepare_image(source, staged, options.client_root, work, existing=base,
                                       publication=publication,
                                       image_types=slice_requirements(uses, direct=True).get(0, ()))
                if record['packingStatus'] == 'empty':
                    report['resources'].append(dict(record, image=image, status='empty'))
                    continue
                for suffix in ('.png', '.png.meta'):
                    publication.add(asset_file(staged, suffix), asset_file(base, suffix))
                publication.commit(lambda: validate_image(base))
                record.update(target=str(base), finalTarget=str(base))
                record['outputs'] = [{'path': str(asset_file(base, suffix)), 'sha256': sha256(asset_file(base, suffix))}
                                     for suffix in ('.png', '.png.meta')]
                report['resources'].append(dict(record, image=image, status='generated'))
            except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError) as exc:
                report['warnings'].append({'code': 'icon_generation_failed', 'image': image, 'error': str(exc)})
            continue
        files = [asset_file(base, suffix) for suffix in (('.png', '.png.meta') if direct else SUFFIXES)]
        if all(path.is_file() for path in files):
            try:
                if direct:
                    validate_image(base)
                else:
                    check_texture_links(base)
            except (OSError, ValueError, KeyError) as exc:
                report["warnings"].append({"code": "atlas_bundle_invalid", "image": image, "error": str(exc)})
                continue
            prepare_bundle_slices(base, uses, direct=direct)
            report["resources"].append({"image": image, "status": "reused", "target": str(base)})
            continue
        if any(path.exists() for path in files):
            report["warnings"].append({"code": "atlas_conflict", "image": image, "target": str(base)})
            continue
        try:
            if direct:
                record = prepare_image(source, base, options.client_root, options.work_root or options.prefab_root.parent,
                                       image_types=slice_requirements(uses, direct=True).get(0, ()))
                report.setdefault('converterWarnings', []).extend(record['warnings'])
                report['resources'].append(dict(record, image=image, status='generated'))
                continue
            catalog = frame_catalog(source, merge_tga=options.merge_tga) if source.suffix.lower() == '.uitex' else None
            empty = [f['index'] for f in catalog or [] if f['width'] == 0 or f['height'] == 0]
            converted = convert_atlas(source, options.client_root, options.work_root, catalog=catalog)
            if converted['empty']:
                report['resources'].append({'image': image, 'status': 'empty', 'target': str(base),
                                            'frames': 0, 'sourceFrames': [], 'emptyFrames': empty})
                continue
            staged, plist_data, frames = converted['base'], converted['packed'], converted['cuts']
            report.setdefault('converterWarnings', []).extend(report_warnings(converted['log'], source))
            _write_atlas_meta(staged, plist_data, image)
            publish_atlas(asset_file(staged, ".png"), plist_data,
                read_json(asset_file(staged, ".png.meta")), read_json(asset_file(staged, ".plist.meta")),
                base, options.client_root, work_root=options.work_root,
                prepared_entries=converted['entries'])
            prepare_bundle_slices(base, uses)
            report["resources"].append({"image": image, "status": "generated", "target": str(base),
                                        "frames": len(frames), "sourceFrames": [str(p) for p in frames], "emptyFrames": empty})
        except (OSError, subprocess.SubprocessError, RuntimeError, ValueError, KeyError) as exc:
            report["warnings"].append({"code": "atlas_generation_failed", "image": image, "error": str(exc)})


class PrefabBuilder:
    def __init__(self, root_name: str, sections: OrderedDict[str, dict[str, str]], report: dict[str, Any], resolver: AtlasResolver,
                 strings: dict[str, str] | None = None,
                 font_schemes: dict[int, dict[str, str]] | None = None,
                 font_defs: dict[int, dict[str, str]] | None = None,
                 colors: dict[str, tuple[int, int, int]] | None = None,
                 scroll_specs: dict[str, dict] | None = None, font_uuid: str | None = None, layout_facts: dict | None = None, visual_facts: dict | None = None, visual_assets: dict | None = None,
                 string_tables: dict[int, dict[str, str]] | None = None,
                 lua_referenced_sections: set[str] | None = None,
                 script_scrolls: list[dict] | None = None, script_handle_heights: dict[str, dict] | None = None):
        # Older Python callers can pass script_handle_heights. Only INI fields determine Handle sizing.
        self.root_name = root_name
        self.sections = sections
        self.report = report
        self.resolver = resolver
        self.strings = strings or {}
        self.string_tables = string_tables
        self.lua_referenced_sections = lua_referenced_sections or set()
        self.font_schemes = font_schemes or {}
        self.font_defs = font_defs or {}
        self.colors = colors or {}
        self.scroll_specs = scroll_specs or {}
        self.script_scrolls = script_scrolls or []
        self.font_uuid = font_uuid
        self.layout_facts = layout_facts
        base_snapshot = ((layout_facts or {}).get('snapshots') or [{}])[0]
        self.base_visibility = {node['name']: node.get('visibility', {}) for node in base_snapshot.get('nodes', [])}
        self.visual_facts = visual_facts
        self.visual_assets = visual_assets or {"fonts":{},"images":{}}
        self.position_sections = sections
        self.size_anchors = {}
        capabilities = self.visual_assets.get('hdCapabilities', {})
        if any(capabilities.get(key) for key in ('widgetSizeAnchor', 'widgetFullscreenSize', 'widgetFullscreenPosition')):
            from .hd_size_anchor import separate_size_anchors
            self.position_sections, self.size_anchors = separate_size_anchors(
                sections, report, fullscreen=capabilities.get('widgetFullscreenSize', False),
                node_targets=capabilities.get('widgetSizeAnchor', False),
                fullscreen_position=capabilities.get('widgetFullscreenPosition', False))
        from .hd_anchor_geometry import frame_anchor_offsets
        self.frame_anchor_offsets = (frame_anchor_offsets(sections, layout_facts)
                                     if layout_facts and capabilities.get('crossWidgets') else {})
        self.image_records = {image_key(r['rawPath']): r for r in self.visual_assets.get('images', {}).values()
                              if r.get('rawPath')}
        self.control_groups = {}
        self.control_transparent_origins = {}
        self._reported_missing_images = {
            (w['node'], image_key(w['image']), w.get('frame') if w['reason'] == 'frame_out_of_range' else None)
            for w in report['warnings'] if w['code'] == 'missing_image_reference'
        }
        self.sprite_targets: dict[str,int] = {}
        self.visual_bindings: dict[str,dict] = {}
        self.text_effect_ids: dict[int,list[int]] = {}
        self._layout_unknown: set[str] = set()
        self._unresolved_fonts: set[str] = set()
        self.pending_widgets: list[tuple[int, str, str]] = []
        self._reported_missing_strings: set[str] = set()
        self.objects: list[dict[str, Any]] = []
        self.node_ids: dict[str, int] = {}
        self.component_ids: dict[tuple[str, str], int] = {}
        self.children: dict[str, list[str]] = defaultdict(list)
        self.page_defaults: list[dict] = []
        self.page_groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for owner, cfg in sections.items():
            for key, value in cfg.items():
                if key.startswith("CheckBox_") and value:
                    index = key.split("_", 1)[1]
                    page = cfg.get(f"Page_{index}")
                    if page:
                        self.page_groups[owner].append((value, page))
        for name, cfg in sections.items():
            parent = cfg.get("._Parent")
            if parent in sections:
                self.children[parent].append(name)
        from .hd_layout_arrangement import centered_arrangements
        self.layout_arrangements = centered_arrangements(self)
        from .centered_layout import centered_layouts
        self.centered_layouts = centered_layouts(self)
        from .flex_layout import flex_row_grids
        self.flex_row_grids = flex_row_grids(self)
        self.objects.append({"__type__": "cc.Prefab", "_name": "", "_objFlags": 0, "_native": "",
                            "data": {"__id__": 1}, "optimizationPolicy": 0, "asyncLoadAssets": False,
                            "readonly": False})

    def add(self, obj: dict[str, Any]) -> int:
        self.objects.append(obj)
        return len(self.objects) - 1

    def add_internal_node(self, owner, name, role, parent, width, height, x, y):
        node = {'__type__': 'cc.Node', '_name': name, '_objFlags': 0, '_id': '',
                '_migrationOrigin': {'kind': 'internal', 'owner': owner, 'role': role},
                '_parent': {'__id__': parent}, '_children': [], '_active': True, '_components': [],
                '_opacity': 255, '_color': _color(255, 255, 255), '_contentSize': _size(width, height),
                '_anchorPoint': _vec2(0, 0), '_trs': _trs(x, y), '_eulerAngles': _vec3(0, 0, 0),
                '_skewX': 0, '_skewY': 0, '_is3DNode': False, '_groupIndex': 0, 'groupIndex': 0}
        index = self.add(node)
        info = self.add({'__type__': 'cc.PrefabInfo', 'root': self.objects[0]['data'], 'asset': {'__id__': 0},
                         'fileId': _file_id(), 'sync': False})
        node['_prefab'] = {'__id__': info}
        self.objects[parent]['_children'].append({'__id__': index})
        return index

    def internal_child_name(self, parent_id: int, preferred: str, *, ignore_case=False) -> str:
        parent = self.objects[parent_id]
        siblings = [self.objects[ref['__id__']]['_name'] for ref in parent['_children']]
        # Render children may be created before the source children of this parent.
        siblings.extend(name for name in self.children.get(source_section(parent), ()) if name not in self.node_ids)
        return available_child_name(preferred, siblings, ignore_case=ignore_case)

    def _component(self, name: str, typ: str) -> int | None:
        return self.component_ids.get((name, typ))

    def source_active(self, name: str) -> bool:
        visibility = self.base_visibility.get(name, {})
        # Older snapshots omit the blocker's reason. Current snapshots distinguish
        # hidden nodes from transparent ones, which still participate in layout.
        hidden = (visibility.get('blockingAncestor') == name
                  and visibility.get('paintEligible') is False
                  and visibility.get('reason', 'hidden-state') in ('hidden-state', 'inactive-page'))
        return not (hidden or _bool(self.sections[name].get('LockShowAndHide')))

    def _node_size(self, name: str) -> tuple[float, float]:
        cfg = self.sections[name]
        if self.layout_facts:
            fact = self.layout_facts['nodes'][name]
            size = measured_size(fact)
            if (size is None or fact['status'] != 'final') and name not in self._layout_unknown:
                self._layout_unknown.add(name)
                self.report["warnings"].append({"code":"layout_not_final", "node":name,
                    "status":fact['status']})
            if size is not None:
                return size
        return _num(cfg.get("Width")), _num(cfg.get("Height"))

    def _node_pos(self, name: str, parent_id: int | None, width: float, height: float) -> tuple[float, float]:
        if parent_id is None:
            return 0.0, 0.0
        parent_size = self.objects[parent_id]['_contentSize']
        pw, ph = parent_size['width'], parent_size['height']
        cfg = self.sections[name]
        if self.layout_facts:
            # Measure the offsets in the source snapshot and express them in the emitted parent box.
            geometry = rect_geometry(self.layout_facts["nodes"][name], parent_size=(pw, ph))
            if geometry is not None:return geometry[2:]
        left, top = _num(cfg.get("Left")), _num(cfg.get("Top"))
        return left + width / 2 - pw / 2, ph / 2 - top - height / 2

    def _autosize_single_row_handle(self, name: str, cfg: dict[str, str]) -> bool:
        """Return whether a HandleType=3 AutoSize handle is provably one row.

        Cocos' horizontal Layout can express this subset of KGUI's rich handle
        behavior.  The source layout probe is required: without final child
        rectangles, choosing a horizontal layout would silently turn a
        potentially multi-row handle into a different UI.
        """
        if (cfg.get("._WndType") != "Handle" or _int(cfg.get("HandleType")) != 3
                or not self._layout_resize(cfg) or not self.layout_facts):
            return False
        children = self.children.get(name, [])
        if not children:
            return False
        facts = self.layout_facts.get("nodes", {})
        rects = []
        for child in children:
            child_cfg = self.sections.get(child, {})
            raw_text = child_cfg.get("$Text", "")
            if any(marker in raw_text for marker in ("\n", "\r", r"\n", r"\r")):
                return False
            fact = facts.get(child, {})
            rect = fact.get("rect")
            if fact.get("status") != "final" or not rect:
                return False
            top = float(rect.get("y", 0))
            height = float(rect.get("h", 0))
            if height <= 0:
                # Zero-height children are commonly transparent spacing or
                # placeholder items. Keep them in the prefab, but do not let
                # them invalidate the visible row geometry.
                continue
            rects.append((top, top + height, height))
        if not rects:
            return False
        # Different item heights are vertically centered within the same KGUI
        # row, so their centers need not be identical.  Require the vertical
        # ranges to share the row's common band and keep the center spread
        # within half of the tallest item.  A genuinely stacked second row
        # fails both checks, while the 17px text / 24px image pair used by
        # Handle_LogisticsWeek passes naturally.
        common_top = max(top for top, _, _ in rects)
        common_bottom = min(bottom for _, bottom, _ in rects)
        max_height = max(height for _, _, height in rects)
        if common_bottom < common_top - 1e-5:
            return False
        centers = [(top + bottom) / 2 for top, bottom, _ in rects]
        if max(centers) - min(centers) > max_height / 2 + 1e-5:
            return False
        return True

    def _node(self, name: str, parent_id: int | None, parent_name: str | None) -> int:
        cfg = self.sections[name]
        typ = cfg.get("._WndType", "")
        width, height = self._node_size(name)
        if (typ not in {'Box', 'WndButton'} and (width <= 0 or height <= 0) and
                not (self.layout_facts and measured_size(self.layout_facts['nodes'][name]) is not None)):
            image, frame = cfg.get("Image", ""), _int(cfg.get("Frame"), -1)
            if image and image.casefold() != 'fromiconid' and frame >= 0 and not self._missing_image_reason(image, frame):
                frame_data = self._resolve_frame(name, image, frame)
                if frame_data:
                    if width <= 0:
                        width = float(frame_data.get("width", 0))
                    if height <= 0:
                        height = float(frame_data.get("height", 0))
        x, y = self._node_pos(name, parent_id, width, height)
        centered = self.centered_layouts.get(name, {})
        if centered.get('kind') == 'row':
            width = centered['width']
        active = self.source_active(name)
        if cfg.get('._WndType') == 'WndSFX':
            # InitWndSFX reads normalized Alpha, multiplies by 255 and truncates;
            # KWndSFX::SetAlpha then clamps to the byte range. Item SFX uses bytes.
            alpha = _num(cfg.get('Alpha'), 1)
            if not math.isfinite(alpha):
                self.report['warnings'].append({'code': 'sfx_alpha_invalid', 'node': name,
                                                'sourceAlpha': cfg.get('Alpha'), 'fallback': 255})
                alpha = 1
            opacity = int(max(0, min(1, alpha)) * 255)
        elif typ in {'WndButton', 'WndCheckBox'}:
            # Control Alpha applies only to the state image created by _sprite.
            opacity = 255
        else:
            opacity = _int(cfg.get('Alpha'), 255)
        autosize_single_row = self._autosize_single_row_handle(name, cfg)
        if autosize_single_row:
            # Cocos positions a node by its anchor point.  The source Handle
            # grows to the right from its left edge, so move the serialized
            # position by half its width when changing the X anchor.
            x -= width / 2
        node = {"__type__": "cc.Node", "_name": name, "_objFlags": 0,
                "_migrationOrigin":{"kind":"source","section":name},
                "_parent": {"__id__": parent_id} if parent_id is not None else None,
                "_children": [], "_active": active, "_components": [],
                "_prefab": None, "_opacity": opacity,
                "_color": _color(255, 255, 255, opacity),
                "_contentSize": _size(width, height),
                "_anchorPoint": _vec2(0, 0.5) if autosize_single_row else _vec2(0.5, 0.5),
                "_trs": _trs(x, y), "_eulerAngles": _vec3(0, 0, 0), "_skewX": 0, "_skewY": 0,
                "_is3DNode": False, "_groupIndex": 0, "groupIndex": 0, "_id": ""}
        if autosize_single_row:
            node["_migrationAnchorOverride"] = {"x": 0, "y": 0.5}
        node_id = self.add(node)
        self.node_ids[name] = node_id
        component_ids: list[int] = []
        if typ in {"Image", "Animate", "WndButton", "WndCheckBox"}:
            component_ids.extend(self._sprite(name, node_id, self._icon_sprite_cfg(name, cfg)))
        if typ == "WndButton":
            component_ids.append(self._button(node_id, cfg))
        elif typ in {"WndCheckBox", "WndPage"}:
            component_ids.append(self._toggle(name, node_id, cfg))
            component_ids.append(self._toggle_index(name, node_id))
        elif typ == "Text":
            label_id = self._label(name, node_id, cfg)
            component_ids.append(label_id)
            self.component_ids[name, self.objects[label_id]['__type__']] = label_id
        elif typ == "Shadow":
            from .hd_shadow import shadow_sprite
            shadow = shadow_sprite(self, name, node_id, cfg)
            if shadow is not None:
                component_ids.append(shadow)
        elif typ == "WndEdit":
            edit_components, edit_children = self._editbox(name, node_id, cfg)
            component_ids.extend(edit_components)
            node["_children"].extend({"__id__": child_id} for child_id in edit_children)
        elif typ == "WndScroll" or (typ in {"WndList", "WndTreeList", "WndFlexContainer"} and name in self.scroll_specs):
            component_ids.extend(self._scroll(name, node_id, cfg))
        elif typ in {"WndList", "WndTreeList"} and not _bool(cfg.get('AutoLength')):
            self.report["warnings"].append({"code": "container_mapping_requires_decision", "node": name, "type": typ})
        elif typ in {"WndSFX", "SFX"}:
            component_ids.append(self._sfx(name, node_id, cfg))
        elif typ == "WndScene":
            component_ids.append(self._miniscene(name, node_id, cfg))
        elif typ in {"WndMovie"}:
            component_ids.append(self._video(name, node_id))
        elif typ in {"WndWebCef", "WndWebView2", "WndWebPage"}:
            component_ids.append(self._webview(name, node_id, cfg))
        elif typ in {"Mask", "WndMask"}:
            component_ids.append(self._mask(name, node_id, cfg))
        auto_layout = self._auto_layout(name, node_id, cfg)
        if auto_layout is not None:
            component_ids.append(auto_layout)
        margins = self.flex_row_grids.get(parent_name, {}).get('_cellMargins', {}).get(name)
        if margins:
            component_ids.append(self.add({
                '__type__': 'cc.LayoutCellMargin', '_name': '', '_objFlags': 0, '_id': '',
                'node': {'__id__': node_id}, '_enabled': True,
                **{'_N$margin' + edge: value for edge, value in margins.items()},
            }))
        widget = self._widget(name, node_id, parent_name, self.position_sections[name])
        if widget is not None:
            component_ids.append(widget)
        component_ids.extend(self.text_effect_ids.get(node_id,[]))
        from .item_events import add_item_button
        add_item_button(self, name, node_id, component_ids)
        node["_components"] = [{"__id__": cid} for cid in component_ids]
        if typ == "WndButton" and self.visual_assets.get("hdCapabilities", {}).get("buttonTouch"):
            from .hd_controls import button_extension
            button_extension(self, node_id)
        for child in self.children.get(name, []):
            child_id = self._node(child, node_id, name)
            node["_children"].append({"__id__": child_id})
        prefab_id = self.add({"__type__": "cc.PrefabInfo", "root": {"__id__": 1}, "asset": {"__id__": 0},
                              "fileId": _file_id(), "sync": False})
        node["_prefab"] = {"__id__": prefab_id}
        return node_id

    def _icon_sprite_cfg(self, name: str, cfg: dict[str, str]) -> dict[str, str]:
        from .visual import icon_reference, path_key
        fact = (self.visual_facts or {}).get('nodes', {}).get(name, {})
        icon = icon_reference(cfg, fact)
        if icon is None:
            return cfg
        resolved_path, frame, icon_id = icon
        if resolved_path:
            record = self.visual_assets.get('images', {}).get(path_key(resolved_path))
            if record:
                return dict(cfg, Image=record['rawPath'], Frame=str(frame))
            options = getattr(self.resolver, 'options', None)
            if options is not None:
                resolved = Path(resolved_path).resolve()
                if not resolved.is_relative_to(options.client_root.resolve()):
                    raise ValueError('resolved icon is outside source client')
                raw = resolved.relative_to(options.client_root.resolve()).as_posix()
                return dict(cfg, Image=raw, Frame=str(frame))
        if icon_id > 0 and not resolved_path:
            self._warn_missing_image(name, cfg['Image'], None, 'icon_unresolved', icon_id=icon_id)
        return cfg

    def _is_empty_frame(self, image: str, frame: int) -> bool:
        record = self.image_records.get(image_key(image), {})
        if 'emptyFrames' in record:
            return frame in record['emptyFrames']
        return getattr(self.resolver, 'is_empty_frame', lambda *_: False)(image, frame)

    def _missing_image_reason(self, image: str, frame: int | None) -> str | None:
        record = self.image_records.get(image_key(image))
        if record is not None:
            return _missing_image_reason(record, frame)
        return getattr(self.resolver, 'missing_image_reason', lambda *_: None)(image, frame)

    def _warn_missing_image(self, name: str, image: str, frame: int | None, reason: str,
                            *, icon_id: int | None = None) -> None:
        key = (name, image_key(image), frame if reason in {'frame_out_of_range', 'target_frame_missing'} else None)
        if key not in self._reported_missing_images:
            self._reported_missing_images.add(key)
            warning = {'code': 'missing_image_reference', 'node': name, 'image': image, 'reason': reason}
            if frame is not None:
                warning['frame'] = frame
            if icon_id is not None:
                warning['iconId'] = icon_id
            self.report['warnings'].append(warning)

    def _resolve_frame(self, name: str, image: str, frame: int, image_type: int = 0):
        reason = self._missing_image_reason(image, frame)
        if reason:
            self._warn_missing_image(name, image, frame, reason)
            return None
        if self._is_empty_frame(image, frame):
            warning = {'code': 'atlas_empty_frame', 'node': name, 'image': image, 'frame': frame,
                       'reason': 'Source frame has zero dimensions; SpriteFrame is null'}
            if warning not in self.report['warnings']:
                self.report['warnings'].append(warning)
            return None
        return self.resolver.resolve(image, frame, image_type) if image_type else self.resolver.resolve(image, frame)

    def _control_image_groups(self, image: str):
        from .single_image import IMAGE_EXTENSIONS
        from .visual import animation_groups

        key = image_key(image)
        if key in self.control_groups:
            return self.control_groups[key]
        record = self.image_records.get(key, {})
        options = getattr(self.resolver, 'options', None)
        groups, reason = {}, None
        if record.get('directImage') or Path(image).suffix.casefold() in IMAGE_EXTENSIONS:
            reason = 'Standalone image has no animation groups'
        elif 'groups' in record:
            groups = {int(k): v for k, v in record['groups'].items()}
        else:
            source = Path(record['source']) if record.get('source') else (
                _source_uitex(options.client_root, image) if options is not None else None)
            if source is None or source.suffix.casefold() != '.uitex' or not source.is_file():
                reason = 'Source UITex animation groups unavailable'
            else:
                digest = sha256(source)
                self.report.setdefault('resourceInputs', {})[str(source)] = digest
                try:
                    groups = animation_groups(source, merge_tga=getattr(options, 'merge_tga', None))
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    reason = str(exc)
                if sha256(source) != digest:
                    raise RuntimeError(f'UITex changed while resolving control image groups: {source}')
        self.control_groups[key] = (groups, reason)
        return self.control_groups[key]

    def _sprite(self, name: str, node_id: int, cfg: dict[str, str]) -> list[int]:
        kind = cfg.get('._WndType')
        is_button = kind == 'WndButton'
        image = cfg.get('Image', '')
        frame = -1 if is_button else _int(cfg.get('Frame'), -1)
        capabilities = self.visual_assets.get('hdCapabilities', {})
        separate_control_sprite = kind in {'WndButton', 'WndCheckBox'}
        fact=self.visual_facts["nodes"].get(name,{}) if self.visual_facts else {}
        resource=fact.get("resource",{})
        image_type=_int(str(resource.get("imageType",cfg.get("ImageType","0"))))
        background_blur = image_type in BACKGROUND_BLUR_TYPES
        sliced_blur = background_blur and image_type != 16
        states=self._visual_states(name,cfg)
        if states.get("normal"):frame=states["normal"][0]["frame_index"]
        if kind == 'Animate':
            self.visual_bindings[name] = {"defaultFrames": states.get("normal", []), "playbackImplemented": False}
            if resource.get('frameKnown') and resource.get('selectedFrame') is not None:
                frame = int(resource['selectedFrame'])
        data = None
        if image and image.casefold() != 'fromiconid':
            if frame >= 0 or frame < -1 and self._missing_image_reason(image, frame) == 'frame_out_of_range':
                data = self._resolve_frame(name, image, frame, image_type)
            elif (reason := self._missing_image_reason(image, None)):
                self._warn_missing_image(name, image, None, reason)
        has_sprite = not is_button or any(states.values())
        native_blur = False
        separate_blur_sprite = False
        from .item_events import MOUSE_EVENTS, event_mask
        separate_alpha_sprite = (cfg.get('._WndType') == 'Image' and _int(cfg.get('CommonAlpha'))
                                 and capabilities.get('globalAlpha') and
                                 (event_mask(cfg.get('EventID')) & MOUSE_EVENTS or self.children.get(name)))
        blur_note = None
        if background_blur and has_sprite:
            native_blur, blur_note = self._background_blur_support(image_type, cfg, data, capabilities)
            if not native_blur:
                self.report['warnings'].append({'code': 'sprite_mode_partial', 'node': name,
                                                'imageType': image_type, 'reason': blur_note})
            else:
                # The exporter serializes a node with a button as a Button.
                # Give an interactive Image its own Sprite render node.
                separate_blur_sprite = bool(event_mask(cfg.get('EventID')) & MOUSE_EVENTS)
        owner_id=node_id
        # A distinct background paint rectangle needs an internal renderer, while the original node keeps the hit rectangle.
        paint=resource.get("stablePaintRect");fact_rect=self.layout_facts["nodes"].get(name,{}).get("rect") if self.layout_facts else None
        # A negative state group lets ini_render derive its paint rectangle from Frame.
        rebuild_button_paint = is_button and _int(resource.get('group'), 0) < 0
        image_only_transform = image_type in {6,7,8,9}
        transformed = False
        current = name
        while current in self.sections:
            ancestor = self.sections[current]
            if (_num(ancestor.get('PivotScaleX'),1)!=1 or _num(ancestor.get('PivotScaleY'),1)!=1
                    or _num(ancestor.get('PivotRotate'))!=0):
                transformed = True; break
            current = ancestor.get('._Parent')
        # Filled/rotated paint bounds have already been cropped/transformed by
        # the source renderer. Reconstruct their uncropped drawing rectangle.
        if (image_type in {1,2,3,4,6,7,8,9} or transformed or separate_blur_sprite or separate_alpha_sprite or
                rebuild_button_paint or (separate_control_sprite and not (paint and fact_rect))):
            w,h = self.objects[node_id]['_contentSize']['width'], self.objects[node_id]['_contentSize']['height']
            base = fact_rect or {'x':0, 'y':0, 'w':w, 'h':h}
            paint = dict(base)
            if separate_control_sprite:
                paint.update(x=base['x']+_num(cfg.get('ImageRelX')), y=base['y']+_num(cfg.get('ImageRelY')),
                    w=_num(cfg.get('ImageWidth')) if _num(cfg.get('ImageWidth'))>0 else w,
                    h=_num(cfg.get('ImageHeight')) if _num(cfg.get('ImageHeight'))>0 else h)
            fact_rect = base
        if separate_control_sprite or separate_blur_sprite or separate_alpha_sprite or image_only_transform:
            child=copy.deepcopy(self.objects[node_id])
            child["_name"] = self.internal_child_name(node_id, "Image_Bg")
            child["_parent"]={"__id__":node_id};child["_children"]=[];child["_components"]=[]
            child["_migrationOrigin"]={"kind":"internal","owner":name,"role":"background"}
            child["_contentSize"]=_size(paint["w"],paint["h"])
            child["_trs"]=_trs(paint["x"]+paint["w"]/2-fact_rect["x"]-fact_rect["w"]/2,
                                fact_rect["y"]+fact_rect["h"]/2-paint["y"]-paint["h"]/2)
            child["_active"] = True
            child["_opacity"] = _int(cfg.get("Alpha"), 255) if separate_control_sprite else 255
            child["_color"] = _color(255, 255, 255, child["_opacity"])
            if image_only_transform:
                if image_type in {8,9}: child['_trs']['array'][7] = -1
                if image_type in {7,9}: child['_trs']['array'][8] = -1
                if image_type == 6:
                    angle = -_num(cfg.get('ImagePercent'), 1)
                    child['_trs']['array'][5:7] = [math.sin(angle/2), math.cos(angle/2)]
                    child['_eulerAngles']['z'] = math.degrees(angle)
            owner_id=self.add(child)
            info=self.add({"__type__":"cc.PrefabInfo","root":{"__id__":1},"asset":{"__id__":0},"fileId":_file_id(),"sync":False})
            child["_prefab"]={"__id__":info}
            self.objects[node_id]["_children"].append({"__id__":owner_id})
        self.sprite_targets[name]=owner_id
        if not has_sprite:
            return []
        obj = self._sprite_object(owner_id, data, 1 if image_type in {10,11,12,17,18,19} else 0)
        if image_type in {1,2,3,4}:
            percent=max(0,min(1,_num(cfg.get('AnimatePercent',cfg.get('ImagePercent')),1)))
            obj.update(_type=3,_fillType=0 if image_type in {1,2} else 1,
                       _fillStart=1-percent if image_type in {2,3} else 0,_fillRange=percent)
        if image_type in {5,13,14,15} or image_type not in range(20):
            self.report['warnings'].append({'code':'sprite_mode_partial','node':name,'imageType':image_type,
                'reason':'Radial timer or unknown mode has no verified equivalent native configuration'})
        limitations = [blur_note] if native_blur and blur_note else []
        if data and image_type in {10,11,12,17,18,19}:
            from .visual import slice_borders
            width, height = data.get('width', 0), data.get('height', 0)
            expected = slice_borders(width, height, image_type)
            actual = data.get('borders')
            if native_blur and sliced_blur:
                if actual is None:
                    limitations.append('Target SpriteFrame slice borders could not be verified')
                elif tuple(actual) != expected:
                    self.report['warnings'].append({
                        'code': 'sprite_slice_borders_mismatch', 'node': name, 'imageType': image_type,
                        'expectedBorders': list(expected), 'actualBorders': list(actual),
                        'reason': 'Shared SpriteFrame borders differ from the requested slice geometry',
                    })
            l, r, t, b = actual if actual is not None else expected
            size=self.objects[owner_id]['_contentSize']
            # KGUI clamps each sliced edge to a third of the target size before
            # Cocos starts compressing the pair of fixed SpriteFrame borders.
            source_clamps_edges = native_blur and sliced_blur and not blur_note and (
                (image_type in (17, 18) and size['width'] < width) or
                (image_type in (17, 19) and size['height'] < height))
            below_fixed_borders = size['width'] < l + r or size['height'] < t + b
            if below_fixed_borders or source_clamps_edges:
                self.report['warnings'].append({'code':'nine_slice_small_target_review','node':name,
                    'reason': ('Target smaller than fixed slice borders; Cocos and KGUI corner compression can differ'
                               if below_fixed_borders else
                               'KGUI starts compressing slice edges below the source frame size')})
        component_ids = [self.add(obj)]
        if native_blur:
            component_ids.append(self.add(_sprite_extension(owner_id, background_blur=True)))
            self.visual_bindings.setdefault(name, {})['backgroundBlur'] = {
                'imageType': image_type, 'targetNode': self.objects[owner_id]['_name'], 'enabled': True,
            }
            if _int(cfg.get('Gray')):
                limitations.append('Gray grayscale rendering')
            if _int(cfg.get('CommonAlpha')) and not capabilities.get('globalAlpha'):
                limitations.append('CommonAlpha global opacity')
            if separate_blur_sprite and cfg.get('StretchAnchorDst') and name not in self.size_anchors:
                limitations.append('render child stretch after initial HD Widget alignment')
            if limitations:
                self.report['warnings'].append({
                    'code': 'sprite_mode_partial', 'node': name, 'imageType': image_type,
                    'reason': 'Background blur is mapped with the listed source behavior differences',
                    'limitations': limitations,
                })
        if separate_blur_sprite or separate_alpha_sprite:
            component_ids.append(self._content_widget(owner_id))
        if owner_id!=node_id:
            self.objects[owner_id]["_components"].extend({"__id__": cid} for cid in component_ids)
            return []
        return component_ids

    def _sprite_object(self, node_id: int, frame: dict | None, sprite_type: int = 0) -> dict:
        return {"__type__": "cc.Sprite", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                "_enabled": True, "_materials": [{"__uuid__": SPRITE_MATERIAL_UUID}], "_srcBlendFactor": 770,
                "_dstBlendFactor": 771, "_spriteFrame": self._frame_reference(frame),
                "_type": sprite_type, "_sizeMode": 0, "_fillType": 0, "_fillCenter": _vec2(0, 0),
                "_fillStart": 0, "_fillRange": 0, "_isTrimmedMode": False,
                "_atlas": {"__uuid__": frame["atlas_uuid"]} if frame and frame.get("atlas_uuid") else None,
                "_id": ""}

    def _background_blur_support(self, image_type: int, cfg: dict[str, str], data: dict | None,
                                 capabilities: dict) -> tuple[bool, str | None]:
        if cfg.get('._WndType') != 'Image':
            return False, f'ImageType={image_type} is only verified for KGUI Image items'
        if not capabilities.get('spriteBackgroundBlur'):
            return False, 'Target SpriteExt or exporter does not support realtime background blur'
        if not data or data.get('width', 0) <= 0 or data.get('height', 0) <= 0:
            return False, 'Background blur requires a resolved, nonempty SpriteFrame'
        image = cfg.get('Image', '')
        if Path(image).suffix.casefold() != '.uitex':
            if image_type != 16:
                return True, 'KGUI builds no slice geometry for a direct texture; the target uses Sliced'
            return True, None
        diced = self.resolver.source_uitex_is_diced(image)
        if diced is None:
            return image_type != 16, 'Source UITex drawing mode could not be verified'
        if diced and image_type == 16:
            return False, 'Source UITex is diced and KGUI draws type 16 without blur'
        if diced:
            return True, 'KGUI blurs diced UITex blocks in proportion to the frame; the Sliced mask can differ'
        return True, None

    def label_font_uuid(self, cfg, metadata):
        from .visual import path_key
        fonts = self.visual_assets.get('fonts', {})
        record = fonts.get(path_key(metadata['fontPath'])) if metadata.get('fontPath') else None
        style = self.visual_assets.get('fontStyles', {}).get(cfg.get('FontScheme', '0'), {})
        return record['uuid'] if record else (style.get('fontUuid') or self.font_uuid
                                              or self.visual_assets.get('fallbackFont', {}).get('uuid'))

    def _label(self, name: str, node_id: int, cfg: dict[str, str], *, use_visual=True) -> int:
        font_size, text_color = self._text_style(cfg)
        metadata=self.visual_facts["nodes"].get(name,{}).get("text",{}) if self.visual_facts and use_visual else {}
        text = metadata['resolved'] if cfg.get('._WndType')=='Text' and 'resolved' in metadata else self._text_value(cfg, '$Text')
        target_font = self.label_font_uuid(cfg, metadata)
        if not target_font and self.visual_assets.get('fontPolicy') == 'existing-or-fzht':
            raise ValueError(f'font_mapping_unresolved: {name}: 缺少有效 Cocos 字体或 fzht_GBK.TTF')
        source_text_metadata = bool(metadata)
        if not metadata:
            style = self.visual_assets.get('fontStyles', {}).get(cfg.get('FontScheme', '0'), {})
            if style:
                target_font = style.get('fontUuid') or target_font
                font_size = style['fontSize']
                if not cfg.get('FontColor'): text_color = tuple(style['color'][:3])
                metadata = {'fontSize': font_size, 'color': [*text_color, 255],
                    'stroke': style.get('stroke', 0), 'shadow': style.get('shadow', 0),
                    'strokeColor': [*style.get('strokeColor', [0,0,0])[:3], 255],
                    'shadowColor': [*style.get('shadowColor', [0,0,0])[:3], 255]}
        if metadata:
            font_size=metadata["fontSize"];text_color=tuple(metadata["color"][:3])
            if cfg.get("._WndType")=="Text" and source_text_metadata:
                text=metadata["resolved"]
                literal = _literal_text_flag(cfg.get("OrgText"))
                if literal and cfg.get("OrgText") != "1":
                    text = cfg.get('$Text', '')
                if metadata.get("raw") and not metadata.get("found") and not literal:
                    self.report["warnings"].append({"code":"string_missing","node":name,"source":metadata.get("source"),"key":metadata.get("lookupKey")})
        scheme = cfg.get("FontScheme", "")
        spacing_scale = max(0,_num(self.font_schemes.get(_int(scheme),{}).get('FontScale'),
            self.visual_assets.get('fontStyles',{}).get(scheme,{}).get('fontScale',1)))
        if target_font is None and scheme not in self._unresolved_fonts:
            self._unresolved_fonts.add(scheme)
            self.report["warnings"].append({"code": "font_mapping_unresolved", "fontScheme": scheme,
                                            "fallback": "no valid Cocos font or fzht_GBK.TTF"})
        row_spacing = _int(cfg.get('RowSpacing'))
        obj = {"__type__": "cc.Label", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                "_enabled": True, "_materials": [{"__uuid__": SPRITE_MATERIAL_UUID}], "_srcBlendFactor": 770,
                "_dstBlendFactor": 771, "_string": text, "_N$string": text,
               "_fontSize": font_size, "_lineHeight": font_size + row_spacing, "_enableWrapText": bool(metadata.get("multiLine",_bool(cfg.get("MultiLine")))),
               "_clampSize": 0, "_N$file": {"__uuid__": target_font} if target_font else None, "_isSystemFontUsed": target_font is None,
               "_spacingX": math.floor(_num(cfg.get('FontSpacing'))*spacing_scale+.5), "_batchAsBitmap": False, "_styleFlags": 0,
               "_underlineHeight": 0, "_N$horizontalAlign": _int(cfg.get("HAlign")),
               "_N$verticalAlign": _int(cfg.get("VAlign")), "_N$fontFamily": "Arial",
               "_N$overflow": 0 if cfg.get('._WndType') == 'Text' and _bool(cfg.get('ShowAll'), True) else 1,
               "_N$cacheMode": 0, "_id": ""}
        # In a Flex row the Label's node size is the item's wrapping footprint.
        # KItemText::Init uses AutoSize for measurement independently of ShowAll.
        if cfg.get('._WndType') == 'Text' and cfg.get('._Parent') in self.flex_row_grids:
            if self._layout_resize(cfg):
                obj['_N$overflow'] = 0
            elif _num(cfg.get('Width')) > 0 and _num(cfg.get('Height')) > 0:
                obj['_N$overflow'] = 1
                if _bool(cfg.get('ShowAll'), True):
                    self.report['warnings'].append({'code': 'flex_label_clamp', 'node': name,
                        'reason': 'Label 使用固定文本框参与换行，超出文本框的文字会被裁剪。'})
        if obj['_N$overflow'] == 0: obj['_enableWrapText'] = False
        # Cocos Label stores text color on the node. The parent node already
        # carries alpha; set RGB here without changing its alpha.
        owner = self.objects[node_id]
        owner["_color"] = _color(*text_color, owner.get("_opacity", 255))
        localization, rich = self._localized_text(name, node_id, cfg, text, metadata, obj)
        if rich:
            self.text_effect_ids[node_id] = [self.add(localization)]
            return self.add(rich)
        from .hd_label_layout import bind_explicit_label_auto_size, source_vertical
        has_markup = bool(metadata and re.search(r'<[^>]+>', text))
        special_layout = has_markup or source_vertical(self, cfg, metadata)
        if has_markup:
            self.report['warnings'].append({'code': 'text_special_layout_requires_adapter', 'node': name})
        elif not special_layout and self.visual_bindings.get(name, {}).get('richTextSize', {}).get('mapped') is not False:
            bind_explicit_label_auto_size(self, name, cfg, obj)
        if (cfg.get('._WndType') == 'Text' and self._layout_resize(cfg) and obj['_N$overflow'] == 0
                and target_font and not special_layout and metadata.get('measurementKnown')
                and metadata.get('resolved') == text):
            line_count = metadata.get('lineCount') or 0
            row_height = _num((metadata.get('naturalRect') or {}).get('h'))
            if (line_count == 1 and '\n' not in text and '\r' not in text
                    and math.isfinite(row_height) and row_height > 0):
                # The measured row excludes effects. Creator adds outline padding itself.
                obj['_lineHeight'] = math.ceil(row_height)
                if metadata.get('stroke', 0) > 0:
                    self.report['warnings'].append({
                        'code': 'text_autosize_outline_padding', 'node': name, 'lineHeight': obj['_lineHeight'],
                        'outlineWidth': metadata['stroke'], 'reason': 'Creator 将描边留边计入节点的自动高度。',
                    })
            elif line_count > 1 and row_spacing and '\n' in text:
                self.report['warnings'].append({
                    'code': 'text_autosize_row_spacing_partial', 'node': name, 'rowSpacing': row_spacing,
                    'lineCount': line_count, 'lineHeight': obj['_lineHeight'],
                    'reason': 'Creator 使用同一个行高计算行间距离和总高，无法同时还原这两项。',
                })
        from .hd_fonts import label_extension
        extension = label_extension(self, name, node_id, cfg, obj, metadata)
        effects = []
        # Creator applies both effects from a bound scheme.
        if extension is None or extension['fontSchemeId'] < 0:
            if metadata.get('stroke', 0) > 0:
                color = metadata['strokeColor']
                effects.append(self.add({
                    '__type__': 'cc.LabelOutline', '_name': '', '_objFlags': 0, 'node': {'__id__': node_id},
                    '_enabled': True, '_color': _color(*color[:3], color[3]), '_width': metadata['stroke'], '_id': '',
                }))
            if metadata.get('shadow', 0) > 0:
                color = metadata['shadowColor']
                effects.append(self.add({
                    '__type__': 'cc.LabelShadow', '_name': '', '_objFlags': 0, 'node': {'__id__': node_id},
                    '_enabled': True, '_color': _color(*color[:3], color[3]),
                    '_offset': _vec2(metadata['shadow'], -metadata['shadow']), '_blur': 0, '_id': '',
                }))
        if extension:
            effects.append(self.add(extension))
        if localization:
            effects.append(self.add(localization))
        self.text_effect_ids[node_id]=effects
        return self.add(obj)

    def _localized_text(self, name, node_id, cfg, text, metadata, label):
        catalog = self.visual_assets.get('localization')
        if (catalog is None or not self.visual_assets.get('hdCapabilities', {}).get('localization', True)
                or cfg.get('._WndType') != 'Text'):
            return None, None
        from .hd_localization import localization_request
        request = localization_request(self.sections[self.root_name], cfg, Path(catalog['clientRoot']))
        if request is None:
            return None, None
        table = catalog.get('tables', {}).get(request.get('tablePath'), {})
        entry = table.get('entries', {}).get(request['key'], {})
        reason = request.get('reason') or entry.get('reason') or table.get('reason')
        if not reason and metadata.get('found') is False:
            reason = 'Source text probe did not resolve this table key'
        rich = None
        raw = entry.get('value', '')
        markup = re.search(r'<[^>]+>', raw)
        if not reason and markup:
            try:
                if (not self.visual_assets.get('hdCapabilities', {}).get('richLocalization') or
                        not _literal_text_flag(cfg.get('RichText', '1'))):
                    raise ValueError('源富文本开关关闭或目标未支持 RichText 词条')
                from .hd_rich_text import localized_rich_text
                rich, reason = localized_rich_text(self, name, cfg, label, metadata, raw)
            except ValueError as exc:
                reason = str(exc)
        elif not reason and entry.get('value') != text:
            reason = 'Target base text does not match the generated Label'
        table_path = table.get('tablePath', request.get('tablePath'))
        binding = dict(request, tablePath=table_path, mapped=not bool(reason))
        if markup:
            binding.update(sourceValue=raw, richText=cfg.get('RichText', '1'), renderer='cc.RichText' if rich else 'cc.Label')
        self.visual_bindings.setdefault(name, {})['localization'] = binding
        if reason:
            binding['reason'] = reason
            self.report['warnings'].append({'code': 'hd_localization_static', 'node': name, **binding})
            return None, None
        return {'__type__': 'cc.Localization', '_name': '', '_objFlags': 0, '_enabled': True,
                'node': {'__id__': node_id}, 'tablePath': table_path, 'key': request['key'], '_id': ''}, rich

    def _text_style(self, cfg: dict[str, str]) -> tuple[int, tuple[int, int, int]]:
        scheme = self.font_schemes.get(_int(cfg.get("FontScheme")), {})
        font_id = _int(scheme.get("FontID"))
        font = self.font_defs.get(font_id, {})
        size = max(1, round(_num(font.get('Size'),20) * max(0,_num(scheme.get('FontScale'),1))))
        color_name = cfg.get("FontColor") or scheme.get("Color", "white")
        rgb = self.colors.get(color_name.lower(), self.colors.get("white", (240, 240, 240)))
        return size, rgb

    def _text_value(self, cfg: dict[str, str], key: str) -> str:
        raw = cfg.get(key, "")
        if not raw or _literal_text_flag(cfg.get("OrgText")):
            return raw
        table = self.string_tables.get(_int(cfg.get('TableType')), {}) if self.string_tables is not None else self.strings
        value = table.get(raw)
        if value is None:
            if raw not in self._reported_missing_strings:
                self.report["warnings"].append({"code": "string_missing", "key": raw})
                self._reported_missing_strings.add(raw)
            return raw
        # Legacy string tables can contain rich-text tags. Keep the source text
        # intact for RichText-capable consumers; plain labels still show it.
        return value

    def _visual_states(self,name: str,cfg: dict, checked: bool | None = None) -> dict:
        if not cfg.get("Image"):return {}
        from .visual import resource_frames
        image=cfg.get("Image","")
        record=self.image_records.get(image_key(image))
        from .single_image import IMAGE_EXTENSIONS
        if (record and record.get("directImage")) or Path(image).suffix.lower() in IMAGE_EXTENSIONS:
            return {"normal":[{"frame_index":0,"interval_ms":0}]}
        if cfg.get('._WndType') == 'WndButton':
            groups, _ = self._control_image_groups(image)
        else:
            groups={int(k):v for k,v in record.get("groups", {}).items()} if record else {}
        fact = (self.visual_facts or {}).get("nodes", {}).get(name,{})
        if checked is None:
            return resource_frames(cfg, fact, groups, checkbox_defaults=self.visual_assets.get('hdCapabilities', {}).get('toggleImages', False))
        state = dict(fact.get("state", {}), checked=checked)
        states = resource_frames(cfg, dict(fact, state=state), groups)
        prefix = "checked" if checked else "unchecked"
        for key, target in [(prefix + "_disabled", "disabled"),
                            ("hover_" + prefix + ("_disabled" if state.get("disabled") else ""), "hover")]:
            if key in states:
                states[target] = states[key]
        return states

    def _button(self, node_id: int, cfg: dict[str, str], *, hit_only=False) -> int:
        name = source_section(self.objects[node_id])
        transition = 0 if hit_only else 2
        target = None if hit_only else {"__id__": self.sprite_targets.get(name, node_id)}
        component_id=self.add({"__type__": "cc.Button", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "_normalMaterial": None, "_grayMaterial": None, "duration": 0.1,
                         "zoomScale": 1, "clickEvents": [], "_N$interactable": self._interactable(name, cfg, "ButtonDisable"),
                         "_N$enableAutoGrayEffect": False, "_N$transition": transition, "transition": transition,
                         "_N$normalColor": _color(230, 230, 230), "_N$pressedColor": _color(200, 200, 200),
                         "_N$hoverColor": _color(255, 255, 255), "_N$disabledColor": _color(120, 120, 120, 200),
                         "_N$normalSprite": None, "_N$pressedSprite": None, "pressedSprite": None,
                         "_N$hoverSprite": None, "hoverSprite": None, "_N$disabledSprite": None,
                         "_N$target": target, "_id": ""})
        if not hit_only:
            self._apply_button_visual(name, cfg, component_id)
        return component_id

    def _interactable(self, name: str | None, cfg: dict, key: str) -> bool:
        state = (self.visual_facts or {}).get("nodes", {}).get(name, {}).get("state", {})
        return not (_bool(cfg.get(key)) or _bool(cfg.get("Disable")) or bool(state.get("disabled", False)))

    def _frame_reference(self, data: dict | None):
        if not data:
            return None
        if 'embeddedFrame' in data:
            return copy.deepcopy(data['embeddedFrame'])
        return {'__uuid__': data['uuid']}

    def _apply_button_visual(self,name: str,cfg: dict,component_id: int, checked: bool | None = None) -> None:
        node_id=self.node_ids[name]
        if cfg.get("._WndType") not in {"WndButton","WndCheckBox"}:return
        if cfg.get('._WndType') == 'WndCheckBox' and self.visual_assets.get('hdCapabilities', {}).get('toggleImages'):
            return  # Resolve both sets of sprites once the initial page and checked state are known.
        if self.visual_facts:
            component=self.objects[component_id];states=self._visual_states(name,cfg,checked)
            component["_N$transition"]=2;component["transition"]=2
            fact=self.visual_facts["nodes"].get(name,{})
            image_type=int(fact.get("resource",{}).get("imageType",cfg.get("ImageType","0")))
            from .hd_toggle_images import transparent_button_groups
            transparent_groups = transparent_button_groups(self, cfg, states, image_type)
            transparent_frame = self.visual_assets.get('transparentPageFrame')
            if checked is not None:
                for field in ("_N$normalSprite", "_N$hoverSprite", "_N$pressedSprite", "_N$disabledSprite"):
                    component[field] = None
            mapped={}
            for state,field in [("normal","_N$normalSprite"),("hover","_N$hoverSprite"),("pressed","_N$pressedSprite"),("disabled","_N$disabledSprite")]:
                frames=states.get(state)
                if not frames:
                    if state in transparent_groups:
                        component[field] = {'__uuid__': transparent_frame['uuid']}
                    elif state in states:
                        self.report["warnings"].append({"code":"button_state_group_unresolved","node":name,"state":state})
                    continue
                sequence=[]
                first_reference = None
                for frame in frames:
                    data=self._resolve_frame(name,cfg["Image"],frame["frame_index"],image_type)
                    if not sequence:
                        first_reference = self._frame_reference(data)
                    sequence.append({**frame,"uuid":data["uuid"] if data else None})
                mapped[state]=sequence
                component[field]=first_reference
                if len(sequence)>1:self.report["warnings"].append({"code":"button_state_animation_required","node":name,"state":state})
            for field in ("_N$normalColor","_N$pressedColor","_N$hoverColor","_N$disabledColor"):component[field]=_color(255,255,255)
            for state,field in [("hover","hoverSprite"),("pressed","pressedSprite")]:
                component[field]=component.get("_N$"+field)
            self.visual_bindings.setdefault(name, {}).update({"spriteStates":mapped,"targetNode":self.objects[self.sprite_targets.get(name,node_id)]["_name"],
                "fontStates":{k:cfg[k] for k in ("NormalFont","MouseOverFont","MouseDownFont","DisableFont","UncheckFont","CheckFont") if k in cfg},
                "sourceState":fact.get("state",{})})
            if transparent_groups:
                self.visual_bindings[name]['transparentButtonStates'] = {'groups': transparent_groups, **transparent_frame}
                if 'normal' in transparent_groups:
                    # DX exports the background Sprite as the normal state.
                    # A disabled slot must never replace that base Sprite.
                    target_node = self.objects[self.sprite_targets[name]]
                    sprite_id = self._component_for_node([ref['__id__'] for ref in target_node['_components']], 'cc.Sprite')
                    if sprite_id is not None:
                        self.objects[sprite_id].update(_spriteFrame={'__uuid__': transparent_frame['uuid']},
                                                       _atlas={'__uuid__': transparent_frame['atlasUuid']})
            if checked is not None:
                self.visual_bindings[name]["targetState"] = dict(fact.get("state", {}), checked=checked)
            for state,frames in states.items():
                if state in mapped:continue
                mapped[state]=[{**frame,"uuid":(data["uuid"] if (data:=self._resolve_frame(name,cfg["Image"],frame["frame_index"],image_type)) else None)} for frame in frames]
    def _toggle(self, name: str, node_id: int, cfg: dict | None = None) -> int:
        cfg = cfg or self.sections[name]
        component_id=self.add({"__type__": "cc.Toggle", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "_normalMaterial": None, "_grayMaterial": None, "duration": 0.1,
                         "zoomScale": 0.9, "clickEvents": [], "_N$interactable": self._interactable(name, cfg, "DisableCheck"),
                         "_N$enableAutoGrayEffect": False, "_N$transition": 0, "transition": 0,
                         "_N$normalColor": _color(255, 255, 255), "_N$pressedColor": _color(211, 211, 211),
                         "pressedColor": _color(211, 211, 211), "_N$hoverColor": _color(255, 255, 255),
                         "hoverColor": _color(255, 255, 255), "_N$disabledColor": _color(124, 124, 124),
                         "_N$normalSprite": None, "_N$pressedSprite": None, "pressedSprite": None,
                         "_N$hoverSprite": None, "hoverSprite": None, "_N$disabledSprite": None,
                         "_N$target": {"__id__": self.sprite_targets.get(name, node_id)}, "_N$isChecked": _bool(cfg.get("CheckedWhenCreate")), "toggleGroup": None,
                         "checkMark": None, "checkEvents": [], "_id": ""})
        if self.visual_facts:
            self.objects[component_id]["_N$isChecked"]=bool(self.visual_facts["nodes"].get(name,{}).get("state",{}).get("checked", _bool(cfg.get("CheckedWhenCreate"))))
            self.objects[component_id]["_N$target"]={"__id__":self.sprite_targets.get(name,node_id)}
            self._apply_button_visual(name,cfg or self.sections[name],component_id)
        return component_id

    def _toggle_index(self, name: str, node_id: int) -> int:
        return self.add({"__type__": "cc.ToggleGroupIndex", "_name": "", "_objFlags": 0,
                         "node": {"__id__": node_id}, "_enabled": True, "groupIndex": -1, "_id": ""})

    def _report_native_limits(self) -> None:
        """Record source behaviors that existing target components do not reproduce."""
        for name, cfg in self.sections.items():
            typ = cfg.get('._WndType')
            fields = []
            if typ == 'WndCheckBox' and cfg.get('Image') and 'toggleImages' not in self.visual_bindings.get(name, {}):
                fields = [k for k in ('CheckAndEnable', 'UnCheckAndEnable', 'CheckAndDisable',
                          'UnCheckAndDisable', 'Checking', 'UnChecking') if k in cfg]
            elif typ == 'Text':
                binding = self.visual_bindings.get(name, {})
                rich_size = binding.get('richTextSize', {})
                if (self.layout_facts and self._layout_resize(cfg) and
                        cfg.get('._Parent') not in self.flex_row_grids and not rich_size.get('mapped')
                        and not binding.get('labelAutoSize', {}).get('mapped') and not binding.get('wrapInline')):
                    fields.append('AutoSize')
            elif typ == 'WndNewScrollBar' and not self.visual_bindings.get(name, {}).get('nativeScrollbar', {}).get('interactionMapped'):
                fields = ['scrollbar interaction']
            elif typ == 'WndEdit':
                fields = [k for k in ('PaddingLeft', 'PaddingRight', 'PaddingTop', 'PaddingBottom',
                          'PlaceholderHAlign', 'PlaceholderVAlign', 'PlaceholderLeft', 'PlaceholderTop') if k in cfg]
            if fields:
                self.report['warnings'].append({'code': 'native_behavior_partial', 'node': name,
                    'fields': fields, 'reason': 'Initial properties retained; no custom component or runtime script is generated'})

    def _editbox_input_mode(self, name: str, cfg: dict[str, str], password: bool) -> int:
        edit_type = _int(cfg.get('Type'))
        multiline = _bool(cfg.get('MultiLine')) and not password
        reason = None
        if edit_type in (1, 2):  # English or Chinese IME
            mode = EDITBOX_ANY if multiline else EDITBOX_SINGLE_LINE
            if edit_type == 1:
                reason = 'The native text mode also accepts characters outside the source English input range.'
        else:  # InitWndEdit defaults to numeric with the character filter flags cleared.
            mode = EDITBOX_NUMERIC
            if multiline:
                reason = 'NUMERIC supports a single line while the source also accepts line breaks.'
            elif password:
                reason = 'The web password input masks text but does not enforce the numeric filter.'
        if reason:
            self.report['warnings'].append({'code': 'editbox_input_mode_partial', 'node': name,
                'source': {key: cfg.get(key, '0') for key in ('Type', 'MultiLine', 'Password')},
                'inputMode': mode, 'reason': reason})
        return mode

    def _editbox(self, name: str, node_id: int, cfg: dict[str, str]) -> tuple[list[int], list[int]]:
        child_ids: dict[str, int] = {}
        label_ids = {}
        child_object_ids: list[int] = []
        password = _bool(cfg.get('Password'))
        text = self._text_value(cfg, '$Text')
        placeholder_cfg = dict(cfg, OrgText=cfg.get('OrgPlaceholder', '0'), TableType=cfg.get('PlaceholderTableType', '0'))
        placeholder = self._text_value(placeholder_cfg, '$Placeholder')
        if self.visual_assets.get('hdCapabilities', {}).get('localization'):
            for key, flag in (('$Text', 'OrgText'), ('$Placeholder', 'OrgPlaceholder')):
                if cfg.get(key) and not _literal_text_flag(cfg.get(flag)):
                    self.report['warnings'].append({'code': 'hd_localization_static', 'node': name,
                        'field': key, 'key': cfg[key], 'reason': 'EditBox exports this role as a static string'})
        width, height = self._node_size(name)
        left, right, top, bottom = (_num(cfg.get('Padding'+s)) for s in ('Left','Right','Top','Bottom'))
        for child_name, active in (("BACKGROUND_SPRITE", True), ("TEXT_LABEL", False), ("PLACEHOLDER_LABEL", True)):
            background = child_name == 'BACKGROUND_SPRITE'
            is_placeholder = child_name == 'PLACEHOLDER_LABEL'
            if not background: active = not bool(text) if is_placeholder else bool(text)
            child = {"__type__": "cc.Node", "_name": child_name, "_objFlags": 0,
                     "_migrationOrigin":{"kind":"internal","owner":name,"role":child_name},
                     "_parent": {"__id__": node_id}, "_children": [], "_active": active, "_components": [],
                     "_prefab": None, "_opacity": 255, "_color": _color(255, 255, 255),
                     "_contentSize": _size(width if background else max(0,width-left-right), height if background else max(0,height-top-bottom)),
                     "_anchorPoint": _vec2(.5,.5) if background else _vec2(0,1),
                     "_trs": _trs(0,0) if background else _trs(-width/2+left+(_num(cfg.get('PlaceholderLeft')) if is_placeholder else 0),
                         height/2-top-(_num(cfg.get('PlaceholderTop')) if is_placeholder else 0)), "_eulerAngles": _vec3(0, 0, 0),
                     "_skewX": 0, "_skewY": 0, "_is3DNode": False, "_groupIndex": 0,
                     "groupIndex": 0, "_id": ""}
            cid = self.add(child)
            child_object_ids.append(cid)
            child_ids[child_name] = cid
            if child_name == "BACKGROUND_SPRITE":
                components = self._sprite(name, cid, {"Image": cfg.get("Image", ""), "Frame": cfg.get("Frame", "-1"), "ImageType": "10"})
                comp = components[0] if components else None
            else:
                label_cfg = dict(cfg)
                label_cfg.update(OrgText='1', **{'$Text': '\u25cf' * len(text) if password else text})
                if child_name == "PLACEHOLDER_LABEL":
                    label_cfg.update({'$Text': placeholder, 'FontScheme': cfg.get('PlaceholderFontScheme','0'),
                        'FontColor':cfg.get('PlaceholderFontColor',''), 'HAlign':cfg.get('PlaceholderHAlign','0'),
                        'VAlign':cfg.get('PlaceholderVAlign','1')})
                    child['_opacity']=_int(cfg.get('PlaceholderAlpha'),255)
                comp = self._label(name, cid, label_cfg, use_visual=False)
                components = [comp]
            label_ids[child_name] = comp
            child["_components"] = [{"__id__": i} for i in components + self.text_effect_ids.get(cid, [])]
            pref = self.add({"__type__": "cc.PrefabInfo", "root": {"__id__": 1}, "asset": {"__id__": 0},
                             "fileId": _file_id(), "sync": False})
            child["_prefab"] = {"__id__": pref}
        edit = {"__type__": "cc.EditBox", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                "_enabled": True, "_string": text, "returnType": 0,
                "maxLength": _int(cfg.get("MaxLen"), 0), "_tabIndex": 0, "editingDidBegan": [],
                "textChanged": [], "editingDidEnded": [], "editingReturn": [],
                "_N$textLabel": {"__id__": label_ids["TEXT_LABEL"]},
                "_N$placeholderLabel": {"__id__": label_ids["PLACEHOLDER_LABEL"]},
                "_N$background": {"__id__": label_ids["BACKGROUND_SPRITE"]} if label_ids['BACKGROUND_SPRITE'] is not None else None,
                "_N$inputFlag": 0 if password else 5,
                "_N$inputMode": self._editbox_input_mode(name, cfg, password),
                "_id": ""}
        return [self.add(edit)], child_object_ids

    def _scroll(self, name: str, node_id: int, cfg: dict[str, str]) -> list[int]:
        content_id = None
        scroll = {"__type__": "cc.ScrollView", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                  "_enabled": True, "horizontal": _bool(cfg.get("Horizontal")), "vertical": not _bool(cfg.get("Horizontal")),
                  "inertia": True, "brake": 0.5, "elastic": True, "bounceDuration": 1,
                  "showScrollBar": False, "barMarginFromBoundary": 10, "barMarginForLength": 10,
                  "scrollEvents": [], "cancelInnerEvents": True, "bounceWhenNeeded": True,
                  "whiteSwallowTouches": True, "_N$content": {"__id__": content_id} if content_id else None,
                  "content": {"__id__": content_id} if content_id else None, "_id": ""}
        if self.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar') and (
                cfg.get('VerScrollBar') or cfg.get('HorScrollBar')):
            scroll.update(vertical=bool(cfg.get('VerScrollBar')), horizontal=bool(cfg.get('HorScrollBar')))
        return [self.add(scroll)]

    def _component_for_node(self, component_ids: list[int], typ: str) -> int | None:
        for component_id in component_ids:
            if self.objects[component_id].get("__type__") == typ:
                return component_id
        return None

    def _layout(self, name: str, node_id: int, cfg: dict[str, str], *,
                layout_type: int | None = None, resize: int = 1, start_axis: int = 0,
                vertical_direction: int = 1, horizontal_direction: int = 0,
                spacing_x: float | None = None, spacing_y: float | None = None,
                spacing_mode_x: int = 0, spacing_mode_y: int = 0,
                wrap_row_reverse: int = 0, wrap_item_vertical_align: int = 0,
                cell_width: float | None = None, cell_height: float | None = None) -> int:
        if layout_type is None:
            horizontal = _bool(cfg.get("Horizontal"))
            layout_type = 1 if horizontal else 2
        if spacing_x is None:
            spacing_x = _num(cfg.get("SpacingX"))
        if spacing_y is None:
            spacing_y = _num(cfg.get("RowSpacing"))
        if cell_width is None:
            cell_width = _num(cfg.get("CellWidth"), 40)
        if cell_height is None:
            cell_height = _num(cfg.get("CellHeight"), 40)
        component = {
            "__type__": "cc.Layout", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
            "_enabled": True, "_layoutSize": copy.deepcopy(self.objects[node_id]["_contentSize"]),
            "_resize": resize, "_N$layoutType": layout_type, "_N$cellSize": _size(cell_width, cell_height),
            "_N$startAxis": start_axis, "_N$paddingLeft": _num(cfg.get("PaddingLeft")),
            "_N$paddingRight": _num(cfg.get("PaddingRight")), "_N$paddingTop": _num(cfg.get("PaddingTop")),
            "_N$paddingBottom": _num(cfg.get("PaddingBottom")), "_N$spacingX": spacing_x, "_N$spacingY": spacing_y,
            "_N$verticalDirection": vertical_direction, "_N$horizontalDirection": horizontal_direction,
            "_N$affectedByScale": False, "_id": "",
        }
        if spacing_mode_x or spacing_mode_y:
            component.update({"_N$spacingModeX": spacing_mode_x, "_N$spacingModeY": spacing_mode_y})
        if layout_type == 4:
            # Both DX defaults differ from KItemHandleData. In particular, -1
            # would reverse rows whenever the content is bottom-aligned.
            component.update(_wrapRowReverse=wrap_row_reverse, _wrapItemVerticalAlign=wrap_item_vertical_align)
        return self.add(component)

    def _layout_warning(self, name: str, typ: str, fields: list[str], reason: str) -> None:
        if fields:
            self.report["warnings"].append({"code": "layout_component_partial", "node": name,
                                             "type": typ, "fields": fields, "reason": reason})

    @staticmethod
    def _layout_resize(cfg: dict[str, str]) -> int:
        # KItemNullData defaults Handle/TreeLeaf to AutoSize only when neither
        # dimension is declared; an explicit AutoSize value always wins.
        if "AutoSize" in cfg:
            return 1 if _bool(cfg.get("AutoSize")) else 0
        return 1 if "Width" not in cfg and "Height" not in cfg else 0

    def _auto_layout(self, name: str, node_id: int, cfg: dict[str, str]) -> int | None:
        """Emit the closest native Cocos Layout for legacy flow containers.

        Preserve the source stableRect in serialized node transforms. Enabled
        Layout can overwrite these at refresh; generation reports those changes.
        """
        typ = cfg.get("._WndType", "")
        if name in self.flex_row_grids:
            flex = self.flex_row_grids[name]
            options = flex.get('_layoutOptions', {'layout_type': 3, 'resize': 0})
            return self._layout(name, node_id, flex, **options)
        arrangement = self.layout_arrangements.get(name)
        if arrangement:
            return self._layout(name, node_id, cfg, **arrangement)
        if typ == "Handle":
            centered = self.centered_layouts.get(name, {})
            if centered.get('kind') == 'static':
                return None
            if centered.get('kind') == 'row':
                return self._layout(name, node_id, cfg, layout_type=1, resize=1, spacing_x=0)
            if centered.get('kind') == 'column':
                return self._layout(name, node_id, cfg, layout_type=2, resize=0,
                                    spacing_y=centered['spacingY'])
            if name in self.layout_arrangements:
                return None
            handle_type = _int(cfg.get("HandleType"))
            if handle_type == 0:
                return None
            if not _bool(cfg.get('IgnoreInvisibleChild')):
                self._layout_warning(name, typ, ['IgnoreInvisibleChild'],
                    'Source may reserve hidden item space; native Layout skips inactive children')
            if handle_type == 5:
                layout_type = 2
                start_axis = 0
                vertical_direction = 1
                unsupported = ['HandleType=5'] + [key for key in ("HAlign", "VAlign", "ContentVAlign") if _int(cfg.get(key))]
                if _int(cfg.get("RowReverse")):
                    unsupported.append("RowReverse")
                if cfg.get("RowSpacing") and _num(cfg.get("RowSpacing")):
                    unsupported.append("RowSpacing")
                self._layout_warning(name, typ, unsupported,
                                     "Tree Handle is approximated by a vertical Layout")
                return self._layout(name, node_id, cfg, layout_type=layout_type, resize=self._layout_resize(cfg),
                                    start_axis=start_axis, vertical_direction=vertical_direction,
                                    spacing_y=_num(cfg.get("RowSpacing")))
            if self._autosize_single_row_handle(name, cfg):
                # HandleType=3 with a final, single-row source layout maps to
                # the native horizontal container resize mode.  Its children
                # retain the measured vertical centers and therefore preserve
                # KGUI's row-maximum centering without a custom component.
                return self._layout(name, node_id, cfg, layout_type=1,
                                    resize=self._layout_resize(cfg), start_axis=0,
                                    vertical_direction=1, horizontal_direction=0,
                                    spacing_y=_num(cfg.get("RowSpacing")))
            if handle_type == 3 and self._layout_resize(cfg):
                self._layout_warning(name, typ, ["HandleType=3", "AutoSize"],
                                     "Source layout is not proven to be one row; retained Grid approximation")
            layout_type = 3
            unsupported = []
            if _int(cfg.get("HAlign")):
                unsupported.append("HAlign")
            if _int(cfg.get("VAlign")):
                unsupported.append("VAlign")
            if _int(cfg.get("ContentVAlign")):
                unsupported.append("ContentVAlign")
            if any(_num(cfg.get(key)) for key in ("MinRowHeight", "MaxRowHeight")):
                unsupported.extend(key for key in ("MinRowHeight", "MaxRowHeight") if _num(cfg.get(key)))
            if handle_type == 6:
                unsupported.append("HandleType=6")
            if handle_type in {1, 2, 3, 4}:
                unsupported.append('HandleType row-height rules')
            if handle_type not in {1, 2, 3, 4, 6}:
                unsupported.append("HandleType")
            self._layout_warning(name, typ, unsupported,
                                 "Handle flow semantics are approximated by a horizontal Grid Layout")
            return self._layout(name, node_id, cfg, layout_type=layout_type,
                                resize=self._layout_resize(cfg),
                                start_axis=0, vertical_direction=0 if _int(cfg.get("RowReverse")) else 1,
                                spacing_y=_num(cfg.get("RowSpacing")))

        if typ != "WndContainer" or name in self.layout_arrangements:
            return None
        container_type = _int(cfg.get("ContainerType"))
        if container_type == 0:
            return None
        direct_children = self.children.get(name, [])
        ineligible = [child for child in direct_children
                      if not self.sections.get(child, {}).get("._WndType", "").startswith("Wnd")]
        if ineligible:
            self.report["warnings"].append({"code": "layout_component_children_unrepresentable", "node": name,
                                             "type": typ, "children": ineligible,
                                             "reason": "Cocos Layout would also move non-Wnd decoration children"})
            return None
        directions = {1: (0, 1), 2: (0, 0), 3: (1, 1), 4: (1, 0)}
        horizontal_direction, vertical_direction = directions.get(container_type, (0, 1))
        unsupported = []
        if container_type not in directions:
            unsupported.append("ContainerType")
        if _int(cfg.get("HAlign")):
            unsupported.append("HAlign")
        if _int(cfg.get("VAlign")):
            unsupported.append("VAlign")
        self._layout_warning(name, typ, unsupported,
                             "WndContainer alignment and unknown directions are approximated by Grid Layout")
        return self._layout(name, node_id, cfg, layout_type=3, resize=0,
                            start_axis=1 if _int(cfg.get("Column")) else 0,
                            vertical_direction=vertical_direction,
                            horizontal_direction=horizontal_direction)

    def _content_widget(self, node_id: int, *, stretch_width: bool = True) -> int:
        node = self.objects[node_id]
        size = node['_contentSize']
        return self.add({"__type__": "cc.Widget", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "alignMode": WIDGET_ALIGN_MODE, "_target": node["_parent"],
                         "_alignFlags": 45 if stretch_width else 13,  # TOP | BOTTOM | LEFT, optionally RIGHT
                         "_left": 0, "_right": 0, "_top": 0, "_bottom": 0,
                         "_verticalCenter": 0, "_horizontalCenter": 0, "_isAbsLeft": True,
                         "_isAbsRight": True, "_isAbsTop": True, "_isAbsBottom": True,
                         "_isAbsHorizontalCenter": True, "_isAbsVerticalCenter": True,
                         "_originalWidth": size["width"], "_originalHeight": size["height"], "_id": ""})

    def _sfx(self, name: str, node_id: int, cfg: dict[str, str]) -> int:
        return self.add({"__type__": "cc.SFX", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "pssPath": cfg.get("SFXFile", cfg.get("SFX", "")),
                         "loop": _bool(cfg.get("Loop")), "z": 0.5, "isPerspective": False, "_id": ""})

    def _miniscene(self, name: str, node_id: int, cfg: dict[str, str]) -> int:
        return self.add({"__type__": "cc.MiniScene", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "frameMove": _bool(cfg.get("EnableFrameMove")), "_id": ""})

    def _video(self, name: str, node_id: int) -> int:
        return self.add({"__type__": "cc.VideoPlayer", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "_resourceType": 0, "_remoteURL": "", "_clip": None,
                         "_volume": 1, "_mute": False, "_isFullscreen": False, "_N$isFullscreen": False,
                         "_stayOnBottom": False, "videoPlayerEvent": [], "_N$keepAspectRatio": True, "_id": ""})

    def _webview(self, name: str, node_id: int, cfg: dict[str, str]) -> int:
        return self.add({"__type__": "cc.WebView", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "_url": cfg.get("$URL", ""), "webviewEvents": [], "_id": ""})

    def _mask(self, name: str, node_id: int, cfg: dict[str, str]) -> int:
        return self.add({"__type__": "cc.Mask", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "_materials": [{"__uuid__": SPRITE_MATERIAL_UUID}],
                         "_spriteFrame": None, "_type": 0, "_segments": 64, "_N$alphaThreshold": 0.7,
                         "_N$inverted": False, "_id": ""})

    def _widget(self, name: str, node_id: int, parent_name: str | None, cfg: dict[str, str]) -> int | None:
        if name in self.size_anchors and not (cfg.get('AnchorDst') or cfg.get('AnchorArgs')):
            return None  # Size-only relations are bound once the export tree is final.
        from .hd_anchor_geometry import has_cross_anchor
        if name in self.frame_anchor_offsets or has_cross_anchor(name, self.position_sections,
                            cross_widgets=self.visual_assets.get('hdCapabilities', {}).get('crossWidgets', False)):
            # Targets are resolved against the final export tree after simplification.
            return None
        if parent_name:
            parent_cfg = self.sections.get(parent_name, {})
            parent_type = parent_cfg.get("._WndType", "")
            owns_placement = parent_name in self.flex_row_grids or self.layout_arrangements.get(parent_name)
            if owns_placement and not any(
                    cfg.get(key) for key in ('AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs')):
                return None  # Grid owns placement; there is no source anchor to report.
            flow_parent = ((parent_type == "Handle" and _int(parent_cfg.get("HandleType")) != 0) or
                           (parent_type == "WndContainer" and _int(parent_cfg.get("ContainerType")) != 0) or
                           parent_type in {"WndList", "WndTreeList", "WndFlexContainer", "FlexHandle"})
            scroll_content = parent_type == "WndScroll" and name in {
                parent_cfg.get("ScrollHandle"), parent_cfg.get("ScrollContainer")}
            scrollbar_thumb = parent_type == "WndNewScrollBar" and parent_cfg.get("SlideBtn") == name
            if flow_parent or scroll_content or scrollbar_thumb:
                self.report["warnings"].append({
                    "code": "anchor_mapping_partial", "node": name,
                    "reason": "Parent component controls placement; Widget constraint is retained only as source evidence",
                })
                return None
        if self.layout_facts:
            from .responsive import parent_widget
            attrs, reason = parent_widget(name, parent_name, self.position_sections, self.layout_facts)
            if reason:
                code = "anchor_measurement_mismatch" if reason == "anchor_measurement_mismatch" else "anchor_mapping_partial"
                self.report["warnings"].append({"code": code, "node": name, "reason": reason})
            if attrs is None: return None
            return self.add({"__type__": "cc.Widget", "_name": "", "_objFlags": 0,
                "node": {"__id__": node_id}, "_enabled": True, "_target": {"__id__": self.node_ids[parent_name]},
                "alignMode": WIDGET_ALIGN_MODE, "_id": "", **attrs})
        args = cfg.get("AnchorArgs") or cfg.get("StretchAnchorArgs")
        target_name = cfg.get("AnchorDst") or cfg.get("StretchAnchorDst")
        # AnchorDst without AnchorArgs is only a source-side path marker; it
        # does not describe a Cocos alignment constraint.  Let the deferred
        # text-alignment pass (or ordinary Left/Top pass) choose the Widget.
        if not args:
            return None
        parts = [p.strip().upper() for p in (args or "").split(",")]
        flags = 0
        if parts:
            flags |= ALIGN.get(parts[0], 0)
        if len(parts) > 1:
            flags |= ALIGN.get(parts[1], 0)
        target = None
        component_id = self.add({"__type__": "cc.Widget", "_name": "", "_objFlags": 0, "node": {"__id__": node_id},
                         "_enabled": True, "alignMode": WIDGET_ALIGN_MODE, "_target": target, "_alignFlags": flags,
                         "_left": _num(parts[2]) if len(parts) > 2 else 0, "_right": 0,
                         "_top": _num(parts[3]) if len(parts) > 3 else 0, "_bottom": 0,
                         "_verticalCenter": 0, "_horizontalCenter": 0, "_isAbsLeft": True,
                         "_isAbsRight": True, "_isAbsTop": True, "_isAbsBottom": True,
                         "_isAbsHorizontalCenter": True, "_isAbsVerticalCenter": True,
                         "_originalWidth": _num(cfg.get("Width")), "_originalHeight": _num(cfg.get("Height")), "_id": ""})
        if target_name and target_name not in {"client", "parent", parent_name}:
            self.pending_widgets.append((component_id, name, target_name))
        return component_id

    def scroll_content(self, name):
        """Return the selected content section and whether it was inferred from a sole child."""
        explicit = self.scroll_specs.get(name, {}).get('content')
        cfg = self.sections[name]
        if (cfg.get('._WndType') == 'WndScroll'
                and self.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar')):
            controls = {cfg[key].casefold() for key in ('VerScrollBar', 'HorScrollBar', 'ScrollButtonUp',
                        'ScrollButtonDown', 'ScrollButtonLeft', 'ScrollButtonRight') if cfg.get(key)}
            descendants = set(self._subtree_names(name)) - {name}
            eligible = descendants.copy()
            for control in descendants:
                if control.casefold() in controls:
                    eligible.difference_update(self._subtree_names(control))
            for target in (explicit, cfg.get('ScrollHandle'), cfg.get('ScrollContainer')):
                if target in eligible:
                    return target, False
            children = [child for child in self.children.get(name, []) if child in eligible
                        and self.sections[child].get('._WndType') in {
                            'Handle', 'FlexHandle', 'TreeLeaf', 'WndContainer', 'WndList', 'WndTreeList', 'WndFlexContainer'}]
            if len(children) == 1:
                return children[0], True
            if controls or explicit or cfg.get('ScrollHandle') or cfg.get('ScrollContainer'):
                return None, False
        if explicit:
            return explicit, False
        links = {cfg[k] for k in ('ScrollHandle', 'ScrollContainer') if cfg.get(k)}
        if len(links) == 1:
            return next(iter(links)), False
        children = self.children.get(name, [])
        if not links and len(children) == 1:
            return children[0], True
        return None, False

    def _finalize_references(self) -> None:
        for component_id, name, target_name in self.pending_widgets:
            target = self.node_ids.get(target_name)
            if target is None:
                self.report["warnings"].append({"code": "widget_target_missing", "node": name, "target": target_name})
            else:
                self.objects[component_id]["_target"] = {"__id__": target}
        for name, node_id in list(self.node_ids.items()):
            scroll_ids = [r["__id__"] for r in self.objects[node_id]["_components"]
                          if self.objects[r["__id__"]]["__type__"] == "cc.ScrollView"]
            if not scroll_ids: continue
            spec = self.scroll_specs.get(name, {})
            content_name, inferred = self.scroll_content(name)
            if inferred:
                self.report["warnings"].append({"code": "scroll_content_inferred", "node": name, "target": content_name})
            content_id = self.node_ids.get(content_name)
            if content_id is None or content_name not in self._subtree_names(name) or content_name == name:
                self.report["warnings"].append({"code": "scroll_content_missing", "node": name, "target": content_name})
                if (self.sections[name].get('._WndType') == 'WndScroll'
                        and self.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar')):
                    # The HD exporter dereferences content even for an empty/dynamic list.
                    # Leave ambiguous source children in place; no business content is inferred.
                    view = self.objects[node_id]
                    size = view['_contentSize']
                    empty = self.add_internal_node(name, self.internal_child_name(node_id, 'Content'),
                                                   'empty-scroll-content', node_id, size['width'], size['height'], 0, 0)
                    self.objects[empty]['_anchorPoint'] = copy.deepcopy(view['_anchorPoint'])
                    for component_id in scroll_ids:
                        self.objects[component_id].update({'content': {'__id__': empty}, '_N$content': {'__id__': empty}})
                continue
            for component_id in scroll_ids:
                self.objects[component_id]["content"] = {"__id__": content_id}
                self.objects[component_id]["_N$content"] = {"__id__": content_id}
            content = self.objects[content_id]
            if content.get("_parent") != {"__id__": node_id}:
                self.report["warnings"].append({"code": "scroll_nested_viewport_review", "node": name, "content": content_name})
            elif not self.layout_facts:
                mask_owner, mask_node_id = name, node_id
                owner_cfg = self.sections[name]
                if owner_cfg.get("._WndType") == "WndScroll" and owner_cfg.get("ScrollContainer") == content_name:
                    content_cfg = self.sections[content_name]
                    container_types = {"WndContainer", "WndList", "WndTreeList", "WndFlexContainer"}
                    if content_cfg.get("._WndType") in container_types and _int(content_cfg.get("DrawStyle")) & 1:
                        mask_owner, mask_node_id = content_name, content_id
                    else:
                        mask_node_id = None
                if mask_node_id is not None:
                    components = self.objects[mask_node_id]["_components"]
                    if self._component_for_node([ref["__id__"] for ref in components], "cc.Mask") is None:
                        components.append({"__id__": self._mask(mask_owner, mask_node_id, {})})
            layout = spec.get("layout", "none")
            if layout != "none":
                if layout not in {"horizontal", "vertical"}: raise ValueError("unsupported explicit scroll layout")
                layout_cfg = dict(self.sections[content_name]); layout_cfg["Horizontal"] = str(int(layout == "horizontal"))
                component_id = self._layout(content_name, content_id, layout_cfg)
                existing = next((r["__id__"] for r in content["_components"]
                                 if self.objects[r["__id__"]].get("__type__") == "cc.Layout"), None)
                if existing is None:
                    content["_components"].append({"__id__": component_id})
                else:
                    self.objects[existing] = self.objects.pop()
                    self.report["warnings"].append({"code": "layout_explicit_override", "node": content_name,
                        "scroll": name, "layout": layout, "reason": "Explicit scroll layout replaces source Layout"})

    def build(self) -> list[dict[str, Any]]:
        from .hd_label_layout import bind_label_overflow, bind_label_writing_modes, text_anchor_targets
        caps = self.visual_assets.get('hdCapabilities', {})
        text_layout_caps = ('labelVertical', 'labelResizeHeight', 'richLocalization')
        self.text_anchor_targets = text_anchor_targets(self) if any(caps.get(key) for key in text_layout_caps) else set()
        root = self.root_name
        root_id = self._node(root, None, None)
        self.objects[0]["data"] = {"__id__": root_id}
        self._finalize_pages()
        self._finalize_references()
        if self.layout_facts:
            for name in self.layout_facts["clipOwners"]:
                node_id=self.node_ids.get(name)
                if node_id is None:continue
                # Saved audits may list WndScroll here from a content clip relation.
                if self.sections[name].get("._WndType") == "WndScroll":
                    continue
                node=self.objects[node_id]
                types={self.objects[r["__id__"]]["__type__"] for r in node["_components"]}
                if "cc.Mask" in types:continue
                if types & {"cc.Sprite","cc.Label","cc.RichText"}:
                    self.report["warnings"].append({"code":"clip_render_node_required","node":name})
                    continue
                node["_components"].append({"__id__":self._mask(name,node_id,{})})
        self._apply_page_defaults()
        from .transforms import apply_pivots, apply_sfx_scales
        apply_pivots(self)
        from .flex_layout import pin_auto_length_origins
        pin_auto_length_origins(self)
        apply_sfx_scales(self)
        from .animations import add_animations
        add_animations(self)
        from .scrollbars import bind_native_scrollbars
        bind_native_scrollbars(self)
        from .hd_controls import bind_control_fonts
        from .hd_state_sfx import bind_control_sfx
        from .hd_toggle_images import bind_toggle_images
        from .hd_hover_frame_anim import bind_hover_frame_animations
        bind_control_fonts(self)
        bind_control_sfx(self)
        bind_toggle_images(self)
        bind_hover_frame_animations(self)
        from .hd_tips import bind_hover_tips
        for name, cfg in self.sections.items():
            if cfg.get('._WndType') in {'WndButton', 'WndCheckBox', 'WndPage'}:
                for ref in self.objects[self.node_ids[name]]['_components']:
                    control = self.objects[ref['__id__']]
                    if control['__type__'] in {'cc.Button', 'cc.Toggle'}:
                        bind_hover_tips(self, name, cfg, control)
        from .frame_drag import add_frame_drag_areas
        add_frame_drag_areas(self)
        if self.script_scrolls:
            from .script_scroll_graph import apply_script_scrolls
            apply_script_scrolls(self, self.script_scrolls)
        bind_label_overflow(self)
        bind_label_writing_modes(self)
        self._report_native_limits()
        return self.objects

    def _apply_page_defaults(self) -> None:
        """Override only bound page roots after source visibility has been restored."""
        order = {}
        def visit(node_id):
            order[node_id] = len(order)
            for child in self.objects[node_id].get("_children", []):
                visit(child["__id__"])
        visit(self.objects[0]["data"]["__id__"])

        def belongs_to(name, owner):
            current = self.sections.get(name, {}).get("._Parent")
            while current in self.sections:
                if current == owner: return True
                if self.sections[current].get("._WndType") == "WndPageSet": return False
                current = self.sections[current].get("._Parent")
            return False

        for owner, cfg in self.sections.items():
            if cfg.get("._WndType") != "WndPageSet":
                continue
            pairs = self.page_groups.get(owner, [])
            valid = []
            for toggle, page in dict.fromkeys(pairs):
                page_id, toggle_id = self.node_ids.get(page), self.node_ids.get(toggle)
                component = next((ref["__id__"] for ref in self.objects[toggle_id].get("_components", [])
                                  if self.objects[ref["__id__"]].get("__type__") == "cc.Toggle"), None) if toggle_id is not None else None
                if (page_id not in order or component is None or self.sections.get(page, {}).get("._WndType") != "WndPage"
                        or not belongs_to(page, owner) or not belongs_to(toggle, owner)):
                    self.report["warnings"].append({"code": "page_default_binding_invalid", "pageSet": owner,
                                                    "page": page, "toggle": toggle})
                    continue
                valid.append((toggle, page, page_id, component))
            if not valid:
                self.report["warnings"].append({"code": "page_default_no_resolved_pages", "pageSet": owner})
                self.page_defaults.append({"pageSet": owner, "status": "skipped", "reason": "no_resolved_pages"})
                continue
            if len({v[0] for v in valid}) != len(valid) or len({v[1] for v in valid}) != len(valid):
                self.report["warnings"].append({"code": "page_default_binding_ambiguous", "pageSet": owner})
                self.page_defaults.append({"pageSet": owner, "status": "skipped", "reason": "ambiguous_bindings"})
                continue
            valid.sort(key=lambda pair: order[pair[2]])
            chosen = valid[0][1]
            source_active = [page for _, page, node_id, _ in valid if self.objects[node_id]["_active"]]
            source_checked = [page for _, page, _, component in valid if self.objects[component]["_N$isChecked"]]
            source_default = source_active[0] if len(source_active) == 1 else None
            declared_default = (self.visual_facts or {}).get("nodes", {}).get(owner, {}).get("state", {}).get("activePage")
            if declared_default in {pair[1] for pair in valid}: source_default = declared_default
            adjusted = source_active != [chosen] or source_checked != [chosen]
            for toggle, page, node_id, component in valid:
                checked = page == chosen
                self.objects[node_id]["_active"] = checked
                self.objects[component]["_N$isChecked"] = checked
                self._apply_button_visual(toggle, self.sections[toggle], component, checked=checked)
                if (self.sections[toggle].get("._WndType") == "WndCheckBox"
                        and self.visual_assets.get("hdCapabilities", {}).get("buttonTouch")):
                    from .hd_controls import button_extension
                    button_extension(self, self.node_ids[toggle])
                if self.visual_assets.get('hdCapabilities', {}).get('toggleImages'):
                    continue
                sprite_owner = self.sprite_targets.get(toggle, self.node_ids[toggle])
                for ref in self.objects[sprite_owner].get("_components", []):
                    sprite = self.objects[ref["__id__"]]
                    if sprite.get("__type__") == "cc.Sprite" and self.visual_facts:
                        sprite["_spriteFrame"] = self.objects[component].get("_N$normalSprite")
                        if sprite['_spriteFrame'] is None:
                            sprite['_atlas'] = None
            if len(pairs) == len(valid) == _int(cfg.get("PageCount"), len(pairs)) == 2:
                self._bind_two_page_visibility(valid)
            self.page_defaults.append({"pageSet": owner, "status": "applied", "defaultPage": chosen,
                "treeOrder": [page for _, page, _, _ in valid], "sourceDefaultPage": source_default,
                "sourceActivePages": source_active, "sourceCheckedPages": source_checked,
                "expectedStateAdjustment": adjusted, "reason": "first_bound_page_in_node_tree"})

    def _bind_two_page_visibility(self, bindings: list[tuple[str, str, int, int]]) -> None:
        page_members = {name for tab, page, _, _ in bindings for name in (tab, page)}
        # Hiding a page must leave both tabs and the other page eligible to activate.
        if any(page_members.intersection(self._subtree_names(page)) != {page} for _, page, _, _ in bindings):
            return
        toggle_objects = []
        for tab, _, page_id, _ in bindings:
            tab_node = self.objects[self.node_ids[tab]]
            objects = [self.objects[ref["__id__"]] for ref in tab_node["_components"]
                       if self.objects[ref["__id__"]]["__type__"] == "cc.ToggleObject"]
            if len(objects) != 1 or objects[0]["activateList"] != [{"__id__": page_id}]:
                return
            toggle_objects.append(objects[0])
        # The group unchecks the old tab without emitting its toggle event.
        # With two pages, either callback order still leaves a single visible page.
        toggle_objects[0]["deactivateList"] = toggle_objects[1]["activateList"].copy()
        toggle_objects[1]["deactivateList"] = toggle_objects[0]["activateList"].copy()

    def _subtree_names(self, name: str) -> list[str]:
        result = [name]
        for child in self.children.get(name, []):
            result.extend(self._subtree_names(child))
        return result

    def _finalize_pages(self) -> None:
        for owner, page_pairs in self.page_groups.items():
            owner_id = self.node_ids.get(owner)
            if owner_id is None:
                continue
            self._finalize_page_group(owner_id, page_pairs)

    def _finalize_page_group(self, owner_id: int, page_pairs: list[tuple[str, str]]) -> None:
        toggle_group_id = self.add({"__type__": "cc.ToggleGroup", "_name": "", "_objFlags": 0,
                                    "node": {"__id__": owner_id}, "_enabled": True,
                                    "allowSwitchOff": False, "_id": ""})
        self.objects[owner_id]["_components"].append({"__id__": toggle_group_id})
        for toggle_name, page_name in page_pairs:
            toggle_id = self.node_ids.get(toggle_name)
            page_id = self.node_ids.get(page_name)
            if toggle_id is None or page_id is None:
                self.report["warnings"].append({"code": "page_mapping_unresolved",
                                                 "toggle": toggle_name, "page": page_name})
                continue
            # Start with only this page. The default pass adds the inverse
            # binding for validated groups with exactly two pages.
            activate = [{"__id__": page_id}]
            toggle_component = next((cid for cid in self.objects[toggle_id].get("_components", [])
                                     if self.objects[cid["__id__"]].get("__type__") == "cc.Toggle"), None)
            if toggle_component is None:
                continue
            obj = {"__type__": "cc.ToggleObject", "_name": "", "_objFlags": 0,
                   "node": {"__id__": toggle_id}, "_enabled": True,
                   "_toggle": {"__id__": toggle_component["__id__"]},
                   "activateList": activate, "deactivateList": [], "_id": ""}
            object_id = self.add(obj)
            self.objects[toggle_id]["_components"].append({"__id__": object_id})
            toggle_obj = self.objects[toggle_component["__id__"]]
            toggle_obj["toggleGroup"] = {"__id__": toggle_group_id}


def _find_root(sections: OrderedDict[str, dict[str, str]], stem: str) -> str:
    if stem in sections:
        return stem
    for name, cfg in sections.items():
        parent = cfg.get("._Parent")
        if cfg.get("._WndType") in {"WndFrame", "WndWindow"} and parent not in sections:
            return name
    return next(iter(sections))


def _load_string_table(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for line in _read_gbk(path).splitlines():
        parts = line.split("\t")
        if len(parts) >= 3 and parts[0].strip():
            result.setdefault(parts[0].strip(), parts[2].strip())
    return result


def _load_strings(client_root: Path, root_cfg: dict[str, str]) -> dict[str, str]:
    strings = _load_string_table(client_root / "ui" / "Scheme" / "Case" / "string.txt")
    local = root_cfg.get("StringTable", "").strip()
    if local:
        local_path = Path(local.replace("/", "\\"))
        if not local_path.is_absolute():
            local_path = client_root / local_path
        strings.update(_load_string_table(local_path))
    return strings


def _load_numeric_ini(path: Path) -> dict[int, dict[str, str]]:
    if not path.is_file():
        return {}
    return {int(name): cfg for name, cfg in parse_ini(path).items() if name.isdigit()}


def _load_colors(path: Path) -> dict[str, tuple[int, int, int]]:
    if not path.is_file():
        return {"white": (240, 240, 240), "black": (0, 0, 0)}
    from .hd_fonts import named_colors
    result = named_colors(path.read_bytes())
    result.setdefault("white", (240, 240, 240))
    result.setdefault("black", (0, 0, 0))
    return result


def _write_json(path: Path, data: Any) -> None:
    write_json(path, data)


def add_position_widgets(objects: list[dict[str, Any]], sections: OrderedDict[str, dict[str, str]],
                         root_name: str, report: dict[str, Any], layout: dict | None = None, *,
                         flex_layouts: dict | None = None) -> dict[str, Any]:
    """Add stable parent-relative Widgets after structural simplification.

    Position widgets are deliberately deferred until after ``simplify``.  A
    Widget is a component reference and would otherwise prevent the existing
    Handle folding and button-background reductions from proving that a node
    is structurally removable.  Explicit source anchor mappings are already
    present; this pass fills in the ordinary nodes and normalizes every Widget
    to ON_WINDOW_RESIZE.
    """
    positioning: dict[str, Any] = {
        "alignMode": "ON_WINDOW_RESIZE",
        "alignModeValue": WIDGET_ALIGN_MODE,
        "nodes": [],
    }

    source_nodes = source_node_ids(objects)
    layout_nodes = (layout or {}).get('nodes', {})
    static_handles = {source_nodes[w['node']] for w in report.get('warnings', [])
                      if w.get('code') in {'handle_centering_static', 'hd_wrap_static'} and w.get('node') in source_nodes}

    def component_types(node: dict[str, Any]) -> set[str]:
        return {objects[ref["__id__"]].get("__type__", "") for ref in node.get("_components", [])
                if 0 <= ref.get("__id__", -1) < len(objects)}

    def widget_component(node: dict[str, Any]) -> dict[str, Any] | None:
        for ref in node.get("_components", []):
            component = objects[ref["__id__"]]
            if component.get("__type__") == "cc.Widget":
                component["alignMode"] = WIDGET_ALIGN_MODE
                return component
        return None

    # ScrollView content and source scrollbar thumbs are controlled by their
    # native components and must not receive an independent position Widget.
    scroll_content_ids: set[int] = set()
    interactive_thumbs: set[int] = set()
    for obj in objects:
        if obj.get('__type__') == 'cc.Scrollbar' and obj.get('handleButton'):
            button = objects[obj['handleButton']['__id__']]
            interactive_thumbs.add(button['node']['__id__'])
        if obj.get("__type__") != "cc.ScrollView":
            continue
        for key in ("content", "_N$content"):
            ref = obj.get(key)
            if isinstance(ref, dict) and isinstance(ref.get("__id__"), int):
                scroll_content_ids.add(ref["__id__"])
    scrollbar_thumb_names = {
        cfg.get("SlideBtn") for cfg in sections.values() if cfg.get("SlideBtn")
    }

    def prepare_text_anchor(name: str, cfg: dict[str, str], node: dict[str, Any]) -> dict[str, Any] | None:
        """Make a Text node's anchor agree with its legacy content alignment."""
        if cfg.get("._WndType") != "Text":
            return None
        h_align = max(0, min(2, _int(cfg.get("HAlign"))))
        v_align = max(0, min(2, _int(cfg.get("VAlign"))))
        old_anchor = node.get("_anchorPoint", {})
        old_x, old_y = float(old_anchor.get("x", 0.5)), float(old_anchor.get("y", 0.5))
        explicit_pivot = (
            abs(_num(cfg.get("PivotX"), 0.5) - 0.5) > 1e-9
            or abs(_num(cfg.get("PivotY"), 0.5) - 0.5) > 1e-9)
        new_x = (0.0, 0.5, 1.0)[h_align]
        new_y = (1.0, 0.5, 0.0)[v_align]
        adjusted = False
        if not explicit_pivot and (abs(old_x - new_x) > 1e-9 or abs(old_y - new_y) > 1e-9):
            size = node.get("_contentSize", {})
            width, height = float(size.get("width", 0)), float(size.get("height", 0))
            arr = node.get("_trs", {}).get("array", [])
            if len(arr) >= 2 and all(math.isfinite(value) for value in (width, height, old_x, old_y)):
                # Keep the same rectangle while moving the node's local
                # position from its old anchor to the alignment-derived one.
                arr[0] += (new_x - old_x) * width
                arr[1] += (new_y - old_y) * height
                node["_anchorPoint"].update(x=new_x, y=new_y)
                adjusted = True
        return {
            "hAlign": h_align, "vAlign": v_align,
            "anchorPoint": {
                "x": float(node.get("_anchorPoint", {}).get("x", old_x)),
                "y": float(node.get("_anchorPoint", {}).get("y", old_y)),
            },
            "anchorAdjusted": adjusted,
            "pivotPreserved": explicit_pivot,
        }

    def measured_widget_position(name: str, node: dict[str, Any], parent: dict[str, Any],
                                 flags: int, x: float, y: float) -> tuple[float, float]:
        fact = layout_nodes.get(name, {})
        source_parent = fact.get('parentRect')
        if (fact.get('status') != 'final' or fact.get('rect') is None or source_parent is None
                or source_section(parent) != sections[name].get('._Parent')):
            return x, y
        # The builder preserved the left/top edges. Move the initial anchor if
        # the Widget instead preserves the far edge, center, or both edges.
        anchor = node['_anchorPoint']
        horizontal = {16: 0.5, 32: 1.0, 40: anchor['x']}.get(flags & 56, 0.0)
        vertical = {2: 0.5, 4: 1.0, 5: 1 - anchor['y']}.get(flags & 7, 0.0)
        size = parent['_contentSize']
        return (x + (size['width'] - source_parent['w']) * horizontal,
                y - (size['height'] - source_parent['h']) * vertical)

    def text_widget_geometry(name: str, cfg: dict[str, str], node: dict[str, Any],
                             parent: dict[str, Any]) -> dict[str, Any] | None:
        """Return Widget flags/offsets matching Text HAlign and VAlign."""
        if cfg.get("._WndType") != "Text":
            return None
        h_align = max(0, min(2, _int(cfg.get("HAlign"))))
        v_align = max(0, min(2, _int(cfg.get("VAlign"))))
        flags = (8, 16, 32)[h_align] | (1, 2, 4)[v_align]
        size, parent_size = node.get("_contentSize", {}), parent.get("_contentSize", {})
        anchor, parent_anchor = node.get("_anchorPoint", {}), parent.get("_anchorPoint", {})
        arr = node.get("_trs", {}).get("array", [])
        try:
            width, height = float(size.get("width", 0)), float(size.get("height", 0))
            parent_width, parent_height = float(parent_size.get("width", 0)), float(parent_size.get("height", 0))
            x, y = float(arr[0]), float(arr[1])
            ax, ay = float(anchor.get("x", 0.5)), float(anchor.get("y", 0.5))
            pax, pay = float(parent_anchor.get("x", 0.5)), float(parent_anchor.get("y", 0.5))
            x, y = measured_widget_position(name, node, parent, flags, x, y)
            values = (width, height, parent_width, parent_height, x, y, ax, ay, pax, pay)
            if not all(math.isfinite(value) for value in values):
                raise ValueError("non-finite geometry")
        except (TypeError, ValueError, IndexError, KeyError):
            return None

        arr[0], arr[1] = x, y
        offsets = {"_left": 0, "_right": 0, "_top": 0, "_bottom": 0,
                   "_horizontalCenter": 0, "_verticalCenter": 0}
        if h_align == 0:
            offsets["_left"] = x + pax * parent_width - ax * width
        elif h_align == 1:
            offsets["_horizontalCenter"] = x + (0.5 - ax) * width - (0.5 - pax) * parent_width
        else:
            offsets["_right"] = (1.0 - pax) * parent_width - x - (1.0 - ax) * width
        if v_align == 0:
            offsets["_top"] = (1.0 - pay) * parent_height - y - (1.0 - ay) * height
        elif v_align == 1:
            offsets["_verticalCenter"] = y + (0.5 - ay) * height - (0.5 - pay) * parent_height
        else:
            offsets["_bottom"] = y - ay * height + pay * parent_height
        offsets["_alignFlags"] = flags
        offsets["sourceAlignment"] = {"hAlign": h_align, "vAlign": v_align}
        return offsets

    for name, cfg in sections.items():
        node_id = source_nodes.get(name)
        if node_id is None:
            continue
        node = objects[node_id]
        record: dict[str, Any] = {"node": name, "alignMode": WIDGET_ALIGN_MODE}
        positioning["nodes"].append(record)

        if name == root_name or node.get("_parent") is None:
            record.update({"mode": "root_owned_by_instance", "reason": "Root position is controlled by the prefab instance"})
            continue
        if node.get("_migrationOrigin", {}).get("scriptScrollPosition"):
            record.update(mode="component_controlled", reason="Placement belongs to the native scrollbar or scripted scroll content")
            continue

        parent_id = node["_parent"].get("__id__")
        if not isinstance(parent_id, int) or not (0 <= parent_id < len(objects)):
            record.update({"mode": "static_position", "reason": "Missing parent after source simplification"})
            continue
        parent = objects[parent_id]
        parent_types = component_types(parent)
        if "cc.Layout" in parent_types:
            existing = widget_component(node)
            # A linear Flex Layout only positions the main axis. Keep the leading
            # edge on the other axis when a cell is shown or either size changes.
            parent_section = cfg.get('._Parent')
            flex = (flex_layouts or {}).get(parent_section, {})
            layout_type = flex.get('_layoutOptions', {}).get('layout_type')
            if layout_type in (1, 2) and source_nodes.get(parent_section) == parent_id:
                from .hd_widget_graph import WIDGET_ALIGN_ALWAYS, ensure_widget
                horizontal = layout_type == 1
                flag = 1 if horizontal else 8
                widget = ensure_widget(objects, node_id, existing)
                widget.update(_enabled=True, _alignFlags=flag, alignMode=WIDGET_ALIGN_ALWAYS,
                              _target={'__id__': parent_id})
                widget['_top' if horizontal else '_left'] = flex['PaddingTop' if horizontal else 'PaddingLeft']
                record.update(mode='flex_cross_axis', alignFlags=flag, alignMode=WIDGET_ALIGN_ALWAYS)
                continue
            if existing is not None:
                existing["_enabled"] = False
            record.update({"mode": "component_controlled", "reason": "Direct child placement is controlled by parent cc.Layout"})
            continue
        if parent_id in static_handles:
            existing = widget_component(node)
            if existing is not None:
                existing['_enabled'] = False
            record.update(mode='static_handle_alignment',
                          reason='Unrepresentable centered flow retains source child positions and anchors')
            continue
        if node_id in scroll_content_ids:
            existing = widget_component(node)
            if existing is not None:
                existing["_enabled"] = False
            record.update({"mode": "component_controlled", "reason": "ScrollView content placement is controlled by cc.ScrollView"})
            continue
        if name in scrollbar_thumb_names or node_id in interactive_thumbs:
            existing = widget_component(node)
            if existing is not None:
                existing["_enabled"] = False
            record.update({"mode": "component_controlled", "reason": "Scrollbar thumb placement is controlled by cc.Scrollbar"})
            continue
        if node.get("_migrationOrigin", {}).get("kind") != "source":
            record.update({"mode": "internal_static", "reason": "Internal component child is controlled by its owner"})
            continue
        text_alignment = prepare_text_anchor(name, cfg, node)
        if text_alignment is not None:
            record["sourceAlignment"] = text_alignment
        existing = widget_component(node)
        if existing is not None:
            flags = existing.get('_alignFlags', 0)
            if flags and existing.get('_enabled') and (existing.get('_target') or {}).get('__id__', parent_id) == parent_id:
                arr = node['_trs']['array']
                arr[0], arr[1] = measured_widget_position(name, node, parent, flags, arr[0], arr[1])
            record.update({"mode": "widget_constraint", "reason": "Existing source anchor or stretch relation",
                           "alignFlags": flags,
                           "anchorPoint": node.get("_anchorPoint")})
            continue

        arr = node.get("_trs", {}).get("array", [])
        parent_arr = parent.get("_trs", {}).get("array", [])
        own_transform = len(arr) >= 9 and (
            not math.isclose(float(arr[7]), 1.0, abs_tol=1e-9) or
            not math.isclose(float(arr[8]), 1.0, abs_tol=1e-9) or
            bool(node.get("_eulerAngles", {}).get("z")) or
            bool(node.get("_skewX")) or bool(node.get("_skewY")))
        parent_transform = len(parent_arr) >= 9 and (
            not math.isclose(float(parent_arr[7]), 1.0, abs_tol=1e-9) or
            not math.isclose(float(parent_arr[8]), 1.0, abs_tol=1e-9) or
            bool(parent.get("_eulerAngles", {}).get("z")) or
            bool(parent.get("_skewX")) or bool(parent.get("_skewY")))
        if own_transform or parent_transform:
            record.update({"mode": "static_position", "reason": "Node or parent transform conflicts with Widget alignment"})
            report.setdefault("warnings", []).append({
                "code": "position_widget_transform_conflict", "node": name,
                "reason": record["reason"],
            })
            continue

        size = node.get("_contentSize", {})
        parent_size = parent.get("_contentSize", {})
        anchor = node.get("_anchorPoint", {})
        parent_anchor = parent.get("_anchorPoint", {})
        try:
            width, height = float(size.get("width", 0)), float(size.get("height", 0))
            parent_width, parent_height = float(parent_size.get("width", 0)), float(parent_size.get("height", 0))
            x, y = float(arr[0]), float(arr[1])
            ax, ay = float(anchor.get("x", 0.5)), float(anchor.get("y", 0.5))
            pax, pay = float(parent_anchor.get("x", 0.5)), float(parent_anchor.get("y", 0.5))
            left = x + pax * parent_width - ax * width
            top = (1.0 - pay) * parent_height - y - (1.0 - ay) * height
            values = (width, height, parent_width, parent_height, x, y, ax, ay, pax, pay, left, top)
            if not all(math.isfinite(value) for value in values):
                raise ValueError("non-finite geometry")
        except (TypeError, ValueError, IndexError, KeyError) as exc:
            record.update({"mode": "static_position", "reason": f"Cannot derive Widget offsets: {exc}"})
            report.setdefault("warnings", []).append({
                "code": "position_widget_geometry_unresolved", "node": name,
                "reason": record["reason"],
            })
            continue

        text_geometry = text_widget_geometry(name, cfg, node, parent)
        if text_geometry is not None:
            flags = text_geometry.pop("_alignFlags")
            record["sourceAlignment"] = {
                **record.get("sourceAlignment", {}),
                **text_geometry.pop("sourceAlignment"),
            }
            offset_values = text_geometry
            mode = "widget_text_alignment"
        else:
            flags = 1 | 8
            offset_values = {"_left": left, "_right": 0, "_top": top, "_bottom": 0,
                             "_horizontalCenter": 0, "_verticalCenter": 0}
            mode = "widget_left_top"
        widget = {
            "__type__": "cc.Widget", "_name": "", "_objFlags": 0,
            "node": {"__id__": node_id}, "_enabled": True,
            "alignMode": WIDGET_ALIGN_MODE, "_target": {"__id__": parent_id},
            "_alignFlags": flags, **offset_values, "_isAbsLeft": True, "_isAbsRight": True,
            "_isAbsTop": True, "_isAbsBottom": True,
            "_isAbsHorizontalCenter": True, "_isAbsVerticalCenter": True,
            "_originalWidth": width, "_originalHeight": height, "_id": "",
        }
        widget_id = len(objects)
        objects.append(widget)
        node.setdefault("_components", []).append({"__id__": widget_id})
        record.update({"mode": mode, "alignFlags": flags, "anchorPoint": node.get("_anchorPoint")})
        if mode == "widget_left_top":
            record.update({"left": left, "top": top})

    report["positioning"] = positioning
    return positioning


def create_migration_plan(options: ConversionOptions, audit: dict, decisions: dict | None = None, *,
                          automatic=False, preserve_hierarchy=False, animation_target_prefab: Path | None = None,
                          existing_prefab: Path | None = None, prefab_path_source: Path | None = None,
                          widget_sources=None) -> dict:
    from .planning import check_snapshot, simplify, symbolic_plan, logical_identity
    from .automatic import lua_simplification_warnings
    from .animations import find_existing_clips
    options = options.resolve()
    decisions = decisions or {}
    auto_review = None
    if automatic:
        if decisions:
            raise ValueError('automatic planning cannot be combined with explicit decisions')
        from .automatic import automatic_decisions, automatic_scrolls
        scrolls, scroll_review = automatic_scrolls(audit)
        decisions = {'scrolls': scrolls}
    allowed_decisions = {"collapseHandles", "buttonBackgrounds", "buttonLabels", "scrolls"}
    if set(decisions) - allowed_decisions: raise ValueError("unknown decision fields")
    if audit.get("kind") != "ini-migration-audit": raise ValueError("invalid audit kind")
    if Path(audit["input"]).resolve() != options.ini_path: raise ValueError("audit input mismatch")
    inputs = [{"path": audit["input"], "sha256": audit["sha256"]}, *audit["lua"]["files"]]
    check_snapshot(inputs)
    graph = audit["graph"]
    if graph["cycles"] or graph["missingParents"] or len(graph["roots"]) != 1:
        raise ValueError("source must have one root and no missing parents/cycles; review audit first")
    sections = OrderedDict(audit["sections"])
    layout = audit["layout"]
    visual = audit["visual"]
    if layout.get('request', {}).get('scanLayoutScripts') is not False:
        # Old audits can mark visible and hidden nodes alike as runtime-unknown.
        # Re-run the original full-frame probes before deriving any Widget subtree.
        from .layout import collect_layout, restrict_layout_to_subtree
        from .visual import collect_visual
        subtree = audit.get('subtreeSelection')
        source_sections = read_ini(options.ini_path) if subtree else sections
        layout = collect_layout(options.ini_path, source_sections, probe_hidden=layout.get('probeHidden', False))
        visual = collect_visual(options.ini_path, sections)
        if subtree:
            restrict_layout_to_subtree(layout, sections, subtree['root'])
        audit = dict(audit, layout=layout, visual=visual)
    root = graph["roots"][0]
    resource_warnings = (options.visual_assets or {}).get('warnings', [])
    report = {"warnings": [w for w in resource_warnings if w['code'] == 'missing_image_reference'],
              "errors": [], "resources": []}
    for name, spec in decisions.get("scrolls", {}).items():
        if name not in sections or sections[name].get("._WndType") not in {"WndScroll", "WndList", "WndTreeList", "WndFlexContainer"}:
            raise ValueError(f"unknown scroll decision: {name}")
        if set(spec) - {"content", "layout", "reason", "structure", "dataMode", "scrollDriver", "virtualization"}:
            raise ValueError("unknown scroll decision fields")
        if spec.get("content") not in sections: raise ValueError(f"unknown scroll content: {name}")
        if not spec.get("reason"): raise ValueError("scroll decision requires evidence/reason")
    if options.prepare_resources:
        raise ValueError("prepare resources separately before creating a read-only plan")
    elem = options.client_root / "ui" / "Scheme" / "Elem"
    resource_paths = [elem / "Font.ini", elem / "fontlist.ini", elem / "Color.txt",
                      options.client_root / "ui" / "Scheme" / "Case" / "string.txt"]
    local_table = sections[root].get("StringTable")
    if local_table:
        table = Path(local_table.replace("\\", "/"))
        resource_paths.append(table if table.is_absolute() else options.client_root / table)
    resources = [{"path": str(p.resolve()), "sha256": sha256(p)} for p in resource_paths if p.is_file()]
    for p in resource_paths:
        if not p.is_file(): report["warnings"].append({"code": "resource_input_missing", "path": str(p)})
    resolver = AtlasResolver(options, report)
    visual_assets = options.visual_assets
    if visual_assets is None:
        from .hd_fonts import used_scheme_ids
        from .target_creator import load_hd_project
        project = next((p.parent for p in options.prefab_root.parents if p.name.casefold() == 'assets'), None)
        visual_assets = {'images': {}, 'fonts': {}, 'inputs': []}
        hd = load_hd_project(project, visual_assets)
        if hd:
            hd.prepare_bindings(options.client_root, [sections], used_scheme_ids(sections))
    resources.extend(visual_assets.get('inputs', []))
    if animation_target_prefab is None:
        project = visual_assets.get('targetProject') if options.visual_assets else None
        prefab_root = Path(project) / 'assets/Prefab' if project else options.prefab_root
        animation_target_prefab = prefab_root / options.ini_path.with_suffix('.prefab').name
    animation_clips, animation_warnings = find_existing_clips(animation_target_prefab, sections)
    resources.extend(resource for clip in animation_clips.values() for resource in clip['inputs'])
    visual_assets = dict(visual_assets, existingAnimationClips=animation_clips)
    lua_referenced_sections = {name for evidence in audit['lua']['evidence'] for name in evidence['sections']}
    script_scrolls = audit.get('scriptScrolls')
    if script_scrolls is None:
        # Older audit reports still contain the hashed Lua inputs.
        from .audit import script_scroll_facts
        script_scrolls = script_scroll_facts(sections, audit['lua'])
    report['warnings'].extend(script_scrolls['warnings'])
    builder = PrefabBuilder(root, sections, report, resolver, _load_strings(options.client_root, sections[root]),
        _load_numeric_ini(elem / "Font.ini"), _load_numeric_ini(elem / "fontlist.ini"),
        _load_colors(elem / "Color.txt"), decisions.get("scrolls", {}), options.font_uuid, layout, visual, visual_assets,
        lua_referenced_sections=lua_referenced_sections, script_scrolls=script_scrolls['matches'])
    private_table = sections[root].get('StringTable', '')
    private_path = options.client_root / private_table.replace('\\','/') if private_table else None
    builder.string_tables = {0: _load_string_table(options.client_root / 'ui/Scheme/Case/string.txt'),
                             1: _load_string_table(private_path) if private_path else {}}
    from .animation_generation import plan_missing_clips
    generated_clips = plan_missing_clips(builder, prefab_path_source or animation_target_prefab, animation_warnings)
    builder.visual_assets['generatedAnimationClips'] = generated_clips
    objects = builder.build()
    from .node_identity import read_existing_prefab
    from .node_prefab_loads import bind_prefab_loads
    source_identity = logical_identity(options.identity_namespace, options.ini_path, options.client_root)
    old_prefab = read_existing_prefab(existing_prefab, inputs)
    old_path_prefab = (old_prefab if prefab_path_source == existing_prefab
                       else read_existing_prefab(prefab_path_source, inputs))
    match_graph = symbolic_plan(objects, source_identity) if old_prefab or old_path_prefab else None
    moved = old_prefab is not None and prefab_path_source is not None and old_path_prefab is None
    bind_prefab_loads(builder, audit, old=old_prefab if moved else old_path_prefab, graph=match_graph,
                      source=existing_prefab if moved else prefab_path_source, sources_only=moved,
                      widget_sources=widget_sources)
    control_properties = {name: {"sourceType": cfg["._WndType"], "attributes": cfg}
                          for name,cfg in sections.items() if cfg.get("._WndType") in {"WndButton", "WndCheckBox"}}
    for name, props in control_properties.items():
        cfg = props["attributes"]
        if not options.visual_assets and any(k in cfg for k in ("NormalGroup", "MouseOverGroup", "MouseDownGroup", "DisableGroup")):
            report["warnings"].append({"code": "button_state_mapping_partial", "section": name,
                "reason": "source group/frame state semantics retained in controlProperties; target mapping requires review"})
    if len(builder.node_ids) != len(sections): raise ValueError("source sections were omitted from output")
    runtime_keys = {"DataBinding", "ExportToLua", "RefPath", "RefNode", "MousePenetrable",
                    "FollowMouse", "FollowMouseOffset", "EnableClearZ", "PopupMethod", "StateCount", "ViewMutexKey"}
    supported = {"WndFrame", "WndWindow", "WndContainer", "Handle", "Image", "Animate", "Text", "Shadow", "WndButton", "WndCheckBox",
                 "WndPage", "WndPageSet", "WndEdit", "WndScroll", "WndList", "WndTreeList", "WndFlexContainer", "FlexHandle", "WndNewScrollBar", "Mask", "WndMask"}
    for name,cfg in sections.items():
        for key in sorted(runtime_keys & set(cfg)):
            report["warnings"].append({"code": "runtime_field_partial", "section": name, "field": key})
        if cfg.get('._WndType') == 'Box' and 'IconID' in cfg:
            report['warnings'].append({'code': 'runtime_field_partial', 'section': name, 'field': 'IconID',
                                       'sourceValue': cfg['IconID'], 'reason': 'Box icon is set at runtime'})
        if cfg.get("._WndType") not in supported:
            report["warnings"].append({"code": "runtime_semantics_partial", "section": name, "type": cfg.get("._WndType")})
    if options.visual_assets:
        resources.extend(options.visual_assets.get("outputs", []))
        for entry in options.visual_assets["fonts"].values():
            for path in (Path(entry["path"]),Path(entry["path"]+".meta")):
                resources.append({"path":str(path),"sha256":sha256(path)})
        report["warnings"].extend(options.visual_assets["unknowns"])
    from .hd_anchor_geometry import cross_widget_specs, is_client_position
    capabilities = visual_assets.get('hdCapabilities', {})
    specs = cross_widget_specs(objects, builder.position_sections, layout, size_anchors=builder.size_anchors,
                               frame_offsets=builder.frame_anchor_offsets,
                               cross_widgets=capabilities.get('crossWidgets', False),
                               fullscreen=capabilities.get('widgetFullscreenPosition', False),
                               instance_root=audit.get('subtreeSelection', {}).get('root'))
    # Resolved targets (including unnamed ancestors reached via "..") must
    # survive automatic Handle folding and button background merging.
    protected = {target for target, attrs, _ in specs.values() if attrs and target is not None}
    protected.update(name for name in specs if is_client_position(sections[name]))
    protected.update(anchor.target if anchor.target is not None else name
                     for name, anchor in builder.size_anchors.items())
    if protected:
        audit = dict(audit, hdWidgetTargets=protected)
    from .lua_bind import read_lua_bindings
    lua_bind = read_lua_bindings(existing_prefab, old_prefab, match_graph)
    if lua_bind:
        audit = dict(audit, luaBindTargets=lua_bind.protected)
    if automatic:
        selected, auto_review = automatic_decisions(objects, audit, preserve_hierarchy=preserve_hierarchy)
        decisions.update(selected)
        script_matches = {row['track']: row for row in script_scrolls['matches']}
        for row in scroll_review:
            match = script_matches.get(row['section'])
            if match:
                binding = builder.visual_bindings.get(row['section'], {}).get('nativeScrollbar')
                if binding:
                    row.update(status='selected', reason='lua_scroll_binding', binding=binding)
                else:
                    row['reason'] = 'script_scroll_unmapped'
                row['source'] = match
        auto_review['scrolls'] = scroll_review
    objects, changes, bindings = simplify(objects, audit, decisions)
    positioning = add_position_widgets(objects, sections, root, report, layout, flex_layouts=builder.flex_row_grids)
    if specs:
        from .hd_widget_graph import bind_cross_widgets
        bind_cross_widgets(objects, builder.position_sections, layout, report, specs=specs,
                           frame_offsets=builder.frame_anchor_offsets)
    if builder.size_anchors:
        from .hd_size_widget_graph import bind_size_widgets
        bind_size_widgets(objects, sections, report, builder.size_anchors)
    from .button_hit_geometry import bind_handle_hit_areas
    from .button_image_layout import bind_button_image_sizes
    from .hd_hit_area import bind_hit_areas
    hit_geometry = bind_handle_hit_areas(objects, builder)
    if layout and hit_geometry:
        layout = dict(layout, buttonHitGeometry=hit_geometry)
    bind_button_image_sizes(objects, builder)
    bind_hit_areas(objects, builder)
    from .hd_alpha import bind_global_alpha
    bind_global_alpha(objects, builder, capabilities)
    if capabilities.get('spriteExt', capabilities.get('spriteBackgroundBlur', False)):
        # Button background simplification expects the source image to have only a Sprite.
        for node_id in range(len(objects)):
            node = objects[node_id]
            if node['__type__'] != 'cc.Node':
                continue
            components = node['_components']
            types = {objects[ref['__id__']]['__type__'] for ref in components}
            if 'cc.Sprite' in types and 'cc.SpriteExt' not in types:
                components.append({'__id__': len(objects)})
                objects.append(_sprite_extension(node_id))
    report['warnings'].extend(lua_simplification_warnings(audit, changes))
    graph_plan = symbolic_plan(objects, source_identity)
    if lua_bind:
        lua_bind.apply(graph_plan, report['warnings'])
    from .planning import validate_localization_tables
    localization_tables = validate_localization_tables(graph_plan)
    resources.extend({"path": path, **({"absent": True} if digest is None else {"sha256": digest})}
                     for path, digest in report.get("resourceInputs", {}).items())
    check_snapshot(inputs); check_snapshot(resources)
    tools = verify_tools()
    if not tools["ok"]: raise ValueError("bundled tool hash mismatch")
    required = bool(audit["lua"]["evidence"] or audit["scrolls"])
    if audit["lua"]["coverage"] != "complete":
        report["warnings"].append({"code": "lua_analysis_partial", "unknowns": audit["lua"]["unknowns"]})
    adapter = {"required": required, "status": "needs_implementation" if required else "not_identified",
               "luaEvidence": audit["lua"]["evidence"], "scrolls": audit["scrolls"],
               "bindings": bindings, "unknowns": audit["lua"]["unknowns"],
               "targetRuntimeVerified": False}
    return {"kind": "ini-migration-plan", "inputs": inputs, "resources": resources,
            "targetProject": (options.visual_assets or {}).get("targetProject"),
            **({'luaBindMerge': lua_bind.summary()} if lua_bind else {}),
            "toolHashes": {r["path"]:r["actual"] for r in tools["files"]}, "decisions": decisions, "automaticReview": auto_review,
            "graphPlan": graph_plan, "simplifications": changes, "bindings": bindings, "controlProperties": control_properties,
            "positioning": positioning, "localizationTables": localization_tables,
            "existingAnimationClips": animation_clips, "generatedAnimationClips": generated_clips,
            "warnings": report["warnings"], "adapterContract": adapter,
            "sourceIdentity":source_identity,"sourceNodeCount": len(sections), "targetNodeCount": len(graph_plan["nodes"]),
            "layoutContract":layout,"visualBindings":builder.visual_bindings,"visualFacts":visual,"pageDefaults":builder.page_defaults,"fontStyles":(options.visual_assets or {}).get("fontStyles",{})}


def convert_ini(options: ConversionOptions, *, progress=None) -> ConversionResult:
    from .audit import audit_ini
    from .planning import execute_plan
    options = options.resolve()
    prefab_path = options.prefab_root / (options.ini_path.stem + ".prefab")
    report_path = options.report_path
    if prefab_path.exists() or prefab_path.with_suffix(".prefab.meta").exists():
        raise FileExistsError(prefab_path)
    resource_report = None
    if options.prepare_resources:
        report = {"warnings": [], "errors": [], "resources": []}
        prepare_atlases(options, parse_ini(options.ini_path), report)
        if report['warnings'] or report['errors']:
            raise RuntimeError(f'Resource preparation failed: {report}')
        resource_report = report
        options.prepare_resources = False
    audit = audit_ini(options.ini_path)
    plan = create_migration_plan(options, audit)
    if resource_report is not None:
        plan["resourcePreparation"] = resource_report
        plan["warnings"].extend(resource_report["warnings"])
        plan["warnings"].extend(resource_report.get('converterWarnings', []))
    plan_path = report_path.with_suffix(".plan.json")
    report_store = ReportStore()
    write_report(plan_path, plan, store=report_store)
    report = execute_plan(plan, prefab_path, report_path, report_store=report_store, progress=progress)
    return ConversionResult(report["ok"], prefab_path, report_path, report)
