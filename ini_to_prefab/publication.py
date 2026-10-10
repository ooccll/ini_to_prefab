"""Publish a validated package with conflict checks and reversible file replacement."""
from __future__ import annotations

import os
import shutil
import uuid
from pathlib import Path

from .toolkit import read_json, sha256, write_json


def digest(path: Path):
    if path.exists() and not path.is_file():
        raise ValueError(f'Expected a file: {path}')
    return sha256(path) if path.is_file() else None


class Publication:
    def __init__(self, work: Path, journal_root: Path, destinations: list[Path]):
        self.work = work
        self.journal_root = journal_root
        self.destinations = [p.resolve() for p in destinations]
        self.expected = {}
        self.files = {}
        self.journal = work / 'publication.json'
        self.index = journal_root / (work.name + '.json')
        journal_root.mkdir(parents=True, exist_ok=True)
        for path in journal_root.glob('*.json'):
            previous = read_json(path)
            if previous.get('status') not in {'publishing', 'rollback_failed'}:
                continue
            for old in map(Path, previous.get('destinations', [])):
                if any(old == new or old.is_relative_to(new) or new.is_relative_to(old) for new in self.destinations):
                    raise RuntimeError(f'Interrupted publication requires recovery: {previous["journal"]}')

    def watch(self, path: Path):
        target = path.resolve()
        if target not in self.expected:
            self.expected[target] = digest(target)
        return self.expected[target]

    def add(self, source: Path, target: Path):
        target = target.resolve()
        self.watch(target)
        if target in self.files and sha256(self.files[target]) != sha256(source):
            raise ValueError(f'Conflicting outputs: {target}')
        self.files[target] = source

    def _record(self, status, entries):
        value = {'status': status, 'journal': str(self.journal),
                 'destinations': [str(p) for p in self.destinations], 'files': entries}
        write_json(self.journal, value)
        write_json(self.index, {k: v for k, v in value.items() if k != 'files'})

    @staticmethod
    def _replace(source: Path, target: Path):
        # A same-directory sidecar makes each replacement atomic, including across drives.
        # It is owned by this operation and is removed even when replacement fails.
        pending = target.with_name('.' + target.name + '.ini-publish-' + uuid.uuid4().hex)
        try:
            with pending.open('xb') as output, source.open('rb') as input_file:
                shutil.copyfileobj(input_file, output)
                output.flush()
                os.fsync(output.fileno())
            os.replace(pending, target)
        finally:
            if pending.exists():
                pending.unlink()

    def commit(self, validate):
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
        for i, (target, source) in enumerate(sorted(self.files.items(), key=order)):

            after = sha256(source)
            before = self.expected[target]
            entries.append({'target': str(target), 'source': str(source), 'before': before,
                            'after': after, 'changed': before != after, 'written': False,
                            'backup': str(self.work / 'backups' / str(i)) if before else None})
        for entry in entries:
            if entry['changed'] and entry['backup']:
                backup = Path(entry['backup'])
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(entry['target'], backup)
                if sha256(backup) != entry['before']:
                    raise RuntimeError(f'Target changed while backing up: {entry["target"]}')
        self._record('publishing', entries)
        written = []
        try:
            for entry in entries:
                if not entry['changed']:
                    continue
                target = Path(entry['target'])
                if digest(target) != entry['before']:
                    raise RuntimeError(f'Target changed before replacement: {target}')
                target.parent.mkdir(parents=True, exist_ok=True)
                written.append(entry)
                self._replace(Path(entry['source']), target)
                entry['written'] = True
                self._record('publishing', entries)
            validate()
            self._record('committed', entries)
        except BaseException:
            failures = []
            for entry in reversed(written):
                target = Path(entry['target'])
                try:
                    current = digest(target)
                    if current == entry['before']:
                        continue
                    if current != entry['after']:
                        raise RuntimeError('target changed after publication; manual recovery required')
                    if entry['backup']:
                        self._replace(Path(entry['backup']), target)
                    else:
                        target.unlink()
                except Exception as exc:
                    failures.append(str(target) + ': ' + str(exc))
            self._record('rollback_failed' if failures else 'rolled_back', entries)
            if failures:
                raise RuntimeError('Rollback incomplete: ' + '; '.join(failures))
            raise
        return [{k: v for k, v in e.items() if k in {'target', 'before', 'after', 'changed'}} for e in entries]
