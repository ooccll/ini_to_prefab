"""Versioned, stdlib-only exchange format consumed by ini_to_prefab."""
from __future__ import annotations

import hashlib
import re


def widget_name(ini, node):
    name = re.sub(r'[^A-Za-z0-9_]', '_', node).strip('_') or 'Node'
    if not name.startswith('Widget'):
        name = 'Widget' + name
    token = hashlib.sha256((ini.replace('\\', '/').casefold() + '\0' + node).encode()).hexdigest()[:10]
    return name[:90] + '_' + token


def build_manifest(report):
    files = {f['path'].replace('\\', '/').casefold(): f for f in report['files']}
    interfaces = {}
    selected = report.get('selected_ini')
    entries = {p.casefold() for p in report.get('entry_ini', [])} if report.get('scan_mode') == 'subdirectory' else None
    for entry in report['files']:
        if (entry['path'].lower().endswith('.ini') and (not selected or entry['path'].casefold() == selected.casefold())
                and (entries is None or entry['path'].casefold() in entries)):
            interfaces[entry['path']] = {'templates': [], 'ai_templates': [], 'pending': [], 'inputs': {entry['path']: entry['sha256']}}
    for record in report['records']:
        associated = files.get((record['file'][:-4] + '.ini').casefold()) if record['file'].lower().endswith('.lua') else files.get(record['file'].casefold())
        candidate = selected or (associated['path'] if associated else None)
        if candidate in interfaces and record['status'] == 'unresolved':
            entry = interfaces[candidate]
            if record['id'] not in entry['pending']:
                entry['pending'].append(record['id'])
            source = files.get(record['file'].casefold())
            if source:
                entry['inputs'][source['path']] = source['sha256']
        groups = [(record.get('relations', []), False)]
        if record['status'] == 'unresolved':
            groups += [(review['relations'], True) for review in record.get('ai_reviews', []) if review.get('status') == 'suggested']
        for relations, ai in groups:
            for relation in relations:
                owner = selected if selected and record['kind'] == 'ini_reference' else relation.get('host_ini')
                target, node = relation.get('target_ini', ''), relation.get('target_node', '')
                if not owner and selected:
                    owner = selected
                if not owner and record['file'].lower().endswith('.lua'):
                    associated = files.get((record['file'][:-4] + '.ini').casefold())
                    if associated:
                        owner = associated['path']
                if not owner or (selected and owner.casefold() != selected.casefold()):
                    continue
                interface = interfaces.setdefault(owner, {'templates': [], 'ai_templates': [], 'pending': [], 'inputs': {}})
                if record['status'] == 'unresolved' and record['id'] not in interface['pending']:
                    interface['pending'].append(record['id'])
                if not target or not node or 'target_section_missing' in relation.get('reasons', []) or target.casefold() not in files:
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
                          'file': record['file'], 'line': record['line'], 'host_node': relation.get('host_node', ''),
                          'host_path': relation.get('host_path', ''), 'host_proven': record['status'] == 'resolved' and bool(relation.get('host_node')) and not relation.get('reasons'),
                          'evidence': relation.get('evidence', [])}
                if origin not in row['origins']:
                    row['origins'].append(origin)
                paths = [owner, target, record['file'], *report.get('analyzed_lua', [])] if selected else [owner, target, record['file']]
                paths += [e['file'] for e in relation.get('evidence', [])]
                for path in paths:
                    entry = files.get(path.casefold())
                    if entry:
                        interface['inputs'][entry['path']] = entry['sha256']
    if selected:
        interface = interfaces.setdefault(selected, {'templates': [], 'ai_templates': [], 'pending': [], 'inputs': {}})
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
