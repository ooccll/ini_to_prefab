# -*- mode: python ; coding: utf-8 -*-
"""Build the standalone slice editor from the repository root."""
from importlib.metadata import distribution
from pathlib import Path
import sys

root = Path(SPECPATH).parent
native = 'ini_to_prefab/runtime/tools/ini'
data = [(str(Path(sys.base_prefix) / 'LICENSE.txt'), 'licenses/Python')]
pyinstaller = distribution('pyinstaller')
data.extend((str(pyinstaller.locate_file(path)), 'licenses/PyInstaller') for path in pyinstaller.files
            if 'licenses' in path.parts)
analysis = Analysis(
    [str(root / 'ini_to_prefab/slice_tool_ui.py')],
    pathex=[str(root)],
    binaries=[(str(root / native / 'ini_tool.exe'), native)],
    datas=data,
    # These libraries serve other project entry points that build images and prefabs.
    excludes=['PIL', 'numpy', 'pytest', 'matplotlib', 'scipy', 'IPython', 'pypinyin', 'rectpack'],
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, analysis.binaries, analysis.datas, [],
          name='UISliceTool', console=True, hide_console='hide-early', upx=False)
