"""Carry authored Creator LuaBind settings into a newly generated symbolic graph."""
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from urllib.parse import unquote

from .toolkit import call_json, sha256


LUA_VALUE_TYPES = {'cc.LuaVariable', 'cc.LuaConstVariable', 'cc.LuaVariableTable'}
VARIABLE_TYPES = ('cc.Node', 'cc.Sprite', 'cc.Label', 'cc.Button', 'cc.Toggle', 'cc.EditBox',
                  'cc.Slider', 'cc.PageView', 'cc.ScrollView', 'cc.ProgressBar', 'cc.Widget',
                  'cc.VideoPlayer', 'cc.WebView', 'cc.Layout', 'cc.RichText')


@dataclass
class LuaBindings:
    components: list[dict] = field(default_factory=list)
    values: list[dict] = field(default_factory=list)
    protected: set[str] = field(default_factory=set)
    typed_nodes: list[tuple[str, str, str]] = field(default_factory=list)
    assets: dict[str, str] = field(default_factory=dict)

    def apply(self, graph, warnings):
        types = {(c['node'], c['type']) for c in graph['components']}
        for key, required, label in self.typed_nodes:
            if (key, required) not in types:
                raise ValueError(f'LuaBind 变量 {label} 要求节点 {key} 带有 {required}')
        graph['components'].extend(self.components)
        if self.values:
            graph['objects'] = self.values
        root = [c['attrs'] for c in self.components if c['node'] == graph['root']]
        if len(root) == 1 and (root[0].get('scriptPath') or '').strip():
            warnings[:] = [w for w in warnings if w['code'] != 'frame_drag_export_requires_lua_bind']

    def summary(self):
        return {'components': len(self.components), 'valueObjects': len(self.values), 'assets': self.assets,
                'bindings': [{'node': c['node'], 'scriptPath': c['attrs'].get('scriptPath', '')}
                             for c in self.components]}


def read_lua_bindings(prefab: Path | None, objects, identity, inputs):
    if prefab is None or not prefab.is_file():
        return None
    inputs.append({'path': str(prefab.resolve()), 'sha256': sha256(prefab)})
    if not call_json('prefab_tool', 'find', prefab, '--comp', 'cc.LuaBind')['count']:
        return None
    old = call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']
    from .planning import symbolic_plan
    try:
        merged, uuids = _remap_bindings(old, symbolic_plan(objects, identity))
    except ValueError as exc:
        raise ValueError(f'{prefab}：{exc}') from exc
    if uuids:
        refs = call_json('prefab_tool', 'uuid', prefab, '--resolve')['refs']
        merged.assets = {r['uuid']: r['asset'] for r in refs if r['uuid'] in uuids and r['asset'] != '(未找到)'}
        missing = uuids - merged.assets.keys()
        if missing:
            raise ValueError(f'LuaBind 在目标工程找不到资源：{", ".join(sorted(missing))}（{prefab}）')
    return merged


def _object_at(objects, index):
    if type(index) is not int or not 0 <= index < len(objects):
        raise ValueError(f'LuaBind 包含无效对象引用 {index}')
    return objects[index]


def _node_matcher(old, graph):
    root = old[0]['data']['__id__']
    paths, file_ids, names = defaultdict(list), defaultdict(list), defaultdict(list)
    new_paths = {}
    for node in graph['nodes']:
        key = node['key']
        path = new_paths[node['parent']] + (node['name'],) if node['parent'] else ()
        new_paths[key] = path
        paths[path].append(key)
        file_ids[node['fileId']].append(key)
        names[node['name']].append(key)

    old_nodes = {}
    pending = [(root, ())]
    while pending:
        index, path = pending.pop()
        old_nodes[index] = path
        for child in reversed(old[index].get('_children', [])):
            child_id = child['__id__']
            pending.append((child_id, path + (old[child_id]['_name'],)))
    old_names = Counter(old[i]['_name'] for i in old_nodes)
    old_paths = Counter(old_nodes.values())
    old_file_ids = {}
    for i in old_nodes:
        info = old[i].get('_prefab')
        if info:
            old_file_ids[i] = _object_at(old, info['__id__']).get('fileId')
    file_id_counts = Counter(old_file_ids.values())
    # Reserve known identities even if that old node has no bindings of its own.
    matched = {keys[0]: i for i, fid in old_file_ids.items()
               if file_id_counts[fid] == 1 and len(keys := file_ids.get(fid, ())) == 1}
    matched[graph['root']] = root

    @cache
    def node_key(index):
        node = _object_at(old, index)
        if index not in old_nodes:
            raise ValueError(f'LuaBind 引用了预制树以外的节点 {node["_name"]}')
        path = old_nodes[index]
        if index == root:
            candidates = [graph['root']]
        else:
            file_id = old_file_ids.get(index)
            candidates = file_ids.get(file_id) if file_id and file_id_counts[file_id] == 1 else None
            if not candidates and old_paths[path] == 1:
                candidates = paths.get(path)
            if not candidates and old_names[node['_name']] == 1:
                candidates = names.get(node['_name'])
        if not candidates or len(candidates) != 1 or matched.setdefault(candidates[0], index) != index:
            raise ValueError(f'LuaBind 无法唯一匹配旧节点：{"/".join((old[root]["_name"], *path))}')
        return candidates[0]

    return old_nodes, node_key


def _remap_bindings(old, graph):
    result = LuaBindings()
    old_nodes, match = _node_matcher(old, graph)
    values, uuids = {}, set()

    def node_key(index):
        key = match(index)
        # Both source nodes and generated child nodes carry their owning INI section.
        result.protected.add(unquote(key.split('/')[2]))
        return key

    def value_key(index, obj):
        if index in values:
            return values[index]
        key = values[index] = f'lua/value/{len(values)}'
        record = {'key': key, 'type': obj['__type__']}
        result.values.append(record)
        try:
            record['attrs'] = {k: remap(v) for k, v in obj.items() if k != '__type__'}
        except ValueError as exc:
            raise ValueError(f'{obj.get("name") or obj.get("tableName") or key}：{exc}') from exc
        if obj['__type__'] == 'cc.LuaVariable' and obj.get('_node'):
            kind = obj.get('type', 0)
            if type(kind) is int and 0 < kind < len(VARIABLE_TYPES):
                result.typed_nodes.append((record['attrs']['_node']['$ref'], VARIABLE_TYPES[kind], obj['name']))
        return key

    def remap(value):
        if isinstance(value, list):
            return [remap(v) for v in value]
        if not isinstance(value, dict):
            return value
        if '__uuid__' in value:
            uuids.add(value['__uuid__'])
        if '__id__' not in value:
            return {k: remap(v) for k, v in value.items()}
        index = value['__id__']
        obj = _object_at(old, index)
        typ = obj['__type__']
        if typ == 'cc.Node':
            key = node_key(index)
        elif typ in LUA_VALUE_TYPES:
            key = value_key(index, obj)
        else:
            raise ValueError(f'LuaBind 引用了无法迁移的对象 {index}（{typ}）')
        return {'$ref': key}

    bindings = []
    for index in old_nodes:
        for ref in old[index].get('_components', []):
            bind = _object_at(old, ref['__id__'])
            if bind['__type__'] != 'cc.LuaBind':
                continue
            if bind.get('node') != {'__id__': index}:
                raise ValueError(f'LuaBind 组件归属与旧节点 {old[index]["_name"]} 不一致')
            bindings.append((node_key(index), bind))
    # Keep output ordering stable if the old and new sibling orders differ.
    for owner, bind in sorted(bindings, key=lambda entry: entry[0]):
        try:
            attrs = {k: remap(v) for k, v in bind.items() if k not in ('__type__', 'node')}
        except ValueError as exc:
            raise ValueError(f'{owner} 的 LuaBind（{bind.get("scriptPath", "")}）：{exc}') from exc
        for name in ('variables', 'constVariables', 'variablesTable'):
            attrs.setdefault(name, [])
        result.components.append({'key': f'lua/bind/{len(result.components)}', 'type': 'cc.LuaBind',
                                  'node': owner, 'attrs': attrs})
    return result, uuids
