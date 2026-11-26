from __future__ import annotations

import math
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from .audit import audit_ini
from .core import ConversionOptions, ConversionResult, create_migration_plan
from .default_paths import DEFAULT_ATLAS_ROOT, DEFAULT_PREFAB_ROOT, texture_root_for_atlas
from .planning import execute_plan
from .report_io import ReportStore, write_report
from .toolkit import PROJECT_ROOT, call_json, read_json, verify_tools, write_json
from .validation import validate_renders
from .visual import DEFAULT_ATLAS_ASSET_SUBDIR, normalize_atlas_asset_subdir, prepare_visual_assets, resource_directories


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
    for parent in ini.resolve().parents:
        if parent.name.lower() == 'default' and parent.parent.name.lower() == 'config' and parent.parent.parent.name.lower() == 'ui':
            return parent.parent.parent.parent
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
                      preserve_hierarchy=False, canvas: tuple[int, int] | None = None,
                      progress: Callable[[str], None] | None = None,
                      work_root: Path | None = None, atlas_destination: Path | None = None,
                      publication=None, existing_prefab: Path | None = None,
                      atlas_asset_subdir: Path | None = None) -> ConversionResult:
    if canvas is not None and (len(canvas) != 2 or min(canvas) <= 0):
        raise ValueError('canvas dimensions must be positive')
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
    prefab = assets / 'Prefab' / (ini.stem + '.prefab')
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
        audit = audit_ini(ini, lua_paths or [], probe_hidden_layout=True, discover_dependencies=True)
        save('audit', audit)
        graph = audit['graph']
        if graph['cycles'] or graph['missingParents'] or len(graph['roots']) != 1:
            raise ValueError('source must have one root and no cycles or missing parents')
        report['stages'][stage] = 'success'
        begin('resources', '准备字体、图集及导入元数据')
        source_atlas = atlas_root or client / 'mui/UIAtlas2/dx'
        visual = prepare_visual_assets([audit], client, source_atlas, assets, imported_font_root,
            work_root=work_root or out_root, atlas_destination=atlas_destination,
            state_root=PROJECT_ROOT / 'state/atlases', publication=publication,
            atlas_asset_subdir=atlas_asset_subdir,
            project_root=next((p.parent for p in existing_prefab.parents if p.name.lower() == 'assets'), None) if existing_prefab else None,
            reuse_target_assets=atlas_destination is not None)
        save('visual-assets', visual)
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
        plan = create_migration_plan(options, audit, automatic=True, preserve_hierarchy=preserve_hierarchy)
        if progress:
            for warning in plan['warnings']:
                if warning['code'] == 'missing_image_reference' and warning not in image_warnings:
                    progress(_missing_image_message(warning))
        save('decisions', plan['decisions'])
        save('simplification-review', plan['automaticReview'])
        if existing_prefab and Path(str(existing_prefab) + '.meta').is_file():
            old_meta = read_json(Path(str(existing_prefab) + '.meta'))
            if not old_meta.get('uuid'): raise ValueError('Existing prefab metadata has no UUID')
            plan['graphPlan']['assetUuid'] = old_meta['uuid']
        save('plan', plan)
        report.update(sourceNodes=plan['sourceNodeCount'], targetNodes=plan['targetNodeCount'],
                      simplifications=plan['simplifications'], warnings=plan['warnings'], pageDefaults=plan.get('pageDefaults', []),
                      reviewSummary={k: plan['automaticReview'][k] for k in ('selected', 'retained')})
        save('runtime-contract', plan['adapterContract'])
        report['stages'][stage] = 'success'
        begin('generation', '预检计划并生成 Prefab')
        generation_path = out_root / 'generation.json'
        execute_plan(plan, prefab, generation_path, dry_run=True, report_store=report_store)
        generated = execute_plan(plan, prefab, generation_path, report_store=report_store)
        report['layoutRefresh'] = generated.get('layoutRefresh', {'status': 'not_computed'})
        report['warnings'] = generated['warnings'] + report['resourceWarnings']
        artifacts['generation'] = str(generation_path)
        if not generated['ok']:
            raise RuntimeError(generated.get('error', 'prefab structural validation failed; see generation.json'))
        if existing_prefab and Path(str(existing_prefab) + '.meta').is_file():
            shutil.copy2(Path(str(existing_prefab) + '.meta'), Path(str(prefab) + '.meta'))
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
        external_uuids = external_font_uuids | page_frame_asset.keys()
        unresolved = [r for r in references.get('refs', [])
                      if r.get('asset') == '(未找到)' and r.get('uuid') not in ({SPRITE_MATERIAL_UUID} | external_uuids)]
        external = [dict(r, asset=page_frame_asset.get(r['uuid'], r.get('asset')))
                    for r in references.get('refs', []) if r.get('uuid') in external_uuids]
        report['resourceReferences'] = {'count': references.get('count', 0), 'unresolved': unresolved, 'external': external,
                                        'animationFrames': animation_refs}
        if unresolved:
            report['warnings'].append({'code': 'unresolved_resource_references', 'count': len(unresolved)})
        report['stages'][stage] = 'needs_review' if unresolved else 'success'
        begin('visualValidation', '渲染原界面与 Prefab，生成差异图')
        if canvas is None:
            root = audit['layout']['nodes'][graph['roots'][0]]
            rect = root.get('rect') or {}
            cfg = audit['sections'][graph['roots'][0]]
            canvas = (max(1, math.ceil(float(rect.get('w', cfg.get('Width', 1))))),
                      max(1, math.ceil(float(rect.get('h', cfg.get('Height', 1))))))
        validation = validate_renders(ini, prefab, out_root / 'render', canvas=canvas, mode='content')
        artifacts['validation'] = str(out_root / 'render/validation.json')
        artifacts.update({k: v for k, v in validation.get('outputs', {}).items() if k != 'report'})
        if not validation['ok']:
            raise RuntimeError(validation.get('error', 'visual validation failed'))
        report['stages'][stage] = 'computed'
        validation['pageDefaults'] = plan.get('pageDefaults', [])
        validation['expectedPageStateAdjustment'] = any(p.get('expectedStateAdjustment') for p in plan.get('pageDefaults', []))
        validation['comparisonNote'] = 'Source uses original defaults; candidate uses first bound Page in tree order. Expected page-state changes are not layout failures.'
        write_json(out_root / 'render/validation.json', validation)
        report['visualSummary'] = validation['metrics']
        report['visualSummary']['expectedPageStateAdjustment'] = validation['expectedPageStateAdjustment']
        report['visualSummary']['comparisonNote'] = validation['comparisonNote']
        report['visualStateCoverage'] = 'default-state-only'
        # Comparison metrics are evidence, not automatic acceptance of appearance or Lua behavior.
        report.update(ok=True, status='needs_review')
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
                      preserve_hierarchy=False, canvas: tuple[int, int] | None = None,
                      progress: Callable[[str], None] | None = None) -> ConversionResult:
    if out_root is not None and (prefab_root is not None or atlas_output_root is not None):
        raise ValueError('--out-root cannot be combined with final output directories')
    kwargs = dict(client_root=client_root, atlas_root=atlas_root, imported_font_root=imported_font_root,
                  lua_paths=lua_paths, identity_namespace=identity_namespace,
                  preserve_hierarchy=preserve_hierarchy, canvas=canvas, progress=progress)
    if out_root is not None:
        if canvas is not None and (len(canvas) != 2 or min(canvas) <= 0):
            raise ValueError('canvas dimensions must be positive')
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
    if canvas is not None and (len(canvas) != 2 or min(canvas) <= 0):
        raise ValueError('canvas dimensions must be positive')
    ini = ini.resolve()
    if not ini.is_file():
        raise FileNotFoundError(ini)
    from .workspace import scratch_directory, safe_remove_task
    from .publication import Publication
    prefab_root = (prefab_root or DEFAULT_PREFAB_ROOT).absolute()
    atlas_output_root = (atlas_output_root or DEFAULT_ATLAS_ROOT).absolute()
    final_prefab = prefab_root / (ini.stem + '.prefab')
    task = scratch_directory(PROJECT_ROOT / 'temp', datetime.now().strftime('publish_%Y%m%d_%H%M%S_'))
    token = uuid.uuid4().hex
    write_json(task / 'owner.json', {'token': token})
    report_dir = PROJECT_ROOT / 'reports' / task.name
    report_path = report_dir / 'result.json'
    report = {'kind': 'ini-final-conversion', 'ok': False, 'status': 'failed',
              'input': str(ini), 'output': str(final_prefab), 'atlasOutput': str(atlas_output_root),
              'report': str(report_path), 'workDirectory': str(task), 'stages': {}}
    try:
        assets = next((p for p in prefab_root.parents if p.name.lower() == 'assets'), None)
        if assets is None:
            raise ValueError('Prefab output must be inside a Creator assets directory')
        atlas_asset_subdir = atlas_asset_subdir_for_output(assets, atlas_output_root)
        resource_roots = resource_directories(atlas_asset_subdir, atlas_output_root)
        texture_subdir = texture_root_for_atlas(atlas_asset_subdir)
        if texture_subdir != atlas_asset_subdir:
            report['textureOutput'] = str(resource_roots[texture_subdir])
        fonts = assets / 'Fonts'
        publication = Publication(task, PROJECT_ROOT / 'state/publications',
                                  [final_prefab, Path(str(final_prefab)+'.meta'), *resource_roots.values(), fonts,
                                   assets / 'Animation/IniConverted'])
        publication.watch(final_prefab)
        publication.watch(Path(str(final_prefab)+'.meta'))
        if final_prefab.exists() and not Path(str(final_prefab)+'.meta').is_file():
            raise ValueError('Existing prefab is missing its metadata; identity cannot be preserved')
        kwargs.update(imported_font_root=fonts, atlas_destination=atlas_output_root,
                      publication=publication, existing_prefab=final_prefab, work_root=task,
                      atlas_asset_subdir=atlas_asset_subdir)
        result = _convert_package(ini, out_root=task / 'package', **kwargs)
        report.update({k: v for k, v in result.report.items() if k in
                       {'stages', 'warnings', 'sourceNodes', 'targetNodes', 'simplifications',
                        'reviewSummary', 'resourceReferences', 'pageDefaults', 'runtimeValidation', 'acceptance', 'visualStateCoverage', 'resourceCache', 'layoutRefresh', 'sourceFrameCount', 'gameIndex', 'fontMappings', 'fallbackFont'}})
        if not result.ok:
            raise RuntimeError(result.report.get('error', 'Conversion failed'))
        if result.report.get('resourceReferences', {}).get('unresolved'):
            raise RuntimeError('Unresolved resource references; final files were not published')
        visual = read_json(task / 'package/visual-assets.json')
        if visual['unknowns']:
            raise RuntimeError('Resource preparation has unresolved items; see temporary visual-assets.json')
        metrics = dict(result.report.get('visualSummary', {}))
        for key in ('reference', 'candidate'):
            metrics.pop(key, None)
        report['visualSummary'] = metrics
        publication.add(result.prefab_path, final_prefab)
        publication.add(Path(str(result.prefab_path)+'.meta'), Path(str(final_prefab)+'.meta'))
        staged_assets = task / 'package/project/assets'
        reused_files = {Path(target).resolve(): Path(source) for target, source in visual.get('reusedFiles', {}).items()}
        reused_stage_paths = set(reused_files.values())
        resource_roots[Path('Animation/IniConverted')] = assets / 'Animation/IniConverted'
        for sub, target_root in resource_roots.items():
            source_root = staged_assets / sub
            if source_root.exists():
                for source in source_root.rglob('*'):
                    if source.is_file() and source not in reused_stage_paths:
                        if sub == Path('Animation/IniConverted'):
                            from .animations import preserve_clip
                            preserve_clip(source, target_root / source.relative_to(source_root))
                        publication.add(source, target_root / source.relative_to(source_root))
        from .asset_identity import verify_project_identities, verify_published_identities
        identities = verify_project_identities({**reused_files, **publication.files}, assets, removed=publication.removals)
        if progress: progress('发布到最终目录，并检查最终资源引用')
        report['stages']['publication'] = 'running'

        def validate_final():
            verify_published_identities(identities)
            check = call_json('prefab_tool', 'validate', final_prefab)
            if check.get('errors', 0): raise RuntimeError('Final prefab validation failed')
            refs = call_json('prefab_tool', 'uuid', final_prefab, '--resolve')
            from .asset_identity import include_embedded_textures
            refs = include_embedded_textures(final_prefab, refs)
            from .animations import clip_dependencies
            if not clip_dependencies(final_prefab, refs.get('refs', []))['ok']:
                raise RuntimeError('Published animation clips contain unresolved SpriteFrame references')
            from .core import SPRITE_MATERIAL_UUID
            missing = [r for r in refs.get('refs', []) if r.get('asset') == '(未找到)' and r.get('uuid') != SPRITE_MATERIAL_UUID]
            if missing: raise RuntimeError('Final Creator project cannot resolve published resources')
            report['finalValidation'] = {'errors': check.get('errors', 0), 'references': refs.get('count', 0), 'unresolved': missing}

        # Persist useful decisions before deleting any intermediate evidence.
        report_dir.mkdir(parents=True, exist_ok=True)
        write_json(report_dir / 'resource-identities.json', identities)
        for name in ('simplification-review', 'decisions'):
            write_json(report_dir / (name+'.json'), read_json(task / 'package' / (name+'.json')))
        contract = read_json(task / 'package/runtime-contract.json')
        write_json(report_dir / 'runtime-summary.json', {k: contract.get(k) for k in ('required', 'status', 'unknowns', 'bindings', 'targetRuntimeVerified')})
        report['files'] = publication.commit(validate_final)
        report['stages']['publication'] = 'success'
        if report.get('gameIndex'):
            report['gameIndex']['status'] = 'succeeded'
        report.update(ok=True, status='needs_review', artifacts={
            'prefab': str(final_prefab), 'atlas': str(atlas_output_root), 'fonts': str(fonts),
            'report': str(report_path), 'simplificationReview': str(report_dir/'simplification-review.json')})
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
