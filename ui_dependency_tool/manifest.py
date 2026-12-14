"""Versioned, stdlib-only exchange format consumed by ini_to_prefab."""
from __future__ import annotations

import hashlib
import re

from .incremental import path_key


def shared_referrers(interfaces, target):
    """Select incoming edges only when exporting a BaseClassWnd definition itself."""
    key = path_key(target)
    if not key.startswith('ui/config/default/baseclasswnd/'):
        return
    for owner, entry in interfaces.items():
        if path_key(owner) == key:
            continue
        incoming = {group: [row for row in entry.get(group, ()) if path_key(row['ini']) == key]
                    for group in ('templates', 'ai_templates')}
        if incoming['templates'] or incoming['ai_templates']:
            yield owner, entry, incoming


def widget_name(ini, node):
    name = re.sub(r'[^A-Za-z0-9_]', '_', node).strip('_') or 'Node'
    if not name.startswith('Widget'):
        name = 'Widget' + name
    token = hashlib.sha256((ini.replace('\\', '/').casefold() + '\0' + node).encode()).hexdigest()[:10]
    return name[:90] + '_' + token


def _new_interface():
    return {'templates': [], 'ai_templates': [], 'pending': [], 'unresolved_loads': [], 'inputs': {}}


def _add_inputs(interface, snapshot, files):
    inputs = interface['inputs']
    for path, digest in snapshot.items():
        indexed = files.get(path.replace('\\', '/').casefold())
        path = indexed['path'] if indexed else path
        if path not in inputs:
            inputs[path] = digest
        elif inputs[path] != digest:
            # No single on-disk revision can satisfy two different captured hashes.
            inputs[path] = None


def build_manifest(report):
    files = {f['path'].replace('\\', '/').casefold(): f for f in report['files']}
    interfaces = {}
    selected = report.get('selected_ini')
    incremental = report.get('scan_mode') == 'incremental'
    if incremental:
        entry_inputs = {p.casefold(): inputs for p, inputs in report.get('entry_inputs', {}).items()}
        for path in report.get('entry_ini', []):
            interface = interfaces[path] = _new_interface()
            _add_inputs(interface, entry_inputs.get(path.casefold(), {}), files)
    else:
        entries = {p.casefold() for p in report['entry_ini']} if 'entry_ini' in report else None
        for entry in report['files']:
            if (entry['path'].lower().endswith('.ini') and (not selected or entry['path'].casefold() == selected.casefold())
                    and (entries is None or entry['path'].casefold() in entries)):
                interface = interfaces[entry['path']] = _new_interface()
                interface['inputs'][entry['path']] = entry['sha256']

    script_owners = {}
    for ini, paths in report.get('interface_lua', {}).items():
        for path in paths:
            key = path.casefold()
            script_owners.setdefault(key, []).append(ini)
            if not incremental and ini in interfaces and key in files:
                interfaces[ini]['inputs'][path] = files[key]['sha256']

    for record in report['records']:
        source_path = record['file']
        is_lua = source_path.lower().endswith('.lua')
        associated = files.get((source_path[:-4] + '.ini').casefold()) if is_lua else files.get(source_path.casefold())
        candidates = script_owners.get(source_path.casefold()) if is_lua else None
        if not candidates:
            candidates = [selected or (associated['path'] if associated else None)]
        snapshot = record.get('input_hashes', {})
        # A known receiver can also load an unknown target. Keep this evidence so
        # a single-path editor annotation cannot hide an unresolved alternative.
        if record['kind'] in ('ini_reference', 'lua_load'):
            for relation in [*record.get('relations', []), *record.get('other_contexts', [])]:
                if not relation.get('reasons') or not relation.get('host_node'):
                    continue
                owner = selected if selected and record['kind'] == 'ini_reference' else relation.get('host_ini')
                if not owner or (selected and owner.casefold() != selected.casefold()):
                    continue
                interface = interfaces.setdefault(owner, _new_interface())
                fact = {k: relation.get(k, '') for k in ('host_ini', 'receiver_ini', 'host_node', 'host_path',
                                                          'target_ini', 'target_node')}
                fact.update(record_id=record['id'], file=source_path, line=record['line'],
                            kind=record['kind'], method=record['method'], reasons=relation['reasons'])
                if fact not in interface['unresolved_loads']:
                    interface['unresolved_loads'].append(fact)
                if incremental:
                    _add_inputs(interface, snapshot, files)
                else:
                    for path in (source_path, fact['receiver_ini'], *(e['file'] for e in relation.get('evidence', []))):
                        entry = files.get(path.casefold())
                        if entry:
                            interface['inputs'][entry['path']] = entry['sha256']
        if record['status'] == 'unresolved':
            for candidate in candidates:
                if candidate in interfaces:
                    interface = interfaces[candidate]
                    if record['id'] not in interface['pending']:
                        interface['pending'].append(record['id'])
                    if incremental:
                        _add_inputs(interface, snapshot, files)
                    else:
                        source = files.get(source_path.casefold())
                        if source:
                            interface['inputs'][source['path']] = source['sha256']

        groups = [(record.get('relations', []), False, {})]
        if record['status'] == 'unresolved':
            groups += [(review['relations'], True, review.get('input_hashes', {}))
                       for review in record.get('ai_reviews', []) if review.get('status') == 'suggested']
        for relations, ai, review_snapshot in groups:
            for relation in relations:
                owner = selected if selected and record['kind'] == 'ini_reference' else relation.get('host_ini')
                target, node = relation.get('target_ini', ''), relation.get('target_node', '')
                if not owner and selected:
                    owner = selected
                if not owner and 'interface_lua' not in report and not incremental and is_lua and associated:
                    owner = associated['path']
                owners = (owner,) if owner else tuple(path for path in candidates if is_lua and path in interfaces)
                if selected and any(path.casefold() != selected.casefold() for path in owners):
                    continue
                for owner in owners:
                    interface = interfaces.setdefault(owner, _new_interface())
                    if record['status'] == 'unresolved' and record['id'] not in interface['pending']:
                        interface['pending'].append(record['id'])
                    if incremental:
                        _add_inputs(interface, snapshot, files)
                        _add_inputs(interface, review_snapshot, files)
                    target_known = target and (target.casefold() in files or (incremental and (target in snapshot or target in review_snapshot)))
                    if not target_known or not node or 'target_section_missing' in relation.get('reasons', []):
                        continue
                    if not ai and any(code in record.get('reasons', []) for code in ('lua_parse_error', 'lua_analysis_failed')):
                        continue
                    rows = interface['ai_templates' if ai else 'templates']
                    row = next((r for r in rows if r['ini'].casefold() == target.casefold() and r['node'] == node), None)
                    if row is None:
                        row = {'ini': target, 'node': node, 'prefab_name': widget_name(target, node), 'origins': [],
                               'resolution': 'ai_suggestion' if ai else 'target_known'}
                        rows.append(row)
                    origin = {'record_id': record['id'], 'method': record['method'], 'kind': record['kind'],
                              'file': source_path, 'line': record['line'], 'host_node': relation.get('host_node', ''),
                              'host_ini': relation.get('host_ini', ''), 'receiver_ini': relation.get('receiver_ini', ''),
                              # The four-argument AppendContentFromIni overload ignores the rename.
                              'instance_name': '' if record['method'] == 'AppendContentFromIni' and len(record.get('arguments', [])) >= 4
                                               else relation.get('instance_name', ''),
                              'instance_path': relation.get('instance_path', ''),
                              'host_path': relation.get('host_path', ''), 'host_proven': record['status'] == 'resolved' and bool(relation.get('host_node')) and not relation.get('reasons'),
                              'evidence': relation.get('evidence', [])}
                    if origin not in row['origins']:
                        row['origins'].append(origin)
                    if not incremental:
                        paths = [owner, target, source_path, *report.get('analyzed_lua', [])] if selected else [owner, target, source_path]
                        paths += [e['file'] for e in relation.get('evidence', [])]
                        for path in paths:
                            entry = files.get(path.casefold())
                            if entry:
                                interface['inputs'][entry['path']] = entry['sha256']
    if selected:
        interface = interfaces.setdefault(selected, _new_interface())
        if selected.casefold() in files:
            interface['inputs'][selected] = files[selected.casefold()]['sha256']
        for path in report.get('analyzed_lua', []):
            if path.casefold() in files:
                entry = files[path.casefold()]
                interface['inputs'][entry['path']] = entry['sha256']
        interface['pending'] = list(dict.fromkeys(interface['pending'] + [r['id'] for r in report['records'] if r['status'] == 'unresolved']))
    for interface in interfaces.values():
        for key in ('templates', 'ai_templates'):
            interface[key].sort(key=lambda t: (t['ini'].casefold(), t['node']))
    return {'kind': 'ini-widget-manifest', 'schema_version': 1, 'scan_id': report['scan_id'],
            'default_root': report['default_root'], 'ui_root': report['ui_root'], 'selected_ini': selected,
            'selected_directory': report.get('selected_directory'),
            'interfaces': interfaces, 'limits': report.get('limits', []),
            'note': '模板目标已知时可独立导出；宿主仍未知的入口保留原始证据和告警。AI 建议默认不参与自动转换。'}
