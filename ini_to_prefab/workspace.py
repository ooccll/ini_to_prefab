"""Task-local scratch storage and ASCII access for native Windows tools."""
from __future__ import annotations

import ctypes
import ntpath
import os
import re
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path, PureWindowsPath

from .toolkit import PROJECT_ROOT


def valid_windows_filename(name: str) -> bool:
    if not name or name.endswith((' ', '.')) or re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return False
    if hasattr(ntpath, 'isreserved'):
        return not ntpath.isreserved(name)
    return not PureWindowsPath(name).is_reserved()


def filesystem_path(path: Path, *, descendants=False) -> Path:
    """Use Windows extended paths for long file names or a whole directory walk."""
    if os.name != 'nt':
        return path
    absolute = os.path.abspath(path)
    if absolute.startswith(('\\\\?\\', '\\\\.\\')):
        return Path(absolute)
    # Directory creation also needs room for an 8.3 name below MAX_PATH.
    if not descendants and len(absolute.encode('utf-16-le', errors='surrogatepass')) // 2 < 248:
        return path
    if absolute.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + absolute[2:])
    return Path('\\\\?\\' + absolute)


def scratch_directory(parent: Path | None = None, prefix='work_') -> Path:
    parent = Path(parent) if parent else PROJECT_ROOT / 'temp'
    parent.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix=prefix, dir=parent))


def safe_remove_task(path: Path, root: Path) -> None:
    """Only delete a real child of the owned root, never traverse reparse points."""
    path = filesystem_path(Path(path).absolute(), descendants=True)
    root = filesystem_path(Path(root), descendants=True).resolve()
    resolved = path.resolve()
    if path.is_symlink() or path.is_junction() or resolved == root or not resolved.is_relative_to(root):
        raise ValueError(f'unsafe cleanup target: {path}')
    # Refuse rather than rely on platform-dependent junction traversal semantics.
    for folder, dirs, files in os.walk(path, followlinks=False):
        for name in dirs + files:
            item = Path(folder) / name
            if item.is_symlink() or item.is_junction():
                raise ValueError(f'cleanup contains a link: {item}')
    shutil.rmtree(path)


@contextmanager
def ascii_path(root: Path, *, force: bool = False):
    root = Path(root).absolute()
    if str(root).isascii() and not force:
        yield root
        return
    if os.name != 'nt':
        raise RuntimeError('Native tools require an ASCII path; drive mapping is only available on Windows')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    define = kernel.DefineDosDeviceW
    define.argtypes = [ctypes.c_uint, ctypes.c_wchar_p, ctypes.c_wchar_p]
    define.restype = ctypes.c_int
    query = kernel.QueryDosDeviceW
    query.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint]
    query.restype = ctypes.c_uint
    target = '\\??\\' + str(root)
    # RAW_TARGET_PATH | NO_BROADCAST_SYSTEM. Remove with EXACT_MATCH on exit.
    drive = None
    reservation = None
    reservations = PROJECT_ROOT / 'state/drive-reservations'
    reservations.mkdir(parents=True, exist_ok=True)
    for letter in reversed('DEFGHIJKLMNOPQRSTUVWXYZ'):
        candidate = letter + ':'
        claim = reservations / (letter + '.lock')
        try:
            claim_stream = claim.open('x', encoding='utf-8')
        except FileExistsError:
            continue
        with claim_stream:
            claim_stream.write(str(root))
        buffer = ctypes.create_unicode_buffer(32768)
        if query(candidate, buffer, len(buffer)) or Path(candidate + '/').exists():
            claim.unlink()
            continue
        if define(0x1 | 0x8, candidate, target):
            drive, reservation = candidate, claim
            break
        claim.unlink()
    if drive is None:
        raise OSError('Cannot create temporary ASCII drive mapping')
    try:
        mapped = Path(drive + '/')
        if not mapped.is_dir():
            raise OSError(f'ASCII drive mapping is unavailable: {drive}')
        yield mapped
    finally:
        if not define(0x1 | 0x2 | 0x4 | 0x8, drive, target):
            raise OSError(f'Cannot remove owned ASCII drive mapping: {drive}')
        reservation.unlink()
