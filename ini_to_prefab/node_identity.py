"""Source identity and node matching across conversions."""
from collections import Counter, defaultdict
from collections.abc import Iterable
from functools import cache
from urllib.parse import quote

from .toolkit import call_json, sha256


def source_section(node: dict) -> str | None:
    origin = node.get('_migrationOrigin', {})
    return origin['section'] if origin.get('kind') == 'source' else None


def source_node_ids(objects: list[dict]) -> dict[str, int]:
    return {section: index for index, node in enumerate(objects)
            if node.get('__type__') == 'cc.Node' and (section := source_section(node)) is not None}


def logical_node_key(objects, index):
    node = objects[index]
    origin = node.get('_migrationOrigin') or {}
    if origin.get('kind') == 'source':
        return 'n/source/' + quote(origin['section'], safe='')
    if origin.get('kind') == 'internal':
        return 'n/internal/' + quote(origin['owner'], safe='') + '/' + quote(origin['role'], safe='')
    parent = node.get('_parent')
    prefix = logical_node_key(objects, parent['__id__']) if parent else 'n/path'
    return prefix + '/' + quote(node['_name'], safe='')


def read_existing_prefab(prefab, inputs):
    if prefab is None or not prefab.is_file():
        return None
    inputs.append({'path': str(prefab.resolve()), 'sha256': sha256(prefab)})
    return call_json('prefab_tool', 'info', prefab, '--id', 'all')['objects']


def prefab_object(objects, index):
    if type(index) is not int or not 0 <= index < len(objects):
        raise ValueError(f'预制包含无效对象引用 {index}')
    return objects[index]


def match_prefab_nodes(old, graph, *, allow_name_fallback=False):
    """Match old nodes to new graph keys by unique identity or root-relative path."""
    old_root = old[0]['data']['__id__']
    new_root = graph['root']
    paths, file_ids, names = defaultdict(list), defaultdict(list), defaultdict(list)
    new_paths = {}
    for node in graph['nodes']:
        key = node['key']
        path = new_paths[node['parent']] + (node['name'],) if node['parent'] else ()
        new_paths[key] = path
        paths[path].append(key)
        file_ids[node['fileId']].append(key)
        names[node['name']].append(key)

    old_paths, old_file_ids = {}, {}
    pending = [(old_root, ())]
    while pending:
        index, path = pending.pop()
        if index in old_paths:
            raise ValueError('旧预制的节点树包含重复引用')
        node = prefab_object(old, index)
        old_paths[index] = path
        if info := node.get('_prefab'):
            if file_id := prefab_object(old, info['__id__']).get('fileId'):
                old_file_ids[index] = file_id
        for child in reversed(node.get('_children', [])):
            child_id = child['__id__']
            pending.append((child_id, path + (prefab_object(old, child_id)['_name'],)))
    old_name_counts = Counter(old[index]['_name'] for index in old_paths)
    old_path_counts = Counter(old_paths.values())
    old_file_id_counts = Counter(old_file_ids.values())
    # Reserve stable identities even if their old nodes have no settings to carry over.
    matched = {keys[0]: index for index, file_id in old_file_ids.items()
               if index != old_root and old_file_id_counts[file_id] == 1
               and len(keys := file_ids.get(file_id, ())) == 1}
    matched[new_root] = old_root

    @cache
    def node_key(index):
        if index not in old_paths:
            return None
        if index == old_root:
            return new_root
        path = old_paths[index]
        file_id = old_file_ids.get(index)
        candidates = file_ids.get(file_id) if old_file_id_counts[file_id] == 1 else None
        if not candidates and old_path_counts[path] == 1:
            candidates = paths.get(path)
        if not candidates and allow_name_fallback and old_name_counts[old[index]['_name']] == 1:
            candidates = names.get(old[index]['_name'])
        if candidates and len(candidates) == 1 and matched.setdefault(candidates[0], index) == index:
            return candidates[0]
        return None

    return old_paths, node_key


def available_child_name(preferred: str, siblings: Iterable[str], *, ignore_case=False) -> str:
    occupied = {name.casefold() for name in siblings} if ignore_case else set(siblings)
    name = preferred
    while (name.casefold() if ignore_case else name) in occupied:
        name += '_'
    return name
