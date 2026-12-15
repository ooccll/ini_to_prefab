from __future__ import annotations

import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from .audit import audit_ini
from .core import ConversionOptions, ConversionResult, create_migration_plan
from .default_paths import DEFAULT_ATLAS_ROOT, DEFAULT_PREFAB_ROOT, texture_root_for_atlas
from .planning import execute_plan
from .prefab_output import PrefabPaths, default_directory, prepare_prefab_publication
from .report_io import ReportStore, write_report
from .shared_widgets import SharedWidgets
from .toolkit import PROJECT_ROOT, call_json, read_json, verify_tools, write_json
from .visual import DEFAULT_ATLAS_ASSET_SUBDIR, normalize_atlas_asset_subdir, prepare_visual_assets, resource_directories
from .widget_sources import MoreWidgetSources, WidgetSources


def _missing_image_message(warning: dict) -> str:
    reason = {
        'source_missing': '源图片不存在',
        'source_texture_missing': '图集的源贴图不存在',
        'frame_out_of_range': '图集帧不存在',
        'target_frame_missing': '目标工程已有图集缺少该帧',
        'icon_unresolved': '找不到该图标编号对应的图片',
    }.get(warning['reason'], '源图片引用不存在')
    details = [warning['image']]
    if 'iconId' in warning:
        details.append(f"图标编号 {warning['iconId']}")
    if warning.get('texture'):
        details.append(f"源贴图 {warning['texture']}")
    if 'frame' in warning:
        details.append(f"帧 {warning['frame']}")
    states = warning.get('states') or ([warning['state']] if warning.get('state') else [])
    if states:
        details.append('状态 ' + '/'.join(states))
    return f"警告 节点 {warning['node']} 的图片引用已留空，因为{reason}（{'，'.join(details)}）。"


def infer_client(ini: Path) -> Path:
    default = default_directory(ini)
    if default:
        return default.parents[2]
    raise ValueError('无法自动识别客户端根目录，请选择客户端 ui/Config/Default 目录下的 INI 文件。')


def atlas_asset_subdir_for_output(assets: Path, atlas_output_root: Path) -> Path:
    """Choose the staging path without routing HD publication through Creator links."""
    selected = Path(atlas_output_root).resolve()
    for directory in (selected, *selected.parents):
        if tuple(part.casefold() for part in directory.parts[-3:]) == ('jx3native', 'ui', 'uiatlas'):
            return Path('UIAtlas') / selected.relative_to(directory)
    for name in ('UIAtlas', 'UIAtlas2'):
        root = (assets / name).resolve()
        if selected.is_relative_to(root):
            return normalize_atlas_asset_subdir(Path(name) / selected.relative_to(root))
    raise ValueError('Atlas output must be inside JX3Native/ui/UIAtlas or the Creator atlas directory')


def _convert_package(ini: Path, *, out_root: Path | None = None, client_root: Path | None = None,
                      atlas_root: Path | None = None, imported_font_root: Path | None = None,
                      lua_paths: list[Path] | None = None, identity_namespace='legacy-ui',
                      preserve_hierarchy=False, generate_prefab_meta=True,
                      progress: Callable[[str], None] | None = None,
                      work_root: Path | None = None, atlas_destination: Path | None = None,
                      publication=None, existing_prefab: Path | None = None,
                      previous_prefab: Path | None = None, previous_widgets: dict[str, Path] | None = None,
                      atlas_asset_subdir: Path | None = None,
                      dependency_report: Path | None = None, include_ai_widgets=False,
                      manifest: dict | None = None, authored_widgets=(), audit_cache=None, shared=None) -> ConversionResult:
    ini = ini.resolve()
    if not ini.is_file():
        raise FileNotFoundError(ini)
    client = (client_root or infer_client(ini)).resolve()
    if not ini.is_relative_to(client):
        raise ValueError('INI is outside the selected client root')
    # Every invocation owns a new package. Never overwrite an earlier run or live assets.
    if out_root is None:
        prefix = 'ini_to_prefab_' + datetime.now().strftime('%Y%m%d_%H%M%S_')
        from .workspace import scratch_directory
        out_root = scratch_directory(prefix=prefix)
    else:
        out_root = out_root.resolve()
        out_root.mkdir(parents=True, exist_ok=False)
    assets = out_root / 'project/assets'
    atlas_asset_subdir = normalize_atlas_asset_subdir(atlas_asset_subdir or DEFAULT_ATLAS_ASSET_SUBDIR)
    atlas_stage_root = assets / atlas_asset_subdir
    # A standalone package is user-facing. A transaction's scratch copy only feeds publication.
    paths = (PrefabPaths.in_directory(ini, assets / 'Prefab') if publication
             else PrefabPaths.from_source(ini, assets / 'Prefab'))
    prefab = paths.flat
    report_path = out_root / 'result.json'
    artifacts = {'prefab': str(prefab), 'assets': str(assets), 'report': str(report_path)}
    report = {'kind': 'ini-automatic-conversion', 'ok': False, 'status': 'running',
              'input': str(ini), 'output': str(prefab), 'artifacts': artifacts,
              'stages': {}, 'runtimeValidation': 'not_computed', 'acceptance': 'not_evaluated'}
    stage = 'preflight'
    report_store = ReportStore()

    def begin(name, message):
        nonlocal stage
        stage = name
        report['stages'][name] = 'running'
        write_json(report_path, report)
        if progress:
            progress(message)

    def save(name, data):
        path = out_root / (name + '.json')
        if name in {'audit', 'plan'}:
            write_report(path, data, store=report_store)
        else:
            write_json(path, data)
        artifacts[name] = str(path)

    try:
        begin('preflight', '检查输入与捆绑工具')
        checked = verify_tools()
        save('tools', checked)
        if not checked['ok']:
            raise ValueError('bundled tool hash mismatch')
        report['stages'][stage] = 'success'
        begin('audit', '审计 INI、Lua、隐藏页布局与视觉资源')
        cache = {} if audit_cache is None else audit_cache
        if ini not in cache:
            cache[ini] = audit_ini(ini, lua_paths or [], probe_hidden_layout=True, discover_dependencies=True)
        # Node annotations belong to this bundle. Keep the source audit reusable
        # while resolving another level of authored dependencies.
        audit = dict(cache[ini])
        save('audit', audit)
        graph = audit['graph']
        if graph['cycles'] or graph['missingParents'] or len(graph['roots']) != 1:
            raise ValueError('source must have one root and no cycles or missing parents')
        widget_audits = []
        reused_widgets = []
        if authored_widgets and manifest is None:
            manifest = dict(path=None, scanId=None, inputs=[], pending=[], templates=[], unresolvedLoads=[],
                            excludedAi=0, includeAi=False)
        if dependency_report and manifest is None:
            from .widget_export import load_current_manifest
            manifest = load_current_manifest(dependency_report, ini, client, include_ai=include_ai_widgets,
                                             assign_names=False, progress=progress)
        if shared is None:
            shared = SharedWidgets(ini, client, assets / 'Prefab', identity_namespace)
            manifest = shared.discover(ini, manifest)
            if manifest:
                from .widget_export import assign_widget_names
                assign_widget_names([r for r in manifest['templates'] if not r.get('shared')], ini, client, {},
                                    reserved=shared.reserved_names(ini))
        elif authored_widgets:
            manifest = shared.discover(ini, manifest, authored_widgets)
        if manifest:
            from .widget_export import subtree_audit
            if manifest['templates']:
                prefab = paths.grouped
                report['output'] = artifacts['prefab'] = str(prefab)
            widget_inputs = list(manifest['inputs'])
            rows = [*manifest['templates'], *authored_widgets]
            scheduled = set()
            for row in rows:
                source = row['source_path']
                if row.get('shared'):
                    if row['asset_path'] in scheduled:
                        continue
                    scheduled.add(row['asset_path'])
                    if publication:
                        reused = shared.prepare(row, ini, publication, generate_prefab_meta)
                        if reused:
                            reused_widgets.append((row, reused))
                            continue
                if source not in cache:
                    cache[source] = audit_ini(source, [], probe_hidden_layout=True, discover_dependencies=True)
                selected = subtree_audit(cache[source], row['node'])
                snapshot = {'path': str(source), 'sha256': cache[source]['sha256']}
                if 'asset_path' in row and snapshot not in widget_inputs:
                    widget_inputs.append(snapshot)
                widget_audits.append((dict(row, manifest_inputs=widget_inputs), selected))
            report['widgetManifest'] = {k: manifest[k] for k in ('path', 'scanId', 'pending', 'excludedAi', 'includeAi')}
            report['widgetManifest']['inputs'] = widget_inputs
            report['widgetManifest']['targetOnly'] = sum(any(not origin['host_proven'] for origin in row['origins']) for row in rows)
            from .node_prefab_loads import collect_prefab_loads
            collect_prefab_loads(audit, widget_audits, cache, manifest, client, existing_prefab or prefab,
                                 reused=[(row['ini'], row['node']) for row, _ in reused_widgets])
            if dependency_report:
                save('widget-manifest', read_json(dependency_report))
        report['stages'][stage] = 'success'
        begin('resources', '准备字体、图集及导入元数据')
        source_atlas = atlas_root or client / 'mui/UIAtlas2/dx'
        target_project = next((p.parent for p in existing_prefab.parents if p.name.casefold() == 'assets'),
                              None) if existing_prefab else None
        visual = prepare_visual_assets([audit, *[a for _, a in widget_audits]], client, source_atlas, assets, imported_font_root,
            work_root=work_root or out_root, atlas_destination=atlas_destination,
            state_root=PROJECT_ROOT / 'state/atlases', publication=publication,
            atlas_asset_subdir=atlas_asset_subdir,
            project_root=target_project,
            reuse_target_assets=atlas_destination is not None)
        save('visual-assets', visual)
        if 'hdCapabilities' in visual:
            report.update(hdCapabilities=visual['hdCapabilities'], targetProject=visual.get('targetProject'))
        report['resourceCache'] = visual.get('cacheSummary', {})
        image_warnings = []
        report['resourceWarnings'] = []
        for warning in visual.get('warnings', []):
            if warning['code'] == 'missing_image_reference':
                image_warnings.append(warning)
                if progress:
                    progress(_missing_image_message(warning))
            else:
                report['resourceWarnings'].append(warning)
        report['warnings'] = image_warnings
        report['fontMappings'] = [
            {k: v for k, v in record.items() if k != 'stagedPath'}
            for record in visual.get('fonts', {}).values()
        ]
        if visual.get('fallbackFont'):
            report['fallbackFont'] = {k: v for k, v in visual['fallbackFont'].items() if k != 'stagedPath'}
        report['sourceFrameCount'] = len(visual.get('sourceFrames', []))
        if visual.get('gameIndex'):
            report['gameIndex'] = visual['gameIndex']
        if progress and visual.get('cacheSummary'):
            summary = visual['cacheSummary']
            progress(f"图片资源：复用已有资源 {summary['packedReused']} 组，生成缺失资源 {summary['rebuilt']} 组")
        if visual['unknowns']:
            report['resourceUnknowns'] = visual['unknowns']
            first = visual['unknowns'][0]
            raise RuntimeError(f"Resource preparation has unresolved items ({len(visual['unknowns'])}): "
                               f"{first}; see visual-assets.json")
        report['stages'][stage] = 'success'
        begin('planning', '自动审查 Handle、按钮与滚动区域，生成计划')
        options = ConversionOptions(ini, prefab.parent, client, atlas_stage_root,
                                    visual_assets=visual, identity_namespace=identity_namespace)
        sources = None
        if publication and existing_prefab and visual.get('hdCapabilities', {}).get('nodeLoadPrefabEditorOnly'):
            sources = WidgetSources(existing_prefab, ini, client, [row for row, _ in widget_audits + reused_widgets],
                                    cache, publication, generate_prefab_meta, shared)
        from .target_creator import creator_project_for_fonts
        authoring_project = creator_project_for_fonts(target_project, imported_font_root)
        animation_target = previous_prefab or existing_prefab
        if animation_target is None and authoring_project is not None:
            animation_target = authoring_project / 'assets' / prefab.relative_to(assets)
        plan = create_migration_plan(options, audit, automatic=True, preserve_hierarchy=preserve_hierarchy,
                                     animation_target_prefab=animation_target,
                                     existing_prefab=previous_prefab or existing_prefab,
                                     prefab_path_source=existing_prefab, widget_sources=sources)
        if sources and sources.pending and not widget_audits:
            raise MoreWidgetSources(sources.pending)
        if 'luaBindMerge' in plan:
            report['luaBindMerge'] = plan['luaBindMerge']
            if progress:
                progress(f"已读取主预制的 {plan['luaBindMerge']['components']} 个 LuaBind，生成时将沿用这些设置")
        if manifest:
            plan['inputs'] += widget_inputs
        clips = plan['existingAnimationClips']
        if publication is not None:
            for resource in (resource for clip in clips.values() for resource in clip['inputs']):
                path = Path(resource['path'])
                if publication.watch(path) != resource['sha256']:
                    raise RuntimeError(f'动画资源在转换期间发生变化: {path}')
        if progress:
            for warning in plan['warnings']:
                if warning['code'] == 'missing_image_reference' and warning not in image_warnings:
                    progress(_missing_image_message(warning))
        save('decisions', plan['decisions'])
        save('simplification-review', plan['automaticReview'])
        existing_meta = None
        if previous_prefab or (generate_prefab_meta and existing_prefab):
            target_meta = (previous_prefab or existing_prefab).with_suffix('.prefab.meta')
            if target_meta.is_file():
                existing_meta = target_meta
                old_meta = read_json(existing_meta)
                if not old_meta.get('uuid'): raise ValueError('Existing prefab metadata has no UUID')
                plan['graphPlan']['assetUuid'] = old_meta['uuid']
        if not generate_prefab_meta and existing_meta is None:
            plan['graphPlan'].pop('assetUuid', None)
        save('plan', plan)
        report.update(sourceNodes=plan['sourceNodeCount'], targetNodes=plan['targetNodeCount'],
                      visualBindings=plan['visualBindings'], localizationTables=plan['localizationTables'],
                      simplifications=plan['simplifications'], warnings=plan['warnings'], pageDefaults=plan.get('pageDefaults', []),
                      reviewSummary={k: plan['automaticReview'][k] for k in ('selected', 'retained')})
        save('runtime-contract', plan['adapterContract'])
        report['stages'][stage] = 'success'
        begin('generation', '预检计划并生成 Prefab')
        generation_path = out_root / 'generation.json'
        execute_plan(plan, prefab, generation_path, dry_run=True, report_store=report_store)
        generated = execute_plan(plan, prefab, generation_path, report_store=report_store, progress=progress)
        report['layoutRefresh'] = generated.get('layoutRefresh', {'status': 'not_computed'})
        report['warnings'] = generated['warnings'] + report['resourceWarnings']
        artifacts['generation'] = str(generation_path)
        if not generated['ok']:
            raise RuntimeError(generated.get('error', 'prefab structural validation failed; see generation.json'))
        from .animation_generation import publish_clip_files
        publish_clip_files(plan['generatedAnimationClips'], prefab, existing_prefab, publication)
        # Fill only missing shared META files with the generator's import defaults,
        # before restoring any custom import settings from the previous main Prefab.
        for _, widget in reused_widgets:
            if 'missingMetaUuid' in widget:
                meta = read_json(prefab.with_suffix('.prefab.meta'))
                meta['uuid'] = widget.pop('missingMetaUuid')
                staged_meta = out_root / 'shared-meta' / (meta['uuid'] + '.meta')
                write_json(staged_meta, meta)
                publication.add(staged_meta, Path(widget['prefab']).with_suffix('.prefab.meta'))
        if existing_meta is not None:
            shutil.copy2(existing_meta, prefab.with_suffix('.prefab.meta'))
        report['stages'][stage] = 'success'
        if manifest:
            for _, widget in reused_widgets:
                report['warnings'].extend(widget['warnings'])
                if progress:
                    progress(f"复用公共控件 {widget['assetPath']}")
            message = (
                f'正在生成 {len(widget_audits)} 个动态模板 Widget 预制'
                if widget_audits else ('已复用公共控件，跳过 Widget 生成' if reused_widgets else
                                     '检测清单中没有可导出的动态模板，跳过 Widget 生成')
            )
            begin('widgets', message)
            from .widget_export import generate_widget
            report['widgets'] = [widget for _, widget in reused_widgets]
            for number, (row, selected) in enumerate(widget_audits):
                if progress:
                    progress(f"动态模板：{row['source_path'].name} [{row['node']}] → {row['prefab_name']}.prefab")
                existing_dir = existing_prefab.parent if existing_prefab else None
                stage_dir = prefab.parent
                widget_report = out_root / 'widget-reports' / row['prefab_name']
                previous = (previous_widgets or {}).get(row['prefab_name'])
                if 'asset_path' in row:
                    existing_dir = (target_project / 'assets' / row['asset_path']).parent if target_project else None
                    stage_dir = (assets / 'Prefab' / 'sources' / str(number) if publication
                                 else (assets / row['asset_path']).parent)
                    widget_report = out_root / 'source-reports' / str(number)
                    previous = None
                widget = generate_widget(row, selected, client=client, visual=visual, prefab_dir=stage_dir,
                    report_dir=widget_report, namespace=identity_namespace,
                    store=report_store, generate_meta=generate_prefab_meta,
                    existing_dir=existing_dir, previous_prefab=previous, widget_sources=sources,
                    host_ini=ini,
                    publication=publication, progress=progress, atlas_root=atlas_stage_root)
                report['widgets'].append(widget)
                if widget.get('action') == 'reused':
                    report['warnings'].extend(widget['warnings'])
            if sources and sources.pending:
                raise MoreWidgetSources(sources.pending)
            if progress:
                for warning in report['warnings']:
                    if warning['code'] == 'widget_lua_bind_unmatched':
                        progress(f"警告  {Path(warning['prefab']).name} 的 LuaBind 无法唯一匹配节点 "
                                 f"{warning['nodePath']}，已跳过转换，沿用原 Widget。")
            from .planning import check_snapshot
            check_snapshot(widget_inputs)
            if manifest['pending']:
                report['warnings'].append({'code': 'dynamic_widget_relations_unresolved', 'count': len(manifest['pending'])})
            save('widgets', {'kind': 'ini-prefab-bundle', 'schemaVersion': 1, 'sourceIni': ini.relative_to(client).as_posix(),
                'scanId': manifest['scanId'], 'mainPrefab': prefab.name,
                'widgets': report['widgets'], 'manifest': report['widgetManifest'],
                'pending': manifest['pending'], 'unresolvedLoads': manifest['unresolvedLoads'], 'runtimeLoading': 'not_implemented'})
            artifacts['widgetMapping'] = artifacts['widgets']
            report['stages'][stage] = 'success'
        begin('references', '检查 Prefab 结构与资源引用')
        save('tree', call_json('prefab_tool', 'tree', prefab))
        references = call_json('prefab_tool', 'uuid', prefab, '--resolve')
        from .asset_identity import include_embedded_textures
        references = include_embedded_textures(prefab, references)
        from .animations import clip_dependencies
        animation_refs = clip_dependencies(prefab, references.get('refs', []))
        if not animation_refs['ok']:
            raise RuntimeError('Unresolved SpriteFrame references inside native animation clips')
        save('uuid', references)
        from .core import SPRITE_MATERIAL_UUID
        external_font_uuids = {
            record['uuid'] for record in visual.get('fonts', {}).values()
            if record.get('publish') is False and record.get('uuid')
        }
        if visual.get('fallbackFont', {}).get('uuid'):
            external_font_uuids.add(visual['fallbackFont']['uuid'])
        transparent_page_frame = visual.get('transparentPageFrame', {})
        page_frame_asset = {}
        if transparent_page_frame:
            asset = transparent_page_frame['asset']
            page_frame_asset = {transparent_page_frame['uuid']: asset,
                                transparent_page_frame['atlasUuid']: asset.split('@', 1)[0]}
        external_assets = page_frame_asset | {clip['uuid']: clip['asset'] for clip in clips.values()}
        if shadow_frame := visual.get('shadowWhiteFrame') or visual.get('shadowBlackFrame'):
            external_assets[shadow_frame['uuid']] = shadow_frame['asset']
        external_assets.update(plan.get('luaBindMerge', {}).get('assets', {}))
        external_uuids = external_font_uuids | external_assets.keys()
        unresolved = [r for r in references.get('refs', [])
                      if r.get('asset') == '(未找到)' and r.get('uuid') not in ({SPRITE_MATERIAL_UUID} | external_uuids)]
        external = [dict(r, asset=external_assets.get(r['uuid'], r.get('asset')))
                    for r in references.get('refs', []) if r.get('uuid') in external_uuids]
        report['resourceReferences'] = {'count': references.get('count', 0), 'unresolved': unresolved, 'external': external,
                                        'animationFrames': animation_refs}
        if unresolved:
            report['warnings'].append({'code': 'unresolved_resource_references', 'count': len(unresolved)})
        report['stages'][stage] = 'needs_review' if unresolved else 'success'
        report.update(ok=True, status='needs_review')
    except MoreWidgetSources:
        raise
    except Exception as exc:
        report['stages'][stage] = 'failed'
        report.update(ok=False, status='failed', error=str(exc), errorType=type(exc).__name__)
    write_json(report_path, report)
    if progress and publication is None:
        progress(('转换结束，请查看结果：' if report['ok'] else '转换失败，已保存诊断：') + str(report_path))
    return ConversionResult(report['ok'], prefab, report_path, report)


def automatic_convert(ini: Path, *, out_root: Path | None = None, client_root: Path | None = None,
                      atlas_root: Path | None = None, imported_font_root: Path | None = None,
                      prefab_root: Path | None = None, atlas_output_root: Path | None = None,
                      lua_paths: list[Path] | None = None, identity_namespace='legacy-ui',
                      preserve_hierarchy=False, generate_prefab_meta=True,
                      progress: Callable[[str], None] | None = None,
                      dependency_report: Path | None = None, include_ai_widgets=False,
                      refresh_target: Path | None = None) -> ConversionResult:
    if refresh_target is not None and out_root is not None:
        raise ValueError('批量刷新只能用于已有的正式预制')
    if out_root is not None and (prefab_root is not None or atlas_output_root is not None):
        raise ValueError('--out-root cannot be combined with final output directories')
    if include_ai_widgets and dependency_report is None:
        raise ValueError('包含 AI 模板建议时必须同时选择动态模板检测结果')
    kwargs = dict(client_root=client_root, atlas_root=atlas_root, imported_font_root=imported_font_root,
                  lua_paths=lua_paths, identity_namespace=identity_namespace,
                  preserve_hierarchy=preserve_hierarchy, generate_prefab_meta=generate_prefab_meta,
                  progress=progress)
    if dependency_report is not None:
        kwargs.update(dependency_report=Path(dependency_report), include_ai_widgets=include_ai_widgets)
    if out_root is not None:
        if out_root.exists(): raise FileExistsError(out_root)
        if not ini.is_file(): raise FileNotFoundError(ini)
        from .workspace import scratch_directory, safe_remove_task
        scratch = scratch_directory(PROJECT_ROOT / 'temp', 'package_')
        result = _convert_package(ini, out_root=out_root, work_root=scratch, **kwargs)
        if result.ok:
            try:
                safe_remove_task(scratch, PROJECT_ROOT / 'temp')
            except Exception as exc:
                result.report.update(cleanup='failed', cleanupError=str(exc), workDirectory=str(scratch))
        else:
            result.report['workDirectory'] = str(scratch)
        write_json(result.report_path, result.report)
        return result
    ini = ini.resolve()
    if not ini.is_file():
        raise FileNotFoundError(ini)
    from .workspace import scratch_directory, safe_remove_task
    from .publication import Publication
    prefab_root = (prefab_root or DEFAULT_PREFAB_ROOT).absolute()
    atlas_output_root = (atlas_output_root or DEFAULT_ATLAS_ROOT).absolute()
    paths = PrefabPaths.from_source(ini, prefab_root)
    legacy = PrefabPaths.in_directory(ini, prefab_root)
    final_prefab = paths.flat
    task = scratch_directory(PROJECT_ROOT / 'temp', datetime.now().strftime('publish_%Y%m%d_%H%M%S_'))
    token = uuid.uuid4().hex
    write_json(task / 'owner.json', {'token': token})
    report_dir = PROJECT_ROOT / 'reports' / task.name
    report_path = report_dir / 'result.json'
    report = {'kind': 'ini-final-conversion', 'ok': False, 'status': 'failed',
              'input': str(ini), 'output': str(final_prefab), 'atlasOutput': str(atlas_output_root),
              'report': str(report_path), 'workDirectory': str(task), 'stages': {}}
    try:
        default = default_directory(ini)
        client = client_root.resolve() if client_root else default.parents[2] if default else None
        manifest = None
        if client is None and (dependency_report or any(p.grouped.with_suffix('.widgets.json').is_file()
                                                       for p in (paths, legacy))):
            client = infer_client(ini)
        if client and not ini.is_relative_to(client):
            raise ValueError('INI is outside the selected client root')
        if dependency_report:
            from .widget_export import load_current_manifest
            manifest = load_current_manifest(dependency_report, ini, client, include_ai=include_ai_widgets,
                                             assign_names=False, progress=progress)
        assets = next((p for p in prefab_root.parents if p.name.lower() == 'assets'), None)
        if assets is None:
            raise ValueError('Prefab output must be inside a Creator assets directory')
        shared = SharedWidgets(ini, client, prefab_root, identity_namespace) if client and default else None
        if shared:
            manifest = shared.discover(ini, manifest)
        if manifest and manifest['templates']:
            final_prefab = paths.grouped
            report['output'] = str(final_prefab)
        journal = PROJECT_ROOT / 'state/publications'
        keep_grouped = False
        observed = {}
        if final_prefab == paths.flat and assets.parent.name == 'project_hd' and paths.grouped.is_file():
            from .node_identity import read_existing_prefab
            from .node_prefab_loads import COMPONENT_TYPE
            record = paths.read_record(journal, client, Path.is_file)
            if (not paths.flat.exists() or record and Path(record['source']) == ini and record.get('grouped')):
                inputs = []
                objects = read_existing_prefab(paths.grouped, inputs)
                observed[paths.grouped.resolve()] = inputs[0]['sha256']
                former_shared = {paths.grouped.parent / (name + '.prefab')
                                 for source, _, name in (record or {}).get('names', [])
                                 if shared and (client / source).is_relative_to(shared.root)}
                def has_shared_path(obj):
                    path = obj.get('prefabPath')
                    if not isinstance(path, str) or not path.strip():
                        return False
                    target = assets / path
                    return target in former_shared or target.is_relative_to(prefab_root / 'BaseClassWnd')

                keep_grouped = any(obj.get('__type__') == COMPONENT_TYPE and
                                   ((isinstance(obj.get('iniSource'), str) and obj['iniSource'].strip())
                                    or has_shared_path(obj)) for obj in objects)
                if keep_grouped:
                    final_prefab = paths.grouped
                    report['output'] = str(final_prefab)
        if refresh_target is not None and final_prefab != refresh_target.absolute():
            raise ValueError(f'主预制路径将改变，已阻止批量迁移。请检查模板清单或使用单文件转换：'
                             f'{refresh_target} → {final_prefab}')
        final_meta = final_prefab.with_suffix('.prefab.meta')
        atlas_asset_subdir = atlas_asset_subdir_for_output(assets, atlas_output_root)
        resource_roots = resource_directories(atlas_asset_subdir, atlas_output_root)
        texture_subdir = texture_root_for_atlas(atlas_asset_subdir)
        if texture_subdir != atlas_asset_subdir:
            report['textureOutput'] = str(resource_roots[texture_subdir])
        fonts = assets / 'Fonts'
        destinations = [final_prefab, *resource_roots.values(), fonts]
        if generate_prefab_meta:
            destinations.append(final_meta)
        authored_widgets = []
        audit_cache = {}
        work = task
        kwargs['imported_font_root'] = fonts
        while True:
            publication = Publication(task, journal, destinations)
            publication.expected.update(observed)
            if refresh_target is not None and not publication.watch(final_prefab):
                raise ValueError(f'待刷新的主预制已不存在：{final_prefab}')
            previous_prefab, moved_meta, previous_widgets = prepare_prefab_publication(
                publication, ini, client, paths, legacy, manifest, generate_prefab_meta, PROJECT_ROOT / 'reports',
                keep_grouped=keep_grouped, shared=shared)
            if refresh_target is not None and any(p.suffix.lower() == '.prefab' for p in publication.removals):
                raise ValueError('此次转换涉及迁移旧预制，请使用单文件转换检查来源')
            if generate_prefab_meta or moved_meta:
                publication.watch(final_meta)
            package = work / 'package'
            try:
                result = _convert_package(ini, out_root=package,
                    atlas_destination=atlas_output_root, publication=publication, existing_prefab=final_prefab,
                    work_root=work, previous_prefab=previous_prefab, previous_widgets=previous_widgets,
                    atlas_asset_subdir=atlas_asset_subdir, manifest=manifest, authored_widgets=authored_widgets,
                    audit_cache=audit_cache, shared=shared, **kwargs)
                break
            except MoreWidgetSources as found:
                # Only a matched owner in the actual Creator graph may expand the bundle.
                # Reprepare all reached subtrees together so shared atlases, fonts and the
                # game index see their combined requirements. No pass has published yet.
                authored_widgets.extend(found.rows)
                observed = publication.expected.copy()
                work = task / f'p{len(authored_widgets)}'
                if progress:
                    progress(f'从已有预制的 INI 来源找到 {len(found.rows)} 个动态模板，纳入本次转换')
        report.update({k: v for k, v in result.report.items() if k in
                       {'stages', 'warnings', 'sourceNodes', 'targetNodes', 'simplifications', 'visualBindings', 'localizationTables',
                        'hdCapabilities', 'targetProject', 'luaBindMerge',
                        'reviewSummary', 'resourceReferences', 'pageDefaults', 'runtimeValidation', 'acceptance', 'resourceCache', 'layoutRefresh', 'sourceFrameCount', 'gameIndex', 'fontMappings', 'fallbackFont', 'widgets', 'widgetManifest'}})
        if not result.ok:
            raise RuntimeError(result.report.get('error', 'Conversion failed'))
        if result.report.get('resourceReferences', {}).get('unresolved'):
            raise RuntimeError('Unresolved resource references; final files were not published')
        visual = read_json(package / 'visual-assets.json')
        if visual['unknowns']:
            raise RuntimeError('Resource preparation has unresolved items; see temporary visual-assets.json')
        publication.add(result.prefab_path, final_prefab)
        if generate_prefab_meta or moved_meta:
            publication.add(result.prefab_path.with_suffix('.prefab.meta'), final_meta)
        final_prefabs = [final_prefab]
        for widget in report.get('widgets', []):
            source = Path(widget['prefab'])
            target = assets / widget['assetPath'] if 'assetPath' in widget else final_prefab.parent / source.name
            if widget.get('action') != 'reused':
                publication.add(source, target)
                if generate_prefab_meta:
                    publication.add(source.with_suffix('.prefab.meta'), target.with_suffix('.prefab.meta'))
            widget['prefab'] = str(target)
            final_prefabs.append(target)
        staged_assets = package / 'project/assets'
        reused_files = {Path(target).resolve(): Path(source) for target, source in visual.get('reusedFiles', {}).items()}
        reused_stage_paths = set(reused_files.values())
        for sub, target_root in resource_roots.items():
            source_root = staged_assets / sub
            if source_root.exists():
                for source in source_root.rglob('*'):
                    if source.is_file() and source not in reused_stage_paths:
                        publication.add(source, target_root / source.relative_to(source_root))
        animation_metas = {}
        all_bindings = [report.get('visualBindings', {}), *[w.get('visualBindings', {}) for w in report.get('widgets', [])]]
        for binding in (binding for bindings in all_bindings for binding in bindings.values()):
            if binding.get('animationSource') == 'existing':
                path = (assets / (binding['animationAsset'] + '.meta')).resolve()
                animation_metas[path] = path
        from .asset_identity import PublishedAssets, verify_project_identities, verify_published_identities
        identities = verify_project_identities({**animation_metas, **reused_files, **publication.files}, assets,
                                               removed=publication.removals, changed_only=True)
        if progress: progress('发布到最终目录，并检查最终资源引用')
        report['stages']['publication'] = 'running'

        def validate_final():
            if report.get('widgetManifest'):
                from .planning import check_snapshot
                check_snapshot(report['widgetManifest']['inputs'])
            from .animations import clip_dependencies
            from .core import SPRITE_MATERIAL_UUID
            installed = verify_published_identities(identities)
            # Existing fonts, shared fills and authored LuaBind resources can
            # be referenced without being published. Re-read their live METAs.
            inputs = [Path(row['path']) for row in visual.get('inputs', []) if row['path'].endswith('.meta')]
            for owner in (report, *report.get('widgets', [])):
                for asset in owner.get('luaBindMerge', {}).get('assets', {}).values():
                    inputs.append((assets / (asset.split('@', 1)[0] + '.meta')).resolve())
            resolver = PublishedAssets(assets, installed, inputs, progress=progress)
            for current in final_prefabs:
                check = call_json('prefab_tool', 'validate', current)
                if check.get('errors', 0): raise RuntimeError('Final prefab validation failed')
                refs = resolver.references(current, ignored={SPRITE_MATERIAL_UUID})
                animation_refs = clip_dependencies(current, refs['refs'], resolver=resolver)
                if not animation_refs['ok']:
                    raise RuntimeError('Published animation clips contain unresolved SpriteFrame references')
                missing = [r for r in refs.get('refs', []) if r.get('asset') == '(未找到)' and r.get('uuid') != SPRITE_MATERIAL_UUID]
                if missing:
                    unknown = ', '.join(sorted({ref['uuid'] for ref in missing}))
                    raise RuntimeError(f'Final Creator project cannot resolve published resources: {current} ({unknown})')
                validation = {'errors': check.get('errors', 0), 'references': refs.get('count', 0),
                              'unresolved': missing, 'animationFrames': animation_refs}
                if current == final_prefab:
                    report['finalValidation'] = validation
                else:
                    next(w for w in report['widgets'] if w['prefab'] == str(current))['validation'] = validation

        # Persist useful decisions before deleting any intermediate evidence.
        report_dir.mkdir(parents=True, exist_ok=True)
        write_json(report_dir / 'resource-identities.json', identities)
        for name in ('simplification-review', 'decisions'):
            write_json(report_dir / (name+'.json'), read_json(package / (name+'.json')))
        contract = read_json(package / 'runtime-contract.json')
        write_json(report_dir / 'runtime-summary.json', {k: contract.get(k) for k in ('required', 'status', 'unknowns', 'bindings', 'targetRuntimeVerified')})
        if report.get('widgetManifest'):
            widget_report = read_json(Path(result.report['artifacts']['widgets']))
            widget_report['widgets'] = report['widgets']
            write_json(report_dir / 'widgets.json', widget_report)
            from .planning import check_snapshot
            check_snapshot(report['widgetManifest']['inputs'])
        report['files'] = publication.commit(validate_final)
        report['stages']['publication'] = 'success'
        if report.get('gameIndex'):
            report['gameIndex']['status'] = 'succeeded'
        report.update(ok=True, status='needs_review', artifacts={
            'prefab': str(final_prefab), 'atlas': str(atlas_output_root), 'fonts': str(fonts),
            'report': str(report_path), 'simplificationReview': str(report_dir/'simplification-review.json')})
        if report.get('widgetManifest'):
            report['artifacts'].update(widgets=str(report_dir / 'widgets.json'), prefabDirectory=str(final_prefab.parent),
                                       widgetMapping=str(report_dir / 'widgets.json'))
        if 'textureOutput' in report:
            report['artifacts']['texture'] = report['textureOutput']
        # No successful report points into storage that is about to be removed.
        report.pop('workDirectory', None)
        def scrub(value):
            if isinstance(value, str): return value.replace(str(task), '<temporary>')
            if isinstance(value, dict): return {k: scrub(v) for k, v in value.items()}
            if isinstance(value, list): return [scrub(v) for v in value]
            return value
        report = scrub(report)
        write_json(report_path, report)
        try:
            if read_json(task / 'owner.json')['token'] != token:
                raise ValueError('Task ownership changed')
            safe_remove_task(task, PROJECT_ROOT / 'temp')
            report['cleanup'] = 'success'
        except Exception as exc:
            report['cleanup'] = 'failed'
            report['cleanupError'] = str(exc)
            report['workDirectory'] = str(task)
        # Completed transaction indices are tiny durable records, not links to deleted journals.
        write_json(publication.index, {'status': 'committed', 'report': str(report_path),
                                      'destinations': [str(p) for p in publication.destinations]})
    except Exception as exc:
        report.update(ok=False, status='failed', error=str(exc), errorType=type(exc).__name__, workDirectory=str(task))
        if report['stages'].get('publication') == 'running': report['stages']['publication'] = 'failed'
    write_json(report_path, report)
    if progress:
        progress(('转换完成：' if report['ok'] else '转换失败，已保留现场：') + str(report_path))
    return ConversionResult(report['ok'], final_prefab, report_path, report)
