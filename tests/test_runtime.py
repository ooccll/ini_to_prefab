from pathlib import Path

from ini_to_prefab.toolkit import RUNTIME_ROOT, tool, verify_tools


def test_bundled_runtime_dependencies_are_available_and_verified():
    assert RUNTIME_ROOT == Path(__file__).resolve().parents[1] / 'ini_to_prefab' / 'runtime'
    checked = verify_tools()
    assert checked['ok'] is True
    assert {Path(record['path']).name for record in checked['files']} == {
        'ini_tool.exe', 'ini_render.exe', 'prefab_tool.exe', 'prefab_render.exe',
        'MergeTgaCli.exe', 'encoding_policy.py',
    }
    assert tool('ini_tool').is_file()
    assert tool('ini_render').is_file()
    assert tool('prefab_tool').is_file()
    assert tool('prefab_render').is_file()
    assert tool('MergeTgaCli').is_file()
