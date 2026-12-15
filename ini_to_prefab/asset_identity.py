"""Validate identities against the entire Creator asset tree, including linked roots."""
import os
from pathlib import Path

from .toolkit import call_json, read_json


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


def _project_metas(assets):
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
            if not name.startswith('.') and name.endswith('.meta'):
                yield folder / name


def verify_project_identities(files: dict, assets: Path, *, removed=(), changed_only=False) -> list[dict]:
    """Record all output identities and check their uniqueness in the project."""
    from .frame_mapping import frame_mapping
    candidates = {Path(target).resolve(): Path(source) for target, source in files.items()}
    expected = {}
    checked = {}
    removed = {Path(path).resolve() for path in removed}
    records = []
    for target, source in files.items():
        target = Path(target).resolve()
        if target.suffix != '.meta': continue
        meta = read_json(source)
        mapping = {}
        if target.name.lower().endswith('.plist.meta'):
            json_target = Path(str(target)[:-len('.plist.meta')] + '.json')
            json_source = candidates.get(json_target, json_target)
            if json_source.is_file():
                mapping = frame_mapping(meta.get('subMetas', {}), read_json(json_source))
            else:
                # Identity verification also accepts ordinary non-INI atlases.
                # Without mapping evidence, record only their exact frame key.
                try:
                    mapping = frame_mapping(meta.get('subMetas', {}))
                except ValueError:
                    mapping = {}
        entries = list(definitions(meta))
        installed = set()
        if changed_only:
            try:
                installed = set(entries if Path(source).resolve() == target else definitions(read_json(target)))
            except (OSError, ValueError):
                # Missing or damaged destinations cannot establish a prior identity.
                pass
        for identifier, key in entries:
            location = (target, key)
            if identifier in expected and expected[identifier] != location:
                raise ValueError(f'Duplicate output UUID {identifier}: {expected[identifier]} and {location}')
            expected[identifier] = location
            if (identifier, key) not in installed:
                checked[identifier] = location
            record = {'uuid': identifier, 'meta': str(target), 'key': key}
            if key.startswith('/subMetas/') and key[len('/subMetas/'):] in mapping:
                index, alias = mapping[key[len('/subMetas/'):]]
                if alias is None:
                    record['frame'] = index
            records.append(record)
    if not checked:
        return records

    for meta_path in _project_metas(assets):
        path = meta_path.resolve()
        # The transaction's replacement has already been checked above. A
        # damaged old META must not prevent its validated repair from publishing.
        if path in candidates or path in removed:
            continue
        for identifier, key in definitions(read_json(path)):
            if identifier in checked and checked[identifier] != (path, key):
                raise ValueError(f'Creator UUID conflict: {identifier} belongs to {path} ({key}); output uses {checked[identifier]}. Move duplicate result packages outside assets before converting.')
    return records


def verify_published_identities(records):
    """Check the installed identities and retain the actual META data for resolution."""
    expected = {}
    for record in records:
        expected.setdefault(Path(record['meta']), []).append(record)
    installed = {}
    for path, entries in expected.items():
        installed[path] = read_json(path)
        actual = {key: uid for uid, key in definitions(installed[path])}
        for record in entries:
            if actual.get(record['key']) != record['uuid']:
                raise ValueError(f'Creator resource identity changed during publication: {path} {record["key"]}')
    return installed


class PublishedAssets:
    """A single publication shares verified META data and one lazy fallback search."""

    def __init__(self, assets: Path, installed: dict, inputs, *, progress=None):
        self.assets = assets
        self.by_uuid = {}
        self._remaining = None
        self._progress = progress
        # Identity records store physical paths. Only accept resources reachable
        # through this Creator project, including the HD directory junctions.
        roots = {assets.resolve(): Path()}
        roots.update({p.resolve(): Path(p.name) for p in assets.iterdir() if p.is_dir()})
        paths = dict.fromkeys(inputs)
        paths.update(installed)
        for path, meta in paths.items():
            for root, relative in roots.items():
                if path.is_relative_to(root):
                    alias = relative / path.relative_to(root)
                    if (assets / alias).resolve() == path:
                        self._index(alias, meta)
                    break

    def _index(self, relative, meta=None):
        if meta is None:
            try:
                meta = read_json(self.assets / relative)
            except (OSError, ValueError):
                return  # An unreadable META cannot establish a resource identity.
        if not isinstance(meta, dict):
            return
        # Match prefab_tool uuid --resolve: only the root and direct subMetas
        # define assets. UUIDs nested in importer settings are not references.
        asset = relative.with_suffix('').as_posix()
        if isinstance(meta.get('uuid'), str):
            self.by_uuid.setdefault(meta['uuid'], asset)
        children = meta.get('subMetas')
        if isinstance(children, dict):
            for key, child in children.items():
                if isinstance(child, dict) and isinstance(child.get('uuid'), str):
                    self.by_uuid.setdefault(child['uuid'], asset + '@' + key)

    def references(self, prefab, *, ignored=()):
        result = call_json('prefab_tool', 'uuid', prefab)
        refs = result['refs']
        refs.extend(_embedded_textures(prefab))
        wanted = {ref['uuid'] for ref in refs if ref['uuid'] not in ignored and ref['uuid'] not in self.by_uuid}
        if wanted:
            if self._remaining is None:
                if self._progress:
                    self._progress('正在工程中反查本次资源清单以外的 UUID')
                self._remaining = _project_metas(self.assets)
            for path in self._remaining:
                self._index(path.relative_to(self.assets))
                if all(uid in self.by_uuid for uid in wanted):
                    break
        for ref in refs:
            ref['asset'] = self.by_uuid.get(ref['uuid'], '(未找到)')
        result['count'] = len(refs)
        return result


def _embedded_textures(prefab):
    """Creator's native SpriteFrame serializer uses a UUID string in content.texture."""
    embedded = []
    def walk(value, index, trail=''):
        if isinstance(value, dict):
            if value.get('__type__') == 'cc.SpriteFrame':
                texture = value.get('content', {}).get('texture')
                if isinstance(texture, str) and texture:
                    embedded.append({'id': index, 'type': objects[index].get('__type__', ''),
                                     'field': trail + '.content.texture', 'uuid': texture, 'literal': True})
            for key, child in value.items():
                walk(child, index, (trail + '.' if trail else '') + key)
        elif isinstance(value, list):
            for i, child in enumerate(value): walk(child, index, trail + '.' + str(i))
    objects = call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']
    for index, obj in enumerate(objects):
        walk(obj, index)
    return embedded


def include_embedded_textures(prefab: Path, references: dict, *, assets_root: Path | None = None) -> dict:
    """Probe additional dependencies and retain their actual location for UUID repair."""
    import copy
    import tempfile
    from .toolkit import write_json
    embedded = _embedded_textures(prefab)
    if not embedded:
        return references
    assets = assets_root or next((p for p in Path(prefab).resolve().parents if p.name.lower() == 'assets'), None)
    if assets is None:
        raise ValueError('Embedded SpriteFrame requires a Prefab inside Creator assets')
    with tempfile.TemporaryDirectory(prefix='ini_sprite_refs_') as directory:
        probe = Path(directory) / 'references.prefab'
        write_json(probe, [{'__type__': 'cc.Prefab', 'data': {'__id__': 1}},
            {'__type__': 'cc.Node', '_name': 'SpriteFrameReferences', '_parent': None,
             '_children': [], '_components': [], 'textures': [{'__uuid__': r['uuid']} for r in embedded]}])
        resolved = call_json('prefab_tool', 'uuid', probe, '--resolve', '--assets', assets)
    by_uuid = {r['uuid']: r for r in resolved['refs']}
    result = copy.deepcopy(references)
    for ref in embedded:
        result['refs'].append(dict(by_uuid[ref['uuid']], **ref))
    result['count'] = len(result['refs'])
    return result
