"""Content-addressed Cocos scripts shipped with generated Prefabs."""
from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

from .toolkit import read_json, write_json


NAMES = ('LegacyToggleVisual', 'LegacyAnimate', 'LegacyTextOverflow', 'LegacyTextSizing', 'LegacyEditPadding',
         'LegacyScrollBar', 'LegacyHandleLayout', 'LegacyFlexLayout', 'Yoga')


def runtime_asset(name):
    if name not in NAMES: raise ValueError(f'Unknown runtime asset: {name}')
    source = Path(__file__).parent / 'runtime' / ('vendor/Yoga.js' if name == 'Yoga' else name + '.js')
    content = source.read_text(encoding='utf-8')
    if name == 'LegacyFlexLayout':
        content = content.replace("'./Yoga'", repr('./' + Path(runtime_asset('Yoga')['path']).stem))
    digest = hashlib.sha256(content.encode('utf-8')).hexdigest()
    identity = 'toggle-visual' if name == 'LegacyToggleVisual' else name
    identifier = uuid.uuid5(uuid.NAMESPACE_URL, 'ini-to-prefab/' + identity + '/' + digest)
    # Creator serializes script class IDs as five hex digits + base64 triples.
    raw = identifier.hex
    alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
    class_id = raw[:5]
    for i in range(5, 32, 3):
        number = int(raw[i:i + 3], 16)
        class_id += alphabet[number >> 6] + alphabet[number & 63]
    return {'path': 'Scripts/IniToPrefab/' + name + '_' + digest[:12] + '.js',
            'content': content, 'sha256': digest, 'classId': class_id,
            'meta': {'ver': '1.0.5', 'uuid': str(identifier), 'isPlugin': False,
                     'loadPluginInWeb': True, 'loadPluginInNative': True,
                     'loadPluginInEditor': False, 'subMetas': {}}}


def toggle_asset():
    return runtime_asset('LegacyToggleVisual')


def materialize_runtime_assets(specs, output: Path, *, dry_run=False):
    if not specs: return []
    assets = next((p for p in output.parents if p.name.lower() == 'assets'), None)
    if assets is None:
        raise ValueError('Runtime adapter requires a Prefab inside a Creator assets directory')
    allowed = {spec['path']: spec for spec in map(runtime_asset, NAMES)}
    if any(spec['path'].startswith('Scripts/IniToPrefab/LegacyFlexLayout_') for spec in specs):
        if runtime_asset('Yoga') not in specs: raise ValueError('Flex adapter is missing its Yoga dependency')
    targets = []
    for spec in specs:
        if spec != allowed.get(spec.get('path')):
            raise ValueError('Runtime adapter changed since planning; recreate the plan')
        target = assets / spec['path']
        meta = Path(str(target) + '.meta')
        if target.exists() and target.read_bytes() != spec['content'].encode('utf-8'):
            raise ValueError(f'Runtime adapter content conflict: {target}')
        if meta.exists() and read_json(meta).get('uuid') != spec['meta']['uuid']:
            raise ValueError(f'Runtime adapter UUID conflict: {meta}')
        targets.append((target, meta, spec))
    if not dry_run:
        for target, meta, spec in targets:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not meta.exists(): write_json(meta, spec['meta'])
            if not target.exists(): target.write_bytes(spec['content'].encode('utf-8'))
    return [str(p) for target, meta, _ in targets for p in (target, meta)]


def watch_runtime_assets(publication, assets: Path):
    for spec in map(runtime_asset, NAMES):
        target = assets / spec['path']
        publication.watch(target)
        publication.watch(Path(str(target) + '.meta'))


def preserve_runtime_asset(source: Path, target: Path):
    """Protect local edits and retain Creator's rewritten script metadata."""
    if not target.exists(): return
    if target.suffix == '.meta':
        if read_json(source).get('uuid') != read_json(target).get('uuid'):
            raise ValueError(f'Runtime adapter UUID conflict: {target}')
        source.write_bytes(target.read_bytes())
    elif source.read_bytes() != target.read_bytes():
        raise ValueError(f'Runtime adapter content conflict: {target}')
