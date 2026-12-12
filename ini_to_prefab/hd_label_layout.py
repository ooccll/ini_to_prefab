"""Map KGUI Text layout onto native DX Label features."""
import math
from pathlib import Path
import re

from .core import _int, _literal_text_flag, _num
from .hd_anchor_geometry import resolve_anchor_target
from .hd_fonts import make_label_extension
from .item_events import MOUSE_EVENTS, event_mask


NONE, CLAMP, RESIZE_HEIGHT, RESIZE_WIDTH = 0, 1, 3, 5


def fixed_text_box(cfg):
    dimensions = (_num(cfg.get('Width')), _num(cfg.get('Height')))
    return not _literal_text_flag(cfg.get('AutoSize')) and all(
        math.isfinite(value) and value >= 1 for value in dimensions)


def source_show_all(cfg):
    # KItemText::Init makes explicit Tips take precedence in a fixed box.
    return (_literal_text_flag(cfg.get('ShowAll', '1')) and
            not (_literal_text_flag(cfg.get('AutoTip')) and fixed_text_box(cfg)))


def source_vertical(builder, cfg, metadata):
    # The source renderer resolves the current button state's font before reporting direction.
    if isinstance(metadata.get('vertical'), bool):
        return metadata['vertical']
    scheme = builder.font_schemes.get(_int(cfg.get('FontScheme')), {})
    font = builder.font_defs.get(_int(scheme.get('FontID')), {})
    return _literal_text_flag(cfg.get('Vertical')) or _literal_text_flag(font.get('Vertical'))


def dx_label_font(builder, label):
    font_uuid = (label.get('_N$file') or {}).get('__uuid__')
    if label.get('_isSystemFontUsed') or not font_uuid:
        return False
    # Creator imports OTF, but the installed game exporter only classifies TTF
    # and BMFont assets as non-system fonts. The store also supports explicit UUIDs.
    return all(Path(font['path']).suffix in {'.ttf', '.TTF', '.fnt', '.FNT'}
               for font in builder.visual_assets.get('fonts', {}).values()
               if font.get('uuid') == font_uuid and font.get('path'))


def positive_label_size(builder, label):
    size = builder.objects[label['node']['__id__']]['_contentSize']
    return all(math.isfinite(size[key]) and size[key] > 0 for key in ('width', 'height'))


def has_rich_markup(cfg, text):
    return _literal_text_flag(cfg.get('RichText', '1')) and bool(re.search(r'<[^>]+>', text))


def ensure_label_extension(builder, label):
    node_id = label['node']['__id__']
    refs = builder.objects[node_id]['_components']
    if not any(builder.objects[ref['__id__']]['__type__'] == 'cc.LabelExt' for ref in refs):
        refs.append({'__id__': builder.add(make_label_extension(node_id))})


def bind_label_overflow(builder):
    supported = builder.visual_assets.get('hdCapabilities', {}).get('labelOverflow')
    facts = (builder.visual_facts or {}).get('nodes', {})
    for name, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'Text':
            continue
        if builder.visual_bindings.get(name, {}).get('richTextSize', {}).get('mapped') is False:
            continue  # The static fallback already records the source overflow settings.
        auto_etc = _literal_text_flag(cfg.get('AutoEtc'))
        auto_tip = _literal_text_flag(cfg.get('AutoTip'))
        if not (auto_etc or auto_tip):
            continue
        label_id = builder._component(name, 'cc.Label')
        label = builder.objects[label_id] if label_id is not None else None
        metadata = facts.get(name, {}).get('text', {})
        source = {key: cfg[key] for key in ('AutoEtc', 'AutoTip', 'ShowAll', 'MultiLine', 'Vertical',
                                           'AutoSize', 'Width', 'Height') if key in cfg}
        binding = {'source': source, 'mapped': False}
        builder.visual_bindings.setdefault(name, {})['labelOverflow'] = binding
        if not auto_tip and source_show_all(cfg):
            binding['reason'] = '源文字全显，省略号未生效'
            continue
        if not supported:
            reason = '目标编辑器或导出器不支持 Label 溢出开关'
        elif label is None:
            reason = '实际文字组件不是 Label'
        elif not fixed_text_box(cfg):
            reason = '源文字没有固定的正宽高'
        elif not positive_label_size(builder, label):
            reason = '实际 Label 没有正宽高'
        elif source_vertical(builder, cfg, metadata):
            reason = 'DX 的省略号和 Tips 仅支持横排'
        elif (metadata.get('multiLine') or _literal_text_flag(cfg.get('MultiLine')) or
              label['_enableWrapText'] or label['_N$overflow'] not in (0, 1) or
              re.search(r'[\r\n]|\\[rn]', label['_string'])):
            reason = '最终文字不是固定框内的单行文本'
        elif has_rich_markup(cfg, label['_string']):
            reason = '源文本含富文本标记'
        elif not dx_label_font(builder, label):
            reason = '缺少游戏导出器可识别的字体资产'
        else:
            label.update({'_autoEtc': auto_etc, '_autoTip': auto_tip, '_N$overflow': 1,
                          '_enableWrapText': False})
            ensure_label_extension(builder, label)
            binding.update(mapped=True, autoEtc=auto_etc, autoTip=auto_tip)
            continue
        binding['reason'] = reason
        builder.report['warnings'].append({'code': 'hd_label_overflow_static', 'node': name, **binding})


def text_anchor_targets(builder):
    targets = {spec.target for spec in builder.size_anchors.values()}
    for name, cfg in builder.sections.items():
        for field in ('AnchorDst', 'StretchAnchorDst'):
            if path := cfg.get(field):
                try:
                    targets.add(resolve_anchor_target(name, path, builder.sections))
                except ValueError:
                    pass  # The anchor conversion reports unresolved references.
    return targets


def text_resize_conflict(builder, name, cfg, label, axes, *, independent_row=False):
    owner_id = label['node']['__id__']
    # An interaction Text already has a separate display child. Its alignment
    # Widget positions it within the source interaction rectangle without resizing it.
    if owner_id != builder.node_ids[name]:
        return '交互文字的换行尺寸跟随源约束，无法保留固定轴' if (
            cfg.get('StretchAnchorDst') or cfg.get('StretchAnchorArgs')) else None
    owner = builder.objects[owner_id]
    if not owner['_parent'] or owner['_children'] or name in builder.text_anchor_targets:
        return '源文字框承载根位置、子节点或其它节点的锚点'
    if cfg.get('AnchorDst') or cfg.get('AnchorArgs'):
        return '源文字显式指定了定位锚点'
    if cfg.get('StretchAnchorDst') or cfg.get('StretchAnchorArgs'):
        size_anchor = builder.size_anchors.get(name)
        if not size_anchor or any(size_anchor.offsets[axis] is not None for axis in axes):
            return '同一轴的尺寸由源锚点控制'
    transforms = (('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1), ('PivotScaleY', 1), ('PivotRotate', 0))
    if any(_num(cfg.get(key), default) != default for key, default in transforms):
        return '文字的自定义轴心或变换依赖原文字框'
    parent = builder.objects[owner['_parent']['__id__']]
    components = (builder.objects[ref['__id__']] for ref in parent['_components'])
    if any(component['__type__'] == 'cc.Layout' and component.get('_enabled', True) and
           (component.get('_N$layoutType', 0) or component.get('_resize', 0)) for component in components):
        return '父级 Layout 使用原文字框的排版尺寸'
    if not independent_row and builder.centered_layouts.get(cfg.get('._Parent'), {}).get('kind') == 'static':
        return '父级保留源居中布局的静态矩形'
    return None


def bind_explicit_label_auto_size(builder, name, cfg, label):
    """Keep size-to-text when a legacy single-line Text also declares ShowAll=0."""
    if (not builder.visual_assets.get('hdCapabilities', {}).get('labelResizeHeight')
            or cfg.get('._WndType') != 'Text' or not _literal_text_flag(cfg.get('AutoSize'))
            or cfg.get('ShowAll') != '0'
            or label['_N$overflow'] != CLAMP or label['_enableWrapText'] or _literal_text_flag(cfg.get('MultiLine'))
            or has_rich_markup(cfg, label['_string']) or re.search(r'[\r\n]|\\[rn]', label['_string'])
            or event_mask(cfg.get('EventID')) & MOUSE_EVENTS or not dx_label_font(builder, label)
            or builder.children.get(name) or text_resize_conflict(builder, name, cfg, label, (0, 1))):
        return
    label['_N$overflow'] = NONE
    builder.visual_bindings.setdefault(name, {})['labelAutoSize'] = {
        'mapped': True, 'overflow': 'None', 'source': {'AutoSize': cfg['AutoSize'], 'ShowAll': cfg['ShowAll']},
    }


def _independent_centered_row(builder, name, cfg, width):
    parent = cfg.get('._Parent')
    if builder.centered_layouts.get(parent, {}).get('kind') != 'static' or _int(cfg.get('HAlign')) != 1:
        return False
    handle = builder.sections[parent]
    if _int(handle.get('HandleType')) != 3 or any(_num(handle.get(k)) for k in ('PaddingLeft', 'PaddingRight')):
        return False
    facts = (builder.layout_facts or {}).get('nodes', {})
    fact = facts.get(name, {})
    rect, bounds = fact.get('rect'), fact.get('parentRect')
    if fact.get('status') != 'final' or not rect or not bounds or bounds['w'] != width:
        return False
    # The Handle can report the width of the current glyphs. Widening their
    # centered Label preserves its position only when the row belongs to it.
    if abs(rect['x'] + rect['w'] / 2 - (bounds['x'] + width / 2)) > 0.5:
        return False
    for sibling in builder.children[parent]:
        if sibling == name:
            continue
        other = facts.get(sibling, {})
        box = other.get('rect')
        if (other.get('status') != 'final' or other.get('snapshot') != fact.get('snapshot')
                or not box or other.get('parentRect') != bounds):
            return False
        if box['y'] < rect['y'] + rect['h'] and rect['y'] < box['y'] + box['h']:
            return False
    return True


def _full_text_mode(builder, name, cfg, label, vertical, multiline):
    if _literal_text_flag(cfg.get('AutoSize')):
        # KGUI removes the wrapping limit while measuring explicit AutoSize.
        if label['_N$overflow'] == NONE:
            return NONE, None
        conflict = text_resize_conflict(builder, name, cfg, label, (0, 1))
        return (None, conflict) if conflict else (NONE, None)
    if not multiline:
        conflict = text_resize_conflict(builder, name, cfg, label, (0, 1))
        return (None, conflict) if conflict else (NONE, None)
    axis = 0 if vertical else 1
    key = 'Height' if vertical else 'Width'
    bound = _num(cfg.get(key))
    node_size = builder.objects[label['node']['__id__']]['_contentSize']
    independent_row = (not vertical and label['node']['__id__'] == builder.node_ids[name]
                       and _independent_centered_row(builder, name, cfg, bound))
    size = bound if independent_row else node_size[key.lower()]
    if not (math.isfinite(bound) and bound >= 1 and math.isfinite(size) and size > 0):
        return None, '缺少按行或列换行所需的固定边长'
    if _literal_text_flag(cfg.get('MlAutoAdj')):
        return None, '旧端按内容额外调整换行边长'
    axes = (0, 1) if independent_row else (axis,)
    conflict = text_resize_conflict(builder, name, cfg, label, axes, independent_row=independent_row)
    if conflict:
        return None, conflict
    if independent_row:
        node_size['width'] = bound
    return (RESIZE_WIDTH if vertical else RESIZE_HEIGHT), None


def _fit_handle_text_height(builder, name, label, size, metadata):
    """Fit the current wrap to DX's single integer lineHeight when both widths agree on the lines."""
    if (not dx_label_font(builder, label) or not metadata.get('measurementKnown')
            or metadata.get('resolved') != label['_string'] or not label['_string']
            or metadata.get('stroke', 0) > 0):
        return
    lines = metadata.get('lineBoxes') or []
    if not lines or len(lines) != metadata.get('lineCount'):
        return
    height = lines[-1]['y'] + lines[-1]['h'] - lines[0]['y']
    if (not math.isfinite(height) or height <= 0 or abs(height - size['height']) > .5
            or any(line['w'] > size['width'] for line in lines)):
        return
    if len(lines) > 1 and _num(builder.sections[name].get('Width')) != size['width']:
        return  # The text probe wrapped at a different width from the Handle.
    line_height = max(1, math.floor(height / len(lines) + .5))
    label['_lineHeight'] = line_height
    source_step = (lines[1]['y'] - lines[0]['y'] if len(lines) > 1
                   else lines[0]['h'] + _num(builder.sections[name].get('RowSpacing')))
    if source_step != line_height or height != len(lines) * line_height:
        builder.report['warnings'].append({
            'code': 'handle_text_line_height_partial', 'node': name, 'sourceLineCount': len(lines),
            'sourceHeight': height, 'sourceLineStep': source_step, 'lineHeight': line_height,
            'reason': 'DX 用同一整数行高计算基线间距和总高。按当前文案校准总高，换行后仍可能有差异。',
        })


def bind_label_writing_modes(builder):
    caps = builder.visual_assets.get('hdCapabilities', {})
    facts = (builder.visual_facts or {}).get('nodes', {})
    for name, cfg in builder.sections.items():
        if cfg.get('._WndType') != 'Text':
            continue
        parent_layout = builder.visual_bindings.get(cfg.get('._Parent'), {}).get('layoutArrangement', {})
        if parent_layout.get('target', {}).get('layout_type') == 4:
            label_id = builder._component(name, 'cc.Label')
            if label_id is None:
                continue
            label = builder.objects[label_id]
            plan = parent_layout.get('inlineLabels', {}).get(name)
            if plan:
                label.update({'_N$overflow': NONE, '_enableWrapText': False})
                # KGUI uses the glyph height here. The Handle contributes the row gap once.
                if plan['lineHeight'] is not None:
                    label['_lineHeight'] = plan['lineHeight']
                binding = {'font': plan['font'], 'lineHeight': label['_lineHeight'], 'overflow': 'None'}
                if plan['font'] == 'BMFont':
                    binding['bitmapSpacingX'] = label['_spacingX']
                elif label['_spacingX']:
                    builder.report['warnings'].append({'code': 'hd_wrap_ttf_spacing', 'node': name,
                        'fontSpacing': cfg.get('FontSpacing'), 'reason': 'DX 行内 TTF 测量不计额外字间距。'})
                builder.visual_bindings.setdefault(name, {})['wrapInline'] = binding
            else:
                # Overflow.NONE would opt a fixed text box or Yoga cell into inline splitting.
                label.update({'_N$overflow': CLAMP, '_enableWrapText': _literal_text_flag(cfg.get('MultiLine'))})
                if name in parent_layout.get('fixedLabels', ()) and source_show_all(cfg):
                    builder.report['warnings'].append({'code': 'hd_wrap_fixed_label_clamp', 'node': name,
                        'reason': '独立文字框保持原尺寸参与换行，超出框的文字可能被裁剪。'})
            continue
        row_width = parent_layout.get('textRowWidths', {}).get(name)
        if row_width is not None:
            label_id = builder._component(name, 'cc.Label')
            if label_id is not None:
                label = builder.objects[label_id]
                node = builder.objects[label['node']['__id__']]
                size = node['_contentSize']
                text_anchor = .5 if _int(cfg.get('HAlign')) == 1 else 0
                node['_trs']['array'][0] += (node['_anchorPoint']['x'] - text_anchor) * (row_width - size['width'])
                size['width'] = row_width
                label.update({'_N$overflow': RESIZE_HEIGHT, '_enableWrapText': True})
                _fit_handle_text_height(builder, name, label, size, facts.get(name, {}).get('text', {}))
                builder.visual_bindings.setdefault(name, {})['labelWritingMode'] = {
                    'mapped': True, 'overflow': 'ResizeHeight', 'rowWidth': row_width,
                    'widthFollowsHandle': True,
                }
            continue
        if builder.visual_bindings.get(name, {}).get('richTextSize', {}).get('mapped') is False:
            continue  # Preserve the static RichText fallback box.
        metadata = facts.get(name, {}).get('text', {})
        vertical = source_vertical(builder, cfg, metadata)
        multiline = bool(metadata.get('multiLine', _literal_text_flag(cfg.get('MultiLine'))))
        full = source_show_all(cfg)
        if not (vertical or (multiline and full)):
            continue
        label_id = builder._component(name, 'cc.Label')
        if not vertical and label_id is None:
            continue  # RichText uses its own max-width and has no Label height limit.
        label = builder.objects[label_id] if label_id is not None else None
        source = {key: cfg[key] for key in ('Vertical', 'VertLtoR', 'FontSpacing', 'RowSpacing', 'ShowAll',
                                           'MultiLine', 'AutoSize', 'Width', 'Height', 'MlAutoAdj', 'FontScheme')
                  if key in cfg}
        binding = {'source': source, 'vertical': vertical, 'multiLine': multiline,
                   'showAll': full, 'mapped': False}
        builder.visual_bindings.setdefault(name, {})['labelWritingMode'] = binding
        if not caps.get('labelVertical' if vertical else 'labelResizeHeight'):
            reason = '目标编辑器或导出器缺少相应的 Label 排版能力'
        elif label is None or has_rich_markup(cfg, label['_string']):
            reason = '富文本无法使用普通 Label 的排版属性'
        elif not dx_label_font(builder, label):
            reason = '缺少游戏导出器可识别的字体资产'
        elif label['_N$overflow'] not in (NONE, CLAMP):
            if not vertical and label['_N$overflow'] == RESIZE_HEIGHT and label['_enableWrapText']:
                binding.update(mapped=True, overflow='ResizeHeight', showAllMapped=True)
                continue
            reason = '已有滚动布局接管了文字的换行与尺寸'
        else:
            autosize = vertical and _literal_text_flag(cfg.get('AutoSize'))
            mode, reason = (_full_text_mode(builder, name, cfg, label, vertical, multiline)
                            if full or autosize else (CLAMP, None))
            if vertical and mode is None and positive_label_size(builder, label):
                mode = CLAMP
            if mode == CLAMP and not positive_label_size(builder, label):
                mode, reason = None, '实际 Label 没有正宽高'
            if mode is not None:
                label.update({'_N$overflow': mode, '_enableWrapText': multiline and mode != NONE})
                overflow = {NONE: 'None', CLAMP: 'Clamp', RESIZE_HEIGHT: 'ResizeHeight', RESIZE_WIDTH: 'ResizeWidth'}[mode]
                binding.update(mapped=True, overflow=overflow, showAllMapped=full and mode != CLAMP)
                if vertical:
                    letter, column = label['_spacingX'], _int(cfg.get('RowSpacing'))
                    if letter < 0 or column < 0:
                        spacing_reason = 'DX 竖排间距的下限为零'
                        reason = f'{reason}；{spacing_reason}' if reason else spacing_reason
                    label.update(_writingMode=1, _columnDirection=int(_literal_text_flag(cfg.get('VertLtoR'))),
                                 _verticalCharacterSpacing=max(0, letter), _verticalColumnSpacing=max(0, column))
                    ensure_label_extension(builder, label)
        if reason:
            binding['reason'] = reason
            builder.report['warnings'].append({'code': 'hd_label_writing_mode_partial', 'node': name, **binding})
