"""Normalize authored Handle viewports using existing HD components only."""
from copy import deepcopy
import math

from .core import _bool
from .hd_scroll_motion import _local_edge, _same, _transform_ok


def normalize_handle_view(builder, owner):
    # Imported lazily: hd_scrollbars also uses this normalization pass.
    from .hd_scrollbars import _children, _component_ids, _parent, _source_arrow

    cfg = builder.sections[owner]
    name = cfg.get('ScrollHandle')
    if not name or cfg.get('ScrollContainer') or builder.sections.get(name, {}).get('._WndType') != 'Handle':
        return None
    oid, cid = builder.node_ids[owner], builder.node_ids.get(name)
    scrolls = _component_ids(builder, oid, 'cc.ScrollView')
    if cid is None or len(scrolls) != 1:
        return None
    objects = builder.objects
    host, content = objects[oid], objects[cid]
    if (_parent(builder, cid) == oid
            and all(_same(_local_edge(content, host, axis), 0) for axis in (False, True))):
        return None
    tracks = [cfg[key] for key in ('VerScrollBar', 'HorScrollBar') if cfg.get(key)]
    arrows = [_source_arrow(builder, owner, cfg.get(key, ''))
              for field, keys in (('VerScrollBar', ('ScrollButtonUp', 'ScrollButtonDown')),
                                  ('HorScrollBar', ('ScrollButtonLeft', 'ScrollButtonRight')))
              if cfg.get(field) for key in keys]
    controls = {builder.node_ids.get(n) for n in (*tracks, *arrows)}
    # Compute the content position through passive wrappers. Moving it through
    # a transformed, clipped, hidden or layout-controlled ancestor changes semantics.
    position = list(content['_trs']['array'][:2])
    ancestor = _parent(builder, cid)
    while ancestor != oid:
        if ancestor is None:
            raise ValueError('Scroll Handle is outside its declared owner')
        node = objects[ancestor]
        if (not _transform_ok(node) or node['_opacity'] != 255 or not node['_active']
                or node['_components']):
            raise ValueError('Nested scroll Handle crosses an active layout, clip, component or transform')
        position = [a + b for a, b in zip(position, node['_trs']['array'][:2])]
        ancestor = _parent(builder, ancestor)
    if not _transform_ok(content) or not _transform_ok(host):
        raise ValueError('Scroll Handle or owner has incompatible transforms')
    if content['_opacity'] != 255 or not content['_active']:
        raise ValueError('Scroll Handle visibility or opacity cannot be projected into native content')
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
        from .item_events import event_mask
        if event_mask(source.get('EventID')) != 0x800:
            raise ValueError('Scroll Handle has interaction beyond the wheel event')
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
                or layout.get('_N$layoutType') not in (1, 2, 3)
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
    fixed_arrows = {builder.node_ids[n] for n in arrows if arrows.count(n) > 1}
    moved = [cid, *(i for i in _children(builder, oid) if i in controls - fixed_arrows)]
    source_paths = {objects[i]['_name']: path(i) for i in moved}
    # Keep the original WndScroll and its fixed background as ordinary nodes.
    # HD exports only linked content/track subtrees from a ScrollView component.
    view = builder.add_internal_node(owner, builder.internal_child_name(oid, 'ScrollView'),
                                     'handle-scroll-view', oid, width, height, 0, 0)
    objects[view]['_anchorPoint'] = deepcopy(host['_anchorPoint'])
    sid = scrolls[0]
    host['_components'].remove({'__id__': sid})
    objects[view]['_components'].append({'__id__': sid})
    objects[sid]['node'] = {'__id__': view}
    objects[sid]['cancelInnerEvents'] = False
    for i in moved:
        node = objects[i]
        objects[_parent(builder, i)]['_children'].remove({'__id__': i})
        node['_parent'] = {'__id__': view}
        objects[view]['_children'].append({'__id__': i})
    content['_trs']['array'][:2] = position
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
    fill = builder._content_widget(view)
    objects[view]['_components'].append({'__id__': fill})
    limits = ['Handle 视口边距映射为内容留白，滚动中按外视口矩形裁剪；源渐隐遮罩保留为源事实',
              '动态内容增删后需由界面逻辑更新 content 尺寸，保留所记录的视口留白']
    return {'ownerId': view, 'content': name, 'sourcePaths': source_paths,
            'targetPaths': {objects[i]['_name']: path(i) for i in moved},
            'viewPath': path(view), 'padding': dict(left=left, right=right, top=top, bottom=bottom),
            'sourceSize': dict(width=old_width, height=old_height), 'limitations': limits}
