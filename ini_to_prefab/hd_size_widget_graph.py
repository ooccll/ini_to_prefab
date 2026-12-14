"""Bind Widget size following after Prefab nodes and positioning are finalized."""

from collections import defaultdict, deque
import math
from typing import NamedTuple

from .hd_size_anchor import MAX_FLOAT32, warn_size_anchor
from .node_identity import source_node_ids
from .hd_widget_graph import (WIDGET_ALIGN_ALWAYS, _axis_mask, _children, _export_nodes, _parent, _path,
                              _source_components, _stretch_mask, ensure_widget)


X, Y, WIDTH, HEIGHT = 1, 2, 4, 8
POSITION, SIZE = X | Y, WIDTH | HEIGHT
LAYOUT = 0
AXES = ((WIDTH, 'width'), (HEIGHT, 'height'))


class _LayoutFields(NamedTuple):
    container_read: int
    container_write: int
    child_read: int
    child_write: int


def _enabled(components, node, component_type):
    component = components.get(node, {}).get(component_type)
    return component if component and component.get('_enabled', True) else None


def _layout_fields(layout, *, disable_autosize=False):
    # Field dependencies from the HD WidgetManager's getLayoutFields.
    kind = layout.get('_N$layoutType', 0)
    resize = 0 if disable_autosize else layout.get('_resize', 0)
    if kind == 0:
        return _LayoutFields(0, SIZE, POSITION | SIZE, 0) if resize == 1 else _LayoutFields(0, 0, 0, 0)
    if kind == 4:
        return _LayoutFields(WIDTH if resize == 1 else SIZE, HEIGHT if resize == 1 else 0, SIZE, POSITION)
    size = {1: WIDTH, 2: HEIGHT, 3: SIZE}[kind]
    position = size >> 2
    if resize == 1:
        container_read = (HEIGHT if layout.get('_N$startAxis') else WIDTH) if kind == 3 else 0
        return _LayoutFields(container_read, size & ~container_read, size, position)
    if resize == 2:
        return _LayoutFields(size, 0, 0, position | size)
    return _LayoutFields(size, 0, size, position)


def _layouts(components):
    return {node: _layout_fields(layout) for node in components
            if (layout := _enabled(components, node, 'cc.Layout'))}


def _positions(objects, components):
    links = {}
    for node in components:
        widget = _enabled(components, node, 'cc.Widget')
        parent = _parent(objects, node)
        if widget and (flags := widget.get('_alignFlags', 0)):
            fullscreen = widget.get('_N$targetType') == 1
            target = None if fullscreen else (widget.get('_target') or {}).get('__id__', parent)
            if fullscreen or (target in components and target != node):
                links[node] = (target, _axis_mask(flags), _stretch_mask(flags) << 2)
    return links


def _size_dependencies(objects, layouts, positions, sizes, inline_sizes):
    def writers(reader, node, fields):
        if node in positions:
            _, position, stretch = positions[node]
            if fields & (position | stretch):
                yield node, POSITION
        for axis, _ in AXES:
            if fields & axis and (node, axis) in sizes:
                yield node, axis
        if node in layouts and fields & layouts[node].container_write:
            yield node, LAYOUT
        if node is not None:
            parent = _parent(objects, node)
            # DX WidgetManager orders an external reader after its target's Wrap.
            # A sibling in the same flow reads the Label directly.
            inline = node in inline_sizes and fields & SIZE and _parent(objects, reader) != parent
            if parent in layouts and (fields & layouts[parent].child_write or inline):
                yield parent, LAYOUT

    def dependencies(node, task):
        if task in (WIDTH, HEIGHT):
            yield from writers(node, sizes[node, task], task)
        elif task == LAYOUT:
            layout = layouts[node]
            yield from writers(node, node, layout.container_read)
            if not layout.child_read:
                return
            children = deque(_children(objects, node))
            while children:
                child = children.popleft()
                if objects[child].get('_active', True):
                    yield from writers(node, child, layout.child_read)
                    # Layout.Type.NONE with CONTAINER measures all descendants.
                    if layout.child_read & POSITION:
                        children.extend(_children(objects, child))
        else:
            target, position, stretch = positions[node]
            if target in positions and positions[target][0] == node:
                yield target, POSITION
            source_path, target_path = _path(objects, node, target)
            yield from writers(node, node, (position << 2) & ~stretch)
            yield from writers(node, target, position << 2)
            # Cross-node alignment already checks for untransformed paths.
            for part in source_path + target_path:
                if part != node:
                    yield from writers(node, part, position if target_path else POSITION)

    graph = {}
    pending = deque(sizes)
    while pending:
        task = pending.popleft()
        if task not in graph:
            graph[task] = set(dependencies(*task)) - {task}
            pending.extend(graph[task] - graph.keys())
    return graph


def _dependency_finish_order(graph):
    visited = set()
    for start in graph:
        pending = [(start, False)]
        while pending:
            task, finished = pending.pop()
            if finished:
                yield task
            elif task not in visited:
                visited.add(task)
                pending.append((task, True))
                pending.extend((other, False) for other in graph[task])


def _cycle_blocked_axes(objects, layouts, positions, sizes, inline_sizes):
    graph = _size_dependencies(objects, layouts, positions, sizes, inline_sizes)
    followers = defaultdict(set)
    for task, deps in graph.items():
        for dep in deps:
            followers[dep].add(task)

    # Walk reverse dependencies in DFS finish order to identify strongly
    # connected groups. A size following a blocked group can read the
    # static size left there when the cyclic bindings are discarded.
    assigned, blocked = set(), set()
    for start in reversed(list(_dependency_finish_order(graph))):
        group, pending = set(), [start]
        while pending:
            task = pending.pop()
            if task not in assigned:
                assigned.add(task)
                group.add(task)
                pending.extend(followers[task])
        if len(group) > 1:
            blocked.update(group.intersection(sizes))
    return blocked


def _axis_conflicts(objects, components, layouts, positions, handle_autosizes):
    conflicts = defaultdict(dict)

    def block(node, mask, reason):
        for axis, _ in AXES:
            if mask & axis:
                conflicts[node][axis] = reason

    for node in components:
        if node in layouts and node not in handle_autosizes:
            block(node, layouts[node].container_write, '节点尺寸由自身 Layout 的容器自适应控制')
        parent = _parent(objects, node)
        if parent in layouts:
            block(node, layouts[parent].child_write, '节点尺寸由父 Layout 的子项缩放控制')
        if node in positions:
            block(node, positions[node][2], '同一轴已有 Widget 双边拉伸')
        label = _enabled(components, node, 'cc.Label')
        if label:
            overflow = label.get('_N$overflow', label.get('_overflow', 0))
            auto_size = {0: SIZE, 3: HEIGHT, 5: WIDTH}.get(overflow, 0)
            block(node, auto_size, '节点尺寸由 Label 自动测量')
        scrollbar = _enabled(components, node, 'cc.Scrollbar')
        if scrollbar and not scrollbar.get('fixedHandleLength'):
            handle = scrollbar.get('handleButton') or scrollbar.get('_N$handle')
            if handle:
                thumb = objects[handle['__id__']]['node']['__id__']
                mask = HEIGHT if scrollbar.get('_N$direction', 0) else WIDTH
                block(thumb, mask, '滑块尺寸由 Scrollbar 按滚动比例控制')
    return conflicts


def _fullscreen_size_axes(objects, owner):
    # KGUI assigns client width/height in local units. DX projects the viewport
    # into parent space and divides by the owner's scale on each requested axis.
    ancestors, _ = _path(objects, owner, None)
    scales = [abs(scale) for scale in objects[owner]['_trs']['array'][7:9]]
    for node in ancestors:
        parent = objects[node]
        trs = parent['_trs']['array']
        if (trs[3:7] != [0, 0, 0, 1] or parent.get('_skewX') or parent.get('_skewY')
                or not all(math.isfinite(v) and v != 0 for v in trs[7:10])):
            return 0
        for axis in range(2):
            scales[axis] *= abs(trs[7 + axis])
    return sum(mask for scale, (mask, _) in zip(scales, AXES) if math.isclose(scale, 1.0))


def bind_size_widgets(objects, sections, report, specs):
    if not specs:
        return
    root = objects[0]['data']['__id__']
    names = source_node_ids(objects)
    rows = {row['node']: row for row in report.get('positioning', {}).get('nodes', ())}
    components = _source_components(objects)
    export_counts, _ = _export_nodes(objects, components, root)
    scroll_contents = {(scroll.get('_N$content') or scroll.get('content') or {}).get('__id__')
                       for refs in components.values()
                       if (scroll := refs.get('cc.ScrollView') or refs.get('cc.PageView'))}
    layouts = _layouts(components)
    inline_sizes = {child for parent in layouts if components[parent]['cc.Layout'].get('_N$layoutType') == 4
                    for child in _children(objects, parent) if objects[child].get('_active', True)
                    and (label := _enabled(components, child, 'cc.Label')) and label.get('_string')
                    and label.get('_N$overflow', 0) == 0 and label.get('_writingMode', 0) == 0}
    positions = _positions(objects, components)
    handle_autosizes = {}
    for name in specs:
        owner = names.get(name)
        if sections[name].get('._WndType') == 'Handle' and owner in layouts:
            layout = components[owner]['cc.Layout']
            if layout.get('_resize') == 1:
                handle_autosizes[owner] = layout
    conflicts = _axis_conflicts(objects, components, layouts, positions, handle_autosizes)
    sizes = {}
    for name, spec in specs.items():
        owner, target = names.get(name), names.get(spec.target)
        if spec.target_role and target is not None:
            target = next((child for child in _children(objects, target)
                           if objects[child].get('_migrationOrigin', {}).get('role') == spec.target_role), None)
        fullscreen = spec.target is None
        if owner is None or (not fullscreen and target is None):
            reason = '尺寸关联的源节点或目标节点在结构精简后不可用'
        elif owner == target:
            reason = '尺寸目标不能是节点自身'
        elif export_counts[owner] != 1 or (not fullscreen and export_counts[target] != 1):
            reason = '尺寸关联的源节点或目标节点未唯一导出'
        elif owner in scroll_contents:
            reason = 'ScrollView 内容节点由导出器投影为内部容器，无法导出其 Widget'
        else:
            reason = None
        if reason:
            warn_size_anchor(report, name, sections[name], reason, target=spec.target or 'client')
            continue
        equivalent_axes = _fullscreen_size_axes(objects, owner) if fullscreen else SIZE
        for (axis, field), offset in zip(AXES, spec.offsets):
            if offset is None:
                continue
            reason = conflicts[owner].get(axis)
            if not equivalent_axes & axis:
                reason = '全屏尺寸经过节点变换后与源客户区尺寸不一致'
            # The runtime supplies the viewport span. Only node targets have a design size here.
            target_size = 0 if fullscreen else objects[target]['_contentSize'][field]
            if reason is None and (not 0 <= target_size <= MAX_FLOAT32 or
                                   not math.isfinite(target_size + offset) or target_size + offset > MAX_FLOAT32):
                reason = '目标尺寸或关联结果超过可导出的范围'
            if reason:
                warn_size_anchor(report, name, sections[name], reason, target=spec.target or 'client', axes=[field])
            else:
                sizes[owner, axis] = target

    # Legacy KItemHandle::SetSize disables AutoSize. Only model that change
    # for Handles with a surviving binding. A rejected Handle restores the
    # original container sizing and can expose another dependency cycle.
    without_autosize = {node: _layout_fields(layout, disable_autosize=True)
                        for node, layout in handle_autosizes.items()}
    blocked = set()
    while sizes:
        active_layouts = layouts | {node: without_autosize[node] for node, _ in sizes if node in without_autosize}
        cyclic = _cycle_blocked_axes(objects, active_layouts, positions, sizes, inline_sizes)
        if not cyclic:
            break
        blocked.update(cyclic)
        for task in cyclic:
            del sizes[task]
    for name, spec in specs.items():
        owner = names.get(name)
        offsets = {}
        for (axis, field), offset in zip(AXES, spec.offsets):
            if (owner, axis) in blocked:
                warn_size_anchor(report, name, sections[name], 'Widget 或 Layout 尺寸依赖形成循环',
                                 target=spec.target or 'client', axes=[field])
            elif (owner, axis) in sizes:
                offsets[field] = offset
        if not offsets:
            continue
        attrs = {'width': 'width' in offsets, 'height': 'height' in offsets,
                 'widthOffset': offsets.get('width', 0), 'heightOffset': offsets.get('height', 0)}
        widget = ensure_widget(objects, owner, components[owner].get('cc.Widget'))
        target_id = sizes[owner, WIDTH if attrs['width'] else HEIGHT]
        target = None if target_id is None else {'__id__': target_id}
        widget.update(_enabled=True, alignMode=WIDGET_ALIGN_ALWAYS, sizeAnchorTarget=target,
                      sizeAnchorWidth=attrs['width'], sizeAnchorHeight=attrs['height'],
                      sizeAnchorWidthOffset=attrs['widthOffset'], sizeAnchorHeightOffset=attrs['heightOffset'])
        if spec.target is None:
            widget['_N$sizeAnchorTargetType'] = 1
            attrs['targetType'] = 'Fullscreen'
        if owner in handle_autosizes:
            handle_autosizes[owner]['_resize'] = 0
        for child in _children(objects, owner):
            if (objects[child].get('_migrationOrigin', {}).get('kind') == 'internal' and
                    positions.get(child, (None,))[0] == owner):
                components[child]['cc.Widget']['alignMode'] = WIDGET_ALIGN_ALWAYS
        if name in rows:
            path = f"{spec.target}/{objects[target_id]['_name']}" if spec.target_role else spec.target or 'client'
            rows[name].update(alignMode=WIDGET_ALIGN_ALWAYS, sizeAnchor={'target': path, **attrs})
