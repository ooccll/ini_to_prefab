"""Atlas cache fingerprints and preservation of imported asset identities."""
import copy
import hashlib
import json
import plistlib
import re
import subprocess
import uuid
from pathlib import Path

from .atlas import SUFFIXES, asset_file, encoder_for
from .toolkit import read_json, sha256, tool


CACHE_VERSION = 2
PACKED_SUFFIXES = ('.png', '.plist', '.json', '.ktx')
METADATA_SUFFIXES = tuple(suffix for suffix in SUFFIXES if suffix.endswith('.meta'))


def cache_file(state_root: Path, target: Path) -> Path:
    key = hashlib.sha256(str(target.resolve()).casefold().encode('utf-8')).hexdigest()
    return state_root / (key + '.json')


def packing_fingerprint(client: Path) -> dict:
    packer = client.parent / 'tools/CocosCreator/project/Tools/TexturePacker/bin/TexturePacker.exe'
    return {'version': 2, 'packing': 'cocos2d-npot-max2048-shape2-border2-pad0-inner0-trimnone-auto-opt-extrude',
            'extraction': 'png-cli-frame-indices-empty-slots-v2', 'naming': 'mui-prefix-preserve-existing-v1',
            'astc': 'linear-6x6-exhaustive',
            'tools': {name: sha256(path) for name, path in
                      [('merge', tool('MergeTgaCli')), ('packer', packer), ('encoder', encoder_for(client))]}}


def source_fingerprint(source: Path, cache: Path | None = None) -> dict:
    """A UITex's companion TGA supplies pixels and participates in cache identity."""
    result = {'source': sha256(source)}
    if source.suffix.casefold() != '.uitex':
        return result
    texture_name = None
    if cache and cache.is_file():
        try:
            previous = read_json(cache)['fingerprint']
            if previous.get('source') == result['source']:
                texture_name = previous.get('sourceTextureName')
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass
    if not isinstance(texture_name, str):
        proc = subprocess.run([str(tool('MergeTgaCli')), '--json', 'info', str(source)],
                              capture_output=True, check=True, timeout=30)
        texture_name = json.loads(proc.stdout.decode('utf-8'))['tga_filename']
    candidates = [source.parent / texture_name] if texture_name else []
    candidates.extend(source.with_suffix(ext) for ext in ('.Tga', '.TGA', '.tga'))
    texture = next((path for path in candidates if path.is_file()), None)
    if texture is None:
        raise FileNotFoundError(f'UITex source texture is missing: {source}')
    result.update(sourceTextureName=texture_name, sourceTextures={str(texture.resolve()): sha256(texture)})
    return result


def reusable(base: Path, cache: Path, fingerprint: dict) -> bool:
    """Packing is independent of Creator's rewrites to metadata and UUIDs."""
    if not cache.is_file():
        return False
    try:
        old = read_json(cache)
        if not isinstance(old, dict):
            return False
        if old.get('version', 1) not in {1, CACHE_VERSION}:
            return False
        files = old['packedFiles'] if old.get('version') == CACHE_VERSION else old['files']
        return old['fingerprint'] == fingerprint and all(
            asset_file(base, suffix).is_file() and sha256(asset_file(base, suffix)) == files[suffix]
            for suffix in PACKED_SUFFIXES)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def atlas_cache_record(base: Path, fingerprint: dict) -> dict:
    return {'version': CACHE_VERSION, 'fingerprint': fingerprint,
            'packedFiles': {suffix: sha256(asset_file(base, suffix)) for suffix in PACKED_SUFFIXES},
            'metadataFiles': {suffix: sha256(asset_file(base, suffix)) for suffix in METADATA_SUFFIXES}}


def metadata_reusable(base: Path, cache: Path) -> bool:
    """Unchanged metadata can use the existing lightweight preparation path."""
    try:
        old = read_json(cache)
        if not isinstance(old, dict) or old.get('version', 1) not in {1, CACHE_VERSION}:
            return False
        files = old['metadataFiles'] if old.get('version') == CACHE_VERSION else old['files']
        return all(asset_file(base, suffix).is_file() and sha256(asset_file(base, suffix)) == files[suffix]
                   for suffix in METADATA_SUFFIXES)
    except (OSError, ValueError, KeyError, TypeError):
        return False


def prepare_cached_atlas(base: Path, work_root: Path, identity: str) -> list[Path]:
    """Rebuild geometry from verified packed data; preserve live identities later.

    Only normal frames seed the metadata. Slice aliases are recreated by the
    existing slice/preservation rules, including aliases unused by this screen.
    Neither the source atlas nor its current metadata is modified here.
    """
    from .core import _write_atlas_meta
    from .atlas import png_size, validate_ktx
    validate_ktx(asset_file(base, '.ktx'), *png_size(asset_file(base, '.png')))
    packed = plistlib.loads(asset_file(base, '.plist').read_bytes())
    frames = {}
    indices = set()
    for name, frame in packed['frames'].items():
        index, image_type = frame_key(name)
        if image_type is None:
            if index in indices:
                raise ValueError(f'Ambiguous existing atlas frame: {base}/{name}')
            indices.add(index)
            frames[name] = frame
    if not frames:
        raise ValueError(f'No normal atlas frames: {base}')
    packed['frames'] = frames
    folder = Path(work_root) / 'cached-atlas-metadata' / hashlib.sha256(str(base.resolve()).casefold().encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / base.name
    asset_file(staged, '.plist').write_bytes(plistlib.dumps(packed, sort_keys=False))
    _write_atlas_meta(staged, packed, identity)
    return [asset_file(base, '.png'), asset_file(staged, '.png.meta'),
            asset_file(staged, '.plist'), asset_file(staged, '.plist.meta')]


def frame_key(name):
    match = re.search(r'_(\d+)(?:__slice(\d+))?\.(?:png|tga)$', name, re.I)
    if not match:
        raise ValueError(f'Cannot reliably identify existing atlas frame: {name}')
    return int(match[1]), int(match[2]) if match[2] else None


def source_frames(cache: Path, directory: Path) -> list[Path] | None:
    """Source cuts are independent of packed payloads and Creator metadata."""
    try:
        records = read_json(cache)['sourceFrames']
        if not isinstance(records, dict) or not records:
            return None
        frames = []
        for name, digest in records.items():
            if not re.fullmatch(r'frame_[0-9]{4,}\.png', name):
                return None
            path = directory / name
            if not path.is_file() or sha256(path) != digest:
                return None
            frames.append(path)
        return frames
    except (OSError, ValueError, KeyError, TypeError):
        return None


def preserve_atlas(base: Path, packed: dict, texture: dict, meta: dict, *, identity_store=None,
                   empty_frames=()) -> tuple[dict, dict, dict]:
    """Regenerate pixels while preserving names, identities and shared INI slices."""
    from .visual import slice_borders
    old_plist = asset_file(base, '.plist')
    if not any(asset_file(base, suffix).exists() for suffix in SUFFIXES):
        return packed, texture, meta
    if not old_plist.is_file():
        raise ValueError(f'Incomplete existing atlas identity: {base}')
    old_packed = plistlib.loads(old_plist.read_bytes())
    if identity_store:
        old_texture = identity_store.read(asset_file(base, '.png'))
        old = identity_store.read(old_plist)
    else:
        from .creator_atlas import IdentityStore
        from .toolkit import PROJECT_ROOT
        store = IdentityStore(PROJECT_ROOT / 'state', base.parent)
        old_texture = store.read(asset_file(base, '.png'))
        old = store.read(old_plist)
    old_subs = old.get('subMetas', {})
    if not isinstance(old_subs, dict):
        old_subs = {}
    packed, texture, meta = copy.deepcopy((packed, texture, meta))
    previous = {}
    # PLIST is the name authority even when its importer metadata was lost.
    for name in dict.fromkeys([*old_packed['frames'], *old_subs]):
        key = frame_key(name)
        if key in previous:
            raise ValueError(f'Ambiguous existing frame identity: {base}/{name}')
        if name in old_subs and not isinstance(old_subs[name], dict):
            raise ValueError(f'Frame META must be an object: {name}')
        previous[key] = name
    current = {}
    for name in meta['subMetas']:
        key = frame_key(name)
        if key in current:
            raise ValueError(f'Ambiguous generated frame identity: {name}')
        current[key] = name
    for key, old_name in previous.items():
        if key not in current:
            index, image_type = key
            if index in empty_frames:
                continue
            original = current.get((index, None))
            if image_type not in {10, 11, 12, 17, 18, 19} or original is None:
                raise ValueError(f'Source update would remove an existing shared frame: {base}/{old_name}')
            clone = copy.deepcopy(meta['subMetas'][original])
            left, right, top, bottom = slice_borders(clone['rawWidth'], clone['rawHeight'], image_type)
            clone.update(borderLeft=left, borderRight=right, borderTop=top, borderBottom=bottom)
            meta['subMetas'][old_name] = clone
            packed['frames'][old_name] = copy.deepcopy(packed['frames'][original])
            current[key] = old_name
    frames, subs = {}, {}
    for key, name in current.items():
        old_name = previous.get(key)
        final_name = old_name or name
        item = copy.deepcopy(meta['subMetas'][name])
        if old_name:
            prior = old_subs.get(old_name, {})
            item['uuid'] = prior.get('uuid') if isinstance(prior.get('uuid'), str) and prior['uuid'] else str(uuid.uuid4())
            fields = ['trimType', 'trimThreshold', 'spriteType', 'subMetas']
            if key[1] is None:
                fields += ['border' + side for side in ('Left', 'Right', 'Top', 'Bottom')]
            for field in fields:
                if field in prior:
                    item[field] = copy.deepcopy(prior[field])
        subs[final_name] = item
        frames[final_name] = packed['frames'][name]
    packed['frames'], meta['subMetas'] = frames, subs
    texture = dict(old_texture, **{k: v for k, v in texture.items() if k in {'width', 'height'}})
    meta['uuid'] = old['uuid']
    if 'importer' in old:
        meta['importer'] = old['importer']
    return packed, texture, meta
