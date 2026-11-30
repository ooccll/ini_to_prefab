"""Map KGUI Text layout onto native DX Label features."""
import math
from pathlib import Path
import re

from .core import _int, _literal_text_flag, _num
from .hd_fonts import make_label_extension


def fixed_text_box(cfg):
    dimensions = (_num(cfg.get('Width')), _num(cfg.get('Height')))
    return not _literal_text_flag(cfg.get('AutoSize')) and all(
        math.isfinite(value) and value >= 1 for value in dimensions)


def source_show_all(cfg):
    # KItemText::Init makes explicit Tips take precedence in a fixed box.
    return (_literal_text_flag(cfg.get('ShowAll', '1')) and
            not (_literal_text_flag(cfg.get('AutoTip')) and fixed_text_box(cfg)))


def source_vertical(builder, cfg, metadata):
    scheme = builder.font_schemes.get(_int(cfg.get('FontScheme')), {})
    font = builder.font_defs.get(_int(scheme.get('FontID')), {})
    return bool(metadata.get('vertical') or _literal_text_flag(cfg.get('Vertical')) or
                _literal_text_flag(font.get('Vertical')))


def dx_label_font(builder, label):
    font_uuid = (label.get('_N$file') or {}).get('__uuid__')
    if label.get('_isSystemFontUsed') or not font_uuid:
        return False
    # Creator imports OTF, but the installed game exporter only classifies TTF
    # and BMFont assets as non-system fonts. The store also supports explicit UUIDs.
    return all(Path(font['path']).suffix.lower() in {'.ttf', '.fnt'}
               for font in builder.visual_assets.get('fonts', {}).values()
               if font.get('uuid') == font_uuid and font.get('path'))


def positive_label_size(builder, label):
    size = builder.objects[label['node']['__id__']]['_contentSize']
    return all(math.isfinite(size[key]) and size[key] > 0 for key in ('width', 'height'))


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
        elif (_literal_text_flag(cfg.get('RichText', '1')) and re.search(r'<[^>]+>', label['_string'])):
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
