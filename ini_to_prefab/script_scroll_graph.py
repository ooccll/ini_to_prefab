"""Build HD ScrollView subtrees for script-bound sibling scrollbars."""

import math
from dataclasses import dataclass

from .core import _bool, _color, _file_id, _size, _trs, _vec2, _vec3
from .hd_scroll_motion import _transform_ok
from .hd_scrollbars import _button_component, _children, _component_ids, _parent
from .item_events import event_mask
from .node_identity import available_child_name, source_section


@dataclass
class ScrollPlan:
    handle: int
    track: int
    items: list[int]
    controls: dict
    buttons: dict
    wheel_button: int | None
    content_name: str
    view_name: str
    bulletin: bool
    track_x: float
    track_y: float
    clip_node_name: str | None
    view_scale_x: float
    native_clip: bool


def _ref(index):
    return {'__id__': index}


def _node_path(builder, node):
    names = []
    while node is not None:
        names.append(builder.objects[node]['_name'])
        node = _parent(builder, node)
    return '/'.join(reversed(names))


def _internal_node(builder, owner, name, role, parent, width, height, x, y):
    node = {'__type__': 'cc.Node', '_name': name, '_objFlags': 0, '_id': '',
            '_migrationOrigin': {'kind': 'internal', 'owner': owner, 'role': role},
            '_parent': _ref(parent), '_children': [], '_active': True, '_components': [],
            '_opacity': 255, '_color': _color(255, 255, 255),
            '_contentSize': _size(width, height), '_anchorPoint': _vec2(0, 0),
            '_trs': _trs(x, y), '_eulerAngles': _vec3(0, 0, 0), '_skewX': 0, '_skewY': 0,
            '_is3DNode': False, '_groupIndex': 0, 'groupIndex': 0}
    index = builder.add(node)
    node['_prefab'] = _ref(builder.add({'__type__': 'cc.PrefabInfo', 'root': builder.objects[0]['data'],
                                        'asset': _ref(0), 'fileId': _file_id(), 'sync': False}))
    builder.objects[parent]['_children'].append(_ref(index))
    return index


def _move(builder, node, parent, dx, dy):
    old_parent = _parent(builder, node)
    obj = builder.objects[node]
    builder.objects[old_parent]['_children'].remove(_ref(node))
    builder.objects[parent]['_children'].append(_ref(node))
    obj['_parent'] = _ref(parent)
    obj['_trs']['array'][0] += dx
    obj['_trs']['array'][1] += dy
    obj['_migrationOrigin']['scriptScrollPosition'] = True


def _rect_at(node, x, y):
    size = node['_contentSize']
    left = x - node['_anchorPoint']['x'] * size['width']
    bottom = y - node['_anchorPoint']['y'] * size['height']
    return left, bottom, left + size['width'], bottom + size['height']


def _check_siblings(builder, handle, track, controls):
    parent = _parent(builder, handle)
    if _component_ids(builder, parent, 'cc.Layout') or _component_ids(builder, track, 'cc.Layout'):
        raise ValueError('父级或轨道使用 Layout，移动节点会改变排版')
    siblings = _children(builder, parent)
    members = {handle, track, *(i for i in controls if _parent(builder, i) == parent)}
    first = min(siblings.index(i) for i in members)
    last = max(siblings.index(i) for i in members)
    if any(i not in members and builder.objects[i]['_active'] for i in siblings[first:last]):
        raise ValueError('裁剪框和控件间有其他可见兄弟，移动会改变原绘制顺序')
    if not builder.objects[handle]['_active'] and any(builder.objects[i]['_active'] for i in members - {handle}):
        raise ValueError('轨道和方向按钮显隐独立于裁剪框')
    if not builder.objects[track]['_active'] and any(builder.objects[i]['_active'] for i in members - {handle, track}):
        raise ValueError('方向按钮的显隐独立于轨道')


def _prepare(builder, match):
    handle, track = match['handle'], match['track']
    hid, tid = builder.node_ids[handle], builder.node_ids[track]
    mask, bar = builder.objects[hid], builder.objects[tid]
    if _parent(builder, hid) != _parent(builder, tid) or _component_ids(builder, tid, 'cc.Scrollbar'):
        raise ValueError('裁剪区和独立轨道不在同一父节点，或轨道已有绑定')
    size = mask['_contentSize']
    if min(size['width'], size['height'], bar['_contentSize']['width'], bar['_contentSize']['height']) <= 0:
        raise ValueError('缺少有效的视口或轨道尺寸')
    fields = {'handleButton': match['thumb'], 'decrementButton': match.get('decrement'),
              'incrementButton': match.get('increment')}
    buttons = {field: _button_component(builder, name) for field, name in fields.items() if name}
    controls = [builder.node_ids[name] for name in fields.values() if name]
    if (_parent(builder, controls[0]) != tid or len(set(controls)) != len(controls)
            or any(_parent(builder, i) not in (tid, _parent(builder, tid)) for i in controls[1:])):
        raise ValueError('滑块、方向按钮与独立轨道的层级关系不唯一')
    other_children = {builder.objects[i]['_name'] for i in _children(builder, tid) if i not in controls}
    if any(builder.objects[i]['_name'] in other_children for i in controls):
        raise ValueError('重挂后滚动按钮在轨道下的导出路径重名')
    if any(_bool(builder.sections[name].get('LockShowAndHide')) for name in (track, *filter(None, fields.values()))):
        raise ValueError('轨道或按钮有独立的锁定显隐约束')
    _check_siblings(builder, hid, tid, controls)
    items = _children(builder, hid)
    item_sections = {source_section(builder.objects[i]) for i in items}
    bulletin = (builder.root_name == 'LoginPassword' and handle == 'Handle_BulletinMessage' and track == 'Scroll_Bulletin'
                and {'Text_Bulletin_Content', 'Text_Bulletin_Data'} <= item_sections)
    thumb_size = builder.objects[controls[0]]['_contentSize']
    if min(thumb_size['width'], thumb_size['height']) <= 0:
        raise ValueError('滑块没有有效点击区域')
    fixed = bulletin or not _bool(builder.sections[track].get('AutoResizeSlideButton'))
    if fixed and bar['_contentSize']['height'] - thumb_size['height'] < 1:
        raise ValueError('固定滑块在轨道上没有可拖动行程')
    for i in [hid, tid, *controls, *items]:
        obj = builder.objects[i]
        if not _transform_ok(obj):
            raise ValueError('移动的控件或视口含有旋转、缩放或斜切')
        if i != hid:
            cfg = builder.sections.get(source_section(obj), {})
            if (_component_ids(builder, i, 'cc.Widget') or
                    any(cfg.get(key) for key in ('AnchorArgs', 'AnchorDst', 'StretchAnchorArgs', 'StretchAnchorDst'))):
                raise ValueError('重挂节点已有独立的 Widget 约束')
    if any(builder.objects[i]['_opacity'] != 255 for i in (tid, controls[0])):
        raise ValueError('轨道或滑块的透明度不能交给原生滚动条')
    hit_button = _component_ids(builder, hid, 'cc.Button')
    if hit_button and (event_mask(builder.sections[handle].get('EventID')) != 0x800
                       or not builder.visual_bindings.get(handle, {}).get('itemEvents', {}).get('buttonAdded')):
        raise ValueError('裁剪 Handle 的 Button 还承载滚轮以外的交互')
    types = {builder.objects[r['__id__']]['__type__'] for r in mask['_components']}
    if types - {'cc.Mask', 'cc.Widget', 'cc.Button'}:
        raise ValueError('裁剪 Handle 上有其他影响子节点导出或排版的组件')

    base = track.removeprefix('Scroll_') + 'Content'
    view_name = 'Scroll_' + base
    hx, hy = mask['_trs']['array'][:2]
    # Reparent from the source window to the bottom-left origin of the viewport.
    dx = size['width'] * mask['_anchorPoint']['x'] - hx
    dy = size['height'] * mask['_anchorPoint']['y'] - hy
    bar_x, bar_y = bar['_trs']['array'][:2]
    x, y = bar_x + dx, bar_y + dy
    bounds = []
    for i in [tid, *controls]:
        node = builder.objects[i]
        cx, cy = node['_trs']['array'][:2]
        offset_x, offset_y = (x, y) if _parent(builder, i) == tid else (dx, dy)
        bounds.append(_rect_at(node, cx + offset_x, cy + offset_y))
    width, height = size['width'], size['height']
    exterior = [(l, b, r, t) for l, b, r, t in bounds if l < 0 or b < 0 or r > width or t > height]
    clip_node_name = None
    if exterior:
        # The final view contains only the clip and the reparented source track.
        clip_node_name = available_child_name('MashView', [bar['_name']])
    # The native reader also clips children to the ScrollView's world rectangle.
    # The login controller reads its unscaled width for wrapping both labels.
    painted = [(l, b, r, t) for l, b, r, t in exterior if r > l and t > b]
    view_scale_x = 1.0
    fixed_width = not (builder.size_anchors.get(handle) or _bool(builder.sections[handle].get('AutoSize'))
                       or any(builder.objects[i].get('_alignFlags', 0) & 40 == 40
                              for i in _component_ids(builder, hid, 'cc.Widget')))
    if (bulletin and painted and fixed_width and len(items) == 2
            and all(_component_ids(builder, i, 'cc.Label') for i in items)
            and all(l >= 0 and b >= 0 and t <= height for l, b, _, t in painted)):
        view_scale_x = max(r for _, _, r, _ in painted) / width
    step = match['pixelStep']
    if not math.isfinite(step) or step <= 0:
        raise ValueError('滚动步长无效')
    return ScrollPlan(hid, tid, items, fields, buttons, hit_button[0] if hit_button else None,
                      base, view_name, bulletin, x, y, clip_node_name, view_scale_x, bool(painted and view_scale_x == 1))


def _apply(builder, match, plan):
    hid, tid, items = plan.handle, plan.track, plan.items
    handle, track = match['handle'], match['track']
    mask, bar = builder.objects[hid], builder.objects[tid]
    moved = [*items, tid, *(builder.node_ids[v] for v in plan.controls.values() if v)]
    moved_sources = {section: i for i in moved if (section := source_section(builder.objects[i])) is not None}
    source_paths = {section: _node_path(builder, i) for section, i in moved_sources.items()}
    width, height = (mask['_contentSize'][k] for k in ('width', 'height'))
    left = -width * mask['_anchorPoint']['x']
    bottom = -height * mask['_anchorPoint']['y']
    top = bottom + height
    # The login controller grows its inner container after measuring the downloaded bulletin.
    # For other scripts, make content already present below the viewport reachable immediately.
    content_height = height
    if not plan.bulletin:
        for i in items:
            obj = builder.objects[i]
            if obj['_active']:
                child_bottom = obj['_trs']['array'][1] - obj['_anchorPoint']['y'] * obj['_contentSize']['height']
                content_height = max(content_height, top - child_bottom)
    view = _internal_node(builder, handle, plan.view_name, 'script-scroll-view', hid, width, height, left, bottom)
    scale_x = plan.view_scale_x
    builder.objects[view]['_trs']['array'][7] = scale_x
    # KGUI clips the Handle's items. A sibling track can sit outside that rect.
    # Creator uses content.parent for the viewport; HD exports the linked track separately.
    viewport = view
    mask_node = hid
    if plan.clip_node_name:
        viewport = _internal_node(builder, handle, plan.clip_node_name, 'script-scroll-viewport',
                                  view, width / scale_x, height, 0, 0)
        fill = builder._content_widget(viewport, stretch_width=scale_x == 1)
        builder.objects[viewport]['_components'].append(_ref(fill))
        mask_node = viewport
        for mask_id in _component_ids(builder, hid, 'cc.Mask'):
            mask['_components'].remove(_ref(mask_id))
            builder.objects[mask_id]['node'] = _ref(viewport)
            builder.objects[viewport]['_components'].append(_ref(mask_id))
    if not _component_ids(builder, mask_node, 'cc.Mask'):
        mask_id = builder._mask(handle, mask_node, {})
        builder.objects[mask_node]['_components'].append(_ref(mask_id))
    content_y = height - content_height
    content = _internal_node(builder, handle, plan.content_name, 'script-scroll-content',
                             viewport, width, content_height, 0, content_y)
    for i in items:
        _move(builder, i, content, -left, -bottom - content_y)
        obj = builder.objects[i]
        section = source_section(obj)
        if plan.bulletin and section in ('Text_Bulletin_Content', 'Text_Bulletin_Data'):
            for label_id in _component_ids(builder, i, 'cc.Label'):
                label = builder.objects[label_id]
                obj['_trs']['array'][0] -= obj['_anchorPoint']['x'] * obj['_contentSize']['width']
                obj['_trs']['array'][1] += (1 - obj['_anchorPoint']['y']) * obj['_contentSize']['height']
                obj['_anchorPoint'] = _vec2(0, 1)
                label.update(_enableWrapText=True, _lineHeight=label['_fontSize'] + 5)
                label.update({'_N$overflow': 3, '_N$horizontalAlign': 2 if section == 'Text_Bulletin_Data' else 0,
                              '_N$verticalAlign': 0})
        if scale_x != 1:
            # HD flattens the viewport/content nodes, so compensate on the exported child.
            obj['_trs']['array'][0] /= scale_x
            obj['_trs']['array'][7] /= scale_x

    bar_x, bar_y = bar['_trs']['array'][:2]
    for name in plan.controls.values():
        if not name:
            continue
        i = builder.node_ids[name]
        if _parent(builder, i) != tid:
            _move(builder, i, tid, -bar_x, -bar_y)
        builder.objects[i]['_migrationOrigin']['scriptScrollPosition'] = True
    _move(builder, tid, view, plan.track_x / scale_x - bar_x, plan.track_y - bar_y)
    bar['_trs']['array'][7] /= scale_x
    scroll_id, = builder._scroll(plan.view_name, view, {})
    if plan.wheel_button is not None:
        # Reuse the synthetic wheel hit-test component's slot. All source object IDs
        # remain stable and symbolic_plan never sees a detached Button.
        mask['_components'].remove(_ref(plan.wheel_button))
        builder.objects[plan.wheel_button] = builder.objects.pop()
        scroll_id = plan.wheel_button
        events = builder.visual_bindings[handle]['itemEvents']
        events.update(buttonAdded=False, mappedTo='cc.ScrollView', unsupportedMask=0,
                      nativeEvents=['mousewheel'])
        builder.report['warnings'][:] = [w for w in builder.report['warnings']
                                         if (w.get('code'), w.get('node')) != ('item_events_partial', handle)]
    widget = builder._content_widget(view, stretch_width=scale_x == 1)
    builder.objects[view]['_components'] = [_ref(scroll_id), _ref(widget)]
    attrs = {'fixedHandleLength': plan.bulletin or not _bool(builder.sections[track].get('AutoResizeSlideButton')),
             'enableAutoHide': False, 'autoHideTime': 1, 'wheelScrollStep': match['pixelStep'],
             'scrollStep': 20 if plan.bulletin else match['pixelStep']}
    bar_component = builder.add({'__type__': 'cc.Scrollbar', '_name': '', '_objFlags': 0, '_enabled': True,
                                 'node': _ref(tid), '_id': '', '_N$handle': None, '_N$direction': 1,
                                 '_scrollView': _ref(scroll_id), **attrs, **{f: _ref(i) for f, i in plan.buttons.items()}})
    bar['_components'].append(_ref(bar_component))
    # The HD interactive thumb listens on a descendant. Creator cancels its
    # drag mid-gesture when the enclosing ScrollView cancels inner touches.
    builder.objects[scroll_id].update({'content': _ref(content), '_N$content': _ref(content),
                                       '_N$verticalScrollBar': _ref(bar_component), 'elastic': False,
                                       'showScrollBar': True, 'cancelInnerEvents': False})
    limitations = ['动态赋文、内容重测及方向键长按和边界状态由界面逻辑负责']
    if plan.native_clip:
        limitations.append('HD 原生 ScrollView 按自身矩形裁剪，超出该范围的轨道或按钮部分可能不可见')
    if not plan.bulletin and any(_component_ids(builder, i, kind) for i in items
                                 for kind in ('cc.Button', 'cc.Toggle', 'cc.EditBox')):
        limitations.append('内容中的可交互条目需实测拖动结束后的点击行为')
    for name in (match.get('decrement'), match.get('increment')):
        if name and min(builder.objects[builder.node_ids[name]]['_contentSize'][k] for k in ('width', 'height')) <= 0:
            limitations.append(f'{name} 的源点击区域尺寸为零')
    target_paths = {section: _node_path(builder, i) for section, i in moved_sources.items()}
    internals = [view, content] + ([viewport] if plan.clip_node_name else [])
    internal_paths = {builder.objects[i]['_migrationOrigin']['role']: _node_path(builder, i) for i in internals}
    for i in (view, content):
        # Preserve existing report lookups when a source section does not own the same key.
        node = builder.objects[i]
        target_paths.setdefault(node['_name'], internal_paths[node['_migrationOrigin']['role']])
    builder.visual_bindings.setdefault(track, {})['nativeScrollbar'] = {
        'scroll': plan.view_name, 'content': plan.content_name, 'track': track, 'handle': handle,
        'direction': 'vertical', 'thumb': match['thumb'], 'interactionMapped': True,
        'references': {k: v for k, v in plan.controls.items() if v}, **attrs, 'sourcePaths': source_paths,
        'targetPaths': target_paths, 'internalTargetPaths': internal_paths,
        'limitations': limitations}
    builder.report['warnings'].append({'code': 'native_scrollbar_partial', 'node': track, 'limitations': limitations})


def apply_script_scrolls(builder, matches):
    """Bind proven relationships after the source graph and standard components exist."""
    for match in matches:
        try:
            if not builder.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar'):
                raise ValueError('目标工程缺少可导出的 HD 交互滚动条')
            prepared = _prepare(builder, match)
        except ValueError as exc:
            builder.report['warnings'].append({'code': 'script_scroll_unmapped', 'node': match['track'],
                                               'handle': match['handle'], 'reason': str(exc)})
            continue
        _apply(builder, match, prepared)
