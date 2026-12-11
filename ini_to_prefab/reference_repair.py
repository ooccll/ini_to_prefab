"""Repair imported UUID drift using recorded asset paths and frame identities only."""
from __future__ import annotations

import json
import shutil
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from .asset_identity import definitions, verify_project_identities
from .core import ConversionResult, SPRITE_MATERIAL_UUID
from .publication import Publication
from .toolkit import PROJECT_ROOT, call_json, read_json, write_json, verify_tools
from .workspace import scratch_directory, safe_remove_task


def missing_references(prefab: Path):
    from .asset_identity import include_embedded_textures
    refs = include_embedded_textures(prefab, call_json('prefab_tool', 'uuid', prefab, '--resolve'))['refs']
    from .animations import clip_dependencies
    if not clip_dependencies(prefab, refs)['ok']:
        raise ValueError('动画资源内部帧引用已失效；请在目标工程修复相应的动画片段。')
    return [r for r in refs if r.get('asset') == '(未找到)' and r['uuid'] != SPRITE_MATERIAL_UUID]


def find_identity_report(prefab: Path, report_path: Path | None = None) -> Path:
    candidates = [report_path] if report_path else sorted(
        (PROJECT_ROOT / 'reports').glob('*/result.json'), key=lambda p: p.stat().st_mtime_ns, reverse=True)
    for path in candidates:
        try:
            report = read_json(path)
        except (OSError, ValueError):
            if report_path: raise
            continue
        if not isinstance(report, dict):
            if report_path: raise ValueError('指定文件不是转换结果报告')
            continue
        if (report.get('kind') == 'ini-final-conversion' and report.get('ok') is True
                and (Path(report.get('output', '')).resolve() == prefab.resolve()
                     or any(w.get('action') != 'reused' and Path(w['prefab']).resolve() == prefab.resolve()
                            for w in report.get('widgets', [])))):
            identities = path.parent / 'resource-identities.json'
            if identities.is_file():
                return identities
        if report_path:
            raise ValueError('指定报告不属于此 Prefab 的成功转换，或缺少资源身份记录')
    raise ValueError('缺少该 Prefab 的资源身份记录，无法安全修复。请用新版工具重新转换一次。')


def reference_mapping(missing: list[dict], records: list[dict], publication: Publication):
    wanted = {ref['uuid'] for ref in missing}
    locations = {}
    for record in records:
        if record['uuid'] not in wanted:
            continue
        location = (Path(record['meta']).resolve(), record['key'], record.get('frame'))
        if record['uuid'] in locations and locations[record['uuid']] != location:
            raise ValueError(f'资源身份记录存在歧义：{record["uuid"]}')
        locations[record['uuid']] = location
    unknown = wanted - locations.keys()
    if unknown:
        raise ValueError(f'{len(unknown)} 个缺失 UUID 不在转换记录中，停止修复：' + ', '.join(sorted(unknown)[:5]))
    mapping, current = {}, {}
    for old, (meta, key, frame) in locations.items():
        publication.watch(meta)
        if not meta.is_file():
            raise ValueError(f'资源元数据文件已缺失：{meta}')
        payload = Path(str(meta)[:-5])
        publication.watch(payload)
        if not payload.is_file():
            raise ValueError(f'资源文件已缺失：{payload}')
        if meta not in current:
            current[meta] = dict((trail, identifier) for identifier, trail in definitions(read_json(meta)))
        new = current[meta].get(key)
        if not new and meta.name.lower().endswith('.plist.meta') and key.startswith('/subMetas/'):
            from .frame_mapping import legacy_key, frame_mapping
            if frame is None:
                try:
                    frame, alias = legacy_key(key[len('/subMetas/'):])
                    if alias is not None: frame = None
                except ValueError:
                    pass
            if type(frame) is not int or frame < 0:
                raise ValueError(f'缺少可靠的图集帧号，无法按新名称修复：{meta} ({key})')
            json_path = payload.with_suffix('.json')
            publication.watch(json_path)
            if not json_path.is_file():
                raise ValueError(f'缺少图集帧号映射：{json_path}')
            metadata = read_json(meta)
            frame_index = frame_mapping(metadata.get('subMetas', {}), read_json(json_path))
            matches = [name for name, identity in frame_index.items() if identity == (frame, None)]
            if len(matches) != 1:
                raise ValueError(f'无法唯一匹配图集帧号 {frame}：{json_path}')
            key = '/subMetas/' + matches[0]
            new = current[meta].get(key)
        if not new or new == old:
            raise ValueError(f'无法确认资源的新 UUID：{meta} ({key})；请等待 Creator 完成导入')
        mapping[old] = {'uuid': new, 'meta': str(meta), 'key': key}
    return mapping


def repair_references(prefab: Path, *, report_path: Path | None = None, progress=None) -> ConversionResult:
    prefab = prefab.resolve()
    if not prefab.is_file():
        raise FileNotFoundError(prefab)
    task = scratch_directory(PROJECT_ROOT / 'temp', datetime.now().strftime('repair_%Y%m%d_%H%M%S_'))
    output_report = PROJECT_ROOT / 'reports' / task.name / 'result.json'
    report = {'kind': 'ini-reference-repair', 'ok': False, 'output': str(prefab),
              'changedReferences': 0, 'runtimeVerified': False, 'workDirectory': str(task)}
    publication = None
    try:
        if not verify_tools()['ok']: raise ValueError('捆绑工具哈希不匹配')
        if progress: progress('检查 Prefab 资源引用')
        publication = Publication(task, PROJECT_ROOT / 'state/publications', [prefab])
        publication.watch(prefab)
        publication.watch(Path(str(prefab) + '.meta'))
        missing = missing_references(prefab)
        report['missingBefore'] = len(missing)
        if missing:
            identities_path = find_identity_report(prefab, report_path)
            records = read_json(identities_path)
            mapping = reference_mapping(missing, records, publication)
            assets = next((p for p in prefab.parents if p.name.lower() == 'assets'), None)
            if assets is None: raise ValueError('Prefab 不在 Creator assets 目录中')
            metas = {Path(item['meta']): Path(item['meta']) for item in mapping.values()}
            verify_project_identities(metas, assets)
            candidate = task / prefab.name
            shutil.copy2(prefab, candidate)
            grouped = defaultdict(list)
            for ref in missing:
                grouped[ref['id']].append(ref)
            if progress: progress(f'按资源路径和帧名修复 {len(missing)} 处引用，不重新打包图集')
            for index, (component, references) in enumerate(grouped.items(), 1):
                args = ['set', str(candidate), '--id', str(component), '--force']
                for ref in references:
                    field = ref['field'] if ref.get('literal') else ref['field'] + '.__uuid__'
                    args.extend(['--attr', field, '--value', json.dumps(mapping[ref['uuid']]['uuid'])])
                call_json('prefab_tool', *args)
                if progress and index % 100 == 0: progress(f'已修复 {index}/{len(grouped)} 个组件')
            if call_json('prefab_tool', 'validate', candidate).get('errors', 0):
                raise ValueError('候选 Prefab 结构校验失败')
            publication.add(candidate, prefab)

            def validate_final():
                if missing_references(prefab): raise ValueError('修复后仍有缺失资源引用，已停止发布')
                if call_json('prefab_tool', 'validate', prefab).get('errors', 0):
                    raise ValueError('最终 Prefab 结构校验失败')

            report['files'] = publication.commit(validate_final)
            report.update(changedReferences=len(missing), changedComponents=len(grouped),
                          identityReport=str(identities_path), mapping=mapping)
        report.update(ok=True, status='repaired' if missing else 'references_valid', missingAfter=0)
        report.pop('workDirectory', None)
        write_json(output_report, report)
        try:
            safe_remove_task(task, PROJECT_ROOT / 'temp')
            report['cleanup'] = 'success'
        except Exception as exc:
            report.update(cleanup='failed', cleanupError=str(exc), workDirectory=str(task))
        if publication.index.exists():
            write_json(publication.index, {'status': 'committed', 'report': str(output_report),
                                          'destinations': [str(prefab)]})
    except Exception as exc:
        report.update(ok=False, status='failed', error=str(exc), workDirectory=str(task))
    write_json(output_report, report)
    return ConversionResult(report['ok'], prefab, output_report, report)
