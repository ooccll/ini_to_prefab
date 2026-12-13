"""Map the source flows that can use DX's fixed-size Layout arrangement."""
import math

from .core import _bool, _int, _num


EDGES = ('Left', 'Top', 'Right', 'Bottom')
PIXEL_ROUNDING_TOLERANCE = 0.50001
CENTER_OVERFLOW_TOLERANCE = 1
ARRANGEMENT_FIELDS = ('HandleType', 'HAlign', 'VAlign', 'ContentVAlign', 'ContainerType', 'Column',
                      'RowReverse', 'IgnoreInvisibleChild', 'FirstItemPosType', 'MinRowHeight',
                      'MaxRowHeight', 'AutoSize', 'Width', 'Height', 'RowSpacing', 'SpacingX',
                      *('Padding' + edge for edge in EDGES))


def _rect(fact, *, owner=False):
    rect = fact.get('rect')
    # The owner's own rectangle is measured even if its ancestor moves at runtime.
    valid = fact.get('status') == 'final' or (owner and fact.get('status') == 'parent-not-final')
    if (not valid or not rect
            or not all(math.isfinite(rect[key]) for key in ('x', 'y', 'w', 'h'))
            or min(rect['w'], rect['h']) < 0):
        raise ValueError('需要有效的最终布局矩形')
    return rect


def measure_layout_offset(builder, name, options, *, padding, margins=None, pin_cross=False,
                          size_followers=(), text_rows=None):
    """Measure comparable initial positions. An empty flow has no measured offset."""
    facts = (builder.layout_facts or {}).get('nodes', {})
    owner = facts.get(name, {})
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
    if any(not math.isfinite(value) or value < 0 for value in gaps + leading + trailing):
        raise ValueError('需要有效的固定布局空间、内边距和间距')

    active_children = []
    for child in builder.children.get(name, []):
        cfg = builder.sections[child]
        if (cfg.get('AnchorArgs') or (cfg.get('StretchAnchorArgs') and child not in size_followers)
                or any(_num(cfg.get(key), default) != default for key, default in (
                    ('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0)))
                or cfg.get('._WndType') in {'WndPage', 'TreeLeaf'}):
            raise ValueError(f'{child} 使用独立的锚点、变换或激活规则')
        if builder.source_active(child):
            active_children.append(child)
    autosize = options.get('resize') == 1
    if not active_children and not autosize:
        return None

    bounds = _rect(owner, owner=True)
    available = [bounds[dimension] - lo - hi for dimension, lo, hi in zip(dimensions, leading, trailing)]
    if available[0] <= 0 or (not autosize and available[1] <= 0):
        raise ValueError('需要有效的固定布局空间、内边距和间距')
    # Flex CHILDREN is admitted only for a linear list with no gaps or margins.
    equal_size = available[0] / len(active_children) if options.get('resize') == 2 else None
    centered_auto_grid = autosize and grid and directions[0] == 2
    text_rows = text_rows or {}
    lines = []
    members = []
    length = thickness = 0.0
    for child in active_children:
        fact = facts.get(child, {})
        rect = _rect(fact)
        if fact.get('parentRect') != bounds or fact.get('snapshot') != owner.get('snapshot'):
            raise ValueError(f'{child} 缺少同一状态的父子矩形')
        if child in text_rows:
            width = text_rows[child]
            x = rect['x'] - (width - rect['w']) / 2 if directions[0] == 2 else rect['x']
            rect = dict(rect, x=x, w=width)
        edges = (margins or {}).get(child, {})
        before = tuple(edges.get(edge, 0) for edge in leading_edges)
        after = tuple(edges.get(edge, 0) for edge in trailing_edges)
        main = rect[dimensions[0]] if equal_size is None else equal_size
        outer = before[0] + main + after[0]
        cross = before[1] + rect[dimensions[1]] + after[1]
        if outer > available[0] and not (autosize and directions[0] != 2 or
                                         centered_auto_grid and outer - available[0] <= CENTER_OVERFLOW_TOLERANCE):
            raise ValueError(f'{child} 超出主轴可用空间')
        if grid and members and length + gaps[0] + outer > available[0]:
            lines.append((members, length, thickness))
            members = []
            length = thickness = 0.0
        length += (gaps[0] if members else 0) + outer
        thickness = max(thickness, cross)
        members.append((rect, before, main, outer))
    if members:
        lines.append((members, length, thickness))

    def distribute(index, occupied, count):
        free = available[index] - occupied
        around = options.get('spacing_mode_' + axes[index].lower()) == 1
        if free < -1e-5 and (around or directions[index] == 2 or (index == 0 and not autosize)) and not (
                index == 0 and centered_auto_grid and free >= -CENTER_OVERFLOW_TOLERANCE):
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
    occupied = sum(line[2] for line in lines) + gaps[1] * max(0, len(lines) - 1)
    if autosize:
        if abs(available[1] - occupied) > PIXEL_ROUNDING_TOLERANCE:
            raise ValueError(f'内容需要的容器尺寸 {occupied + leading[1] + trailing[1]:g} 与源矩形不同')
        available[1] = occupied
        if not lines:
            return None
    cross_offset, cross_gap = distribute(1, occupied, len(lines)) if grid else (0, 0)
    for members, length, thickness in lines:
        offset, gap = distribute(0, length, len(members))
        for rect, before, main, outer in members:
            for index, distance in enumerate((offset, cross_offset) if grid or pin_cross else (offset,)):
                expected = position(index, distance + before[index], main if index == 0 else rect[dimensions[1]])
                delta = abs(rect[coordinates[index]] - expected)
                if index == 0 and equal_size is not None:
                    # Yoga rounds pixel edges, so compare both edges of the allocated cell.
                    delta = max(delta, abs(rect[coordinates[0]] + rect[dimensions[0]] - (expected + main)))
                if pin_cross and index == 1 and delta > PIXEL_ROUNDING_TOLERANCE:
                    raise ValueError(f'交叉轴源位置与起点对齐相差 {delta:g} 像素')
                if autosize:
                    # Yoga can center a one-pixel overflow with a negative offset. DX clamps it to zero.
                    overflow_rounding = (centered_auto_grid and index == 0 and outer > available[0]
                                         and expected >= rect[coordinates[0]])
                    tolerance = CENTER_OVERFLOW_TOLERANCE if overflow_rounding else PIXEL_ROUNDING_TOLERANCE
                    if delta > tolerance:
                        raise ValueError(f'源矩形与自动长度 Layout 重排结果相差 {delta:g} 像素')
                max_delta = max(max_delta, delta)
            offset += outer + gap
        cross_offset += thickness + cross_gap
    return max_delta


def record_arrangement(builder, name, source, options, max_delta):
    binding = {'source': source, 'target': options, 'maxInitialOffset': max_delta, 'runtimeVerified': False}
    builder.visual_bindings.setdefault(name, {})['layoutArrangement'] = binding
    if max_delta is not None and max_delta > PIXEL_ROUNDING_TOLERANCE:
        builder.report['warnings'].append({
            'code': 'hd_layout_initial_offset', 'node': name, 'source': source, 'maxPositionDelta': max_delta,
            'reason': '已按源配置生成 Layout，预计首次排版时子项位置与源快照有差异。',
        })


def centered_arrangements(builder):
    from .hd_wrap import handle_wrap
    caps = builder.visual_assets.get('hdCapabilities', {})
    if not (caps.get('layoutArrangement') or caps.get('layoutWrap')):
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
        centered = 1 in (horizontal, vertical)
        row_max = handle and _int(cfg.get('HandleType')) == 3
        if builder._layout_resize(cfg):
            continue
        if handle and caps.get('layoutWrap') and name not in explicit:
            result[name] = handle_wrap(builder, name, cfg)
            continue
        if not caps.get('layoutArrangement') or not (centered and (handle or wnd) or row_max):
            continue
        source = {key: cfg[key] for key in ARRANGEMENT_FIELDS if key in cfg}
        options = {'layout_type': 3, 'resize': 0, 'start_axis': 0,
                   'horizontal_direction': 2 if horizontal == 1 else 0,
                   'vertical_direction': 2 if vertical == 1 else 1,
                   'spacing_x': _num(cfg.get('SpacingX')), 'spacing_y': _num(cfg.get('RowSpacing'))}
        padding = {'Padding' + edge: _num(cfg.get('Padding' + edge)) for edge in EDGES}
        text_rows = {}
        try:
            if name in explicit:
                raise ValueError('滚动内容已有显式布局')
            if max(horizontal, vertical) > 1:
                raise ValueError('居中同时依赖其它对齐方式')
            children = builder.children.get(name, [])
            if handle:
                text_rows = _check_handle(builder, name, cfg, children)
            else:
                _wnd_cross_axis(builder, cfg, children, options)
            max_delta = measure_layout_offset(builder, name, options, padding=padding, text_rows=text_rows)
        except ValueError as exc:
            if not centered:
                continue  # Keep the existing non-centered Handle conversion and its diagnostics.
            result[name] = None
            builder.report['warnings'].append({'code': 'hd_layout_arrangement_static', 'node': name,
                                               'source': source, 'reason': str(exc)})
            continue
        result[name] = options
        record_arrangement(builder, name, source, options, max_delta)
        if text_rows:
            from .hd_size_anchor import SizeAnchor

            builder.visual_bindings[name]['layoutArrangement']['textRowWidths'] = text_rows
            builder.size_anchors.update({child: SizeAnchor(name, (0, None)) for child in text_rows})
            reason = '独占行的纯文本由 Label 换行和测高，字体度量与旧端可能不同。'
            if len(children) > 1:
                reason += '前序项运行时不再占满宽度时，旧端可能与其混排，DX 仍为文字保留整行。'
            builder.report['warnings'].append({'code': 'handle_inline_text_row_partial', 'node': name,
                'rows': text_rows, 'reason': reason})
        if handle and not _bool(cfg.get('IgnoreInvisibleChild')):
            builder.report['warnings'].append({
                'code': 'hd_layout_hidden_space_partial', 'node': name, 'source': source,
                'reason': 'DX Layout 重排时跳过隐藏子项，旧端可能为隐藏子项保留占位。',
            })
    return result


def _standalone_text_width(builder, name, cfg, children, child, item, meta):
    caps = builder.visual_assets.get('hdCapabilities', {})
    if (not (caps.get('labelResizeHeight') and caps.get('widgetSizeAnchor'))
            or not meta.get('measurementKnown') or not _bool(item.get('MultiLine'))
            or (not _bool(item.get('ShowAll'), True) and not builder._layout_resize(item))
            or _int(item.get('HAlign')) != _int(cfg.get('HAlign'))
            or any(_bool(item.get(key)) for key in ('AutoEtc', 'AutoTip', 'MlAutoAdj'))
            or _int(item.get('EventID')) or any(item.get(key) for key in (
                'AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs'))
            or builder.children.get(child) or any(_num(cfg.get('Padding' + edge)) for edge in EDGES)):
        return None
    width = _num(cfg.get('Width'))
    if not math.isfinite(width) or width <= 0 or builder.size_anchors.get(name):
        return None
    # The plain text occupies a separate row if it is alone or comes immediately after fixed full-width rows.
    if child != children[-1] or any(
            builder.sections[sibling].get('._WndType') != 'Handle'
            or _num(builder.sections[sibling].get('Width')) != width
            or builder._layout_resize(builder.sections[sibling])
            or sibling in builder.size_anchors or not builder.source_active(sibling)
            for sibling in children[:-1]):
        return None
    return width


def _check_handle(builder, name, cfg, children):
    from .hd_label_layout import has_rich_markup, source_vertical

    if (_int(cfg.get('HandleType')) != 3 or _int(cfg.get('FirstItemPosType'), 2) not in {0, 2}
            or any(_num(cfg.get(key)) for key in ('RowReverse', 'MinRowHeight', 'MaxRowHeight'))):
        raise ValueError('需要正向排列并按最高子项确定行高的普通 Handle')
    facts = (builder.layout_facts or {}).get('nodes', {})
    heights = set()
    text_rows = {}
    hidden = False
    for child in children:
        item = builder.sections[child]
        if item.get('._WndType') == 'Text':
            meta = (builder.visual_facts or {}).get('nodes', {}).get(child, {}).get('text', {})
            text = meta.get('resolved', item.get('$Text', ''))
            plain = not (source_vertical(builder, item, meta) or has_rich_markup(item, text)
                         or any(marker in text for marker in ('\n', '\r', r'\n', r'\r', '\t')))
            inline = _bool(item.get('RichText'), True)
            if plain and inline and _bool(item.get('MultiLine')):
                width = _standalone_text_width(builder, name, cfg, children, child, item, meta)
                if width is not None:
                    text_rows[child] = width
            flows_inline = inline and (_bool(item.get('RichText')) or _bool(item.get('MultiLine')))
            if not plain or (flows_inline and child not in text_rows):
                raise ValueError(f'{child} 的文字排版需要独立的行内规则')
        if builder.source_active(child):
            heights.add(_rect(facts.get(child, {}))['h'])
        else:
            hidden = True
    if hidden and heights and not _bool(cfg.get('IgnoreInvisibleChild')):
        raise ValueError('旧端保留隐藏子项的占位')
    if _int(cfg.get('VAlign')) and len(heights) > 1:
        raise ValueError('子项高度不一致，旧端需要行内垂直对齐')
    return text_rows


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
