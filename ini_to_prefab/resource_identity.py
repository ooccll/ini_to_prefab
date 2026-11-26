"""Atlas cache fingerprints and preservation of imported asset identities."""
import copy
import hashlib
import json
import plistlib
import stat
import subprocess
import uuid
from pathlib import Path

from .atlas import SUFFIXES, asset_file
from .toolkit import read_json, sha256, tool
from .frame_mapping import frame_mapping, read_frame_mapping, legacy_key, text_dependency
from .workspace import filesystem_path


CACHE_VERSION = 2
PACKED_SUFFIXES = ('.png', '.plist', '.json')
METADATA_SUFFIXES = tuple(suffix for suffix in SUFFIXES if suffix.endswith('.meta'))


class MissingAtlasTexture(FileNotFoundError):
    def __init__(self, source: Path, texture_paths: tuple[Path, ...], source_hash: str):
        super().__init__(f'UITex source texture is missing: {source}')
        self.texture_paths = texture_paths
        self.source_hash = source_hash


def cache_file(state_root: Path, target: Path) -> Path:
    key = hashlib.sha256(str(target.resolve()).casefold().encode('utf-8')).hexdigest()
    return state_root / (key + '.json')


def packing_fingerprint(client: Path) -> dict:
    from .official_resources import tool_fingerprint
    return tool_fingerprint(client, True)


def source_fingerprint(source: Path, cache: Path | None = None) -> dict:
    """A UITex's companion TGA supplies pixels and participates in cache identity."""
    result = {'source': sha256(source)}
    if source.suffix.casefold() != '.uitex':
        return result
    txt, txt_hash = text_dependency(source)
    result.update(sourceFrameTable=str(txt), sourceFrameTableHash=txt_hash)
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
    if texture_name:
        candidates.append(source.parent / str(Path(texture_name).with_suffix('.tga')))
    candidates.extend(source.with_suffix(ext) for ext in ('.Tga', '.TGA', '.tga'))
    texture_paths = tuple(dict.fromkeys(candidates))
    for texture in texture_paths:
        try:
            mode = texture.stat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f'Expected a UITex source texture file: {texture}')
        break
    else:
        raise MissingAtlasTexture(source, texture_paths, result['source'])
    result.update(sourceTextureName=texture_name, sourceTextures={str(texture.resolve()): sha256(texture)})
    return result


def inspect_image_source(source: Path, cache: Path | None = None, *, merge_tga: Path | None = None) -> dict:
    """Identify absent source pixels before consulting any prepared Creator assets."""
    from .single_image import IMAGE_EXTENSIONS
    path = filesystem_path(source)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        if path.is_symlink():
            raise ValueError(f'Broken image source link: {source}')
        return {'missingReason': 'source_missing', 'source': None}
    if not stat.S_ISREG(mode):
        raise ValueError(f'Expected a source image file: {source}')
    if source.suffix.casefold() in IMAGE_EXTENSIONS:
        return {}  # Single-image preparation tracks its own file and CFG.
    try:
        return source_fingerprint(source, cache)
    except MissingAtlasTexture as exc:
        from .atlas import frame_catalog
        from .visual import animation_groups
        frame_catalog(source, merge_tga=merge_tga)
        animation_groups(source)
        if sha256(source) != exc.source_hash:
            raise RuntimeError(f'Atlas source changed during preparation: {source}')
        return {'missingReason': 'source_texture_missing', 'source': exc.source_hash,
                'sourceTextures': {str(texture): None for texture in exc.texture_paths}}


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

    Only official frames seed the metadata. Old converter slice aliases are
    discarded; per-use borders live in native embedded SpriteFrames instead.
    Neither the source atlas nor its current metadata is modified here.
    """
    from .core import _write_atlas_meta
    packed = plistlib.loads(asset_file(base, '.plist').read_bytes())
    frames = {}
    indices = set()
    mapping = read_frame_mapping(base, packed['frames'])
    for name, frame in packed['frames'].items():
        index, image_type = mapping[name]
        if image_type is None:
            if index in indices:
                raise ValueError(f'Ambiguous existing atlas frame: {base}/{name}')
            indices.add(index)
            frames[name] = frame
    if not frames:
        raise ValueError(f'No normal atlas frames: {base}')
    # Keep legacy aliases until the caller has validated the matching JSON;
    # visual preparation then removes them from all three representations.
    folder = Path(work_root) / 'cached-atlas-metadata' / hashlib.sha256(str(base.resolve()).casefold().encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    staged = folder / base.name
    asset_file(staged, '.plist').write_bytes(plistlib.dumps(packed, sort_keys=False))
    _write_atlas_meta(staged, packed, identity)
    return [asset_file(base, '.png'), asset_file(staged, '.png.meta'),
            asset_file(staged, '.plist'), asset_file(staged, '.plist.meta')]


def frame_key(name):
    """Legacy-only compatibility helper; official resources use frame_mapping."""
    return legacy_key(name)


def source_frames(cache: Path, directory: Path, *, expected_names=None) -> list[Path] | None:
    """Source cuts are independent of packed payloads and Creator metadata."""
    try:
        records = read_json(cache)['sourceFrames']
        if not isinstance(records, dict) or not records:
            return None
        if expected_names is not None and set(records) != set(expected_names):
            return None
        frames = []
        for name, digest in records.items():
            if Path(name).name != name or '/' in name or '\\' in name or not name.lower().endswith('.png'):
                return None
            path = directory / name
            if not path.is_file() or sha256(path) != digest:
                return None
            frames.append(path)
        return frames
    except (OSError, ValueError, KeyError, TypeError):
        return None


def preserve_atlas(base: Path, packed: dict, texture: dict, meta: dict, *, identity_store=None,
                   empty_frames=(), entries=None) -> tuple[dict, dict, dict]:
    """Preserve normal-frame identities while keeping the official output names."""
    old_plist = asset_file(base, '.plist')
    if not any(asset_file(base, suffix).exists() for suffix in SUFFIXES):
        return packed, texture, meta
    if not old_plist.is_file():
        from .icon_single_image import is_icon_uitex
        if is_icon_uitex(Path(str(base) + '.uitex')) and not asset_file(base, '.plist.meta').exists():
            from .single_image import validate as validate_single
            previous_texture = validate_single(base)
            previous_frame = previous_texture['subMetas'][base.name]
            mapping = frame_mapping(packed['frames'], entries)
            matches = [name for name, key in mapping.items() if key == (0, None)]
            if len(matches) != 1:
                raise ValueError(f'Cannot map the existing single icon to atlas frame 0: {base}')
            meta = copy.deepcopy(meta)
            sub = meta['subMetas'][matches[0]]
            for field in ('uuid', 'trimType', 'trimThreshold', 'borderLeft', 'borderRight', 'borderTop', 'borderBottom'):
                if field in previous_frame:
                    sub[field] = previous_frame[field]
            texture = dict(previous_texture, width=texture['width'], height=texture['height'], subMetas={})
            return packed, texture, meta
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
    old_mapping = read_frame_mapping(base, old_packed['frames'])
    new_mapping = frame_mapping(packed['frames'], entries)
    # PLIST is the name authority even when its importer metadata was lost.
    for name in dict.fromkeys([*old_packed['frames'], *old_subs]):
        if name not in old_mapping:
            raise ValueError(f'META contains an unknown atlas frame: {base}/{name}')
        key = old_mapping[name]
        if key[1] is not None:
            continue
        if key in previous:
            raise ValueError(f'Ambiguous existing frame identity: {base}/{name}')
        if name in old_subs and not isinstance(old_subs[name], dict):
            raise ValueError(f'Frame META must be an object: {name}')
        previous[key] = name
    current = {}
    for name in meta['subMetas']:
        key = new_mapping[name]
        if key[1] is not None:
            continue
        if key in current:
            raise ValueError(f'Ambiguous generated frame identity: {name}')
        current[key] = name
    for key, old_name in previous.items():
        if key not in current:
            index, _ = key
            if index in empty_frames:
                continue
            raise ValueError(f'Source update would remove an existing shared frame: {base}/{old_name}')
    frames, subs = {}, {}
    for key, name in current.items():
        old_name = previous.get(key)
        final_name = name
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
