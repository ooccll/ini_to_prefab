"""Run the actual module entry point with Tk hidden and isolated preferences."""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from ini_to_prefab.settings import save_settings


def test_gui_scan_selection_retry_and_settings(tmp_path):
    root = Path(__file__).resolve().parents[1]
    source = tmp_path / 'client/ui/Config/Default'
    prefabs = tmp_path / 'project/assets/BatchTest'
    source.mkdir(parents=True)
    prefabs.mkdir(parents=True)
    for name in ('A', 'B', 'C'):
        (prefabs / f'{name}.prefab').touch()
        if name != 'C':
            (source / f'{name}.ini').touch()
    single = tmp_path / 'gui-settings.json'
    save_settings(single, dict(ini=str(source / 'A.ini'), prefab_root=str(prefabs),
                               atlas_output_root=str(prefabs.parent / 'UIAtlas')))
    original = single.read_bytes()
    code = r"""
import runpy, sys, time, tkinter as tk
from pathlib import Path
from ini_to_prefab import default_paths, pipeline
from ini_to_prefab.core import ConversionResult
from ini_to_prefab.toolkit import read_json

base = Path(sys.argv[1])
source = base / 'client/ui/Config/Default'
tool = base / 'tool'
pipeline.PROJECT_ROOT = tool
default_paths.TOOL_ROOT = tool
calls = []
def convert(ini, **kwargs):
    calls.append(ini.stem)
    kwargs['progress']('Test message')
    report = {'error': 'Test failure'} if len(calls) == 1 else {
        'warnings': [{'code': 'widget_lua_bind_unmatched', 'prefab': 'WidgetCell.prefab'}]}
    return ConversionResult(len(calls) != 1, kwargs['refresh_target'], base / 'one.json', report)
pipeline.automatic_convert = convert
original = tk.Tk.__init__
def hidden(self, *args, **kwargs):
    try:
        original(self, *args, **kwargs)
    except tk.TclError:
        raise SystemExit(77)
    self.withdraw()
tk.Tk.__init__ = hidden

def exercise(app):
    def wait():
        end = time.monotonic() + 8
        while app.running and time.monotonic() < end:
            app.update()
            time.sleep(.01)
        assert not app.running, app.log.get('1.0', 'end')
    assert app.settings_file == tool / 'state/batch-settings.json'
    assert app.preserve.get() and not app.meta.get() and not app.ai.get()
    assert app.start_button.instate(['disabled'])
    app.scan_button.invoke()
    wait()
    assert app.scan.ini_root == source and app.checked == {0, 1}
    assert len(app.table.get_children()) == 3 and not tool.exists()
    app.none_button.invoke()
    assert not app.checked and app.start_button.instate(['disabled'])
    app._toggle('2')
    assert not app.checked
    app.all_button.invoke()
    app._toggle('1')
    app.start_button.invoke()
    assert app.scan_button.instate(['disabled'])
    wait()
    assert calls == ['A'] and app.failed == {0}
    assert read_json(app.report)['counts'] == dict(failed=1, unselected=1, skipped=1)
    app.all_button.invoke()
    app.retry_button.invoke()
    wait()
    assert calls == ['A', 'A'] and not app.failed
    assert '沿用 1 个原 Widget' in app.table.set('0', 'state')
    assert app.progress['value'] == 1 and app.retry_button.instate(['disabled'])
    assert 'Test failure' in app.log.get('1.0', 'end')
    assert read_json(app.report)['counts'] == dict(success=1, unselected=1, skipped=1)
    app.paths['ini'].set(str(source / 'Nested'))
    assert not app.checked and app.scan is None and app.start_button.instate(['disabled'])
    app._close()
    assert default_paths.gui_path(read_json(app.settings_file)['ini']) == source / 'Nested'
tk.Tk.mainloop = exercise
runpy.run_module('ini_to_prefab.batch_gui', run_name='__main__')
"""
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code, str(tmp_path)], cwd=root,
                            env=dict(os.environ, INI_TO_PREFAB_SETTINGS_PATH=str(single)),
                            capture_output=True, text=True, encoding='utf-8', timeout=25)
    if result.returncode == 77:
        pytest.skip('Tk display unavailable')
    assert result.returncode == 0, result.stdout + result.stderr
    assert single.read_bytes() == original
