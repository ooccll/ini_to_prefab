"""Keep a Button's render layer coupled to its authored size constraints."""

import math

from .hd_size_widget_graph import HEIGHT, WIDTH, WIDGET_ALIGN_ALWAYS, _layouts
from .hd_widget_graph import _parent, _source_components, _stretch_mask, ensure_widget
from .node_identity import source_node_ids


def has_custom_button_image(cfg):
    from .core import _num

    # KWndButton only updates its image dimensions when the INI did not set
    # custom image dimensions or a positive image offset.
    return any(_num(cfg.get(key)) > 0 for key in ('ImageWidth', 'ImageHeight', 'ImageRelX', 'ImageRelY'))


def bind_button_image_sizes(objects, builder):
    components = _source_components(objects)
    layouts = _layouts(components)
    capabilities = builder.visual_assets.get('hdCapabilities', {})
    size_anchor = capabilities.get('widgetSizeAnchor', False)
    scroll_thumbs = {row['nativeScrollbar']['thumb'] for row in builder.visual_bindings.values()
                    if row.get('nativeScrollbar', {}).get('thumb')}

    for name, host_id in source_node_ids(objects).items():
        cfg = builder.sections[name]
        if cfg.get('._WndType') != 'WndButton' or name in scroll_thumbs or has_custom_button_image(cfg):
            continue
        hit = builder.visual_bindings.get(name, {}).get('handleHitArea', {})
        if hit.get('mapped') and hit['buttonRect'] != hit['hitRect']:
            continue
        control = components[host_id].get('cc.Button', {})
        target = (control.get('_N$target') or {}).get('__id__')
        if target is None or _parent(objects, target) != host_id:
            continue
        if 'cc.Sprite' not in components[target] or 'cc.Widget' in components[target]:
            continue
        axes = 0
        widget = components[host_id].get('cc.Widget')
        if widget and widget.get('_enabled', True):
            axes = _stretch_mask(widget.get('_alignFlags', 0)) << 2
            if widget.get('sizeAnchorTarget') or widget.get('_N$sizeAnchorTargetType') == 1:
                axes |= (WIDTH if widget.get('sizeAnchorWidth') else 0)
                axes |= (HEIGHT if widget.get('sizeAnchorHeight') else 0)
        parent_layout = layouts.get(_parent(objects, host_id))
        if parent_layout:
            axes |= parent_layout.child_write & (WIDTH | HEIGHT)
        if not axes:
            continue

        host, image = objects[host_id], objects[target]
        if not _fills_host(image, host):
            continue
        visual_widget = ensure_widget(objects, target, None)
        visual_widget.update(_enabled=True, alignMode=WIDGET_ALIGN_ALWAYS, _target={'__id__': host_id})
        if size_anchor:
            visual_widget.update(
                _alignFlags=(8 if axes & WIDTH else 0) | (4 if axes & HEIGHT else 0),
                sizeAnchorTarget={'__id__': host_id},
                sizeAnchorWidth=bool(axes & WIDTH), sizeAnchorHeight=bool(axes & HEIGHT),
                sizeAnchorWidthOffset=0, sizeAnchorHeightOffset=0)
        else:
            visual_widget['_alignFlags'] = (40 if axes & WIDTH else 0) | (5 if axes & HEIGHT else 0)


def _fills_host(image, host):
    # Preserve distinct paint bounds and separately rotated or scaled artwork.
    trs = image['_trs']['array']
    if trs[2:7] != [0, 0, 0, 0, 1] or trs[9] != 1 or image.get('_skewX') or image.get('_skewY'):
        return False
    for i, (axis, dim) in enumerate((('x', 'width'), ('y', 'height'))):
        if abs(trs[7 + i]) != 1:
            return False
        size = host['_contentSize'][dim]
        if size != image['_contentSize'][dim]:
            return False
        image_anchor = image['_anchorPoint'][axis]
        if trs[7 + i] < 0:
            image_anchor = 1 - image_anchor
        offset = (image_anchor - host['_anchorPoint'][axis]) * size
        if not math.isclose(trs[i], offset, abs_tol=1e-6):
            return False
    return True
