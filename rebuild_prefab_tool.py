"""Rebuild the bundled prefab_tool with script UUID component support.

Usage: python rebuild_prefab_tool.py --source <prefab_tool source directory>
Requires zig on PATH. Upstream sources are copied, never edited in place.
"""
import argparse
from pathlib import Path
import shutil
import subprocess

from ini_to_prefab.toolkit import RUNTIME_ROOT, read_json, sha256, write_json
from ini_to_prefab.workspace import ascii_path, scratch_directory


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', required=True, type=Path)
    args = parser.parse_args()
    source = args.source.resolve()
    work = scratch_directory(prefix='prefab_tool_build_')
    for name in ('src', 'third_party'):
        shutil.copytree(source / name, work / name)
    model = work / 'src/prefab_model.cpp'
    text = model.read_text(encoding='utf-8')
    start, end = text.index('bool isComponent('), text.index('int refId(', text.index('bool isComponent('))
    old = text[start:end]
    if 'rfind("cc.", 0) == 0' not in old:
        raise ValueError('Upstream component predicate changed; review patch before rebuilding')
    patch = RUNTIME_ROOT / 'patches/script_component_predicate.cpp'
    model.write_text('#include <regex>\n' + text[:start] + patch.read_text(encoding='utf-8') + '\n' + text[end:], encoding='utf-8')
    with ascii_path(work) as mapped:
        sources = ['src/' + name + '.cpp' for name in
                   ('main', 'util', 'prefab_model', 'commands_query', 'commands_edit', 'commands_struct', 'commands_create')]
        subprocess.run(['zig', 'c++', '-std=c++17', '-O2', '-Wall', '-Wextra', '-I.',
                        *sources, '-o', 'prefab_tool.exe'], cwd=mapped, check=True)
    target = RUNTIME_ROOT / 'tools/prefab/prefab_tool.exe'
    shutil.copy2(work / 'prefab_tool.exe', target)
    manifest = read_json(RUNTIME_ROOT / 'tools-manifest.json')
    record = manifest['tools']['tools/prefab/prefab_tool.exe']
    record.update(sha256=sha256(target), bytes=target.stat().st_size)
    record['patch'] = 'patches/script_component_predicate.cpp'
    record['sourceFiles'] = {str(p.relative_to(source)): sha256(p) for p in sorted((source / 'src').glob('*')) if p.is_file()}
    write_json(RUNTIME_ROOT / 'tools-manifest.json', manifest)
    print('Updated bundled prefab_tool and tools-manifest.json')


if __name__ == '__main__': main()
