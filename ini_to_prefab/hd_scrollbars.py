"""Bind authored legacy scrollbars to the installed HD ScrollView extension."""

import math
from collections import Counter
from copy import copy, deepcopy

from .button_image_layout import has_custom_button_image
from .core import _bool
from .hd_scroll_motion import _ini_int, _local_edge, _same, _transform_ok, scrollbar_motion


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


def _control_path(builder, control, track):
    path = []
    node = control
    while node != track:
        if node is None or _projecting(builder, node):
            raise ValueError('Control is outside the track or crosses a projected subtree')
        path.append(builder.objects[node]['_name'])
        node = _protect_path(builder, node)
    return '/'.join(reversed(path))


def _within(builder, node, ancestor):
    while node is not None and node != ancestor:
        node = _parent(builder, node)
    return node == ancestor


def _source_arrow(builder, owner, raw):
    # KWndStation::SearchWindow recursively looks up window names ignoring case.
    if not raw:
        raise ValueError('Source KWndScroll needs both direction buttons')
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
    # LinkScroll binds a directly parented WndButton, with the last match
    # replacing earlier ones. Require a unique button rather than infer order
    # across authored controls. KGUI does not use SlideBtn to choose it.
    children = [name for name in builder.children.get(track, ())
                if builder.sections[name].get('._WndType') == 'WndButton']
    if len(children) != 1:
        raise ValueError('Track must have one unambiguous direct WndButton thumb')
    return children[0]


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
    return {'top': inset['top'], 'bottom': inset['bottom'], 'sourceHeight': inset['sourceHeight'],
            'targetHeight': height}


def _candidate(builder, owner, track, axis, arrow_keys, *, owner_id=None):
    owner_cfg = builder.sections[owner]
    if owner_cfg.get('._WndType') != 'WndScroll':
        raise ValueError('Declared track owner is not a source WndScroll')
    oid = builder.node_ids[owner] if owner_id is None else owner_id
    scroll_ids = _component_ids(builder, oid, 'cc.ScrollView')
    if len(scroll_ids) != 1:
        raise ValueError('Track owner requires one cc.ScrollView')
    sid = scroll_ids[0]
    scroll = builder.objects[sid]
    source_content = [key for key in ('ScrollHandle', 'ScrollContainer') if owner_cfg.get(key)]
    content_id = (scroll.get('_N$content') or {}).get('__id__')
    if content_id is None or len(source_content) != 1 or _parent(builder, content_id) != oid:
        raise ValueError('ScrollView requires one explicitly bound direct content node')
    content_name = owner_cfg[source_content[0]]
    allowed_content = ({'Handle', 'FlexHandle', 'TreeLeaf'} if source_content[0] == 'ScrollHandle'
                       else {'WndContainer', 'WndList', 'WndTreeList', 'WndFlexContainer'})
    authored_id = builder.node_ids.get(content_name)
    origin = builder.objects[content_id].get('_migrationOrigin', {})
    wrapped_handle = (source_content[0] == 'ScrollHandle' and origin.get('role') == 'handle-scroll-content'
                      and origin.get('owner') == owner and authored_id is not None
                      and _parent(builder, authored_id) == content_id)
    if ((authored_id != content_id and not wrapped_handle) or
            builder.sections.get(content_name, {}).get('._WndType') not in allowed_content):
        raise ValueError('Declared scroll content does not have its source handle or container type')
    cfg = builder.sections.get(track, {})
    bid = builder.node_ids.get(track)
    if (cfg.get('._WndType') != 'WndNewScrollBar' or bid is None or bid == content_id or
            _parent(builder, bid) != oid or _projecting(builder, bid)):
        raise ValueError('Track must be an exportable direct WndNewScrollBar sibling of the content')
    if bool(int(cfg.get('Type') or '0')) != (axis == 'vertical'):
        raise ValueError('Source scrollbar axis differs from the declared ScrollView axis')
    _protect_path(builder, bid)
    for sibling in builder.children[owner]:
        other = builder.sections[sibling]
        if (sibling != track and other.get('._WndType') == 'WndNewScrollBar' and
                bool(int(other.get('Type') or '0')) == (axis == 'vertical')):
            raise ValueError('Multiple direct source tracks compete for the same axis')
    thumb = _source_thumb(builder, track)
    tid = builder.node_ids[thumb]
    hid = _button_component(builder, thumb)
    handle_path = _control_path(builder, tid, bid)
    inset = None
    if (axis == 'vertical' and not owner_cfg.get('HorScrollBar') and not _ini_int(cfg, 'AutoResizeSlideButton')
            and builder.sections[content_name].get('._WndType') == 'WndContainer'
            and builder.visual_assets['hdCapabilities'].get('layoutArrangement')):
        inset = _inset_layout(builder, oid, content_id, content_name)
    attrs, limitations = scrollbar_motion(builder, owner, track, thumb, vertical=axis == 'vertical',
                                          owner_id=oid, bar_id=bid, thumb_id=tid, content_id=content_id,
                                          normalize_inset=inset is not None)
    arrows = [_source_arrow(builder, owner, owner_cfg.get(key, '')) for key in arrow_keys]
    if arrows[0] == arrows[1] or thumb in arrows:
        raise ValueError('The thumb and two source direction buttons need distinct controls')
    area = 'height' if axis == 'vertical' else 'width'
    no_overflow = builder.objects[content_id]['_contentSize'][area] <= builder.objects[oid]['_contentSize'][area]
    return {'scroll': owner, 'ownerId': oid, 'track': track, 'axis': axis, 'arrowKeys': arrow_keys,
            'trackId': bid, 'scrollId': sid, 'thumb': thumb,
            'handle': hid, 'handlePath': handle_path, 'arrows': arrows,
            'engine': attrs, 'limitations': list(limitations), 'noOverflow': no_overflow,
            'contentId': content_id, 'contentInset': inset}


def _activate_when_content_grows(builder, candidate, arrows):
    # KGUI hides the whole bar when content fits. An active authored bar lets
    # the native scrollbar manage overflow visibility and reappear on growth.
    if not candidate['noOverflow']:
        return
    names = [candidate['track'], *arrows]
    if _bool(builder.sections[candidate['track']].get('AutoHideSlideButton')):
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

    # HD projects only the explicitly bound content and tracks. Moving an arrow
    # out of a different subtree could change its layout or clipping semantics.
    if (_protect_path(builder, arrow_node_id) != owner or _projecting(builder, arrow_node_id)
            or _component_ids(builder, track, 'cc.Mask')):
        raise ValueError('Control is outside the authored track and cannot be safely moved there')
    if any(builder.objects[c]['_name'] == arrow for c in _children(builder, track)):
        raise ValueError('Track already contains a control with this name')

    objects = builder.objects
    node, bar = objects[arrow_node_id], objects[track]
    if not _transform_ok(node):
        raise ValueError('Direction control uses incompatible transforms')
    if node['_active'] and not bar['_active']:
        visibility = (builder.layout_facts or {}).get('nodes', {}).get(candidate['track'], {}).get('visibility', {})
        if not candidate['noOverflow'] or visibility.get('blockingAncestor') != candidate['track']:
            raise ValueError('Track is hidden independently of the direction control')

    for axis in range(2):
        node['_trs']['array'][axis] -= bar['_trs']['array'][axis]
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
    if candidate['engine']['fixedHandleLength']:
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
    references = {'handleButton': candidate['handlePath']}
    bound_arrows = []
    moved = set()
    owner_id = candidate['ownerId']
    owner_children = _children(builder, owner_id)
    component = {'__type__': 'cc.Scrollbar', '_name': '', '_objFlags': 0,
                 '_enabled': True, '_id': '', 'node': {'__id__': bid},
                 '_N$direction': int(axis == 'vertical'), '_scrollView': {'__id__': sid},
                 'handleButton': {'__id__': candidate['handle']}, **candidate['engine']}
    for key, field, arrow in zip(candidate['arrowKeys'], ARROW_FIELDS, candidate['arrows']):
        try:
            if arrow_uses[arrow] > 1:
                raise ValueError('Direction control is shared by multiple scrollbar slots')
            arrow_id = _button_component(builder, arrow)
            path, reparented = _place_on_track(builder, candidate, arrow)
        except ValueError as exc:
            limitations.append(f'{key}={arrow}: {exc}')
            if _parent(builder, builder.node_ids[arrow]) == owner_id:
                limitations.append(f'{key}={arrow}: DX 仅导出已绑定的轨道和滚动内容，此按钮保留在 Creator Prefab')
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
    scroll['showScrollBar'] = True
    scroll[axis] = True
    other = next(entry for entry in AXES if entry[1] != axis)
    if not builder.sections[owner].get(other[0]):
        scroll[other[1]] = False
    binding = {'scroll': owner, 'direction': axis, 'thumb': candidate['thumb'],
               'interactionMapped': True, 'references': references,
               'sourceArrows': dict(zip(candidate['arrowKeys'], candidate['arrows'])),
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
    from .hd_scroll_structure import normalize_handle_view

    declarations = [(owner, cfg[field], axis, (decrement, increment))
                    for owner, cfg in builder.sections.items()
                    for field, axis, decrement, increment in AXES if cfg.get(field)]
    track_uses = Counter(track for _, track, _, _ in declarations)
    candidates = []
    arrow_uses = Counter()
    for owner in dict.fromkeys(row[0] for row in declarations):
        group = [row for row in declarations if row[0] == owner]
        # Stage structural changes on a private graph. If any axis cannot bind,
        # keep every source node and component intact, including other scrolls.
        trial = copy(builder)
        trial.objects = deepcopy(builder.objects)
        try:
            if any(track_uses[track] != 1 for _, track, _, _ in group):
                raise ValueError('Source track is declared by multiple owners or axes')
            structure = normalize_handle_view(trial, owner)
            if structure is None:
                # Existing direct content does not require a structural transaction.
                # Keep its independent-axis behavior if the other track is invalid.
                for _, track, axis, keys in group:
                    try:
                        candidate = _candidate(builder, owner, track, axis, keys)
                    except ValueError as exc:
                        builder.report['warnings'].append({'code': 'native_scrollbar_unmapped', 'node': track,
                                                          'scroll': owner, 'direction': axis, 'reason': str(exc)})
                    else:
                        candidates.append(candidate)
                        arrow_uses.update(candidate['arrows'])
                continue
            staged = [_candidate(trial, owner, track, axis, keys,
                                 owner_id=structure['ownerId'])
                      for _, track, axis, keys in group]
        except ValueError as exc:
            for _, track, axis, _ in group:
                builder.report['warnings'].append({'code': 'native_scrollbar_unmapped', 'node': track,
                                                  'scroll': owner, 'direction': axis, 'reason': str(exc)})
        else:
            builder.objects[:] = trial.objects
            if structure:
                builder.report['warnings'][:] = [w for w in builder.report['warnings']
                    if not (w.get('code') == 'scroll_nested_viewport_review' and w.get('node') == owner)]
            for candidate in staged:
                candidate['structure'] = structure
                candidates.append(candidate)
                arrow_uses.update(candidate['arrows'])
    for candidate in candidates:
        _bind(builder, candidate, arrow_uses)
