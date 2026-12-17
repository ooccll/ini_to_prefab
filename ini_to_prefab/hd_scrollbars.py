"""Bind authored legacy scrollbars to the installed HD ScrollView extension."""

import math
from collections import Counter, defaultdict
from copy import copy, deepcopy

from .button_image_layout import has_custom_button_image
from .core import _bool
from .hd_scroll_motion import _ini_int, _local_edge, _same, _transform_ok, scrollbar_motion
from .transforms import decompose, inverse, multiply


AXES = (
    ('VerScrollBar', 'vertical', 'ScrollButtonUp', 'ScrollButtonDown'),
    ('HorScrollBar', 'horizontal', 'ScrollButtonLeft', 'ScrollButtonRight'),
)
ARROW_FIELDS = ('decrementButton', 'incrementButton')
PROJECTING_TYPES = {'cc.ScrollView', 'cc.PageView', 'cc.EditBox', 'cc.MotionStreak',
                    'cc.TiledMap', 'dragonBones.ArmatureDisplay'}


def arrow_state_limitations(builder, names):
    # Authored state never cancels an explicit arrow reference. The installed
    # Creator scrollbar listens to node touches independently of Button state.
    return [f'{name}: 已保留按钮禁用属性和方向绑定；Creator 滚动条的节点触摸回调不检查 Button.interactable'
            for name in names if name and any(_bool(builder.sections[name].get(key))
                                               for key in ('ButtonDisable', 'Disable'))]


def _component_ids(builder, node_id, kind):
    return [ref['__id__'] for ref in builder.objects[node_id]['_components']
            if builder.objects[ref['__id__']]['__type__'] == kind]


def _parent(builder, node_id):
    return (builder.objects[node_id]['_parent'] or {}).get('__id__')


def _children(builder, node_id):
    return [ref['__id__'] for ref in builder.objects[node_id]['_children']]


def _projecting(builder, node_id):
    return any(builder.objects[ref['__id__']]['__type__'] in PROJECTING_TYPES
               for ref in builder.objects[node_id]['_components'])


def _protect_path(builder, node_id):
    name = builder.objects[node_id]['_name']
    parent = _parent(builder, node_id)
    if parent is None or not name or name in ('.', '..') or '/' in name or '\\' in name:
        raise ValueError('Control has no valid HD export path')
    if sum(builder.objects[child]['_name'] == name for child in _children(builder, parent)) != 1:
        raise ValueError('Control export path contains duplicate sibling names')
    return parent


def _control_path(builder, control, track, *, limitations=None):
    path = []
    node = control
    while node != track:
        if node is None:
            raise ValueError('Control is outside the track')
        path.append(builder.objects[node]['_name'])
        try:
            if _projecting(builder, node):
                raise ValueError('Control crosses a projected subtree')
            _protect_path(builder, node)
        except ValueError as exc:
            if limitations is None:
                raise
            limitations.append(f'{path[-1]} 保留 Creator 组件引用，HD 导出路径需要复核：{exc}')
        node = _parent(builder, node)
    return '/'.join(reversed(path))


def _within(builder, node, ancestor):
    while node is not None and node != ancestor:
        node = _parent(builder, node)
    return node == ancestor


def _source_arrow(builder, owner, raw):
    # KWndStation::SearchWindow recursively looks up window names ignoring case.
    if not raw:
        raise ValueError('未声明此方向按钮')
    matches = [name for name in builder._subtree_names(owner)
               if name.casefold() == raw.casefold()
               and builder.sections[name].get('._WndType', '').startswith('Wnd')]
    if len(matches) != 1 or builder.sections[matches[0]].get('._WndType') != 'WndButton':
        raise ValueError(f'Source direction button is missing, ambiguous or not a WndButton: {raw}')
    return matches[0]


def _button_component(builder, name):
    node = builder.node_ids[name]
    buttons = _component_ids(builder, node, 'cc.Button')
    if len(buttons) != 1 or builder.objects[buttons[0]].get('_enabled') is False:
        raise ValueError(f'Source control does not export one enabled cc.Button: {name}')
    return buttons[0]


def _source_thumb(builder, track):
    # LinkScroll calls BindSlideButton in source order. Each call replaces the
    # previous button, even when the editor's SlideBtn field is stale.
    children = [name for name in builder.children.get(track, ())
                if builder.sections[name].get('._WndType') == 'WndButton']
    if children:
        return children[-1]
    declared = builder.sections[track].get('SlideBtn')
    if declared in builder.node_ids and declared != track and declared in builder._subtree_names(track):
        return declared
    return None


def _inset_layout(builder, owner_id, content_id, content_name):
    """Find an existing Layout that can preserve the list's authored start in DX."""
    owner, content = (builder.objects[i] for i in (owner_id, content_id))
    top = _local_edge(content, owner, True)
    bottom = _local_edge(content, owner, True, leading=False)
    width = content['_contentSize']['width']
    height = content['_contentSize']['height']
    if (not all(math.isfinite(value) for value in (top, bottom, width, height))
            or top <= 0 or _same(top, 0) or (bottom < 0 and not _same(bottom, 0))
            or width <= 0 or height <= 0 or not _same(width, owner['_contentSize']['width'])
            or not _same(_local_edge(content, owner, False), 0)):
        return None
    cfg = builder.sections[content_name]
    position_keys = ('AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs')
    if (any(cfg.get(key) for key in position_keys) or _component_ids(builder, content_id, 'cc.Widget')
            or builder.size_anchors.get(content_name)
            or any(builder.objects[i].get('_type') != 0 for i in _component_ids(builder, content_id, 'cc.Mask'))):
        return None
    target = {'__id__': content_id}
    if any(obj.get('__type__') == 'cc.Widget' and obj.get('_enabled', True)
           and (obj.get('_target') == target or obj.get('sizeAnchorTarget') == target)
           for obj in builder.objects):
        return None
    layouts = _component_ids(builder, content_id, 'cc.Layout')
    if len(layouts) != 1:
        return None
    layout = builder.objects[layouts[0]]
    layout_type = layout.get('_N$layoutType')
    if (not layout.get('_enabled', True) or layout.get('_resize') != 0
            or layout.get('_N$verticalDirection') != 1 or layout_type not in (2, 3)
            or (layout_type == 3 and layout.get('_N$startAxis') != 0)):
        return None
    child_sizes = []
    for child_id in _children(builder, content_id):
        child = builder.objects[child_id]
        child_sizes.append(child['_contentSize'])
        if not child['_active']:
            continue
        edges = (_local_edge(child, content, True), _local_edge(child, content, True, leading=False))
        if (not _transform_ok(child) or _component_ids(builder, child_id, 'cc.Widget')
                or any(not math.isfinite(edge) or (edge < 0 and not _same(edge, 0)) for edge in edges)):
            return None
    # KGUI's left-to-right flow puts each oversized window on its own row.
    # Creator's horizontal Grid skips positioning windows wider than the available width.
    row_width_limit = max(width, width - layout['_N$paddingLeft'] - layout['_N$paddingRight'])
    grid_height = height - layout['_N$paddingTop'] - layout['_N$paddingBottom']
    spacing_y = layout['_N$spacingY']
    vertical_grid = (
        layout_type == 3 and _ini_int(cfg, 'ContainerType') == 1
        and not any(_ini_int(cfg, key) for key in ('HAlign', 'VAlign'))
        and bool(child_sizes) and spacing_y >= 0
        and all(math.isfinite(size['width']) and size['width'] > row_width_limit
                and size['height'] > 0 for size in child_sizes)
        and sum(size['height'] for size in child_sizes) + spacing_y * (len(child_sizes) - 1) <= grid_height
    )
    return {'layout': layouts[0], 'top': top, 'bottom': max(0, bottom), 'sourceHeight': height,
            'verticalGrid': vertical_grid}


def _apply_inset_layout(builder, candidate):
    inset = candidate['contentInset']
    content_id = candidate['contentId']
    content = builder.objects[content_id]
    owner = builder.objects[builder.node_ids[candidate['scroll']]]
    height = owner['_contentSize']['height']
    old_y = content['_trs']['array'][1]
    y = (content['_anchorPoint']['y'] - owner['_anchorPoint']['y']) * height
    content['_trs']['array'][1] = y
    content['_contentSize']['height'] = height
    for child_id in _children(builder, content_id):
        builder.objects[child_id]['_trs']['array'][1] += old_y - y
    layout = builder.objects[inset['layout']]
    layout['_layoutSize']['height'] = height
    layout['_N$paddingTop'] += inset['top']
    layout['_N$paddingBottom'] += inset['bottom']
    if inset['verticalGrid']:
        layout['_N$startAxis'] = 1  # cc.Layout.AxisDirection.VERTICAL
    content_name = builder.sections[candidate['scroll']]['ScrollContainer']
    arrangement = builder.visual_bindings.get(content_name, {}).get('layoutArrangement')
    if arrangement:
        arrangement['target']['start_axis'] = layout['_N$startAxis']
        for side in ('Top', 'Bottom'):
            arrangement['padding']['Padding' + side] = layout['_N$padding' + side]
    return {'top': inset['top'], 'bottom': inset['bottom'], 'sourceHeight': inset['sourceHeight'],
            'targetHeight': height}


def _resolve_axis(builder, owner, track, axis, arrow_keys):
    oid = builder.node_ids[owner]
    scrolls = _component_ids(builder, oid, 'cc.ScrollView')
    if len(scrolls) != 1:
        raise ValueError('无法定位唯一的 cc.ScrollView')
    sid = scrolls[0]
    bid = builder.node_ids.get(track)
    if bid is None or bid == oid or not _within(builder, bid, oid):
        raise ValueError('声明的轨道不存在或不属于此滚动框')
    content_id = (builder.objects[sid].get('_N$content') or {}).get('__id__')
    if content_id is None or _within(builder, content_id, bid):
        raise ValueError('无法区分轨道和滚动内容')
    limits = []
    thumb = _source_thumb(builder, track)
    tid = builder.node_ids.get(thumb)
    handles = _component_ids(builder, tid, 'cc.Button') if tid is not None else []
    field = 'handleButton'
    if not handles and tid is not None:
        tid = builder.sprite_targets.get(thumb, tid)
        handles = _component_ids(builder, tid, 'cc.Sprite')
        field = '_N$handle'
    handle = handles[0] if len(handles) == 1 else None
    path = None
    if handle is None:
        limits.append('没有可引用的滑块 Button 或 Sprite，保留轨道引用并停用滚动条组件，HD 导出保留滚动视口')
    else:
        path = _control_path(builder, tid, bid, limitations=limits)
    cfg = builder.sections[track]
    if bool(_ini_int(cfg, 'Type')) != (axis == 'vertical'):
        limits.append('轨道 Type 与声明方向不同，使用滚动框声明的方向')
    if cfg.get('._WndType') != 'WndNewScrollBar':
        limits.append('声明的轨道类型与 WndNewScrollBar 不同，按实际节点接线')
    if handle is not None and field == '_N$handle':
        limits.append('源滑块只提供 Sprite，Creator 可同步滑块位置，按钮交互需要 Button')
    arrows = []
    for key in arrow_keys:
        raw = builder.sections[owner].get(key)
        try:
            arrow = _source_arrow(builder, owner, raw)
            if arrow == thumb:
                raise ValueError('方向按钮与滑块引用相同')
        except ValueError as exc:
            arrow = None
            limits.append(f'{key}={raw or ""}: {exc}')
        arrows.append(arrow)
    return {'scroll': owner, 'axis': axis, 'arrowKeys': arrow_keys, 'arrows': arrows,
            'ownerId': oid, 'scrollId': sid, 'track': track, 'trackId': bid, 'thumb': thumb,
            'handle': handle, 'handleId': tid, 'handleField': field, 'handlePath': path,
            'limitations': limits}


def _linear(node):
    angle = math.radians(node['_eulerAngles']['z'])
    c, s = math.cos(angle), math.sin(angle)
    sx, sy = node['_trs']['array'][7:9]
    skew = math.tan(math.radians(node.get('_skewX', 0)))
    return c * sx, s * sx, c * sx * skew - s * sy, s * sx * skew + c * sy


def pin_scroll_layouts(builder):
    """Use the final scrollbar axes and Grid direction after inset normalization."""
    for scroll in builder.objects:
        if (scroll['__type__'] != 'cc.ScrollView' or not scroll.get('content')
                or scroll['vertical'] == scroll['horizontal']):
            continue
        owner = builder.objects[scroll['node']['__id__']]
        origin = owner.get('_migrationOrigin', {})
        name = origin.get('owner') if origin.get('role') == 'scroll-view' else origin.get('section')
        if builder.sections.get(name, {}).get('._WndType') != 'WndScroll':
            continue
        target, inferred = builder.scroll_content(name)
        content_id = scroll['content']['__id__']
        if inferred or builder.node_ids.get(target) != content_id:
            continue
        source = builder.sections[target]
        if source.get('._WndType') != 'WndContainer':
            continue
        layouts = _component_ids(builder, content_id, 'cc.Layout')
        if len(layouts) != 1:
            continue
        layout = builder.objects[layouts[0]]
        horizontal = scroll['horizontal']
        kind = _ini_int(source, 'ContainerType')
        if layout['_N$layoutType'] == 3:
            # Column-first grids measure width. Row-first grids measure height.
            if (layout['_N$startAxis'] != int(horizontal) or layout['_resize'] != 0
                    or kind not in (1, 2, 3, 4)):
                continue
        elif not (horizontal and layout['_N$layoutType'] == 1 and layout['_resize'] == 1):
            continue
        if horizontal:
            direction = layout['_N$horizontalDirection']
            if direction not in (0, 1):
                continue
            axis, dimension, index, anchor = 'x', 'width', 0, direction
        elif kind in (1, 3) and layout['_N$verticalDirection'] == 1:
            axis, dimension, index, anchor = 'y', 'height', 1, 1
        else:
            continue
        if layout['_N$layoutType'] == 3:
            layout['_resize'] = 1
            builder.visual_bindings[target]['layoutArrangement']['target']['resize'] = 1
        content = builder.objects[content_id]
        offset = (anchor - content['_anchorPoint'][axis]) * content['_contentSize'][dimension]
        content['_anchorPoint'][axis] = anchor
        # Preserve the rectangle and child positions even with a scaled or rotated pivot.
        a, b, c, d = _linear(content)
        dx, dy = (a, b) if horizontal else (c, d)
        content['_trs']['array'][0] += dx * offset
        content['_trs']['array'][1] += dy * offset
        for child_id in _children(builder, content_id):
            builder.objects[child_id]['_trs']['array'][index] -= offset


def _set_linear(node, matrix):
    theta, sx, sy, skew = decompose(matrix)
    node['_trs']['array'][5:9] = [math.sin(theta / 2), math.cos(theta / 2), sx, sy]
    node['_eulerAngles']['z'] = math.degrees(theta)
    node['_skewX'] = math.degrees(skew)


def _promote_track(builder, candidate):
    """HD exports a linked track as a direct child. Compose its original ancestor transforms."""
    track, owner = candidate['trackId'], candidate['ownerId']
    old_parent = _parent(builder, track)
    if old_parent == owner:
        return
    x = y = 0.
    matrix = (1., 0., 0., 1.)
    current = track
    node = builder.objects[track]
    while current != owner:
        ancestor = builder.objects[current]
        trs = ancestor['_trs']['array']
        linear = _linear(ancestor)
        a, b, u, v = linear
        x, y = trs[0] + a * x + u * y, trs[1] + b * x + v * y
        matrix = multiply(linear, matrix)
        if current != track:
            node['_active'] = node['_active'] and ancestor['_active']
            node['_opacity'] = round(node['_opacity'] * ancestor['_opacity'] / 255)
        current = _parent(builder, current)
    node['_trs']['array'][:2] = [x, y]
    _set_linear(node, matrix)
    for widget in _component_ids(builder, track, 'cc.Widget'):
        if not builder.objects[widget].get('_target'):
            builder.objects[widget]['_target'] = {'__id__': old_parent}
    ref = {'__id__': track}
    builder.objects[old_parent]['_children'].remove(ref)
    builder.objects[owner]['_children'].append(ref)
    node['_parent'] = {'__id__': owner}
    candidate['limitations'].append('轨道移至 ScrollView 直属层，保留初始变换和显隐；原父级的动态变换和裁剪由业务界面处理')


def _prepare_motion(builder, candidate):
    owner, axis = candidate['scroll'], candidate['axis']
    oid, bid = candidate['ownerId'], candidate['trackId']
    content_id = builder.objects[candidate['scrollId']]['_N$content']['__id__']
    cfg = builder.sections[owner]
    content_name = cfg.get('ScrollContainer')
    inset = None
    if (axis == 'vertical' and not cfg.get('HorScrollBar')
            and not _ini_int(builder.sections[candidate['track']], 'AutoResizeSlideButton')
            and builder.node_ids.get(content_name) == content_id and _parent(builder, content_id) == oid
            and builder.sections[content_name].get('._WndType') == 'WndContainer'
            and builder.visual_assets['hdCapabilities'].get('layoutArrangement')):
        inset = _inset_layout(builder, oid, content_id, content_name)
    attrs, limits = scrollbar_motion(builder, owner, candidate['track'], candidate['thumb'],
                                     vertical=axis == 'vertical', owner_id=oid, bar_id=bid,
                                     thumb_id=candidate['handleId'], content_id=content_id,
                                     normalize_inset=inset is not None)
    area = 'height' if axis == 'vertical' else 'width'
    no_overflow = builder.objects[content_id]['_contentSize'][area] <= builder.objects[oid]['_contentSize'][area]
    candidate.update(contentId=content_id, contentInset=inset, engine=attrs, noOverflow=no_overflow)
    candidate['limitations'].extend(limits)


def _activate_when_content_grows(builder, candidate, arrows):
    # KGUI hides the whole bar when content fits. An active authored bar lets
    # the native scrollbar manage overflow visibility and reappear on growth.
    if not candidate['noOverflow']:
        return
    names = [candidate['track'], *arrows]
    if candidate['thumb'] and _bool(builder.sections[candidate['track']].get('AutoHideSlideButton')):
        names.append(candidate['thumb'])
    for name in names:
        # Hidden-layout probes reveal controls to measure their geometry. Only
        # the default snapshot still tells us that the source hid this node.
        visibility = builder.base_visibility.get(name, {})
        if (visibility.get('blockingAncestor') == name and visibility.get('reason') == 'hidden-state'
                and not _bool(builder.sections[name].get('LockShowAndHide'))):
            builder.objects[builder.node_ids[name]]['_active'] = True


def _place_on_track(builder, candidate, arrow):
    owner = candidate['ownerId']
    track = candidate['trackId']
    arrow_node_id = builder.node_ids[arrow]
    if _within(builder, arrow_node_id, track):
        return _control_path(builder, arrow_node_id, track), False

    # Declared sibling arrows inherit track visibility, including locked tracks.
    if _protect_path(builder, arrow_node_id) != owner:
        raise ValueError('Control is outside the authored track and cannot be safely moved there')
    if any(builder.objects[c]['_name'] == arrow for c in _children(builder, track)):
        raise ValueError('Track already contains a control with this name')

    objects = builder.objects
    node, bar = objects[arrow_node_id], objects[track]
    local = inverse(_linear(bar))
    x, y = (node['_trs']['array'][i] - bar['_trs']['array'][i] for i in range(2))
    if local is None:
        candidate['limitations'].append(f'{arrow}: 轨道变换不可逆，方向按钮仅换算位置偏移')
        node['_trs']['array'][:2] = [x, y]
    else:
        a, b, c, d = local
        node['_trs']['array'][:2] = [a * x + c * y, b * x + d * y]
        _set_linear(node, multiply(local, _linear(node)))
    # Retain authored anchors relative to the same ScrollView if the old
    # Widget implicitly selected its parent. Generic Widgets are added later.
    for widget_id in _component_ids(builder, arrow_node_id, 'cc.Widget'):
        widget = objects[widget_id]
        if not widget.get('_target'):
            widget['_target'] = {'__id__': owner}
    ref = {'__id__': arrow_node_id}
    objects[owner]['_children'].remove(ref)
    node['_parent'] = {'__id__': track}
    return arrow, True


def _resize_thumb_image(builder, candidate):
    if candidate['handle'] is None or candidate['handleField'] != 'handleButton' or candidate['engine']['fixedHandleLength']:
        return
    thumb = candidate['thumb']
    cfg = builder.sections[thumb]
    if has_custom_button_image(cfg):
        return
    host_id = builder.node_ids[thumb]
    render_id = builder.sprite_targets.get(thumb)
    if render_id is None or render_id == host_id or not _component_ids(builder, render_id, 'cc.Sprite'):
        return
    render, host = builder.objects[render_id], builder.objects[host_id]
    if _component_ids(builder, render_id, 'cc.Widget') or not _transform_ok(render):
        candidate['limitations'].append('滑块贴图有独立变换或对齐设置，滑块自动缩放时保留贴图的初始尺寸')
        return

    vertical = candidate['axis'] == 'vertical'
    axis, dim = ('y', 'height') if vertical else ('x', 'width')
    image_size, host_size = (node['_contentSize'][dim] for node in (render, host))
    before = (render['_trs']['array'][int(vertical)] + host['_anchorPoint'][axis] * host_size
              - render['_anchorPoint'][axis] * image_size)
    after = host_size - image_size - before
    widget_id = builder._content_widget(render_id)
    widget = builder.objects[widget_id]
    widget['alignMode'] = 2  # cc.Widget.AlignMode.ALWAYS
    if vertical:
        widget.update(_alignFlags=5, _bottom=before, _top=after)
    else:
        widget.update(_alignFlags=40, _left=before, _right=after)
    render['_components'].append({'__id__': widget_id})
    candidate['limitations'].append('Creator 中滑块贴图随父节点缩放，HD 导出器只应用初始 Widget 布局')


def _bind(builder, candidate, arrow_uses):
    track, owner = candidate['track'], candidate['scroll']
    bid, sid = candidate['trackId'], candidate['scrollId']
    limitations = candidate['limitations']
    axis = candidate['axis']
    references = {}
    bound_arrows = []
    moved = set()
    owner_id = candidate['ownerId']
    owner_children = _children(builder, owner_id)
    component = {'__type__': 'cc.Scrollbar', '_name': '', '_objFlags': 0,
                 '_enabled': candidate['handle'] is not None, '_id': '', 'node': {'__id__': bid},
                 '_N$direction': int(axis == 'vertical'), '_scrollView': {'__id__': sid},
                 **candidate['engine']}
    if component['_enabled']:
        component[candidate['handleField']] = {'__id__': candidate['handle']}
        references[candidate['handleField']] = candidate['handlePath']
    if builder.objects[bid]['_opacity'] != 255:
        component['_opacity'] = builder.objects[bid]['_opacity']
    for key, field, arrow in zip(candidate['arrowKeys'], ARROW_FIELDS, candidate['arrows']):
        if not arrow:
            continue
        try:
            if arrow_uses[arrow] > 1:
                raise ValueError('Direction control is shared by multiple scrollbar slots')
            arrow_id = _button_component(builder, arrow)
            path, reparented = _place_on_track(builder, candidate, arrow)
        except ValueError as exc:
            limitations.append(f'{key}={arrow}: {exc}')
        else:
            component[field] = {'__id__': arrow_id}
            references[field] = path
            bound_arrows.append(arrow)
            limitations.extend(arrow_state_limitations(builder, [arrow]))
            arrow_node_id = builder.node_ids[arrow]
            if reparented:
                moved.add(arrow_node_id)
            size = builder.objects[arrow_node_id]['_contentSize']
            if min(size['width'], size['height']) <= 0:
                limitations.append(f'{key}={arrow}: Source direction button has an empty hit area')
    track_index = owner_children.index(bid)
    before = [i for i in owner_children[:track_index] if i in moved]
    after = [i for i in owner_children[track_index + 1:] if i in moved]
    if moved:
        children = builder.objects[bid]['_children']
        children[:0] = [{'__id__': i} for i in before]
        children.extend({'__id__': i} for i in after)
    _resize_thumb_image(builder, candidate)
    _activate_when_content_grows(builder, candidate, bound_arrows)
    cid = builder.add(component)
    builder.objects[bid]['_components'].append({'__id__': cid})
    scroll = builder.objects[sid]
    scroll['_N$' + axis + 'ScrollBar'] = {'__id__': cid}
    track_node = builder.objects[bid]
    if component['_enabled'] and track_node['_active'] and track_node['_opacity'] and not _bool(
            builder.sections[track].get('LockShowAndHide')):
        scroll['showScrollBar'] = True
    scroll[axis] = True
    other = next(entry for entry in AXES if entry[1] != axis)
    if not builder.sections[owner].get(other[0]):
        scroll[other[1]] = False
    binding = {'scroll': owner, 'direction': axis, 'thumb': candidate['thumb'],
               'interactionMapped': component['_enabled'] and candidate['handleField'] == 'handleButton', 'references': references,
               'sourceArrows': {key: arrow or builder.sections[owner].get(key)
                                for key, arrow in zip(candidate['arrowKeys'], candidate['arrows'])},
               **candidate['engine'], 'limitations': limitations}
    if structure := candidate.get('structure'):
        binding['handleViewport'] = {k: v for k, v in structure.items() if k not in ('ownerId', 'limitations')}
        binding['handleViewport']['targetPaths'] = dict(structure['targetPaths'])
        for arrow in bound_arrows:
            binding['handleViewport']['targetPaths'][arrow] = (
                structure['viewPath'] + '/' + track + '/' + references[
                    'decrementButton' if arrow == candidate['arrows'][0] else 'incrementButton'])
        limitations.extend(structure['limitations'])
    declared_thumb = builder.sections[track].get('SlideBtn')
    if declared_thumb and declared_thumb != candidate['thumb']:
        binding['sourceSlideBtn'] = declared_thumb
        if candidate['thumb']:
            limitations.append(f"INI SlideBtn={declared_thumb} 与 KGUI 实际绑定的直属按钮 {candidate['thumb']} 不同")
    if moved:
        binding['reparentedArrows'] = [{'node': builder.objects[i]['_name'], 'sourceParent': owner,
                                       'targetParent': track} for i in before + after]
    if candidate['contentInset']:
        binding['contentPadding'] = _apply_inset_layout(builder, candidate)
        if candidate['contentInset']['verticalGrid']:
            binding['contentStartAxis'] = 'VERTICAL'
            limitations.append('超宽条目采用纵向 Grid，动态插入的条目超出可用高度时，目标界面需调整滚动内容高度以保持单列')
        # Match the existing scripted scroll mapping. Creator otherwise cancels
        # touch movement on the linked thumb after crossing its drag threshold.
        scroll['cancelInnerEvents'] = False
        limitations.append('源裁剪区边距映射为随内容滚动的 Layout 留白，滚动中按外视口裁剪')
        limitations.append('Creator 保留滑块拖动事件，列表按钮的拖动后点击行为需实测')
        content_name = builder.sections[owner]['ScrollContainer']
        if _bool(builder.sections[content_name].get('AlphaShap')):
            limitations.append('旧滚动容器的三段渐隐遮罩保留为源配置，目标使用矩形裁剪')
        if builder.lua_referenced_sections.intersection((owner, content_name)):
            limitations.append('源 Lua 对滚动框和列表的尺寸控制需按目标 ScrollView 的内容尺寸处理')
    builder.visual_bindings.setdefault(track, {})['nativeScrollbar'] = binding
    if limitations:
        builder.report['warnings'].append({'code': 'native_scrollbar_partial', 'node': track,
                                          'scroll': owner, 'limitations': limitations})


def bind_hd_scrollbars(builder):
    from .hd_scroll_structure import normalize_handle_view, separate_fixed_children

    candidates = []
    uses = Counter()
    groups = defaultdict(list)
    by_owner = defaultdict(list)
    for owner, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'WndScroll':
            continue
        # A nested content Handle needs its own viewport even without a usable track.
        handle = builder.node_ids.get(cfg.get('ScrollHandle'))
        if handle is not None and _parent(builder, handle) != builder.node_ids[owner]:
            by_owner[owner] = []
        for field, axis, decrement, increment in AXES:
            track = cfg.get(field)
            if not track:
                continue
            try:
                if track not in builder.node_ids or not _within(builder, builder.node_ids[track], builder.node_ids[owner]):
                    matches = [name for name in builder._subtree_names(owner) if name.casefold() == track.casefold()]
                    if len(matches) == 1:
                        track = matches[0]
                candidate = _resolve_axis(builder, owner, track, axis, (decrement, increment))
            except ValueError as exc:
                builder.report['warnings'].append({'code': 'native_scrollbar_unmapped', 'node': track,
                                                   'scroll': owner, 'direction': axis, 'reason': str(exc)})
                continue
            groups[track].append(candidate)

    # One physical track can belong to one ScrollView axis. Prefer its nearest
    # declaring ancestor and, for a two-axis claim, the track's own direction.
    for track, claims in groups.items():
        owners = {row['ownerId'] for row in claims}
        parent = _parent(builder, claims[0]['trackId'])
        while parent not in owners:
            parent = _parent(builder, parent)
        direction = 'vertical' if _ini_int(builder.sections[track], 'Type') else 'horizontal'
        local = [row for row in claims if row['ownerId'] == parent]
        selected = next((row for row in local if row['axis'] == direction), local[0])
        by_owner[selected['scroll']].append(selected)
        for row in claims:
            if row is not selected:
                builder.report['warnings'].append({'code': 'native_scrollbar_unmapped', 'scroll': row['scroll'],
                    'node': track, 'direction': row['axis'],
                    'reason': f"同一轨道只能归属一个轴，已绑定 {selected['scroll']} / {selected['axis']}"})
    # Node IDs are allocated parent-first. Lift descendants before their
    # ancestors so a promoted track cannot carry another owner's track away.
    selected_tracks = [row for group in by_owner.values() for row in group]
    for row in sorted(selected_tracks, key=lambda r: r['trackId'], reverse=True):
        _promote_track(builder, row)
        uses.update(arrow for arrow in row['arrows'] if arrow)
    for owner, group in by_owner.items():
        trial = copy(builder)
        trial.objects = deepcopy(builder.objects)
        try:
            structure = normalize_handle_view(trial, owner, group, uses)
        except ValueError as exc:
            structure = None
            for row in group:
                row['limitations'].append(f'保留源内容层级和滚动引用：{exc}')
        if structure:
            builder.objects[:] = trial.objects
            builder.report['warnings'][:] = [w for w in builder.report['warnings']
                if not (w.get('code') == 'scroll_nested_viewport_review' and w.get('node') == owner)]
            if not group:
                builder.visual_bindings.setdefault(owner, {})['handleViewport'] = {
                    k: v for k, v in structure.items() if k != 'ownerId'}
                builder.report['warnings'].append({'code': 'scroll_viewport_layer', 'node': owner,
                    'targetPaths': structure['targetPaths'], 'limitations': structure['limitations']})
        for row in group:
            if structure:
                row.update(ownerId=structure['ownerId'], structure=structure)
            _prepare_motion(builder, row)
            candidates.append(row)
    for row in candidates:
        _bind(builder, row, uses)
    separate_fixed_children(builder)
