"""Match DX scroll units and design geometry to the HD interactive Scrollbar."""
import math


EPSILON = 1e-5
DEFAULT_STEP = 10


def _same(a, b):
    return math.isclose(a, b, abs_tol=EPSILON, rel_tol=0)


def _ini_int(cfg, key, default=0):
    """KGUI GetInteger leaves the provided default for absent/invalid values."""
    try:
        return int(cfg.get(key, default))
    except (TypeError, ValueError):
        return default


def _transform_ok(node):
    trs = node['_trs']['array']
    return (all(math.isfinite(v) for v in trs) and
            all(_same(v, default) for v, default in zip(trs[2:], (0, 0, 0, 0, 1, 1, 1, 1))) and
            _same(node.get('_skewX', 0), 0) and _same(node.get('_skewY', 0), 0) and
            _same(node.get('_eulerAngles', {}).get('z', 0), 0))


def _local_edge(node, parent, direction, *, leading=True):
    axis, size = ('y', 'height') if direction else ('x', 'width')
    n_len, p_len = node['_contentSize'][size], parent['_contentSize'][size]
    n_anchor, p_anchor = node['_anchorPoint'][axis], parent['_anchorPoint'][axis]
    coord = node['_trs']['array'][int(direction)]
    if direction:
        return ((1 - p_anchor) * p_len - coord - (1 - n_anchor) * n_len
                if leading else coord + p_anchor * p_len - n_anchor * n_len)
    return coord + p_anchor * p_len - n_anchor * n_len


def scrollbar_motion(builder, owner_name, bar_name, thumb_name, *,
                     vertical, owner_id, bar_id, thumb_id, content_id, normalize_inset=False):
    """Return native scalar fields and observable differences for one validated axis."""
    owner, bar, thumb, content = (builder.objects[i] for i in (owner_id, bar_id, thumb_id, content_id))
    cfg, bar_cfg = builder.sections[owner_name], builder.sections[bar_name]
    thumb_cfg = builder.sections[thumb_name]
    for control in (bar_cfg, thumb_cfg):
        if _ini_int(control, 'LockShowAndHide'):
            raise ValueError('Linked scrollbar or handle has locked source visibility')
    if bar['_opacity'] != 255 or thumb['_opacity'] != 255:
        raise ValueError('Native scrollbar rewrites track and handle opacity; source alpha would change')
    if not all(_transform_ok(n) for n in (owner, bar, thumb, content)):
        raise ValueError('Scrollbar, viewport, content or thumb uses incompatible transforms')
    # Track and thumb are separate interaction areas, but a Layout invalidates
    # the measured start edge or size once the editor refreshes.
    for node in (owner, bar):
        components = [builder.objects[r['__id__']] for r in node.get('_components', [])]
        if any(c['__type__'] == 'cc.Layout' and c.get('_enabled', True) for c in components):
            raise ValueError('Layout controls scrollbar or thumb placement')
    axis = 'height' if vertical else 'width'
    cross = 'width' if vertical else 'height'
    viewport, track, handle, extent = (n['_contentSize'][axis] for n in (owner, bar, thumb, content))
    cross_size = (bar['_contentSize'][cross], thumb['_contentSize'][cross])
    if not all(math.isfinite(v) for v in (viewport, track, handle, extent, *cross_size)):
        raise ValueError('Scrollbar geometry is non-finite')
    if min(viewport, track, handle, *cross_size) <= 0 or extent < 0:
        raise ValueError('Scrollbar or viewport has invalid or empty geometry')
    fixed = not _ini_int(bar_cfg, 'AutoResizeSlideButton')
    overflow = max(0, extent - viewport)
    if fixed and track - handle < 1 - EPSILON:
        raise ValueError('Fixed scrollbar handle needs at least one pixel of track travel')
    if not normalize_inset and not _same(_local_edge(content, owner, vertical), 0):
        raise ValueError('Source viewport content does not start at the scroll origin')
    if overflow and not _same(_local_edge(thumb, bar, vertical), 0):
        raise ValueError('Source scrollbar handle does not start at the leading edge')

    # KWndScroll overrides authored StepCount at every content format. Only
    # the vertical axis can change its pixel step via the historical SetpSize.
    declared_step = _ini_int(cfg, 'SetpSize') if vertical else 0
    step = declared_step if declared_step > 0 else DEFAULT_STEP
    page = _ini_int(bar_cfg, 'PageStepCount')
    total_steps = math.ceil(overflow / step)
    if not fixed:
        offset = _local_edge(thumb, bar, not vertical, leading=False)
        if not _same(offset, (cross_size[0] - cross_size[1]) / 2):
            raise ValueError('Auto-sized native scrollbar centers its thumb on the cross axis')
        if overflow:
            ratio = page / (total_steps + page) if page > 0 else 1 / total_steps
            native_ratio = viewport / extent
            if not _same(ratio, native_ratio) or not _same(handle, track * native_ratio):
                raise ValueError('Source step-based thumb length differs from native viewport/content sizing')
            if track - handle < 1 - EPSILON:
                raise ValueError('Scrollbar handle needs at least one pixel of track travel')
        elif page <= 0 or not _same(page * step, viewport):
            raise ValueError('Empty-content scrollbar cannot establish an equivalent auto-sized thumb ratio')

    limits = ['拖动使用连续位置，旧滑块按整数步更新内容']
    if overflow and not _same(total_steps * step, overflow):
        limits.append('末端限制为内容边界，旧滚动总长度会向上取整到整数步')
    if page <= 0 or not _same(page * step, viewport):
        limits.append(f'点轨道固定移动一屏，旧 PageStepCount 对应 {page * step} 像素')
    if bar_cfg.get('StepCount') and _ini_int(bar_cfg, 'StepCount') != total_steps:
        limits.append('INI StepCount 是初值，原滚动面板和目标 ScrollView 都按当前内容容量更新范围')
    arrows = ('ScrollButtonUp', 'ScrollButtonDown') if vertical else ('ScrollButtonLeft', 'ScrollButtonRight')
    if any(cfg.get(field) for field in arrows):
        limits.append('方向按钮仅单次移动，不复刻按住连发及极限处的按钮禁用样式')
    if _ini_int(cfg, 'AnimateWheelScrolling'):
        limits.append('滚轮保留原生平滑滚动，旧 WheelScrollSpeed 是惯性速度而非每格位移')
    if cfg.get('VerScrollBar') and cfg.get('HorScrollBar'):
        limits.append('双轴滚轮优先竖向；竖轴箭头、轨道和滚轮可能复位已有横向偏移')
    if not overflow:
        limits.append('初始无溢出，目标原生 ScrollView 按内容变化更新轨道可见性')
    if not fixed:
        limits.append('内容或画布尺寸变化后，旧离散步进比例可能与目标连续比例产生差异')
    return {'fixedHandleLength': fixed, 'scrollStep': step,
            'wheelScrollStep': 0 if _ini_int(cfg, 'AnimateWheelScrolling') else step,
            'enableAutoHide': False, 'autoHideTime': 1}, limits
