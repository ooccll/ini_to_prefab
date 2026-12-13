"""Carry authored Creator LuaBind settings into a newly generated symbolic graph."""
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from .node_identity import match_prefab_nodes, prefab_object
from .toolkit import call_json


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
        # The Creator inspector binds a node and hides LuaVariable.type. Retain
        # that metadata even when it no longer describes the node's components.
        names = {n['key']: n['name'] for n in graph['nodes']}
        types = defaultdict(set)
        for component in graph['components']:
            types[component['node']].add(component['type'])
        for key, declared, label in self.typed_nodes:
            if key not in names:
                raise ValueError(f'LuaBind 变量 {label} 引用的节点 {key} 缺失')
            if declared not in types[key]:
                warnings.append({
                    'code': 'lua_bind_type_mismatch', 'variable': label, 'node': names[key], 'nodeKey': key,
                    'declaredType': declared, 'actualComponents': sorted(types[key]),
                    'reason': 'LuaBind 隐藏的 type 与节点组件不匹配，已保留原类型和节点绑定。',
                })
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


def read_lua_bindings(prefab: Path | None, old, graph):
    if not old or not any(obj.get('__type__') == 'cc.LuaBind' for obj in old):
        return None
    try:
        merged, uuids = _remap_bindings(old, graph)
    except ValueError as exc:
        raise ValueError(f'{prefab}：{exc}') from exc
    if not merged.components:
        return None
    if uuids:
        refs = call_json('prefab_tool', 'uuid', prefab, '--resolve')['refs']
        merged.assets = {r['uuid']: r['asset'] for r in refs if r['uuid'] in uuids and r['asset'] != '(未找到)'}
        missing = uuids - merged.assets.keys()
        if missing:
            raise ValueError(f'LuaBind 在目标工程找不到资源：{", ".join(sorted(missing))}（{prefab}）')
    return merged


def _remap_bindings(old, graph):
    result = LuaBindings()
    old_nodes, match = match_prefab_nodes(old, graph, allow_name_fallback=True)
    values, uuids = {}, set()
    component_types = {(c['node'], c['type']) for c in graph['components']}

    def node_key(index):
        if index not in old_nodes:
            raise ValueError(f'LuaBind 引用了预制树以外的节点 {old[index]["_name"]}')
        key = match(index)
        if key is None:
            root = old[0]['data']['__id__']
            path = '/'.join((old[root]['_name'], *old_nodes[index]))
            raise ValueError(f'LuaBind 无法唯一匹配旧节点：{path}')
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
                typed_key = record['attrs']['_node']['$ref']
                required = VARIABLE_TYPES[kind]
                # Handle viewport normalization keeps the source node as a fixed
                # host and moves its ScrollView into this identified child.
                # Only typed ScrollView references follow that component; Node
                # references and LuaBind ownership still point at the source host.
                if required == 'cc.ScrollView' and typed_key.startswith('n/source/') and (typed_key, required) not in component_types:
                    target = 'n/internal/' + typed_key.removeprefix('n/source/') + '/handle-scroll-view'
                    if (target, required) in component_types:
                        record['attrs']['_node'] = {'$ref': target}
                        typed_key = target
                result.typed_nodes.append((typed_key, required, obj['name']))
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
        obj = prefab_object(old, index)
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
            bind = prefab_object(old, ref['__id__'])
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
