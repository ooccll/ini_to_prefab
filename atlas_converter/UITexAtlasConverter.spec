# -*- mode: python ; coding: utf-8 -*-
"""Build the portable GUI/CLI from the repository root using PyInstaller."""
from importlib.metadata import distribution
from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files

root = Path(SPECPATH).parent
native = root / 'ini_to_prefab/runtime/tools/atlas'
native_dest = 'ini_to_prefab/runtime/tools/atlas'
notices = root / 'doc/atlas-converter-licenses'
data = collect_data_files('pypinyin')
data += [(str(path), 'licenses') for path in notices.iterdir() if path.is_file()]
data.append((str(Path(sys.base_prefix) / 'LICENSE.txt'), 'licenses/Python'))
for package in ('pillow', 'pypinyin', 'pyinstaller'):
    dist = distribution(package)
    data += [(str(dist.locate_file(file)), f'licenses/{package}') for file in dist.files
             if 'licenses' in file.parts]

analysis = Analysis(
    [str(root / 'ini_to_prefab/atlas_batch_ui.py')],
    pathex=[str(root)],
    binaries=[(str(native / name), native_dest) for name in ('MergeTgaCli.exe', 'astcenc-sse2.exe')],
    datas=data,
    excludes=['numpy', 'pytest', 'matplotlib', 'scipy', 'IPython'],
)
archive = PYZ(analysis.pure)
exe = EXE(archive, analysis.scripts, analysis.binaries, analysis.datas, [],
          name='UITexAtlasConverter', console=True, hide_console='hide-early', upx=False)
