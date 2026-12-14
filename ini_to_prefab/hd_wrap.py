"""Map Handle flow to DX Wrap and estimate the initial layout for reporting."""
import math
from pathlib import Path

from .core import _bool, _int, _num
from .hd_label_layout import fixed_text_box, has_rich_markup, source_show_all, source_vertical
from .hd_layout_arrangement import ARRANGEMENT_FIELDS, EDGES, _rect, record_arrangement


def wrap_options(horizontal, item, content, *, reverse=0, spacing=0, auto_height=False):
    if any(value not in (0, 1, 2) for value in (horizontal, item, content)) or reverse not in (0, 1):
        raise ValueError('Wrap 的对齐或换行方向超出已核实的枚举范围')
    return dict(layout_type=4, resize=int(auto_height), start_axis=0,
                horizontal_direction=(0, 2, 1)[horizontal], vertical_direction=(1, 2, 0)[content],
                wrap_item_vertical_align=int(item), wrap_row_reverse=int(reverse),
                spacing_x=0, spacing_y=spacing)


def project_wrap(width, height, options, padding, cells):
    """Use top-left coordinates. A Label may have one measured piece on each of several rows."""
    left, top, right, bottom = (padding.get('Padding' + edge, 0) for edge in EDGES)
    available = width - left - right
    if (not all(math.isfinite(v) and v >= 0 for v in (width, height, left, top, right, bottom))
            or available <= 0 or not math.isfinite(options['spacing_y'])):
        raise ValueError('Wrap 缺少有效的容器宽度、内边距或行距')
    rows = []
    row = []
    used = thickness = 0

    def finish():
        nonlocal row, used, thickness
        if row:
            rows.append((row, used, thickness))
        row = []
        used = thickness = 0

    for name, pieces, edges, inline in cells:
        ml, mt, mr, mb = (edges.get(edge, 0) for edge in EDGES)
        for i, (w, h) in enumerate(pieces):
            if not all(math.isfinite(v) and v >= 0 for v in (w, h)):
                raise ValueError(f'{name} 的排版尺寸无效')
            extent = ml + w + mr
            if i or (row and used + extent > available):
                # When the first glyph cannot fit, DX still raises the previous row's height.
                if not i and inline:
                    thickness = max(thickness, mt + h + mb)
                finish()
            row.append((name, used + ml, mt, w, h, mb))
            used += extent
            thickness = max(thickness, mt + h + mb)
            if inline and available - used <= .0001:
                finish()
    finish()
    gap = options['spacing_y']
    occupied = sum(line[2] for line in rows) + gap * max(len(rows) - 1, 0)
    if options['resize'] == 1:
        height = top + occupied + bottom
    # Right alignment indents each row without reversing its children.
    block = top + (height - top - bottom - occupied) * (1, 0, .5)[options['vertical_direction']]
    indent = (0, 1, .5)[options['horizontal_direction']]
    align = options['wrap_item_vertical_align'] / 2
    positions = {}
    offset = 0
    for members, used, thickness in rows:
        x = left + (available - used) * indent
        y = block + (occupied - offset - thickness if options['wrap_row_reverse'] else offset)
        for name, dx, mt, w, h, mb in members:
            px, py = x + dx, y + mt + (thickness - mt - h - mb) * align
            if name in positions:
                px, py = min(px, positions[name][0]), min(py, positions[name][1])
            positions[name] = (px, py)
        offset += thickness + gap
    return positions, height


def measure_wrap(builder, name, options, padding, *, margins=None, inline=None, size_followers=(), children=None):
    facts = (builder.layout_facts or {}).get('nodes', {})
    owner = facts.get(name, {})
    inline = inline or {}
    cells, rects = [], {}
    if children is None:
        children = builder.children.get(name, ())
    if not children and not options['resize']:
        return None
    bounds = _rect(owner, owner=True)
    for child in children:
        cfg = builder.sections[child]
        if (cfg.get('AnchorDst') or cfg.get('AnchorArgs')
                or ((cfg.get('StretchAnchorDst') or cfg.get('StretchAnchorArgs')) and child not in size_followers)
                or cfg.get('._WndType') in {'WndPage', 'TreeLeaf'}
                or any(_num(cfg.get(k), default) != default for k, default in (
                    ('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0)))):
            raise ValueError(f'{child} 使用独立锚点、变换或激活规则')
        if not builder.source_active(child):
            continue
        fact = facts.get(child, {})
        rect = _rect(fact)
        if fact.get('snapshot') != owner.get('snapshot') or fact.get('parentRect') != bounds:
            raise ValueError(f'{child} 缺少同一状态的父子矩形')
        rects[child] = rect
        pieces = inline[child]['pieces'] if child in inline else [(rect['w'], rect['h'])]
        cells.append((child, pieces, (margins or {}).get(child, {}), child in inline))
    positions, height = project_wrap(bounds['w'], bounds['h'], options, padding, cells)
    delta = abs(height - bounds['h'])
    for child, (x, y) in positions.items():
        rect = rects[child]
        delta = max(delta, abs(rect['x'] - bounds['x'] - x), abs(rect['y'] - bounds['y'] - y))
    return delta if positions or options['resize'] else None


def _label_plan(builder, child, cfg, meta):
    text = meta['resolved'] if 'resolved' in meta else builder._text_value(cfg, '$Text')
    if (source_vertical(builder, cfg, meta) or has_rich_markup(cfg, text)
            or any(k in text for k in ('\t', r'\t', r'\n', r'\r'))
            or any(_bool(cfg.get(k)) for k in ('AutoEtc', 'AutoTip', 'MlAutoAdj'))
            or cfg.get('EventID') not in (None, '', '0') or builder.children.get(child)
            or child in builder.size_anchors):
        raise ValueError(f'{child} 含特殊排版、交互或独立尺寸约束')
    if not _bool(cfg.get('RichText'), True):
        if not fixed_text_box(cfg):
            raise ValueError(f'{child} 是独立的自适应文字，Wrap 会拆分它的内容')
        return None
    if not source_show_all(cfg) and not builder._layout_resize(cfg):
        raise ValueError(f'{child} 需要保留固定文字框的裁剪')
    uuid = builder.label_font_uuid(cfg, meta)
    fonts = builder.visual_assets.get('fonts', {})
    font = next((f for f in fonts.values() if f.get('uuid') == uuid), {})
    suffix = Path(font.get('path') or '').suffix.lower()
    bitmap = suffix == '.fnt'
    if not uuid or suffix not in ('', '.ttf', '.fnt'):
        raise ValueError(f'{child} 缺少可识别的行内字体')
    return {'font': 'BMFont' if bitmap else 'TTF', 'lineHeight': None,
            'pieces': [] if not text else None}


def _measure_label(child, plan, meta):
    # An empty list is a known empty Label. None means the engine must measure it.
    boxes = meta.get('lineBoxes') or []
    if plan['pieces'] is None and (not meta.get('measurementKnown') or not boxes or meta.get('found') is False
                                   or len(boxes) != meta.get('lineCount') or meta.get('lineBoxesKnown') is False):
        raise ValueError(f'{child} 缺少可核对的文字分行度量')
    if not boxes:
        return
    for box in boxes:
        if not isinstance(box, dict) or any(
                not isinstance(box.get(k), (int, float)) or not math.isfinite(box[k]) for k in ('w', 'h')):
            raise ValueError(f'{child} 的文字分行度量无效')
    line_height = round(boxes[0]['h'])
    if line_height <= 0 or any(abs(box['h'] - line_height) > .5 for box in boxes):
        raise ValueError(f'{child} 无法使用统一的行内字高')
    plan['lineHeight'] = line_height
    if plan['pieces'] is None:
        plan['pieces'] = [(box['w'], line_height) for box in boxes]


def handle_wrap(builder, name, cfg):
    children = builder.children.get(name, ())
    source = {k: cfg[k] for k in (*ARRANGEMENT_FIELDS, 'PreviewCount') if k in cfg}
    kind = _int(cfg['HandleType'])
    inline, fixed, independent = {}, [], []
    ignore = _bool(cfg.get('IgnoreInvisibleChild'))

    def partial(reason, child=None):
        # Type 3 specifies the flow itself. A child limitation cannot undo that choice.
        if kind != 3:
            raise ValueError(reason)
        warning = {'code': 'hd_wrap_partial', 'node': name, 'source': source, 'reason': reason}
        if child is not None:
            warning['child'] = child
        builder.report['warnings'].append(warning)

    def alignment(key, limit=2):
        value = _int(cfg.get(key))
        if not 0 <= value <= limit:
            partial(f'{key}={value} 超出有效范围，按默认值 0 排版')
            return 0
        return value

    try:
        options = wrap_options(alignment('HAlign'), alignment('VAlign'), alignment('ContentVAlign'),
                               reverse=alignment('RowReverse', 1), spacing=_int(cfg.get('RowSpacing')))
        if cfg.get('$AppendString') or _num(cfg.get('SpacingX')):
            partial('动态追加内容或非标准列间距无法核对')
        if kind in (1, 2):
            # The maximum-item rule is equivalent only for invariant, uniform rows.
            row = _num(cfg.get('MinRowHeight'))
            if (not children or row <= 0 or (kind == 2 and _num(cfg.get('MaxRowHeight')) < row)
                    or any(builder.sections[c].get('._WndType') not in {'Handle', 'Image', 'Null', 'Box'}
                           or _num(builder.sections[c].get('Height')) != row
                           or builder._layout_resize(builder.sections[c]) for c in children)):
                raise ValueError('固定或受限行高无法由同行最高子项保证')
        facts = (builder.visual_facts or {}).get('nodes', {})
        for child in children:
            item = builder.sections[child]
            if item.get('._WndType') != 'Text':
                continue
            meta = facts.get(child, {}).get('text', {})
            try:
                plan = _label_plan(builder, child, item, meta)
            except ValueError as exc:
                partial(f'{exc}，保留该节点自身的文字映射', child)
                independent.append(child)
                continue
            if plan is None:
                fixed.append(child)
                continue
            inline[child] = plan
            try:
                _measure_label(child, plan, meta)
            except ValueError as exc:
                partial(f'{exc}，由引擎测量行内文字', child)
        padding = {'Padding' + edge: _num(cfg.get('Padding' + edge)) for edge in EDGES}
        delta = None
        if all(plan['pieces'] is not None for plan in inline.values()):
            try:
                delta = measure_wrap(builder, name, options, padding, inline=inline)
            except ValueError as exc:
                partial(f'{exc}，无法预测首次排版偏差')
    except ValueError as exc:
        reason = str(exc)
        if _int(cfg.get('PreviewCount')) > len(children):
            reason += '。源快照可能含 PreviewCount 预览副本，未将副本作为真实排版项'
        builder.report['warnings'].append({'code': 'hd_wrap_static', 'node': name,
                                           'source': source, 'reason': reason})
        return None
    record_arrangement(builder, name, source, options, delta)
    binding = builder.visual_bindings[name]['layoutArrangement']
    if inline:
        binding['inlineLabels'] = inline
        builder.report['warnings'].append({'code': 'hd_wrap_font_metrics', 'node': name,
            'labels': list(inline), 'reason': 'DX 行内文字由引擎测量，实际字宽、标点和换行可能与源布局不同。'})
    if fixed:
        binding['fixedLabels'] = fixed
    if independent:
        binding['independentLabels'] = independent
    if not ignore:
        builder.report['warnings'].append({'code': 'hd_layout_hidden_space_partial', 'node': name,
            'source': source, 'reason': 'DX Wrap 跳过隐藏子项，旧端可能保留占位。'})
    if kind != 3:
        builder.report['warnings'].append({'code': 'hd_wrap_special_handle', 'node': name, 'source': source,
            'reason': '仅转换当前聊天内容的排列。' if kind == 4 else '当前固定子项等高，后续改变行高需要重新核对。'})
    return options
