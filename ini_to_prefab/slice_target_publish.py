"""Commit a previewed batch of sprite metadata and recover interrupted writes."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from tempfile import mkdtemp

from .atlas_publication import AtlasMutex
from .publication import Publication, recover_publication
from .toolkit import read_json, write_json
from .workspace import filesystem_path, safe_remove_task


def _workspace(target_root, state_root):
    if state_root is None:
        local = Path(os.environ.get('LOCALAPPDATA') or Path.home() / '.local' / 'state')
        state_root = local / 'IniCocosSlices' / 'transactions'
    identity = os.path.normcase(str(Path(target_root).resolve())).encode('utf-8')
    directory = Path(state_root).resolve() / ('slice-' + hashlib.sha256(identity).hexdigest())
    return filesystem_path(directory, descendants=True)


def _owned_work(work, target_root):
    if not work.exists():
        return False
    if work.is_symlink() or work.resolve() != work or not (work / 'owner.json').is_file():
        raise ValueError(f'恢复目录缺少本工具的任务标记：{work}')
    owner = read_json(work / 'owner.json')
    if (not isinstance(owner, dict) or owner.get('kind') != 'ini-cocos-slices-publication'
            or Path(owner.get('targetRoot', '')) != Path(target_root).resolve()):
        raise ValueError(f'恢复目录不属于当前资源目录：{work}')
    return True


def pending_recovery(target_root, *, state_root=None):
    """Read the local ownership record only. A preview never writes to disk."""
    return _owned_work(_workspace(target_root, state_root), target_root)


def _check_target(target, allowed_roots):
    if (not target.is_absolute() or target.resolve() != target or ':' in target.name
            or not target.name.casefold().endswith(('.png.meta', '.plist.meta', '.json'))
            or not any(target.is_relative_to(root) and target != root for root in allowed_roots)):
        raise ValueError(f'宫格元数据目标不在本次授权目录中：{target}')


def _recover_work(work, target_root, allowed_roots):
    if not _owned_work(work, target_root):
        return 0
    journal = work / 'publication.json'
    recovered = 0
    if journal.is_file():
        state = read_json(journal)
        if state.get('status') not in ('publishing', 'rollback_failed', 'rolled_back', 'committed'):
            raise ValueError(f'无法识别发布状态，请检查恢复记录：{work}')
        if state['status'] in ('publishing', 'rollback_failed'):
            targets = [Path(p) for p in read_json(work / 'owner.json')['targets']]
            for target in targets:
                _check_target(target, allowed_roots)
            entries = state['files']
            if (len(entries) != len(targets) or {Path(e['target']) for e in entries} != set(targets)
                    or any(not e.get('before') or not e.get('after') or e.get('operation') or
                           e.get('previousFilename') for e in entries)):
                raise ValueError(f'恢复记录与原任务文件不一致：{work}')
            recovered = recover_publication(work, targets)
    safe_remove_task(work, work.parent)
    return recovered


def recover_slices(target_root, allowed_roots, *, state_root=None):
    work = _workspace(target_root, state_root)
    with AtlasMutex(work):
        return _recover_work(work, target_root, allowed_roots)


def apply_slices(plan, *, state_root=None, progress=None):
    work = _workspace(plan.target_root, state_root)
    with AtlasMutex(work):
        if _recover_work(work, plan.target_root, plan.allowed_roots):
            raise RuntimeError('已恢复中断的写入，请重新扫描资源。')
        if not plan.outputs:
            return []
        for target in plan.outputs:
            _check_target(target, plan.allowed_roots)
            if not plan.expected.get(target):
                raise ValueError(f'待修改资源缺少扫描快照：{target}')

        work.parent.mkdir(parents=True, exist_ok=True)
        staging = Path(mkdtemp(prefix='new-slice-', dir=work.parent))
        try:
            write_json(staging / 'owner.json', {
                'kind': 'ini-cocos-slices-publication', 'targetRoot': str(plan.target_root.resolve()),
                'targets': [str(target) for target in plan.outputs],
            })
            # An abandoned workspace with this fixed name always has a complete owner record.
            staging.rename(work)
        finally:
            if staging.exists():
                safe_remove_task(staging, work.parent)
        try:
            publication = Publication(work, work / 'journal', list(plan.allowed_roots))
            publication.static_progress = progress
            for target, snapshot in plan.expected.items():
                if target.resolve() != target:
                    raise RuntimeError(f'扫描后资源路径已变化：{target}')
                publication.expected[target] = snapshot
                publication.add_lock(target)
            for index, (target, content) in enumerate(plan.outputs.items()):
                staged = work / f'new-{index}'
                staged.write_bytes(content)
                publication.add(staged, target)
            return publication.commit(lambda: None)
        finally:
            journal = work / 'publication.json'
            if not journal.exists() or read_json(journal)['status'] in ('committed', 'rolled_back'):
                safe_remove_task(work, work.parent)
