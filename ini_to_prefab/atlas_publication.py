"""Publish the original game sprite-name index in the atlas transaction."""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import re
import subprocess
import uuid
from pathlib import Path

from .publication import Publication
from .default_paths import ISOLATED_RESOURCE_DIRECTORIES


def atlas_mutex_name(path: Path) -> str:
    normalized = str(path.resolve())
    if os.name == 'nt':
        normalized = normalized.replace('/', '\\')
        buffer = ctypes.create_unicode_buffer(normalized)
        api = ctypes.WinDLL('user32', use_last_error=True)
        api.CharLowerBuffW.argtypes = (ctypes.c_wchar_p, ctypes.c_uint)
        api.CharLowerBuffW.restype = ctypes.c_uint
        api.CharLowerBuffW(buffer, len(buffer) - 1)
        normalized = buffer.value
    else:
        normalized = normalized.casefold()
    return 'Local\\PrefabAtlas-' + hashlib.sha256(normalized.encode('utf-8')).hexdigest()


class AtlasMutex:
    """Use the same named Windows mutex as prefab_preview's atlas publisher."""
    def __init__(self, path: Path):
        self.path = path
        self.handle = None

    def __enter__(self):
        if os.name != 'nt':
            return self
        from ctypes import wintypes
        api = ctypes.WinDLL('kernel32', use_last_error=True)
        api.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        api.CreateMutexW.restype = wintypes.HANDLE
        api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        api.WaitForSingleObject.restype = wintypes.DWORD
        api.ReleaseMutex.argtypes = (wintypes.HANDLE,)
        api.ReleaseMutex.restype = wintypes.BOOL
        api.CloseHandle.argtypes = (wintypes.HANDLE,)
        api.CloseHandle.restype = wintypes.BOOL
        handle = api.CreateMutexW(None, False, atlas_mutex_name(self.path))
        if not handle:
            raise OSError(ctypes.get_last_error(), f'Cannot create atlas lock: {self.path}')
        status = api.WaitForSingleObject(handle, 0)
        if status not in (0, 0x80):
            api.CloseHandle(handle)
            raise RuntimeError(f'Another tool is processing: {self.path}')
        self.api, self.handle = api, handle
        return self

    def __exit__(self, *_):
        if self.handle is not None:
            try:
                self.api.ReleaseMutex(self.handle)
            finally:
                self.api.CloseHandle(self.handle)
                self.handle = None


def _table(text: str, name: str) -> str:
    matches = list(re.finditer(r'^\s*' + re.escape(name) + r'\s*=\s*\{', text, re.M))
    if len(matches) != 1:
        raise ValueError(f'Invalid game index table: {name}')
    start = matches[0].end()
    quoted = escaped = False
    for position in range(start, len(text)):
        char = text[position]
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char == '}':
            return text[start:position]
        elif char == '{':
            break
    raise ValueError(f'Invalid game index table: {name}')


def validate_game_index(path: Path, atlases: dict[Path, Path], game_root: Path):
    text = path.read_text(encoding='utf-8-sig')
    string = r'"(?:\\.|[^"\\])*"'
    patterns = (
        re.compile(r'\[(\d+)\]\s*=\s*(' + string + r')\s*,?'),
        re.compile(r'\[(' + string + r')\]\s*=\s*(\d+)\s*,?'),
    )
    tables = []
    for name, pattern in zip(('tbFileList', 'tbSpriteNameToFileMap'), patterns):
        body = _table(text, name)
        if pattern.sub('', body).strip(' \t\r\n,'):
            raise ValueError(f'Invalid game index table content: {name}')
        values = {}
        for match in pattern.finditer(body):
            a, b = match.groups()
            key, value = (int(a), json.loads(b)) if name == 'tbFileList' else (json.loads(a), int(b))
            if key in values or (name == 'tbFileList' and key <= 0):
                raise ValueError(f'Duplicate or invalid game index key: {key}')
            values[key] = value
        tables.append(values)
    files, sprites = tables
    if any(index not in files for index in sprites.values()):
        raise ValueError('Game index contains an unknown file index')
    for base, staged_json in atlases.items():
        frames = json.loads(staged_json.read_text(encoding='utf-8-sig'))
        if not isinstance(frames, list) or not frames:
            raise ValueError(f'Atlas JSON must contain frames: {staged_json}')
        expected = base.relative_to(game_root).as_posix()
        names = set()
        for frame in frames:
            if isinstance(frame, dict) and frame.get('name') == 'animates' and isinstance(frame.get('animates'), dict):
                continue
            name = frame.get('name') if isinstance(frame, dict) else None
            if not isinstance(name, str) or not name or name in names:
                raise ValueError(f'Invalid or duplicate atlas frame name: {staged_json}')
            names.add(name)
            if name not in sprites or sprites[name] not in files:
                raise ValueError(f'Game index has no atlas frame: {name}')
            mapped = files[sprites[name]].replace('\\', '/')
            if mapped not in (expected + '.json', expected + '.plist'):
                raise ValueError(f'Game index frame path differs: {name} -> {mapped}')


class AtlasPublication:
    def __init__(self, client: Path, project: Path, work: Path, publication: Publication, *,
                 game_atlas_root: Path | None = None):
        self.client, self.project, self.work = client.resolve(), project.resolve(), work.resolve()
        self.publication = publication
        self.game_atlas_root = (game_atlas_root or self.client / 'mui/UIAtlas2').resolve()
        self.game_root = self.game_atlas_root.parent if game_atlas_root else (self.client / 'mui').resolve()
        self.tool_directory = self.project / 'Tools/SpriteNameToFile'
        self.executable = self.tool_directory / 'SpriteNameToFile.exe'
        self.config = self.tool_directory / 'SpriteNameToFile.ini'
        for path in (self.executable, self.config):
            if not path.is_file():
                raise FileNotFoundError(f'Game index tool is missing: {path}')
            publication.watch(path)
        lines = self.config.read_text(encoding='utf-8-sig').splitlines()
        lines = [line.strip('\t') for line in lines]
        if len(lines) < 2 or not lines[0]:
            raise ValueError(f'Game index config has no output or scan directories: {self.config}')
        self.scan_directories = [(self.tool_directory / line).resolve() if line else None for line in lines[1:]]
        if not any(self.scan_directories):
            raise ValueError(f'Game index config has no scan directories: {self.config}')
        self.index_output = (self.tool_directory / lines[0] / 'UISpriteNameToFileTab.lua').resolve()
        if not self.index_output.is_relative_to(self.game_root):
            raise ValueError(f'Game index output must be inside {self.game_root}: {self.index_output}')
        if self.index_output.exists() and not self.index_output.is_file():
            raise ValueError(f'Game index output is not a file: {self.index_output}')
        self.atlases: dict[Path, Path] = {}
        self._registered = False
        # The index lock must precede the atlas locks for cross-tool consistency.
        publication.add_lock(self.index_output)

    def register_atlas(self, base: Path, json_stage: Path):
        base, json_stage = base.resolve(), json_stage.resolve()
        inside_resource = (self.game_atlas_root.name.casefold() == 'uiatlas'
                           and any(base != root and base.is_relative_to(root)
                                   for name in ISOLATED_RESOURCE_DIRECTORIES
                                   for root in [self.game_root / 'Resource' / name]))
        if base == self.game_atlas_root or not (base.is_relative_to(self.game_atlas_root) or inside_resource):
            raise ValueError(f'Atlas output must be inside {self.game_atlas_root}: {base}')
        if not any(directory is not None and base.is_relative_to(directory) for directory in self.scan_directories):
            raise ValueError(f'Atlas output is not scanned by the game index config: {base}')
        if base in self.atlases and self.atlases[base] != json_stage:
            raise ValueError(f'Conflicting atlas index registration: {base}')
        self.atlases[base] = json_stage
        self.publication.watch(json_stage)

    def stage_index(self):
        if self._registered or not self.atlases:
            return
        self.publication.add_generated(self.index_output, self._produce_index)
        self._registered = True

    def _produce_index(self) -> Path:
        stage = self.work / 'game-index' / uuid.uuid4().hex
        output = stage / 'output'
        output.mkdir(parents=True)
        # Preserve every configured scan root and its order. Only the first line
        # changes destination; the installed configuration is never edited.
        lines = [output.as_posix()] + [p.as_posix() if p is not None else '' for p in self.scan_directories]
        (stage / 'SpriteNameToFile.ini').write_text('\n'.join(lines) + '\n', encoding='utf-8', newline='')
        kwargs = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
        process = subprocess.run([str(self.executable)], cwd=stage, capture_output=True, timeout=120, **kwargs)
        if process.returncode:
            details = (process.stdout + process.stderr).decode('utf-8', errors='replace')
            raise RuntimeError(f'Game index generation failed ({process.returncode}): {details}')
        generated = output / 'UISpriteNameToFileTab.lua'
        if not generated.is_file():
            raise FileNotFoundError(f'Game index generator produced no Lua: {generated}')
        # The packaged HD generator can emit absolute paths even though the
        # installed Lua index uses paths relative to the game resource root.
        text = generated.read_bytes().decode('utf-8')
        prefix = re.escape(self.game_root.as_posix().rstrip('/') + '/')
        flags = re.M | (re.I if os.name == 'nt' else 0)
        relative, replacements = re.subn(r'(^[ \t]*\[\d+\][ \t]*=[ \t]*")' + prefix,
                                         r'\1', text, flags=flags)
        if replacements:
            generated.write_bytes(relative.encode('utf-8'))
        validate_game_index(generated, self.atlases, self.game_root)
        return generated
