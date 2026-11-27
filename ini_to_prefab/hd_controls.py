"""Bind state styles to the existing HD controls and their actual text renderers."""
from pathlib import Path


BUTTON_FONT_STATES = (
    ('NormalFont', 'normalFontSchemeId', '_labelTextColor_normal'),
    ('MouseOverFont', 'hoverFontSchemeId', '_labelTextColor_hover'),
    ('MouseDownFont', 'pressedFontSchemeId', '_labelTextColor_click'),
    ('DisableFont', 'disabledFontSchemeId', '_labelTextColor_disable'),
)

TOGGLE_FONT_STATES = (
    ('UncheckFont', 'normalFontSchemeId', '_labelTextColor_normal'),
    *BUTTON_FONT_STATES[1:],
    ('CheckFont', 'checkedNormalFontSchemeId', None),
)


def _components(builder, node_id):
    return [builder.objects[ref['__id__']] for ref in builder.objects[node_id]['_components']]


def _verified_ttf_uuids(assets):
    known = {row['uuid'] for row in assets.get('targetFontSchemes', {}).get('schemes', {}).values()}
    for row in (*assets.get('fonts', {}).values(), assets.get('fallbackFont', {})):
        if row.get('uuid') and Path(row.get('path', '')).suffix.lower() == '.ttf':
            known.add(row['uuid'])
    return known


def _state_ids(declared, states, catalog):
    ids = {}
    errors = {}
    for key, field, _ in states:
        raw = declared.get(key, '-1')
        try:
            value = int(raw)
        except (TypeError, ValueError):
            errors[key] = 'Invalid integer'
            continue
        if value >= 0 and raw not in catalog.get('schemes', {}):
            errors[key] = catalog.get('rejected', {}).get(raw) or catalog.get('reason') or 'Unverified scheme'
        # KGUI treats every negative slot as an unset state.
        ids[field] = max(-1, value)
    return ids, errors


def _font_target(builder, name, ttf_uuids):
    # KWndButton and KWndCheckBox change all direct text items of their own
    # ItemHandle. A native HD state-font binding can name one descendant Label.
    handles = [n for n in builder.children.get(name, ())
               if builder.sections[n].get('._WndType') in {'Handle', 'FlexHandle', 'TreeLeaf'}]
    if len(handles) != 1:
        raise ValueError('Expected one direct item handle')
    text_nodes = [n for n in builder.children.get(handles[0], ())
                  if builder.sections[n].get('._WndType') == 'Text']
    if len(text_nodes) != 1:
        raise ValueError(f'Expected one direct text item, found {len(text_nodes)}')
    text = text_nodes[0]
    source_node = builder.node_ids[text]
    candidates = [source_node]
    for ref in builder.objects[source_node]['_children']:
        child = builder.objects[ref['__id__']]
        if child.get('_migrationOrigin') == {'kind': 'internal', 'owner': text, 'role': 'event-text'}:
            candidates.append(ref['__id__'])
    labels = [(nid, component) for nid in candidates for component in _components(builder, nid)
              if component['__type__'] == 'cc.Label']
    if len(labels) != 1:
        raise ValueError('Source text must export as exactly one Label')
    target_id, label = labels[0]
    if (label.get('_isSystemFontUsed') or
            (label.get('_N$file') or {}).get('__uuid__') not in ttf_uuids):
        raise ValueError('Target Label lacks a verified TTF asset')
    if any(c['__type__'] in {'cc.Button', 'cc.ProgressBar', 'cc.ScrollView', 'cc.Layout', 'cc.EditBox'}
           for c in _components(builder, target_id)):
        raise ValueError('Text renderer is exported as another node type')
    owner_id = builder.node_ids[name]
    current = target_id
    seen = set()
    while current != owner_id:
        node = builder.objects[current]
        if not node.get('_parent') or current in seen:
            raise ValueError('Target is outside the control')
        seen.add(current)
        segment = node['_name']
        parent_id = node['_parent']['__id__']
        siblings = builder.objects[parent_id]['_children']
        if (not segment or segment in {'.', '..'} or '/' in segment or '\\' in segment or
                sum(builder.objects[ref['__id__']]['_name'] == segment for ref in siblings) != 1):
            raise ValueError('Target contains an ambiguous path segment')
        if any(c['__type__'] in {'cc.ScrollView', 'cc.PageView', 'cc.EditBox'}
               for c in _components(builder, parent_id)):
            raise ValueError('Target crosses a projected content or editing node')
        current = parent_id
    return text, target_id


def _check_control_owner(builder, name, toggle):
    parent_name = builder.sections[name].get('._Parent')
    # The Toggle exporter also reads the ButtonExt of each direct child as
    # its own legacy transition. A pure Handle can disappear during folding.
    first_container = True
    while parent_name in builder.sections:
        parent = builder.sections[parent_name]
        kind = parent.get('._WndType')
        if kind == 'WndEdit':
            raise ValueError('State fonts are not exported inside EditBox')
        if toggle and first_container and kind in {'WndCheckBox', 'WndPage'}:
            raise ValueError('Parent Toggle would also export this ButtonExt as its own transition')
        if kind != 'Handle':
            first_container = False
        parent_name = parent.get('._Parent')


def button_extension(builder, owner_id):
    existing = next((c for c in _components(builder, owner_id) if c['__type__'] == 'cc.ButtonExt'), None)
    if existing:
        return existing
    extension = {
        '__type__': 'cc.ButtonExt', '_name': '', '_objFlags': 0, '_id': '',
        '_enabled': True, 'node': {'__id__': owner_id}, 'stateSFXEnabled': False,
        'freedrag': False, 'swallowTouches': True, 'touchDownHideTips': True,
        # Preserve silent clicks on editor re-save.
        'multiTouch': False, 'clickInterval': .3, 'clickSound': '', 'spriteTransTarget': None,
    }
    builder.objects[owner_id]['_components'].append({'__id__': builder.add(extension)})
    return extension


def bind_control_fonts(builder):
    from .core import _color
    catalog = builder.visual_assets.get('targetFontSchemes', {})
    capabilities = builder.visual_assets.get('hdCapabilities', {})
    ttf_uuids = _verified_ttf_uuids(builder.visual_assets)
    targets = {}
    for obj in builder.objects:
        if ref := obj.get('labelTransTarget'):
            targets[ref['__id__']] = obj['node']['__id__']
    for name, cfg in builder.sections.items():
        kind = cfg.get('._WndType')
        if kind not in {'WndButton', 'WndCheckBox'}:
            continue
        toggle = kind == 'WndCheckBox'
        capability, title = ('toggleFonts', 'Toggle') if toggle else ('buttonFonts', 'Button')
        states = TOGGLE_FONT_STATES if toggle else BUTTON_FONT_STATES
        declared = {key: cfg[key] for key, _, _ in states if cfg.get(key, '').strip()}
        ids, errors = _state_ids(declared, states, catalog)
        if not errors and not any(v >= 0 for v in ids.values()):
            continue
        binding = {'source': declared, 'mapped': False}
        builder.visual_bindings.setdefault(name, {})[capability] = binding
        owner_id = builder.node_ids[name]
        try:
            if not capabilities.get(capability):
                raise ValueError(f'Target does not expose {title} state fonts')
            if errors:
                binding['unmappedStates'] = errors
                raise ValueError('Unresolved state fonts would change the normal-state fallback')
            legacy_owner = toggle and not capabilities.get('toggleFontOwnerIsToggle')
            _check_control_owner(builder, name, legacy_owner)
            host = [c for c in _components(builder, owner_id) if c['__type__'] == 'cc.' + title]
            if len(host) != 1:
                raise ValueError(f'Target requires one cc.{title}')
            if toggle and any(c['__type__'] in {'cc.Button', 'cc.ScrollView', 'cc.EditBox', 'cc.Layout', 'cc.Label',
                                                'cc.Sprite', 'cc.RichText', 'cc.ProgressBar', 'cc.Slider'}
                              for c in _components(builder, owner_id)):
                raise ValueError('Target Toggle exports as another node type')
            source_name, target_id = _font_target(builder, name, ttf_uuids)
            if targets.get(target_id, owner_id) != owner_id:
                raise ValueError('Target Label already belongs to another control')
        except ValueError as exc:
            binding['reason'] = str(exc)
            builder.report['warnings'].append({'code': f'hd_{title.lower()}_fonts_static', 'node': name, **binding})
            continue
        state_owner = button_extension(builder, owner_id) if legacy_owner else host[0]
        state_owner.update(ids, labelTransTarget={'__id__': target_id})
        targets[target_id] = owner_id
        schemes = catalog['schemes']
        initial_rgb = builder.objects[target_id]['_color']
        colors = {}
        for key, field, color_field in states:
            if color_field is None:
                continue
            # Unset state selects the normal font; when neither is set KGUI
            # retains the current text style and the HD runtime retains it too.
            effective_key = key if ids[field] >= 0 else states[0][0]
            effective = schemes.get(declared.get(effective_key))
            rgb = effective['color'] if effective else [initial_rgb[k] for k in 'rgb']
            state_owner[color_field] = _color(*rgb)
            colors[color_field] = list(rgb)
        binding.update(mapped=True, owner=state_owner['__type__'], sourceText=source_name, targetNode=builder.objects[target_id]['_name'],
                       schemeIds=ids, colors=colors)
