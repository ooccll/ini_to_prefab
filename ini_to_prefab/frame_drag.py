"""Preserve KGUI frame drag rectangles as native button hit areas."""

from .hd_controls import button_extension


RECT_FIELDS = ('DragAreaLeft', 'DragAreaTop', 'DragAreaWidth', 'DragAreaHeight')


def add_frame_drag_areas(builder):
    from .core import ALIGN, WIDGET_ALIGN_MODE, _color, _file_id, _size, _trs, _vec2, _vec3

    capabilities = builder.visual_assets.get('hdCapabilities', {})
    target_drag = bool(capabilities.get('buttonTargetDrag'))
    button_ext = bool(capabilities.get('buttonTouch'))
    mapped_frames = []
    for name, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'WndFrame' or name not in builder.node_ids:
            continue
        try:
            enabled = int(cfg.get('IsCustomDragable', '0'), 10) != 0
        except ValueError:
            enabled = False
        if not enabled:
            continue

        source = {k: cfg[k] for k in ('IsCustomDragable', *RECT_FIELDS) if k in cfg}
        binding = {'sourceFields': source, 'areaNode': None, 'buttonExtMapped': False, 'windowDragMapped': False}
        builder.visual_bindings.setdefault(name, {})['frameDrag'] = binding
        try:
            left, top, width, height = (int(cfg.get(key, '0'), 10) for key in RECT_FIELDS)
            if width <= 0 or height <= 0:
                raise ValueError('Drag rectangle requires a positive width and height')
            if any(not -(2**31) <= value < 2**31 for value in (left, top, width, height)):
                raise ValueError('Drag rectangle is outside the legacy integer range')
        except ValueError as exc:
            builder.report['warnings'].append({'code': 'frame_drag_area_invalid', 'node': name,
                                               **binding, 'reason': str(exc)})
            continue

        owner_id = builder.node_ids[name]
        owner = builder.objects[owner_id]
        size, anchor = owner['_contentSize'], owner['_anchorPoint']
        x = left + width / 2 - anchor['x'] * size['width']
        y = (1 - anchor['y']) * size['height'] - top - height / 2
        area_name = builder.internal_child_name(owner_id, name + '_dragArea', ignore_case=True)
        node = {'__type__': 'cc.Node', '_name': area_name, '_objFlags': 0,
                '_migrationOrigin': {'kind': 'internal', 'owner': name, 'role': 'drag-area'},
                '_parent': {'__id__': owner_id}, '_children': [], '_active': True, '_components': [],
                '_prefab': None, '_opacity': 255, '_color': _color(255, 255, 255),
                '_contentSize': _size(width, height), '_anchorPoint': _vec2(.5, .5), '_trs': _trs(x, y),
                '_eulerAngles': _vec3(0, 0, 0), '_skewX': 0, '_skewY': 0, '_is3DNode': False,
                '_groupIndex': owner['_groupIndex'], 'groupIndex': owner['groupIndex'], '_id': ''}
        area_id = builder.add(node)
        button_id = builder._button(area_id, {}, hit_only=True)
        widget_id = builder.add({
            '__type__': 'cc.Widget', '_name': '', '_objFlags': 0, 'node': {'__id__': area_id},
            '_enabled': True, '_id': '', 'alignMode': WIDGET_ALIGN_MODE, '_target': {'__id__': owner_id},
            '_alignFlags': ALIGN['TOPLEFT'], '_left': left, '_top': top, '_right': 0, '_bottom': 0,
            '_horizontalCenter': 0, '_verticalCenter': 0, '_isAbsLeft': True, '_isAbsTop': True,
            '_isAbsRight': True, '_isAbsBottom': True, '_isAbsHorizontalCenter': True,
            '_isAbsVerticalCenter': True, '_originalWidth': width, '_originalHeight': height,
        })
        node['_components'] = [{'__id__': button_id}, {'__id__': widget_id}]
        if button_ext:
            extension = button_extension(builder, area_id)
            extension['touchDownHideTips'] = False
        if target_drag:
            drag_id = builder.add({
                '__type__': 'cc.ButtonTargetDrag', '_name': '', '_objFlags': 0, '_id': '',
                'node': {'__id__': area_id}, '_enabled': True, 'dragTarget': builder.objects[0]['data'],
            })
            node['_components'].append({'__id__': drag_id})
            binding.update(windowDragMapped=True, targetNode=builder.root_name)
            mapped_frames.append(name)
        node['_prefab'] = {'__id__': builder.add({'__type__': 'cc.PrefabInfo', 'root': builder.objects[0]['data'],
                                                 'asset': {'__id__': 0}, 'fileId': _file_id(), 'sync': False})}
        # Scene-graph touch priority follows draw order. Keep source controls in front of the hit area.
        owner['_children'].insert(0, {'__id__': area_id})
        binding.update(areaNode=area_name, buttonExtMapped=button_ext,
                       rect={'left': left, 'top': top, 'width': width, 'height': height})
        if not target_drag:
            builder.report['warnings'].append({'code': 'frame_drag_target_unavailable', 'node': name, **binding,
                                               'reason': '目标工程未检测到可用的 cc.ButtonTargetDrag，已保留拖动热区矩形。'})
    if mapped_frames and capabilities.get('targetDragExportRequiresLuaBind'):
        builder.report['warnings'].append({
            'code': 'frame_drag_export_requires_lua_bind', 'node': builder.root_name, 'frames': mapped_frames,
            'reason': '已启用 cc.ButtonTargetDrag。当前 DX 游戏导出器要求预制根有且仅有一个已配置脚本路径的 LuaBind。',
        })
