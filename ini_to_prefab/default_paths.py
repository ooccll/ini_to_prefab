"""Default output locations for the HD Creator project."""
from pathlib import Path


DEFAULT_ASSETS_ROOT = Path('M:/jx3ue/JX3Client/Tools/CocosCreator/project_hd/assets')
DEFAULT_ATLAS_ASSET_SUBDIR = Path('UIAtlas')
LEGACY_ATLAS_ASSET_SUBDIR = Path('UIAtlas2/dx')
DEFAULT_PREFAB_ROOT = DEFAULT_ASSETS_ROOT / 'Prefab'
DEFAULT_ATLAS_ROOT = Path('M:/jx3ue/JX3Client/JX3Native/ui/UIAtlas')
DEFAULT_TEXTURE_ROOT = DEFAULT_ATLAS_ROOT.with_name('Texture')
DEFAULT_RESOURCE_ROOT = DEFAULT_ATLAS_ROOT.with_name('Resource')
DEFAULT_FONT_ROOT = DEFAULT_ASSETS_ROOT / 'Fonts'
ISOLATED_RESOURCE_DIRECTORIES = frozenset({'icon', 'active', 'adventure', 'chapterstga', 'item_pic'})


def resource_root_for_atlas(atlas_root: Path) -> Path | None:
    """Find the Resource sibling of a UIAtlas root."""
    atlas_root = Path(atlas_root)
    for directory in (*reversed(atlas_root.parents), atlas_root):
        if directory.name.casefold() == 'uiatlas2':
            return None
        if directory.name.casefold() == 'uiatlas':
            return directory.with_name('Resource')
    return None


def image_root_for_atlas(atlas_root: Path, relative: Path, *, single: bool = False,
                         texture_root: Path | None = None) -> Path:
    """Route isolated Image directories to Resource for HD UIAtlas layouts."""
    resource = resource_root_for_atlas(atlas_root)
    if (relative.parts and relative.parts[0].casefold() in ISOLATED_RESOURCE_DIRECTORIES
            and resource is not None):
        return resource
    return (texture_root or texture_root_for_atlas(atlas_root)) if single else atlas_root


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
