"""Publish a validated package with conflict checks and reversible file replacement."""
from __future__ import annotations

import os
import shutil
import time
import uuid
from contextlib import ExitStack
from pathlib import Path
from typing import Callable

from .toolkit import read_json, sha256, write_json
from .workspace import filesystem_path


def digest(path: Path):
    path = filesystem_path(path)
    if path.exists() and not path.is_file():
        raise ValueError(f'Expected a file: {path}')
    return sha256(path) if path.is_file() else None


def filename_on_disk(path: Path) -> str:
    return filesystem_path(path).resolve().name


class Publication:
    def __init__(self, work: Path, journal_root: Path, destinations: list[Path]):
        self.work = work
        self.static_progress = None
        self.journal_root = journal_root
        self.destinations = [p.resolve() for p in destinations]
        self.expected = {}
        self.files = {}
        self.removals: dict[Path, None] = {}
        self.previous_filenames: dict[Path, str] = {}
        self.generated: dict[Path, Callable[[], Path]] = {}
        self.locks: dict[Path, None] = {}
        self.journal = work / 'publication.json'
        self.index = journal_root / (work.name + '.json')
        journal_root.mkdir(parents=True, exist_ok=True)
        self._check_recovery(self.destinations)

    def _check_recovery(self, destinations):
        for path in self.journal_root.glob('*.json'):
            previous = read_json(path)
            if previous.get('status') not in {'publishing', 'rollback_failed'}:
                continue
            for old in map(Path, previous.get('destinations', [])):
                if any(old == new or old.is_relative_to(new) or new.is_relative_to(old) for new in destinations):
                    raise RuntimeError(f'Interrupted publication requires recovery: {previous["journal"]}')

    def watch(self, path: Path):
        target = path.resolve()
        if target not in self.expected:
            self.expected[target] = digest(target)
        return self.expected[target]

    def add(self, source: Path, target: Path, *, preserve_filename: bool = False):
        resolved = target.resolve()
        if preserve_filename:
            previous = filename_on_disk(target)
            target = resolved.with_name(target.name)
            if target.with_name(previous) != target:
                raise ValueError(f'Output filename is an alias of another file: {target}')
            if previous != target.name:
                self.previous_filenames[target] = previous
        else:
            target = resolved
        if target in self.generated or target in self.removals:
            raise ValueError(f'Conflicting outputs: {target}')
        self.watch(target)
        if target in self.files and sha256(self.files[target]) != sha256(source):
            raise ValueError(f'Conflicting outputs: {target}')
        self.add_destination(target)
        self.files[target] = source

    def remove(self, target: Path):
        """Remove an obsolete resource in the same rollback journal as its replacement."""
        target = target.resolve()
        if target in self.files or target in self.generated:
            raise ValueError(f'Conflicting outputs: {target}')
        self.watch(target)
        self.add_destination(target)
        self.add_lock(target)
        self.removals[target] = None

    def add_destination(self, target: Path):
        target = target.resolve()
        if not any(target == root or target.is_relative_to(root) for root in self.destinations):
            self._check_recovery([target])
            self.destinations.append(target)

    def add_generated(self, target: Path, producer: Callable[[], Path]):
        """Generate a staged file after resources are published, before any prefab."""
        target = target.resolve()
        if target in self.files or target in self.generated or target in self.removals:
            raise ValueError(f'Conflicting outputs: {target}')
        # Generated outputs such as the shared game index can sit outside the
        # caller's atlas/prefab roots and must participate in crash recovery too.
        self.add_destination(target)
        self.watch(target)
        self.generated[target] = producer

    def add_lock(self, path: Path):
        self.locks.setdefault(path.resolve(), None)

    def _record(self, status, entries):
        value = {'status': status, 'journal': str(self.journal),
                 'destinations': [str(p) for p in self.destinations], 'files': entries}
        for path, record in ((self.journal, value), (self.index, {k: v for k, v in value.items() if k != 'files'})):
            # Recovery must see a complete revision even if killed while recording a replacement.
            pending = path.with_suffix('.pending')
            write_json(pending, record)
            # Windows readers can briefly deny replacement of a journal on a shared drive.
            # Keep the complete pending revision until the atomic rename succeeds.
            for attempt in range(6):
                try:
                    os.replace(pending, path)
                    break
                except PermissionError as exc:
                    if getattr(exc, 'winerror', None) not in {5, 32, 33} or attempt == 5:
                        raise
                    time.sleep(0.025 * 2 ** attempt)

    @staticmethod
    def _replace(source: Path, target: Path):
        # A same-directory sidecar makes each replacement atomic, including across drives.
        # It is owned by this operation and is removed even when replacement fails.
        pending = filesystem_path(target.with_name('.ini-publish-' + uuid.uuid4().hex))
        source, target = filesystem_path(source), filesystem_path(target)
        try:
            with pending.open('xb') as output, source.open('rb') as input_file:
                shutil.copyfileobj(input_file, output)
                output.flush()
                os.fsync(output.fileno())
            shutil.copystat(source, pending)
            os.replace(pending, target)
        finally:
            if pending.exists():
                pending.unlink()

    def commit(self, validate):
        from .atlas_publication import AtlasMutex
        with ExitStack() as stack:
            # Keep registration order: the shared game index must be locked before
            # atlas files, matching prefab_preview's index-first lock ordering.
            for target in self.locks:
                stack.enter_context(AtlasMutex(target))
            return self._locked_commit(validate)

    def _locked_commit(self, validate):
        # Serialize commits across GUI/CLI instances; a killed publisher leaves evidence.
        lock = self.journal_root / 'publication.lock'
        try:
            stream = lock.open('x', encoding='utf-8')
        except FileExistsError:
            raise RuntimeError(f'Another or interrupted publication owns: {lock}')
        try:
            with stream:
                stream.write(str(self.journal))
                stream.flush()
                os.fsync(stream.fileno())
            return self._commit(validate)
        finally:
            lock.unlink()

    def _commit(self, validate):
        for target, expected in self.expected.items():
            if digest(target) != expected:
                raise RuntimeError(f'Target changed during conversion: {target}')
        entries = []
        def order(item):
            target = item[0]
            if target.suffix == '.meta':
                return (0, str(target))
            if target.suffix in {'.prefab', '.fire'}:
                return (2, str(target))
            return (1, str(target))
        # Creator may import as soon as a payload appears. All identities must already
        # exist, and the prefab is exposed only after its resource payloads are in place.
        regular = sorted(self.files.items(), key=order)
        resources = [item for item in regular if order(item)[0] < 2]
        prefabs = [item for item in regular if order(item)[0] == 2]
        planned = [(target, None) for target in self.removals] + resources + [(target, None) for target in self.generated] + prefabs
        for i, (target, source) in enumerate(planned):
            after = sha256(filesystem_path(source)) if source is not None else None
            before = self.expected[target]
            previous = self.previous_filenames.get(target)
            entries.append({'target': str(target), 'source': str(source) if source is not None else None, 'before': before,
                            'after': after, 'changed': source is None or before != after or previous is not None,
                            'written': False,
                            'backup': str(self.work / 'backups' / str(i)) if before else None})
            if target in self.removals:
                entries[-1].update(operation='delete', changed=before is not None)
            if previous is not None:
                entries[-1]['previousFilename'] = previous
        for entry in entries:
            if entry['changed'] and entry['backup']:
                backup = Path(entry['backup'])
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(filesystem_path(Path(entry['target'])), backup)
                if sha256(backup) != entry['before']:
                    raise RuntimeError(f'Target changed while backing up: {entry["target"]}')
        self._record('publishing', entries)
        written = []
        def check_watched():
            published = {Path(entry['target']): entry['after'] for entry in written if entry['written']}
            for target, expected in self.expected.items():
                if digest(target) != published.get(target, expected):
                    raise RuntimeError(f'Target changed during publication: {target}')
            for target in self.previous_filenames.keys() & published.keys():
                if filename_on_disk(target) != target.name:
                    raise RuntimeError(f'Failed to publish the requested filename: {target}')

        try:
            for entry in entries:
                target = Path(entry['target'])
                removing = entry.get('operation') == 'delete'
                if entry['source'] is None and not removing:
                    check_watched()
                    source = Path(self.generated[target]()).resolve()
                    if not source.is_file() or source == target:
                        raise ValueError(f'Generated output must be a staged file: {source}')
                    entry.update(source=str(source), after=sha256(source))
                    entry['changed'] = entry['before'] != entry['after']
                    # Producer execution may take time; reject changes to inputs or
                    # published resources before exposing the generated index.
                    check_watched()
                    self._record('publishing', entries)
                if not entry['changed']:
                    continue
                if digest(target) != entry['before']:
                    raise RuntimeError(f'Target changed before replacement: {target}')
                previous = entry.get('previousFilename')
                if previous is not None and filename_on_disk(target) != previous:
                    raise RuntimeError(f'Target filename changed before replacement: {target}')
                if not removing and sha256(filesystem_path(Path(entry['source']))) != entry['after']:
                    raise RuntimeError(f'Staged source changed before replacement: {entry["source"]}')
                filesystem_path(target.parent).mkdir(parents=True, exist_ok=True)
                written.append(entry)
                if removing:
                    filesystem_path(target).unlink()
                else:
                    self._replace(Path(entry['source']), target)
                entry['written'] = True
                # A static batch already journaled every before/after hash. Recovery
                # checks disk hashes, so avoid rewriting the entire journal per file.
                if self.static_progress and not self.generated:
                    self.static_progress(len(written), len(entries))
                else:
                    self._record('publishing', entries)
            check_watched()
            validate()
            check_watched()
            self._record('committed', entries)
        except BaseException:
            failures = []
            for entry in reversed(written):
                target = Path(entry['target'])
                try:
                    previous = entry.get('previousFilename')
                    current = digest(target)
                    current_name = filename_on_disk(target) if previous is not None else None
                    if current == entry['before'] and current_name == previous:
                        continue
                    if current != entry['after'] or current_name not in {previous, target.name}:
                        raise RuntimeError('target changed after publication; manual recovery required')
                    if entry['backup']:
                        self._replace(Path(entry['backup']), target.with_name(previous) if previous else target)
                    else:
                        filesystem_path(target).unlink()
                except Exception as exc:
                    failures.append(str(target) + ': ' + str(exc))
            self._record('rollback_failed' if failures else 'rolled_back', entries)
            if failures:
                raise RuntimeError('Rollback incomplete: ' + '; '.join(failures))
            raise
        return [{k: v for k, v in e.items() if k in {'target', 'before', 'after', 'changed'}} for e in entries]


def recover_publication(work: Path, targets: list[Path], slice_directory: Path | None = None) -> int:
    """Undo replacements left by an interrupted process before starting another build."""
    from .atlas_publication import AtlasMutex
    journal = work / 'publication.json'
    if not journal.is_file():
        return 0
    state = read_json(journal)
    if state['status'] not in {'publishing', 'rollback_failed'}:
        return 0
    files = [(Path(entry['target']), entry) for entry in state['files']]
    restored = 0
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
            restored += 1
    return restored
