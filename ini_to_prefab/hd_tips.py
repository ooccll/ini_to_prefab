"""Map the initial KGUI hover tip, retaining state and presentation differences."""
import re
from pathlib import Path

from .hd_localization import TIP_KEYS, REPLACEMENTS, localization_request


def _source_text(value):
    # KGUI StripSlashes only consumes these four escapes.
    return re.sub(r'\\([nt\\"])', lambda m: REPLACEMENTS[m[1]], value)


def _tip_text(builder, cfg, field, binding):
    from .core import _literal_text_flag
    key = cfg[field]
    if _literal_text_flag(cfg.get('OrgTip')):
        return _source_text(key), {}
    catalog = builder.visual_assets.get('localization', {})
    request = localization_request(builder.sections[builder.root_name], cfg, Path(catalog.get('clientRoot', '.')), field)
    table = catalog.get('tables', {}).get(request.get('tablePath'), {})
    entry = table.get('entries', {}).get(key, {})
    binding.setdefault('references', {})[field] = request
    if 'value' in entry:
        return entry['value'], {'buttonTipsTable': table['tablePath'], 'buttonTipsKey': key}
    binding['differences'][field] = request.get('reason') or entry.get('reason') or table.get('reason') or '词条未核验'
    if 'sourceValue' in entry:
        return _source_text(entry['sourceValue']), {}
    return None, {}


def bind_hover_tips(builder, name, cfg, control):
    from .core import _literal_text_flag

    keys = TIP_KEYS[:2] if control['__type__'] == 'cc.Button' else TIP_KEYS
    tips = {k: cfg[k] for k in keys if cfg.get(k) and cfg[k].casefold() != 'tip'}
    if not tips:
        return
    fields = (*keys, 'OrgTip', 'TipTableType', 'ShowTipType', 'TipRichText', 'TipBgPath', 'TipBgFrame', 'TipBgAlpha')
    differences = {}
    binding = {'source': {k: cfg[k] for k in fields if k in cfg}, 'mapped': False, 'differences': differences}
    builder.visual_bindings.setdefault(name, {})['hoverTips'] = binding
    # KGUI falls through in disabled -> checked -> ordinary order.
    candidates = []
    if not control['_N$interactable']:
        candidates.append('$TipDisable')
    if control.get('_N$isChecked'):
        candidates.append('$TipChecked')
    for field in keys[1:]:
        if field in tips and tips[field] != tips.get('$Tip'):
            differences[field] = 'DX 仅支持一份提示，状态变化时文案不会切换'
    for field in ('TipRichText', 'TipBgPath', 'TipBgFrame', 'TipBgAlpha'):
        if cfg.get(field) and (field == 'TipBgPath' or _literal_text_flag(cfg[field])):
            differences[field] = 'DX 提示不能复现此样式'
    try:
        caps = builder.visual_assets.get('hdCapabilities', {})
        capability = 'buttonHoverTips' if control['__type__'] == 'cc.Button' else 'toggleHoverTips'
        if not caps.get(capability, caps.get('hoverTips')):
            raise ValueError('目标工程缺少可导出的悬停提示')
        position = int(cfg.get('ShowTipType', '0'))
        if position not in (0, 1, 2):
            raise ValueError('未知的 ShowTipType')
        for selected in (*candidates, '$Tip'):
            if selected not in tips:
                continue
            value, attrs = _tip_text(builder, cfg, selected, binding)
            if value is None:
                continue
            if not value.strip() and not attrs:
                raise ValueError('DX 将空白提示视为未配置')
            control.update(buttonTipsEnabled=True, buttonTipsPosition=position + 1, buttonTipsText=value, **attrs)
            binding.update(mapped=True, selectedField=selected, text=value, position=position + 1)
            break
        else:
            raise ValueError('源控件初始状态没有可用提示')
    except ValueError as exc:
        binding['reason'] = str(exc)
    if differences or not binding['mapped']:
        builder.report['warnings'].append({'code': 'hd_hover_tips_partial', 'node': name, **binding})
