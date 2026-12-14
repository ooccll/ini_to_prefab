"""Find existing main prefabs and refresh only the selected, unambiguous sources."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from functools import cache
import os
from pathlib import Path
import time

from . import pipeline
from .prefab_output import PrefabPaths, default_directory, successful_publications
from .toolkit import write_json
from .workspace import scratch_directory


@dataclass(frozen=True)
class Match:
    prefab: Path
    ini: Path | None
    reason: str


@dataclass(frozen=True)
class Scan:
    ini_root: Path
    prefab_root: Path
    items: tuple[Match, ...]


def _prefabs(root):
    def fail(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=fail):
        base = Path(folder)
        dirs[:] = [d for d in dirs if not (base / d).is_symlink() and not (base / d).is_junction()]
        for name in files:
            if Path(name).suffix.casefold() == '.prefab':
                yield base / name


def _history(prefabs):
    """Use only the newest successful publication for each scanned file."""
    unknown = set(prefabs)
    history = {}
    if not unknown:
        return history
    for report in successful_publications(pipeline.PROJECT_ROOT / 'reports'):
        output = Path(report['output'])
        if output in unknown and report.get('input'):
            history[output] = Path(report['input'])
            unknown.remove(output)
        for widget in report.get('widgets') or ():
            if not isinstance(widget, dict) or not widget.get('prefab'):
                continue
            target = Path(widget['prefab'])
            if target in unknown:
                history[target] = None
                unknown.remove(target)
        if not unknown:
            break
    return history


def scan_existing(ini_root: Path, prefab_root: Path) -> Scan:
    """Match mirrored and grouped paths, without parsing or updating the assets or manifest."""
    ini_root, prefab_root = ini_root.resolve(), prefab_root.absolute()
    for root in (ini_root, prefab_root):
        if not root.is_dir():
            raise ValueError(f'目录不存在：{root}')
    if default_directory(ini_root) != ini_root:
        raise ValueError('请选择源客户端的 ui/Config/Default 根目录')
    client = ini_root.parents[2]
    journal = pipeline.PROJECT_ROOT / 'state/publications'
    prefabs = sorted(_prefabs(prefab_root), key=lambda p: str(p).casefold())
    history = _history(prefabs)

    @cache
    def record(layout):
        return layout.read_record(journal, client, Path.is_file)

    def match(prefab):
        if prefab.is_symlink() or not prefab.is_file():
            return Match(prefab, None, '文件不存在或为链接')
        relative = prefab.relative_to(prefab_root)
        flat = ini_root / relative.with_suffix('.ini')
        candidates = [flat]
        if prefab.parent != prefab_root:
            outer = flat.parent.with_name(flat.parent.name + '.ini')
            bundle = PrefabPaths.in_directory(outer, prefab.parent.parent)
            owner = record(bundle)
            if owner and any(name.casefold() == prefab.stem.casefold() for _, _, name in owner['names']):
                return Match(prefab, None, '已登记的子预制，随主界面处理')
            if prefab.parent.name.casefold() == prefab.stem.casefold():
                candidates.append(outer)

        owners = set()
        available = []
        for source in candidates:
            layout = PrefabPaths.in_directory(source, prefab_root / source.parent.relative_to(ini_root))
            saved = record(layout)
            if saved and layout.recorded_main(saved) == prefab:
                owners.add(Path(saved['source']))
            if source.is_file() and source.resolve() == source:
                available.append(source)
        if not owners and prefab in history:
            if history[prefab] is None:
                return Match(prefab, None, '历史发布的子预制，随主界面处理')
            owners.add(history[prefab])
        if len(owners) > 1:
            return Match(prefab, None, '发布记录指向多个来源')
        if owners:
            available = [p for p in available if p in owners]
            if not available:
                return Match(prefab, None, '已登记的来源缺失或与当前路径不符')
        if len(available) > 1:
            return Match(prefab, None, '多个候选 INI：' + '、'.join(str(p.relative_to(ini_root)) for p in available))
        if not available:
            return Match(prefab, None, '无对应 INI')
        source = available[0]
        return Match(prefab, source, '相对路径' if source == flat else '同名子目录')

    items = []
    by_source = defaultdict(list)
    for prefab in prefabs:
        try:
            item = match(prefab)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            item = Match(prefab, None, f'无法核对来源：{exc}')
        if item.ini:
            by_source[item.ini].append(len(items))
        items.append(item)

    for source, indices in by_source.items():
        if len(indices) == 1:
            continue
        layout = PrefabPaths.from_source(source, prefab_root)
        saved = record(layout)
        known = [items[i].prefab for i in indices if history.get(items[i].prefab) == source]
        main = known[0] if len(known) == 1 else None
        if saved:
            main = layout.recorded_main(saved)
        for index in indices:
            if items[index].prefab != main:
                items[index] = Match(items[index].prefab, None, f'同一 INI 有多份预制：{source.name}')
    return Scan(ini_root, prefab_root, tuple(items))


def run_batch(scan: Scan, selected: set[Path], *, atlas_output_root: Path,
              dependency_report: Path | None = None, generate_prefab_meta=False,
              include_ai_widgets=False, stop=None, notify=None) -> Path:
    """Each interface keeps its own normal publication transaction. Stop between transactions."""
    if not selected or not selected <= {item.prefab for item in scan.items if item.ini}:
        raise ValueError('请选择扫描结果中匹配成功的界面')
    if include_ai_widgets and not dependency_report:
        raise ValueError('包含 AI 模板建议时请选择动态模板检测结果')
    if dependency_report and not dependency_report.is_file():
        raise ValueError(f'动态模板检测结果不存在：{dependency_report}')
    assets = next((p for p in scan.prefab_root.parents if p.name.casefold() == 'assets'), None)
    if assets is None:
        raise ValueError('Prefab 输出根目录必须位于 Creator 的 assets 目录下')
    pipeline.atlas_asset_subdir_for_output(assets, atlas_output_root)
    started = time.monotonic()
    # A second candidate or a competing publication may have appeared during review.
    # Only remove stale selections, never add newly discovered files to this run.
    current = {m.prefab: m.ini for m in scan_existing(scan.ini_root, scan.prefab_root).items}
    folder = scratch_directory(pipeline.PROJECT_ROOT / 'reports', datetime.now().strftime('batch_%Y%m%d_%H%M%S_'))
    path = folder / 'result.json'
    rows = [dict(prefab=str(m.prefab), ini=str(m.ini) if m.ini else None, reason=m.reason,
                 status='skipped' if not m.ini else 'pending' if m.prefab in selected else 'unselected')
            for m in scan.items]
    report = dict(kind='prefab-batch-refresh', iniRoot=str(scan.ini_root), prefabRoot=str(scan.prefab_root),
                  atlasOutput=str(atlas_output_root), dependencyReport=str(dependency_report) if dependency_report else None,
                  generateMeta=generate_prefab_meta, includeAi=include_ai_widgets, selected=len(selected), items=rows)

    def save(status):
        report.update(status=status, seconds=round(time.monotonic() - started, 2),
                      counts=dict(Counter(row['status'] for row in rows)))
        pending = path.with_suffix('.tmp')
        write_json(pending, report)
        pending.replace(path)

    def emit(event, payload):
        if notify:
            notify(event, payload)

    save('running')
    emit('report', path)
    for index, (item, row) in enumerate(zip(scan.items, rows)):
        if row['status'] != 'pending':
            continue
        if stop and stop.is_set():
            for pending in rows[index:]:
                if pending['status'] == 'pending':
                    pending['status'] = 'stopped'
            break
        emit('start', index)
        before = time.monotonic()
        try:
            if not item.ini.is_file() or not item.prefab.is_file():
                row.update(status='skipped', reason='扫描后 INI 或主预制已不存在')
            elif current.get(item.prefab) != item.ini:
                row.update(status='skipped', reason='匹配关系已改变，请重新扫描')
            elif (item.ini.resolve() != item.ini or
                  item.prefab.resolve() != scan.prefab_root.resolve() / item.prefab.relative_to(scan.prefab_root)):
                row.update(status='skipped', reason='扫描后路径指向发生变化')
            else:
                result = pipeline.automatic_convert(
                    item.ini, prefab_root=scan.prefab_root, refresh_target=item.prefab,
                    atlas_output_root=atlas_output_root, preserve_hierarchy=True,
                    dependency_report=dependency_report, include_ai_widgets=include_ai_widgets,
                    generate_prefab_meta=generate_prefab_meta, progress=lambda text: emit('log', text))
                row.update(status='success' if result.ok else 'failed', report=str(result.report_path),
                           warnings=len(result.report.get('warnings', [])))
                if not result.ok:
                    row['reason'] = result.report.get('error', '转换失败')
                else:
                    retained = [w['prefab'] for w in result.report.get('warnings', [])
                                if w['code'] == 'widget_lua_bind_unmatched']
                    if retained:
                        row['retainedWidgets'] = retained
        except Exception as exc:
            row.update(status='failed', reason=str(exc) or type(exc).__name__)
        row['seconds'] = round(time.monotonic() - before, 2)
        save('running')
        emit('finish', (index, dict(row)))
    save('stopped' if any(row['status'] == 'stopped' for row in rows) else 'completed')
    return path
