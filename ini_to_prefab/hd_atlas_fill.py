"""Resolve the target atlas frames used as solid or transparent fills."""
from io import BytesIO
import json
from pathlib import Path
import plistlib
from uuid import UUID
from xml.parsers.expat import ExpatError

from PIL import Image

from .creator_atlas import parse_numbers


def verified_atlas_fill(hd, manifest, atlas, name, *, transparent):
    suffixes = ('.plist', '.plist.meta', '.png', '.png.meta', '.json')
    base = hd.project / 'assets' / atlas
    if manifest.get('assetsRoot'):
        staged = Path(manifest['assetsRoot']) / atlas
        if any(staged.with_suffix(suffix).exists() for suffix in suffixes):
            base = staged
    paths = {suffix: base.with_suffix(suffix) for suffix in suffixes}
    if not all(path.is_file() for path in paths.values()):
        return None
    files = hd.read_inputs(paths.values())
    entries = {suffix: files[path.resolve()] for suffix, path in paths.items()}
    try:
        plist = plistlib.loads(entries['.plist'])
        frame = plist['frames'][name]
        meta = json.loads(entries['.plist.meta'].decode('utf-8-sig'))
        sprite = meta['subMetas'][name]
        atlas_uuid = str(UUID(meta['uuid']))
        sprite_uuid = str(UUID(sprite['uuid']))
        texture_uuid = str(UUID(json.loads(entries['.png.meta'].decode('utf-8-sig'))['uuid']))
        x, y, w, h = parse_numbers(frame['frame'], 4)
        rotated = frame['rotated']
        if ((transparent and rotated) or sprite.get('rotated', False) != rotated
                or plist['metadata']['textureFileName'] != paths['.png'].name
                or sprite['importer'] != 'sprite-frame' or sprite['rawTextureUuid'] != texture_uuid
                or meta['rawTextureUuid'] != texture_uuid
                or [sprite[key] for key in ('trimX', 'trimY', 'width', 'height')] != [x, y, w, h]):
            return None
        game_frames = json.loads(entries['.json'].decode('utf-8-sig'))
        game_frame = next(entry for entry in game_frames if entry.get('name') == name)
        if game_frame['rotated'] != rotated or game_frame['rect'] != {'x': x, 'y': y, 'w': w, 'h': h}:
            return None
        if not transparent and (
                parse_numbers(frame['sourceSize'], 2) != (w, h) or parse_numbers(frame['offset'], 2) != (0, 0)
                or (sprite['rawWidth'], sprite['rawHeight'], sprite['offsetX'], sprite['offsetY']) != (w, h, 0, 0)
                or game_frame['originalSize'] != {'w': w, 'h': h} or game_frame['offset'] != {'x': 0, 'y': 0}):
            return None
        with Image.open(BytesIO(entries['.png'])) as png:
            # Transparent button fills also need a clear one-pixel filtering margin.
            margin = 1 if transparent else 0
            packed_w, packed_h = (h, w) if rotated else (w, h)
            box = (x - margin, y - margin, x + packed_w + margin, y + packed_h + margin)
            if w <= 0 or h <= 0 or box[0] < 0 or box[1] < 0 or box[2] > png.width or box[3] > png.height:
                return None
            pixels = png.crop(box).convert('RGBA')
            if transparent:
                if pixels.getchannel('A').getbbox():
                    return None
            elif pixels.getextrema() != ((255, 255),) * 4:
                return None
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration, ExpatError, plistlib.InvalidFileException):
        return None
    return {'uuid': sprite_uuid, 'atlasUuid': atlas_uuid, 'asset': atlas.with_suffix('.plist').as_posix() + '@' + name}
