from __future__ import annotations

import re
from collections import Counter
from pathlib import Path, PureWindowsPath

from .toolkit import read_ini, sha256

# UILayer names declared by the source client's ui/Script/enum_ui.lua.
EXTERNAL_LAYERS = {base + suffix for base in ('Lowest', 'Normal', 'Topmost') for suffix in ('', '1', '2')}
SCROLL_TYPES = {'WndScroll', 'WndList', 'WndTreeList', 'WndFlexContainer', 'WndNewScrollBar'}
LINK_KEYS = {'ScrollHandle', 'ScrollContainer', 'VerScrollBar', 'HorScrollBar',
             'ScrollButtonUp', 'ScrollButtonDown', 'ScrollButtonLeft', 'ScrollButtonRight',
             'SlideBtn', 'AnchorDst', 'StretchAnchorDst', 'RefNode', 'RefPath'}
LUA_APIS = {'AppendItemFromIni', 'InsertItem', 'RemoveItem', 'Clear', 'SetStepCount',
            'SetScrollPos', 'OnScrollBarPosChanged', 'FormatAllItemPos', 'Lookup', 'GetItem'}
STRING = re.compile(r'''(["'])(.*?)\1''')


def graph_facts(sections: dict) -> dict:
    children = {name: [] for name in sections}
    roots, missing, cycles = [], [], []
    for name, cfg in sections.items():
        parent = cfg.get('._Parent', '')
        if not parent or (parent in EXTERNAL_LAYERS and parent not in sections and cfg.get('._WndType') in {'WndFrame', 'WndWindow'}):
            roots.append(name)
        elif parent not in sections:
            missing.append({'section': name, 'parent': parent})
        else:
            children[parent].append(name)
    for start in sections:
        chain = []; current = start
        while current in sections and current not in chain:
            chain.append(current); current = sections[current].get('._Parent', '')
        if current in chain:
            cycle = sorted(chain[chain.index(current):])
            if cycle not in cycles: cycles.append(cycle)
    return {'roots': roots, 'missingParents': missing, 'cycles': cycles, 'children': children}


def _layout_script_path(ini: Path, sections: dict) -> Path | None:
    from .script_handle_height_evidence import height_candidates

    if not any(height_candidates(sections)):
        return None
    roots = graph_facts(sections)['roots']
    if len(roots) != 1:
        return None
    script = PureWindowsPath(sections[roots[0]].get('ScriptFile', '').strip())
    if (script.anchor or len(script.parts) < 2 or script.parts[0].casefold() != 'ui'
            or '..' in script.parts or script.suffix.casefold() != '.lua'):
        return None
    ui = next((p.resolve() for p in ini.parents if p.name.casefold() == 'ui'), None)
    if ui is None:
        return None
    candidate = ui.joinpath(*script.parts[1:]).resolve()
    return candidate if candidate.is_relative_to(ui) else None


def lua_facts(ini: Path, sections: dict, explicit: list[Path]) -> dict:
    same = ini.with_suffix('.lua')
    files = [same] if same.is_file() else []
    files.extend(p.resolve() for p in explicit)
    searched = [str(same)]
    if (declared := _layout_script_path(ini, sections)) is not None:
        if declared != same:
            searched.append(str(declared))
        if declared.is_file():
            files.append(declared)
    unresolved = []
    if not same.is_file() and not explicit:
        # Targeted searches only: same directory, then this client's ui/Script.
        scope = [ini.parent]
        for ancestor in ini.parents:
            if ancestor.name.lower() == 'ui':
                script = ancestor / 'Script'
                if script.is_dir(): scope.append(script)
                break
        token = re.compile(re.escape(ini.stem), re.I)
        for folder in scope:
            searched.append(str(folder))
            paths = folder.glob('*.lua') if folder == ini.parent else folder.rglob('*.lua')
            for path in paths:
                if token.search(path.name) or token.search(path.read_text(encoding='gb18030')): files.append(path.resolve())
    files = list(dict.fromkeys(p.resolve() for p in files))
    evidence, dependencies, snapshots = [], [], []
    for path in files:
        text = path.read_text(encoding='gb18030')
        snapshots.append({'path': str(path), 'sha256': sha256(path), 'encoding': 'gb18030'})
        for number, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith('--'): continue
            literals = [match[1] for match in STRING.findall(line)]
            names = [name for name in sections if any(name in re.split(r'[/\\]', lit) for lit in literals)]
            apis = [api for api in sorted(LUA_APIS) if re.search(r'\b' + api + r'\b', line)]
            templates = [lit for lit in literals if '.ini' in lit.lower()]
            if names or apis or templates:
                evidence.append({'file': str(path), 'line': number, 'source': line.strip(),
                                 'sections': names, 'apis': apis, 'templates': templates})
            if re.search(r'\b(require|dofile|loadfile)\b', line):
                dependencies.append({'file': str(path), 'line': number, 'source': line.strip(), 'literals': literals})
    if dependencies: unresolved.append('shared_module_dependencies_require_review')
    if not files: unresolved.append('matching_lua_not_found')
    unresolved.append('static_scan_does_not_resolve_aliases_dynamic_paths_or_transitive_calls')
    return {'files': snapshots, 'searched': searched, 'evidence': evidence,
            'dependencies': dependencies, 'coverage': 'partial', 'unknowns': unresolved}


def audit_ini(path: Path, lua_paths: list[Path] | None = None, *, probe_hidden_layout=False,
              discover_dependencies=False, layout_workers=4) -> dict:
    path = path.resolve()
    sections = read_ini(path)
    graph = graph_facts(sections)
    from .layout import collect_layout
    layout = collect_layout(path, sections, probe_hidden=probe_hidden_layout, workers=layout_workers)
    from .visual import collect_visual
    visual = collect_visual(path, sections)
    lua = discover_lua_facts(path, sections, lua_paths or []) if discover_dependencies else lua_facts(path, sections, lua_paths or [])
    references = []
    for name, cfg in sections.items():
        for key, value in cfg.items():
            if key in LINK_KEYS or re.fullmatch(r'(Page|CheckBox)_\d+', key):
                references.append({'section': name, 'key': key, 'value': value,
                                   'exactTarget': value if value in sections else None,
                                   'status': 'resolved' if value in sections else ('empty' if not value else 'unresolved')})
    scrolls = []
    for name, cfg in sections.items():
        if cfg.get('._WndType') not in SCROLL_TYPES: continue
        scrolls.append({'section': name, 'type': cfg.get('._WndType'),
            'children': graph['children'][name],
            'links': [r for r in references if r['section'] == name],
            'luaEvidence': [e for e in lua['evidence'] if name in e['sections']],
            'screenLuaApis': sorted({api for e in lua['evidence'] for api in e['apis']}),
            'dataMode': 'unknown', 'scrollDriver': 'unknown', 'virtualization': 'unknown'})
    return {'kind': 'ini-migration-audit', 'input': str(path), 'sha256': sha256(path),
            'sectionCount': len(sections), 'typeCounts': dict(Counter(c.get('._WndType', '') for c in sections.values())),
            'sections': sections, 'graph': graph, 'layout': layout, 'visual':visual, 'references': references, 'lua': lua, 'scrolls': scrolls,
            'scriptHandleHeights': script_handle_height_facts(sections, lua),
            'scriptScrolls': script_scroll_facts(sections, lua),
            'handleFacts': [{'section': n, 'parent': c.get('._Parent'), 'children': graph['children'][n],
                'incomingReferences': [r for r in references if r['exactTarget'] == n],
                'luaEvidence': [e for e in lua['evidence'] if n in e['sections']]}
                for n, c in sections.items() if c.get('._WndType') == 'Handle'],
            'buttonFacts': [{'section': n, 'children': graph['children'][n], 'attributes': c}
                for n, c in sections.items() if c.get('._WndType') == 'WndButton']}


def script_scroll_facts(sections: dict, lua: dict) -> dict:
    from .script_scroll_evidence import detect_script_scrolls
    sources = ((entry['path'], Path(entry['path']).read_text(encoding=entry.get('encoding', 'gb18030')))
               for entry in lua['files'])
    matches, warnings = detect_script_scrolls(sections, sources)
    return {'matches': matches, 'warnings': warnings}


def script_handle_height_facts(sections: dict, lua: dict) -> dict:
    from .script_handle_height_evidence import detect_script_handle_heights

    sources = ((entry['path'], Path(entry['path']).read_text(encoding=entry.get('encoding', 'gb18030')))
               for entry in lua['files'])
    return detect_script_handle_heights(sections, sources)


def discover_lua_facts(ini: Path, sections: dict, explicit: list[Path]) -> dict:
    """Follow literal local dependencies; dynamic module names remain explicit unknowns."""
    first = lua_facts(ini, sections, explicit)
    files = {Path(f['path']).resolve() for f in first['files']}
    ui = next((p for p in ini.parents if p.name.lower() == 'ui'), None)
    roots = [ini.parent] + ([ui / 'Script', ui] if ui else [])
    pending = list(files)
    dependencies, unresolved = [], []
    while pending:
        path = pending.pop()
        scanned = lua_facts(ini, sections, [path])
        for dep in scanned['dependencies']:
            if Path(dep['file']).resolve() != path:
                continue
            dependencies.append(dep)
            match = re.search(r"\b(?:require|dofile|loadfile)\s*\(?\s*(['\"])([^'\"]+)\1\s*\)?\s*(?:$|--)", dep['source'])
            if not match:
                unresolved.append(dict(dep, reason='dynamic_or_unsupported_module_expression'))
                continue
            raw = match.group(2).replace('\\', '/')
            relative = Path(raw) if raw.lower().endswith('.lua') else Path(raw.replace('.', '/') + '.lua')
            candidates = [relative] if relative.is_absolute() else [r / relative for r in [path.parent, *roots]]
            resolved = next((p.resolve() for p in candidates if p.is_file()), None)
            if resolved is None:
                unresolved.append(dict(dep, reason='module_not_found'))
            elif resolved not in files:
                if len(files) >= 128:
                    unresolved.append(dict(dep, reason='module_limit_reached'))
                else:
                    files.add(resolved)
                    pending.append(resolved)
    result = lua_facts(ini, sections, sorted(files))
    result['dependencyResolution'] = {'discoveredFiles': len(files), 'unresolved': unresolved}
    if unresolved:
        result['unknowns'].append('module_dependencies_unresolved')
    return result
