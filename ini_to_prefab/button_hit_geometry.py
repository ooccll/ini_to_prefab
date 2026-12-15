"""Keep KGUI dummy button hit bounds independent from its visual subtree."""

import math
from collections import defaultdict
from typing import NamedTuple

from .hd_size_anchor import MAX_FLOAT32
from .item_events import HANDLE_EVENT_OWNERS, MOUSE_EVENT_AREA, event_mask
from .layout import rect_geometry
from .node_identity import source_node_ids, source_section
from .transforms import multiply


WIDGET_MARGINS = ((8, 'Left', 1), (32, 'Right', -1), (16, 'HorizontalCenter', 1),
                  (4, 'Bottom', 1), (1, 'Top', -1), (2, 'VerticalCenter', 1))


class _Rect(NamedTuple):
    left: float
    bottom: float
    width: float
    height: float

    def center(self):
        return self.left + self.width / 2, self.bottom + self.height / 2

    def edges(self):
        x, y = self.center()
        return self.left, self.left + self.width, x, self.bottom, self.bottom + self.height, y


def handle_hit_areas(sections):
    from .core import _bool

    areas = defaultdict(list)
    for name, cfg in sections.items():
        parent = cfg.get('._Parent')
        owner = sections.get(parent, {})
        if (cfg.get('._WndType') == 'Handle' and owner.get('._WndType') in HANDLE_EVENT_OWNERS
                and _bool(owner.get('DummyWnd')) and event_mask(cfg.get('EventID')) & MOUSE_EVENT_AREA):
            areas[parent].append(name)
    return areas


def _rect(node):
    width, height = (node['_contentSize'][key] for key in ('width', 'height'))
    anchor = node['_anchorPoint']
    return _Rect(-anchor['x'] * width, -anchor['y'] * height, width, height)


def _linear_transform(node):
    sx, sy = node['_trs']['array'][7:9]
    rotation = node['_eulerAngles']['z']
    skew_x, skew_y = node.get('_skewX', 0), node.get('_skewY', 0)
    angle = math.radians(rotation)
    skew_x = math.tan(math.radians(skew_x))
    skew_y = math.tan(math.radians(skew_y))
    cosine, sine = math.cos(angle), math.sin(angle)
    return multiply((cosine * sx, sine * sx, -sine * sy, cosine * sy), (1, skew_y, skew_x, 1))


def _handle_bounds(node):
    rect = _rect(node)
    if min(rect.width, rect.height) <= 0:
        raise ValueError('Handle 的命中矩形无有效尺寸或偏移')
    if node.get('_is3DNode'):
        raise ValueError('Handle 的独立变换无法用按钮自身的矩形表示')

    x, y = node['_trs']['array'][:2]
    a, b, c, d = _linear_transform(node)
    if not all(math.isfinite(value) for value in (x, y, a, b, c, d)):
        raise ValueError('Handle 的命中矩形无有效尺寸或偏移')
    # KGUI tests the inverse of the Handle's world transform. Snap only the
    # off-axis terms of a quarter-turn within the legacy float's precision.
    if abs(b) <= 1e-7 * abs(a) and abs(c) <= 1e-7 * abs(d):
        b = c = 0
    elif abs(a) <= 1e-7 * abs(b) and abs(d) <= 1e-7 * abs(c):
        a = d = 0
    else:
        raise ValueError('Handle 的独立变换无法用按钮自身的矩形表示')
    left, right, _, bottom, top, _ = rect.edges()
    corners = [(x + a * u + c * v, y + b * u + d * v)
               for u in (left, right) for v in (bottom, top)]
    xs, ys = zip(*corners)
    return _Rect(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _widget_owner_edges(node, bounds):
    # CCWidgetManager uses the absolute scale and reverses the anchor on
    # an axis with negative scale. Its owner-size calculation ignores rotation.
    sx, sy = node['_trs']['array'][7:9]
    left, right, _, bottom, top, _ = bounds.edges()
    x0, x1 = sorted((left * sx, right * sx))
    y0, y1 = sorted((bottom * sy, top * sy))
    return _Rect(x0, y0, x1 - x0, y1 - y0).edges()


def _enabled(components, node, kind):
    component = components.get(node, {}).get(kind)
    return component if component and component.get('_enabled', True) else None


def _hit_rect(objects, components, button, handle, controlled):
    if handle is None or objects[handle].get('_parent') != {'__id__': button}:
        raise ValueError('直属 Handle 在目标布局中不可用')
    node = objects[handle]
    if objects[button]['_active'] and not node['_active']:
        raise ValueError('按钮显示时直属 Handle 隐藏')
    bounds = _handle_bounds(node)
    if min(bounds.width, bounds.height) <= 0 or not all(abs(v) <= MAX_FLOAT32 for v in bounds + bounds.edges()):
        raise ValueError('Handle 的命中矩形无有效尺寸或偏移')
    if bounds == _rect(objects[button]):
        return bounds
    parent = (objects[button].get('_parent') or {}).get('__id__')
    if _enabled(components, parent, 'cc.Layout') or _enabled(components, button, 'cc.Layout'):
        raise ValueError('修改按钮矩形会改变 Layout 的子节点位置')
    if _enabled(components, button, 'cc.Mask'):
        raise ValueError('修改按钮矩形会改变其子节点的裁剪区域')
    if button in controlled or objects[button].get('_migrationOrigin', {}).get('scriptScrollPosition'):
        raise ValueError('按钮尺寸或位置由滚动组件控制')
    widget = _enabled(components, button, 'cc.Widget') or {}
    target = None if widget.get('_N$targetType') == 1 else (widget.get('_target') or {}).get('__id__', parent)
    if (target != parent and widget.get('_alignFlags') and
            objects[button]['_trs']['array'][7:9] != [1, 1]):
        raise ValueError('缩放按钮使用非直属父节点的 Widget，有效边距无法静态补偿')
    return bounds


def _center_hit_area(objects, components, button, bounds, records):
    # The hit center is local to the old pivot. Only the button translation
    # passes through its linear transform. Children use the inverse local shift.
    node = objects[button]
    dx, dy = bounds.center()
    a, b, c, d = _linear_transform(node)
    shifts = [(button, a * dx + c * dy, b * dx + d * dy)]
    shifts.extend((ref['__id__'], -dx, -dy) for ref in node['_children'])
    for index, tx, ty in shifts:
        x, y = objects[index]['_trs']['array'][:2]
        if not (abs(x + tx) <= MAX_FLOAT32 and abs(y + ty) <= MAX_FLOAT32):
            raise ValueError('点击区域居中后的节点位置超出可导出范围')
    node['_contentSize'].update(width=bounds.width, height=bounds.height)
    node['_anchorPoint'].update(x=0.5, y=0.5)
    for index, tx, ty in shifts:
        position = objects[index]['_trs']['array']
        position[0] += tx
        position[1] += ty
        # A Widget targeting its own descendant substitutes the design-time
        # origin when projecting the target, even after layout has run.
        widget = components.get(index, {}).get('cc.Widget', {})
        if baseline := widget.get('_descendantBaseline'):
            baseline['x'] += tx
            baseline['y'] += ty
            record = records.get(source_section(objects[index]), {})
            if 'descendantBaseline' in record:
                record['descendantBaseline'] = dict(baseline)


def _rebase_widget_margins(widget, owner_delta, target_delta, before_size, after_size, record):
    # Align the same node origins after either end of a Widget changes bounds.
    # CCWidget uses positive inward offsets on the right and top edges.
    for index, (flag, field, sign) in enumerate(WIDGET_MARGINS):
        if not widget['_alignFlags'] & flag:
            continue
        name = field[0].lower() + field[1:]
        key = '_' + name
        absolute = '_isAbs' + field
        correction = sign * (owner_delta[index] - target_delta[index])
        if widget.get(absolute, True):
            widget[key] = widget.get(key, 0) + correction
        elif before_size and after_size:
            # Relative offsets are fractions of the target width or height.
            axis = index // 3
            offset = widget.get(key, 0) * before_size[axis] + correction
            if after_size[axis] > 0:
                widget[key] = offset / after_size[axis]
            else:
                widget[absolute] = True
                widget[key] = offset
        if name in record:
            record[name] = widget[key]


def _rebase_widgets(objects, changed, records):
    edge_deltas = {node: tuple(new - old for old, new in zip(before.edges(), after.edges()))
                   for node, (before, after) in changed.items()}
    widget_owner_deltas = {node: tuple(new - old for old, new in zip(
        _widget_owner_edges(objects[node], before), _widget_owner_edges(objects[node], after)))
        for node, (before, after) in changed.items()}
    for widget in objects:
        if widget.get('__type__') != 'cc.Widget':
            continue
        owner = widget['node']['__id__']
        target = (widget.get('_target') or objects[owner].get('_parent') or {}).get('__id__')
        if widget.get('_N$targetType') == 1:
            target = None
        source = changed.get(owner)
        destination = changed.get(target)
        record = records.get(source_section(objects[owner]), {})
        if source or destination:
            target_size = objects[target]['_contentSize'] if target is not None else None
            after_size = (target_size['width'], target_size['height']) if target_size else None
            before_size = destination[0][2:] if destination else after_size
            _rebase_widget_margins(widget, widget_owner_deltas.get(owner, (0,) * 6),
                                   edge_deltas.get(target, (0,) * 6), before_size, after_size, record)
        if source:
            for field, value in zip(('Width', 'Height'), source[1][2:]):
                widget['_original' + field] = value
                if baseline := widget.get('_descendantBaseline'):
                    baseline[field.lower()] = value
            if widget.get('_descendantBaseline') and 'descendantBaseline' in record:
                record['descendantBaseline'] = dict(widget['_descendantBaseline'])
        size_target = (widget.get('sizeAnchorTarget') or {}).get('__id__')
        size_change = changed.get(size_target)
        if source or size_change:
            for axis, field in enumerate(('Width', 'Height'), start=2):
                if widget.get('sizeAnchor' + field):
                    source_delta_size = source[1][axis] - source[0][axis] if source else 0
                    target_delta_size = size_change[1][axis] - size_change[0][axis] if size_change else 0
                    key = 'sizeAnchor' + field + 'Offset'
                    widget[key] += source_delta_size - target_delta_size
                    if 'sizeAnchor' in record:
                        record['sizeAnchor'][field.lower() + 'Offset'] = widget[key]


def bind_handle_hit_areas(objects, builder):
    areas = handle_hit_areas(builder.sections)
    if not areas:
        return {}

    from .hd_widget_graph import _export_nodes, _source_components

    nodes = source_node_ids(objects)
    components = _source_components(objects)
    counts, projected = _export_nodes(objects, components, objects[0]['data']['__id__'])
    controlled = set()
    for node in components:
        if scrollbar := _enabled(components, node, 'cc.Scrollbar'):
            ref = scrollbar.get('handleButton') or scrollbar.get('_N$handle')
            if ref:
                owner_id = objects[ref['__id__']]['node']['__id__']
                owner = objects[owner_id]
                # A native scrollbar handle may be a Sprite on the button's visual child.
                if owner.get('_migrationOrigin', {}).get('kind') == 'internal':
                    owner_id = (owner.get('_parent') or {}).get('__id__')
                controlled.add(owner_id)

    records = {record['node']: record for record in builder.report.get('positioning', {}).get('nodes', [])}
    changed, mapped = {}, {}
    for name, handles in areas.items():
        button = nodes.get(name)
        binding = {'sourceHandles': {handle: event_mask(builder.sections[handle].get('EventID')) for handle in handles},
                   'mapped': False}
        builder.visual_bindings.setdefault(name, {})['handleHitArea'] = binding
        try:
            if len(handles) != 1:
                raise ValueError('哑窗口有多个直属鼠标事件区域，无法唯一映射')
            control_type = HANDLE_EVENT_OWNERS[builder.sections[name]['._WndType']]
            if (not _enabled(components, button, control_type) or counts[button] != 1
                    or projected.get(button) == button):
                raise ValueError(f'控件在目标布局中未唯一导出为 {control_type}')
            handle = handles[0]
            node = objects[button]
            original = _rect(node)
            bounds = _hit_rect(objects, components, button, nodes.get(handle), controlled)
            _center_hit_area(objects, components, button, bounds, records)
        except ValueError as exc:
            for handle in handles:
                item_events = builder.visual_bindings.get(handle, {}).get('itemEvents')
                if item_events:
                    item_events['unsupportedMask'] |= MOUSE_EVENT_AREA
            binding['reason'] = str(exc)
            builder.report['warnings'].append({'code': 'button_handle_hit_area_static', 'node': name, **binding})
            continue

        mapped[button] = name
        # Widget margins depend on edge movement in the original coordinate
        # system, independent of the new anchor used to serialize that rectangle.
        if original != bounds:
            changed[button] = (original, bounds)
        binding.update(mapped=True, handle=handle, coordinateSpace='source-button-local-y-up',
                       buttonRect=original._asdict(), hitRect=bounds._asdict())
        item_events = builder.visual_bindings.get(handle, {}).get('itemEvents')
        if item_events:
            item_events['mappedTo'] = name
        if name in records and 'anchorPoint' in records[name]:
            records[name]['anchorPoint'] = dict(node['_anchorPoint'])

        handle_layout = _enabled(components, nodes[handle], 'cc.Layout') or {}
        handle_cfg = builder.sections[handle]
        if (handle_layout.get('_resize') == 1 or
                any(handle_cfg.get(field) for field in ('StretchAnchorDst', 'StretchAnchorArgs'))):
            builder.report['warnings'].append({'code': 'button_handle_hit_area_dynamic', 'node': name, 'handle': handle,
                'reason': '点击区域采用转换时的 Handle 矩形，Handle 动态改变宽高时需复核。'})
        if handle_cfg.get('AreaFile'):
            builder.report['warnings'].append({'code': 'button_handle_hit_area_rectangular', 'node': name, 'handle': handle,
                'source': handle_cfg['AreaFile'], 'reason': '保留 Handle 的矩形点击区域和源命中位图路径。'})
    if changed:
        _rebase_widgets(objects, changed, records)
    return _effective_geometry(objects, mapped, changed, builder.layout_facts)


def _effective_geometry(objects, mapped, changed, layout):
    # Nested buttons may have moved again when their parent was centered.
    effective = {}
    facts = (layout or {}).get('nodes', {})
    for button, name in mapped.items():
        node = objects[button]
        size = node['_contentSize']
        effective[name] = [size['width'], size['height'], *node['_trs']['array'][:2]]
        if button not in changed:
            continue
        before, after = changed[button]
        old_x, old_y = before.center()
        new_x, new_y = after.center()
        for ref in node['_children']:
            child = ref['__id__']
            section = source_section(objects[child])
            if child not in mapped and section in facts and (geometry := rect_geometry(facts[section])):
                w, h, x, y = geometry
                effective[section] = [w, h, x + old_x - new_x, y + old_y - new_y]
    return effective
