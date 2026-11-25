from __future__ import annotations

from .node_identity import source_node_ids, source_section
from .planning import simplify


def automatic_lua_blockers(audit: dict, name: str) -> list[str]:
    """Only direct Lua evidence blocks static structural simplification."""
    lua = audit.get('lua', {})
    direct = [e for e in lua.get('evidence', []) if name in e.get('sections', [])]
    if direct:
        return ['lua_direct_reference']
    return []


def lua_simplification_warnings(audit: dict, changes: list[dict]) -> list[dict]:
    """Keep indirect Lua access explicitly unverified after structural removal."""
    lua = audit.get('lua', {})
    if not (lua.get('files') or lua.get('dependencies') or lua.get('evidence')):
        return []
    return [{'code': 'lua_indirect_access_unverified', 'node': change['source'],
             'operation': change['operation'],
             'reason': '静态结构精简未发现该节点的直接 Lua 引用；匿名、索引或动态路径访问尚未验证。'}
            for change in changes if change['operation'] in {'collapse_handle', 'merge_button_background'}]


def automatic_decisions(objects: list[dict], audit: dict, *, preserve_hierarchy=False) -> tuple[dict, dict]:
    """Try the actual simplifier, preserving every rejected candidate and its reason."""
    decisions = {'collapseHandles': [], 'buttonBackgrounds': [], 'buttonLabels': []}
    review = {'mode': 'static-with-direct-lua-protection', 'runtimeVerified': False,
              'candidates': [], 'warnings': []}
    current = objects

    def attempt(kind, operation, name):
        nonlocal current
        record = {'section': name, 'operation': kind}
        if preserve_hierarchy and kind != 'buttonLabels':
            record.update(status='retained', reason='preserve_hierarchy_requested')
        else:
            blockers = automatic_lua_blockers(audit, name) if kind != 'buttonLabels' else []
            if kind != 'buttonLabels' and 'layout' in audit:
                if audit['layout'].get('nodes', {}).get(name, {}).get('status') != 'final':
                    blockers.insert(0, 'layout_not_final')
            if blockers:
                record.update(status='retained', reason=blockers[0])
            else:
                try:
                    result, changes, _ = simplify(current, audit, {kind: [operation]})
                except ValueError as exc:
                    record.update(status='retained', reason=str(exc))
                else:
                    current = result
                    decisions[kind].append(operation)
                    record.update(status='selected', reason=operation['reason'])
                    warnings = lua_simplification_warnings(audit, changes)
                    if warnings:
                        record['warnings'] = warnings
                        review['warnings'].extend(warnings)
        review['candidates'].append(record)

    for name, cfg in audit['sections'].items():
        if cfg.get('._WndType') == 'Handle':
            attempt('collapseHandles', {'section': name, 'staticReviewed': True,
                'reason': 'Automatic structural checks: pure translation, no behavior or direct Lua/INI references.'}, name)
    # Folding is complete. Snapshot source children before later merges remap object IDs.
    source_ids = source_node_ids(current)
    button_graph = current
    for name, cfg in audit['sections'].items():
        if cfg.get('._WndType') != 'WndButton' or name not in source_ids:
            continue
        button = button_graph[source_ids[name]]
        for ref in button['_children']:
            child = source_section(button_graph[ref['__id__']])
            if child is None:
                continue
            typ = audit['sections'].get(child, {}).get('._WndType')
            if typ == 'Image':
                attempt('buttonBackgrounds', {'button': name, 'image': child, 'staticReviewed': True,
                    'reason': 'Automatic equal-size static button background checks.'}, child)
            elif typ == 'Text':
                attempt('buttonLabels', {'button': name, 'label': child,
                    'reason': 'Preserve the text render node and expose its button label properties.'}, child)
    review['selected'] = sum(c['status'] == 'selected' for c in review['candidates'])
    review['retained'] = sum(c['status'] == 'retained' for c in review['candidates'])
    return decisions, review


def automatic_scrolls(audit: dict) -> tuple[dict, list[dict]]:
    decisions, review = {}, []
    for scroll in audit.get('scrolls', []):
        name = scroll['section']
        cfg = audit['sections'][name]
        content = cfg.get('ScrollHandle') or cfg.get('ScrollContainer')
        ancestor, visited = content, set()
        while ancestor in audit['sections'] and ancestor not in visited and ancestor != name:
            visited.add(ancestor)
            ancestor = audit['sections'][ancestor].get('._Parent')
        if content != name and ancestor == name and content and content in audit['sections'] and cfg.get('._WndType') in {'WndScroll', 'WndList', 'WndTreeList', 'WndFlexContainer'}:
            decisions[name] = {'content': content, 'layout': 'none',
                'reason': 'Source explicitly names its scroll content; preserve absolute child layout.',
                'structure': 'standard' if cfg.get('._WndType') == 'WndScroll' else 'unknown',
                'dataMode': 'unknown', 'scrollDriver': 'unknown', 'virtualization': 'unknown'}
            review.append({'section': name, 'status': 'selected', 'content': content})
        else:
            review.append({'section': name, 'status': 'retained', 'reason': 'no_explicit_resolved_scroll_content'})
    return decisions, review
