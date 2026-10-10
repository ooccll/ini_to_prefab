from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SKILL_ROOT = PROJECT_ROOT / '.agents' / 'skills' / 'ini-to-prefab'
sys.path.insert(0, str(SKILL_ROOT / 'scripts' / 'support'))
from encoding_policy import EncodingDecision, load_text_file, write_text_file


def tool(name: str) -> Path:
    group = 'ini' if name.startswith('ini_') else ('atlas' if name == 'MergeTgaCli' else 'prefab')
    path = SKILL_ROOT / 'tools' / group / (name + '.exe')
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path):
    return json.loads(load_text_file(path).text)


def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
    decision = load_text_file(path).decision if path.exists() else EncodingDecision('utf-8', False, 'generated')
    write_text_file(path, text, decision)


def verify_tools() -> dict:
    manifest = read_json(SKILL_ROOT / 'tools-manifest.json')
    results = []
    for relative, record in manifest['tools'].items():
        path = SKILL_ROOT / relative
        actual = sha256(path) if path.is_file() else None
        results.append({'path': str(path), 'expected': record['sha256'], 'actual': actual,
                        'ok': actual == record['sha256']})
    return {'ok': all(r['ok'] for r in results), 'files': results}


def call_json(name: str, *args: str, request=None) -> dict:
    payload = json.dumps(request, ensure_ascii=False, allow_nan=False).encode('utf-8') if request is not None else None
    proc = subprocess.run([str(tool(name)), *map(str, args)], input=payload, capture_output=True, timeout=120)
    try:
        result = json.loads(proc.stdout.decode('utf-8'))
    except (ValueError, UnicodeError) as exc:
        raise RuntimeError(f'{name}: invalid UTF-8 JSON; exit={proc.returncode}; stderr={proc.stderr!r}') from exc
    result['processExitCode'] = proc.returncode
    state_result = (name == 'prefab_render' and args and args[0] == 'state'
                    and result.get('schema') == 'prefab-preview-static-node-state'
                    and isinstance(result.get('nodes'), list))
    if proc.returncode != 0 or (result.get('ok') is not True and not state_result):
        details = {k: result.get(k) for k in ('ok','error','diagnostics','processExitCode') if k in result}
        raise RuntimeError(f'{name}: {json.dumps(details, ensure_ascii=False)}')
    return result


def read_ini(path: Path) -> OrderedDict[str, dict[str, str]]:
    path = path.resolve()
    def invoke(*args):
        proc = subprocess.run([str(tool('ini_tool')), *args], capture_output=True, timeout=30)
        if proc.returncode:
            raise RuntimeError(f'ini_tool exit={proc.returncode}: {proc.stderr.decode("gbk")}')
        return proc.stdout.decode('gbk')
    names = []
    for line in invoke('list', str(path)).splitlines():
        if not line.startswith('[') or not line.endswith(']'):
            raise ValueError(f'invalid ini_tool section record: {line!r}')
        names.append(line[1:-1])
    if len(names) != len(set(names)):
        raise ValueError('ini_tool returned duplicate section names')
    def section(name):
        values = {}
        for line in invoke('list', str(path), name).splitlines():
            if '=' not in line:
                raise ValueError(f'invalid ini_tool key record: {line!r}')
            key, value = line.split('=', 1)
            values.setdefault(key.strip(), value.strip())
        return values
    with ThreadPoolExecutor(max_workers=4) as executor:
        return OrderedDict(zip(names, executor.map(section, names)))
