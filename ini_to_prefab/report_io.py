"""Migration reports with shared, lossless compressed layout evidence.

ReportStore is task-local. Registered layouts are immutable for its lifetime;
the conversion pipeline passes the same layout through audit, plan and result.
Ordinary resource JSON and Creator metadata do not use this format.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import tempfile
import zlib
from pathlib import Path

from .toolkit import read_json


FORMAT = 'gzip-json-v1'
LAYOUT_FIELDS = {'ini-migration-audit': 'layout',
                 'ini-migration-plan': 'layoutContract',
                 'ini-migration-result': 'layoutContract'}
JSON_OPTIONS = {'ensure_ascii': False, 'allow_nan': False, 'separators': (',', ':')}


def _digest(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def _check_blob(path: Path, digest: str) -> None:
    if not path.is_file():
        raise ValueError(f'Layout evidence file missing: {path}')
    if _digest(path) != digest:
        raise ValueError(f'Layout evidence SHA-256 mismatch: {path}')


def _is_reference(value: dict) -> bool:
    return 'format' in value or ('path' in value and 'sha256' in value)


def _reference_path(folder: Path, reference: dict) -> tuple[Path, str]:
    if reference.get('format') != FORMAT:
        raise ValueError(f'Unsupported layout evidence format: {reference.get("format")!r}')
    digest = reference.get('sha256')
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise ValueError('Invalid layout evidence SHA-256')
    name = reference.get('path')
    if name != f'layout-{digest}.json.gz':
        raise ValueError('Layout evidence path must be a relative content-addressed filename')
    return folder / name, digest


def _write_layout(path: Path, layout: dict) -> None:
    """Use the fast JSON encoder per snapshot, never build a whole-layout string."""
    with path.open('wb') as raw:
        with gzip.GzipFile(fileobj=raw, mode='wb', filename='', mtime=0, compresslevel=1) as stream:
            stream.write(b'{')
            for index, (key, value) in enumerate(layout.items()):
                if index:
                    stream.write(b',')
                stream.write(json.dumps(key, **JSON_OPTIONS).encode('utf-8') + b':')
                if key == 'snapshots' and isinstance(value, list):
                    stream.write(b'[')
                    for number, snapshot in enumerate(value):
                        if number:
                            stream.write(b',')
                        stream.write(json.dumps(snapshot, **JSON_OPTIONS).encode('utf-8'))
                    stream.write(b']')
                else:
                    stream.write(json.dumps(value, **JSON_OPTIONS).encode('utf-8'))
            stream.write(b'}\n')


def _temporary(folder: Path, prefix: str) -> Path:
    descriptor, name = tempfile.mkstemp(prefix=prefix, suffix='.tmp', dir=folder)
    os.close(descriptor)
    return Path(name)


class ReportStore:
    """Reuse one archive per immutable layout, including across CLI output folders."""

    def __init__(self):
        # Keep strong references so object IDs cannot be reused during this task.
        self._layouts: dict[int, tuple[dict, Path, str]] = {}
        self._loaded: dict[tuple[Path, str], dict] = {}

    def reference(self, folder: Path, layout: dict) -> dict:
        cached = self._layouts.get(id(layout))
        if cached is None:
            temporary = _temporary(folder, '.layout-')
            try:
                _write_layout(temporary, layout)
                digest = _digest(temporary)
                blob = folder / f'layout-{digest}.json.gz'
                if blob.exists():
                    _check_blob(blob, digest)
                else:
                    os.replace(temporary, blob)
            finally:
                temporary.unlink(missing_ok=True)
            cached = (layout, blob, digest)
            self._layouts[id(layout)] = cached
        _, source, digest = cached
        _check_blob(source, digest)
        local = folder / source.name
        if local != source:
            if local.exists():
                _check_blob(local, digest)
            else:
                temporary = _temporary(folder, '.layout-')
                try:
                    shutil.copyfile(source, temporary)
                    _check_blob(temporary, digest)
                    os.replace(temporary, local)
                finally:
                    temporary.unlink(missing_ok=True)
            self._layouts[id(layout)] = (layout, local, digest)
        return {'format': FORMAT, 'path': local.name, 'sha256': digest}

    def load(self, folder: Path, reference: dict) -> dict:
        blob, digest = _reference_path(folder, reference)
        _check_blob(blob, digest)
        key = (blob, digest)
        layout = self._loaded.get(key)
        if layout is None:
            try:
                with gzip.open(blob, 'rt', encoding='utf-8') as stream:
                    layout = json.load(stream)
            except (OSError, EOFError, ValueError, UnicodeError, zlib.error) as exc:
                raise ValueError(f'Invalid compressed layout evidence: {blob}: {exc}') from exc
            if not isinstance(layout, dict) or _is_reference(layout):
                raise ValueError(f'Invalid layout evidence object: {blob}')
            self._loaded[key] = layout
        self._layouts[id(layout)] = (layout, blob, digest)
        return layout


def read_report(path: Path, *, store: ReportStore | None = None) -> dict:
    """Read new references or legacy inline reports into the original dict shape."""
    path = Path(path).resolve()
    result = read_json(path)
    if not isinstance(result, dict):
        raise ValueError(f'Migration report must be an object: {path}')
    field = LAYOUT_FIELDS.get(result.get('kind'))
    layout = result.get(field) if field else None
    if isinstance(layout, dict) and _is_reference(layout):
        result[field] = (store or ReportStore()).load(path.parent, layout)
    return result


def write_report(path: Path, data: dict, *, store: ReportStore | None = None) -> None:
    """Commit the small index only after its complete shared archive is available."""
    path = Path(path).resolve()
    if path.suffix.lower() != '.json':
        raise ValueError('Migration report output must use .json')
    path.parent.mkdir(parents=True, exist_ok=True)
    result = dict(data)
    field = LAYOUT_FIELDS.get(result.get('kind'))
    layout = result.get(field) if field else None
    if layout is not None:
        if not isinstance(layout, dict) or _is_reference(layout):
            raise ValueError('write_report requires a hydrated layout dictionary')
        result[field] = (store or ReportStore()).reference(path.parent, layout)
    temporary = _temporary(path.parent, f'.{path.name}.')
    try:
        text = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
        temporary.write_text(text, encoding='utf-8', newline='')
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
