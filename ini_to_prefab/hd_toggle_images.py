"""Map the KGUI check box's two sets of image groups to HD Toggle sprites."""
from pathlib import Path
from subprocess import TimeoutExpired
from uuid import UUID

from .single_image import IMAGE_EXTENSIONS
from .toolkit import sha256
from .visual import animation_groups, image_key


SLOTS = {
    'UnCheckAndEnable': 'normalSprite',
    'UnCheckedAndEnableWhenMouseOver': 'hoverSprite',
    'Checking': 'pressedSprite',
    'UnCheckAndDisable': 'disabledSprite',
    'CheckAndEnable': 'checkedNormalSprite',
    'CheckedAndEnableWhenMouseOver': 'checkedHoverSprite',
    'UnChecking': 'checkedPressedSprite',
    'CheckAndDisable': 'checkedDisabledSprite',
}
DISABLED_HOVER = {
    'UnCheckedAndDisableWhenMouseOver': 'UnCheckAndDisable',
    'CheckedAndDisableWhenMouseOver': 'CheckAndDisable',
}


def _group(cfg, key, groups):
    # InitWndCheckBox reads every missing state group as zero, including the
    # disabled-hover groups. The frame at position zero in that group can have
    # any atlas frame index.
    raw = cfg.get(key)
    try:
        group = int(raw) if raw is not None else 0
    except (TypeError, ValueError):
        group = None
    frames = groups.get(group, []) if group is not None and group >= 0 else []
    return {'source': raw, 'group': group, 'frames': frames}


def _valid_uuid(data):
    if not data or 'embeddedFrame' in data:
        return False
    try:
        UUID(data['uuid'])
    except (KeyError, ValueError, TypeError, AttributeError):
        return False
    return True


def _same_animation(first, second):
    if not first or not second:
        return False
    if len(first) == len(second) == 1:
        return first[0]['frame_index'] == second[0]['frame_index']
    return first == second


def _source_groups(builder, image, record):
    if 'groups' in record:
        return {int(k): v for k, v in record['groups'].items()}, None
    from .core import _source_uitex
    options = getattr(builder.resolver, 'options', None)
    source = Path(record['source']) if record.get('source') else None
    if source is None and options is not None:
        source = _source_uitex(options.client_root, image)
    if source is None or source.suffix.casefold() != '.uitex' or not source.is_file():
        return {}, 'Source UITex animation groups unavailable'
    digest = sha256(source)
    builder.report.setdefault('resourceInputs', {})[str(source)] = digest
    try:
        groups = animation_groups(source)
    except (OSError, ValueError, RuntimeError, TimeoutExpired) as exc:
        return {}, str(exc)
    if sha256(source) != digest:
        raise RuntimeError(f'UITex changed while resolving check box image groups: {source}')
    return groups, None


def bind_toggle_images(builder):
    if not builder.visual_assets.get('hdCapabilities', {}).get('toggleImages'):
        return
    from .core import _int

    groups_by_image = {}
    for name, cfg in builder.sections.items():
        image = cfg.get('Image')
        if cfg.get('._WndType') != 'WndCheckBox' or not image:
            continue
        owner = builder.objects[builder.node_ids[name]]
        toggle = next(builder.objects[r['__id__']] for r in owner['_components']
                      if builder.objects[r['__id__']]['__type__'] == 'cc.Toggle')
        target = builder.objects[toggle['_N$target']['__id__']]
        # Toggle.js reads the target's first component as its background.
        target_components = target['_components']
        sprite = builder.objects[target_components[0]['__id__']] if target_components else {}
        has_sprite = sprite.get('__type__') == 'cc.Sprite'
        asset = image_key(image)
        record = builder.image_records.get(asset, {})
        direct = record.get('directImage') or Path(image).suffix.casefold() in IMAGE_EXTENSIONS
        if asset not in groups_by_image:
            groups_by_image[asset] = ({}, 'Standalone image has no animation groups') if direct else (
                _source_groups(builder, image, record))
        groups, reason = groups_by_image[asset]
        fact = (builder.visual_facts or {}).get('nodes', {}).get(name, {})
        image_type = _int(fact.get('resource', {}).get('imageType', cfg.get('ImageType')))
        states = {k: _group(cfg, k, groups) for k in (*SLOTS, *DISABLED_HOVER)}
        checked = toggle['_N$isChecked']
        disabled = not toggle['_N$interactable']
        initial = ('Check' if checked else 'UnCheck') + ('AndDisable' if disabled else 'AndEnable')
        binding = {'mapped': False, 'sourceStates': states, 'initialState': initial}
        builder.visual_bindings.setdefault(name, {})['toggleImages'] = binding
        if not groups:
            binding['reason'] = reason or 'Source UITex has no animation groups'
            if not direct or any(key in cfg for key in states):
                builder.report['warnings'].append({'code': 'hd_toggle_images_static', 'node': name,
                    'reason': binding['reason']})
            continue

        data_by_frame = {}
        fields = {}
        animated = []
        for key, state in states.items():
            frames = state['frames']
            if not frames:
                continue
            index = frames[0]['frame_index']
            if index not in data_by_frame:
                data_by_frame[index] = builder._resolve_frame(name, image, index, image_type)
            data = data_by_frame[index]
            if _valid_uuid(data):
                state['firstFrameUuid'] = data['uuid']
                if key in SLOTS:
                    fields[SLOTS[key]] = {'__uuid__': data['uuid']}
            if len(frames) > 1:
                animated.append(key)
            if key == initial and has_sprite:
                if state.get('firstFrameUuid') or (data and 'embeddedFrame' in data):
                    sprite['_spriteFrame'] = builder._frame_reference(data)
                    sprite['_atlas'] = {'__uuid__': data['atlas_uuid']} if data.get('atlas_uuid') else None
                    binding['initialFrame'] = index
                elif builder._is_empty_frame(image, index):
                    # A known empty frame intentionally clears the initial Sprite.
                    sprite.update(_spriteFrame=None, _atlas=None)
                    binding['initialFrame'] = index
        if animated:
            builder.report['warnings'].append({'code': 'hd_toggle_image_animation_partial', 'node': name,
                'keys': animated, 'reason': 'Toggle states display only the first frame of each source group'})
        for hover, disabled_key in DISABLED_HOVER.items():
            state = states[hover]
            disabled_state = states[disabled_key]
            same_group = state['group'] is not None and state['group'] == disabled_state['group']
            if same_group or (_same_animation(state['frames'], disabled_state['frames']) and state.get('firstFrameUuid')):
                state['equivalentTo'] = disabled_key
            else:
                builder.report['warnings'].append({'code': 'hd_toggle_disabled_hover_image_unmapped', 'node': name,
                    'key': hover, 'group': state['group'], 'disabledGroup': states[disabled_key]['group']})

        missing = [key for key, field in SLOTS.items() if field not in fields]
        if missing or not has_sprite:
            builder.report['warnings'].append({'code': 'hd_toggle_images_static', 'node': name,
                'missingStates': missing, 'targetHasSprite': has_sprite})
            continue
        toggle.update(transition=2, enableCheckedSprites=True)
        toggle['_N$transition'] = 2
        toggle['_N$enableCheckedSprites'] = True
        for field, reference in fields.items():
            toggle[field] = toggle['_N$' + field] = reference
        binding['mapped'] = True
