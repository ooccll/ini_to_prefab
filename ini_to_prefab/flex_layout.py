"""Match KGUI Flex layouts to the target's existing Creator Layout component."""
import math
import struct


ROW_DEFAULTS = {'Direction': 1, 'FlexDirection': 2, 'Wrap': 1, 'JustifyContent': 0,
                'AlignItems': 1, 'AlignContent': 1, 'AutoLength': 0}
EDGES = ('Left', 'Top', 'Right', 'Bottom')
SIZE_LIMITS = ('FlexMinWidth', 'FlexMinHeight', 'FlexMaxWidth', 'FlexMaxHeight')
ITEM_SIZE_FIELDS = ('FlexGrow', 'FlexShrink', 'FlexBasis', 'AspectRatio', *SIZE_LIMITS)
MARGIN_FIELDS = tuple('FlexMargin' + edge for edge in EDGES)
ITEM_FIELDS = (*ITEM_SIZE_FIELDS, *MARGIN_FIELDS)
FLEX_TYPES = {'FlexHandle', 'WndFlexContainer'}
LIST_TYPES = {'WndList', 'WndTreeList'}


def _margin_source(cfg):
    return {field: cfg[field] for field in MARGIN_FIELDS if field in cfg}


def _source_float(raw, label):
    try:
        value, = struct.unpack('f', struct.pack('f', float(raw)))
    except (ValueError, OverflowError):
        raise ValueError(f'{label}={raw} 超出有效数值范围') from None
    if not math.isfinite(value):
        raise ValueError(f'{label}={raw} 不是有限值')
    return value


def _cell_margins(source):
    margins = {}
    for child, fields in source.items():
        for field, raw in fields.items():
            value = _source_float(raw, f'{child} 外边距 {field}')
            # The original INI decoder ignores values within this threshold.
            if abs(value) <= .001:
                continue
            if value < 0:
                raise ValueError(f'{child}.{field}={raw} 表示旧端自动边距，DX Layout 无法等价表达')
            margins.setdefault(child, {})[field.removeprefix('FlexMargin')] = value
    return margins


def _has_independent_position(fact, owner):
    sources = fact.get('sources', {})
    return any(sources.get(axis, {}).get('known') and
               (sources[axis].get('source') != 'flex-yoga' or sources[axis].get('target') != owner)
               for axis in ('x', 'y'))


def _row_padding(builder, name, cfg, children, cell_margins, tolerance, *, fill_child=None):
    for field, default in ROW_DEFAULTS.items():
        if float(cfg.get(field, default)) != default:
            raise ValueError(f'{field}={cfg[field]} 超出从左向右、起点对齐、自动换行的映射范围')
    # Nested source Flex containers share the outer Yoga layout direction.
    parent = builder.sections.get(cfg.get('._Parent'), {})
    enclosing_types = FLEX_TYPES if cell_margins is not None or cfg['._WndType'] == 'WndFlexContainer' else {'FlexHandle'}
    while parent.get('._WndType') in enclosing_types:
        if float(parent.get('Direction', 1)) != 1:
            raise ValueError('外层 Flex 容器的阅读方向与 Grid 不同')
        parent = builder.sections.get(parent.get('._Parent'), {})
    padding = {'Padding' + edge: float(cfg.get('FlexPadding' + edge, 0)) for edge in EDGES}
    if any(value < 0 or not math.isfinite(value) for value in padding.values()):
        raise ValueError('Grid 需要有限的非负内边距')

    if builder._layout_resize(cfg):
        raise ValueError('需要固定尺寸的容器')
    if any(float(cfg.get(key, 0)) for key in SIZE_LIMITS):
        raise ValueError('容器自身带 Flex 尺寸限制')
    facts = (builder.layout_facts or {}).get('nodes', {})
    item_fields = ITEM_FIELDS if cell_margins is None else ITEM_SIZE_FIELDS
    active_children = []
    for child in children:
        item = builder.sections[child]
        for field in item_fields:
            if child == fill_child and field in ('FlexGrow', 'FlexShrink'):
                continue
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
        if (cell_margins or cfg['._WndType'] == 'WndFlexContainer') and (
                item.get('AnchorArgs') or item.get('._WndType') in {'WndPage', 'TreeLeaf'}
                or _has_independent_position(facts.get(child, {}), name)):
            raise ValueError(f'{child} 使用独立的位置或激活规则，无法核对带外边距的 Grid')
        if builder.source_active(child):
            active_children.append(child)
    if not active_children:
        if cell_margins:
            width, height = builder._node_size(name)
            if not all(math.isfinite(value) and value > 0 for value in (
                    width - padding['PaddingLeft'] - padding['PaddingRight'], height)):
                raise ValueError('需要有效的固定布局空间以承载随后显示的子项')
        return padding, None
    owner = facts.get(name, {})
    rect = owner.get('rect')
    if (owner.get('status') != 'final' or not rect or min(rect['w'], rect['h']) <= 0
            or not all(math.isfinite(rect[key]) for key in ('x', 'y', 'w', 'h'))):
        raise ValueError('需要容器的最终布局矩形')
    available = rect['w'] - padding['PaddingLeft'] - padding['PaddingRight']
    left, top = rect['x'] + padding['PaddingLeft'], rect['y'] + padding['PaddingTop']
    used = row_height = max_delta = 0.0
    for child in active_children:
        fact = facts.get(child, {})
        r = fact.get('rect')
        if (fact.get('status') != 'final' or not r or fact.get('parentRect') != rect
                or fact.get('snapshot') != owner.get('snapshot')
                or min(r['w'], r['h']) < 0 or not all(math.isfinite(r[key]) for key in ('x', 'y', 'w', 'h'))):
            raise ValueError(f'{child} 缺少同一状态的最终布局矩形')
        edges = (cell_margins or {}).get(child, {})
        margin_left, margin_top, margin_right, margin_bottom = (edges.get(edge, 0) for edge in EDGES)
        outer_width = margin_left + r['w'] + margin_right
        if outer_width > available:
            raise ValueError(f'{child} 的占用宽度超出容器可用宽度')
        if used + outer_width > available:
            top += row_height
            used = row_height = 0
        delta = max(abs(r['x'] - (left + used + margin_left)), abs(r['y'] - (top + margin_top)))
        if delta > tolerance:
            raise ValueError(f'{child} 的源位置与 Grid 换行结果不同，首次重排偏移 {delta:g} 像素')
        max_delta = max(max_delta, delta)
        used += outer_width
        row_height = max(row_height, margin_top + r['h'] + margin_bottom)
    return padding, max_delta


def _single_row_fill(builder, name, cfg, children, margins):
    """Verify that one window fills exactly the space left by fixed siblings in this row."""
    candidates = [child for child in children if float(builder.sections[child].get('FlexGrow', 0))]
    if len(candidates) != 1 or len(children) < 2:
        return None
    fill = candidates[0]
    fixed = sum(_source_float(cfg.get('FlexPadding' + edge, 0), edge) for edge in ('Left', 'Right'))
    for child in children:
        item = builder.sections[child]
        if (item.get('._WndType') not in {'WndWindow', 'WndEdit', 'WndButton', 'WndCheckBox'}
                or not builder.source_active(child) or builder._layout_resize(item)
                or item.get('StretchAnchorDst') or item.get('AnchorArgs') or child in builder.size_anchors
                or any(float(item.get(key, 0)) for key in ('FlexBasis', 'AspectRatio', *SIZE_LIMITS))):
            return None
        width = _source_float(item.get('Width', 0), f'{child}.Width')
        edges = margins.get(child, {})
        fixed += edges.get('Left', 0) + edges.get('Right', 0)
        if width <= 0:
            return None
        if child == fill:
            if min(_source_float(item.get(key, 0), f'{child}.{key}') for key in ('FlexGrow', 'FlexShrink')) < 1:
                return None
            basis = width
        else:
            if float(item.get('FlexShrink', 0)) or builder._node_size(child)[0] != width:
                return None
            fixed += width
    # The Widget adds a constant to the parent's width. Require an exact fit:
    # even a subpixel overflow can push the last cell to the next band.
    width = builder._node_size(name)[0]
    if width < fixed + basis or width - fixed != builder._node_size(fill)[0]:
        return None
    return {'child': fill, 'widthOffset': -fixed, 'minRowWidth': fixed + basis}


def _equal_flex_children(builder, children, horizontal, wrap, margins):
    """Prove the same main size for every nonempty subset, above and below its base size."""
    if not any(float(builder.sections[child].get(key, 0)) for child in children
               for key in ('FlexGrow', 'FlexShrink', 'FlexBasis')):
        return False
    if wrap or margins:
        raise ValueError('逐项伸缩仅能在无外边距、不换行的单行布局中核对等分')
    dimension = 'Width' if horizontal else 'Height'
    signatures = set()
    for child in children:
        item = builder.sections[child]
        if builder._layout_resize(item) or item.get('._WndType') not in {
                'Image', 'Box', 'WndWindow', 'WndButton', 'WndCheckBox', 'Handle'} or (
                item.get('._WndType') == 'Handle' and float(item.get('HandleType', 0)) != 0):
            raise ValueError(f'{child} 的原始尺寸无法确定为固定值')
        basis = _source_float(item.get('FlexBasis', 0), f'{child}.FlexBasis')
        if abs(basis) <= .001:
            basis = _source_float(item.get(dimension, 0), f'{child}.{dimension}')
        grow, shrink = (_source_float(item.get(key, 0), f'{child}.{key}') for key in ('FlexGrow', 'FlexShrink'))
        if basis <= 0 or min(grow, shrink) < 1:
            raise ValueError(f'{child} 缺少可在扩张、收缩和显隐后保持等分的基础尺寸或伸缩权重')
        signatures.add((basis, grow, shrink))
    if len(signatures) != 1:
        raise ValueError('直属子项的有效基础尺寸或伸缩权重不同，CHILDREN 无法保持逐项尺寸')
    _source_float(len(children) * max(grow, basis, basis * shrink), '子项基础尺寸或伸缩权重总量')
    return True


def _arranged_flex(builder, name, cfg, children, justify, cell_margins, *, auto_length=False, use_wrap=False,
                   fill_child=None):
    from .hd_layout_arrangement import measure_layout_offset

    for field in (('Direction',) if use_wrap else ('Direction', 'AlignItems', 'AlignContent')):
        if float(cfg.get(field, ROW_DEFAULTS[field])) != ROW_DEFAULTS[field]:
            raise ValueError(f'{field}={cfg[field]} 超出固定矩形、正向起点对齐的布局范围')
    direction = float(cfg.get('FlexDirection', ROW_DEFAULTS['FlexDirection']))
    if direction not in {0, 2}:
        raise ValueError(f'FlexDirection={cfg["FlexDirection"]} 使用了反向排列')
    wrap = float(cfg.get('Wrap', ROW_DEFAULTS['Wrap']))
    if wrap not in {0, 1}:
        raise ValueError(f'Wrap={cfg["Wrap"]} 使用了反向换行')
    if cell_margins and not wrap and not auto_length:
        raise ValueError('带外边距的单行 Layout 在交叉轴只限制范围，当前仅映射换行 Grid')
    if (not auto_length and builder._layout_resize(cfg)) or any(float(cfg.get(key, 0)) for key in SIZE_LIMITS):
        raise ValueError('需要没有 Flex 尺寸限制的固定容器')
    parent = builder.sections.get(cfg.get('._Parent'), {})
    while parent.get('._WndType') in FLEX_TYPES:
        if float(parent.get('Direction', ROW_DEFAULTS['Direction'])) != ROW_DEFAULTS['Direction']:
            raise ValueError('外层 Flex 容器使用了不同的阅读方向')
        parent = builder.sections.get(parent.get('._Parent'), {})

    padding = {'Padding' + edge: _source_float(cfg.get('FlexPadding' + edge, 0), 'FlexPadding' + edge)
               for edge in EDGES}
    if auto_length:
        # Yoga resolves negative padding to zero (including FiltersCommon's bottom padding).
        padding = {key: max(0, value) for key, value in padding.items()}
    if any(value < 0 or not math.isfinite(value) for value in padding.values()):
        raise ValueError('Layout 需要有限的非负内边距')
    horizontal = direction == 2
    size_followers = set()
    if auto_length:
        if not use_wrap and justify not in (0, 1):
            raise ValueError('自动长度暂不支持该主轴间距')
        cross_axis = 1 if horizontal else 0
        size_anchor = builder.size_anchors.get(name)
        if cfg.get('StretchAnchorDst') and (size_anchor is None or size_anchor.offsets[cross_axis] is not None):
            raise ValueError('内容增长轴使用尺寸挂靠，或尺寸目标无法静态解析')
        if any(float(cfg.get(key, default)) != default for key, default in (
                ('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0))):
            raise ValueError('容器的轴心或变换与自动长度的起始边冲突')
        if builder.sections.get(cfg.get('._Parent'), {}).get('._WndType') in FLEX_TYPES | LIST_TYPES:
            raise ValueError('嵌套 Flex 的尺寸由外层排版计算')
        if not wrap:
            size_child = _prove_single_band(builder, name, cfg, children, horizontal, padding, cell_margins)
            if size_child is not None:
                size_followers.add(size_child)
    facts = (builder.layout_facts or {}).get('nodes', {})
    if cfg['._WndType'] == 'WndFlexContainer':
        row_width = 0
        if auto_length and horizontal and wrap:
            bounds = facts.get(name, {}).get('rect') or {}
            row_width = bounds.get('w', 0) - padding['PaddingLeft'] - padding['PaddingRight']
        size_followers.update(_measured_window_size_followers(builder, children, row_width, cell_margins or {}))
    equal_children = fill_child is None and _equal_flex_children(builder, children, horizontal, wrap, cell_margins)
    fields = ('AspectRatio', *SIZE_LIMITS) if equal_children else ITEM_SIZE_FIELDS
    if cell_margins is None:
        fields = (*fields, *MARGIN_FIELDS)
    for child in children:
        item = builder.sections[child]
        if cfg['._WndType'] != 'FlexHandle' and not item.get('._WndType', '').startswith('Wnd'):
            raise ValueError(f'{child} 不是参与源窗口 Flex 排列的子窗口')
        for field in fields:
            if child == fill_child and field in ('FlexGrow', 'FlexShrink'):
                continue
            if float(item.get(field, 0)) != 0:
                raise ValueError(f'{child}.{field}={item[field]} 需要逐项尺寸或边距规则')
        if _has_independent_position(facts.get(child, {}), name):
            raise ValueError(f'{child} 的源坐标由其它布局控制')

    if use_wrap:
        from .hd_wrap import measure_wrap, wrap_options
        from .hd_label_layout import fixed_text_box, source_vertical

        for child in children:
            item = builder.sections[child]
            if item.get('._WndType') == 'Text':
                meta = (builder.visual_facts or {}).get('nodes', {}).get(child, {}).get('text', {})
                if not fixed_text_box(item) or source_vertical(builder, item, meta):
                    raise ValueError(f'{child} 需要保持独立的 Flex 文本尺寸')
        options = wrap_options(int(justify), int(cfg.get('AlignItems', 1)) - 1,
                               int(cfg.get('AlignContent', 1)) - 1, auto_height=auto_length)
        delta = measure_wrap(builder, name, options, padding, margins=cell_margins, size_followers=size_followers,
                             children=children)
        return {**padding, '_layoutOptions': options}, delta

    centered = justify == 1
    options = {
        'layout_type': 3 if wrap else (1 if horizontal else 2),
        'start_axis': 0 if horizontal else 1,
        'horizontal_direction': 2 if centered and horizontal else 0,
        'vertical_direction': 2 if centered and not horizontal else 1,
        'spacing_mode_x': int(justify == 4 and horizontal),
        'spacing_mode_y': int(justify == 4 and not horizontal),
        'resize': 2 if equal_children else 0,
    }
    if auto_length:
        # The cross axis exactly encloses the bands, so CENTER has zero free space.
        # This selects DX's band measurement even when no visible cell has margins.
        options.update(layout_type=3, resize=1, spacing_x=0, spacing_y=0)
        options['vertical_direction' if horizontal else 'horizontal_direction'] = 2
    max_delta = measure_layout_offset(builder, name, options, padding=padding, margins=cell_margins, children=children,
                                      pin_cross=not wrap and not auto_length, size_followers=size_followers)
    return {**padding, '_layoutOptions': options}, max_delta


def _measured_window_size_followers(builder, children, row_width, margins):
    facts = (builder.layout_facts or {}).get('nodes', {})
    for child in children:
        binding = builder.size_anchors.get(child)
        if (not binding or builder.sections[child].get('._WndType') != 'WndWindow'
                or builder.children.get(child) != [binding.target] or binding.target in builder.size_anchors):
            continue
        owner, target = facts.get(child, {}), facts.get(binding.target, {})
        bounds, target_rect = owner.get('rect'), target.get('rect')
        if (owner.get('status') != 'final' or target.get('status') != 'final' or not bounds or not target_rect
                or target.get('parentRect') != bounds or target.get('snapshot') != owner.get('snapshot')):
            continue
        if all(offset is None or abs(bounds[axis] - max(0, target_rect[axis] + offset)) <= .5
               for axis, offset in zip(('w', 'h'), binding.offsets)):
            yield child
            continue
        # A zero-height window may still have its pre-anchor size in the Flex snapshot.
        # Its fixed-size Handle supplies both dimensions on the first Widget refresh.
        handle = binding.target
        layout = builder.layout_arrangements.get(handle) or {}
        edges = margins.get(child, {})
        available = row_width - edges.get('Left', 0) - edges.get('Right', 0)
        # If the window already has its target width, the normal Flex geometry
        # check below accounts for it (including centered pixel rounding).
        if (bounds['h'] != 0 or binding.offsets != (0, 0) or available <= 0 or target_rect['w'] <= 0
                or (target_rect['w'] > available and target_rect['w'] != bounds['w'])
                or target_rect['h'] <= 0 or builder.sections[handle].get('._WndType') != 'Handle'
                or layout.get('resize') != 0):
            continue
        sources = target.get('sources', {})
        if all(sources.get(field, {}).get('known') and sources[field].get('source') == 'declared'
               for field in ('width', 'height')):
            builder.report['warnings'].append({'code': 'hd_size_widget_initial_mismatch', 'node': child,
                'target': handle, 'sourceSize': [bounds['w'], bounds['h']],
                'targetSize': [target_rect['w'], target_rect['h']],
                'reason': '源快照中的窗口仍为零高度，首次尺寸挂靠刷新时将跟随直属 Handle 的宽高。'})
            yield child


def _prove_single_band(builder, name, cfg, children, horizontal, padding, margins):
    # A single cell stays on its own band even if it overflows. Its independent
    # main-axis size binding does not participate in cross-axis measurement.
    if len(children) == 1:
        child = children[0]
        binding = builder.size_anchors.get(child)
        return child if binding and binding.offsets[int(horizontal)] is None else None
    dimension, before, after = ('Width', 'Left', 'Right') if horizontal else ('Height', 'Top', 'Bottom')
    owner_size = builder._node_size(name)[0 if horizontal else 1]
    available = owner_size - padding['Padding' + before] - padding['Padding' + after]
    if not children or dimension not in cfg or cfg.get('StretchAnchorDst') or available <= 0:
        raise ValueError('Wrap=0 缺少可核实的固定主轴空间或子项')
    total = 0
    for child in children:
        item = builder.sections[child]
        if (dimension not in item or builder._layout_resize(item) or item.get('StretchAnchorDst')
                or item.get('._WndType') not in {'WndWindow', 'WndButton', 'WndCheckBox', 'WndListNode', 'WndTreeNode',
                                                  'Image', 'Box', 'Handle'}
                or (item.get('._WndType') == 'Handle' and float(item.get('HandleType', 0)) != 0)):
            raise ValueError(f'Wrap=0 的 {child} 主轴尺寸可变，Grid 可能折行')
        extent = _source_float(item[dimension], f'{child}.{dimension}')
        if extent < 0:
            raise ValueError(f'{child} 的主轴尺寸无效')
        edges = (margins or {}).get(child, {})
        total += extent + edges.get(before, 0) + edges.get(after, 0)
    if total > available:
        raise ValueError(f'Wrap=0 全部子项占用 {total:g}，超过主轴 {available:g}，保留源单行或单列')
    return None


def _check_tree_children(builder, children):
    last = None
    for child in children:
        item = builder.sections[child]
        if item.get('._WndType') != 'WndTreeNode':
            continue
        level = int(item.get('Level', 0))
        if last is not None and level > last:
            raise ValueError(f'{child} 的可见性依赖上级树节点的展开状态')
        if _source_float(item.get('IndentWidth', 0), 'IndentWidth'):
            raise ValueError(f'{child} 使用树节点专用缩进 IndentWidth')
        last = level


def _flex_source(cfg):
    return {k: v for k, v in cfg.items() if k in ROW_DEFAULTS or k.startswith('Flex')
            or k in {'Width', 'Height', 'AutoSize', 'AspectRatio', 'StretchAnchorDst', 'StretchAnchorArgs'}
            or k.startswith('Pivot')}


def flex_row_grids(builder):
    from .hd_layout_arrangement import PIXEL_ROUNDING_TOLERANCE, record_arrangement
    from .hd_size_anchor import SizeAnchor
    from .wnd_container import window_children

    grids = {}
    scroll_layouts = {spec.get('content') for spec in builder.scroll_specs.values()
                      if spec.get('layout', 'none') != 'none'}
    scroll_contents = {builder.scroll_content(owner)[0] for owner, cfg in builder.sections.items()
                       if cfg.get('._WndType') == 'WndScroll' or owner in builder.scroll_specs}
    capabilities = builder.visual_assets.get('hdCapabilities', {})
    supports_arrangement = capabilities.get('layoutArrangement')
    supports_margins = capabilities.get('layoutCellMargin')
    root = builder.root_name
    root_source = _margin_source(builder.sections[root])
    if root_source:
        try:
            has_root_margin = bool(_cell_margins({root: root_source}))
        except ValueError:
            has_root_margin = True
        if has_root_margin:
            builder.report['warnings'].append({'code': 'hd_layout_cell_margin_without_parent', 'node': root,
                'source': root_source, 'reason': '预制根在当前预制内没有直属父 Layout，外边距保留为源事实。'})
    for name, cfg in builder.sections.items():
        typ = cfg.get('._WndType')
        if typ not in FLEX_TYPES | LIST_TYPES:
            continue
        children, decorations = (window_children(builder, name) if typ == 'WndFlexContainer'
                                 else (builder.children.get(name, []), []))
        source = {child: fields for child in children if (fields := _margin_source(builder.sections[child]))}
        child_sizing = {}
        for child in children:
            item = builder.sections[child]
            if any(key in item for key in ITEM_SIZE_FIELDS):
                child_sizing[child] = {key: item[key] for key in (*ITEM_SIZE_FIELDS, 'Width', 'Height', 'AutoSize')
                                       if key in item}
        try:
            auto_flag = int(cfg.get('AutoLength', 0))
            if auto_flag not in (0, 1):
                raise ValueError('AutoLength 的 INI 值超出已核实的 0/1 范围')
            auto_length = auto_flag == 1
            if typ in LIST_TYPES and not auto_length:
                continue
            if typ == 'WndTreeList':
                _check_tree_children(builder, children)
            parsed_margins = _cell_margins(source)
            if typ != 'FlexHandle' and name in builder.scroll_specs:
                if parsed_margins or auto_length:
                    raise ValueError('滚动组件使用独立的内容节点排列')
                continue
            justify = float(cfg.get('JustifyContent', ROW_DEFAULTS['JustifyContent']))
            cell_margins = parsed_margins if supports_margins else None
            if name in scroll_layouts:
                raise ValueError('滚动内容使用显式指定的 Layout')
            if auto_length and name in scroll_contents:
                raise ValueError('滚动内容尺寸由 ScrollView 内部容器接管')
            if (auto_length and typ == 'WndFlexContainer'
                    and (decorations or name in (builder.layout_facts or {}).get('clipOwners', ()))
                    and (not capabilities.get('widgetSizeAnchor') or cfg.get('StretchAnchorDst'))):
                raise ValueError('独立排版层的自动长度需要外层窗口有可用的 Widget 尺寸目标')
            # Keep Grid for the rows it already expresses, including SPACE_AROUND.
            use_wrap = (typ in FLEX_TYPES and name not in scroll_contents
                        and float(cfg.get('FlexDirection', 2)) == 2 and float(cfg.get('Wrap', 1)) == 1
                        and justify in {0, 1, 2} and (justify == 2 or float(cfg.get('AlignItems', 1)) != 1
                                                    or float(cfg.get('AlignContent', 1)) != 1))
            if not use_wrap and justify not in {0, 1, 4}:
                raise ValueError(f'JustifyContent={justify:g} 缺少等价的 DX Layout 主轴对齐方式')
            if cell_margins and justify == 4:
                raise ValueError('有效子项外边距会关闭自动均分，无法同时保持 SPACE_AROUND')
            if not use_wrap and not supports_arrangement and typ == 'WndFlexContainer' and not cell_margins:
                raise ValueError('目标工程缺少可导出的 DX 布局居中和平均分布能力')
            row_grid = justify == 0 and float(cfg.get('FlexDirection', 2)) == 2 and float(cfg.get('Wrap', 1)) == 1
            fill = None
            if (typ == 'WndFlexContainer' and row_grid and not auto_length and name not in scroll_contents
                    and capabilities.get('widgetSizeAnchor') and (not parsed_margins or supports_margins)):
                fill = _single_row_fill(builder, name, cfg, children, parsed_margins)
            fill_child = fill['child'] if fill else None
            if use_wrap:
                grid, max_delta = _arranged_flex(builder, name, cfg, children, justify, cell_margins,
                                                 auto_length=auto_length, use_wrap=True, fill_child=fill_child)
                if max_delta is not None and max_delta > PIXEL_ROUNDING_TOLERANCE:
                    raise ValueError(f'Wrap 首次排列与源矩形最多相差 {max_delta:g} 像素')
            elif auto_length:
                if not supports_arrangement or not capabilities.get('layoutAutoLength'):
                    raise ValueError('目标工程缺少可导出的 Grid 自动长度排列')
                grid, max_delta = _arranged_flex(builder, name, cfg, children, justify, cell_margins, auto_length=True)
            elif row_grid or not supports_arrangement:
                # Preserve the established row Grid path, including size-only Widgets on its cells.
                if typ == 'WndFlexContainer' and parsed_margins and not supports_margins:
                    raise ValueError('目标工程缺少可导出的逐项四边外边距')
                tolerance = PIXEL_ROUNDING_TOLERANCE if cell_margins or supports_arrangement else 1e-5
                grid, max_delta = _row_padding(builder, name, cfg, children, cell_margins, tolerance,
                                                fill_child=fill_child)
            else:
                if name in builder.scroll_specs:
                    raise ValueError('滚动组件使用独立的内容节点排列')
                grid, max_delta = _arranged_flex(builder, name, cfg, children, justify, cell_margins)
                if (max_delta is not None and max_delta > PIXEL_ROUNDING_TOLERANCE
                        and (cell_margins or justify == 0 or grid['_layoutOptions']['resize'] == 2)):
                    raise ValueError(f'源矩形与 Layout 重排结果相差 {max_delta:g} 像素')
        except ValueError as exc:
            warning = {'code': 'container_mapping_requires_decision', 'node': name, 'type': typ,
                       'reason': str(exc), 'source': _flex_source(cfg)}
            if source:
                warning['childMargins'] = source
            if child_sizing:
                warning['childSizing'] = child_sizing
            if typ == 'WndTreeList':
                warning['treeNodes'] = {child: {key: builder.sections[child][key]
                    for key in ('Level', 'IndentWidth') if key in builder.sections[child]}
                    for child in children if builder.sections[child].get('._WndType') == 'WndTreeNode'}
            builder.report['warnings'].append(warning)
            continue
        grids[name] = grid
        if fill:
            builder.size_anchors[fill_child] = SizeAnchor(name, (fill['widthOffset'], None))
            builder.visual_bindings.setdefault(name, {})['flexFill'] = dict(
                **fill, childSizing=child_sizing, runtimeVerified=False)
            builder.report['warnings'].append(dict(code='hd_flex_fill_partial', node=name, **fill,
                childSizing=child_sizing, childMargins=source,
                reason='单个伸缩子窗口按当前同排占宽跟随容器。其它子项显隐、改宽或容器缩至换行时，业务需同步调整宽度偏移。'))
        if '_layoutOptions' in grid:
            record_arrangement(builder, name, _flex_source(cfg), grid['_layoutOptions'], max_delta)
            if typ in LIST_TYPES:
                builder.report['warnings'].append({'code': 'list_layout_only', 'node': name, 'type': typ,
                    'reason': 'Layout 处理当前直属节点的排列和尺寸；列表选择、数据绑定及树交互保留为源事实。'})
            if grid['_layoutOptions']['resize'] == 2:
                builder.visual_bindings[name]['layoutArrangement']['childSizing'] = child_sizing
        if cell_margins:
            grid['_cellMargins'] = cell_margins
            builder.visual_bindings.setdefault(name, {})['layoutCellMargin'] = {
                'source': source, 'target': cell_margins, 'maxInitialOffset': max_delta, 'runtimeVerified': False}
        if max_delta is not None and 1e-5 < max_delta <= PIXEL_ROUNDING_TOLERANCE:
            builder.report['warnings'].append({'code': 'hd_flex_layout_rounding', 'node': name,
                'maxPositionDelta': max_delta, 'reason': 'DX Layout 与旧端 Yoga 的像素取整存在亚像素差异。'})
        if '_layoutOptions' in grid:
            continue
        warning = {'code': 'flex_grid_limits', 'node': name,
                   'reason': ('Grid 按可见子项含外边距的尺寸换行，单项占宽需要保持在可用区域内。' if cell_margins
                              else 'Grid 随可见子项尺寸换行。单项超出可用宽度时，Creator 会跳过该项定位。')}
        if any(builder.sections[child].get('._WndType') == 'Text' and builder._layout_resize(builder.sections[child])
               for child in children):
            warning['reason'] += ' 自适应 Label 清空文字后可能保留原宽度，需隐藏节点来释放占位。'
        margin = float(builder.sections[children[-1]].get('FlexMarginBottom', 0)) if children and cell_margins is None else 0
        if margin:
            warning.update(lastItem=children[-1], lastItemBottomMargin=margin)
            warning['reason'] += ' 固定高度下末项底边距不影响当前排列，在它后面追加子项时需要重新核对。'
        builder.report['warnings'].append(warning)
    return grids


def pin_auto_length_origins(builder):
    """Keep the source top/left edge stationary as the content size changes."""
    for name, grid in builder.flex_row_grids.items():
        options = grid.get('_layoutOptions', {})
        if options.get('resize') != 1:
            continue
        owner = builder.objects[builder.node_ids[name]]
        layers = [builder.objects[ref['__id__']] for ref in owner['_children']
                  if builder.objects[ref['__id__']].get('_migrationOrigin', {}).get('role') == 'wnd-container-layout']
        height = options['start_axis'] == 0
        axis, field, fixed = ('y', 'height', 1) if height else ('x', 'width', 0)
        index = int(height)
        for node in [owner, *layers]:
            anchor = node['_anchorPoint']
            offset = (fixed - anchor[axis]) * node['_contentSize'][field]
            anchor[axis] = fixed
            node['_trs']['array'][index] += offset
            for ref in node['_children']:
                builder.objects[ref['__id__']]['_trs']['array'][index] -= offset
        binding = builder.visual_bindings[name]['layoutArrangement']
        binding['autoLengthAxis'] = field
        binding['keepsSizeWhileEmpty'] = options['layout_type'] != 4
        if float(builder.sections[name].get('Wrap', 1)) == 0:
            windows = builder.visual_bindings[name].get('windowLayout', {}).get('windows')
            binding['singleBandChildren'] = windows if windows is not None else list(builder.children.get(name, []))
            binding['singleBandLimit'] = '按 INI 声明的子项证明单行或单列；运行时追加或改变多项的主轴尺寸需重新核对。'
