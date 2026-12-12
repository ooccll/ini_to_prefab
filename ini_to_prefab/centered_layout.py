"""Prove a native column + centered single-row mapping without reparenting."""
from __future__ import annotations

import math

from .core import _bool, _int, _num
from .hd_label_layout import source_show_all, source_vertical


def centered_layouts(builder):
    sections, children = builder.sections, builder.children
    dx_overflow = builder.visual_assets.get('hdCapabilities', {}).get('labelOverflow')
    facts = (builder.layout_facts or {}).get('nodes', {})
    result = {}
    explicit = {spec.get('content') for spec in builder.scroll_specs.values()}
    explicit.update(cfg.get(key) for cfg in sections.values()
                    if cfg.get('._WndType') == 'WndScroll' for key in ('ScrollHandle', 'ScrollContainer'))

    def rect(name):
        fact = facts.get(name, {})
        r = fact.get('rect')
        if fact.get('status') != 'final' or not r or not all(
                math.isfinite(r.get(k, float('nan'))) for k in ('x', 'y', 'w', 'h')):
            raise ValueError('Final source rectangles are required')
        if r['w'] < 0 or r['h'] <= 0:
            raise ValueError('Positive row heights and nonnegative widths are required')
        parent = sections[name].get('._Parent')
        if parent in sections and fact.get('parentRect') != facts.get(parent, {}).get('rect'):
            raise ValueError('Source and parent rectangles must describe the same state')
        return r

    def plain(name):
        cfg = sections[name]
        for key, default in (('PivotX', .5), ('PivotY', .5), ('PivotScaleX', 1),
                             ('PivotScaleY', 1), ('PivotRotate', 0)):
            if not math.isclose(_num(cfg.get(key), default), default, abs_tol=1e-6):
                raise ValueError('Pivot/transform conflicts with native centered flow')
        if _bool(cfg.get('LockShowAndHide')):
            raise ValueError('Hidden item space cannot be proven equivalent')

    def close(a, b):
        return math.isclose(a, b, abs_tol=1e-5, rel_tol=0)

    def column(parent):
        cfg = sections.get(parent, {})
        if (cfg.get('._WndType') != 'Handle' or _int(cfg.get('HandleType')) not in {1, 2, 3, 4}
                or builder._layout_resize(cfg) != 0 or parent in explicit or parent in builder.layout_arrangements):
            raise ValueError('A fixed-size source flow parent without scroll overrides is required')
        if any(_num(cfg.get(k)) for k in ('HAlign', 'RowReverse', 'ContentVAlign', 'MinRowHeight', 'MaxRowHeight')):
            raise ValueError('Parent alignment or row-height rules are not representable by a column')
        current = parent
        while current in sections:
            plain(current)
            current = sections[current].get('._Parent')
        pr = rect(parent)
        top = _num(cfg.get('PaddingTop'))
        spacing = _num(cfg.get('RowSpacing'))
        if top < 0 or spacing < 0:
            raise ValueError('Negative column padding/spacing is unsupported')
        y = pr['y'] + top
        for child in children.get(parent, []):
            plain(child)
            cr = rect(child)
            if not close(cr['y'], y) or cr['h'] + top + _num(cfg.get('PaddingBottom')) > pr['h']:
                raise ValueError('Parent children are not a native single column in source order')
            y += cr['h'] + spacing
        return {'kind': 'column', 'paddingTop': top, 'spacingY': spacing}

    for name, cfg in sections.items():
        if (cfg.get('._WndType') != 'Handle' or _int(cfg.get('HandleType')) not in {1, 2, 3, 4}
                or _int(cfg.get('HAlign')) != 1 or builder._layout_resize(cfg) != 0
                or builder.layout_arrangements.get(name)
                or (name in builder.layout_arrangements and builder.visual_assets.get('hdCapabilities', {}).get('layoutWrap'))
                or not any(builder.source_active(child) for child in children.get(name, ()))):
            continue
        try:
            if _int(cfg.get('HandleType')) != 3 or name in explicit:
                raise ValueError('Only type-3 single-row text handles without scroll overrides are supported')
            if any(_num(cfg.get(k)) for k in ('RowReverse', 'MinRowHeight', 'MaxRowHeight',
                                             'PaddingLeft', 'PaddingRight', 'SpacingX')):
                raise ValueError('Nontrivial row direction, padding, or height rules are unsupported')
            parent = cfg.get('._Parent')
            col = column(parent)
            r = rect(name)
            items = children.get(name, [])
            rs = []
            for child in items:
                plain(child)
                ccfg = sections[child]
                show_all = source_show_all(ccfg) if dx_overflow else _bool(ccfg.get('ShowAll'), True)
                if (ccfg.get('._WndType') != 'Text' or children.get(child)
                        or not show_all or _bool(ccfg.get('MultiLine'))):
                    raise ValueError('The row must consist of independent, auto-measured single-line Labels')
                text = (builder.visual_facts or {}).get('nodes', {}).get(child, {}).get('text', {})
                resolved = text.get('resolved', ccfg.get('$Text', ''))
                if any(m in resolved for m in ('\n', '\r', r'\n', r'\r')) or source_vertical(builder, ccfg, text):
                    raise ValueError('Multiline or vertical text cannot use a single-row Layout')
                rs.append(rect(child))
            width = sum(cr['w'] for cr in rs)
            x = r['x'] + (r['w'] - width) / 2
            center_y = rs[0]['y'] + rs[0]['h'] / 2
            for cr in rs:
                if (not close(cr['x'], x) or not close(cr['y'] + cr['h'] / 2, center_y)
                        or cr['y'] < r['y'] or cr['y'] + cr['h'] > r['y'] + r['h']):
                    raise ValueError('Text rectangles do not form a contiguous centered single row')
                x += cr['w']
            result[parent] = col
            result[name] = {'kind': 'row', 'width': width}
            builder.report['warnings'].append({
                'code': 'handle_dynamic_centering', 'node': name, 'parent': parent,
                'sourceWidth': r['w'], 'initialContentWidth': width, 'sourceHeight': r['h'],
                'dynamicLayoutImplemented': True, 'wrappingImplemented': False, 'emptyTextRequiresHide': True,
                'reason': 'Native horizontal auto-width row in a vertical parent; center, height and paths retained. '
                          'Overflow stays on one line; set the text node inactive for empty strings and reactivate on restore. '
                          'Hidden-space and future parent column wrapping are not emulated'})
        except ValueError as exc:
            result[name] = {'kind': 'static'}
            builder.report['warnings'].append({'code': 'handle_centering_static', 'node': name,
                'sourceAlignment': {k: cfg[k] for k in ('HandleType', 'HAlign', 'VAlign') if k in cfg},
                'dynamicLayoutImplemented': False, 'reason': str(exc)})
    return result
