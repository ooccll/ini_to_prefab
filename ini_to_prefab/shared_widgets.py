"""Route BaseClassWnd sections to assets owned by their source INI."""
from collections import deque
from pathlib import Path
from urllib.parse import quote
import hashlib
import uuid

from ui_dependency_tool.source import Sources, decode

from .audit import graph_facts
from .node_identity import prefab_object
from .planning import logical_identity, node_file_id
from .toolkit import call_json, read_json, write_json
from .workspace import valid_windows_filename


def _file_id(objects, obj):
    info = obj.get('_prefab')
    return prefab_object(objects, info['__id__']).get('fileId') if info else None


def _source_id(identity, section):
    return node_file_id(identity, 'n/source/' + quote(section, safe=''))


def _subtree_shape(objects, root):
    """Compare every node, child order and component type, independent of Creator's new IDs."""
    seen = set()
    shape = []
    pending = [root]
    while pending:
        index = pending.pop()
        obj = prefab_object(objects, index)
        if index in seen or obj.get('__type__') != 'cc.Node':
            raise ValueError('公共控件的节点树包含重复或无效引用')
        seen.add(index)
        children = obj.get('_children', [])
        components = [prefab_object(objects, ref['__id__'])['__type__'] for ref in obj.get('_components', [])]
        shape.append((obj['_name'], len(children), sorted(t for t in components if t != 'cc.LuaBind')))
        pending.extend(ref['__id__'] for ref in reversed(children))
    return shape


class SharedWidgets:
    def __init__(self, ini, client, prefab_root, namespace):
        self.client = client
        self.default = client / 'ui/Config/Default'
        self.root = self.default / 'BaseClassWnd'
        self.prefabs = prefab_root
        self.namespace = namespace
        self.assets = next(p for p in prefab_root.parents if p.name.casefold() == 'assets')
        self.index = Sources(ini) if ini.is_relative_to(self.default) else None
        self.inputs = {}
        self.documents = {}
        self.names = {}
        self.legacy = {}

    def document(self, source):
        if source not in self.documents:
            data = source.read_bytes()
            self.inputs[source] = hashlib.sha256(data).hexdigest()
            self.documents[source] = self.index.parse_ini(source.relative_to(self.client).as_posix(), decode(data)[0])
        return self.documents[source]

    def path(self, source, node):
        if not source.is_relative_to(self.root):
            return None
        if source not in self.names:
            names = {}
            groups = {}
            for section in self.document(source).sections:
                name = section if section.startswith('Widget') else 'Widget' + section
                if not valid_windows_filename(name) or len(name) > 96:
                    name = 'Widget_' + hashlib.sha256(section.encode()).hexdigest()[:24]
                groups.setdefault(name.casefold(), []).append(section)
                names[section] = name
            for sections in groups.values():
                for section in sections:
                    if len(sections) > 1 or names[section].casefold() == source.stem.casefold():
                        names[section] += '_' + hashlib.sha256(section.encode()).hexdigest()[:12]
            if len(set(n.casefold() for n in names.values())) != len(names):
                raise ValueError(f'公共控件文件名冲突：{source}')
            self.names[source] = names
        if node not in self.names[source]:
            raise ValueError(f'公共控件分节不存在：{source} [{node}]')
        return self.prefabs / source.relative_to(self.default).with_suffix('') / (self.names[source][node] + '.prefab')

    def route(self, row):
        target = self.path(row['source_path'], row['node'])
        if target:
            row.update(shared=True, prefab_name=target.stem, asset_path=target.relative_to(self.assets).as_posix())
        return target

    def reserved_names(self, source):
        if not source.is_relative_to(self.root):
            return ()
        return [self.path(source, node).stem for node in self.document(source).sections]

    def owner_at(self, target):
        """Reverse only a canonical path that maps to an actual source section."""
        if not target.is_relative_to(self.prefabs / 'BaseClassWnd'):
            return None
        directory = target.parent.relative_to(self.prefabs)
        source = (self.default / directory).with_name(directory.name + '.ini')
        if source.is_relative_to(self.root) and source.is_file():
            for node in self.document(source).sections:
                if self.path(source, node) == target:
                    return source, node
        return None

    def discover(self, ini, manifest, extra=()):
        """Augment proven manifest loads with explicit references in reached subtrees."""
        if not self.index:
            return manifest
        result = dict(manifest or dict(path=None, scanId=None, inputs=[], templates=[], pending=[],
                                      unresolvedLoads=[], excludedAi=0, includeAi=False))
        templates = list(result['templates'])
        rows = {(r['source_path'], r['node']): r for r in templates}
        pending = deque([(ini, None), *rows, *((r['source_path'], r['node']) for r in extra)])
        unresolved = list(result['unresolvedLoads'])
        pending_ids = list(result['pending'])
        visited = set()

        def add(source, node, origin=None):
            key = source, node
            if key not in rows:
                row = dict(source_path=source, ini=source.relative_to(self.client).as_posix(), node=node,
                           resolution='target_known', origins=[])
                rows[key] = row
                templates.append(row)
                pending.append(key)
            origins = rows[key]['origins']
            if origin and not any(o['kind'] == 'ini_reference' and o.get('file', '').casefold() == origin['file'].casefold()
                                  and o.get('host_node') == origin['host_node'] for o in origins):
                origins.append(origin)

        # Opening the defining INI explicitly refreshes its published sections.
        if ini.is_relative_to(self.root):
            for node in self.document(ini).sections:
                if self.path(ini, node).is_file():
                    add(ini, node)
        while pending:
            source, root = pending.popleft()
            if (source, root) in visited:
                continue
            visited.add((source, root))
            doc = self.document(source)
            for host, cfg in doc.sections.items():
                raw = cfg.get('RefPath', '')
                if not raw or (root and root not in doc.chain(host)):
                    continue
                relative = self.index.canonical(raw)
                target = (self.client / relative).resolve()
                if target.suffix.casefold() != '.ini' or not target.is_relative_to(self.root):
                    continue
                node = cfg.get('RefNode', '')
                record_id = hashlib.sha256(f'{doc.path}:{host}:RefPath'.encode()).hexdigest()[:20]
                origin = dict(kind='ini_reference', method='RefPath/RefNode', file=doc.path,
                              record_id=record_id, line=doc.key_lines[host, 'RefPath'],
                              host_ini=doc.path, host_node=host, host_path='/'.join(doc.chain(host)),
                              receiver_ini=doc.path, host_proven=True, target_ini=relative, target_node=node)
                if target.is_file() and node in self.document(target).sections:
                    add(target, node, origin)
                else:
                    origin['reasons'] = ['target_section_missing' if target.is_file() else 'target_ini_missing']
                    if not any(r['record_id'] == record_id for r in unresolved):
                        unresolved.append(origin)
                    if record_id not in pending_ids:
                        pending_ids.append(record_id)
        if not manifest and not templates and not unresolved:
            return None
        for row in templates:
            self.route(row)
        inputs = list(result['inputs'])
        for source, digest in self.inputs.items():
            snapshot = dict(path=str(source), sha256=digest)
            if snapshot not in inputs:
                inputs.append(snapshot)
        return dict(result, templates=templates, inputs=inputs, unresolvedLoads=unresolved, pending=pending_ids)

    def confirmed_main(self, target, source):
        """Only a root generated for this exact source can authenticate a moved main or extracted child."""
        if not source.is_relative_to(self.root):
            return None
        roots = graph_facts(self.document(source).sections)['roots']
        if len(roots) != 1:
            return None
        objects = call_json('prefab_tool', 'info', target, '--id', 'all')['objects']
        root = prefab_object(objects, objects[0]['data']['__id__'])
        identity = logical_identity(self.namespace, source, self.client)
        if _file_id(objects, root) == _source_id(identity, roots[0]):
            return objects
        return None

    def owns(self, target, source, node, *, publication=None):
        objects = call_json('prefab_tool', 'info', target, '--id', 'all')['objects']
        root_id = objects[0]['data']['__id__']
        root = prefab_object(objects, root_id)
        identity = logical_identity(self.namespace + '/widget/' + node, source, self.client)
        if _file_id(objects, root) == _source_id(identity, node):
            return True
        # Extracting a section in Creator can replace every fileId. Never infer ownership
        # from a filename or a single leaf, or use a private copy as proof.
        if (not publication or root.get('_name') != node or not root.get('_children')
                or target != self.path(source, node)):
            return False
        main = target.parent / (source.stem + '.prefab')
        if not publication.watch(main):
            return False
        original = self.confirmed_main(main, source)
        if not original:
            return False
        expected = _source_id(logical_identity(self.namespace, source, self.client), node)
        matches = [i for i, obj in enumerate(original) if obj.get('__type__') == 'cc.Node'
                   and _file_id(original, obj) == expected]
        return (len(matches) == 1 and matches[0] != original[0]['data']['__id__']
                and _subtree_shape(original, matches[0]) == _subtree_shape(objects, root_id))

    def prepare(self, row, host, publication, generate_meta):
        """Check ownership before reusing or explicitly refreshing a shared asset."""
        source, node = row['source_path'], row['node']
        target = self.assets / row['asset_path']
        meta = target.with_suffix('.prefab.meta')
        key = hashlib.sha256(str(target.resolve()).casefold().encode()).hexdigest()
        state = publication.journal_root / 'shared-widgets' / (key + '.json')
        record = read_json(state) if publication.watch(state) else {}
        publication.add_lock(target)
        exists = publication.watch(target)
        has_meta = publication.watch(meta) if generate_meta or meta.exists() else False
        if has_meta and (not exists or not read_json(meta).get('uuid')):
            raise ValueError(f'公共控件预制与 META 不完整：{target}')
        source_id = source.relative_to(self.client).as_posix()
        if exists and (record.get('sourceNode', node) != node or Path(record.get('sourceIni', source_id)) != Path(source_id)
                       or not self.owns(target, source, node, publication=publication)):
            raise ValueError(f'公共控件路径已被其他或无法确认来源的预制占用：{target}（预期 {source_id}#{node}）')
        digest = self.inputs[source]
        if publication.watch(source) != digest:
            raise ValueError(f'公共控件 INI 在转换期间发生变化：{source}')
        if exists and source != host:
            warnings = []
            if record.get('sha256') != digest:
                warnings.append(dict(code='shared_widget_source_changed' if record else 'shared_widget_snapshot_unknown',
                                     sourceIni=source_id, sourceNode=node, prefab=str(target)))
            metadata = {}
            if generate_meta and not has_meta:
                identity = logical_identity(self.namespace + '/widget/' + node, source, self.client)
                template_uuid = uuid.uuid5(uuid.NAMESPACE_URL, identity + '/prefab')
                metadata['missingMetaUuid'] = str(uuid.uuid5(template_uuid, row['asset_path'].casefold()))
            return dict(shared=True, action='reused', sourceIni=str(source), sourceNode=node, name=target.stem,
                        prefab=str(target), assetPath=row['asset_path'], origins=row['origins'],
                        resolution=row['resolution'], warnings=warnings, **metadata)
        staged = publication.work / 'shared-widgets' / state.name
        write_json(staged, dict(sourceIni=source_id, sourceNode=node, sha256=digest))
        publication.add(staged, state)
        return None
