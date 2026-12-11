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
    """Report geometry differences independently from the axis wiring."""
    owner, bar, content = (builder.objects[i] for i in (owner_id, bar_id, content_id))
    cfg, bar_cfg = builder.sections[owner_name], builder.sections[bar_name]
    limits = ['拖动使用连续位置，旧滑块按整数步更新内容']
    hidden = bool(_ini_int(bar_cfg, 'LockShowAndHide'))
    declared_step = _ini_int(cfg, 'SetpSize') if vertical else 0
    step = declared_step if declared_step > 0 else DEFAULT_STEP
    fixed = not _ini_int(bar_cfg, 'AutoResizeSlideButton')
    # Creator's authored wheel handler rejects a transparent track. Use the
    # ScrollView wheel handler directly when the track starts hidden.
    native_wheel = hidden or not bar['_opacity'] or _ini_int(cfg, 'AnimateWheelScrolling')
    attrs = {'fixedHandleLength': fixed, 'scrollStep': step, 'wheelScrollStep': 0 if native_wheel else step,
             'enableAutoHide': False, 'autoHideTime': 1}
    if thumb_id is None:
        return attrs, []
    thumb = builder.objects[thumb_id]
    if hidden:
        limits.append('轨道保留初始隐藏状态，视口仍可滚动')
    if bar['_opacity'] != 255 or thumb['_opacity'] != 255:
        limits.append('保留轨道与滑块的初始透明度；Creator 刷新滑块时会重设透明度')
    if not all(_transform_ok(n) for n in (owner, bar, thumb, content)):
        limits.append('按源变换绑定，拖动位移使用目标滚动条的局部坐标')
    # Track and thumb are separate interaction areas, but a Layout invalidates
    # the measured start edge or size once the editor refreshes.
    for node in (owner, bar):
        components = [builder.objects[r['__id__']] for r in node.get('_components', [])]
        if any(c['__type__'] == 'cc.Layout' and c.get('_enabled', True) for c in components):
            limits.append('Layout 刷新后可能重新排列轨道或滑块')
    axis = 'height' if vertical else 'width'
    cross = 'width' if vertical else 'height'
    viewport, track, handle, extent = (n['_contentSize'][axis] for n in (owner, bar, thumb, content))
    cross_size = (bar['_contentSize'][cross], thumb['_contentSize'][cross])
    if not all(math.isfinite(v) for v in (viewport, track, handle, extent, *cross_size)):
        limits.append('滚动几何包含非有限值，无法核对初始行程')
    elif min(viewport, track, handle, *cross_size) <= 0 or extent < 0:
        limits.append('轨道、滑块或视口存在空尺寸，交互行程取决于最终布局')
    distance = extent - viewport
    overflow = max(0, distance) if math.isfinite(distance) else 0
    if fixed and track - handle < 1 - EPSILON:
        limits.append('固定滑块的初始行程不足 1 像素')
    if not normalize_inset and not _same(_local_edge(content, owner, vertical), 0):
        limits.append('保留内容起点偏移；目标引擎按原生视口边界滚动')
    if overflow and not _same(_local_edge(thumb, bar, vertical), 0):
        limits.append('滑块保留初始偏移，滚动后由目标引擎定位')

    # KWndScroll overrides authored StepCount at every content format. Only
    # the vertical axis can change its pixel step via the historical SetpSize.
    page = _ini_int(bar_cfg, 'PageStepCount')
    total_steps = math.ceil(overflow / step)
    if not fixed:
        offset = _local_edge(thumb, bar, not vertical, leading=False)
        if not _same(offset, (cross_size[0] - cross_size[1]) / 2):
            limits.append('自动缩放滑块在目标引擎中会沿横截方向居中')
        if overflow and extent > 0:
            ratio = page / (total_steps + page) if page > 0 else 1 / total_steps
            native_ratio = viewport / extent
            if not _same(ratio, native_ratio) or not _same(handle, track * native_ratio):
                limits.append('自动滑块按目标视口与内容比例更新长度，与旧步数比例不同')
            if track - handle < 1 - EPSILON:
                limits.append('自动滑块的初始行程不足 1 像素')

    if _ini_int(builder.sections[thumb_name], 'LockShowAndHide'):
        limits.append(f'{thumb_name} 保留初始隐藏状态，显示滑块后才能拖动')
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
    return attrs, limits
