"""Recursively convert UITex resources and publish each Creator atlas as a unit."""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile
from typing import Callable

from .atlas import SUFFIXES, asset_file, check_texture_links
from .atlas_publication import AtlasMutex
from .batch_atlas_asset import build_atlas
from .publication import Publication, digest
from .toolkit import read_json
from .workspace import safe_remove_task


@dataclass
class BatchResult:
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0


def _scan(source: Path, destination: Path) -> list[Path]:
    def raise_error(error):
        raise error

    found = []
    for folder, directories, filenames in os.walk(source, onerror=raise_error):
        parent = Path(folder)
        directories[:] = [name for name in directories if not (parent / name).is_junction()
                          and (parent / name).resolve() != destination]
        found.extend(parent / name for name in filenames if Path(name).suffix.casefold() == '.uitex')
    return sorted(found, key=lambda path: path.relative_to(source).as_posix().casefold())


def _recover(work: Path, targets: list[Path]) -> None:
    """Undo replacements left by an interrupted process before starting another build."""
    journal = work / 'publication.json'
    if not journal.is_file():
        return
    state = read_json(journal)
    if state['status'] not in {'publishing', 'rollback_failed'}:
        return
    with ExitStack() as locks:
        for target in targets:
            locks.enter_context(AtlasMutex(target))
        for entry in reversed(state['files']):
            target = Path(entry['target'])
            if target not in targets:
                raise ValueError(f'恢复记录中的输出路径无效：{target}')
            current = digest(target)
            if current == entry['before']:
                continue
            if current != entry['after']:
                raise RuntimeError(f'中断后文件已被其他程序修改，请检查备份：{work}')
            if entry['before'] is None:
                target.unlink()
            else:
                backup = Path(entry['backup']).resolve()
                if backup.parent != work / 'backups' or digest(backup) != entry['before']:
                    raise RuntimeError(f'中断记录缺少可恢复的备份：{work}')
                Publication._replace(backup, target)


def _convert_one(source: Path, root: Path, existing: Path, progress: Callable[[str], None]) -> bool:
    targets = [asset_file(existing, suffix) for suffix in SUFFIXES]
    work_root = Path(tempfile.gettempdir()).resolve() / 'uitex-atlas-batch'
    key = hashlib.sha256(os.path.normcase(str(existing)).encode('utf-8')).hexdigest()
    work = work_root / key
    with AtlasMutex(existing):
        if work.exists():
            _recover(work, targets)
            safe_remove_task(work, work_root)
        work.mkdir(parents=True)
        try:
            publication = Publication(work, work / 'journal', [existing.parent])
            for path in targets:
                publication.watch(path)
                publication.add_lock(path)
            staged = build_atlas(source, root, work, existing, warn=progress)
            if staged is None:
                return False
            for path, suffix in zip(targets, SUFFIXES):
                publication.add(asset_file(staged, suffix), path)
            publication.commit(lambda: check_texture_links(existing))
            return True
        finally:
            journal = work / 'publication.json'
            # Leave the journal and backups available if rollback itself could not finish.
            if not journal.is_file() or read_json(journal)['status'] in {'committed', 'rolled_back'}:
                safe_remove_task(work, work_root)


def convert_directory(source: Path, destination: Path, *, progress: Callable[[str], None] = print) -> BatchResult:
    source = Path(source).expanduser().resolve()
    destination = Path(destination).expanduser().resolve()
    if not source.is_dir():
        raise ValueError(f'找不到 UITex 源目录：{source}')
    if destination.exists() and not destination.is_dir():
        raise ValueError(f'输出路径不是目录：{destination}')
    inputs = _scan(source, destination)
    if not inputs:
        raise ValueError(f'源目录及其子目录中没有 UITex：{source}')

    result = BatchResult()
    progress(f'找到 {len(inputs)} 个 UITex 图集。')
    for index, path in enumerate(inputs, 1):
        relative = path.relative_to(source)
        label = f'[{index}/{len(inputs)}] {relative}'
        progress(f'{label}  正在转换')
        try:
            existing = (destination / relative.with_suffix('')).resolve()
            if not existing.is_relative_to(destination):
                raise ValueError(f'输出目录链接指向所选目录之外：{existing}')
            if any(asset_file(existing, suffix).is_symlink() for suffix in SUFFIXES):
                raise ValueError(f'图集输出文件指向符号链接：{existing}')
            converted = _convert_one(path, source, existing, progress)
        except Exception as exc:
            result.failed += 1
            progress(f'{label}  失败：{exc}')
        else:
            if converted:
                result.succeeded += 1
                progress(f'{label}  成功')
            else:
                result.skipped += 1
                progress(f'{label}  跳过（全部为空帧，保留已有输出）')
    return result
