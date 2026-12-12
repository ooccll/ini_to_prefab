"""Run the layout preview in the Creator profile used for conversion."""
from contextlib import contextmanager
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from .toolkit import RUNTIME_ROOT, read_json, sha256


def preview_layout_capabilities():
    relative = 'tools/prefab/prefab_render.exe'
    record = read_json(RUNTIME_ROOT / 'tools-manifest.json')['tools'][relative]
    if record['sha256'] != sha256(RUNTIME_ROOT / relative):
        return set()
    return set(record.get('layoutCapabilities', ()))


def measured_layouts(graph, supported, preview_nodes):
    """Report world-space boxes relative to each layout's top left, in sibling order."""
    result = {}
    for node in graph['nodes']:
        key = node['key']
        if key not in supported and node['parent'] not in result:
            continue
        state = preview_nodes.get(key, {})
        box = state.get('world', {}).get('selfBoundingBox')
        if not state.get('activeInHierarchy') or not box:
            continue
        if key in supported:
            result[key] = {'node': node['name'], 'width': box['width'], 'height': box['height'], 'children': []}
        parent = node['parent']
        if parent in result:
            bounds = preview_nodes[parent]['world']['selfBoundingBox']
            child = {'key': key, 'node': node['name'], 'left': box['x'] - bounds['x'],
                     'top': bounds['y'] + bounds['height'] - box['y'] - box['height'],
                     'width': box['width'], 'height': box['height']}
            children = result[parent]['children']
            if children:
                previous = children[-1]
                if max(previous['left'], child['left']) < min(previous['left'] + previous['width'],
                                                             child['left'] + child['width']):
                    child['gapFromPreviousBottom'] = child['top'] - previous['top'] - previous['height']
            children.append(child)
    return result


def projected_wrap_layouts(graph, owners, preview_nodes):
    """Report a separate projection for boxes. A pre-Wrap renderer cannot measure inline glyphs."""
    from collections import defaultdict
    from .hd_wrap import EDGES, project_wrap

    components = defaultdict(dict)
    children = defaultdict(list)
    for component in graph['components']:
        if component['attrs'].get('_enabled', True):
            components[component['node']][component['type']] = component['attrs']
    for node in graph['nodes']:
        children[node['parent']].append(node)
    result = {}
    for owner in graph['nodes']:
        key = owner['key']
        if key not in owners or not preview_nodes.get(key, {}).get('activeInHierarchy'):
            continue
        layout = components[key]['cc.Layout']
        size = preview_nodes[key]['contentSize']
        padding = {'Padding' + side: layout.get('_N$padding' + side, 0) for side in EDGES}
        cells, boxes = [], []
        for child in children[key]:
            cid = child['key']
            state = preview_nodes.get(cid)
            if not state:
                break
            if not state.get('activeInHierarchy'):
                continue
            label = components[cid].get('cc.Label')
            if label and label.get('_N$overflow', 0) == 0:
                break
            margin = components[cid].get('cc.LayoutCellMargin', {})
            edges = {side: margin.get('_N$margin' + side, 0) for side in EDGES}
            w, h = (state['contentSize'][field] for field in ('width', 'height'))
            cells.append((cid, [(w, h)], edges, False))
            boxes.append(dict(key=cid, node=child['name'], width=w, height=h))
        else:
            options = dict(resize=layout['_resize'], horizontal_direction=layout['_N$horizontalDirection'],
                           vertical_direction=layout['_N$verticalDirection'], spacing_y=layout['_N$spacingY'],
                           wrap_item_vertical_align=layout['_wrapItemVerticalAlign'],
                           wrap_row_reverse=layout['_wrapRowReverse'])
            try:
                positions, height = project_wrap(size['width'], size['height'], options, padding, cells)
            except ValueError:
                continue
            for box in boxes:
                box['left'], box['top'] = positions[box['key']]
            result[key] = dict(node=owner['name'], width=size['width'], height=height, children=boxes,
                               basis='wrap_projection_from_preview_sizes', runtimeVerified=False)
    return result


def _hd_profile(project):
    if not project or not (project / 'project.json').is_file():
        return False
    settings = read_json(project / 'project.json')
    return isinstance(settings, dict) and settings.get('version') == '2.4.9' and settings.get('ui_solution') == 'hd'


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
        relative = Path('Prefab') / prefab.name
        if assets and prefab.is_relative_to(assets / 'Prefab'):
            relative = prefab.relative_to(assets)
        staged = preview / 'assets' / relative
        staged.parent.mkdir(parents=True)
        shutil.copyfile(prefab, staged)
        shutil.copyfile(target / 'project.json', preview / 'project.json')
        for mount in ('Fonts', 'Texture', 'UIAtlas'):
            _mount_directory((assets or target / 'assets') / mount, preview / 'assets' / mount)
        (root / 'JX3Native').mkdir()
        _mount_directory(target.parent.parents[1] / 'JX3Native/ui', root / 'JX3Native/ui')
        yield staged, True
