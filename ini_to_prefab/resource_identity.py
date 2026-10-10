"""Atlas cache fingerprints and preservation of imported asset identities."""
import copy
import hashlib
import json
import plistlib
import re
from pathlib import Path

from .atlas import SUFFIXES, asset_file, encoder_for
from .toolkit import read_json, sha256, tool


def cache_file(state_root: Path, target: Path) -> Path:
    key = hashlib.sha256(str(target.resolve()).casefold().encode('utf-8')).hexdigest()
    return state_root / (key + '.json')


def packing_fingerprint(client: Path) -> dict:
    packer = client.parent / 'tools/CocosCreator/project/Tools/TexturePacker/bin/TexturePacker.exe'
    return {'version': 1, 'packing': 'cocos2d-no-rotation-max2048', 'astc': 'linear-6x6-exhaustive',
            'tools': {name: sha256(path) for name, path in
                      [('merge', tool('MergeTgaCli')), ('packer', packer), ('encoder', encoder_for(client))]}}


def reusable(base: Path, cache: Path, fingerprint: dict) -> bool:
    if not cache.is_file():
        return False
    try:
        old = read_json(cache)
        return old['fingerprint'] == fingerprint and all(
            asset_file(base, suffix).is_file() and sha256(asset_file(base, suffix)) == old['files'][suffix]
            for suffix in SUFFIXES)
    except (OSError, ValueError, KeyError):
        return False


def frame_key(name):
    match = re.search(r'_(\d+)(?:__slice(\d+))?\.(?:png|tga)$', name, re.I)
    if not match:
        raise ValueError(f'Cannot reliably identify existing atlas frame: {name}')
    return int(match[1]), int(match[2]) if match[2] else None


def preserve_atlas(base: Path, packed: dict, texture: dict, meta: dict) -> tuple[dict, dict, dict]:
    """Use regenerated geometry, retain existing names/UUIDs and all supported aliases."""
    from .visual import slice_borders
    required = [asset_file(base, suffix) for suffix in ('.png.meta', '.plist', '.plist.meta')]
    if not all(p.is_file() for p in required):
        if any(asset_file(base, s).exists() for s in SUFFIXES):
            raise ValueError(f'Incomplete existing atlas identity: {base}')
        return packed, texture, meta
    old_texture, old_packed, old = read_json(required[0]), plistlib.loads(required[1].read_bytes()), read_json(required[2])
    if not old_texture.get('uuid') or not old.get('uuid') or set(old['subMetas']) != set(old_packed['frames']):
        raise ValueError(f'Invalid existing atlas identity: {base}')
    packed, texture, meta = copy.deepcopy((packed, texture, meta))
    previous = {}
    for name, frame in old['subMetas'].items():
        key = frame_key(name)
        if key in previous or not frame.get('uuid'):
            raise ValueError(f'Ambiguous existing frame identity: {base}/{name}')
        previous[key] = name
    current = {}
    for name in meta['subMetas']:
        key = frame_key(name)
        if key in current:
            raise ValueError(f'Ambiguous generated frame identity: {name}')
        current[key] = name
    # Recreate old slice variants, even when the current screen does not use them.
    for key, old_name in previous.items():
        if key not in current:
            index, image_type = key
            original = current.get((index, None))
            if image_type not in {10, 11, 12, 17, 18, 19} or original is None:
                raise ValueError(f'Source update would remove an existing shared frame: {base}/{old_name}')
            clone = copy.deepcopy(meta['subMetas'][original])
            left, right, top, bottom = slice_borders(clone['rawWidth'], clone['rawHeight'], image_type)
            clone.update(borderLeft=left, borderRight=right, borderTop=top, borderBottom=bottom)
            meta['subMetas'][old_name] = clone
            packed['frames'][old_name] = copy.deepcopy(packed['frames'][original])
            current[key] = old_name
    frames, sub_metas = {}, {}
    for key, name in current.items():
        old_name = previous.get(key)
        final_name = old_name or name
        item = copy.deepcopy(meta['subMetas'][name])
        if old_name:
            item['uuid'] = old['subMetas'][old_name]['uuid']
            if key[1] is None:
                for side in ('Left', 'Right', 'Top', 'Bottom'):
                    item['border' + side] = old['subMetas'][old_name].get('border' + side, 0)
        sub_metas[final_name] = item
        frames[final_name] = packed['frames'][name]
    packed['frames'], meta['subMetas'] = frames, sub_metas
    texture = dict(old_texture, **{k: v for k, v in texture.items() if k in {'width', 'height'}})
    meta['uuid'] = old['uuid']
    return packed, texture, meta
