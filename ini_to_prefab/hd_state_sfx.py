"""Bind named KGUI item effects to the HD exporter's control-state slots."""

from .core import _bool
from .item_events import MOUSE_EVENTS, event_mask


BUTTON_SLOTS = {
    'SfxNormal': 'normalSFX',
    'SfxMouseOver': 'hoverSFX',
    'SfxMouseDown': 'pressedSFX',
    'SfxDisable': 'disabledSFX',
}

TOGGLE_SLOTS = {
    'SfxUnCheckAndEnable': 'uncheckedNormalSFX',
    'SfxUnCheckAndEnableOver': 'uncheckedHoverSFX',
    'SfxChecking': 'uncheckedPressedSFX',
    'SfxUnCheckAndDisable': 'uncheckedDisabledSFX',
    'SfxCheckAndEnable': 'checkedNormalSFX',
    'SfxCheckAndEnableOver': 'checkedHoverSFX',
    'SfxUnChecking': 'checkedPressedSFX',
    'SfxCheckAndDisable': 'checkedDisabledSFX',
}

CONTROLS = {
    'WndButton': ('cc.Button', 'buttonSfx', 'buttonSFXEnabled', BUTTON_SLOTS),
    'WndCheckBox': ('cc.Toggle', 'toggleSfx', 'stateSFXEnabled', TOGGLE_SLOTS),
}

TOGGLE_DISABLED_HOVER = {
    'SfxUnCheckAndDisableOver': 'SfxUnCheckAndDisable',
    'SfxCheckAndDisableOver': 'SfxCheckAndDisable',
}

# KItemHandle::GetDescendant descends only into items derived from KItemHandle.
ITEM_HANDLES = {'Handle', 'FlexHandle', 'TreeLeaf'}


def _components(builder, node):
    return [builder.objects[ref['__id__']] for ref in node['_components']]


def _resolve_target(builder, owner, source):
    cfg = builder.sections.get(source, {})
    if cfg.get('._WndType') != 'SFX':
        raise ValueError('Source name does not identify an SFX item')
    handles = [child for child in builder.children[owner]
               if builder.sections[child].get('._WndType') in ITEM_HANDLES]
    parent = cfg.get('._Parent')
    while parent not in handles and builder.sections.get(parent, {}).get('._WndType') in ITEM_HANDLES:
        parent = builder.sections[parent].get('._Parent')
    if len(handles) != 1 or parent != handles[0]:
        raise ValueError('Effect is outside the unique ItemHandle of this control')
    if _bool(cfg.get('LockShowAndHide')):
        raise ValueError('Source effect has locked visibility')
    if event_mask(cfg.get('EventID')) & MOUSE_EVENTS:
        raise ValueError('Effect visibility also controls a source mouse hit area')

    source_id = builder.node_ids[source]
    source_node = builder.objects[source_id]
    candidates = [source_id]
    for child_ref in source_node['_children']:
        child_id = child_ref['__id__']
        if builder.objects[child_id].get('_migrationOrigin') == {
            'kind': 'internal', 'owner': source, 'role': 'sfx',
        }:
            candidates.append(child_id)
    targets = [(node_id, component) for node_id in candidates
               for component in _components(builder, builder.objects[node_id])
               if component['__type__'] == 'cc.SFX']
    if len(targets) != 1 or not targets[0][1].get('_enabled', True):
        raise ValueError('Effect requires exactly one enabled cc.SFX')
    target_id, component = targets[0]
    if not component.get('pssPath'):
        raise ValueError('SFX item has no effect asset path')
    if target_id != source_id and not source_node['_active']:
        raise ValueError('Hidden source wrapper prevents activating its effect renderer')

    # CreatorReader creates the effect from a plain Node. Other rendering or
    # interaction components take precedence over cc.SFX in its type dispatch.
    if any(c['__type__'] not in {'cc.SFX', 'cc.Widget', 'cc.Animation'}
           for c in _components(builder, builder.objects[target_id])):
        raise ValueError('Effect renderer does not export as an SFX node')
    current = target_id
    while current != builder.node_ids[owner]:
        node = builder.objects[current]
        name = node['_name']
        if not name or name in {'.', '..'} or '/' in name or '\\' in name or not node['_parent']:
            raise ValueError('Effect has no valid descendant path')
        parent_node = builder.objects[node['_parent']['__id__']]
        if any(c['__type__'] in {'cc.ScrollView', 'cc.PageView'} for c in _components(builder, parent_node)):
            raise ValueError('Effect path crosses a projected scroll container')
        if sum(builder.objects[r['__id__']]['_name'] == name for r in parent_node['_children']) != 1:
            raise ValueError('Effect path contains duplicate sibling names')
        current = node['_parent']['__id__']
    return target_id


def _report_disabled_hover(builder, owner, cfg, bindings):
    for hover_key, disabled_key in TOGGLE_DISABLED_HOVER.items():
        source = cfg.get(hover_key, '')
        disabled = cfg.get(disabled_key, '')
        record = bindings[hover_key] = {
            'source': source, 'disabledSource': disabled, 'disabledKey': disabled_key,
        }
        if source != disabled:
            record['reason'] = 'Distinct disabled-hover state has no target component slot'
            builder.report['warnings'].append({'code': 'toggle_state_sfx_disabled_hover_unmapped',
                'node': owner, 'key': hover_key, **record})
        elif not source:
            record['empty'] = True
        elif target := bindings[disabled_key].get('targetNode'):
            record['sameAs'] = disabled_key
            record['targetNode'] = target
        else:
            record['reason'] = bindings[disabled_key]['reason']


def bind_control_sfx(builder):
    capabilities = builder.visual_assets.get('hdCapabilities', {})
    for owner, cfg in builder.sections.items():
        control = CONTROLS.get(cfg.get('._WndType'))
        if control is None:
            continue
        component_type, capability, enabled_field, slots = control
        is_toggle = component_type == 'cc.Toggle'
        source_keys = slots.keys() | TOGGLE_DISABLED_HOVER.keys() if is_toggle else slots.keys()
        if not any(cfg.get(key) for key in source_keys):
            continue
        node = builder.objects[builder.node_ids[owner]]
        component = next(c for c in _components(builder, node) if c['__type__'] == component_type)
        bindings = builder.visual_bindings.setdefault(owner, {}).setdefault('stateSFX', {})
        for key, field in slots.items():
            source = cfg.get(key, '')
            if not source and key not in cfg:
                continue
            record = bindings[key] = {'source': source, 'field': field}
            if not source:
                continue
            try:
                if not capabilities.get(capability):
                    raise ValueError(f'Target does not support {component_type} state SFX')
                target_id = _resolve_target(builder, owner, source)
            except ValueError as exc:
                record['reason'] = str(exc)
                code = 'toggle_state_sfx_unmapped' if is_toggle else 'button_state_sfx_unmapped'
                builder.report['warnings'].append({'code': code,
                    'node': owner, 'key': key, **record})
                continue
            component[enabled_field] = True
            component[field] = {'__id__': target_id}
            record['targetNode'] = builder.objects[target_id]['_name']
        if is_toggle:
            _report_disabled_hover(builder, owner, cfg, bindings)
