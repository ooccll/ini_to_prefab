import sys

from ini_to_prefab import default_paths as paths
from ini_to_prefab.settings import load_settings, save_settings


def test_gui_paths_ignore_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert paths.gui_path('../CocosCreator/project_hd/assets/Prefab') == paths.DEFAULT_PREFAB_ROOT
    assert paths.display_path(paths.DEFAULT_ATLAS_ROOT) == '../../JX3Native/ui/UIAtlas'
    assert paths.display_path('') == ''
    config = tmp_path / 'settings.json'
    save_settings(config, {'ini': str(paths.TOOL_ROOT / '中文' / 'test.ini')})
    saved, warning = load_settings(config)
    assert not warning and saved['ini'] == '中文/test.ini'
    assert '中文/test.ini' in config.read_text(encoding='utf8')


def test_frozen_paths_follow_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    for folder in ('slice_tool', 'atlas_converter'):
        monkeypatch.setattr(sys, 'executable', str(tmp_path / folder / 'tool.exe'))
        assert paths.tool_root() == tmp_path.resolve()
