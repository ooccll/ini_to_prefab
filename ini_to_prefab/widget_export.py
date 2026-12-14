"""Consume dependency manifests and convert original INI subtrees as native Widgets."""
from __future__ import annotations

from collections import Counter, OrderedDict
import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import uuid

from .audit import graph_facts
from .core import ConversionOptions, create_migration_plan
from .layout import restrict_layout_to_subtree
from .lua_bind import LuaBindNodeMismatch
from .planning import InputChangedError, check_snapshot, execute_plan
from .report_io import write_report
from .toolkit import call_json, read_json


def _legacy_origins(entry, restored):
    """Recover only missing facts for existing entries. AI selections stay with the supplied manifest."""
    def identity(row, origin):
        return (row['ini'].casefold(), row['node'], origin['record_id'], origin['file'], origin['line'],
                origin.get('host_proven'), origin.get('host_node'), origin.get('host_path'),
                tuple((e.get('file'), e.get('line')) for e in origin.get('evidence', [])))

    fields = ('host_ini', 'receiver_ini', 'instance_name', 'instance_path')
    for group in ('templates', 'ai_templates'):
        provenance = {}
        for row in restored.get(group, []):
            for origin in row['origins']:
                key = identity(row, origin)
                provenance.setdefault(key, set()).add(tuple(origin.get(field, '') for field in fields))
        for row in entry.get(group, []):
            for origin in row['origins']:
                facts = provenance.get(identity(row, origin), set())
                if len(facts) == 1:
                    origin.update(zip(fields, next(iter(facts))))


def _widget_label(value):
    return re.sub(r'[^A-Za-z0-9_]', '_', value).strip('_') or 'Node'


def assign_widget_names(templates, ini, client, names, output_dir=None, *, reserved=()):
    # Only other outputs in this bundle reserve names. A file at the chosen
    # destination is the previous version to read for LuaBind and metadata.
    used = {ini.stem.casefold(), *(name.casefold() for name in names.values()), *(n.casefold() for n in reserved)}
    conflicts = []
    for row in sorted(templates, key=lambda r: (r['source_path'] != ini, r['ini'].casefold(), r['node'])):
        source, node = row['source_path'], row['node']
        identity = (source.relative_to(client).as_posix().casefold(), node)
        label = _widget_label(node)
        base = (label if label.startswith('Widget') else 'Widget' + label)[:100]
        name = names.get(identity, base)
        qualified = f"Widget{_widget_label(source.stem)[:30]}_{base.removeprefix('Widget')}"[:100]
        # Older releases recorded a qualified name even for a collision with
        # the authored file itself. Reuse that file when no other template owns it.
        if (name != base and output_dir is not None and base.casefold() not in used
                and re.fullmatch(re.escape(qualified) + r'(?:_\d+)?', name)
                and (output_dir / (base + '.prefab')).is_file()):
            name = base
        if identity not in names and name.casefold() in used:
            conflicts.append((row, identity, qualified))
            continue
        names[identity] = row['prefab_name'] = name
        used.add(name.casefold())

    for row, identity, qualified in conflicts:
        name, index = qualified, 2
        while name.casefold() in used:
            name = f'{qualified}_{index}'
            index += 1
        names[identity] = row['prefab_name'] = name
        used.add(name.casefold())


def _read_json_snapshot(path: Path):
    content = path.read_bytes()
    return json.loads(content.decode('utf-8-sig')), hashlib.sha256(content).hexdigest()


def load_current_manifest(path: Path, ini: Path, client: Path, *, include_ai=False, assign_names=True, progress=None):
    options = dict(include_ai=include_ai, assign_names=assign_names)
    try:
        return load_manifest(path, ini, client, **options)
    except InputChangedError as exc:
        source = exc.path
        if not source.is_relative_to(client / 'ui') or source.suffix.lower() not in {'.ini', '.lua'}:
            raise
    if progress:
        progress(f'动态模板检测结果已过期，正在重新扫描 {ini.name}（变更文件 {source.relative_to(client)}）')
    try:
        from ui_dependency_tool.report import refresh_conversion_report

        refresh_conversion_report(path, ini, stale_source=source, progress=progress)
    except ModuleNotFoundError as exc:
        if exc.name not in {'tree_sitter', 'tree_sitter_lua'}:
            raise
        raise RuntimeError('自动重扫缺少 Lua 扫描依赖，请安装 ui_dependency_tool/requirements.txt。') from exc
    try:
        manifest = load_manifest(path, ini, client, **options)
    except InputChangedError as exc:
        raise ValueError(f'重新扫描后动态模板检测结果仍与源文件不一致：{exc.path}') from exc
    if progress:
        progress('动态模板检测结果已更新，继续转换')
    return manifest


def load_manifest(path: Path, ini: Path, client: Path, *, include_ai=False, names=None, assign_names=True):
    from ui_dependency_tool.manifest import shared_referrers

    path, ini, client = Path(path).resolve(), ini.resolve(), client.resolve()
    data, digest = _read_json_snapshot(path)
    if data.get('schema_version') == 1 and 'records' in data:
        from ui_dependency_tool.manifest import build_manifest
        data = build_manifest(data)
    if data.get('kind') != 'ini-widget-manifest' or data.get('schema_version') != 1:
        raise ValueError('请选择节点依赖工具生成的 conversion-manifest.json 或 scan.json')
    if Path(data['ui_root']).resolve() != client / 'ui':
        raise ValueError('检测结果不属于当前 INI 的客户端，不能混用不同客户端的模板')
    key = ini.relative_to(client).as_posix()
    interface = next((v for k, v in data['interfaces'].items() if k.casefold() == key.casefold()), None)
    incoming = list(shared_referrers(data['interfaces'], key))
    if interface is None and any(rows['templates'] or (include_ai and rows['ai_templates'])
                                 for _, _, rows in incoming):
        # A scan of a single host can contain the definition only as an input.
        interface = {'unresolved_loads': []}
    if interface is None:
        raise ValueError(f'检测结果没有该界面的模板清单，请先检测 {ini.name}')
    inputs = [{'path': str(path), 'sha256': digest}]
    legacy_pending = {}
    restored = None
    checked = set()

    def recover_entry(owner, entry):
        nonlocal restored
        if 'unresolved_loads' in entry or owner.casefold() in checked:
            return
        checked.add(owner.casefold())
        if restored is None:
            restored = {}
            scan = path.with_name('scan.json')
            if scan != path and scan.is_file():
                try:
                    raw, digest = _read_json_snapshot(scan)
                except (OSError, UnicodeError, json.JSONDecodeError):
                    raw = {}
                if (isinstance(raw, dict) and raw.get('scan_id') == data['scan_id'] and raw.get('ui_root') == data['ui_root']
                        and raw.get('schema_version') == 1 and {'files', 'records', 'default_root'} <= raw.keys()):
                    from ui_dependency_tool.manifest import build_manifest
                    restored = {k.casefold(): v for k, v in build_manifest(raw)['interfaces'].items()}
                    inputs.append({'path': str(scan), 'sha256': digest})
        fresh = restored.get(owner.casefold())
        if (fresh and set(fresh.get('pending', [])) == set(entry.get('pending', []))
                and all(p in fresh['inputs'] and fresh['inputs'][p] == digest for p, digest in entry['inputs'].items())):
            _legacy_origins(entry, fresh)
            entry['unresolved_loads'] = fresh['unresolved_loads']
            entry['inputs'].update(fresh['inputs'])
        elif entry.get('pending'):
            legacy_pending[owner.casefold()] = entry['pending']

    source_snapshots = set()

    def add_inputs(entry):
        for raw, digest in entry.get('inputs', {}).items():
            source = (client / raw).resolve()
            if not source.is_relative_to(client / 'ui'):
                raise ValueError('模板清单含有客户端 ui 目录外的源文件')
            if (source, digest) not in source_snapshots:
                source_snapshots.add((source, digest))
                inputs.append({'path': str(source), 'sha256': digest})

    def rows_for(entry, owner):
        rows = list(entry.get('templates', []))
        if include_ai:
            rows += entry.get('ai_templates', [])
        # Older manifests grouped Lua origins by host interface but omitted the
        # definition file. An exact static host path can still be checked below.
        normalized = []
        for row in rows:
            origins = []
            for origin in row['origins']:
                group = origin['file'] if origin['kind'] == 'ini_reference' else owner
                origin = {'host_ini': group, **origin}
                if row.get('resolution') == 'ai_suggestion':
                    origin['reviewed_ai'] = True
                origins.append(origin)
            normalized.append(dict(row, origins=origins))
        return normalized

    recover_entry(key, interface)
    add_inputs(interface)
    rows = rows_for(interface, key)
    excluded_ai = len(interface.get('ai_templates', []))
    for owner, entry, selected in incoming:
        excluded_ai += len(selected['ai_templates'])
        references = rows_for(selected, owner)
        if not references:
            continue
        add_inputs(entry)
        for row in references:
            # Keep evidence in widgets.json without applying a foreign host's mounts here.
            row['ini'] = key
            for origin in row['origins']:
                origin['reverse_reference'] = True
        rows.extend(references)
    if not any(Path(r['path']) == ini for r in inputs):
        raise ValueError('模板清单缺少主界面源文件快照')
    unresolved_loads = list(interface.get('unresolved_loads', []))
    # Follow proven loads inside referenced template subtrees, with cycle/dedup guards.
    expanded = set()
    index = 0
    while index < len(rows):
        row = rows[index]
        index += 1
        identity = (row['ini'].casefold(), row['node'])
        if identity in expanded:
            continue
        expanded.add(identity)
        nested = next((v for k, v in data['interfaces'].items() if k.casefold() == row['ini'].casefold()), None)
        if not nested:
            continue
        recover_entry(row['ini'], nested)
        candidates = rows_for(nested, row['ini'])
        relevant_unresolved = [fact for fact in nested.get('unresolved_loads', [])
                               if row['node'] == fact['host_node'] or row['node'] in fact['host_path'].split('/')]
        unresolved_loads.extend(fact for fact in relevant_unresolved if fact not in unresolved_loads)
        children = [candidate for candidate in candidates
                    if any(row['node'] == o.get('host_node') or row['node'] in o.get('host_path', '').split('/')
                           for o in candidate['origins'])]
        rows.extend(children)
        if relevant_unresolved or children:
            add_inputs(nested)
    check_snapshot(inputs)
    templates, seen = [], {}
    for row in rows:
        source = (client / row['ini'].replace('\\', '/')).resolve()
        if not source.is_relative_to(client / 'ui/Config/Default') or source.suffix.casefold() != '.ini':
            raise ValueError('动态模板必须来自当前客户端 ui/Config/Default 中的 INI')
        identity = (str(source).casefold(), row['node'])
        if identity in seen:
            existing = seen[identity]['origins']
            existing.extend(origin for origin in row['origins'] if origin not in existing)
            continue
        if not any(Path(r['path']) == source for r in inputs):
            raise ValueError(f'模板源文件缺少扫描快照：{source}')
        seen[identity] = dict(ini=source.relative_to(client).as_posix(), node=row['node'], source_path=source,
                              origins=row['origins'], resolution=row['resolution'], prefab_name=row.get('prefab_name'))
        templates.append(seen[identity])
    if assign_names:
        assign_widget_names(templates, ini, client, {} if names is None else names)
    return {'path': str(path), 'scanId': data['scan_id'], 'inputs': inputs, 'templates': templates,
            'pending': interface.get('pending', []), 'unresolvedLoads': unresolved_loads, 'legacyPending': legacy_pending,
            'excludedAi': 0 if include_ai else excluded_ai,
            'includeAi': include_ai}


def subtree_audit(audit, root):
    if root not in audit['sections']:
        raise ValueError(f"动态模板分节不存在：{audit['input']} [{root}]")
    chosen, pending = set(), [root]
    while pending:
        name = pending.pop()
        if name in chosen:
            raise ValueError('动态模板子树存在循环')
        chosen.add(name)
        pending += audit['graph']['children'].get(name, [])
    result = copy.deepcopy(audit)
    result['sections'] = OrderedDict((n, copy.deepcopy(cfg)) for n, cfg in audit['sections'].items() if n in chosen)
    original_parent = result['sections'][root].get('._Parent', '')
    result['sections'][root]['._Parent'] = ''
    inherited_table = ''
    for main in audit['graph']['roots']:
        inherited_table = audit['sections'][main].get('StringTable', '')
        if inherited_table:
            break
    if inherited_table:
        result['sections'][root].setdefault('StringTable', inherited_table)
    result['graph'] = graph_facts(result['sections'])
    result['sectionCount'] = len(chosen)
    result['typeCounts'] = dict(Counter(cfg.get('._WndType') for cfg in result['sections'].values()))
    for name in ('references', 'scrolls', 'handleFacts', 'buttonFacts'):
        result[name] = [r for r in result.get(name, []) if r['section'] in chosen]
    for r in result['handleFacts']:
        r['children'] = [n for n in r.get('children', []) if n in chosen]
    restrict_layout_to_subtree(result['layout'], result['sections'], root)
    result['visual']['nodes'] = {n: r for n, r in result['visual']['nodes'].items() if n in chosen}
    for evidence in result['lua']['evidence']:
        evidence['sections'] = [n for n in evidence['sections'] if n in chosen]
    result['scriptScrolls'] = {'matches': [], 'warnings': []}
    result['subtreeSelection'] = {'root': root, 'originalParent': original_parent, 'source': audit['input'],
                                 'rootPosition': 'instance_owned', 'inheritedStringTable': inherited_table}
    return result


def generate_widget(row, audit, *, client, visual, prefab_dir, report_dir, namespace, store,
                    generate_meta, host_ini=None, existing_dir=None, previous_prefab=None,
                    publication=None, progress=None, atlas_root=None, widget_sources=None):
    prefab = prefab_dir / (row['prefab_name'] + '.prefab')
    final_prefab = existing_dir / prefab.name if existing_dir else None
    existing = previous_prefab or final_prefab
    options = ConversionOptions(Path(audit['input']), prefab_dir, client, atlas_root=atlas_root, visual_assets=visual,
                                identity_namespace=namespace + '/widget/' + row['node'])
    entry = {'sourceIni': audit['input'], 'sourceNode': row['node'], 'name': row['prefab_name'],
             'origins': row['origins'], 'resolution': row['resolution'],
             **({'assetPath': row['asset_path']} if 'asset_path' in row else {}),
             **{key: row[key] for key in ('sourcePrefab', 'hostNode') if key in row}}
    try:
        plan = create_migration_plan(options, audit, automatic=True, preserve_hierarchy=True,
                                     animation_target_prefab=existing or prefab, existing_prefab=existing,
                                     prefab_path_source=final_prefab, widget_sources=widget_sources)
    except LuaBindNodeMismatch as exc:
        # Only a private Widget already at its final path can be reused in place.
        # Relocation and explicit shared-source refresh have separate ownership rules.
        if (not publication or row.get('shared') or not final_prefab or existing != final_prefab
                or not publication.watch(final_prefab) or not final_prefab.is_file()):
            raise
        warning = dict(code='widget_lua_bind_unmatched', prefab=str(final_prefab), sourceNode=row['node'],
                       nodePath=exc.node_path, reason=str(exc))
        return dict(entry, prefab=str(final_prefab), action='reused', warnings=[warning])
    for node in plan['graphPlan']['nodes']:
        if node['parent'] is None:
            node['name'] = row['prefab_name']
    plan['inputs'] += row.get('manifest_inputs', [])
    if publication:
        for clip in plan['existingAnimationClips'].values():
            for resource in clip['inputs']:
                if publication.watch(Path(resource['path'])) != resource['sha256']:
                    raise RuntimeError('Widget 动画资源在转换期间发生变化')
    meta = existing.with_suffix('.prefab.meta') if existing else None
    if not generate_meta:
        plan['graphPlan'].pop('assetUuid', None)
    elif meta and meta.is_file():
        plan['graphPlan']['assetUuid'] = read_json(meta)['uuid']
    elif 'asset_path' in row:
        # The same subtree may be authored at multiple distinct destinations.
        template_uuid = uuid.UUID(plan['graphPlan']['assetUuid'])
        plan['graphPlan']['assetUuid'] = str(uuid.uuid5(template_uuid, row['asset_path'].casefold()))
    elif host_ini is not None and host_ini != row['source_path']:
        # Each host publishes a separate copy of an external template into its bundle.
        template_uuid = uuid.UUID(plan['graphPlan']['assetUuid'])
        plan['graphPlan']['assetUuid'] = str(uuid.uuid5(template_uuid, host_ini.relative_to(client).as_posix().casefold()))
    report_dir.mkdir(parents=True, exist_ok=True)
    write_report(report_dir / 'plan.json', plan, store=store)
    execute_plan(plan, prefab, report_dir / 'generation.json', dry_run=True, report_store=store)
    result = execute_plan(plan, prefab, report_dir / 'generation.json', report_store=store, progress=progress)
    if not result['ok']:
        raise RuntimeError(f"Widget {row['node']} 生成失败：{result.get('error', '')}")
    from .animation_generation import publish_clip_files
    publish_clip_files(plan['generatedAnimationClips'], prefab, final_prefab, publication)
    if generate_meta and meta and meta.is_file():
        shutil.copy2(meta, prefab.with_suffix('.prefab.meta'))
    refs = call_json('prefab_tool', 'uuid', prefab, '--resolve')
    from .asset_identity import include_embedded_textures
    refs = include_embedded_textures(prefab, refs)
    from .core import SPRITE_MATERIAL_UUID
    external = {f['uuid'] for f in visual.get('fonts', {}).values() if not f.get('publish', True)}
    if visual.get('fallbackFont', {}).get('uuid'):
        external.add(visual['fallbackFont']['uuid'])
    external.update(c['uuid'] for c in plan['existingAnimationClips'].values())
    external.update(plan.get('luaBindMerge', {}).get('assets', {}))
    frame = visual.get('transparentPageFrame', {})
    external.update(v for k, v in frame.items() if k in ('uuid', 'atlasUuid'))
    if shadow_frame := visual.get('shadowWhiteFrame') or visual.get('shadowBlackFrame'):
        external.add(shadow_frame['uuid'])
    missing = [r for r in refs.get('refs', []) if r.get('asset') == '(未找到)' and r.get('uuid') not in external | {SPRITE_MATERIAL_UUID}]
    if missing:
        raise RuntimeError(f"Widget {row['node']} 含未解析资源引用：{missing}")
    from .animations import clip_dependencies
    if not clip_dependencies(prefab, refs.get('refs', []))['ok']:
        raise RuntimeError('Widget 动画包含无法解析的图片引用')
    return {**entry, 'prefab': str(prefab),
            **({'shared': True, 'action': 'refreshed' if existing and existing.is_file() else 'created'}
               if row.get('shared') else {}),
            **({'luaBindMerge': plan['luaBindMerge']} if 'luaBindMerge' in plan else {}),
            'nodeCount': plan['targetNodeCount'],
            'warnings': result['warnings'], 'visualBindings': result.get('visualBindings', {}),
            'layoutRefresh': result.get('layoutRefresh', {'status': 'not_computed'}),
            'runtimeValidation': 'not_computed'}
