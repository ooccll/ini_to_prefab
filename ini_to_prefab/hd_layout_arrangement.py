"""Map the source flows that can use DX's fixed-size Layout arrangement."""
import math

from .core import _bool, _int, _num


EDGES = ('Left', 'Top', 'Right', 'Bottom')
ARRANGEMENT_FIELDS = ('HandleType', 'HAlign', 'VAlign', 'ContentVAlign', 'ContainerType', 'Column',
                      'RowReverse', 'IgnoreInvisibleChild', 'FirstItemPosType', 'MinRowHeight',
                      'MaxRowHeight', 'AutoSize', 'Width', 'Height', 'RowSpacing', 'SpacingX',
                      *('Padding' + edge for edge in EDGES))


def _rect(fact):
    rect = fact.get('rect')
    if (fact.get('status') != 'final' or not rect
            or not all(math.isfinite(rect[key]) for key in ('x', 'y', 'w', 'h'))
            or min(rect['w'], rect['h']) < 0):
        raise ValueError('需要有效的最终布局矩形')
    return rect


def prove_layout(builder, name, options, *, padding, pixel_rounding=False):
    """Check the initial rectangles with the same wrap and offset rules as CCLayout."""
    facts = (builder.layout_facts or {}).get('nodes', {})
    owner = facts.get(name, {})
    bounds = _rect(owner)
    grid = options['layout_type'] == 3
    horizontal = options['start_axis'] == 0 if grid else options['layout_type'] == 1
    axes = ('X', 'Y') if horizontal else ('Y', 'X')
    dimensions = ('w', 'h') if horizontal else ('h', 'w')
    coordinates = ('x', 'y') if horizontal else ('y', 'x')
    leading_edges = ('Left', 'Top') if horizontal else ('Top', 'Left')
    trailing_edges = ('Right', 'Bottom') if horizontal else ('Bottom', 'Right')
    direction = (options.get('horizontal_direction', 0), options.get('vertical_direction', 1))
    directions = direction if horizontal else direction[::-1]
    gaps = [options.get('spacing_' + axis.lower(), 0) for axis in axes]
    leading = [padding.get('Padding' + edge, 0) for edge in leading_edges]
    trailing = [padding.get('Padding' + edge, 0) for edge in trailing_edges]
    available = [bounds[dimension] - lo - hi for dimension, lo, hi in zip(dimensions, leading, trailing)]
    if (any(not math.isfinite(value) or value < 0 for value in gaps + leading + trailing)
            or min(available) <= 0):
        raise ValueError('需要有效的固定布局空间、内边距和间距')

    lines = []
    members = []
    length = thickness = 0.0
    for child in builder.children.get(name, []):
        cfg = builder.sections[child]
        if (any(cfg.get(key) for key in ('AnchorArgs', 'StretchAnchorArgs'))
                or any(_num(cfg.get(key), default) != default for key, default in (
                    ('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0)))
                or cfg.get('._WndType') in {'WndPage', 'TreeLeaf'}):
            raise ValueError(f'{child} 使用独立的锚点、变换或激活规则')
        if not builder.source_active(child):
            continue
        fact = facts.get(child, {})
        rect = _rect(fact)
        if fact.get('parentRect') != bounds or fact.get('snapshot') != owner.get('snapshot'):
            raise ValueError(f'{child} 缺少同一状态的父子矩形')
        main, cross = (rect[key] for key in dimensions)
        if main > available[0]:
            raise ValueError(f'{child} 超出主轴可用空间')
        if grid and members and length + gaps[0] + main > available[0]:
            lines.append((members, length, thickness))
            members = []
            length = thickness = 0.0
        length += (gaps[0] if members else 0) + main
        thickness = max(thickness, cross)
        members.append((child, rect))
    if not members:
        raise ValueError('没有可核对的活动子项')
    lines.append((members, length, thickness))

    tolerance = 0.50001 if pixel_rounding else 1e-5

    def distribute(index, occupied, count):
        free = available[index] - occupied
        around = options.get('spacing_mode_' + axes[index].lower()) == 1
        if free < -1e-5 and (index == 0 or around or directions[index] == 2):
            raise ValueError('子项排列超出可用空间')
        extra = max(0, free) / count if around else 0
        start = extra / 2 if around else (max(0, free) / 2 if directions[index] == 2 else 0)
        return start, gaps[index] + extra

    def position(index, offset, size):
        forward = directions[index] != (1 if axes[index] == 'X' else 0)
        base = bounds[coordinates[index]]
        if forward:
            return base + leading[index] + offset
        return base + bounds[dimensions[index]] - trailing[index] - offset - size

    max_delta = 0.0
    occupied = sum(line[2] for line in lines) + gaps[1] * (len(lines) - 1)
    cross_offset, cross_gap = distribute(1, occupied, len(lines)) if grid else (0, 0)
    for members, length, thickness in lines:
        offset, gap = distribute(0, length, len(members))
        for child, rect in members:
            for index, distance in enumerate((offset, cross_offset) if grid else (offset,)):
                expected = position(index, distance, rect[dimensions[index]])
                delta = abs(rect[coordinates[index]] - expected)
                if delta > tolerance:
                    raise ValueError(f'{child} 的源位置与 DX Layout 排列不同')
                max_delta = max(max_delta, delta)
            offset += rect[dimensions[0]] + gap
        cross_offset += thickness + cross_gap
    return max_delta


def centered_arrangements(builder):
    if not builder.visual_assets.get('hdCapabilities', {}).get('layoutArrangement'):
        return {}
    result = {}
    explicit = {spec.get('content') for spec in builder.scroll_specs.values()
                if spec.get('layout', 'none') != 'none'}
    for name, cfg in builder.sections.items():
        typ = cfg.get('._WndType')
        horizontal = _int(cfg.get('HAlign'))
        vertical = _int(cfg.get('ContentVAlign' if typ == 'Handle' else 'VAlign'))
        handle = typ == 'Handle' and _int(cfg.get('HandleType')) in {1, 2, 3, 4}
        wnd = typ == 'WndContainer' and _int(cfg.get('ContainerType')) in {1, 2, 3, 4}
        if not (handle or wnd) or 1 not in (horizontal, vertical) or builder._layout_resize(cfg):
            continue
        source = {key: cfg[key] for key in ARRANGEMENT_FIELDS if key in cfg}
        options = {'layout_type': 3, 'resize': 0, 'start_axis': 0,
                   'horizontal_direction': 2 if horizontal == 1 else 0,
                   'vertical_direction': 2 if vertical == 1 else 1,
                   'spacing_x': _num(cfg.get('SpacingX')), 'spacing_y': _num(cfg.get('RowSpacing'))}
        padding = {'Padding' + edge: _num(cfg.get('Padding' + edge)) for edge in EDGES}
        try:
            if name in explicit:
                raise ValueError('滚动内容已有显式布局')
            if max(horizontal, vertical) > 1:
                raise ValueError('居中同时依赖其它对齐方式')
            children = builder.children.get(name, [])
            if handle:
                _check_handle(builder, cfg, children)
            else:
                _wnd_cross_axis(builder, cfg, children, options)
            max_delta = prove_layout(builder, name, options, padding=padding, pixel_rounding=True)
        except ValueError as exc:
            result[name] = None
            builder.report['warnings'].append({'code': 'hd_layout_arrangement_static', 'node': name,
                                               'source': source, 'reason': str(exc)})
            continue
        result[name] = options
        binding = {'source': source, 'target': options, 'maxInitialOffset': max_delta, 'runtimeVerified': False}
        builder.visual_bindings.setdefault(name, {})['layoutArrangement'] = binding
        if handle and not _bool(cfg.get('IgnoreInvisibleChild')):
            builder.report['warnings'].append({
                'code': 'hd_layout_hidden_space_partial', 'node': name, 'source': source,
                'reason': 'DX Layout 重排时跳过隐藏子项。此 Handle 当前没有隐藏占位，动态隐藏时可能与旧端不同。',
            })
    return result


def _check_handle(builder, cfg, children):
    if (_int(cfg.get('HandleType')) != 3 or _int(cfg.get('FirstItemPosType'), 2) not in {0, 2}
            or any(_num(cfg.get(key)) for key in ('RowReverse', 'MinRowHeight', 'MaxRowHeight'))):
        raise ValueError('需要正向排列并按最高子项确定行高的普通 Handle')
    hidden = any(not builder.source_active(child) for child in children)
    if hidden and not _bool(cfg.get('IgnoreInvisibleChild')):
        raise ValueError('旧端保留隐藏子项的占位')
    facts = (builder.layout_facts or {}).get('nodes', {})
    heights = set()
    for child in children:
        item = builder.sections[child]
        if item.get('._WndType') == 'Text':
            meta = (builder.visual_facts or {}).get('nodes', {}).get(child, {}).get('text', {})
            text = meta.get('resolved', item.get('$Text', ''))
            if (any(_bool(item.get(key)) for key in ('RichText', 'Vertical', 'MultiLine'))
                    or meta.get('vertical') or any(marker in text for marker in ('\n', '\r', r'\n', r'\r', '<text'))):
                raise ValueError(f'{child} 的文字排版需要独立的行内规则')
        if builder.source_active(child):
            heights.add(_rect(facts.get(child, {}))['h'])
    if _int(cfg.get('VAlign')) and len(heights) > 1:
        raise ValueError('子项高度不一致，旧端需要行内垂直对齐')


def _wnd_cross_axis(builder, cfg, children, options):
    column = _bool(cfg.get('Column'))
    direction = _int(cfg.get('ContainerType'))
    if (column and (_int(cfg.get('VAlign')) or direction >= 3)
            or not column and (_int(cfg.get('HAlign')) or direction in {2, 4})):
        raise ValueError('WndContainer 的整体平移需要与 Grid 的跨轴方向一致')
    if any(not builder.sections[child].get('._WndType', '').startswith('Wnd') for child in children):
        raise ValueError('容器存在不参与源窗口排列的装饰子项')
    options['start_axis'] = int(column)
    if column:
        options['vertical_direction'] = 0 if direction == 2 else 1
    else:
        options['horizontal_direction'] = 1 if direction == 3 else 0
