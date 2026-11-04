"""Project native embedded SpriteFrames for the older static preview executable.

Only disposable preview copies receive synthetic subMetas. Published Creator
assets and Prefabs keep their native embedded SpriteFrames unchanged.
"""
from contextlib import contextmanager
import copy
import json
from pathlib import Path
import shutil
import tempfile
import uuid

from .asset_identity import include_embedded_textures
from .toolkit import call_json, read_json, write_json


@contextmanager
def projected_prefab(prefab: Path):
    objects = read_json(prefab)
    def contains(value):
        if isinstance(value, dict):
            return value.get('__type__') == 'cc.SpriteFrame' or any(contains(v) for v in value.values())
        return isinstance(value, list) and any(contains(v) for v in value)
    if not contains(objects):
        yield prefab, 0
        return
    assets = next(p for p in prefab.resolve().parents if p.name.lower() == 'assets')
    refs = include_embedded_textures(prefab, call_json('prefab_tool', 'uuid', prefab, '--resolve'))['refs']
    textures = {r['uuid']: r['asset'] for r in refs if r.get('literal')}
    with tempfile.TemporaryDirectory(prefix='ini_sprite_preview_') as folder:
        staged = Path(folder) / 'assets'
        def copy_asset(relative):
            relative = Path(relative.replace('\\', '/'))
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError('Invalid preview asset path')
            source = assets / relative
            target = staged / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if source.is_file(): shutil.copy2(source, target)
        for ref in refs:
            relative = ref.get('asset', '').rsplit('@', 1)[0]
            if not relative or relative == '(未找到)': continue
            copy_asset(relative)
            copy_asset(relative + '.meta')
            if relative.lower().endswith('.plist'):
                import plistlib
                packed = plistlib.loads((assets / relative).read_bytes())
                png = str(Path(relative).parent / packed['metadata']['textureFileName'])
                copy_asset(png); copy_asset(png + '.meta')
            if relative.lower().endswith('.fnt'):
                for png in (assets / relative).parent.glob('*.png'):
                    copy_asset(str(png.relative_to(assets)))
        count = 0
        def rewrite(value):
            nonlocal count
            if isinstance(value, dict):
                if value.get('__type__') == 'cc.SpriteFrame':
                    content = value['content']
                    texture = content['texture']
                    if textures.get(texture) in (None, '(未找到)'):
                        raise ValueError('Embedded SpriteFrame texture is missing')
                    png = staged / textures[texture]
                    meta_path = Path(str(png) + '.meta')
                    meta = read_json(meta_path)
                    identifier = str(uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(content, sort_keys=True)))
                    frame = copy.deepcopy(meta.get('subMetas', {}).get(png.stem, {}))
                    x, y, w, h = content['rect']
                    left, top, right, bottom = content['capInsets']
                    frame.update(uuid=identifier, trimX=x, trimY=y, width=w, height=h,
                                 importer='sprite-frame', rawTextureUuid=texture,
                                 rawWidth=content['originalSize'][0], rawHeight=content['originalSize'][1],
                                 offsetX=content['offset'][0], offsetY=content['offset'][1],
                                 rotated=bool(content.get('rotated', False)), trimType='custom',
                                 borderLeft=left, borderTop=top, borderRight=right, borderBottom=bottom)
                    meta['subMetas']['preview_' + identifier] = frame
                    write_json(meta_path, meta)
                    count += 1
                    return {'__uuid__': identifier}
                return {k: rewrite(v) for k, v in value.items()}
            if isinstance(value, list): return [rewrite(v) for v in value]
            return value
        target = staged / 'Prefab/Preview.prefab'
        write_json(target, rewrite(objects))
        yield target, count
