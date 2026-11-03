"""Validate identities against the entire Creator asset tree, including linked roots."""
import os
from pathlib import Path

from .toolkit import read_json


def definitions(value, trail=''):
    if isinstance(value, dict):
        if isinstance(value.get('uuid'), str):
            yield value['uuid'], trail or '$'
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                yield from definitions(child, trail + '/' + str(key))
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from definitions(child, trail + '/' + str(i))


def verify_project_identities(files: dict, assets: Path) -> list[dict]:
    expected = {}
    records = []
    for target, source in files.items():
        target = Path(target).resolve()
        if target.suffix != '.meta': continue
        for identifier, key in definitions(read_json(source)):
            location = (target, key)
            if identifier in expected and expected[identifier] != location:
                raise ValueError(f'Duplicate output UUID {identifier}: {expected[identifier]} and {location}')
            expected[identifier] = location
            records.append({'uuid': identifier, 'meta': str(target), 'key': key})
    seen_dirs = set()
    for folder, directories, names in os.walk(assets, followlinks=True):
        folder = Path(folder)
        physical = folder.resolve()
        if physical in seen_dirs:
            directories[:] = []
            continue
        seen_dirs.add(physical)
        directories[:] = [n for n in directories if not n.startswith('.')]
        for name in names:
            if name.startswith('.') or not name.endswith('.meta'): continue
            path = (folder / name).resolve()
            # The transaction's replacement has already been checked above. A
            # damaged old META must not prevent its validated repair from publishing.
            if path in files:
                continue
            for identifier, key in definitions(read_json(path)):
                if identifier in expected and expected[identifier] != (path, key):
                    raise ValueError(f'Creator UUID conflict: {identifier} belongs to {path} ({key}); output uses {expected[identifier]}. Move duplicate result packages outside assets before converting.')
    return records


def verify_published_identities(records):
    cache = {}
    for record in records:
        path = record['meta']
        if path not in cache: cache[path] = dict((key, uid) for uid, key in definitions(read_json(Path(path))))
        if cache[path].get(record['key']) != record['uuid']:
            raise ValueError(f'Creator resource identity changed during publication: {path} {record["key"]}')
