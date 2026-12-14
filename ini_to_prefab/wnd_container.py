"""Keep window layouts independent of the window's own Handle and mask."""

from .core import _bool, _int, _num
from .hd_layout_arrangement import ARRANGEMENT_FIELDS, EDGES, measure_layout_offset, record_arrangement
from .hd_size_anchor import SizeAnchor
from .hd_widget_graph import WIDGET_ALIGN_ALWAYS
from .responsive import window_flow_child


# ContainerType starts at the indicated corner. Do not reverse the input list.
DIRECTIONS = {1: (0, 1), 2: (0, 0), 3: (1, 1), 4: (1, 0)}


def _block_size(cells, column, available, gaps):
    """Return the extent of the widest row / tallest column and the whole block."""
    main = int(column)
    cross = 1 - main
    lines = []
    for cell in cells:
        if not lines or lines[-1][0] + gaps[main] + cell[main] > available[main]:
            lines.append([cell[main], cell[cross]])
        else:
            lines[-1][0] += gaps[main] + cell[main]
            lines[-1][1] = max(lines[-1][1], cell[cross])
    size = [0, 0]
    if lines:
        size[main] = max(line[0] for line in lines)
        size[cross] = sum(line[1] for line in lines) + (len(lines) - 1) * gaps[cross]
    return size, len(lines)


def _grid(builder, name, cfg, windows, owner):
    source = {key: cfg[key] for key in ARRANGEMENT_FIELDS if key in cfg}
    kind = _int(cfg.get('ContainerType'))
    column = _bool(cfg.get('Column'))
    directions = list(DIRECTIONS.get(kind, DIRECTIONS[1]))
    gaps = (_num(cfg.get('SpacingX')), _num(cfg.get('RowSpacing')))
    padding = {'Padding' + edge: _num(cfg.get('Padding' + edge)) for edge in EDGES}
    limits = []
    if kind not in DIRECTIONS:
        limits.append('未知 ContainerType，按左上起排')
    center = builder.visual_assets.get('hdCapabilities', {}).get('layoutArrangement')
    available = [owner['_contentSize'][dim] - padding[lo] - padding[hi]
                 for dim, lo, hi in (('width', 'PaddingLeft', 'PaddingRight'),
                                     ('height', 'PaddingTop', 'PaddingBottom'))]
    nodes = [builder.objects[builder.node_ids[child]] for child in windows]
    cells = [(node['_contentSize']['width'], node['_contentSize']['height'])
             for node in nodes if node['_active']]
    occupied, bands = _block_size(cells, column, available, gaps)
    for axis, (key, start, end) in enumerate((('HAlign', 'PaddingLeft', 'PaddingRight'),
                                               ('VAlign', 'PaddingTop', 'PaddingBottom'))):
        align = _int(cfg.get(key))
        if not align:
            continue
        if align not in (1, 2):
            limits.append(f'{key} 超出已知范围，保留起排方向')
            continue
        # KGUI measures from the top left to the furthest visible edge. A
        # right/bottom origin already reaches that edge, so translation is zero.
        if directions[axis] != DIRECTIONS[1][axis]:
            continue
        free = available[axis] - occupied[axis]
        if cells and free < 0:
            limits.append(f'{key} 内容溢出，Grid 无法复现负向居中或末端偏移')
        # DX centers the entire cross axis but centers each main-axis line
        # separately. A partial last line must start at the same edge as its peers.
        if align == 1 and center and (axis != int(column) or bands <= 1):
            directions[axis] = 2
            continue
        if cells and free > 0:
            padding[start] += free if align == 2 else free / 2
            if align == 1:
                padding[end] += free / 2
        limits.append(f'{key} 使用初始整组尺寸计算固定留白，内容范围变化后需复核对齐')
    options = dict(layout_type=3, resize=0, start_axis=int(column),
                   horizontal_direction=directions[0], vertical_direction=directions[1],
                   spacing_x=gaps[0], spacing_y=gaps[1])
    delta = None
    if builder.layout_facts and (1 in (_int(cfg.get('HAlign')), _int(cfg.get('VAlign'))) or limits):
        try:
            delta = measure_layout_offset(builder, name, options, padding=padding, children=windows)
        except ValueError as exc:
            limits.append(str(exc))
    record_arrangement(builder, name, source, options, delta)
    binding = builder.visual_bindings[name]['layoutArrangement']
    binding['padding'] = padding
    if limits:
        builder.report['warnings'].append(dict(code='wnd_container_layout_partial', node=name,
                                               source=source, limitations=limits))
    return options, padding


def window_children(builder, name):
    windows, decorations = [], []
    for child in builder.children.get(name, ()):
        participates = window_flow_child(builder.sections[name], builder.sections[child])
        (windows if participates else decorations).append(child)
    return windows, decorations


def _layout_layer(builder, name, owner_id, windows, decorations, scroll_layout):
    """Introduce a same-size coordinate frame before pivots and Widget resolution."""
    owner = builder.objects[owner_id]
    size = owner['_contentSize']
    layer_name = builder.internal_child_name(owner_id, 'Layout', ignore_case=True)
    layer_id = builder.add_internal_node(name, layer_name, 'wnd-container-layout', owner_id,
                                         size['width'], size['height'], 0, 0)
    layer = builder.objects[layer_id]
    layer['_anchorPoint'] = dict(owner['_anchorPoint'])
    ids = {builder.node_ids[child] for child in windows}
    siblings = owner['_children']
    index = next((i for i, ref in enumerate(siblings) if ref['__id__'] in ids), len(siblings) - 1)
    layer['_children'] = [ref for ref in siblings if ref['__id__'] in ids]
    for child in ids:
        builder.objects[child]['_parent'] = {'__id__': layer_id}
    siblings[:] = [ref for ref in siblings if ref['__id__'] not in ids and ref['__id__'] != layer_id]
    siblings.insert(index, {'__id__': layer_id})
    widget_id = builder._content_widget(layer_id)
    widget = builder.objects[widget_id]
    widget['alignMode'] = WIDGET_ALIGN_ALWAYS
    if scroll_layout is not None:
        # An explicit scroll list grows along its own axis.
        widget['_alignFlags'] = 13 if scroll_layout['_N$layoutType'] == 1 else 41
    options = builder.flex_row_grids.get(name, {}).get('_layoutOptions', {})
    if options.get('resize') == 1:
        # Stretch only the main axis. The layer measures the other axis and the
        # outer window follows it. Aligning both axes here would introduce a cycle.
        grows_down = options['start_axis'] == 0
        widget['_alignFlags'] = 40 if grows_down else 5
        offsets = (None, 0) if grows_down else (0, None)
        builder.size_anchors[name] = SizeAnchor(name, offsets, target_role='wnd-container-layout')
    layer['_components'].append({'__id__': widget_id})
    binding = builder.visual_bindings.setdefault(name, {})
    binding['windowLayout'] = dict(layer=layer_name, decorations=decorations, windows=windows,
                                    targetPaths={child: f'{layer_name}/{child}' for child in windows})
    builder.report['warnings'].append(dict(code='wnd_container_layout_layer', node=name, layer=layer_name,
        targetPaths=binding['windowLayout']['targetPaths'],
        reason='窗口子项移入排版层，脚本查找、父节点判断和动态添加窗口需使用新层级。'))
    return layer_id


def bind_window_layouts(builder):
    """Keep simple grids on the original node. Isolate decorations and exported masks."""
    contents = {obj['content']['__id__'] for obj in builder.objects
                if obj['__type__'] == 'cc.ScrollView' and obj.get('content')}
    for name, owner_id in builder.node_ids.items():
        cfg = builder.sections[name]
        flex = cfg.get('._WndType') == 'WndFlexContainer'
        if not flex and (cfg.get('._WndType') != 'WndContainer' or not _int(cfg.get('ContainerType'))):
            continue
        owner = builder.objects[owner_id]
        components = {builder.objects[r['__id__']]['__type__']: r for r in owner['_components']}
        existing = components.get('cc.Layout')
        if flex and not existing:
            continue  # A rejected Flex mapping must not fall through to WndContainer's Grid.
        layout = builder.objects[existing['__id__']] if existing else None
        windows, decorations = window_children(builder, name)
        # DX chooses a single node type, with Layout ahead of Mask. ScrollView
        # exports its own clip and projects the children of its content node.
        target = owner_id
        if decorations or ('cc.Mask' in components and owner_id not in contents):
            scroll_layout = layout if name not in builder.flex_row_grids else None
            target = _layout_layer(builder, name, owner_id, windows, decorations, scroll_layout)
        if existing:
            if target != owner_id:
                owner['_components'].remove(existing)
                layout['node'] = {'__id__': target}
                builder.objects[target]['_components'].append(existing)
            continue
        options, padding = _grid(builder, name, cfg, windows, owner)
        layout = builder._layout(name, target, {**cfg, **padding}, **options)
        builder.objects[target]['_components'].append({'__id__': layout})
