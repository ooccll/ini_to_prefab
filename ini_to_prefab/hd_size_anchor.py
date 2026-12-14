"""Read the independent KGUI size relation for the HD Widget."""
from dataclasses import dataclass

from .hd_anchor_geometry import is_client_position, resolve_anchor_target


STRETCH_FIELDS = {'StretchAnchorDst', 'StretchAnchorArgs'}
MAX_FLOAT32 = float.fromhex('0x1.fffffep127')


@dataclass(frozen=True)
class SizeAnchor:
    target: str | None  # None is the viewport, independent of every Prefab node.
    offsets: tuple[float | None, float | None]
    target_role: str | None = None  # Resolve an internal child of target after simplification.


def warn_size_anchor(report, name, cfg, reason, **extra):
    report['warnings'].append({
        'code': 'hd_size_widget_static', 'node': name, 'reason': reason,
        'source': {key: cfg[key] for key in sorted(STRETCH_FIELDS) if key in cfg}, **extra,
    })


def _axis_offset(flag, text):
    if flag == 'false':
        return None
    if flag != 'true':
        raise ValueError('尺寸跟随开关必须为 true 或 false')
    try:
        value = float(text)
        # The HD exporter stores offsets as FlatBuffers floats.
        if abs(value) <= MAX_FLOAT32:
            return value
    except ValueError:
        pass
    raise ValueError('尺寸增量必须是可导出的有限数值')


def _offsets(name, cfg, args, report):
    parts = [part.strip() for part in args.split(',')]
    if len(parts) != 4:
        raise ValueError('尺寸关联需要宽度开关、宽度增量、高度开关和高度增量')
    offsets = []
    for axis, flag, value in (('width', *parts[:2]), ('height', *parts[2:])):
        try:
            offset = _axis_offset(flag, value)
        except ValueError as exc:
            warn_size_anchor(report, name, cfg, str(exc), axes=[axis])
            offset = None
        offsets.append(offset)
    return tuple(offsets)


def separate_size_anchors(sections, report, *, fullscreen=False, node_targets=True, fullscreen_position=False):
    """Keep the existing position resolver from consuming stretch as edge margins."""
    positions = sections.copy()
    specs = {}
    for name, cfg in sections.items():
        if STRETCH_FIELDS.isdisjoint(cfg):
            continue
        path = cfg.get('StretchAnchorDst', '').strip()
        viewport = path == 'client' and fullscreen
        if not (node_targets or viewport or (fullscreen_position and is_client_position(cfg))):
            continue  # Older targets still combine ordinary position and stretch on the same Widget.
        positions[name] = {key: value for key, value in cfg.items() if key not in STRETCH_FIELDS}
        args = cfg.get('StretchAnchorArgs', 'true,0,true,0')
        if not path or not args:
            continue
        try:
            offsets = _offsets(name, cfg, args, report)
            if offsets == (None, None):
                continue
            if not cfg.get('._WndType', '').startswith('Wnd') and int(cfg.get('IntPos') or 0):
                raise ValueError('旧 Item 的 IntPos 会对尺寸向下取整，Widget 无对应取整选项')
            target = None
            if not viewport:
                if not node_targets:
                    raise ValueError('目标工程无法独立导出该尺寸关联')
                target = resolve_anchor_target(name, path, sections)
                if target not in sections or target == name:
                    raise ValueError('尺寸目标必须是同一 Prefab 中的其它节点')
            specs[name] = SizeAnchor(target, offsets)
        except ValueError as exc:
            warn_size_anchor(report, name, cfg, str(exc))
    return positions, specs
