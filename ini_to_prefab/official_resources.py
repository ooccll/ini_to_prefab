"""Run the installed converters, without duplicating their pixel conversion rules."""
from __future__ import annotations

import importlib.metadata
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys

from .atlas import asset_file, frame_catalog, png_size, validate_ktx
from .toolkit import sha256
from .workspace import scratch_directory, ascii_path, filesystem_path


def script_path(client: Path, name: str) -> Path:
    script = client.parent / 'tools/CocosCreator/project/Tools/TexUnpacker/TexUnpackerCode' / (name + '.py')
    if not script.is_file():
        raise FileNotFoundError(f'正式资源转换工具不存在: {script}')
    return script


def tool_fingerprint(client: Path, atlas: bool) -> dict:
    script = script_path(client, 'UITexToAtlas' if atlas else 'TGAToPNG')
    dependencies = [script]
    packages = ['Pillow']
    if atlas:
        dependencies += sorted((script.parent / 'lib').glob('*.py'))
        root = script.parents[2]
        dependencies += [root / 'TexturePacker/bin/TexturePacker.exe', root / 'Astcenc/astcenc-avx2.exe']
        packages += ['click', 'psutil', 'pypinyin']
    try:
        versions = {name: importlib.metadata.version(name) for name in packages}
    except importlib.metadata.PackageNotFoundError as exc:
        raise RuntimeError(f'正式资源转换缺少 Python 依赖: {exc.name}；请安装到 {sys.executable}') from exc
    return {'backend': script.stem, 'version': 3 if atlas else 1, 'srcRoot': 'ui/Image',
            'arguments': ['--keep-slices', '--astc'] if atlas else ['--overwrite'],
            'python': sys.version, 'executable': str(Path(sys.executable).resolve()),
            'packages': versions,
            'tools': {str(p): sha256(p) for p in dependencies}}


def run_converter(source: Path, client: Path, work: Path | None, *, atlas: bool) -> tuple[Path, str]:
    root = (client / 'ui/Image').resolve()
    relative = source.resolve().relative_to(root)
    script = script_path(client, 'UITexToAtlas' if atlas else 'TGAToPNG')
    destination = scratch_directory(work, 'official_')
    from .frame_mapping import text_dependency
    source_txt = text_dependency(source) if atlas else None
    env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1')
    flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    # The official tool passes each slice path to TexturePacker. Even ASCII
    # destinations can overflow Windows' process command line with many frames.
    # Keep this mapping alive until the converter and its children have exited.
    with ascii_path(destination, force=os.name == 'nt') as short_destination:
        args = [sys.executable, '-B', str(script), '--input', str(source.resolve()),
                '--src-root', str(root), '--dst-root', str(short_destination),
                *(['--keep-slices', '--astc'] if atlas else ['--overwrite'])]
        process = subprocess.Popen(args, cwd=script.parent, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env=env, **flags)
        try:
            stdout, stderr = process.communicate(timeout=600)
        except subprocess.TimeoutExpired:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
            else:
                process.kill()
            process.communicate()
            raise RuntimeError(f'正式资源转换超时: {source}')
    log = (stdout + stderr).decode('utf-8', errors='replace')
    (destination / 'converter.log').write_text(log, encoding='utf-8')
    if process.returncode:
        raise RuntimeError(f'{script.name} 转换失败 ({process.returncode}): {source}\n{log}')
    if atlas and text_dependency(source) != source_txt:
        raise RuntimeError(f'UITex TXT changed during conversion: {source.with_suffix(".txt")}')
    base = destination / relative.with_suffix('')
    if not asset_file(base, '.png').is_file():
        raise RuntimeError(f'{script.name} 未生成 PNG（可能是同名 UITex 的配套 TGA）: {source}\n{log}')
    png_size(asset_file(base, '.png'))
    from PIL import Image
    with Image.open(asset_file(base, '.png')) as image:
        image.verify()
    return base, log


def convert_atlas(source: Path, client: Path, work: Path | None, *, catalog=None) -> dict:
    from .creator_atlas import validate_geometry
    from .frame_mapping import frame_mapping
    catalog = frame_catalog(source) if catalog is None else catalog
    valid = {f['index'] for f in catalog if f['width'] and f['height']}
    if not valid:
        return {'empty': True, 'cuts': [], 'log': ''}
    base, log = run_converter(source, client, work, atlas=True)
    packed = plistlib.loads(asset_file(base, '.plist').read_bytes())
    width, height = png_size(asset_file(base, '.png'))
    if width > 2048 or height > 2048:
        raise ValueError(f'正式图集超过单页 2048 限制: {source}')
    validate_geometry(packed, width, height)
    validate_ktx(asset_file(base, '.ktx'), width, height)
    entries = json.loads(asset_file(base, '.json').read_text(encoding='utf-8-sig'))
    validate_entries(entries, packed)
    mapping = frame_mapping(packed['frames'], entries, require_explicit=True)
    if {key[0] for key in mapping.values()} != valid:
        raise ValueError(f'正式图集缺少有效帧或帧号越界: {source}\n{log}')
    cut_directory = base.parent / (base.name + '_slices') / base.name
    cuts = sorted(cut_directory / p.name for p in filesystem_path(cut_directory, descendants=True).glob('*.png'))
    if {p.name for p in cuts} != set(packed['frames']):
        raise ValueError(f'正式图集散图不完整: {source}')
    return {'empty': False, 'base': base, 'packed': packed, 'entries': entries, 'cuts': cuts, 'log': log}


def validate_entries(entries: list, packed: dict) -> None:
    from .frame_mapping import frame_mapping
    frame_mapping(packed['frames'], entries, require_explicit=True)
    if not isinstance(entries, list) or not entries or not isinstance(entries[-1], dict):
        raise ValueError('正式图集 JSON 必须包含图素和末尾 animates')
    animation = entries[-1]
    if animation.get('name') != 'animates' or not isinstance(animation.get('animates'), dict):
        raise ValueError('正式图集 JSON 缺少 animates')
    names = [entry.get('name') for entry in entries[:-1] if isinstance(entry, dict)]
    if len(names) != len(entries) - 1 or len(set(names)) != len(names) or set(names) != set(packed['frames']):
        raise ValueError('正式图集 JSON 与 PLIST 帧集合不一致')
    for group, frames in animation['animates'].items():
        if not group.isdecimal() or not isinstance(frames, list):
            raise ValueError('正式图集动画组无效')
        if any(not isinstance(f, dict) or type(f.get('frame')) is not int or type(f.get('interval')) is not int for f in frames):
            raise ValueError('正式图集动画帧无效')


def report_warnings(log: str, source: Path) -> list[dict]:
    return [{'code': 'official_converter_warning', 'source': str(source), 'message': line}
            for line in log.splitlines() if '警告' in line or 'warning' in line.lower()]
