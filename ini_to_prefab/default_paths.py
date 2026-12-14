"""Default output locations for the HD Creator project."""
import os
import sys
from pathlib import Path


def tool_root():
    if getattr(sys, 'frozen', False):
        folder = Path(sys.executable).resolve().parent
        return folder.parent if folder.name.lower() in {'slice_tool', 'atlas_converter'} else folder
    return Path(__file__).resolve().parents[1]


TOOL_ROOT = tool_root()
CLIENT_ROOT = TOOL_ROOT.parent.parent


def gui_path(value):
    """Resolve GUI fields independently of the shortcut's working directory."""
    return Path(os.path.abspath(TOOL_ROOT / Path(value).expanduser()))


def display_path(value):
    value = str(value).strip()
    if not value:
        return ''
    try:
        return Path(os.path.relpath(gui_path(value), TOOL_ROOT)).as_posix()
    except (ValueError, OSError, RuntimeError):
        # Windows cannot express paths across drives or network shares.
        return value


def bind_path(entry, variable):
    def normalize(event):
        value = display_path(variable.get())
        if value != variable.get():
            variable.set(value)
    entry.bind('<FocusOut>', normalize)



DEFAULT_ASSETS_ROOT = CLIENT_ROOT / 'Tools/CocosCreator/project_hd/assets'
DEFAULT_ATLAS_ASSET_SUBDIR = Path('UIAtlas')
LEGACY_ATLAS_ASSET_SUBDIR = Path('UIAtlas2/dx')
DEFAULT_PREFAB_ROOT = DEFAULT_ASSETS_ROOT / 'Prefab'
DEFAULT_ATLAS_ROOT = CLIENT_ROOT / 'JX3Native/ui/UIAtlas'
DEFAULT_TEXTURE_ROOT = DEFAULT_ATLAS_ROOT.with_name('Texture')
DEFAULT_FONT_ROOT = DEFAULT_ASSETS_ROOT / 'Fonts'


def texture_root_for_atlas(atlas_root: Path) -> Path:
    """Map an HD atlas directory to its parallel Texture directory, keeping its subpath."""
    atlas_root = Path(atlas_root)
    if not atlas_root.anchor:
        if atlas_root.parts and atlas_root.parts[0].casefold() == 'uiatlas':
            return Path('Texture', *atlas_root.parts[1:])
        return atlas_root
    for directory in (*reversed(atlas_root.parents), atlas_root):
        if directory.name.casefold() not in {'uiatlas', 'uiatlas2'}:
            continue
        parent = directory.parent
        if parent.name.casefold() == 'assets' or (parent.name.casefold() == 'ui' and parent.parent.name.casefold() == 'jx3native'):
            if directory.name.casefold() == 'uiatlas':
                return directory.with_name('Texture') / atlas_root.relative_to(directory)
            break
    return atlas_root
