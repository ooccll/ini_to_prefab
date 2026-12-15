"""Map KGUI item mouse-event declarations onto existing native buttons."""
import copy

# KGUI/elem/Managers/itemeventmgr.h: registered bits 0..23 except keyboard
# down/up (12,13). Bits 24..27 and the auxiliary end/leave bits are not requests.
MOUSE_EVENTS = 0x00FFCFFF
MOUSE_EVENT_AREA = 0x00000200  # ITEM_EVENT_MOUSEAREA
NATIVE_BUTTON_EVENTS = 0x00000115  # left down/up/click, mouse enter/leave
HANDLE_EVENT_OWNERS = {'WndButton': 'cc.Button', 'WndCheckBox': 'cc.Toggle'}


def event_mask(value):
    try:
        text = str(value or '0').strip()
        return int(text, 16 if text.lower().startswith('0x') else 10) & 0xFFFFFFFF
    except (ValueError, TypeError):
        return 0


def _item_control_owner(builder, name):
    """Find the nearest source Button or CheckBox before any Handle folding."""
    if builder.sections[name].get('._WndType', '').startswith('Wnd'):
        return None
    while name != builder.root_name:
        name = builder.sections[name]['._Parent']
        if builder.sections[name].get('._WndType') in HANDLE_EVENT_OWNERS:
            return name
    return None


def add_item_button(builder, name, node_id, component_ids):
    cfg = builder.sections[name]
    mask = event_mask(cfg.get('EventID'))
    if not mask & MOUSE_EVENTS:
        return
    owner = _item_control_owner(builder, name)
    if owner is not None:
        from .core import _bool
        # Only a direct Handle contributes to the dummy control's hit rectangle.
        direct_area = (cfg.get('._WndType') == 'Handle' and cfg.get('._Parent') == owner
                       and _bool(builder.sections[owner].get('DummyWnd')))
        unsupported = mask & ~MOUSE_EVENT_AREA if direct_area else mask
        binding = {'controlOwner': owner, 'sourceEventID': mask, 'mouseMask': mask & MOUSE_EVENTS, 'buttonAdded': False,
                   'businessCallbacksMigrated': False, 'nativeEvents': [], 'unsupportedMask': unsupported}
        if cfg.get('$Tip') and cfg['$Tip'].casefold() != 'tip':
            binding['sourceTip'] = {key: cfg[key] for key in ('$Tip', 'OrgTip', 'TipTableType') if key in cfg}
        builder.visual_bindings.setdefault(name, {})['itemEvents'] = binding
        if unsupported or 'sourceTip' in binding:
            builder.report['warnings'].append({'code': 'item_events_partial', 'node': name, **binding,
                'reason': f'由 {owner} 接收交互，子项不生成独立 Button。子项的独立事件、提示和 Lua 回调未映射。'})
        return
    existing = {'cc.Button', 'cc.Toggle', 'cc.EditBox', 'cc.ScrollView', 'cc.Slider', 'cc.Scrollbar'}
    types = {builder.objects[c]['__type__'] for c in component_ids}
    added = not bool(types & existing)
    if added:
        if types & {'cc.Label', 'cc.RichText'}:
            _move_text(builder, name, node_id, component_ids)
        cid = builder._button(node_id, cfg, hit_only=True)
        component_ids.append(cid)
    binding = {'sourceEventID': mask, 'mouseMask': mask & MOUSE_EVENTS,
               'buttonAdded': added, 'businessCallbacksMigrated': False,
               'nativeEvents': ['touchstart', 'touchend', 'click', 'mouseenter', 'mouseleave'],
               'unsupportedMask': mask & ~NATIVE_BUTTON_EVENTS & 0xFFFFFFFF}
    builder.visual_bindings.setdefault(name, {})['itemEvents'] = binding
    if binding['unsupportedMask']:
        builder.report['warnings'].append({'code': 'item_events_partial', 'node': name, **binding,
            'reason': 'Button provides basic pointer interaction; source event filtering, right/middle button, '
                      'double click, drag, hover timing, wheel and Lua callbacks are not reproduced'})


def _move_text(builder, name, node_id, component_ids):
    from .core import _trs, _vec3, _vec2, _color, _file_id, _int, WIDGET_ALIGN_MODE
    owner = builder.objects[node_id]
    child = copy.deepcopy(owner)
    child_name = builder.internal_child_name(node_id, name + '__text')
    child.update(_name=child_name, _parent={'__id__': node_id}, _children=[], _components=[],
                 _active=True, _opacity=255, _trs=_trs(0, 0), _eulerAngles=_vec3(0, 0, 0),
                 _migrationOrigin={'kind': 'internal', 'owner': name, 'role': 'event-text'})
    child['_color']['a'] = 255
    horizontal = max(0, min(2, _int(builder.sections[name].get('HAlign'))))
    vertical = max(0, min(2, _int(builder.sections[name].get('VAlign'))))
    ax, ay = (0, .5, 1)[horizontal], (1, .5, 0)[vertical]
    child['_anchorPoint'] = _vec2(ax, ay)
    child['_trs'] = _trs((ax - owner['_anchorPoint']['x']) * child['_contentSize']['width'],
                        (ay - owner['_anchorPoint']['y']) * child['_contentSize']['height'])
    owner['_color'] = _color(255, 255, 255, owner['_opacity'])
    child_id = builder.add(child)
    text_types = {'cc.Label', 'cc.RichText', 'cc.LabelOutline', 'cc.LabelShadow', 'cc.LabelExt', 'cc.Localization'}
    for cid in list(component_ids):
        if builder.objects[cid]['__type__'] in text_types:
            builder.objects[cid]['node'] = {'__id__': child_id}
            child['_components'].append({'__id__': cid})
            component_ids.remove(cid)
    widget = builder.add({'__type__': 'cc.Widget', '_name': '', '_objFlags': 0,
        'node': {'__id__': child_id}, '_enabled': True, 'alignMode': WIDGET_ALIGN_MODE,
        '_target': {'__id__': node_id}, '_alignFlags': (8, 16, 32)[horizontal] | (1, 2, 4)[vertical],
        '_left': 0, '_right': 0, '_top': 0, '_bottom': 0, '_horizontalCenter': 0, '_verticalCenter': 0,
        '_isAbsLeft': True, '_isAbsRight': True, '_isAbsTop': True, '_isAbsBottom': True,
        '_isAbsHorizontalCenter': True, '_isAbsVerticalCenter': True,
        '_originalWidth': child['_contentSize']['width'], '_originalHeight': child['_contentSize']['height'], '_id': ''})
    child['_components'].append({'__id__': widget})
    info = builder.add({'__type__': 'cc.PrefabInfo', 'root': {'__id__': 1}, 'asset': {'__id__': 0},
                        'fileId': _file_id(), 'sync': False})
    child['_prefab'] = {'__id__': info}
    owner['_children'].append({'__id__': child_id})
