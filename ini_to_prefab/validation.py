from __future__ import annotations

from pathlib import Path
from .layout_preview import layout_preview_input, measured_layouts, preview_layout_capabilities
from .toolkit import call_json, sha256, write_json


def inspect_layout_refresh(prefab: Path, graph: dict, *, layout=None, target_project=None) -> dict:
    """Compare serialized geometry after simplification with evaluated geometry.

    This is a static preview check, not a claim of Creator runtime acceptance.
    Hidden branches are reported as unmeasured; they are not silently activated.
    """
    custom = [{'node': c['node'], 'type': c['type']} for c in graph['components'] if not c['type'].startswith('cc.')]
    needs_refresh = any(c['type'] in {'cc.Layout', 'cc.Widget'} or
        (c['type'] == 'cc.Label' and c['attrs'].get('_N$overflow', c['attrs'].get('_overflow', 0)) in {0, 3})
        for c in graph['components'])
    if not needs_refresh:
        return {'status': 'runtime_required' if custom else 'not_needed', 'checked': 0,
                'differences': [], 'skipped': [], 'customComponentsNotExecuted': custom, 'runtimeVerified': False}
    from .workspace import ascii_path
    prefab = prefab.resolve()
    with layout_preview_input(prefab, target_project) as (preview, dx_preview):
        assets = next((p for p in preview.parents if p.name.lower() == 'assets'), None)
        root = assets.parent if assets else preview.parent
        # Keep the product's font schemes reachable above Tools/CocosCreator on a mapped drive.
        if dx_preview and len(root.parents) >= 3 and (root.parents[2] / 'JX3Native/ui').is_dir():
            root = root.parents[2]
        with ascii_path(root) as mapped:
            state = call_json('prefab_render', 'state', mapped / preview.relative_to(root))
    # A path plus occurrence disambiguates equal sibling names in source/internal nodes.
    actual = {(n['path'], n.get('pathOccurrence', 0)): n for n in state['nodes']}
    layouts = [c for c in graph['components'] if c['type'] == 'cc.Layout' and c['attrs'].get('_enabled', True)]
    wraps = {c['node'] for c in layouts if c['attrs'].get('_N$layoutType') == 4}
    arrangements = {c['node'] for c in layouts
                    if any(c['attrs'].get(key) == value for key, value in (
                        ('_N$horizontalDirection', 2), ('_N$verticalDirection', 2),
                        ('_N$spacingModeX', 1), ('_N$spacingModeY', 1)))}
    parents = {n['key']: n['parent'] for n in graph['nodes']}
    fullscreen = {c['node'] for c in graph['components'] if c['type'] == 'cc.Widget'
                  and c['attrs'].get('_enabled', True) and (c['attrs'].get('_N$targetType') == 1
                                                           or c['attrs'].get('_N$sizeAnchorTargetType') == 1)}
    margin_layouts = {parents[c['node']] for c in graph['components']
                      if c['type'] == 'cc.LayoutCellMargin' and c['attrs'].get('_enabled', True)} & {c['node'] for c in layouts}
    capabilities = preview_layout_capabilities() if dx_preview else set()
    unverified_margins = set() if 'layoutCellMargin' in capabilities else margin_layouts
    unverified_arrangements = set() if 'layoutArrangement' in capabilities else arrangements
    unverified_wraps = set() if 'layoutWrap' in capabilities else wraps
    unverified = unverified_margins | unverified_arrangements | unverified_wraps
    paths, occurrences, preview_nodes = {}, {}, {}
    checked, differences, skipped = 0, [], []
    for node in graph['nodes']:
        path = paths[node['parent']] + '/' + node['name'] if node['parent'] else node['name']
        paths[node['key']] = path
        occurrence = occurrences.get(path, 0)
        occurrences[path] = occurrence + 1
        target = actual.get((path, occurrence))
        if target is None:
            differences.append({'node': node['name'], 'key': node['key'], 'reason': 'missing_target'})
            continue
        preview_nodes[node['key']] = target
        if not target.get('activeInHierarchy', True):
            skipped.append({'node': node['name'], 'key': node['key'], 'reason': 'inactive_branch'})
            continue
        if node['key'] in fullscreen:
            skipped.append({'node': node['name'], 'key': node['key'], 'reason': 'dx_fullscreen_widget_requires_viewport'})
            continue
        if node['parent'] in unverified_wraps or node['key'] in unverified_wraps:
            skipped.append({'node': node['name'], 'key': node['key'], 'reason': 'dx_wrap_requires_engine'})
            continue
        if node['parent'] in unverified_margins:
            skipped.append({'node': node['name'], 'key': node['key'], 'reason': 'dx_layout_cell_margin_requires_engine'})
            continue
        if node['parent'] in unverified_arrangements:
            skipped.append({'node': node['name'], 'key': node['key'], 'reason': 'dx_layout_arrangement_requires_engine'})
            continue
        attrs = node['attrs']
        size = attrs.get('_contentSize', {})
        xy = attrs.get('_trs', {}).get('array', [0, 0])[:2]
        # Compare the visual rectangle center.  A left-anchored AutoSize
        # Handle intentionally stores its position at the left edge, while
        # the source layout contract is expressed as a rectangle.
        anchor = attrs.get('_anchorPoint', {'x': 0.5, 'y': 0.5})
        expected = [size.get('width', 0), size.get('height', 0),
                    xy[0] + (0.5 - anchor.get('x', 0.5)) * size.get('width', 0),
                    xy[1] + (0.5 - anchor.get('y', 0.5)) * size.get('height', 0)]
        target_anchor = target.get('anchorPoint', {'x': 0.5, 'y': 0.5})
        target_size = target['contentSize']
        after = [target_size['width'], target_size['height'],
                 target['position']['x'] + (0.5 - target_anchor.get('x', 0.5)) * target_size['width'],
                 target['position']['y'] + (0.5 - target_anchor.get('y', 0.5)) * target_size['height']]
        delta = [a - b for a, b in zip(after, expected)]
        checked += 1
        if any(abs(d) > 1e-6 for d in delta):
            differences.append({'node': node['name'], 'key': node['key'], 'path': path,
                                'beforeWHXY': expected, 'afterWHXY': after, 'deltaWHXY': delta})
    from .text_row_gaps import measure_text_row_gaps
    row_gaps = measure_text_row_gaps(graph, preview_nodes, (layout or {}).get('nodes', {}),
                                     unverified_layouts=unverified)
    measured = measured_layouts(graph, (arrangements | margin_layouts | wraps) - unverified, preview_nodes)
    if unverified_wraps and dx_preview:
        from .layout_preview import projected_wrap_layouts
        measured.update(projected_wrap_layouts(graph, unverified_wraps, preview_nodes))
    return {'status': 'needs_review' if differences else ('static_only' if custom or arrangements or margin_layouts or fullscreen or wraps else 'matched'), 'checked': checked,
            'textRowGaps': row_gaps, 'previewProfile': 'hd' if dx_preview else 'default',
            'dxLayouts': measured,
            'differences': differences, 'skipped': skipped, 'runtimeVerified': False,
            'customComponentsNotExecuted': custom,
            'basis': 'serialized_graph_vs_prefab_render_after_layout'}


def validate_renders(ini: Path, prefab: Path, output_root: Path, *, canvas: tuple[int, int],
                     mode: str, reference_origin=None, candidate_origin=None) -> dict:
    from verify_render import compare_images
    if min(canvas) <= 0: raise ValueError('canvas dimensions must be positive')
    if mode == 'canvas' and (reference_origin is None or candidate_origin is None):
        raise ValueError('canvas comparison requires both explicit render origins')
    if mode == 'content' and (reference_origin is not None or candidate_origin is not None):
        raise ValueError('content mode does not accept canvas origins')
    outputs = {k: output_root / name for k,name in {'reference':'legacy.png', 'candidate':'prefab.png', 'diff':'diff.png', 'report':'validation.json'}.items()}
    if any(p.exists() for p in outputs.values()): raise FileExistsError('validation artifacts already exist; choose a new output directory')
    inputs = {'ini': {'path':str(ini.resolve()),'sha256':sha256(ini)},
              'prefab': {'path':str(prefab.resolve()),'sha256':sha256(prefab)}}
    report = {'kind':'ini-render-validation', 'inputs':inputs, 'canvas':list(canvas),
              'mode':mode, 'stages':{}, 'acceptance':'not_evaluated', 'runtimeValidation':'not_computed'}
    output_root.mkdir(parents=True,exist_ok=True)
    stage='structuralValidation'
    try:
        report['structural']=call_json('prefab_tool','validate',str(prefab),'--force')
        report['stages'][stage]='success'
        stage='legacyRender'
        report['legacyRender']=call_json('ini_render','render','--skip-layout-scripts','--ini',str(ini),'--out',str(outputs['reference']))
        if not outputs['reference'].is_file(): raise RuntimeError('legacy render did not write its output')
        report['stages'][stage]='success'
        stage='prefabRender'
        report['prefabRender']=render_prefab(prefab, outputs['candidate'], canvas)
        if not outputs['candidate'].is_file(): raise RuntimeError('prefab render did not write its output')
        report['stages'][stage]='success'
        stage='comparison'
        report['metrics']=compare_images(outputs['reference'],outputs['candidate'],outputs['diff'],mode=mode,
            reference_origin=reference_origin or (0,0),candidate_origin=candidate_origin or (0,0))
        report['stages'][stage]='computed';report['ok']=True
    except (RuntimeError,OSError,ValueError) as exc:
        report['ok']=False;report['stages'][stage]='failed';report['error']=str(exc)
    report['outputs']={k:str(p.resolve()) for k,p in outputs.items() if p.exists()}
    report['outputs']['report']=str(outputs['report'].resolve())
    write_json(outputs['report'],report)
    return report


def render_prefab(prefab: Path, output: Path, canvas: tuple[int, int]) -> dict:
    from .sprite_preview import projected_prefab
    with projected_prefab(prefab) as (candidate, frames):
        result = _render_prefab(candidate, output, canvas)
        if frames:
            result['nativeSpriteFramePreview'] = {'frames': frames, 'mode': 'temporary_submeta_projection'}
        return result


def _render_prefab(prefab: Path, output: Path, canvas: tuple[int, int]) -> dict:
    def render(path):
        return call_json('prefab_render', 'render', str(path), '--out', str(output),
                         '--canvas-w', str(canvas[0]), '--canvas-h', str(canvas[1]))
    if str(prefab.resolve()).isascii():
        return render(prefab)
    from .workspace import ascii_path
    assets = next((p for p in prefab.absolute().parents if p.name == 'assets'), None)
    if assets is None:
        raise ValueError('Native font rendering requires a prefab inside an assets directory')
    with ascii_path(assets.parent) as mapped:
        result = render(mapped / 'assets' / prefab.absolute().relative_to(assets))
        result['pathWorkaround'] = {'reason': 'native_font_unicode_path', 'sourceAssets': str(assets)}
        return result
