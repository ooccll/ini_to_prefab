"""Match fixed Flex layouts to the target's existing Creator Layout component."""
import math


ROW_DEFAULTS = {'Direction': 1, 'FlexDirection': 2, 'Wrap': 1, 'JustifyContent': 0,
                'AlignItems': 1, 'AlignContent': 1, 'AutoLength': 0}
EDGES = ('Left', 'Top', 'Right', 'Bottom')
SIZE_LIMITS = ('FlexMinWidth', 'FlexMinHeight', 'FlexMaxWidth', 'FlexMaxHeight')
ITEM_FIELDS = ('FlexGrow', 'FlexShrink', 'FlexBasis', 'AspectRatio', *SIZE_LIMITS,
               *('FlexMargin' + edge for edge in EDGES))
FLEX_TYPES = {'FlexHandle', 'WndFlexContainer'}


def _row_padding(builder, name, cfg, children):
    for field, default in ROW_DEFAULTS.items():
        if float(cfg.get(field, default)) != default:
            raise ValueError(f'{field}={cfg[field]} 超出从左向右、起点对齐、自动换行的映射范围')
    # KItemFlexHandle builds one Yoga tree and calculates it with the outer direction.
    parent = builder.sections.get(cfg.get('._Parent'), {})
    while parent.get('._WndType') == 'FlexHandle':
        if float(parent.get('Direction', 1)) != 1:
            raise ValueError('外层 FlexHandle 的阅读方向与 Grid 不同')
        parent = builder.sections.get(parent.get('._Parent'), {})
    padding = {'Padding' + edge: float(cfg.get('FlexPadding' + edge, 0)) for edge in EDGES}
    if any(value < 0 or not math.isfinite(value) for value in padding.values()):
        raise ValueError('Grid 需要有限的非负内边距')

    if builder._layout_resize(cfg):
        raise ValueError('需要固定尺寸的容器')
    if any(float(cfg.get(key, 0)) for key in SIZE_LIMITS):
        raise ValueError('容器自身带 Flex 尺寸限制')
    active_children = []
    for child in children:
        item = builder.sections[child]
        for field in ITEM_FIELDS:
            value = float(item.get(field, 0))
            # The final item's bottom margin cannot move a following row in
            # this fixed-height, top-aligned container.
            if field == 'FlexMarginBottom' and child == children[-1] and math.isfinite(value) and value >= 0:
                continue
            if value != 0:
                raise ValueError(f'{child}.{field}={item[field]} 需要逐项尺寸或边距规则')
        if any(float(item.get(key, default)) != default for key, default in (
                ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0))):
            raise ValueError(f'{child} 带有 Grid 无法保持的布局轴心或变换')
        if builder.source_active(child):
            active_children.append(child)
    if not active_children:
        return padding
    facts = (builder.layout_facts or {}).get('nodes', {})
    owner = facts.get(name, {})
    rect = owner.get('rect')
    if owner.get('status') != 'final' or not rect or rect['w'] <= 0 or rect['h'] <= 0:
        raise ValueError('需要容器的最终布局矩形')
    available = rect['w'] - padding['PaddingLeft'] - padding['PaddingRight']
    left, top = rect['x'] + padding['PaddingLeft'], rect['y'] + padding['PaddingTop']
    used = row_height = 0
    for child in active_children:
        fact = facts.get(child, {})
        r = fact.get('rect')
        if (fact.get('status') != 'final' or not r or fact.get('parentRect') != rect
                or fact.get('snapshot') != owner.get('snapshot')):
            raise ValueError(f'{child} 缺少同一状态的最终布局矩形')
        if r['w'] > available:
            raise ValueError(f'{child} 宽于容器可用宽度，Creator Grid 会跳过定位')
        if used + r['w'] > available:
            top += row_height
            used = row_height = 0
        if not (math.isclose(r['x'], left + used, rel_tol=0, abs_tol=1e-5) and
                math.isclose(r['y'], top, rel_tol=0, abs_tol=1e-5)):
            raise ValueError(f'{child} 的源位置与 Grid 换行结果不同')
        used += r['w']
        row_height = max(row_height, r['h'])
    return padding


def _arranged_flex(builder, name, cfg, children):
    from .hd_layout_arrangement import measure_layout_offset

    for field in ('Direction', 'AlignItems', 'AlignContent', 'AutoLength'):
        if float(cfg.get(field, ROW_DEFAULTS[field])) != ROW_DEFAULTS[field]:
            raise ValueError(f'{field}={cfg[field]} 超出固定矩形、正向起点对齐的布局范围')
    direction = float(cfg.get('FlexDirection', ROW_DEFAULTS['FlexDirection']))
    if direction not in {0, 2}:
        raise ValueError(f'FlexDirection={cfg["FlexDirection"]} 使用了反向排列')
    wrap = float(cfg.get('Wrap', ROW_DEFAULTS['Wrap']))
    if wrap not in {0, 1}:
        raise ValueError(f'Wrap={cfg["Wrap"]} 使用了反向换行')
    if builder._layout_resize(cfg) or any(float(cfg.get(key, 0)) for key in SIZE_LIMITS):
        raise ValueError('需要没有 Flex 尺寸限制的固定容器')
    parent = builder.sections.get(cfg.get('._Parent'), {})
    while parent.get('._WndType') in FLEX_TYPES:
        if float(parent.get('Direction', ROW_DEFAULTS['Direction'])) != ROW_DEFAULTS['Direction']:
            raise ValueError('外层 Flex 容器使用了不同的阅读方向')
        parent = builder.sections.get(parent.get('._Parent'), {})

    padding = {'Padding' + edge: float(cfg.get('FlexPadding' + edge, 0)) for edge in EDGES}
    if any(value < 0 or not math.isfinite(value) for value in padding.values()):
        raise ValueError('Layout 需要有限的非负内边距')
    facts = (builder.layout_facts or {}).get('nodes', {})
    for child in children:
        item = builder.sections[child]
        if cfg.get('._WndType') == 'WndFlexContainer' and not item.get('._WndType', '').startswith('Wnd'):
            raise ValueError(f'{child} 不是参与源窗口 Flex 排列的子窗口')
        for field in ITEM_FIELDS:
            if float(item.get(field, 0)) != 0:
                raise ValueError(f'{child}.{field}={item[field]} 需要逐项尺寸或边距规则')
        sources = facts.get(child, {}).get('sources', {})
        if any(sources.get(axis, {}).get('known') and
               (sources[axis].get('source') != 'flex-yoga' or sources[axis].get('target') != name)
               for axis in ('x', 'y')):
            raise ValueError(f'{child} 的源坐标由其它布局控制')

    horizontal = direction == 2
    centered = float(cfg['JustifyContent']) == 1
    options = {
        'layout_type': 3 if wrap else (1 if horizontal else 2),
        'start_axis': 0 if horizontal else 1,
        'horizontal_direction': 2 if centered and horizontal else 0,
        'vertical_direction': 2 if centered and not horizontal else 1,
        'spacing_mode_x': int(not centered and horizontal),
        'spacing_mode_y': int(not centered and not horizontal),
        'resize': 0,
    }
    max_delta = measure_layout_offset(builder, name, options, padding=padding)
    return {**padding, '_layoutOptions': options}, max_delta


def _flex_source(cfg):
    return {k: v for k, v in cfg.items() if k in ROW_DEFAULTS or k.startswith('Flex')
            or k in {'Width', 'Height', 'AutoSize', 'AspectRatio'}}


def flex_row_grids(builder):
    from .hd_layout_arrangement import PIXEL_ROUNDING_TOLERANCE, record_arrangement

    grids = {}
    scroll_layouts = {spec.get('content') for spec in builder.scroll_specs.values()
                      if spec.get('layout', 'none') != 'none'}
    supports_arrangement = builder.visual_assets.get('hdCapabilities', {}).get('layoutArrangement')
    for name, cfg in builder.sections.items():
        typ = cfg.get('._WndType')
        if typ not in FLEX_TYPES or (typ == 'WndFlexContainer' and name in builder.scroll_specs):
            continue
        children = builder.children.get(name, [])
        try:
            justify = float(cfg.get('JustifyContent', ROW_DEFAULTS['JustifyContent']))
            arranged = supports_arrangement and justify in {1, 4}
            if name in scroll_layouts:
                raise ValueError('滚动内容使用显式指定的 Layout')
            if arranged:
                if name in builder.scroll_specs:
                    raise ValueError('滚动组件使用独立的内容节点排列')
                grid, max_delta = _arranged_flex(builder, name, cfg, children)
                grids[name] = grid
                record_arrangement(builder, name, _flex_source(cfg), grid['_layoutOptions'], max_delta)
                if max_delta is not None and 1e-5 < max_delta <= PIXEL_ROUNDING_TOLERANCE:
                    builder.report['warnings'].append({
                        'code': 'hd_flex_layout_rounding', 'node': name, 'maxPositionDelta': max_delta,
                        'reason': 'DX Layout 的逻辑坐标与旧端 Yoga 取整后的坐标存在亚像素差异。',
                    })
                continue
            if typ == 'WndFlexContainer' and not supports_arrangement:
                raise ValueError('目标工程缺少可导出的 DX 布局居中和平均分布能力')
            if typ == 'WndFlexContainer' or (supports_arrangement and justify != ROW_DEFAULTS['JustifyContent']):
                raise ValueError(f'JustifyContent={justify:g} 超出 DX Layout 的居中和两侧平均分布范围')
            grids[name] = _row_padding(builder, name, cfg, children)
        except ValueError as exc:
            builder.report['warnings'].append({'code': 'container_mapping_requires_decision',
                'node': name, 'type': typ, 'reason': str(exc), 'source': _flex_source(cfg)})
            continue
        warning = {'code': 'flex_grid_limits', 'node': name,
                   'reason': 'Grid 随可见子项尺寸换行。单项超出可用宽度时，Creator 会跳过该项定位。'}
        if any(builder.sections[child].get('._WndType') == 'Text' and builder._layout_resize(builder.sections[child])
               for child in children):
            warning['reason'] += ' 自适应 Label 清空文字后可能保留原宽度，需隐藏节点来释放占位。'
        margin = float(builder.sections[children[-1]].get('FlexMarginBottom', 0)) if children else 0
        if margin:
            warning.update(lastItem=children[-1], lastItemBottomMargin=margin)
            warning['reason'] += ' 固定高度下末项底边距不影响当前排列，在它后面追加子项时需要重新核对。'
        builder.report['warnings'].append(warning)
    return grids
