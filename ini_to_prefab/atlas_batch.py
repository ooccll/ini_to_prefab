"""Convert UITex atlases and standalone images, publishing each Creator resource as a unit."""
from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import tempfile
from typing import Callable

from . import single_image
from .atlas import SUFFIXES, asset_file, check_texture_links
from .atlas_publication import AtlasMutex
from .batch_atlas_asset import build_atlas
from .batch_atlas_packing import companion_texture
from .batch_single_image import build_image
from .default_paths import DEFAULT_ATLAS_ROOT, texture_root_for_atlas
from .publication import Publication, digest, filename_on_disk
from .icon_single_image import (is_icon_uitex, is_single_icon, installed_icon_base,
                                OBSOLETE_SUFFIXES, remove_icon_companions)
from .toolkit import read_json
from .workspace import filesystem_path, safe_remove_task


IMAGE_SOURCE_DIRECTORIES = frozenset({'icon', 'active', 'adventure', 'chapterstga', 'item_pic'})
ICON_OUTPUT_SUFFIXES = (*SUFFIXES, '.ktx', '.ktx.meta')


@dataclass
class BatchResult:
    succeeded: int = 0
    skipped: int = 0
    failed: int = 0


def _atlas_directory(destination: Path) -> Path | None:
    return next((p for p in (*reversed(destination.parents), destination)
                 if p.name.casefold() in {'uiatlas', 'uiatlas2'}), None)


def texture_destination_for(atlas_destination: Path) -> Path:
    atlas = Path(atlas_destination).expanduser().absolute()
    directory = _atlas_directory(atlas)
    if directory is None:
        return atlas / 'Texture'
    relative = atlas.relative_to(directory.parent)
    return directory.parent / texture_root_for_atlas(relative)


def slice_destination_for(atlas_destination: Path) -> Path:
    atlas = Path(atlas_destination).expanduser().absolute()
    directory = _atlas_directory(atlas)
    if directory is not None:
        parent = directory.parent
        if parent.name.casefold() == 'assets':
            return parent.parent / directory.name / atlas.relative_to(directory)
        if (directory.name.casefold() == 'uiatlas' and parent.name.casefold() == 'ui'
                and parent.parent.name.casefold() == 'jx3native'):
            project = parent.parent.parent / 'Tools/CocosCreator/project_hd'
            return project / 'UIAtlas' / atlas.relative_to(directory)
    return atlas / 'Slices'


def _scan(source: Path, destinations: set[Path]) -> tuple[list[Path], set[Path]]:
    def raise_error(error):
        raise error

    atlases, images = [], []
    for folder, directories, filenames in os.walk(source, onerror=raise_error):
        parent = Path(folder)
        directories[:] = [name for name in directories if not (parent / name).is_junction()
                          and (parent / name).resolve() not in destinations]
        for name in filenames:
            extension = Path(name).suffix.casefold()
            if extension == '.uitex':
                atlases.append(parent / name)
            elif extension in single_image.IMAGE_EXTENSIONS:
                images.append(parent / name)
    companions = {path.with_suffix('.tga') for path in atlases}
    if images:
        for atlas in atlases:
            try:
                companions.add(companion_texture(atlas).resolve())
            except (OSError, ValueError):
                # The atlas job reports a bad header or missing texture with its own path.
                pass
    images = [path for path in images if path.resolve() not in companions]
    return sorted(atlases + images, key=lambda p: p.as_posix().casefold()), companions


def _recover(work: Path, targets: list[Path], slice_directory: Path | None = None) -> None:
    """Undo replacements left by an interrupted process before starting another build."""
    journal = work / 'publication.json'
    if not journal.is_file():
        return
    state = read_json(journal)
    if state['status'] not in {'publishing', 'rollback_failed'}:
        return
    files = [(Path(entry['target']), entry) for entry in state['files']]
    with ExitStack() as locks:
        for target, entry in files:
            is_slice = (target.parent == slice_directory and target.suffix == '.png'
                        and ':' not in target.name)
            file = filesystem_path(target)
            if (target not in targets and not is_slice) or file.is_symlink() or file.resolve() != file:
                raise ValueError(f'恢复记录中的输出路径无效：{target}')
            previous = entry.get('previousFilename')
            if previous is not None and (not is_slice or target.with_name(previous) != target):
                raise ValueError(f'恢复记录中的原文件名无效：{previous}')
            locks.enter_context(AtlasMutex(target))
        for target, entry in reversed(files):
            previous = entry.get('previousFilename')
            current = digest(target)
            current_name = filename_on_disk(target) if previous is not None else None
            if current == entry['before'] and current_name == previous:
                continue
            if current != entry['after'] or current_name not in {previous, target.name}:
                raise RuntimeError(f'中断后文件已被其他程序修改，请检查备份：{work}')
            if entry['before'] is None:
                filesystem_path(target).unlink()
            else:
                backup = Path(entry['backup']).resolve()
                if backup.parent != work / 'backups' or digest(backup) != entry['before']:
                    raise RuntimeError(f'中断记录缺少可恢复的备份：{work}')
                Publication._replace(backup, target.with_name(previous) if previous else target)


def _convert_one(source: Path, root: Path, existing: Path, progress: Callable[[str], None], *,
                 slice_directory: Path | None, protected_pngs: set[Path],
                 icon: bool = False, alternate: Path | None = None) -> bool:
    atlas = slice_directory is not None and not icon
    suffixes = SUFFIXES if atlas else single_image.SUFFIXES
    targets = [asset_file(existing, suffix) for suffix in suffixes]
    work_root = Path(tempfile.gettempdir()).resolve() / 'uitex-atlas-batch'
    atlas_base = alternate if icon and alternate is not None else existing
    key = hashlib.sha256(os.path.normcase(str(atlas_base)).encode('utf-8')).hexdigest()
    work = work_root / key
    with AtlasMutex(atlas_base):
        if work.exists():
            recovery = [asset_file(existing, suffix) for suffix in (ICON_OUTPUT_SUFFIXES if icon else SUFFIXES)]
            if alternate is not None:
                recovery = [asset_file(base, suffix) for base in (existing, alternate) for suffix in ICON_OUTPUT_SUFFIXES]
            _recover(work, recovery, slice_directory)
            safe_remove_task(work, work_root)
        work.mkdir(parents=True)
        try:
            destinations = [existing.parent]
            if atlas:
                destinations.append(slice_directory)
            if alternate is not None:
                destinations.append(alternate.parent)
            publication = Publication(work, work / 'journal', destinations)
            publication.watch(source)
            if icon != is_single_icon(source):
                raise RuntimeError(f'源 UITex 帧数在转换期间发生变化：{source}')
            watched = targets if alternate is None else [
                asset_file(base, suffix) for base in (existing, alternate) for suffix in ICON_OUTPUT_SUFFIXES]
            for path in watched:
                publication.watch(path)
                publication.add_lock(path)
            previous = existing
            if alternate is not None:
                installed = installed_icon_base(existing, alternate, present=lambda path: publication.watch(path) is not None)
                if installed == alternate:
                    (check_texture_links if icon else single_image.validate)(alternate)
                    previous = alternate
            if atlas:
                baseline = {os.path.normcase(cut.name): digest(cut)
                            for cut in filesystem_path(slice_directory, descendants=True).glob('*.png')
                            if cut.is_file() and not cut.is_symlink()}
                bundle = build_atlas(source, root, work, previous, warn=progress)
                if bundle is None:
                    return False
                staged, cuts = bundle
                for cut in cuts:
                    target = slice_directory / cut.name
                    file = filesystem_path(target)
                    if file.is_symlink() or file.resolve() != file:
                        raise ValueError(f'散图文件指向链接：{target}')
                    if target in protected_pngs:
                        raise ValueError(f'散图会覆盖源图片或其他转换产物：{target}')
                    if publication.watch(target) != baseline.get(os.path.normcase(cut.name)):
                        raise RuntimeError(f'散图在转换期间发生变化：{target}')
                    publication.add_lock(target)
                    publication.add(cut, target, preserve_filename=True)
            else:
                for suffix in (OBSOLETE_SUFFIXES if icon else ('.plist', '.plist.meta')):
                    old = publication.watch(asset_file(existing, suffix))
                    if old is not None and (not icon or alternate is not None):
                        raise ValueError(f'已有同名图集，无法写入单图：{existing}')
                if source.suffix.casefold() == '.tga':
                    publication.watch(source.with_suffix('.cfg'))
                staged = build_image(source, work, previous, warn=progress, publication=publication)
                if staged is None:
                    return False
                if icon and alternate is None:
                    remove_icon_companions(publication, existing)
            if previous != existing:
                for suffix in ICON_OUTPUT_SUFFIXES:
                    target = asset_file(previous, suffix)
                    if publication.watch(target) is not None:
                        publication.remove(target)
            for path, suffix in zip(targets, suffixes):
                publication.add(asset_file(staged, suffix), path)
            validate = check_texture_links if atlas else single_image.validate
            publication.commit(lambda: validate(existing))
            return True
        finally:
            journal = work / 'publication.json'
            # Leave the journal and backups available if rollback itself could not finish.
            if not journal.is_file() or read_json(journal)['status'] in {'committed', 'rolled_back'}:
                safe_remove_task(work, work_root)


def convert_directory(source: Path, destination: Path = DEFAULT_ATLAS_ROOT, *,
                      progress: Callable[[str], None] = print) -> BatchResult:
    source = Path(source).expanduser().resolve()
    selected = Path(destination).expanduser().absolute()
    destination = selected.resolve()
    texture = texture_destination_for(selected).resolve()
    slices = slice_destination_for(selected).resolve()
    outputs = {destination, texture, slices}
    if not source.is_dir():
        raise ValueError(f'找不到源目录：{source}')
    for directory in outputs:
        if directory.exists() and not directory.is_dir():
            raise ValueError(f'输出路径不是目录：{directory}')
    root = source
    atlas_directory = _atlas_directory(selected)
    hd_layout = atlas_directory is not None and atlas_directory.name.casefold() == 'uiatlas'
    if hd_layout:
        outputs.add(atlas_directory.resolve().with_name('Resource').resolve())
        root = next((p for p in (source, *source.parents)
                     if p.name.casefold() == 'image' and p.parent.name.casefold() == 'ui'), source)
        if root == source:
            known_directory = next((p for p in (source, *source.parents)
                                    if p.name.casefold() in IMAGE_SOURCE_DIRECTORIES), None)
            if known_directory is not None:
                root = known_directory.parent
    inputs, companions = _scan(source, outputs)
    # An in-place atlas from an earlier batch can appear in the source scan as a PNG.
    uitex = {path for path in inputs if path.suffix.casefold() == '.uitex'}
    sheets = {destination / path.relative_to(root).with_suffix('.png') for path in uitex}
    inputs = [path for path in inputs if path not in sheets or not path.with_suffix('.plist').is_file()]
    if not inputs:
        raise ValueError(f'源目录及其子目录中没有 UITex 或支持的独立图片：{source}')

    result = BatchResult()
    by_target: dict[Path, list[Path]] = {}
    planned = []
    for path in inputs:
        relative = path.relative_to(root)
        icon = is_single_icon(path)
        parent = texture if path not in uitex or (hd_layout and icon) else destination
        target = (parent / relative.parent).resolve() / relative.stem
        other_parent = destination if icon else texture
        alternate = ((other_parent / relative.parent).resolve() / relative.stem
                     if hd_layout and destination != texture and is_icon_uitex(path) else None)
        planned.append((path, parent, target, icon, alternate, other_parent))
        by_target.setdefault(target, []).append(path)
        if alternate is not None and alternate != target:
            by_target.setdefault(alternate, []).append(path)
    protected = {p.resolve() for p in inputs} | companions
    protected_pngs = protected | {asset_file(target, '.png').resolve() for target in by_target}
    atlas_count = len(uitex)
    icons = sum(icon for _, _, _, icon, _, _ in planned)
    progress(f'找到 {atlas_count} 个 UITex（其中 {icons} 个 icon/item_pic 转单图）、{len(inputs) - atlas_count} 张独立图片。')
    for index, (path, parent, existing, icon, alternate, other_parent) in enumerate(planned, 1):
        relative = path.relative_to(root)
        label = f'[{index}/{len(inputs)}] {relative}'
        progress(f'{label}  正在转换')
        try:
            paths = [(existing, parent)]
            if alternate is not None:
                paths.append((alternate, other_parent))
            for base, output_root in paths:
                if len(by_target[base]) > 1:
                    names = '、'.join(str(p.relative_to(root)) for p in by_target[base])
                    raise ValueError(f'输出文件名冲突：{names} → {base}.png')
                if not base.is_relative_to(output_root) or (base == alternate and base == existing):
                    raise ValueError(f'输出目录链接指向所选目录之外：{base}')
                suffixes = (ICON_OUTPUT_SUFFIXES if icon or alternate is not None else
                            SUFFIXES if path in uitex else single_image.SUFFIXES)
                if any(asset_file(base, suffix).is_symlink() for suffix in suffixes):
                    raise ValueError(f'输出文件指向符号链接：{base}')
                png = asset_file(base, '.png').resolve()
                if png in protected and png != path:
                    raise ValueError(f'输出会覆盖源图片：{png}')
            slice_directory = slices / relative.with_suffix('') if path in uitex else None
            if slice_directory is not None:
                folder = filesystem_path(slice_directory, descendants=True)
                if folder.resolve() != folder:
                    raise ValueError(f'散图目录指向链接：{slice_directory}')
            converted = _convert_one(path, root, existing, progress, slice_directory=slice_directory,
                                     protected_pngs=protected_pngs, icon=icon, alternate=alternate)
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
