"""Creator 2.4.9 atlas import and serialization rules shared by conversion paths.

The reference implementation lives in prefab_preview_c++/gui_imgui/atlas_jobs.cpp.
These functions prepare data only; IdentityStore publishes its database through
the caller's resource transaction rather than changing identities during staging.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import time
import uuid
from pathlib import Path


_BASE_FIELDS = ('ver', 'uuid', 'importer')
_TEXTURE_FIELDS = ('type', 'wrapMode', 'filterMode', 'premultiplyAlpha', 'genMipmaps',
                   'packable', 'width', 'height', 'platformSettings')
_FRAME_FIELDS = ('rawTextureUuid', 'trimType', 'trimThreshold', 'rotated', 'offsetX',
                'offsetY', 'trimX', 'trimY', 'width', 'height', 'rawWidth', 'rawHeight',
                'borderTop', 'borderBottom', 'borderLeft', 'borderRight')
_FOLDER_FIELDS = ('isBundle', 'bundleName', 'priority', 'compressionType',
                 'optimizeHotUpdate', 'inlineSpriteFrames', 'isRemoteBundle')


def parse_numbers(value, count: int) -> tuple[int, ...]:
    """Read the integer tuples used by TexturePacker's cocos2d plist format."""
    if not isinstance(value, str):
        raise ValueError(f'PLIST coordinates must be a string: {value!r}')
    # A decimal or exponent must not silently turn into several integer tokens.
    if re.search(r'[^\s{},\-0-9]', value):
        raise ValueError(f'Invalid PLIST coordinates: {value}')
    tokens = re.findall(r'-?[0-9]+', value)
    if len(tokens) != count or re.search(r'[^\s{},]', re.sub(r'-?[0-9]+', '', value)):
        raise ValueError(f'Invalid PLIST coordinates: {value}')
    values = tuple(int(token) for token in tokens)
    if any(number < -2147483648 or number > 2147483647 for number in values):
        raise ValueError(f'PLIST coordinate out of range: {value}')
    return values


def validate_geometry(packed: dict, width: int, height: int) -> None:
    if not isinstance(packed, dict) or not isinstance(packed.get('frames'), dict):
        raise ValueError('Atlas PLIST must contain a frames object')
    metadata = packed.get('metadata')
    if not isinstance(metadata, dict) or parse_numbers(metadata.get('size'), 2) != (width, height):
        raise ValueError('PNG and PLIST dimensions differ')
    if width <= 0 or height <= 0:
        raise ValueError('Atlas dimensions must be positive')
    for name, frame in packed['frames'].items():
        if not isinstance(frame, dict):
            raise ValueError(f'PLIST frame must be an object: {name}')
        x, y, w, h = parse_numbers(frame.get('frame'), 4)
        raw_w, raw_h = parse_numbers(frame.get('sourceSize'), 2)
        parse_numbers(frame.get('offset'), 2)
        rotated = frame.get('rotated', False)
        if not isinstance(rotated, bool):
            raise ValueError(f'PLIST rotated must be boolean: {name}')
        if (x < 0 or y < 0 or min(w, h, raw_w, raw_h) <= 0 or w > raw_w or h > raw_h
                or x + (h if rotated else w) > width
                or y + (w if rotated else h) > height):
            raise ValueError(f'Invalid atlas frame geometry: {name}')


def _javascript_keys(value: dict) -> list[str]:
    indices, names = [], []
    for name in value:
        if (isinstance(name, str) and re.fullmatch(r'0|[1-9][0-9]{0,9}', name)
                and int(name) < 4294967295):
            indices.append((int(name), name))
        else:
            names.append(name)
    return [name for _, name in sorted(indices)] + names


def _creator_value(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer() and -9223372036854775808 <= value < 9223372036854775808:
            return int(value)
        return value
    if isinstance(value, list):
        return [_creator_value(item) for item in value]
    if not isinstance(value, dict):
        return value
    fields = []
    is_meta = all(field in value for field in _BASE_FIELDS) and isinstance(value['importer'], str)
    if is_meta:
        fields.extend(_BASE_FIELDS)
        importer = value['importer']
        if importer == 'folder':
            fields.extend(_FOLDER_FIELDS)
        elif importer == 'texture':
            fields.extend(_TEXTURE_FIELDS)
        elif importer == 'sprite-frame':
            fields.extend((*_FRAME_FIELDS, 'vertices', 'spriteType'))
        elif value.get('type') == 'Texture Packer':
            fields.extend(('rawTextureUuid', 'size', 'type'))
    fields.extend(name for name in _javascript_keys(value)
                  if name not in fields and (not is_meta or name != 'subMetas'))
    if is_meta:
        fields.append('subMetas')
    return {name: _creator_value(value[name]) for name in fields if name in value}


def meta_text(meta: dict) -> str:
    return json.dumps(_creator_value(meta), ensure_ascii=False, indent=2, allow_nan=False)


def write_meta(path: Path, meta: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(meta_text(meta), encoding='utf-8', newline='')


def plist_text(packed: dict) -> str:
    def escape(value):
        return (value.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                .replace('"', '&quot;').replace("'", '&apos;'))

    def xml(value):
        if isinstance(value, dict):
            return '<dict>\n' + ''.join('<key>' + escape(key) + '</key>' + xml(item)
                                       for key, item in value.items()) + '</dict>\n'
        if isinstance(value, list):
            return '<array>\n' + ''.join(xml(item) for item in value) + '</array>\n'
        if isinstance(value, bool):
            return '<true/>\n' if value else '<false/>\n'
        if isinstance(value, int):
            return f'<integer>{value}</integer>\n'
        if isinstance(value, float) and math.isfinite(value):
            return '<real>' + json.dumps(value, allow_nan=False) + '</real>\n'
        if isinstance(value, str):
            return '<string>' + escape(value) + '</string>\n'
        raise ValueError('Unsupported PLIST value')

    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
            '<plist version="1.0">\n' + xml(packed) + '</plist>\n')


def _number(value):
    if value is None:
        return 0
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        if not value.strip():
            return 0
        try:
            return float(value)
        except ValueError:
            pass
    return math.nan


def game_frames(meta: dict) -> list[dict]:
    subs = meta.get('subMetas')
    if not isinstance(subs, dict):
        raise ValueError('Atlas subMetas must be an object')
    output = []
    for name in _javascript_keys(subs):
        sub = subs[name]
        if not isinstance(sub, dict):
            raise ValueError(f'Frame META must be an object: {name}')
        frame = {'name': name}
        def copy_fields(target, fields):
            for to, source in fields:
                if source in sub:
                    target[to] = _creator_value(sub[source])
        copy_fields(frame, [('texturePath', 'texture_path')])
        frame['rect'] = {}
        copy_fields(frame['rect'], [('x', 'trimX'), ('y', 'trimY'), ('w', 'width'), ('h', 'height')])
        frame['offset'] = {}
        copy_fields(frame['offset'], [('x', 'offsetX'), ('y', 'offsetY')])
        copy_fields(frame, [('rotated', 'rotated')])
        frame['originalSize'] = {}
        copy_fields(frame['originalSize'], [('w', 'rawWidth'), ('h', 'rawHeight')])
        # Compatibility with the original Creator plugin's borderRgith spelling.
        if any(key not in sub or sub[key] is None or _number(sub[key]) != 0
               for key in ('borderLeft', 'borderBottom', 'borderTop', 'borderRgith')):
            frame['centerRect'] = {}
            copy_fields(frame['centerRect'], [('x', 'borderLeft'), ('y', 'borderTop')])
            frame['centerRect']['w'] = _creator_value(_number(sub.get('width', math.nan))
                - _number(sub.get('borderRight', math.nan)) - _number(sub.get('borderLeft', math.nan)))
            frame['centerRect']['h'] = _creator_value(_number(sub.get('height', math.nan))
                - _number(sub.get('borderBottom', math.nan)) - _number(sub.get('borderTop', math.nan)))
        output.append(frame)
    return output


def _javascript_number_text(token: str) -> str:
    negative = token.startswith('-')
    if negative:
        token = token[1:]
    parts = re.split('[eE]', token)
    exponent = int(parts[1]) if len(parts) == 2 else 0
    mantissa = parts[0]
    decimal = (mantissa.index('.') if '.' in mantissa else len(mantissa)) + exponent
    digits = mantissa.replace('.', '')
    while len(digits) > 1 and digits[0] == '0':
        digits = digits[1:]
        decimal -= 1
    digits = digits.rstrip('0') or '0'
    if digits == '0':
        return '0'
    sign = '-' if negative else ''
    if 0 < decimal <= 21:
        return sign + digits[:decimal] + ('0' * max(0, decimal - len(digits))) + (
            '.' + digits[decimal:] if len(digits) > decimal else '')
    if -6 < decimal <= 0:
        return sign + '0.' + ('0' * -decimal) + digits
    return sign + digits[0] + ('.' + digits[1:] if len(digits) > 1 else '') + 'e' + (
        '+' if decimal > 0 else '') + str(decimal - 1)


def game_json_text(frames: list, existing: Path | None = None) -> str:
    tabs = True
    if existing is not None and Path(existing).is_file():
        previous = Path(existing).read_text(encoding='utf-8-sig')
        newline = previous.find('\n')
        tabs = newline == -1 or previous[newline + 1:newline + 2] == '\t'
    text = json.dumps(_creator_value(frames), ensure_ascii=False, indent='\t' if tabs else 4,
                      allow_nan=False)
    # Visit only number tokens, keeping digits and exponents inside names intact.
    pattern = r'"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?'
    text = re.sub(pattern, lambda match: match[0] if match[0].startswith('"')
                  else _javascript_number_text(match[0]), text)
    return text.replace('\\\\', '/')


def _fields(old: dict, names) -> dict:
    return {name: copy.deepcopy(old[name]) for name in names if name in old}


def _identity(old: dict, *, reset=False, plist=False) -> dict:
    if not isinstance(old, dict):
        old = {}
    value = old.get('uuid')
    if value is not None and not isinstance(value, str):
        raise ValueError('META UUID must be a string')
    if isinstance(value, str) and value:
        return copy.deepcopy(old)
    was_nonempty = bool(old)
    result = {} if reset else copy.deepcopy(old)
    result['uuid'] = str(uuid.uuid4())
    if plist and was_nonempty:
        result['importer'] = 'sprite-atlas'
    return result


def merge_metas(packed: dict, width: int, height: int, texture: dict, atlas: dict) -> tuple[dict, dict]:
    validate_geometry(packed, width, height)
    texture = _fields(_identity(texture, reset=True), (*_BASE_FIELDS, *_TEXTURE_FIELDS, 'subMetas'))
    atlas = _fields(_identity(atlas, reset=True, plist=True),
                    (*_BASE_FIELDS, 'rawTextureUuid', 'size', 'type', 'subMetas'))
    texture.update(ver='2.3.7', importer='texture', type='raw', width=width, height=height)
    for key, value in (('wrapMode', 'clamp'), ('filterMode', 'bilinear'), ('premultiplyAlpha', False),
                       ('genMipmaps', False), ('packable', True), ('platformSettings', {}), ('subMetas', {})):
        texture.setdefault(key, value)
    if not isinstance(texture['platformSettings'], dict):
        raise ValueError('Texture platformSettings must be an object')
    if 'wechatgame' in texture['platformSettings']:
        texture['platformSettings']['minigame'] = texture['platformSettings'].pop('wechatgame')
    atlas.update(ver='1.2.6', type='Texture Packer', rawTextureUuid=texture['uuid'],
                 size={'width': width, 'height': height})
    atlas.setdefault('importer', 'asset')
    old_subs = atlas.get('subMetas', {})
    if not isinstance(old_subs, dict):
        old_subs = {}
    subs = {}
    for name, raw in packed['frames'].items():
        old = old_subs.get(name, {})
        if not isinstance(old, dict):
            raise ValueError(f'Frame META must be an object: {name}')
        sub = _fields(old, (*_BASE_FIELDS, *_FRAME_FIELDS, 'subMetas', 'spriteType'))
        if not isinstance(sub.get('uuid'), str) or not sub['uuid']:
            sub['uuid'] = str(uuid.uuid4())
        x, y, w, h = parse_numbers(raw['frame'], 4)
        rw, rh = parse_numbers(raw['sourceSize'], 2)
        ox, oy = parse_numbers(raw['offset'], 2)
        sub.update(ver='1.0.6', importer='sprite-frame', rawTextureUuid=texture['uuid'],
                   rotated=raw.get('rotated', False), width=w, height=h, rawWidth=rw,
                   rawHeight=rh, trimX=x, trimY=y, offsetX=ox, offsetY=oy)
        for key, value in (('trimType', 'auto'), ('trimThreshold', 1), ('borderTop', 0),
                           ('borderBottom', 0), ('borderLeft', 0), ('borderRight', 0),
                           ('spriteType', 'normal'), ('subMetas', {})):
            sub.setdefault(key, value)
        subs[name] = sub
    atlas['subMetas'] = subs
    return texture, atlas


def embedded_frame(name: str, sub: dict, image_type: int) -> dict:
    """Per-use native insets, without adding or renaming an atlas resource."""
    from .visual import slice_borders
    left, right, top, bottom = slice_borders(sub['rawWidth'], sub['rawHeight'], image_type)
    return {'__type__': 'cc.SpriteFrame', 'content': {
        'name': name, 'texture': sub['rawTextureUuid'],
        'rect': [sub['trimX'], sub['trimY'], sub['width'], sub['height']],
        'offset': [sub['offsetX'], sub['offsetY']],
        'originalSize': [sub['rawWidth'], sub['rawHeight']],
        'rotated': int(sub.get('rotated', False)), 'capInsets': [left, top, right, bottom]}}


def asset_meta(old: dict, kind: str = 'json') -> dict:
    if kind not in {'json', 'ktx'}:
        raise ValueError(f'Unknown atlas asset kind: {kind}')
    meta = _fields(_identity(old, reset=True), (*_BASE_FIELDS, 'subMetas'))
    meta.update(ver='1.0.2' if kind == 'json' else '1.0.3',
                importer='json' if kind == 'json' else 'asset')
    meta.setdefault('subMetas', {})
    if not isinstance(meta['subMetas'], dict):
        raise ValueError('Asset subMetas must be an object')
    return meta


def folder_meta(old: dict) -> dict:
    meta = _fields(_identity(old, reset=True), (*_BASE_FIELDS, *_FOLDER_FIELDS, 'subMetas'))
    meta['ver'] = '1.1.3'
    for key, value in (('importer', 'folder'), ('isBundle', False), ('bundleName', ''), ('priority', 1)):
        meta.setdefault(key, value)
    for key in ('compressionType', 'optimizeHotUpdate', 'inlineSpriteFrames', 'isRemoteBundle', 'subMetas'):
        meta.setdefault(key, {})
        if not isinstance(meta[key], dict):
            raise ValueError(f'Folder {key} must be an object')
    return meta


def _path_key(path: Path) -> str:
    return str(Path(path).resolve()).replace('/', '\\').casefold()


class IdentityStore:
    """Recover identities without changing the committed identity database early."""
    def __init__(self, state_root: Path, project_root: Path):
        self.state_root = Path(state_root)
        self.project_root = Path(project_root).resolve()
        key = hashlib.sha256(_path_key(self.project_root).encode('utf-8')).hexdigest()
        self.path = self.state_root / 'atlas-identities' / (key + '.json')
        raw = self.path.read_bytes() if self.path.is_file() else None
        self.snapshot = hashlib.sha256(raw).hexdigest() if raw is not None else None
        self.records = json.loads(raw.decode('utf-8-sig')) if raw is not None else {}
        if not isinstance(self.records, dict):
            raise ValueError(f'Identity database must be an object: {self.path}')
        self.pending = copy.deepcopy(self.records)
        self.reads = {}
        self._creator = None

    @staticmethod
    def _read_object(path: Path) -> dict:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(value, dict):
            raise ValueError(f'Identity database must be an object: {path}')
        return value

    def _relative(self, asset: Path) -> str | None:
        resolved = asset.resolve()
        assets = (self.project_root / 'assets').resolve()
        if resolved.is_relative_to(assets):
            return resolved.relative_to(assets).as_posix().casefold()
        # Creator stores asset-relative paths even when a directory is a junction.
        # Publication works with the physical path, so recover the logical name.
        matches = []
        if assets.is_dir():
            for child in assets.iterdir():
                if child.is_dir():
                    physical = child.resolve()
                    if physical != child and resolved.is_relative_to(physical):
                        matches.append(Path(child.name) / resolved.relative_to(physical))
        if len(matches) == 1:
            return matches[0].as_posix().casefold()
        for parent in resolved.parents:
            if parent.name.casefold() == 'mui' and parent.parent.name.casefold() == 'client':
                return resolved.relative_to(parent).as_posix().casefold()
        return None

    def _known(self, asset: Path) -> str | None:
        # A recreated resource must not inherit the deleted resource's identity.
        if not asset.exists():
            return None
        key = _path_key(asset)
        record = self.pending.get(key)
        if record is None and key in self.pending:
            return None
        cached = record if isinstance(record, str) else record.get('uuid') if isinstance(record, dict) else None
        observed = record.get('observed', 0) if isinstance(record, dict) else 0
        database = self.project_root / 'library' / 'uuid-to-mtime.json'
        if self._creator is None:
            self._creator = self._read_object(database) if database.is_file() else {}
        relative = self._relative(asset)
        if relative:
            for identifier, details in self._creator.items():
                if not isinstance(details, dict):
                    continue
                name = details.get('relativePath')
                if isinstance(name, str) and name.replace('\\', '/').casefold() == relative:
                    if not cached or details.get('meta', 0) > observed:
                        return identifier
        return cached if isinstance(cached, str) and cached else None

    def read(self, asset: Path) -> dict:
        asset = Path(asset)
        key = _path_key(asset)
        if key in self.reads:
            return copy.deepcopy(self.reads[key])
        meta_path = Path(str(asset) + '.meta')
        old = {}
        if meta_path.exists():
            raw = meta_path.read_bytes()
            try:
                old = json.loads(raw.decode('utf-8-sig'))
            except (ValueError, UnicodeError):
                old = {}
            valid = isinstance(old, dict) and isinstance(old.get('uuid'), str) and bool(old['uuid'])
            if not valid:
                digest = hashlib.sha256(str(meta_path).encode('utf-8') + raw).hexdigest()
                backup = self.state_root / 'atlas-meta-backup' / (digest + '.meta')
                backup.parent.mkdir(parents=True, exist_ok=True)
                if not backup.exists():
                    backup.write_bytes(raw)
        if not isinstance(old, dict):
            old = {}
        value = old.get('uuid')
        if value is not None and not isinstance(value, str):
            raise ValueError(f'META UUID must be a string: {meta_path}')
        if not isinstance(value, str) or not value:
            reset_plist = asset.suffix.casefold() == '.plist' and bool(old)
            old = {'uuid': self._known(asset) or str(uuid.uuid4())}
            if reset_plist:
                old['importer'] = 'sprite-atlas'
        self.remember(asset, old)
        self.reads[key] = copy.deepcopy(old)
        return copy.deepcopy(old)

    def remember(self, asset: Path, meta: dict) -> None:
        value = meta.get('uuid') if isinstance(meta, dict) else None
        if not isinstance(value, str) or not value:
            raise ValueError(f'Cannot record invalid resource UUID: {asset}')
        key = _path_key(Path(asset))
        self.reads[key] = copy.deepcopy(meta)
        previous = self.pending.get(key)
        if isinstance(previous, dict) and previous.get('uuid') == value:
            return
        self.pending[key] = {'uuid': value, 'observed': int(time.time() * 1000)}

    def stage(self, work_root: Path, publication=None) -> Path | None:
        if self.pending == self.records:
            return None
        target = Path(work_root) / 'atlas-identities' / self.path.name
        write_meta(target, self.pending)
        if publication is not None:
            publication.add(target, self.path)
        return target
