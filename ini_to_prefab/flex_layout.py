"""Match fixed, start-aligned KItemFlexHandle rows to a Creator 2.4 Grid."""
import math


ROW_DEFAULTS = {'Direction': 1, 'FlexDirection': 2, 'Wrap': 1, 'JustifyContent': 0,
                'AlignItems': 1, 'AlignContent': 1, 'AutoLength': 0}
EDGES = ('Left', 'Top', 'Right', 'Bottom')
SIZE_LIMITS = ('FlexMinWidth', 'FlexMinHeight', 'FlexMaxWidth', 'FlexMaxHeight')
ITEM_FIELDS = ('FlexGrow', 'FlexShrink', 'FlexBasis', 'AspectRatio', *SIZE_LIMITS,
               *('FlexMargin' + edge for edge in EDGES))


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

    facts = (builder.layout_facts or {}).get('nodes', {})
    owner = facts.get(name, {})
    rect = owner.get('rect')
    if (not children or owner.get('status') != 'final' or not rect or builder._layout_resize(cfg)
            or rect['w'] <= 0 or rect['h'] <= 0):
        raise ValueError('需要固定尺寸的容器、直接子项及最终布局矩形')
    if any(float(cfg.get(key, 0)) for key in SIZE_LIMITS):
        raise ValueError('容器自身带 Flex 尺寸限制')
    available = rect['w'] - padding['PaddingLeft'] - padding['PaddingRight']
    left, top = rect['x'] + padding['PaddingLeft'], rect['y'] + padding['PaddingTop']
    used = row_height = 0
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


def flex_row_grids(builder):
    grids = {}
    scroll_layouts = {spec.get('content') for spec in builder.scroll_specs.values()
                      if spec.get('layout', 'none') != 'none'}
    for name, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'FlexHandle':
            continue
        children = builder.children.get(name, [])
        try:
            if name in scroll_layouts:
                raise ValueError('滚动内容使用显式指定的 Layout')
            grids[name] = _row_padding(builder, name, cfg, children)
        except ValueError as exc:
            builder.report['warnings'].append({'code': 'container_mapping_requires_decision',
                'node': name, 'type': 'FlexHandle', 'reason': str(exc),
                'source': {k: v for k, v in cfg.items() if k in ROW_DEFAULTS or k.startswith('Flex')}})
            continue
        warning = {'code': 'flex_grid_limits', 'node': name,
                   'reason': 'Grid 随可见子项尺寸换行。单项超出可用宽度时，Creator 会跳过该项定位。'}
        if any(builder.sections[child].get('._WndType') == 'Text' and builder._layout_resize(builder.sections[child])
               for child in children):
            warning['reason'] += ' 自适应 Label 清空文字后可能保留原宽度，需隐藏节点来释放占位。'
        margin = float(builder.sections[children[-1]].get('FlexMarginBottom', 0))
        if margin:
            warning.update(lastItem=children[-1], lastItemBottomMargin=margin)
            warning['reason'] += ' 固定高度下末项底边距不影响当前排列，在它后面追加子项时需要重新核对。'
        builder.report['warnings'].append(warning)
    return grids
