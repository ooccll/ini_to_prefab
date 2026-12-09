"""Map the KGUI check box's two sets of image groups to HD Toggle sprites."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import plistlib
from subprocess import CalledProcessError, TimeoutExpired
from uuid import UUID

from PIL import Image

from .single_image import IMAGE_EXTENSIONS
from .toolkit import sha256
from .visual import BUTTON_GROUP_KEYS, control_animation_group, image_key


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
TRANSPARENT_ATLAS = Path('UIAtlas/UICommon/CommonPanel')
TRANSPARENT_FRAME = 'UICommon_CommonPanel_konganniu1_0.png'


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


def _unavailable_state(builder, image, state, groups):
    group = state['group']
    if group is None:
        return 'invalid_source_group'
    if group == -1:
        # KAnimateImageMgr::SetGroup(-1) leaves the previous group selected.
        return 'source_keeps_previous_group'
    if group not in groups:
        return 'source_group_out_of_range'
    frames = state['frames']
    if not frames:
        return 'source_group_has_no_frames'
    index = frames[0]['frame_index']
    if reason := builder._missing_image_reason(image, index):
        return reason
    if builder._is_empty_frame(image, index):
        return 'source_frame_empty'
    return 'sprite_frame_unresolved'


def _source_file(builder, image, record):
    from .core import _source_uitex
    options = getattr(builder.resolver, 'options', None)
    if record.get('source'):
        return Path(record['source'])
    return _source_uitex(options.client_root, image) if options is not None else None


def prepare_transparent_page_frame(hd, manifest, section_sets):
    toggles = manifest['hdCapabilities'].get('toggleImages')
    if not any(
        (toggles and cfg.get('._WndType') == 'WndPageSet' and any(key.startswith('CheckBox_') for key in cfg))
        or (cfg.get('._WndType') == 'WndButton' and cfg.get('Image', '').casefold().endswith('.uitex')
            and any(cfg.get(key) for key in BUTTON_GROUP_KEYS.values()))
        for sections in section_sets for cfg in sections.values()
    ):
        return
    # The staged atlas is the one the converted Prefab will resolve first.
    staged = Path(manifest['assetsRoot']) / TRANSPARENT_ATLAS if manifest.get('assetsRoot') else None
    base = staged if staged is not None and staged.with_suffix('.plist').exists() else (
        hd.project / 'assets' / TRANSPARENT_ATLAS)
    suffixes = ('.plist', '.plist.meta', '.png', '.png.meta', '.json')
    paths = {suffix: base.with_suffix(suffix) for suffix in suffixes}
    if not all(path.is_file() for path in paths.values()):
        return
    files = hd.read_inputs(paths.values())
    entries = {suffix: files[path.resolve()] for suffix, path in paths.items()}
    try:
        from .creator_atlas import parse_numbers
        plist = plistlib.loads(entries['.plist'])
        frame = plist['frames'][TRANSPARENT_FRAME]
        meta = json.loads(entries['.plist.meta'].decode('utf-8-sig'))
        sprite = meta['subMetas'][TRANSPARENT_FRAME]
        atlas_uuid = str(UUID(meta['uuid']))
        sprite_uuid = str(UUID(sprite['uuid']))
        texture_uuid = str(UUID(json.loads(entries['.png.meta'].decode('utf-8-sig'))['uuid']))
        x, y, w, h = parse_numbers(frame['frame'], 4)
        if (frame['rotated'] or plist['metadata']['textureFileName'] != base.with_suffix('.png').name
                or sprite['importer'] != 'sprite-frame' or sprite['rawTextureUuid'] != texture_uuid
                or meta['rawTextureUuid'] != texture_uuid
                or [sprite[key] for key in ('trimX', 'trimY', 'width', 'height')] != [x, y, w, h]):
            return
        game_frames = json.loads(entries['.json'].decode('utf-8-sig'))
        game_frame = next(entry for entry in game_frames if entry.get('name') == TRANSPARENT_FRAME)
        if game_frame['rotated'] or game_frame['rect'] != {'x': x, 'y': y, 'w': w, 'h': h}:
            return
        with Image.open(BytesIO(entries['.png'])) as png:
            # Include a surrounding pixel so bilinear filtering stays transparent.
            if not (x > 0 and y > 0 and 0 < w < png.width - x and 0 < h < png.height - y):
                return
            alpha = png.convert('RGBA').getchannel('A')
            if alpha.crop((x - 1, y - 1, x + w + 1, y + h + 1)).getbbox():
                return
    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration, plistlib.InvalidFileException):
        return
    manifest['transparentPageFrame'] = {
        'uuid': sprite_uuid, 'atlasUuid': atlas_uuid,
        'asset': TRANSPARENT_ATLAS.with_suffix('.plist').as_posix() + '@' + TRANSPARENT_FRAME,
    }


def _transparent_source_origin(builder, image, record):
    from .resource_identity import source_fingerprint
    is_diced = getattr(builder.resolver, 'source_uitex_is_diced', None)
    if is_diced is None or is_diced(image) is not False:
        return False
    try:
        fingerprints = record.get('sourceTextures')
        if not fingerprints:
            source = _source_file(builder, image, record)
            if source is None or not source.is_file():
                return False
            fingerprints = source_fingerprint(source).get('sourceTextures', {})
        if len(fingerprints) != 1:
            return False
        path, digest = next(iter(fingerprints.items()))
        raw = Path(path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise RuntimeError(f'UITex texture changed while resolving control image groups: {path}')
        with Image.open(BytesIO(raw)) as texture:
            transparent = texture.convert('RGBA').getpixel((0, 0))[3] == 0
    except (OSError, ValueError, CalledProcessError, TimeoutExpired):
        return False
    if transparent:
        builder.report.setdefault('resourceInputs', {})[path] = digest
    return transparent


def transparent_button_groups(builder, cfg, states, image_type):
    """Find explicit states that KWndButton draws without an opaque background."""
    from .core import _int

    if (not builder.visual_assets.get('transparentPageFrame') or cfg.get('._WndType') != 'WndButton'
            or image_type != 0 or _int(cfg.get('AnimateType')) != 0 or not any(states.values())):
        return {}
    image = cfg['Image']
    groups, _ = builder._control_image_groups(image)
    if not groups:
        return {}
    last_group = max(groups)
    transparent = {}
    candidates = {}
    for state, key in BUTTON_GROUP_KEYS.items():
        if state not in states or states[state]:
            continue
        group = control_animation_group(cfg, key, groups)['group']
        if group == -1:
            # KWndButton::OnPaint skips the image in this state.
            transparent[state] = group
        elif group is not None and group > last_group:
            candidates[state] = group
    if not candidates:
        return transparent
    asset = image_key(image)
    cache = builder.control_transparent_origins
    if asset not in cache:
        cache[asset] = _transparent_source_origin(builder, image, builder.image_records.get(asset, {}))
    if cache[asset]:
        transparent.update(candidates)
    return transparent


def bind_toggle_images(builder):
    if not builder.visual_assets.get('hdCapabilities', {}).get('toggleImages'):
        return
    from .core import _int

    transparent_origins = {}
    page_tabs = {tab for group in builder.page_defaults if group['status'] == 'applied'
                 for tab, page in builder.page_groups[group['pageSet']] if page in group['treeOrder']}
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
        groups, reason = builder._control_image_groups(image)
        fact = (builder.visual_facts or {}).get('nodes', {}).get(name, {})
        image_type = _int(fact.get('resource', {}).get('imageType', cfg.get('ImageType')))
        states = {k: control_animation_group(cfg, k, groups) for k in (*SLOTS, *DISABLED_HOVER)}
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
                elif builder._is_empty_frame(image, index) or builder._missing_image_reason(image, index):
                    sprite.update(_spriteFrame=None, _atlas=None)
                    binding['initialFrame'] = index
        if animated:
            builder.report['warnings'].append({'code': 'hd_toggle_image_animation_partial', 'node': name,
                'keys': animated, 'reason': 'Toggle states display only the first frame of each source group'})
        transparent = builder.visual_assets.get('transparentPageFrame')
        empty_states = []
        if transparent and name in page_tabs and has_sprite and image_type == 0 and _int(cfg.get('AnimateType')) == 0:
            # KGUI writes each out-of-range group and samples the zero source
            # rect at UV=(0,0). Each disabled state and its hover must both
            # use that proven transparent result.
            last_group = max(groups)
            candidates = [key for hover, key in DISABLED_HOVER.items()
                          if all((states[state]['group'] or 0) > last_group for state in (hover, key))]
            complete = set(SLOTS.values()).issubset(fields.keys() | {SLOTS[key] for key in candidates})
            if candidates and complete:
                if asset not in transparent_origins:
                    transparent_origins[asset] = _transparent_source_origin(builder, image, record)
                if transparent_origins[asset]:
                    empty_states = candidates
                    for key in empty_states:
                        fields[SLOTS[key]] = {'__uuid__': transparent['uuid']}
                    binding['transparentDisabledStates'] = {'states': empty_states, **transparent}
                    if initial in empty_states:
                        sprite['_spriteFrame'] = {'__uuid__': transparent['uuid']}
                        sprite['_atlas'] = {'__uuid__': transparent['atlasUuid']}
        for hover, disabled_key in DISABLED_HOVER.items():
            state = states[hover]
            disabled_state = states[disabled_key]
            same_group = state['group'] is not None and state['group'] == disabled_state['group']
            if disabled_key in empty_states or same_group or (
                _same_animation(state['frames'], disabled_state['frames']) and state.get('firstFrameUuid')
            ):
                state['equivalentTo'] = disabled_key
            else:
                builder.report['warnings'].append({'code': 'hd_toggle_disabled_hover_image_unmapped', 'node': name,
                    'key': hover, 'group': state['group'], 'disabledGroup': states[disabled_key]['group']})

        missing = [key for key, field in SLOTS.items() if field not in fields]
        if missing or not has_sprite:
            unavailable = {key: _unavailable_state(builder, image, states[key], groups)
                           for key in missing}
            builder.report['warnings'].append({'code': 'hd_toggle_images_static', 'node': name,
                'missingStates': missing, 'unavailableStates': unavailable, 'targetHasSprite': has_sprite})
            if 'frame_out_of_range' in unavailable.values():
                # Keep the available references for editing. The HD runtime's
                # checked sprite transition requires all eight fields.
                for field in SLOTS.values():
                    toggle[field] = toggle['_N$' + field] = fields.get(field)
            continue
        toggle.update(transition=2, enableCheckedSprites=True)
        toggle['_N$transition'] = 2
        toggle['_N$enableCheckedSprites'] = True
        for field, reference in fields.items():
            toggle[field] = toggle['_N$' + field] = reference
        binding['mapped'] = True
