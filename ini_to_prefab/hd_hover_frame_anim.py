"""Bind legacy hover sequences to the HD engine's native atlas animation."""
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import re

from .visual import control_animation_group, image_key


BUTTON_HOVER = ('MouseOverGroup',)
TOGGLE_HOVER = ('UnCheckedAndEnableWhenMouseOver', 'CheckedAndEnableWhenMouseOver')
ATLAS_FRAME = re.compile(r'(.*)_([0-9]+)(?:\.[^./]+)?')


def _split_frame_name(name):
    match = ATLAS_FRAME.fullmatch(name)
    if match and match[1]:
        digits = match[2].lstrip('0') or '0'
        # Match the DX atlas picker and exporter's Number.isSafeInteger check.
        if len(digits) <= 16 and (index := int(digits)) <= 2**53 - 1:
            return match[1], index
    return None, None


def _atlas_groups(builder, path):
    meta_path = Path(path + '.meta')
    raw = meta_path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    inputs = builder.report.setdefault('resourceInputs', {})
    if inputs.setdefault(str(meta_path), digest) != digest:
        raise RuntimeError(f'Atlas metadata changed while resolving hover animation: {meta_path}')
    meta = json.loads(raw.decode('utf-8'))
    groups = defaultdict(list)
    for name, info in meta['subMetas'].items():
        group, index = _split_frame_name(name)
        if group is not None:
            groups[group].append((index, name, info.get('uuid')))
    return meta['uuid'], groups


def _target_group(builder, name, image, sequence, atlas_cache):
    resolved = [builder._resolve_frame(name, image, frame['frame_index']) for frame in sequence]
    if any(not data or not all(data.get(k) for k in ('uuid', 'atlas_uuid', 'path', 'frame_name'))
           for data in resolved):
        raise ValueError('Some hover frames do not resolve to SpriteFrames in an atlas')
    path = resolved[0]['path']
    if any(data['path'] != path for data in resolved):
        raise ValueError('Hover frames do not belong to a single atlas')
    if path not in atlas_cache:
        atlas_cache[path] = _atlas_groups(builder, path)
    atlas_uuid, groups = atlas_cache[path]
    group, _ = _split_frame_name(resolved[0]['frame_name'])
    selected = groups.get(group, [])
    indices = {index for index, _, _ in selected}
    frames = [(data['frame_name'], data['uuid']) for data in resolved]
    if (any(data['atlas_uuid'] != atlas_uuid for data in resolved) or len(indices) != len(selected)
            or [(frame, uuid) for _, frame, uuid in sorted(selected)] != frames):
        raise ValueError('No DX atlas group matches the complete source frame order')
    return atlas_uuid, group, [frame for frame, _ in frames]


def bind_hover_frame_animations(builder):
    caps = builder.visual_assets.get('hdCapabilities', {})
    mapped = {}
    atlas_cache = {}
    for name, cfg in builder.sections.items():
        source_type, image = cfg.get('._WndType'), cfg.get('Image')
        if source_type not in {'WndButton', 'WndCheckBox'} or not image:
            continue
        button = source_type == 'WndButton'
        capability = caps.get('buttonHoverFrameAnim' if button else 'toggleHoverFrameAnim')
        if not capability and not builder.image_records.get(image_key(image), {}).get('groups'):
            continue
        groups, _ = builder._control_image_groups(image)
        keys = BUTTON_HOVER if button else TOGGLE_HOVER
        states = {key: control_animation_group(cfg, key, groups) for key in keys}
        sequences = [state['frames'] for state in states.values()]
        if not any(len(frames) > 1 for frames in sequences):
            continue
        sequence = sequences[0]
        binding = {'mapped': False, 'image': image, 'sourceStates': states}
        builder.visual_bindings.setdefault(name, {})['hoverFrameAnim'] = binding
        try:
            if not capability:
                raise ValueError('Target engine and exporter lack native HoverFrameAnim support')
            if any(frames != sequence for frames in sequences[1:]):
                raise ValueError('DX Toggle uses one hover animation for both checked states')
            interval = sequence[0]['interval_ms']
            if (not math.isfinite(interval) or interval <= 0
                    or any(frame['interval_ms'] != interval for frame in sequence)):
                raise ValueError('DX requires a single positive frame interval')
            speed = (1000 / 30) / interval
            if speed < 0.01 or not math.isfinite(speed):
                raise ValueError('Source frame interval is outside the DX hover speed range')
            atlas_uuid, group, frame_names = _target_group(builder, name, image, sequence, atlas_cache)
            owner = builder.objects[builder.node_ids[name]]
            component_type = 'cc.Button' if button else 'cc.Toggle'
            control = next(builder.objects[ref['__id__']] for ref in owner['_components']
                           if builder.objects[ref['__id__']]['__type__'] == component_type)
            control.update(hoverFrameAnimEnabled=True, hoverFrameAnimAtlas={'__uuid__': atlas_uuid},
                           hoverFrameAnimGroup=group, hoverFrameAnimPlayCount=-1, hoverFrameAnimSpeed=speed)
            binding.update(mapped=True, atlasUuid=atlas_uuid, group=group, frameNames=frame_names,
                           playCount=-1, speed=speed)
            mapped[name] = keys
        except (OSError, ValueError, KeyError, TypeError) as exc:
            binding['reason'] = str(exc)
            builder.report['warnings'].append({'code': 'hd_hover_frame_anim_static', 'node': name, **binding})

    warnings = []
    for warning in builder.report['warnings']:
        keys = mapped.get(warning.get('node'), ())
        if keys == BUTTON_HOVER and warning['code'] == 'button_state_animation_required' and warning.get('state') == 'hover':
            continue
        if keys == TOGGLE_HOVER and warning['code'] == 'hd_toggle_image_animation_partial':
            remaining = [key for key in warning['keys'] if key not in keys]
            if not remaining:
                continue
            warning = dict(warning, keys=remaining)
        warnings.append(warning)
    builder.report['warnings'][:] = warnings
