"""Preview and apply the combined slice requirements of a directory of UI INIs."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from .publication import digest
from .slice_scan import collect_ini_uses, discover_ini_files
from .slice_target import SlicePlan, apply_slices, plan_slices
from .slice_target_publish import pending_recovery, recover_slices


@dataclass
class ScanResult:
    ini_root: Path
    ini_count: int
    reference_count: int
    inputs: dict[Path, str | None]
    ini_files: set[Path]
    warnings: list[dict]
    target: SlicePlan
    recovery_pending: bool
    applied_frames: int = 0


def scan(ini_dir: Path, cocos_dir: Path, *, client_root: Path | None = None, log=None) -> ScanResult:
    ini_dir = Path(ini_dir).expanduser().resolve()
    # Creator commonly exposes UIAtlas and Texture through directory junctions.
    # Their selected names identify the asset layout even when the backing folder has another name.
    cocos_dir = Path(cocos_dir).expanduser().absolute()
    for label, path in [('INI', ini_dir), ('Cocos', cocos_dir)]:
        if not path.is_dir():
            raise ValueError(f'{label} 目录不存在：{path}')
    if client_root is not None:
        client_root = Path(client_root).expanduser().resolve()
        if not client_root.is_dir():
            raise ValueError(f'旧客户端目录不存在：{client_root}')

    last_update = 0.0

    def progress(done, total, relative_path):
        nonlocal last_update
        now = monotonic()
        if log and (done == total or now - last_update >= 0.5):
            log(f'读取 INI {done}/{total}　{relative_path}')
            last_update = now

    inputs = {}
    count, uses, warnings = collect_ini_uses(
        ini_dir, client_root=client_root, inputs=inputs, progress=progress)
    if log:
        log(f'扫描了 {count} 个 INI，正在匹配 {len(uses)} 条宫格引用。')
    target = plan_slices(uses, cocos_dir, progress=log)
    ini_files = {path for path in inputs if path.suffix.casefold() == '.ini'}
    return ScanResult(ini_dir, count, len(uses), inputs, ini_files, warnings, target,
                      pending_recovery(target.target_root))


def recover(plan: ScanResult):
    return recover_slices(plan.target.target_root, plan.target.allowed_roots)


def apply(plan: ScanResult, *, log=None) -> int:
    if plan.recovery_pending or pending_recovery(plan.target.target_root):
        raise ValueError('发现上次中断的写入，请重新扫描并恢复后再应用。')
    if plan.applied_frames or not plan.target.changes:
        return 0
    if set(discover_ini_files(plan.ini_root)) != plan.ini_files:
        raise ValueError('扫描后 INI 文件清单已变化，请重新扫描。')
    for path, expected in plan.inputs.items():
        try:
            current = digest(path)
        except OSError:
            # An INI unreadable at both scans has no rows in the preview.
            if expected is None and path in plan.ini_files:
                continue
            raise
        if current != expected:
            raise ValueError(f'扫描后源文件已变化，请重新扫描：{path}')
    if log:
        log(f'正在写入 {len(plan.target.changes)} 个帧的宫格设置。')
    apply_slices(plan.target)
    plan.applied_frames = len(plan.target.changes)
    return plan.applied_frames


def report(plan: ScanResult) -> dict:
    return {
        'kind': 'ini-cocos-slices',
        'iniRoot': str(plan.ini_root),
        'cocosRoot': str(plan.target.target_root),
        'iniCount': plan.ini_count,
        'referenceCount': plan.reference_count,
        'changes': plan.target.changes,
        'matching': plan.target.matching,
        'unchanged': plan.target.unchanged,
        'warnings': [*plan.warnings, *plan.target.warnings],
        'appliedFrames': plan.applied_frames,
        'recoveryPending': plan.recovery_pending,
    }
