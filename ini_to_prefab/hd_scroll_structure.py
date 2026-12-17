"""Keep fixed decorations outside the subtrees projected by the HD ScrollView exporter."""
from copy import deepcopy
import math

from .core import _bool
from .hd_scroll_motion import _local_edge, _same, _transform_ok
from .hd_scrollbars import _children, _component_ids, _parent
from .item_events import MOUSE_EVENT_AREA, event_mask
from .node_identity import source_section


def _content_branch(builder, owner_id, content_id):
    branch = content_id
    while (parent := _parent(builder, branch)) != owner_id:
        if parent is None:
            raise ValueError('Scroll content is outside its declared owner')
        branch = parent
    return branch


def _create_view(builder, owner, sid, moved, role):
    """Replace the content's draw slot with an identity transform in the host's coordinates."""
    objects = builder.objects
    oid = builder.node_ids[owner]
    host = objects[oid]
    size = host['_contentSize']
    siblings = host['_children']
    branch = _content_branch(builder, oid, moved[0])
    # A nested Handle's original branch keeps its fixed background below the list.
    slot = siblings.index({'__id__': branch}) + int(branch != moved[0])
    view = builder.add_internal_node(owner, builder.internal_child_name(oid, 'ScrollView'),
                                     role, oid, size['width'], size['height'], 0, 0)
    siblings.remove({'__id__': view})
    siblings.insert(slot, {'__id__': view})
    objects[view]['_anchorPoint'] = deepcopy(host['_anchorPoint'])
    # The no-layout fallback can put a viewport Mask on the source WndScroll.
    # Keep it off fixed children. A container's own DrawStyle mask stays on that container.
    for component in (sid, *_component_ids(builder, oid, 'cc.Mask')):
        host['_components'].remove({'__id__': component})
        objects[view]['_components'].append({'__id__': component})
        objects[component]['node'] = {'__id__': view}
    for i in moved:
        objects[_parent(builder, i)]['_children'].remove({'__id__': i})
        objects[i]['_parent'] = {'__id__': view}
        objects[view]['_children'].append({'__id__': i})
    objects[view]['_components'].append({'__id__': builder._content_widget(view)})
    return view


def separate_fixed_children(builder):
    """Use resolved references after track promotion and arrow binding, including trackless lists."""
    objects = builder.objects
    for owner, oid in builder.node_ids.items():
        if builder.sections[owner].get('._WndType') != 'WndScroll':
            continue
        scrolls = _component_ids(builder, oid, 'cc.ScrollView')
        if not scrolls:  # A normalized Handle already has a separate viewport.
            continue
        sid, = scrolls
        scroll = objects[sid]
        cid = scroll['_N$content']['__id__']
        # Keep the whole branch intact when an unsafe nested Handle could not
        # be normalized. Its review warning still applies inside that branch.
        branch = _content_branch(builder, oid, cid)
        tracks = {objects[ref['__id__']]['node']['__id__']
                  for axis in ('vertical', 'horizontal') if (ref := scroll.get('_N$' + axis + 'ScrollBar'))}
        children = _children(builder, oid)
        fixed = [i for i in children if i != branch and i not in tracks]
        if not fixed:
            continue
        moved = [branch, *(i for i in children if i in tracks)]
        view = _create_view(builder, owner, sid, moved, 'scroll-view')
        name = objects[view]['_name']
        paths = {objects[i]['_name']: name + '/' + objects[i]['_name'] for i in moved}
        builder.visual_bindings.setdefault(owner, {})['scrollViewport'] = {
            'view': name, 'fixedChildren': [objects[i]['_name'] for i in fixed], 'targetPaths': paths}
        builder.report['warnings'].append({
            'code': 'scroll_viewport_layer', 'node': owner, 'targetPaths': paths,
            'reason': f'原宿主保留固定子项和 LuaBind 节点引用，滚动方法请调用子视口 {name}，内容和轨道按新路径访问。'})


def normalize_handle_view(builder, owner, candidates, arrow_uses):
    cfg = builder.sections[owner]
    name = cfg.get('ScrollHandle')
    if not name or cfg.get('ScrollContainer') or builder.sections.get(name, {}).get('._WndType') != 'Handle':
        return None
    oid, cid = builder.node_ids[owner], builder.node_ids.get(name)
    scrolls = _component_ids(builder, oid, 'cc.ScrollView')
    if cid is None or len(scrolls) != 1 or builder.objects[scrolls[0]]['content'] != {'__id__': cid}:
        return None
    objects = builder.objects
    host, content = objects[oid], objects[cid]
    if (_parent(builder, cid) == oid
            and all(_same(_local_edge(content, host, axis), 0) for axis in (False, True))):
        return None
    tracks = [row['track'] for row in candidates]
    arrows = [arrow for row in candidates for arrow in row['arrows'] if arrow]
    controls = {builder.node_ids.get(n) for n in (*tracks, *arrows)}
    # A mouse-area Handle keeps its Button and fixed siblings at the old path.
    # Moving its scroll content only changes which ancestors receive item events.
    limits = []
    position = list(content['_trs']['array'][:2])
    ancestor = _parent(builder, cid)
    while ancestor != oid:
        if ancestor is None:
            raise ValueError('Scroll Handle is outside its declared owner')
        node = objects[ancestor]
        components = {objects[r['__id__']]['__type__'] for r in node['_components']}
        wrapper = builder.sections.get(source_section(node), {})
        mouse_area = (components == {'cc.Button'} and wrapper.get('._WndType') == 'Handle'
                      and event_mask(wrapper.get('EventID')) == MOUSE_EVENT_AREA)
        if (not _transform_ok(node) or node['_opacity'] != 255 or not node['_active']
                or (components and not mouse_area)):
            raise ValueError('Nested scroll Handle crosses an active layout, clip, component or transform')
        if mouse_area:
            limits.append(f"{name} 移入滚动视图后，事件冒泡路径不再经过 {node['_name']}，该节点保留原按钮和固定子项")
        position = [a + b for a, b in zip(position, node['_trs']['array'][:2])]
        ancestor = _parent(builder, ancestor)
    if not _transform_ok(content) or not _transform_ok(host):
        raise ValueError('Scroll Handle or owner has incompatible transforms')
    if content['_opacity'] != 255:
        raise ValueError('Scroll Handle opacity cannot be projected into native content')
    if _component_ids(builder, oid, 'cc.Layout'):
        raise ValueError('Layout controls the scroll viewport')
    source = builder.sections[name]
    if (builder.size_anchors.get(name) or _bool(source.get('AutoSize'))
            or any(source.get(k) for k in ('AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs'))):
        raise ValueError('Scroll Handle has independent size or position constraints')
    types = {objects[r['__id__']]['__type__'] for r in content['_components']}
    if types - {'cc.Mask', 'cc.Layout', 'cc.Button'}:
        raise ValueError('Scroll Handle contains components that cannot be projected safely')
    if 'cc.Button' in types:
        events = event_mask(source.get('EventID'))
        if events not in (0x800, MOUSE_EVENT_AREA):
            raise ValueError('Scroll Handle has unsupported interaction on its content node')
        if content['_active'] and events == MOUSE_EVENT_AREA:
            limits.append(f'{name} 的鼠标区域按钮保留在 Creator，HD 导出 content 的布局和子项，鼠标区域回调由界面逻辑处理')
    target = {'__id__': cid}
    if any(obj.get('__type__') == 'cc.Widget' and obj.get('_enabled', True)
           and (obj.get('_target') == target or obj.get('sizeAnchorTarget') == target)
           for obj in objects):
        raise ValueError('Other Widget constraints depend on the original Handle viewport')
    layouts = _component_ids(builder, cid, 'cc.Layout')
    if len(layouts) > 1:
        raise ValueError('Scroll Handle has multiple layouts')
    if layouts:
        layout = objects[layouts[0]]
        if (not layout.get('_enabled', True) or layout.get('_resize') != 0
                or layout.get('_N$layoutType') not in (1, 2, 3, 4)
                or not builder.visual_assets.get('hdCapabilities', {}).get('layoutArrangement')):
            raise ValueError('Scroll Handle needs a fixed, supported Layout to preserve its inset')
    virtual = deepcopy(content)
    virtual['_trs']['array'][:2] = position
    left, top = (_local_edge(virtual, host, axis) for axis in (False, True))
    width, height = (host['_contentSize'][key] for key in ('width', 'height'))
    old_width, old_height = (content['_contentSize'][key] for key in ('width', 'height'))
    right, bottom = width - left - old_width, height - top - old_height
    if (not all(math.isfinite(v) for v in (left, top, right, bottom, width, height))
            or min(width, height, old_width, old_height) <= 0
            or any(v < -1e-5 for v in (left, top, right, bottom))):
        raise ValueError('Scroll Handle viewport is not contained in its declared owner')
    for track in tracks:
        track_id = builder.node_ids.get(track)
        if track_id is None or _parent(builder, track_id) != oid:
            raise ValueError('Track must be an exportable direct WndNewScrollBar sibling of the content')

    def path(i):
        parts = []
        while i is not None:
            parts.append(objects[i]['_name'])
            i = _parent(builder, i)
        return '/'.join(reversed(parts))

    # Disabled, hidden and transparent arrows still belong to their declared
    # track. Only genuinely shared controls cannot be moved to a unique owner.
    fixed_arrows = {builder.node_ids[n] for n in arrows if arrow_uses[n] > 1}
    moved = [cid, *(i for i in _children(builder, oid) if i in controls - fixed_arrows)]
    source_paths = {objects[i]['_name']: path(i) for i in moved}
    sid = scrolls[0]
    view = _create_view(builder, owner, sid, moved, 'handle-scroll-view')
    objects[sid]['cancelInnerEvents'] = False
    content['_trs']['array'][:2] = position
    if not content['_active']:
        # HD flattens ScrollView.content and discards its own visibility. Export
        # the authored Handle as a real child so Show() can reveal it later.
        inner = builder.add_internal_node(owner, builder.internal_child_name(view, 'Content'),
                                          'handle-scroll-content', view, width, height, 0, 0)
        objects[inner]['_anchorPoint'] = deepcopy(host['_anchorPoint'])
        # Keep the revealed content behind its track in Creator's draw/touch order.
        siblings = objects[view]['_children']
        siblings.remove({'__id__': inner})
        siblings[siblings.index({'__id__': cid})] = {'__id__': inner}
        objects[inner]['_children'].append({'__id__': cid})
        content['_parent'] = {'__id__': inner}
        objects[sid].update({'content': {'__id__': inner}, '_N$content': {'__id__': inner}})
        limits.append(f'{name} 保留原始尺寸和初始隐藏状态，可通过该节点显示滚动内容')
    else:
        inner = cid
        new_position = [(content['_anchorPoint'][axis] - host['_anchorPoint'][axis]) * size
                        for axis, size in (('x', width), ('y', height))]
        for child in _children(builder, cid):
            xy = objects[child]['_trs']['array']
            xy[:2] = [value + old - new for value, old, new in zip(xy[:2], position, new_position)]
        content['_trs']['array'][:2] = new_position
        content['_contentSize'].update(width=width, height=height)
        if layouts:
            layout['_layoutSize'].update(width=width, height=height)
            for key, delta in (('Left', left), ('Right', right), ('Top', top), ('Bottom', bottom)):
                layout['_N$padding' + key] += max(0, delta)
    # A mask on moving content would scroll its clipping rectangle too. HD's
    # native ScrollView clips at its outer bounds; retain that limitation explicitly.
    for mask in _component_ids(builder, cid, 'cc.Mask'):
        content['_components'].remove({'__id__': mask})
        objects[view]['_components'].append({'__id__': mask})
        objects[mask]['node'] = {'__id__': view}
    if _bool(source.get('PixelScroll')) and not _component_ids(builder, view, 'cc.Mask'):
        objects[view]['_components'].append({'__id__': builder._mask(name, view, {})})
    limits.extend(['Handle 视口边距映射为内容留白，滚动中按外视口矩形裁剪；源渐隐遮罩保留为源事实',
                   '动态内容增删后需由界面逻辑更新 content 尺寸，保留所记录的视口留白'])
    return {'ownerId': view, 'content': name, 'sourcePaths': source_paths,
            'targetPaths': {objects[i]['_name']: path(i) for i in moved},
            'nativeContentPath': path(inner),
            'viewPath': path(view), 'padding': dict(left=left, right=right, top=top, bottom=bottom),
            'sourceSize': dict(width=old_width, height=old_height), 'limitations': limits}
