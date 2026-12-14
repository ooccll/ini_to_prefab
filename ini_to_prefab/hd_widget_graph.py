"""Validate and apply HD cross-node Widget links on the final Prefab graph."""
from collections import Counter, defaultdict, deque
import math

from .node_identity import source_node_ids, source_section

HORIZONTAL = 56
VERTICAL = 7
WIDGET_ALIGN_ALWAYS = 2
SYNTHETIC = {'widget_left_top', 'widget_text_alignment'}


def _parent(objects, node):
    return (objects[node].get('_parent') or {}).get('__id__')


def _children(objects, node):
    return [ref['__id__'] for ref in objects[node]['_children']]


def _components(objects, node):
    return {objects[ref['__id__']]['__type__']: objects[ref['__id__']]
            for ref in objects[node]['_components']}


def _axis_mask(flags):
    return int(bool(flags & HORIZONTAL)) | (2 * bool(flags & VERTICAL))


def _stretch_mask(flags):
    return int(flags & 40 == 40) | (2 * (flags & 5 == 5))


def _path(objects, source, target):
    """Return the paths up to their common parent coordinate frame."""
    ancestors = []
    node = _parent(objects, source)
    while node is not None:
        ancestors.append(node)
        node = _parent(objects, node)
    if target is None:  # The viewport has no node ID or local parent.
        return ancestors, []
    target_path = []
    node = target
    while node not in ancestors:
        if node is None:
            raise ValueError('挂靠节点无法定位到同一棵预制树')
        target_path.append(node)
        node = _parent(objects, node)
    return ancestors[:ancestors.index(node)], target_path


def _geometry(node):
    x, y = node['_trs']['array'][:2]
    w, h = (node['_contentSize'][key] for key in ('width', 'height'))
    ax, ay = (node['_anchorPoint'][key] for key in ('x', 'y'))
    if not all(math.isfinite(v) and abs(v) < 3.4e38 for v in (x, y, w, h, ax, ay)) or min(w, h) < 0:
        raise ValueError('目标几何包含非有限值、负尺寸或超过导出范围')
    return x, y, w, h, ax, ay


def bind_fullscreen_frame_offsets(objects, sections, report):
    """Recover unanchored top-left offsets on a DX screen with four proven client corners."""
    from .audit import EXTERNAL_LAYERS

    root = objects[0]['data']['__id__']
    root_name = source_section(objects[root])
    frame = sections[root_name]
    if (frame.get('._WndType') != 'WndFrame' or frame.get('._Parent') not in EXTERNAL_LAYERS
            or frame.get('DummyWnd') != '1' or frame.get('Moveable', '0') != '0'
            or frame.get('WndMoveable', '0') != '0' or 'cc.Widget' in _components(objects, root)
            or objects[root]['_trs']['array'][:2] != [0, 0]):
        return
    anchors = ('AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs')
    if any(frame.get(key) for key in anchors):
        return
    records = {row['node']: row for row in report['positioning']['nodes']}
    direct = {name: i for i in _children(objects, root) if (name := source_section(objects[i]))
              and sections[name].get('._Parent') == root_name}
    corners = {records[name]['alignFlags'] for name in direct if records[name]['mode'] == 'widget_fullscreen'}
    if not {8 | 1, 32 | 1, 8 | 4, 32 | 4} <= corners:
        return
    for name, index in direct.items():
        cfg, record = sections[name], records[name]
        if (record['mode'] != 'widget_left_top' or cfg.get('._WndType') != 'WndWindow'
                or 'Left' not in cfg or 'Top' not in cfg
                or cfg.get('AnchorDefault', '0') != '0' or any(cfg.get(key) for key in anchors)):
            continue
        # The bare Creator viewport starts at (0,0), whereas an unpositioned
        # Prefab root is centered there. Keep ordinary in-view offsets local.
        x, y, w, h, ax, ay = _geometry(objects[index])
        if min(w, h) <= 0 or (x + (1 - ax) * w > 0 and y + (1 - ay) * h > 0):
            continue
        widget = _components(objects, index)['cc.Widget']
        left, top = widget['_left'], widget['_top']
        if min(left, top) < 0:
            continue
        widget.update({'_target': None, '_N$targetType': 1, 'alignMode': WIDGET_ALIGN_ALWAYS})
        record.update(mode='widget_fullscreen', target='client', targetType='Fullscreen',
                      alignMode=WIDGET_ALIGN_ALWAYS, source={'Left': left, 'Top': top})
        report['warnings'].append({'code': 'hd_frame_offset_fullscreen', 'node': name,
            'left': left, 'top': top,
            'reason': '顶层框架的四角均有全屏挂靠。直属窗口按父级定位会落在预览区外，已将左上偏移改为相对全屏。'})


def _design_translation(objects, source, target, source_path, target_path, attrs):
    """Local displacement needed to satisfy the Widget in the current design geometry."""
    x, y, w, h, ax, ay = _geometry(objects[source])
    tx, ty, tw, th, tax, tay = _geometry(objects[target])
    if target_path:
        for node in target_path[1:]:
            dx, dy, *_ = _geometry(objects[node])
            tx += dx
            ty += dy
    else:
        tx = ty = 0
    for node in source_path:
        dx, dy, *_ = _geometry(objects[node])
        tx -= dx
        ty -= dy
    bounds = tx - tw * tax, ty - th * tay, tx + tw * (1 - tax), ty + th * (1 - tay)
    actual = x - w * ax, y - h * ay, x + w * (1 - ax), y + h * (1 - ay)
    left, bottom, right, top = actual
    dst_left, dst_bottom, dst_right, dst_top = bounds

    def axis_delta(fields):
        deltas = [sign * (attrs[field] - actual) for bit, field, actual, sign in fields
                  if attrs['_alignFlags'] & bit]
        if not all(math.isfinite(d) and abs(d) < 3.4e38 for d in deltas):
            raise ValueError('挂靠位移超出导出范围')
        if len(deltas) > 1 and max(deltas) - min(deltas) > 1e-5:
            raise ValueError('精简后的节点尺寸与源挂靠边距不一致')
        return deltas[0] if deltas else 0

    return (
        axis_delta(((8, '_left', left - dst_left, 1), (32, '_right', dst_right - right, -1),
                    (16, '_horizontalCenter', (left + right - dst_left - dst_right) / 2, 1))),
        axis_delta(((4, '_bottom', bottom - dst_bottom, 1), (1, '_top', dst_top - top, -1),
                    (2, '_verticalCenter', (bottom + top - dst_bottom - dst_top) / 2, 1))),
    )


def _source_components(objects):
    return {index: _components(objects, index) for index, obj in enumerate(objects) if obj.get('__type__') == 'cc.Node'}


def _export_nodes(objects, components, root):
    """Track which source IDs survive the HD Reader's structural projection."""
    counts = Counter()
    # Moving/clipped scroll content is usable as a common frame but not as a
    # projected cross-branch coordinate transform.
    projected = {}
    pending = deque([(root, None)])
    while pending:
        node, special = pending.popleft()
        types = components[node]
        if types.keys() & {'cc.TiledMap', 'dragonBones.ArmatureDisplay', 'cc.MotionStreak'}:
            continue
        counts[node] += 1
        if special is not None:
            projected[node] = special
        children = _children(objects, node)
        if scroll := types.get('cc.ScrollView') or types.get('cc.PageView'):
            content = (scroll.get('_N$content') or scroll.get('content') or {}).get('__id__')
            if content in components:
                counts[content] += 1
                projected[content] = content
                pending.extend((child, content) for child in _children(objects, content))
            if scroll.get('showScrollBar'):
                for axis in ('_N$verticalScrollBar', '_N$horizontalScrollBar'):
                    ref = (scroll.get(axis) or {}).get('__id__')
                    if ref is not None and objects[ref].get('_enabled', True):
                        track = objects[ref]['node']['__id__']
                        if track in children:
                            # Visible tracks keep their original fixed position in
                            # the ScrollView; only its content goes through projection.
                            pending.append((track, special))
            continue
        if edit := types.get('cc.EditBox'):
            # EditBox does not export its native sub-label and background nodes.
            removed = set()
            for field in ('_N$textLabel', '_N$placeholderLabel'):
                ref = (edit.get(field) or {}).get('__id__')
                if ref is not None:
                    removed.add(objects[ref]['node']['__id__'])
            if children and not edit.get('_N$backgroundImage'):
                removed.add(children[0])
            children = [child for child in children if child not in removed]
            special = node
        pending.extend((child, special) for child in children)
    return counts, projected


def _declared_cycles(edges):
    finished, blocked = set(), set()
    for start in edges:
        chain = {}
        current = start
        while current in edges and current not in chain and current not in finished:
            chain[current] = len(chain)
            current = edges[current]
        if current in chain:
            blocked.update(list(chain)[chain[current]:])
        finished.update(chain)
    return blocked


def _widget_order(objects, links):
    """Match the WidgetManager's widget dependencies for untransformed nodes."""
    deps = defaultdict(set)
    for owner, (target, flags) in links.items():
        source_path, target_path = _path(objects, owner, target)
        deps[owner]
        for node in source_path + [n for n in target_path if n != owner]:
            if node in links and (target is None or _axis_mask(links[node][1]) & _axis_mask(flags)):
                deps[owner].add(node)
        if target in links:
            # Even two Widgets on independent axes are blocked by the engine
            # for a direct mutual link (including a Widget with no own target).
            if links[target][0] == owner or _stretch_mask(links[target][1]) & _axis_mask(flags):
                deps[owner].add(target)

    # Remove dependencies that can run in order. The remaining set also includes
    # followers of cycles, whose target geometry is therefore unverified.
    followers = defaultdict(set)
    for owner, waits in deps.items():
        for dependency in waits:
            followers[dependency].add(owner)
    ready = deque(node for node, waits in deps.items() if not waits)
    order = []
    while ready:
        finished = ready.popleft()
        order.append(finished)
        deps.pop(finished)
        for follower in followers[finished]:
            deps[follower].discard(finished)
            if not deps[follower]:
                ready.append(follower)
    return order, set(deps)


def _remove_components(objects, removed):
    for component in removed:
        owner = objects[component]['node']['__id__']
        objects[owner]['_components'].remove({'__id__': component})
    keep = [index for index in range(len(objects)) if index not in removed]
    new_ids = {old: new for new, old in enumerate(keep)}

    rewritten = set()
    def rewrite(value):
        if isinstance(value, dict):
            if '__id__' in value:
                if id(value) not in rewritten:
                    value['__id__'] = new_ids[value['__id__']]
                    rewritten.add(id(value))
            else:
                for item in value.values():
                    rewrite(item)
        elif isinstance(value, list):
            for item in value:
                rewrite(item)

    objects[:] = [objects[index] for index in keep]
    for obj in objects:
        rewrite(obj)


def ensure_widget(objects, node, widget):
    if widget:
        if widget.get('_enabled', True) is False:
            # The existing positioning pass deliberately let a component lay out
            # this node, so reenabling the Widget must not revive old alignment.
            widget.update(_alignFlags=0, _target=None, _descendantBaseline=None)
        return widget
    size = objects[node]['_contentSize']
    widget = {
        '__type__': 'cc.Widget', '_name': '', '_objFlags': 0, 'node': {'__id__': node}, '_id': '',
        '_target': None, '_alignFlags': 0, '_left': 0, '_right': 0, '_top': 0, '_bottom': 0,
        '_horizontalCenter': 0, '_verticalCenter': 0, '_isAbsLeft': True, '_isAbsRight': True,
        '_isAbsTop': True, '_isAbsBottom': True, '_isAbsHorizontalCenter': True, '_isAbsVerticalCenter': True,
        '_originalWidth': size['width'], '_originalHeight': size['height'],
    }
    objects[node]['_components'].append({'__id__': len(objects)})
    objects.append(widget)
    return widget


def bind_cross_widgets(objects, sections, layout, report, *, specs=None, frame_offsets=None):
    from .hd_anchor_geometry import cross_widget_specs, frame_anchor_offsets, is_client_position, measured_runtime_root
    from .planning import _walk_refs

    if frame_offsets is None:
        frame_offsets = frame_anchor_offsets(sections, layout)
    if specs is None:
        specs = cross_widget_specs(objects, sections, layout, frame_offsets=frame_offsets)
    if not specs:
        return
    root = objects[0]['data']['__id__']
    names = source_node_ids(objects)
    records = {row['node']: row for row in report['positioning']['nodes']}
    components = _source_components(objects)
    export_counts, projected = _export_nodes(objects, components, root)
    widget_refs = {obj['node']['__id__']: i for i, obj in enumerate(objects) if obj.get('__type__') == 'cc.Widget'}
    reference_counts = Counter(ref for obj in objects for ref in _walk_refs(obj))
    existing = {}
    for node, refs in components.items():
        widget = refs.get('cc.Widget')
        if widget and widget.get('_alignFlags') and _parent(objects, node) is not None:
            target = (widget.get('_target') or {}).get('__id__', _parent(objects, node))
            if target in components and target != node:
                existing[node] = (target, widget['_alignFlags'])
    declared = {names[name]: existing[names[name]][0] for name in records
                if name in names and names[name] in existing and records[name]['mode'] == 'widget_constraint'}
    declared.update({names[name]: names[target] for name, (target, _, _) in specs.items()
                     if name in names and target in names})
    explicit_cycles = _declared_cycles(declared)

    candidates = {}
    order = []
    failed = {}
    for name, (target, attrs, error) in specs.items():
        try:
            if not attrs:
                raise ValueError(error or '缺少已核实的挂靠边距')
            fullscreen = attrs.get('_N$targetType') == 1
            if name not in names or (not fullscreen and target not in names):
                raise ValueError('源节点或目标节点在结构精简后不可用')
            owner_id, target_id = names[name], names.get(target)
            if not fullscreen and owner_id in {root, target_id}:
                raise ValueError('根节点或自身不可作为跨节点挂靠源')
            if owner_id in explicit_cycles:
                raise ValueError('源 INI 的挂靠约束形成循环')
            if export_counts[owner_id] != 1 or (not fullscreen and export_counts[target_id] != 1):
                raise ValueError('源节点或目标节点未唯一导出')
            if records[name]['mode'] not in SYNTHETIC and not (fullscreen and owner_id == root):
                raise ValueError('已有布局、显式约束或变换控制源节点')
            source_path, target_path = _path(objects, owner_id, target_id)
            touched = set(source_path + target_path + [owner_id, target_id]) - {None}
            for node in touched:
                if export_counts[node] != 1:
                    raise ValueError('挂靠路径包含未唯一导出的节点')
                if components[node].keys() & {'cc.Layout', 'cc.SafeArea', 'cc.EditBox'}:
                    raise ValueError('挂靠路径与 Layout、安全区或输入框控制冲突')
                if 'cc.Layout' in components.get(_parent(objects, node), {}):
                    raise ValueError('挂靠路径受父 Layout 控制')
                ancestor = _parent(objects, node)
                while ancestor is not None:
                    if 'cc.EditBox' in components[ancestor]:
                        raise ValueError('输入框内部节点可能被展平或移除')
                    ancestor = _parent(objects, ancestor)
                o = objects[node]
                if (o['_trs']['array'][3:9] != [0, 0, 0, 1, 1, 1] or
                        o.get('_skewX') or o.get('_skewY') or o.get('_eulerAngles', {}).get('z')):
                    raise ValueError('挂靠路径包含缩放、旋转或斜切')
            if projected.get(target_id) != projected.get(owner_id):
                raise ValueError('坐标关系跨越滚动内容或轨道的运行时投影')
            if not fullscreen:
                dx, dy = _design_translation(objects, owner_id, target_id, source_path, target_path, attrs)
            elif not all(abs(attrs[field]) < 3.4e38 for field in
                         ('_left', '_right', '_top', '_bottom', '_horizontalCenter', '_verticalCenter')):
                raise ValueError('全屏挂靠边距超出导出范围')
            if measured_runtime_root(name, target, sections, layout):
                # The checked root snapshot may precede a Lua resize. Anchor
                # against the exported root even if a wrapper's origin changed.
                size = objects[owner_id]['_contentSize']
                if size['width'] != attrs['_originalWidth'] or size['height'] != attrs['_originalHeight']:
                    raise ValueError('精简后的节点尺寸与根挂靠的测量尺寸不一致')
            elif not is_client_position(sections[name]):
                sx, sy = frame_offsets.get(name, (0, 0))
                if abs(dx - sx) > 1e-5 or abs(dy + sy) > 1e-5:
                    raise ValueError('精简后的节点几何与源挂靠边距不一致')
            remove = []
            if owner_id in target_path:
                # The direct child positioning Widget points back to the
                # source. Intermediate anchors that size or position their
                # descendants from this source are checked in the graph below.
                direct_child = target_path[target_path.index(owner_id) - 1]
                needs_removal = direct_child == target_id or _stretch_mask(attrs['_alignFlags'])
                if needs_removal and existing.get(direct_child, (None,))[0] == owner_id:
                    child = objects[direct_child].get('_migrationOrigin', {}).get('section')
                    widget = widget_refs[direct_child]
                    if (records.get(child, {}).get('mode') not in SYNTHETIC or
                            reference_counts[widget] != 1):
                        raise ValueError('父挂子孙会与子节点的显式约束形成循环')
                    remove.append(direct_child)
            candidates[owner_id] = (name, target, target_id, attrs, remove, owner_id in target_path)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            failed[name] = str(exc)

    while candidates:
        ignored = {node for _, _, _, _, remove, _ in candidates.values() for node in remove if node not in candidates}
        links = {node: spec for node, spec in existing.items() if node not in ignored}
        links.update({node: (target, attrs['_alignFlags']) for node, (_, _, target, attrs, _, _) in candidates.items()})
        order, blocked = _widget_order(objects, links)
        blocked &= candidates.keys()
        if not blocked:
            break
        for owner in blocked:
            name, *_ = candidates.pop(owner)
            failed[name] = 'Widget 的位置或尺寸依赖形成循环'

    removed = set()
    for owner in order:
        if owner not in candidates:
            continue
        name, target, target_id, attrs, remove, descendant = candidates[owner]
        fullscreen = target_id is None
        widget = ensure_widget(objects, owner, components[owner].get('cc.Widget'))
        widget.update(attrs, _enabled=True, _target=None if fullscreen else {'__id__': target_id})
        record = records[name]
        record.update(mode='widget_cross_node', alignFlags=attrs['_alignFlags'], target=target)
        if is_client_position(sections[name]):
            source = {key: sections[name][key] for key in ('AnchorDst', 'AnchorArgs', 'AnchorDefault')
                      if key in sections[name]}
            record['source'] = source
            if fullscreen:
                record.update(mode='widget_fullscreen', target='client', targetType='Fullscreen')
                widget['alignMode'] = record['alignMode'] = WIDGET_ALIGN_ALWAYS
            else:
                record['mode'] = 'widget_client_as_root'
                report['warnings'].append({'code': 'client_anchor_as_root', 'node': name, 'target': target,
                                           'source': source, 'reason': '客户区位置锚点暂时相对 Prefab 根节点对齐'})
        else:
            # A source anchor follows its target even between window resizes.
            widget['alignMode'] = record['alignMode'] = WIDGET_ALIGN_ALWAYS
            if name in frame_offsets:
                dx, dy = frame_offsets[name]
                record['frameAnchorOffset'] = {'x': dx, 'y': dy}
        for field in ('left', 'top', 'reason'):
            record.pop(field, None)
        if descendant:
            x, y, width, height, _, _ = _geometry(objects[owner])
            baseline = {'x': x, 'y': y, 'width': width, 'height': height}
            widget['_descendantBaseline'] = baseline
            record['descendantBaseline'] = dict(baseline)
        # Write the same first-frame position the Widget will compute. A target
        # or an ancestor may already have moved to its corrected anchor.
        if not fullscreen:
            dx, dy = _design_translation(objects, owner, target_id, *_path(objects, owner, target_id), attrs)
            position = objects[owner]['_trs']['array']
            position[0] += dx
            position[1] += dy
        for node in remove:
            if node in candidates:
                continue
            removed.add(widget_refs[node])
            child = objects[node]['_migrationOrigin']['section']
            records[child].update(mode='static_for_cross_anchor', reason='保留父挂子孙设计态局部位置')
            for field in ('left', 'top', 'alignFlags'):
                records[child].pop(field, None)

    for name, reason in failed.items():
        evidence = {'target': specs[name][0], 'reason': reason,
                    'source': {key: value for key, value in sections[name].items()
                               if key in {'AnchorDefault', 'AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs'}}}
        if name in records:
            records[name]['hdCrossWidget'] = evidence
        report['warnings'].append({'code': 'hd_cross_widget_static', 'node': name, **evidence})
    if removed:
        _remove_components(objects, removed)
