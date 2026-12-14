"""Translate KGUI point and size relations into HD Widget margins."""
import math

from .audit import EXTERNAL_LAYERS
from .responsive import ANCHORS


# Bare sides have no coordinate on the other axis in KGUI CalcRelativePosition.
SIDES = dict(ANCHORS, TOP=(None, 0), BOTTOM=(None, 1), LEFT=(0, None), RIGHT=(1, None))
ITEM_HANDLES = {'Handle', 'TreeLeaf', 'FlexHandle'}
FLOW = {'WndList', 'WndTreeList', 'WndFlexContainer', 'FlexHandle'}
H_FIELDS = (('_left', 8, 1), ('_horizontalCenter', 16, 1), ('_right', 32, -1))
V_FIELDS = (('_top', 1, 1), ('_verticalCenter', 2, -1), ('_bottom', 4, -1))
AXES = (('x', 'w', 'Width', H_FIELDS), ('y', 'h', 'Height', V_FIELDS))


def _window(cfg):
    return cfg.get('._WndType', '').startswith('Wnd')


def _parent_alias(path, parent):
    return path in (parent, 'parent', '..', '../', '..\\')


def is_client_position(cfg):
    return cfg.get('AnchorDst', '').strip() == 'client'


def has_cross_anchor(name, sections, *, cross_widgets=True):
    cfg = sections[name]
    if is_client_position(cfg):
        return True  # An ancestor Widget can target the root even without the HD extension.
    if not cross_widgets:
        return False
    parent = cfg.get('._Parent')
    paths = [cfg.get('AnchorDst'), cfg.get('StretchAnchorDst')]
    if not any(paths):
        return False
    if parent not in sections:
        return True
    if any(path and not _parent_alias(path, parent) for path in paths):
        return True
    sides = [s.strip().upper() for s in cfg.get('AnchorArgs', '').split(',')[:2]]
    return ((_window(cfg) and cfg.get('AnchorDefault', '0') not in ('', '0'))
            or (len(sides) == 2 and (sides[0] != sides[1] or sides[0] in {'TOP', 'BOTTOM', 'LEFT', 'RIGHT'})))


def _root(name, sections):
    visited = set()
    while sections[name].get('._Parent') in sections:
        if name in visited:
            raise ValueError('Anchor source parent cycle')
        visited.add(name)
        name = sections[name]['._Parent']
    return name


def _lookup(start, path, sections, *, item_path=False):
    """UILookup walks relative segments; Wnd children ignore case, item names do not."""
    current = start
    lua_relative = not item_path and './' in path
    for segment in path.replace('\\', '/').split('/'):
        if not segment or (lua_relative and segment == '.'):
            continue
        if segment == '..':
            parent = sections[current].get('._Parent')
            if parent not in sections:
                return None
            # Lua GetParent can return a top-level item's owner window.
            # KItemNull::GetItemByTreePath alone cannot cross that boundary.
            if not _window(sections[current]) and _window(sections[parent]) and not lua_relative:
                return None
            current = parent
            continue
        if _window(sections[current]):
            matches = [key for key, cfg in sections.items()
                       if cfg.get('._Parent') == current and _window(cfg) and key.casefold() == segment.casefold()]
            if len(matches) > 1:
                raise ValueError('Ambiguous case-insensitive window name in anchor path')
            if not matches:
                return None
            current = matches[0]
        else:
            if (sections[current].get('._WndType') not in ITEM_HANDLES or segment not in sections or
                    sections[segment].get('._Parent') != current or _window(sections[segment])):
                return None
            current = segment
    return current


def resolve_anchor_target(name, path, sections):
    path = path.strip()
    parent = sections[name].get('._Parent')
    if _parent_alias(path, parent):
        return parent
    root = _root(name, sections)
    if path == 'root':
        return root
    parts = path.split(',')
    if (path == 'client' or len(parts) > 2 or path.startswith(('/', '\\')) or
            parts[0].replace('\\', '/').split('/')[0] in EXTERNAL_LAYERS):
        raise ValueError('Anchor target is external or has an unsupported path')
    # c_call_func.lua LookupRelObj tries UILookup from the source before frame:Lookup.
    for start in (name, root):
        target = _lookup(start, parts[0], sections)
        if target is None:
            continue
        if len(parts) == 1:
            return target
        if not _window(sections[target]):
            continue
        handles = [key for key, cfg in sections.items() if cfg.get('._Parent') == target
                   and cfg.get('._WndType') in ITEM_HANDLES]
        if len(handles) == 1:
            item = _lookup(handles[0], parts[1], sections, item_path=True)
            if item is not None:
                return item
        elif handles:
            raise ValueError('Window anchor target has multiple ItemHandles')
    raise ValueError('Anchor path does not resolve in the source frame')


def _snapshot_facts(name, target, layout):
    nodes = (layout or {}).get('nodes', {})
    source = nodes.get(name, {})
    dest = nodes.get(target, {})
    sid = source.get('snapshot')
    if sid != dest.get('snapshot'):
        snapshots = layout.get('snapshots', [])
        if not isinstance(sid, int) or not 0 <= sid < len(snapshots):
            raise ValueError('Anchor endpoints have no common layout snapshot')
        raw = next((n for n in snapshots[sid].get('nodes', []) if n['name'] == target), {})
        dest = {'status': raw.get('layoutStatus'), 'rect': raw.get('stableRect')}
    return source, dest


def _anchor_controls(sources, axis, path):
    fact = sources.get(axis, {})
    return fact.get('known') and fact.get('source') == 'anchor' and fact.get('target') == path


def measured_runtime_root(name, target, sections, layout):
    """A script-driven root still has a usable design frame for a proven incoming anchor."""
    cfg = sections[name]
    if (target not in sections or sections[target].get('._Parent') in sections or
            name == target or is_client_position(cfg)):
        return False
    source, dest = _snapshot_facts(name, target, layout)
    if source.get('status') != 'final' or dest.get('status') != 'runtime-unknown':
        return False
    sides = SIDES.get(cfg.get('AnchorArgs', '').split(',')[0].strip().upper())
    path = cfg.get('AnchorDst', '').strip()
    facts = source.get('sources', {})
    if not sides or not path:
        return False
    return all(_anchor_controls(facts, axis, path) for axis, side in zip(('x', 'y'), sides) if side is not None)


def _final_rects(name, target, sections, layout):
    source, dest = _snapshot_facts(name, target, layout)
    target_statuses = ('final',)
    if dest.get('status') == 'runtime-unknown' and measured_runtime_root(name, target, sections, layout):
        target_statuses += ('runtime-unknown',)
    rects = []
    for fact, statuses in ((source, ('final',)), (dest, target_statuses)):
        rect = fact.get('rect') or {}
        if (fact.get('status') not in statuses or
            not all(isinstance(rect.get(k), (int, float)) and math.isfinite(rect[k]) for k in ('x', 'y', 'w', 'h')) or
            rect['w'] < 0 or rect['h'] < 0):
            raise ValueError('Both anchor endpoints require final geometry in the same snapshot')
        rects.append(rect)
    return rects


def _fixed_size(cfg, key, size):
    try:
        return not _dynamic_size(cfg) and float(cfg.get(key, '')) == size
    except ValueError:
        return False


def _dynamic_size(cfg):
    kind = cfg.get('._WndType')
    # InitRawWndWindow uses Width/Height directly. A leftover item AutoSize
    # key cannot resize a plain window. Real size anchors are checked per axis.
    return (kind in FLOW or (kind != 'WndWindow' and cfg.get('AutoSize', '0') not in ('0', '')) or
            (kind == 'Text' and cfg.get('ShowAll', '1') != '0') or
            (kind in ITEM_HANDLES and not (cfg.get('Width') or cfg.get('Height'))))


def _args(text):
    parts = [token.strip() for token in text.split(',')]
    if len(parts) != 4:
        raise ValueError('Anchor requires a complete four-value declaration')
    return parts


def _number(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError('Anchor offset must be finite')
    return value


def frame_anchor_offsets(sections, layout):
    """Recover the source-space displacement when the probe anchored a frame at its declared size."""
    offsets = {}
    for name, cfg in sections.items():
        path = cfg.get('AnchorDst', '').strip()
        if (cfg.get('._WndType') not in {'Image', 'Animate'} or cfg.get('AutoSize') != '1'
                or not path or path == 'client' or cfg.get('ImageWidth') or cfg.get('ImageHeight')):
            continue
        try:
            # With a missing extent the probe already uses the frame for both axes.
            # KGUI IntPos floors absolute positions even after the target moves.
            if min(int(cfg['Width']), int(cfg['Height'])) <= 0 or int(cfg.get('IntPos') or 0):
                continue
            target = resolve_anchor_target(name, path, sections)
            source, dest = _final_rects(name, target, sections, layout)
            sources = layout['nodes'][name].get('sources', {})
            s, r, dx, dy = _args(cfg.get('AnchorArgs', ''))
            sides, relative = SIDES[s.upper()], SIDES[r.upper()]
            displacement = [0, 0]
            for i, offset in enumerate((dx, dy)):
                side, rel = sides[i], relative[i]
                if side is None or rel is None:
                    continue
                coord, extent, key, _ = AXES[i]
                if not _anchor_controls(sources, coord, path):
                    break
                size = source[extent]
                origin = dest[coord] + _number(offset)
                delta = origin + rel * dest[extent] - side * size - source[coord]
                if abs(delta) <= 1e-6:
                    continue
                dim = sources.get(key.lower(), {})
                declared = int(cfg[key])
                # ini_render uses integer midpoints of the declared box for
                # placement, then reports the actual frame extent for drawing.
                measured = origin + math.floor(rel * dest[extent]) - math.floor(side * declared)
                if (not dim.get('known') or dim.get('source') != 'image-frame'
                        or abs(source[coord] - measured) > 1e-6):
                    break
                displacement[i] = delta
            else:
                if any(displacement):
                    offsets[name] = tuple(displacement)
        except (ValueError, KeyError, OverflowError):
            continue  # The ordinary Widget checks report unresolved geometry.
    return offsets


def _map_axis(attrs, cfg, source, dest, i, side, relative, offset, stretch, size_follows, *, check_position):
    coord, extent, key, fields = AXES[i]
    if (side is None) != (relative is None):
        raise ValueError('Bare source and target sides must constrain the same axes')
    if side is None:
        if stretch is not None:
            raise ValueError('Size binding without a position binding cannot track a separate node')
        return
    size = source[extent]
    if check_position:
        expected = dest[coord] + relative * dest[extent] + offset - side * size
        if abs(source[coord] - expected) > 1e-6:
            raise ValueError('Declared anchor differs from the final source geometry')
    if stretch is not None:
        if (side != relative or dest[extent] + stretch <= 0 or
                abs(size - dest[extent] - stretch) > 1e-6):
            raise ValueError('Anchor and stretch geometry cannot share fixed edge margins')
        if _dynamic_size(cfg):
            raise ValueError('Widget stretch competes with source content sizing')
        leading = offset - side * stretch
        attrs[fields[0][0]] = leading
        attrs[fields[2][0]] = -stretch - leading
        attrs['_alignFlags'] |= fields[0][1] | fields[2][1]
    else:
        if side != relative and (size_follows or not _fixed_size(cfg, key, size)):
            raise ValueError('Different anchor points require a fixed source extent')
        field, flag, sign = fields[int(relative * 2)]
        attrs[field] = sign * (offset + (relative - side) * size)
        attrs['_alignFlags'] |= flag


def cross_widget_specs(objects, sections, layout, *, cross_widgets=True, size_anchors=None, frame_offsets=None,
                       fullscreen=False, instance_root=None):
    if frame_offsets is None:
        frame_offsets = frame_anchor_offsets(sections, layout) if cross_widgets else {}
    names = [name for name in sections
             if name in frame_offsets or has_cross_anchor(name, sections, cross_widgets=cross_widgets)]
    sizes = {}
    if any(is_client_position(sections[name]) for name in names):
        for obj in objects:
            origin = obj.get('_migrationOrigin', {})
            if obj.get('__type__') == 'cc.Node' and origin.get('kind') == 'source':
                size = obj['_contentSize']
                sizes[origin['section']] = {'w': size['width'], 'h': size['height']}
    size_anchors = size_anchors or {}
    return {name: cross_widget_spec(name, sections, layout, design_sizes=sizes,
                                    fullscreen=fullscreen and name != instance_root,
                                    size_anchor=size_anchors.get(name), frame_offset=frame_offsets.get(name)) for name in names}


def cross_widget_spec(name, sections, layout, *, size_anchor=None, design_sizes=None, frame_offset=None, fullscreen=False):
    if not frame_offset and not has_cross_anchor(name, sections):
        return None, None, None
    cfg = sections[name]
    parent_cfg = sections.get(cfg.get('._Parent'), {})
    client = is_client_position(cfg)
    viewport = fullscreen and client
    target = None
    try:
        if not parent_cfg and not viewport:
            raise ValueError('Root or external source has no parent coordinate frame')
        if (parent_cfg.get('._WndType') in FLOW or
                (parent_cfg.get('._WndType') == 'Handle' and int(parent_cfg.get('HandleType') or 0)) or
                (parent_cfg.get('._WndType') == 'WndContainer' and int(parent_cfg.get('ContainerType') or 0)
                 and _window(cfg))):
            raise ValueError('Parent layout controls source placement')
        if _window(cfg) and int(cfg.get('AnchorDefault') or 0):
            raise ValueError('AnchorDefault disables the initial window position binding')
        if not cfg.get('AnchorDst') or not cfg.get('AnchorArgs'):
            raise ValueError('Cross-node Widget requires a source position relation')
        if not viewport:
            target = _root(name, sections) if client else resolve_anchor_target(name, cfg['AnchorDst'], sections)
        if name == target:
            raise ValueError('Widget cannot target itself')
        s, r, dx, dy = _args(cfg['AnchorArgs'])
        sides = SIDES.get(s.upper()), SIDES.get(r.upper())
        if None in sides:
            raise ValueError('Unknown source or target anchor point')
        deltas = [None, None]
        if cfg.get('StretchAnchorDst'):
            bw, dw, bh, dh = _args(cfg.get('StretchAnchorArgs') or 'true,0,true,0')
            for i, (flag, value) in enumerate(((bw, dw), (bh, dh))):
                if flag not in ('true', 'false'):
                    raise ValueError('Invalid source stretch flag')
                if flag == 'true':
                    deltas[i] = _number(value)
            if deltas != [None, None] and (viewport or resolve_anchor_target(name, cfg['StretchAnchorDst'], sections) != target):
                raise ValueError('Position and size constraints use different targets')
        if client:
            # Native fullscreen margins need only the source extent. Older targets
            # also need the root extent to approximate the client rectangle.
            if not design_sizes or name not in design_sizes or (not viewport and target not in design_sizes):
                raise ValueError('Client anchor requires the generated node sizes')
            source = design_sizes[name]
            dest = None if viewport else design_sizes[target]
        else:
            source, dest = _final_rects(name, target, sections, layout)
            if frame_offset:
                source = dict(source, x=source['x'] + frame_offset[0], y=source['y'] + frame_offset[1])
        attrs = {'_alignFlags': 0, '_originalWidth': source['w'], '_originalHeight': source['h']}
        for field, _, _ in (*H_FIELDS, *V_FIELDS):
            attrs[field] = 0
            attrs['_isAbs' + field[1].upper() + field[2:]] = True
        for i, delta in enumerate((dx, dy)):
            size_follows = size_anchor is not None and size_anchor.offsets[i] is not None
            _map_axis(attrs, cfg, source, dest, i, sides[0][i], sides[1][i], _number(delta),
                      deltas[i], size_follows, check_position=not client)
        if viewport:
            attrs['_N$targetType'] = 1
    except ValueError as exc:
        return target, None, str(exc)
    return target, attrs, None
