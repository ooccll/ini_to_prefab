"""Preserve KGUI frame drag rectangles as native button hit areas."""

import re
from pathlib import Path

from .hd_controls import button_extension
from .toolkit import call_json, sha256


RECT_FIELDS = ('DragAreaLeft', 'DragAreaTop', 'DragAreaWidth', 'DragAreaHeight')


def _existing_root_bind(existing):
    root = call_json('prefab_tool', 'tree', existing, '--depth', '1', '--force')['root']
    refs = [r for r in root['components'] if r['type'] == 'cc.LuaBind']
    if len(refs) > 1:
        raise ValueError('目标预制的根节点存在多个 LuaBind')
    if not refs:
        return {}

    def info(index):
        return call_json('prefab_tool', 'info', existing, '--id', str(index), '--force')['object']

    source = info(refs[0]['id'])
    if not source.get('_enabled', True):
        raise ValueError('现有根 LuaBind 未启用')
    for field, attr in [('variables', 'name'), ('constVariables', 'name'), ('variablesTable', 'tableName')]:
        for ref in source.get(field, []):
            if not isinstance(ref, dict) or not isinstance(ref.get('__id__'), int):
                raise ValueError('现有根 LuaBind 的变量引用已失效')
            name = info(ref['__id__']).get(attr, '')
            if re.match(r'^_drag(?:Handle_|Target_|Count$)', name):
                raise ValueError(f'根 LuaBind 使用了拖动保留名 {name}')
    if any(source.get(k) for k in ('variables', 'constVariables', 'variablesTable', 'animNode',
                                    'fadeInClips', 'fadeOutClips')):
        raise ValueError('现有 LuaBind 含需重新关联的变量或动画')
    return source


def prepare_drag_script(manifest, requested=None, existing=None, publication=None):
    """Reuse a verifiable native root binding. Source client Lua is a different API."""
    if not manifest.get('hdCapabilities', {}).get('targetDrag'):
        return
    bind = {}
    manifest['rootDragBinding'] = bind
    try:
        try:
            source = _existing_root_bind(existing) if existing and existing.is_file() else {}
        except RuntimeError as exc:
            raise ValueError(f'无法读取现有根 LuaBind：{exc}') from exc
        requested = requested or source.get('scriptPath')
        if not requested:
            raise ValueError('预制根缺少已配置脚本的 LuaBind')
        project = Path(manifest['targetProject'])
        ui = (project.parent.parents[1] / 'JX3Native/ui').resolve()
        script = (ui / Path(str(requested).replace('\\', '/'))).resolve()
        if not script.is_relative_to(ui) or script.suffix.lower() != '.lua' or not script.is_file():
            raise ValueError('根绑定脚本必须是目标 JX3Native/ui 下已存在的 Lua 文件')
        digest = sha256(script)
        if publication and publication.watch(script) != digest:
            raise RuntimeError(f'根绑定脚本已改变：{script}')
        manifest['inputs'].append({'path': str(script), 'sha256': digest})
        bind.update(scriptPath=script.relative_to(ui).as_posix(), bFirstOnEnter=source.get('bFirstOnEnter', True))
    except (ValueError, OSError) as exc:
        bind['reason'] = str(exc)


def bind_drag_targets(objects, builder):
    """Resolve the owner after hierarchy simplification and exporter path projection."""
    from .node_identity import source_node_ids
    if not builder.visual_assets.get('hdCapabilities', {}).get('targetDrag'):
        return
    config = builder.visual_assets.get('rootDragBinding', {})
    if not config.get('scriptPath'):
        return
    root = objects[0]['data']['__id__']
    nodes = source_node_ids(objects)
    areas = {origin['owner']: i for i, obj in enumerate(objects)
             if (origin := obj.get('_migrationOrigin', {})).get('role') == 'drag-area'}
    root_bind = None
    for name, bindings in builder.visual_bindings.items():
        binding = bindings.get('frameDrag')
        if not binding or not binding['areaNode'] or not binding['buttonExtMapped']:
            continue
        owner, area = nodes.get(name), areas.get(name)
        current = area
        reason = '热区或所属窗口已失效' if area is None or owner is None else None
        ancestors = set()
        while not reason and current != root:
            child = objects[current]
            parent_ref = child.get('_parent')
            if not parent_ref or current in ancestors:
                reason = '热区与目标不在同一预制的祖先链'
                break
            ancestors.add(current)
            current = parent_ref['__id__']
            parent = objects[current]
            if ('/' in child['_name'] or not child['_name'] or
                    sum(objects[r['__id__']]['_name'] == child['_name'] for r in parent['_children']) != 1):
                reason = '热区或目标的导出路径不唯一'
                break
            if any(objects[r['__id__']]['__type__'] in {'cc.EditBox', 'cc.ScrollView', 'cc.PageView'}
                   for r in parent['_components']):
                reason = '导出器会重组热区的祖先路径'
                break
        if not reason and owner != root and owner not in ancestors:
            reason = '所属窗口已不在热区的祖先链'
        if reason:
            builder.report['warnings'].append({'code': 'frame_drag_target_unavailable', 'node': name, **binding,
                                               'reason': reason})
            continue
        if root_bind is None:
            root_bind = {'__type__': 'cc.LuaBind', '_name': '', '_objFlags': 0, '_enabled': True, '_id': '',
                         'node': {'__id__': root}, 'scriptPath': config['scriptPath'],
                         'bFirstOnEnter': config['bFirstOnEnter'], 'variables': [], 'constVariables': [],
                         'variablesTable': [], 'fadeInClips': [], 'fadeOutClips': [], 'animNode': None}
            objects[root]['_components'].append({'__id__': len(objects)})
            objects.append(root_bind)
        ext = next(objects[r['__id__']] for r in objects[area]['_components']
                   if objects[r['__id__']]['__type__'] == 'cc.ButtonExt')
        ext.update(_targetDragMode=1, _freedrag=False)
        ext['_N$dragTarget'] = {'__id__': owner}
        binding.update(windowDragMapped=True, targetNode=name, scriptPath=config['scriptPath'])


def add_frame_drag_areas(builder):
    from .core import ALIGN, WIDGET_ALIGN_MODE, _color, _file_id, _size, _trs, _vec2, _vec3

    button_ext = bool(builder.visual_assets.get('hdCapabilities', {}).get('buttonTouch'))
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
        area_name = builder.internal_child_name(owner_id, name + '__dragArea', ignore_case=True)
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
            button_extension(builder, area_id).update(touchDownHideTips=False)
        node['_prefab'] = {'__id__': builder.add({'__type__': 'cc.PrefabInfo', 'root': builder.objects[0]['data'],
                                                 'asset': {'__id__': 0}, 'fileId': _file_id(), 'sync': False})}
        # Scene-graph touch priority follows draw order. Keep source controls in front of the hit area.
        owner['_children'].insert(0, {'__id__': area_id})
        binding.update(areaNode=area_name, buttonExtMapped=button_ext,
                       rect={'left': left, 'top': top, 'width': width, 'height': height})
        config = builder.visual_assets.get('rootDragBinding', {})
        if not (button_ext and builder.visual_assets.get('hdCapabilities', {}).get('targetDrag') and config.get('scriptPath')):
            reason = config.get('reason') or ('预制根缺少已配置脚本的 LuaBind' if
                     builder.visual_assets.get('hdCapabilities', {}).get('targetDrag') else '目标工程缺少目标拖动导出能力')
            builder.report['warnings'].append({'code': 'frame_drag_target_unavailable', 'node': name, **binding,
                                               'reason': reason})
