"""Small persistent GUI preferences, independent of conversion imports."""
import json
import os
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULTS = {
    'ini': '',
    'prefab_root': 'G:/HD/sword3-products/tools/CocosCreator/project/assets/Prefab/dx',
    'atlas_output_root': 'G:/HD/sword3-products/client/mui/UIAtlas2/dx',
    'client_root': '',
    'preserve_hierarchy': False,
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
                result[key] = value[key]
        return result, None
    except (OSError, ValueError) as exc:
        return dict(DEFAULTS), '配置读取失败，已使用默认值：' + str(exc)


def save_settings(path: Path, values: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name(path.name + '.' + uuid.uuid4().hex + '.tmp')
    try:
        with pending.open('x', encoding='utf-8', newline='\n') as stream:
            json.dump({k: values[k] for k in DEFAULTS}, stream, ensure_ascii=False, indent=2)
            stream.write('\n')
        os.replace(pending, path)
    finally:
        if pending.exists(): pending.unlink()
