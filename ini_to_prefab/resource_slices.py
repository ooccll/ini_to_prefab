"""Shared SpriteFrame borders, collected before resource publication."""
from __future__ import annotations

SLICE_TYPES = {10, 11, 12, 17, 18, 19}


def slice_requirements(uses, groups=None, *, direct=False, checkbox_defaults=False):
    from .visual import resource_frames
    result = {}
    for _, cfg, fact in uses:
        image_type = int(fact.get('resource', {}).get('imageType', cfg.get('ImageType', 0)))
        if image_type not in SLICE_TYPES:
            continue
        states = {'normal': [{'frame_index': 0}]} if direct else resource_frames(
            cfg, fact, groups or {}, checkbox_defaults=checkbox_defaults)
        for frames in states.values():
            for frame in frames:
                result.setdefault(int(frame['frame_index']), set()).add(image_type)
    return result


def apply_frame_slices(sub, image_types):
    """Union requested axes with published axes; ordinary uses never clear borders."""
    from .visual import slice_borders
    types = set(image_types) & SLICE_TYPES
    if not types:
        return
    horizontal = bool(types & {10, 11, 17, 18}) or any(sub.get(k, 0) for k in ('borderLeft', 'borderRight'))
    vertical = bool(types & {10, 12, 17, 19}) or any(sub.get(k, 0) for k in ('borderTop', 'borderBottom'))
    mode = 10 if horizontal and vertical else 11 if horizontal else 12
    borders = slice_borders(int(sub['rawWidth']), int(sub['rawHeight']), mode)
    sub.update(zip(('borderLeft', 'borderRight', 'borderTop', 'borderBottom'), borders))


def apply_atlas_slices(meta, mapping, requirements):
    for name, sub in meta['subMetas'].items():
        frame, alias = mapping[name]
        if alias is None:
            apply_frame_slices(sub, requirements.get(frame, ()))


def prepare_bundle_slices(base, uses, *, direct=False):
    """Explicit legacy prepare-resources path; resolvers themselves stay read-only."""
    from .atlas import asset_file
    from .toolkit import read_json
    from .creator_atlas import write_meta, game_frames, game_json_text
    if not any(int(cfg.get('ImageType', 0)) in SLICE_TYPES for _, cfg, _ in uses):
        return
    path = asset_file(base, '.png.meta' if direct else '.plist.meta')
    meta = read_json(path)
    if direct:
        apply_frame_slices(meta['subMetas'][base.name], slice_requirements(uses, direct=True).get(0, ()))
    else:
        from .frame_mapping import read_frame_mapping
        entries = read_json(asset_file(base, '.json'))
        animations = next((e['animates'] for e in entries if e.get('name') == 'animates'), {})
        groups = {int(k): [{'frame_index': f['frame'], 'interval_ms': f['interval']} for f in v]
                  for k, v in animations.items()}
        apply_atlas_slices(meta, read_frame_mapping(base, meta['subMetas']), slice_requirements(uses, groups))
        centers = {e['name']: e.get('centerRect') for e in game_frames(meta)}
        for entry in entries:
            if centers.get(entry['name']) is not None:
                entry['centerRect'] = centers[entry['name']]
        json_path = asset_file(base, '.json')
        json_path.write_text(game_json_text(entries, json_path), encoding='utf-8', newline='')
    write_meta(path, meta)
