"""Preserve or infer the DX editor's single prefab-path annotation per node."""
from collections import defaultdict
from pathlib import Path

from .node_identity import logical_node_key, match_prefab_nodes, prefab_object, source_section


COMPONENT_TYPE = 'cc.NodeLoadPrefab-EditorOnly'


def _file_key(path):
    return str(path).replace('\\', '/').casefold()


def _source_key(value):
    path, _, section = value.strip().partition('#')
    return _file_key(path), section


def _note_text(component, field):
    value = component.get(field)
    return value if isinstance(value, str) and value.strip() else ''


def _source_path(sections, node):
    parts, seen = [], set()
    while node in sections:
        if node in seen:
            return []
        seen.add(node)
        parts.append(node)
        node = sections[node].get('._Parent')
    return list(reversed(parts))


def collect_prefab_loads(main, widget_audits, sources, manifest, client, destination, *, reused=()):
    assets = next(p for p in destination.parents if p.name.casefold() == 'assets')
    directory = destination.parent.relative_to(assets)
    originals = {_file_key(path.relative_to(client)): audit['sections'] for path, audit in sources.items()}
    shared_receivers = {id(audit): row for row, audit in widget_audits if row.get('shared')}
    shared_paths = {row['asset_path'] for row in manifest['templates'] if row.get('shared')}
    main_source = _file_key(Path(main['input']).relative_to(client))
    outputs = defaultdict(list)
    publications = [(None, main)] + [(row['node'], selected) for row, selected in widget_audits]
    for root, audit in publications:
        key = _file_key(Path(audit['input']).relative_to(client))
        outputs[key].append((root, audit))

    # A subtree can occur both as a standalone Widget and inside another
    # Widget. Match an actual instance creation and its complete descendant
    # path, preserving any explicit runtime rename.
    mounts = defaultdict(set)
    for row in manifest['templates']:
        for origin in row['origins']:
            if (origin.get('reverse_reference') or not origin.get('host_proven')
                    or origin['kind'] not in ('ini_reference', 'lua_load')):
                continue
            instance = row['node'] if origin['kind'] == 'ini_reference' else origin.get('instance_name')
            path = origin.get('instance_path')
            if not path and instance and origin.get('host_path'):
                path = origin['host_path'].replace('\\', '/') + '/' + instance
            if path:
                mounts[(_file_key(origin['host_ini']), path)].add((_file_key(row['ini']), row['node']))

    def record(origin, prefab_path):
        if origin['kind'] not in ('ini_reference', 'lua_load'):
            return
        name = origin.get('host_node', '')
        host = _file_key(origin.get('host_ini'))
        receiver = _file_key(origin.get('receiver_ini') or host)
        actual = origin.get('host_path', '').replace('\\', '/').split('/')
        evidence = {k: origin[k] for k in ('record_id', 'kind', 'method', 'file', 'line', 'host_ini', 'host_path',
                                            'target_ini', 'target_node', 'reasons') if k in origin}
        evidence['source'] = 'reviewed_ai' if origin.get('reviewed_ai') else 'static'
        evidence['prefabPath'] = prefab_path
        sections = originals.get(receiver, {})
        matched = False
        chain = _source_path(sections, name)
        if chain and (prefab_path is None or origin.get('host_proven') or origin.get('reviewed_ai')):
            destinations = []
            if origin['kind'] == 'ini_reference' and actual == chain and host == receiver:
                destinations = [audit for _, audit in outputs[receiver] if name in audit['sections']]
            else:
                # The innermost known instance owns the receiver. Conflicting
                # definitions at the same mount path cannot select a Widget.
                for depth in range(len(actual), 0, -1):
                    definitions = mounts.get((host, '/'.join(actual[:depth])))
                    if definitions:
                        candidates = [(root, audit) for root, audit in outputs[receiver]
                                      if (receiver, root) in definitions and root in chain and
                                      chain[chain.index(root) + 1:] == actual[depth:]]
                        if origin.get('receiver_ini') and len({root for root, _ in candidates}) == 1:
                            destinations = [audit for _, audit in candidates]
                        break
                else:
                    if host == receiver and actual == chain:
                        destinations = [audit for root, audit in outputs[receiver] if root is None]
            for audit in destinations:
                matched = True
                entries = audit.setdefault('nodeLoadPrefabs', {}).setdefault(name, [])
                note = evidence
                shared = shared_receivers.get(id(audit))
                if shared and prefab_path and prefab_path not in shared_paths and receiver != main_source:
                    # A shared asset cannot point into whichever host bundle generated it first.
                    # Keep the private destination and its call site in that host's report.
                    warning = dict(code='shared_widget_host_specific_load', sharedWidget=shared['asset_path'],
                                   hostNode=name, **evidence)
                    warnings = main.setdefault('nodeLoadPrefabWarnings', [])
                    if warning not in warnings:
                        warnings.append(warning)
                    note = dict(evidence, prefabPath=None, reasons=['host_specific_widget_path'])
                if note not in entries:
                    entries.append(note)
                pending = manifest.get('legacyPending', {}).get(host)
                if pending:
                    audit.setdefault('nodeLoadLegacyPending', {})[name] = pending
        if not matched and prefab_path:
            # A reused receiver already has its authored annotations. Its subtree
            # did not enter the generation pass and has no binding to write here.
            if any(_file_key(file) == receiver and root in actual for file, root in reused):
                return
            warnings = main.setdefault('nodeLoadPrefabWarnings', [])
            warning = dict(code='node_load_prefab_host_unresolved', hostNode=name, receiverIni=receiver, **evidence)
            if warning not in warnings:
                warnings.append(warning)

    for row in manifest['templates']:
        path = row.get('asset_path') or (directory / (row['prefab_name'] + '.prefab')).as_posix()
        for origin in row['origins']:
            if not origin.get('reverse_reference'):
                record(dict(origin, target_ini=row['ini'], target_node=row['node']), path)
    for origin in manifest['unresolvedLoads']:
        record(origin, None)


def _existing_paths(builder, old, graph, source, *, sources_only=False):
    if not old or not any(obj.get('__type__') == COMPONENT_TYPE for obj in old):
        return {}
    old_paths, match = match_prefab_nodes(old, graph)
    new_ids = {logical_node_key(builder.objects, index): index for index, obj in enumerate(builder.objects)
               if obj.get('__type__') == 'cc.Node'}
    root_name = old[old[0]['data']['__id__']]['_name']
    entries = {}
    for index, parts in old_paths.items():
        candidates = set()
        evidence = {'sourcePrefab': str(source), 'existingNodePath': '/'.join((root_name, *parts))}
        for ref in old[index].get('_components', []):
            component = prefab_object(old, ref['__id__'])
            if component.get('__type__') != COMPONENT_TYPE:
                continue
            path = _note_text(component, 'prefabPath')
            ini = _note_text(component, 'iniSource')
            if not ini and (sources_only or not path):
                continue
            if component.get('node') == {'__id__': index}:
                candidates.add((path, ini))
            else:
                builder.report['warnings'].append(dict(code='node_load_prefab_existing_owner_mismatch',
                                                       existingPrefabPath=path, existingIniSource=ini, **evidence))
        if not candidates:
            continue
        if len(candidates) != 1:
            builder.report['warnings'].append(dict(code='node_load_prefab_existing_component_ambiguous',
                                                   candidates=sorted(candidates), **evidence))
            continue
        (path, ini), = candidates
        if (key := match(index)) is None:
            builder.report['warnings'].append(dict(code='node_load_prefab_existing_node_unmatched',
                                                   existingPrefabPath=path, existingIniSource=ini, **evidence))
            continue
        entries[new_ids[key]] = dict(source='existing_prefab', existingPrefabPath=path, existingIniSource=ini, **evidence)
    return entries


def _review_covers(fact, suggestion):
    return (fact['record_id'] == suggestion['record_id'] and fact['host_path'] == suggestion['host_path']
            and _file_key(fact.get('host_ini', '')) == _file_key(suggestion.get('host_ini', ''))
            and (not fact.get('target_ini') or _file_key(fact['target_ini']) == _file_key(suggestion['target_ini']))
            and (not fact.get('target_node') or fact['target_node'] == suggestion['target_node']))


def bind_prefab_loads(builder, audit, *, old=None, graph=None, source=None, sources_only=False, widget_sources=None):
    warnings = builder.report['warnings']
    warnings.extend(audit.get('nodeLoadPrefabWarnings', []))
    automatic = audit.get('nodeLoadPrefabs', {})
    existing = {}
    for index, evidence in _existing_paths(builder, old, graph, source, sources_only=sources_only).items():
        name = source_section(builder.objects[index]) or logical_node_key(builder.objects, index)
        existing[name] = (index, evidence)
    for name in dict.fromkeys((*automatic, *existing)):
        origins = automatic.get(name, [])
        targets = sorted({o['prefabPath'] for o in origins if o['prefabPath']})
        reviewed = [o for o in origins if o['source'] == 'reviewed_ai' and o['prefabPath']]
        # A reviewed call in one instance cannot resolve an unknown branch of
        # the same call in another instance of this Widget.
        unresolved = any(not o['prefabPath'] and not any(_review_covers(o, suggestion) for suggestion in reviewed)
                         for o in origins)
        binding = {'candidates': targets, 'origins': origins}
        builder.visual_bindings.setdefault(name, {})['nodeLoadPrefab'] = binding
        legacy = audit.get('nodeLoadLegacyPending', {}).get(name)
        if legacy:
            binding['pendingRecords'] = legacy
        if len(targets) > 1:
            status = 'multiple_targets'
        elif legacy:
            status = 'legacy_manifest_needs_rescan'
        elif unresolved or not targets:
            status = 'target_unresolved'
        else:
            status = 'mapped'
        path = targets[0] if status == 'mapped' else None
        source_values = {o['target_ini'].replace('\\', '/') + '#' + o['target_node'] for o in origins
                         if path and o['prefabPath'] == path and o.get('target_ini') and o.get('target_node')}
        ini = next(iter(source_values)) if len(source_values) == 1 else ''
        old_match = existing.get(name)
        caps = builder.visual_assets.get('hdCapabilities', {}) if path or old_match else {}
        if old_match:
            _, old_binding = old_match
            if origins:
                binding['automaticStatus'] = status
            old_path, old_ini = old_binding['existingPrefabPath'], old_binding['existingIniSource']
            migrated = None
            if widget_sources and old_path and not (
                    ini and old_ini and _source_key(ini) != _source_key(old_ini)):
                known_source = old_ini or ini or widget_sources.legacy_source(old_path)
                migrated = widget_sources.shared_path(known_source, old_path, old_only=True)
                if migrated:
                    if _file_key(old_path) != _file_key(migrated):
                        binding['migratedFrom'] = old_path
                    old_path, ini = migrated, known_source
            path_conflict = path and old_path and _file_key(path) != _file_key(old_path)
            source_conflict = ini and old_ini and _source_key(ini) != _source_key(old_ini)
            if path_conflict or source_conflict:
                warnings.append(dict(code='node_load_prefab_existing_conflict', node=name,
                                     automaticPrefabPath=path, automaticIniSource=ini, prefabPath=old_path,
                                     **old_binding))
            binding.update(old_binding)
            path = old_path or ('' if source_conflict else path or '')
            ini = old_ini or ('' if path_conflict else ini)
            if widget_sources and (migrated or old_ini and caps.get('nodeLoadPrefabIniSource')):
                path = widget_sources.resolve(ini, path, name, old_binding, warnings)
            status = 'mapped'
        if status == 'mapped' and not caps.get('nodeLoadPrefabEditorOnly'):
            status = 'component_unavailable'
        elif ini and not caps.get('nodeLoadPrefabIniSource') and old_match and old_binding['existingIniSource']:
            if path:
                warnings.append(dict(code='node_load_prefab_ini_source_unavailable', node=name, iniSource=ini))
            else:
                status = 'ini_source_unavailable'
        if status == 'mapped':
            node = old_match[0] if old_match else builder.node_ids[name]
            component = builder.add({'__type__': COMPONENT_TYPE, '_name': '',
                                     '_objFlags': 16, 'node': {'__id__': node}, '_enabled': True,
                                     'prefabPath': path or '', '_id': '',
                                     **({'iniSource': ini} if ini and caps.get('nodeLoadPrefabIniSource') else {})})
            builder.objects[node]['_components'].append({'__id__': component})
            binding.update(status=status, prefabPath=path)
            if ini and caps.get('nodeLoadPrefabIniSource'):
                binding['iniSource'] = ini
            continue
        binding['status'] = status
        warnings.append({'code': 'node_load_prefab_' + status, 'node': name, 'candidates': targets})
