"""Recognize the subset of legacy text runs faithfully exported by DX."""
from html import escape
import math
import re

from .core import _literal_text_flag, _num
from .hd_label_layout import CLAMP, positive_label_size, source_vertical, text_resize_conflict


RUN = re.compile(r'<text>(.*?)</text>', re.S)
FIELD = re.compile(r'\s*(?:text\s*=\s*"((?:\\[\s\S]|[^"\\])*)"|font\s*=\s*(\d+))')


def rich_scheme_ids(manifest):
    ids = set()
    if manifest.get('hdCapabilities', {}).get('richLocalization'):
        for table in manifest.get('localization', {}).get('tables', {}).values():
            for entry in table['entries'].values():
                for run in RUN.finditer(entry.get('value', '')):
                    ids.update(m[2] for m in FIELD.finditer(run[1]) if m[2])
    return ids


def _fields(body):
    pos, fields = 0, {}
    body = body.strip()
    while pos < len(body):
        match = FIELD.match(body, pos)
        if not match:
            raise ValueError('富文本段包含 DX 不支持的属性')
        key = 'text' if match[1] is not None else 'font'
        if key in fields:
            raise ValueError('富文本段属性重复')
        fields[key] = match[1] if key == 'text' else match[2]
        pos = match.end()
    if 'text' not in fields:
        raise ValueError('富文本段缺少文字')
    dx_font = re.search(r'(?:^|[\s"])font\s*=\s*(\d+)', body)
    if ((dx_font[1] if dx_font else None) != fields.get('font') or
            not re.search(r'(?:^|\s)text\s*=\s*"', body)):
        raise ValueError('分段属性无法由 DX 无歧义读取')
    return fields


def preview_runs(raw, label, metadata, schemes):
    if metadata.get('stroke') or metadata.get('shadow') or metadata.get('vertical') or label['_spacingX']:
        raise ValueError('DX RichText 不能等价保留基础文字的描边、阴影、竖排或字间距')
    if not RUN.search(raw):
        raise ValueError('未识别的富文本标记')

    def plain(text):
        if re.search(r'<[^>]*>|</?text\b', text):
            raise ValueError('包含不可等价转换的标记')
        return text

    runs, pos = [], 0
    for match in RUN.finditer(raw):
        runs.append((plain(raw[pos:match.start()]), None))
        fields = _fields(match[1])
        text = re.sub(r'\\(?:\r?\n|n)', '\n', fields['text']).replace(r'\"', '"')
        text = re.sub(r'<KEY\s+([^>]+)>', r'[\1]', text)
        style = None
        if 'font' in fields:
            style = schemes.get(fields['font'])
            if not style or style['stroke'] or style['shadow'] or label['_N$file'] != {'__uuid__': style['uuid']}:
                raise ValueError('分段字体未经核验或包含 RichText 无法复现的字形和效果')
        runs.append((plain(text), style))
        pos = match.end()
    runs.append((plain(raw[pos:]), None))

    preview = []
    for text, style in runs:
        run = escape(text, quote=False).replace('\n', '<br/>')
        if style:
            color = ''.join(f'{v:02x}' for v in style['color'])
            run = f"<color=#{color}><size={style['size']}>{run}</size></color>"
        preview.append(run)
    return ''.join(preview), ''.join(text for text, _ in runs)


def _rich_text_width(builder, name, cfg, label, metadata, multiline):
    if source_vertical(builder, cfg, metadata):
        return None, 'DX RichText 的尺寸模式仅适用于横排'
    source_width, source_height = _num(cfg.get('Width')), _num(cfg.get('Height'))
    if not (math.isfinite(source_width) and math.isfinite(source_height)):
        return None, '源文字宽高无效'
    # KItemNullData enables AutoSize until the decoder reads a dimension or AutoSize.
    auto_size = (_literal_text_flag(cfg.get('AutoSize')) if 'AutoSize' in cfg
                 else 'Width' not in cfg and 'Height' not in cfg)
    fixed_box = not auto_size and source_height >= 1 and (not multiline or source_width >= 1)
    auto_tip = source_width > 0 and _literal_text_flag(cfg.get('AutoTip'))
    if fixed_box and (auto_tip or not _literal_text_flag(cfg.get('ShowAll', '1'))):
        return None, '源文字固定框需要裁剪、省略号或 Tips 全显'
    if builder.children.get(name):
        return None, '源文字框承载子节点'
    parent = cfg.get('._Parent')
    scripted_scroll = (builder.visual_assets.get('hdCapabilities', {}).get('interactiveScrollbar') and
                       any(match['handle'] == parent for match in builder.script_scrolls))
    if scripted_scroll or any(spec.get('content') == parent and spec.get('layout', 'none') != 'none'
                              for spec in builder.scroll_specs.values()):
        return None, '父级滚动布局使用原文字框的排版尺寸'
    # RichText owns both dimensions. A width Widget cannot change its maxWidth.
    conflict = text_resize_conflict(builder, name, cfg, label, (0, 1))
    if conflict:
        return None, conflict
    if auto_size or not multiline:
        return 0, None
    if _literal_text_flag(cfg.get('MlAutoAdj')):
        return None, '旧端按内容额外调整换行宽度'
    width = builder.objects[label['node']['__id__']]['_contentSize']['width']
    if not (source_width >= 1 and math.isfinite(width) and width > 0):
        return None, '缺少源端换行所需的有效固定宽度'
    return width, None


def localized_rich_text(builder, name, cfg, label, metadata, raw):
    schemes = builder.visual_assets.get('targetFontSchemes', {}).get('schemes', {})
    preview, plain = preview_runs(raw, label, metadata, schemes)
    multiline = bool(metadata.get('multiLine', _literal_text_flag(cfg.get('MultiLine'))))
    width, reason = _rich_text_width(builder, name, cfg, label, metadata, multiline)
    source = {key: cfg[key] for key in ('Width', 'Height', 'MultiLine', 'AutoSize', 'ShowAll',
                                       'AutoEtc', 'AutoTip', 'MlAutoAdj', 'Vertical', 'HAlign', 'VAlign',
                                       'AnchorDst', 'AnchorArgs', 'StretchAnchorDst', 'StretchAnchorArgs',
                                       'PivotX', 'PivotY', 'PivotScaleX', 'PivotScaleY', 'PivotRotate') if key in cfg}
    binding = {'source': source, 'mapped': reason is None}
    builder.visual_bindings.setdefault(name, {})['richTextSize'] = binding
    if reason:
        binding['reason'] = reason
        builder.report['warnings'].append({'code': 'hd_rich_text_size_static', 'node': name, **binding})
        label.update({'_string': plain, '_N$string': plain})
        if positive_label_size(builder, label):
            label.update({'_N$overflow': CLAMP, '_enableWrapText': multiline})
        return None, reason

    binding.update(mode='RESIZE_HEIGHT' if width > 0 else 'NONE', maxWidth=width)
    return {'__type__': 'cc.RichText', '_name': '', '_objFlags': 0, '_enabled': True, '_id': '',
            'node': label['node'], '_N$string': preview, '_N$horizontalAlign': label['_N$horizontalAlign'],
            '_N$fontSize': label['_fontSize'], '_N$lineHeight': label['_lineHeight'],
            '_N$maxWidth': width, '_N$font': label['_N$file'],
            '_isSystemFontUsed': label['_isSystemFontUsed'], '_N$imageAtlas': None, '_N$handleTouchEvent': False}, None
