"""Exercise the real GUI entry points without leaving windows open."""
import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize('mode', ['script', 'module'])
def test_gui_starts_and_reports_conversion_errors(mode, tmp_path):
    root = Path(__file__).resolve().parents[1]
    gui = root / 'ini_to_prefab/gui.py'
    code = r"""
import runpy
import sys
import time
import tkinter as tk
from tkinter import ttk

mode, path, missing = sys.argv[1:4]
original_init = tk.Tk.__init__
def initialize(self, *args, **kwargs):
    try:
        original_init(self, *args, **kwargs)
    except tk.TclError as exc:
        print(str(exc))
        raise SystemExit(77)
    self.withdraw()
tk.Tk.__init__ = initialize

def exercise(self):
    assert self.title() == 'INI 一键转 Prefab'
    meta_checkbox = next(widget for widget in self.preserve_widget.master.winfo_children()
                         if isinstance(widget, ttk.Checkbutton) and widget.cget('text') == '生成meta')
    assert self.generate_prefab_meta.get() is False
    generate_meta = mode == 'script'
    if generate_meta:
        meta_checkbox.invoke()
    from ini_to_prefab import pipeline
    original_convert = pipeline.automatic_convert
    def convert(ini, **kwargs):
        assert 'client_root' not in kwargs
        assert kwargs['generate_prefab_meta'] is generate_meta
        return original_convert(ini, **kwargs)
    pipeline.automatic_convert = convert
    self.ini.set(missing)
    self._run()
    deadline = time.monotonic() + 10
    while self.running and time.monotonic() < deadline:
        self.update()
        time.sleep(0.01)
    assert not self.running, 'GUI conversion worker did not finish'
    text = self.log.get('1.0', 'end')
    assert '转换失败' in text
    assert 'missing.ini' in text
    assert 'ImportError' not in text
    assert str(self.run_button.cget('state')) == 'normal'
    self.destroy()
    print('GUI_STARTUP_OK')
tk.Tk.mainloop = exercise
sys.argv = [path]
if mode == 'script':
    runpy.run_path(path, run_name='__main__')
else:
    runpy.run_module('ini_to_prefab', run_name='__main__')
"""
    result = subprocess.run([sys.executable, '-X', 'utf8', '-c', code, mode, str(gui), str(tmp_path / 'missing.ini')],
                            cwd=tmp_path if mode == 'script' else root,
                            capture_output=True, text=True, encoding='utf-8', timeout=25,
                            env=dict(os.environ, INI_TO_PREFAB_SETTINGS_PATH=str(tmp_path/'settings.json')))
    if result.returncode == 77:
        pytest.skip('Tk display unavailable')
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'GUI_STARTUP_OK' in result.stdout


def test_gui_remembers_paths_and_options_across_restart(tmp_path):
    root=Path(__file__).resolve().parents[1]
    code=r"""
import sys,json
from pathlib import Path
from ini_to_prefab.gui import App
path=Path(sys.argv[1])
path.write_text(json.dumps({'client_root':'G:/obsolete/client'}),encoding='utf-8')
prefab_default='M:/jx3ue/JX3Client/Tools/CocosCreator/project_hd/assets/Prefab'
atlas_default='M:/jx3ue/JX3Client/JX3Native/ui/UIAtlas'
app=App(settings_file=path)
app.withdraw()
assert app.preserve.get() is True
assert str(app.preserve_widget.cget('state')) == 'disabled'
assert app.output.get()==prefab_default
assert app.atlas.get()==atlas_default
app.ini.set('J:/中文/Screen.ini')
app.output.set('G:/custom/assets/Prefab/dx')
app.atlas.set('G:/custom/mui/UIAtlas2/dx')
assert 'client' not in app.__dict__
app.preserve.set(False)
app._close()
again=App(settings_file=path)
again.withdraw()
assert again.ini.get()=='J:/中文/Screen.ini'
assert again.output.get()=='G:/custom/assets/Prefab/dx'
assert again.atlas.get()=='G:/custom/mui/UIAtlas2/dx'
assert 'client' not in again.__dict__
assert 'client_root' not in json.loads(path.read_text(encoding='utf-8'))
assert again.preserve.get() is True
again._close()
path.write_text('{broken',encoding='utf-8')
recovered=App(settings_file=path)
recovered.withdraw()
assert recovered.output.get()==prefab_default
assert recovered.atlas.get()==atlas_default
assert '配置读取失败' in recovered.log.get('1.0','end')
recovered._close()
print('GUI_SETTINGS_OK')
"""
    result=subprocess.run([sys.executable,'-X','utf8','-c',code,str(tmp_path/'配置.json')],cwd=root,
                          capture_output=True,text=True,encoding='utf-8',timeout=25)
    assert result.returncode==0,result.stdout+result.stderr
    assert 'GUI_SETTINGS_OK' in result.stdout


def test_gui_repair_button_uses_selected_prefab_and_reports_result(tmp_path):
    root=Path(__file__).resolve().parents[1]
    code=r"""
import sys,time
from pathlib import Path
from ini_to_prefab.gui import App
from ini_to_prefab.core import ConversionResult
import ini_to_prefab.reference_repair as repair
base=Path(sys.argv[1])
expected=base/'Prefab/Selected.prefab'
def fake(prefab,**kwargs):
    assert prefab==expected
    return ConversionResult(True,prefab,base/'report.json',{'changedReferences':3,'ok':True})
repair.repair_references=fake
app=App(settings_file=base/'settings.json');app.withdraw()
app.ini.set(str(base/'Selected.ini'));app.output.set(str(base/'Prefab'))
app._repair()
assert str(app.run_button.cget('state'))=='disabled'
assert str(app.repair_button.cget('state'))=='disabled'
deadline=time.monotonic()+5
while app.running and time.monotonic()<deadline:
    app.update();time.sleep(.01)
assert not app.running
assert '修复 3 处引用' in app.log.get('1.0','end')
assert str(app.repair_button.cget('state'))=='normal'
app.destroy()
"""
    result=subprocess.run([sys.executable,'-X','utf8','-c',code,str(tmp_path)],cwd=root,
                          capture_output=True,text=True,encoding='utf-8',timeout=15)
    assert result.returncode==0,result.stdout+result.stderr
