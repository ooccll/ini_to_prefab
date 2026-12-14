"""Conservative parent-relative Widget mapping, checked against source geometry."""
from __future__ import annotations

import math


ANCHORS = {
    'TOPLEFT': (0, 0), 'TOP': (.5, 0), 'TOPCENTER': (.5, 0), 'TOPRIGHT': (1, 0),
    'LEFT': (0, .5), 'LEFTCENTER': (0, .5), 'CENTER': (.5, .5),
    'RIGHT': (1, .5), 'RIGHTCENTER': (1, .5),
    'BOTTOMLEFT': (0, 1), 'BOTTOM': (.5, 1), 'BOTTOMCENTER': (.5, 1), 'BOTTOMRIGHT': (1, 1),
}


def _nonzero(value):
    try:
        return float(value or 0) != 0
    except (ValueError, TypeError):
        return False


def window_flow_child(parent, child):
    """KGUI window containers arrange child windows, independently of the root Handle."""
    if not child.get('._WndType', '').startswith('Wnd'):
        return False
    kind = parent.get('._WndType')
    return kind == 'WndFlexContainer' or (kind == 'WndContainer' and _nonzero(parent.get('ContainerType')))


def flow_controls_position(parent, child):
    kind = parent.get('._WndType')
    return (kind in {'FlexHandle', 'WndList', 'WndTreeList'}
            or (kind == 'Handle' and _nonzero(parent.get('HandleType')))
            or window_flow_child(parent, child))


def parent_widget(name, parent, sections, layout):
    cfg = sections[name]
    if not any(cfg.get(k) for k in ('AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs')):
        return None, None
    if parent not in sections:
        return None, 'Root/client anchor requires a runtime viewport target'
    pcfg = sections[parent]
    if flow_controls_position(pcfg, cfg):
        return None, 'Parent layout controls placement; anchor/stretch constraints retained for review'
    allowed = {parent, 'parent', '..', '../', '..\\'}
    if cfg.get('AnchorDst') not in allowed:
        return None, 'Only explicit direct-parent anchors are mapped'
    args = [v.strip().upper() for v in cfg.get('AnchorArgs', '').split(',')]
    if len(args) != 4 or args[0] not in ANCHORS or ANCHORS.get(args[1]) != ANCHORS[args[0]]:
        return None, 'Matching source/target anchor points are required'
    fact = layout.get('nodes', {}).get(name, {})
    if fact.get('status') != 'final' or not fact.get('rect') or not fact.get('parentRect'):
        return None, 'Final source and parent rectangles are required'
    r, p = fact['rect'], fact['parentRect']
    ax, ay = ANCHORS[args[0]]
    try:
        dx, dy = float(args[2]), float(args[3])
        if not all(math.isfinite(v) for v in (dx, dy)):
            raise ValueError()
    except ValueError:
        return None, 'Invalid anchor offsets'
    # The source uses a downward Y axis. Require the declared relation to match
    # the measured rectangle instead of guessing corrections from a screenshot.
    measurement_mismatch = (
        abs(r['x'] - p['x'] + ax * r['w'] - ax * p['w'] - dx) > 1e-6
        or abs(r['y'] - p['y'] + ay * r['h'] - ay * p['h'] - dy) > 1e-6)
    if measurement_mismatch and cfg.get('._WndType') != 'Text':
        return None, 'Declared anchor differs from final source rectangle'
    # Text size is font-dependent and can differ between the legacy probe and
    # the imported Cocos font.  The explicit parent relation remains the
    # source of truth; retain the constraint and report the size discrepancy.
    measurement_reason = 'anchor_measurement_mismatch' if measurement_mismatch else None
    attrs = {'_alignFlags': 0, '_left': 0, '_right': 0, '_top': 0, '_bottom': 0,
             '_horizontalCenter': 0, '_verticalCenter': 0,
             '_originalWidth': r['w'], '_originalHeight': r['h']}
    for field in ('Left', 'Right', 'Top', 'Bottom', 'HorizontalCenter', 'VerticalCenter'):
        attrs['_isAbs' + field] = True
    xfield, xflag, xvalue = {0: ('_left', 8, dx), .5: ('_horizontalCenter', 16, dx), 1: ('_right', 32, -dx)}[ax]
    yfield, yflag, yvalue = {0: ('_top', 1, dy), .5: ('_verticalCenter', 2, -dy), 1: ('_bottom', 4, -dy)}[ay]
    attrs.update({xfield: xvalue, yfield: yvalue, '_alignFlags': xflag | yflag})
    if cfg.get('StretchAnchorDst') or cfg.get('StretchAnchorArgs'):
        parts = [v.strip().lower() for v in cfg.get('StretchAnchorArgs', '').split(',')]
        if cfg.get('StretchAnchorDst') not in allowed or len(parts) != 4:
            return None, 'Stretch requires a complete direct-parent relation'
        if parts[0] not in {'true', 'false'} or parts[2] not in {'true', 'false'}:
            return None, 'Invalid stretch flags'
        try:
            dw, dh = float(parts[1]), float(parts[3])
            if not all(math.isfinite(v) for v in (dw, dh)): raise ValueError()
        except ValueError:
            return None, 'Invalid stretch offsets'
        for enabled, axis, delta, a, offset, flags, clear in (
                (parts[0] == 'true', 'w', dw, ax, dx, 40, 16),
                (parts[2] == 'true', 'h', dh, ay, dy, 5, 2)):
            if not enabled: continue
            if abs(r[axis] - (p[axis] + delta)) > 1e-6 or p[axis] + delta <= 0:
                return None, 'Stretch size differs from final source rectangle'
            # A Layout resizing this node and a Widget stretching it would compete.
            if cfg.get('._WndType') in {'Handle', 'WndFlexContainer', 'FlexHandle', 'WndList', 'WndTreeList'}:
                return None, 'Container resize and stretch need joint runtime adaptation'
            lead, trail = ('_left', '_right') if axis == 'w' else ('_top', '_bottom')
            attrs[lead] = offset - a * delta
            attrs[trail] = -delta - attrs[lead]
            attrs['_alignFlags'] = (attrs['_alignFlags'] & ~clear) | flags
    return attrs, measurement_reason
