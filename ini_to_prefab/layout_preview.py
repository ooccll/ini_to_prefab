"""Run the layout preview in the Creator profile used for conversion."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .toolkit import read_json


def _hd_profile(project):
    if not project or not (project / 'project.json').is_file():
        return False
    settings = read_json(project / 'project.json')
    return settings.get('version') == '2.4.9' and settings.get('ui_solution') == 'hd'


def _mount_directory(source, destination):
    if not source.is_dir():
        destination.mkdir()
    elif os.name == 'nt':
        import _winapi
        _winapi.CreateJunction(str(source.resolve()), str(destination))
    else:
        destination.symlink_to(source.resolve(), target_is_directory=True)


@contextmanager
def layout_preview_input(prefab: Path, target_project=None):
    assets = next((p for p in prefab.parents if p.name.lower() == 'assets'), None)
    project = assets.parent if assets else None
    if project and (project / 'project.json').is_file():
        yield prefab, _hd_profile(project)
        return
    target = Path(target_project) if target_project else None
    if not _hd_profile(target):
        yield prefab, False
        return

    # The renderer discovers project.json and JX3Native/ui relative to the actual prefab.
    # Keep the staged fonts and atlases, including assets pending publication.
    with TemporaryDirectory(prefix='ini_layout_preview_') as directory:
        root = Path(directory)
        preview = root / 'Tools/CocosCreator/project_hd'
        relative = prefab.relative_to(assets) if assets and prefab.is_relative_to(assets / 'Prefab') else Path('Prefab') / prefab.name
        staged = preview / 'assets' / relative
        staged.parent.mkdir(parents=True)
        shutil.copyfile(prefab, staged)
        shutil.copyfile(target / 'project.json', preview / 'project.json')
        for mount in ('Fonts', 'Texture', 'UIAtlas'):
            _mount_directory((assets or target / 'assets') / mount, preview / 'assets' / mount)
        (root / 'JX3Native').mkdir()
        _mount_directory(target.parent.parents[1] / 'JX3Native/ui', root / 'JX3Native/ui')
        yield staged, True
