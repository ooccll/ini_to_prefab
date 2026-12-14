"""Small persistent GUI preferences, independent of conversion imports."""
import json
import os
import uuid
from pathlib import Path

from .default_paths import DEFAULT_ATLAS_ROOT, DEFAULT_PREFAB_ROOT, display_path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    'ini': '',
    'prefab_root': display_path(DEFAULT_PREFAB_ROOT),
    'atlas_output_root': display_path(DEFAULT_ATLAS_ROOT),
    'preserve_hierarchy': True,
    'dependency_report': '',
}


def settings_path():
    return Path(os.environ.get('INI_TO_PREFAB_SETTINGS_PATH', str(ROOT / 'gui-settings.json')))


def load_settings(path: Path):
    result = dict(DEFAULTS)
    if not path.exists(): return result, None
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
        if not isinstance(value, dict): raise ValueError('configuration must be an object')
        for key, default in DEFAULTS.items():
            if key in value:
                if type(value[key]) is not type(default): raise ValueError(f'invalid setting: {key}')
                result[key] = display_path(value[key]) if isinstance(default, str) else value[key]
        return result, None
    except (OSError, ValueError) as exc:
        return dict(DEFAULTS), '配置读取失败，已使用默认值：' + str(exc)


def save_settings(path: Path, values: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with pending.open('x', encoding='utf-8', newline='\n') as stream:
            saved = {k: values.get(k, default) for k, default in DEFAULTS.items()}
            json.dump({k: display_path(v) if isinstance(v, str) else v for k, v in saved.items()},
                      stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(pending, path)
    finally:
        if pending.exists(): pending.unlink()
