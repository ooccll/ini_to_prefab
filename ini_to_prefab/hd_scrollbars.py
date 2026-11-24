"""Bind authored legacy scrollbars to the installed HD ScrollView extension."""

from collections import Counter

from .core import _bool
from .hd_scroll_motion import scrollbar_motion


AXES = (
    ('VerScrollBar', 'vertical', 'ScrollButtonUp', 'ScrollButtonDown'),
    ('HorScrollBar', 'horizontal', 'ScrollButtonLeft', 'ScrollButtonRight'),
)
ARROW_FIELDS = ('decrementButton', 'incrementButton')
PROJECTING_TYPES = {'cc.ScrollView', 'cc.PageView', 'cc.EditBox', 'cc.MotionStreak',
                    'cc.TiledMap', 'dragonBones.ArmatureDisplay'}


def _component_ids(builder, node_id, kind):
    return [ref['__id__'] for ref in builder.objects[node_id]['_components']
            if builder.objects[ref['__id__']]['__type__'] == kind]


def _parent(builder, node_id):
    return (builder.objects[node_id]['_parent'] or {}).get('__id__')


def _children(builder, node_id):
    return [ref['__id__'] for ref in builder.objects[node_id]['_children']]


def _projecting(builder, node_id):
    return any(builder.objects[ref['__id__']]['__type__'] in PROJECTING_TYPES
               for ref in builder.objects[node_id]['_components'])


def _protect_path(builder, node_id):
    name = builder.objects[node_id]['_name']
    parent = _parent(builder, node_id)
    if parent is None or not name or name in ('.', '..') or '/' in name or '\\' in name:
        raise ValueError('Control has no valid HD export path')
    if sum(builder.objects[child]['_name'] == name for child in _children(builder, parent)) != 1:
        raise ValueError('Control export path contains duplicate sibling names')
    return parent


def _control_path(builder, control, track):
    path = []
    node = control
    while node != track:
        if node is None or _projecting(builder, node):
            raise ValueError('Control is outside the track or crosses a projected subtree')
        path.append(builder.objects[node]['_name'])
        node = _protect_path(builder, node)
    return '/'.join(reversed(path))


def _within(builder, node, ancestor):
    while node is not None and node != ancestor:
        node = _parent(builder, node)
    return node == ancestor


def _source_arrow(builder, owner, raw):
    # KWndStation::SearchWindow recursively looks up window names ignoring case.
    if not raw:
        raise ValueError('Source KWndScroll needs both direction buttons')
    matches = [name for name in builder._subtree_names(owner)
               if name.casefold() == raw.casefold()
               and builder.sections[name].get('._WndType', '').startswith('Wnd')]
    if len(matches) != 1 or builder.sections[matches[0]].get('._WndType') != 'WndButton':
        raise ValueError(f'Source direction button is missing, ambiguous or not a WndButton: {raw}')
    return matches[0]


def _button_component(builder, name):
    node = builder.node_ids[name]
    buttons = _component_ids(builder, node, 'cc.Button')
    if len(buttons) != 1 or builder.objects[buttons[0]].get('_enabled') is False:
        raise ValueError(f'Source control does not export one enabled cc.Button: {name}')
    return buttons[0]


def _source_thumb(builder, track, cfg):
    # LinkScroll binds a directly parented WndButton, with the last match
    # replacing earlier ones. Require a unique button rather than infer order
    # across authored controls. A contradictory SlideBtn needs source review.
    children = [name for name in builder.children.get(track, ())
                if builder.sections[name].get('._WndType') == 'WndButton']
    if len(children) != 1 or (cfg.get('SlideBtn') and cfg['SlideBtn'] != children[0]):
        raise ValueError('Track must have one unambiguous direct WndButton thumb')
    return children[0]


def _candidate(builder, owner, track, axis, arrow_keys):
    owner_cfg = builder.sections[owner]
    if owner_cfg.get('._WndType') != 'WndScroll':
        raise ValueError('Declared track owner is not a source WndScroll')
    oid = builder.node_ids[owner]
    scroll_ids = _component_ids(builder, oid, 'cc.ScrollView')
    if len(scroll_ids) != 1:
        raise ValueError('Track owner requires one cc.ScrollView')
    sid = scroll_ids[0]
    scroll = builder.objects[sid]
    source_content = [key for key in ('ScrollHandle', 'ScrollContainer') if owner_cfg.get(key)]
    content_id = (scroll.get('_N$content') or {}).get('__id__')
    if content_id is None or len(source_content) != 1 or _parent(builder, content_id) != oid:
        raise ValueError('ScrollView requires one explicitly bound direct content node')
    content_name = owner_cfg[source_content[0]]
    allowed_content = ({'Handle', 'FlexHandle', 'TreeLeaf'} if source_content[0] == 'ScrollHandle'
                       else {'WndContainer', 'WndList', 'WndTreeList', 'WndFlexContainer'})
    if (builder.node_ids.get(content_name) != content_id or
            builder.sections[content_name].get('._WndType') not in allowed_content):
        raise ValueError('Declared scroll content does not have its source handle or container type')
    cfg = builder.sections.get(track, {})
    bid = builder.node_ids.get(track)
    if (cfg.get('._WndType') != 'WndNewScrollBar' or bid is None or bid == content_id or
            _parent(builder, bid) != oid or _projecting(builder, bid)):
        raise ValueError('Track must be an exportable direct WndNewScrollBar sibling of the content')
    if bool(int(cfg.get('Type') or '0')) != (axis == 'vertical'):
        raise ValueError('Source scrollbar axis differs from the declared ScrollView axis')
    _protect_path(builder, bid)
    for sibling in builder.children[owner]:
        other = builder.sections[sibling]
        if (sibling != track and other.get('._WndType') == 'WndNewScrollBar' and
                bool(int(other.get('Type') or '0')) == (axis == 'vertical')):
            raise ValueError('Multiple direct source tracks compete for the same axis')
    thumb = _source_thumb(builder, track, cfg)
    tid = builder.node_ids[thumb]
    hid = _button_component(builder, thumb)
    handle_path = _control_path(builder, tid, bid)
    attrs, limitations = scrollbar_motion(builder, owner, track, thumb, vertical=axis == 'vertical',
                                         owner_id=oid, bar_id=bid, thumb_id=tid, content_id=content_id)
    arrows = [_source_arrow(builder, owner, owner_cfg.get(key, '')) for key in arrow_keys]
    if arrows[0] == arrows[1] or thumb in arrows:
        raise ValueError('The thumb and two source direction buttons need distinct controls')
    area = 'height' if axis == 'vertical' else 'width'
    no_overflow = builder.objects[content_id]['_contentSize'][area] <= builder.objects[oid]['_contentSize'][area]
    return {'scroll': owner, 'track': track, 'axis': axis, 'arrowKeys': arrow_keys,
            'trackId': bid, 'scrollId': sid, 'thumb': thumb,
            'handle': hid, 'handlePath': handle_path, 'arrows': arrows,
            'engine': attrs, 'limitations': list(limitations), 'noOverflow': no_overflow}


def _activate_when_content_grows(builder, candidate, arrows):
    # KGUI hides the whole bar when content fits. An active authored bar lets
    # the native scrollbar manage overflow visibility and reappear on growth.
    if not candidate['noOverflow']:
        return
    names = [candidate['track'], *arrows]
    if _bool(builder.sections[candidate['track']].get('AutoHideSlideButton')):
        names.append(candidate['thumb'])
    for name in names:
        visibility = (builder.layout_facts or {}).get('nodes', {}).get(name, {}).get('visibility', {})
        if visibility.get('blockingAncestor') == name:
            builder.objects[builder.node_ids[name]]['_active'] = True


def _bind(builder, candidate, arrow_uses):
    track, owner = candidate['track'], candidate['scroll']
    bid, sid = candidate['trackId'], candidate['scrollId']
    limitations = candidate['limitations']
    axis = candidate['axis']
    references = {'handleButton': candidate['handlePath']}
    bound_arrows = []
    component = {'__type__': 'cc.Scrollbar', '_name': '', '_objFlags': 0,
                 '_enabled': True, '_id': '', 'node': {'__id__': bid},
                 '_N$direction': int(axis == 'vertical'), '_scrollView': {'__id__': sid},
                 'handleButton': {'__id__': candidate['handle']}, **candidate['engine']}
    for key, field, arrow in zip(candidate['arrowKeys'], ARROW_FIELDS, candidate['arrows']):
        try:
            if arrow_uses[arrow] > 1:
                raise ValueError('Direction control is shared by multiple scrollbar slots')
            if _bool(builder.sections[arrow].get('LockShowAndHide')):
                raise ValueError('Source direction button explicitly locks visibility')
            if _bool(builder.sections[arrow].get('ButtonDisable')) or _bool(builder.sections[arrow].get('Disable')):
                raise ValueError('HD arrow listeners do not check the authored button disabled state')
            arrow_id = _button_component(builder, arrow)
            if not _within(builder, builder.node_ids[arrow], bid):
                raise ValueError('Control is outside the authored track; HD projects only the content and tracks')
            path = _control_path(builder, builder.node_ids[arrow], bid)
        except ValueError as exc:
            limitations.append(f'{key}={arrow}: {exc}')
        else:
            component[field] = {'__id__': arrow_id}
            references[field] = path
            bound_arrows.append(arrow)
    _activate_when_content_grows(builder, candidate, bound_arrows)
    cid = builder.add(component)
    builder.objects[bid]['_components'].append({'__id__': cid})
    scroll = builder.objects[sid]
    scroll['_N$' + axis + 'ScrollBar'] = {'__id__': cid}
    scroll['showScrollBar'] = True
    scroll[axis] = True
    other = next(entry for entry in AXES if entry[1] != axis)
    if not builder.sections[owner].get(other[0]):
        scroll[other[1]] = False
    binding = {'scroll': owner, 'direction': axis, 'thumb': candidate['thumb'],
               'interactionMapped': True, 'references': references,
               'sourceArrows': dict(zip(candidate['arrowKeys'], candidate['arrows'])),
               **candidate['engine'], 'limitations': limitations}
    builder.visual_bindings.setdefault(track, {})['nativeScrollbar'] = binding
    if limitations:
        builder.report['warnings'].append({'code': 'native_scrollbar_partial', 'node': track,
                                          'scroll': owner, 'limitations': limitations})


def bind_hd_scrollbars(builder):
    declarations = [(owner, cfg[field], axis, (decrement, increment))
                    for owner, cfg in builder.sections.items()
                    for field, axis, decrement, increment in AXES if cfg.get(field)]
    track_uses = Counter(track for _, track, _, _ in declarations)
    candidates = []
    arrow_uses = Counter()
    for owner, track, axis, keys in declarations:
        try:
            if track_uses[track] != 1:
                raise ValueError('Source track is declared by multiple owners or axes')
            candidate = _candidate(builder, owner, track, axis, keys)
        except ValueError as exc:
            builder.report['warnings'].append({'code': 'native_scrollbar_unmapped', 'node': track,
                                              'scroll': owner, 'direction': axis, 'reason': str(exc)})
        else:
            candidates.append(candidate)
            arrow_uses.update(candidate['arrows'])
    for candidate in candidates:
        _bind(builder, candidate, arrow_uses)
