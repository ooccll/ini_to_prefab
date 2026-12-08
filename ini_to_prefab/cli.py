from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .audit import audit_ini
from .core import ConversionOptions, convert_ini, create_migration_plan
from .default_paths import (DEFAULT_ATLAS_ASSET_SUBDIR, DEFAULT_ATLAS_ROOT, DEFAULT_FONT_ROOT,
                            DEFAULT_PREFAB_ROOT, LEGACY_ATLAS_ASSET_SUBDIR)
from .planning import execute_plan
from .report_io import ReportStore, read_report, write_report
from .toolkit import read_json, verify_tools, write_json


def json_output(path: Path) -> Path:
    if path.suffix.lower() != '.json': raise ValueError('audit, plan and report outputs must use .json')
    return path.resolve()


def generation_summary(result: dict, report_path: Path) -> dict:
    summary = {key: result[key] for key in ('ok', 'kind', 'output', 'dryRun', 'status',
        'stages', 'warnings', 'simplifications', 'pageDefaults', 'validation') if key in result}
    if not result.get('dryRun'):
        summary['report'] = str(report_path.resolve())
    return summary


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description='Desktop legacy INI migration: audit, explicit plan, EXE generation')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('check-tools')
    repair = commands.add_parser('repair-references', help='Repair imported resource UUID changes using recorded asset identities')
    repair.add_argument('--prefab', required=True, type=Path)
    repair.add_argument('--report', type=Path, help='Successful conversion result.json; automatically located when omitted')
    auto = commands.add_parser('auto', help='One-click audit, resources, simplification, generation and validation')
    auto.add_argument('--ini', required=True, type=Path)
    auto.add_argument('--out-root', type=Path, help='Legacy package mode: new directory, incompatible with final output options')
    auto.add_argument('--prefab-root', type=Path, help=f'Prefab 输出根目录，保留源 INI 在 ui/Config/Default 下的目录（默认 {DEFAULT_PREFAB_ROOT.as_posix()}）')
    auto.add_argument('--atlas-output-root', type=Path, help=f'Final atlas directory (default: {DEFAULT_ATLAS_ROOT.as_posix()})')
    auto.add_argument('--client-root', type=Path, help='Inferred from INI path when omitted')
    auto.add_argument('--atlas-root', type=Path)
    auto.add_argument('--imported-font-root', type=Path,
                      help=f'Font directory for --out-root (default: {DEFAULT_FONT_ROOT.as_posix()})')
    auto.add_argument('--lua', action='append', type=Path, default=[])
    auto.add_argument('--identity-namespace', default='legacy-ui')
    auto.add_argument('--preserve-hierarchy', action='store_true')
    auto.add_argument('--dependency-report', type=Path, help='节点依赖工具的 conversion-manifest.json 或 scan.json。有 Widget 时输出到 INI 同名目录')
    auto.add_argument('--include-ai-widgets', action='store_true', help='显式包含已自行复核的 AI 建议模板')

    prepare=commands.add_parser('prepare-visual')
    prepare.add_argument('--audit',action='append',type=Path,required=True)
    prepare.add_argument('--client-root',type=Path,required=True)
    prepare.add_argument('--atlas-root',type=Path,required=True)
    prepare.add_argument('--assets-root',type=Path,required=True)
    prepare.add_argument('--imported-font-root', type=Path,
                         help=f'Existing Creator font directory (default: {DEFAULT_FONT_ROOT.as_posix()})')
    prepare.add_argument('--atlas-subdir', type=Path, default=DEFAULT_ATLAS_ASSET_SUBDIR,
                         help=f'Atlas directory relative to staged assets (default: {DEFAULT_ATLAS_ASSET_SUBDIR})')
    prepare.add_argument('--out',type=Path,required=True)
    audit = commands.add_parser('audit')
    audit.add_argument('--ini', required=True, type=Path)
    audit.add_argument('--lua', action='append', type=Path, default=[])
    audit.add_argument('--out', required=True, type=Path)
    audit.add_argument('--probe-hidden-layout', action='store_true', help='materialize explicitly recorded hidden/page layout snapshots without editing INI')
    audit.add_argument('--layout-workers', type=int, choices=range(1,5), default=4,
                       help='parallel hidden layout queries (1-4, default 4; 1 runs serially)')
    plan = commands.add_parser('plan')
    plan.add_argument('--audit', required=True, type=Path)
    plan.add_argument('--client-root', required=True, type=Path)
    plan.add_argument('--atlas-root', type=Path)
    plan.add_argument('--decisions', type=Path)
    plan.add_argument('--visual-assets',type=Path)
    plan.add_argument('--identity-namespace',default='legacy-ui')
    plan.add_argument('--font-uuid', help='explicit imported target font UUID; otherwise preview fallback is reported')
    plan.add_argument('--out', required=True, type=Path)
    run = commands.add_parser('run')
    run.add_argument('--plan', required=True, type=Path)
    run.add_argument('--prefab', required=True, type=Path)
    run.add_argument('--report', required=True, type=Path)
    run.add_argument('--dry-run', action='store_true')
    validate = commands.add_parser('validate')
    for name in ('ini','prefab','out-root'):
        validate.add_argument('--'+name,required=True,type=Path)
    validate.add_argument('--canvas-width',required=True,type=int)
    validate.add_argument('--canvas-height',required=True,type=int)
    validate.add_argument('--mode',choices=['canvas','content'],required=True)
    validate.add_argument('--reference-origin',nargs=2,type=int)
    validate.add_argument('--candidate-origin',nargs=2,type=int)
    convert = commands.add_parser('convert')
    for name in ('ini', 'prefab-root', 'client-root'):
        convert.add_argument('--' + name, required=True, type=Path)
    for name in ('atlas-root', 'merge-tga', 'texture-packer', 'report'):
        convert.add_argument('--' + name, type=Path)
    convert.add_argument('--font-uuid')
    convert.add_argument('--identity-namespace',default='legacy-ui')
    convert.add_argument('--prepare-resources', action='store_true', help='explicitly generate resources in the chosen staging atlas root')
    args = parser.parse_args()
    report_store = ReportStore()
    try:
        if args.command == 'auto':
            from .pipeline import automatic_convert
            result = automatic_convert(args.ini, out_root=args.out_root, client_root=args.client_root,
                prefab_root=args.prefab_root, atlas_output_root=args.atlas_output_root,
                atlas_root=args.atlas_root, imported_font_root=args.imported_font_root, lua_paths=args.lua,
                identity_namespace=args.identity_namespace, preserve_hierarchy=args.preserve_hierarchy,
                dependency_report=args.dependency_report, include_ai_widgets=args.include_ai_widgets,
                progress=lambda message: print(message, file=sys.stderr, flush=True)).report
        elif args.command == 'repair-references':
            from .reference_repair import repair_references
            result = repair_references(args.prefab, report_path=args.report,
                progress=lambda message: print(message, file=sys.stderr, flush=True)).report
        elif args.command == 'check-tools':
            result = verify_tools()
        elif args.command == 'prepare-visual':
            from .visual import prepare_visual_assets
            result=prepare_visual_assets([read_report(p, store=report_store) for p in args.audit],args.client_root,args.atlas_root,args.assets_root,args.imported_font_root,
                                          atlas_asset_subdir=args.atlas_subdir)
            write_json(json_output(args.out),result)
            result={'ok':True,'fonts':len(result['fonts']),'atlases':len(result['images']),'unknowns':result['unknowns'],'out':str(args.out)}
        elif args.command == 'audit':
            result = audit_ini(args.ini, args.lua, probe_hidden_layout=args.probe_hidden_layout,
                               layout_workers=args.layout_workers)
            write_report(json_output(args.out), result, store=report_store)
            result = {'ok': True, 'out': str(args.out.resolve()), 'sectionCount': result['sectionCount'],
                      'scrollCount': len(result['scrolls']), 'luaCoverage': result['lua']['coverage'], 'graph': {k:v for k,v in result['graph'].items() if k != 'children'}}
        elif args.command == 'plan':
            source = read_report(args.audit, store=report_store)
            out = json_output(args.out)
            visual_assets=read_json(args.visual_assets) if args.visual_assets else None
            atlas_root = args.atlas_root
            if visual_assets:
                atlas_root = Path(visual_assets.get('atlasAssetRoot') or
                                  (Path(visual_assets['assetsRoot']) / LEGACY_ATLAS_ASSET_SUBDIR))
            options = ConversionOptions(Path(source['input']), out.parent / 'project/assets/Prefab', args.client_root, atlas_root, font_uuid=args.font_uuid,visual_assets=visual_assets,identity_namespace=args.identity_namespace)
            result = create_migration_plan(options, source, read_json(args.decisions) if args.decisions else {})
            write_report(out, result, store=report_store)
            result = {'ok': True, 'out': str(out), 'sourceNodes': result['sourceNodeCount'],
                      'targetNodes': result['targetNodeCount'], 'simplifications': result['simplifications'],
                      'warnings': len(result['warnings']), 'adapterRequired': result['adapterContract']['required']}
        elif args.command == 'run':
            if args.plan.resolve() == json_output(args.report): raise ValueError('report would overwrite the plan')
            result = execute_plan(read_report(args.plan, store=report_store), args.prefab,
                                  json_output(args.report), dry_run=args.dry_run, report_store=report_store,
                                  progress=lambda message: print(message, file=sys.stderr, flush=True))
            result = generation_summary(result, args.report)
        elif args.command == 'validate':
            from .validation import validate_renders
            result = validate_renders(args.ini,args.prefab,args.out_root,canvas=(args.canvas_width,args.canvas_height),
                mode=args.mode,reference_origin=tuple(args.reference_origin) if args.reference_origin else None,
                candidate_origin=tuple(args.candidate_origin) if args.candidate_origin else None)
        else:
            options = ConversionOptions(ini_path=args.ini, prefab_root=args.prefab_root, client_root=args.client_root,
                atlas_root=args.atlas_root, merge_tga=args.merge_tga, texture_packer=args.texture_packer,
                report_path=json_output(args.report) if args.report else None, prepare_resources=args.prepare_resources, font_uuid=args.font_uuid,identity_namespace=args.identity_namespace)
            converted = convert_ini(options, progress=lambda message: print(message, file=sys.stderr, flush=True))
            result = generation_summary(converted.report, converted.report_path)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get('ok', True) else 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False, indent=2))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
