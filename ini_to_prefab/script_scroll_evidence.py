"""Recognize the legacy vertical Handle/scrollbar callback idiom without running Lua."""

import re
from collections import defaultdict
from pathlib import PureWindowsPath


# Keep quoted literals atomic. Long strings are opaque, including strings containing
# apparent functions or block keywords. Comments never contribute evidence.
_LEX = re.compile(r"""--\[(?P<c>=*)\[.*?(?:\](?P=c)\]|\Z)|--[^\n]*|
    \[(?P<s>=*)\[.*?(?:\](?P=s)\]|\Z)|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|
    [A-Za-z_]\w*|\d+(?:\.\d+)?|==|\S""", re.X | re.S)
_ID = r'[A-Za-z_]\w*'
_OPEN = {'function', 'if', 'do', 'repeat'}


def _tokens(source):
    for m in _LEX.finditer(source):
        word = m[0]
        if word.startswith('--'):
            continue
        if m['s'] is not None:
            yield '"?"'
        elif word.startswith(('"', "'")):
            value = word[1:-1]
            yield '"' + value + '"' if not value or re.fullmatch(_ID, value) else '"?"'
        else:
            yield word


def _functions(path, source):
    """Collect complete, top-level named functions only. Reject duplicate definitions."""
    tokens = list(_tokens(source))
    result = defaultdict(list)
    modules = []
    start = None
    depth = 0
    for i, token in enumerate(tokens):
        if not depth and token == 'module' and tokens[i+1:i+2] == ['(']:
            modules.append(tokens[i+2] if i+2 < len(tokens) else '')
        if depth == 0 and token == 'function' and tokens[i+2:i+3] == ['(']:
            start = i
        if token in _OPEN:
            depth += 1
        elif token in ('end', 'until'):
            depth -= 1
            if depth < 0:
                return '', {}
            if not depth and start is not None:
                name = tokens[start + 1]
                private = start > 0 and tokens[start - 1] == 'local'
                body = '' if private and name.startswith('On') else ' '.join(tokens[start:i+1])
                result[name].append(body)
                start = None
    if depth or (modules and (len(modules) != 1 or not re.fullmatch('"' + _ID + '"', modules[0]))):
        return '', {}
    panel = modules[0][1:-1] if modules else PureWindowsPath(path).stem
    return panel, {name: items[0] for name, items in result.items() if len(items) == 1}


def _pattern(template):
    """A token-for-token source pattern. $variables bind once and must agree thereafter."""
    pieces, names = [], set()
    for token in re.findall(r'[$@#]\w+|""|\w+|==|\S', template):
        if token[0] in '$@#':
            kind, name = token[0], token[1:]
            captures = {'$': _ID, '@': '"' + _ID + '"', '#': r'\d+(?:\.\d+)?'}
            pieces.append(f'(?P={name})' if name in names else f'(?P<{name}>{captures[kind]})')
            names.add(name)
        else:
            pieces.append(re.escape(token))
    return re.compile(' '.join(pieces) + r'(?= |$)')


_WHEEL = _pattern('''function OnItemMouseWheel()
    local $name=this:GetName() local $delta=Station.GetMessageWheelDelta()
    if $name==@handle then this:GetParent():Lookup(@track):ScrollNext($delta) end''')
_POSITION = _pattern('''function OnScrollBarPosChanged()
    local $name=this:GetName() local $pos=this:GetScrollPos() local $up,$down,$items
    if $name==@track then
      $up=this:GetParent():Lookup(@decrement) $down=this:GetParent():Lookup(@increment)
      $items=this:GetParent():Lookup("","")
    end''')
_FEEDBACK = _pattern('''if $pos==0 then $up:Enable(false) else $up:Enable(true) end
    if $pos==this:GetStepCount() then $down:Enable(false) else $down:Enable(true) end''')
_MOVE = _pattern('$items:SetItemStartRelPos(0,-$pos*#step) end')
_RANGE = _pattern('''function $fn($items) $items:FormatAllItemPos()
    local $w,$h=$items:GetSize() local $wa,$ha=$items:GetAllItemSize()
    local $count=($ha-$h)/#step local $name=$items:GetName() local $root=$items:GetParent()
    if $name==@handle then $root:Lookup(@track):SetStepCount($count)''')
_HOLD = _pattern('function OnLButtonHold() local $name=this:GetName()')
_ARROW = _pattern('$name==@button then this:GetParent():Lookup(@track):$method(1)')


def _arrow_commands(function):
    prefix = _HOLD.match(function)
    if not prefix:
        return []
    # Only inspect the initial statements of direct if/elseif arms. A nested
    # condition, another function, or a different name variable cannot bind an arrow.
    tokens = function[prefix.end():].split()
    first_if = tokens.index('if') if 'if' in tokens else len(tokens)
    before = ' '.join(tokens[:first_if])
    if before and not re.fullmatch(r'local ' + _ID + r' = this : GetRoot \( \)', before):
        return []
    depth, result = 0, []
    for i, token in enumerate(tokens):
        if (token == 'if' and depth == 0) or (token == 'elseif' and depth == 1):
            arm = _ARROW.match(' '.join(tokens[i+1:i+24]))
            if arm and arm['name'] == prefix['name']:
                result.append((arm['button'], arm['track'], arm['method']))
        if token in _OPEN:
            depth += 1
        elif token in ('end', 'until'):
            depth -= 1
    return result


def _script_binding(path, functions):
    wheel_fn = functions.get('OnItemMouseWheel', '')
    wheel = _WHEEL.match(wheel_fn)
    if (not wheel or wheel['name'] == wheel['delta']
            or wheel_fn[wheel.end():].strip() not in ('return 1 end', 'end')):
        return None
    position_fn = functions.get('OnScrollBarPosChanged', '')
    position = _POSITION.match(position_fn)
    if not position or position['track'] != wheel['track']:
        return None
    tail = position_fn[position.end():].strip()
    feedback = _FEEDBACK.match(tail)
    if feedback:
        if any(feedback[k] != position[k] for k in ('pos', 'up', 'down')):
            return None
        tail = tail[feedback.end():].strip()
    move = _MOVE.fullmatch(tail)
    if not move or move['pos'] != position['pos'] or move['items'] != position['items']:
        return None
    step = float(move['step'])
    ranges = [m for fn in functions.values() if (m := _RANGE.match(fn))
              and m['handle'] == wheel['handle'] and m['track'] == wheel['track']
              and m['h'] != m['ha'] and float(m['step']) == step]
    arrows = _arrow_commands(functions.get('OnLButtonHold', ''))
    expected = {(position['decrement'], wheel['track'], 'ScrollPrev'),
                (position['increment'], wheel['track'], 'ScrollNext')}
    track_arrows = [a for a in arrows if a[1] == wheel['track']]
    if not (0 < step < float('inf') and len(ranges) == 1 and len(track_arrows) == 2
            and set(track_arrows) == expected):
        return None
    return {'handle': wheel['handle'][1:-1], 'track': wheel['track'][1:-1],
            'decrement': position['decrement'][1:-1], 'increment': position['increment'][1:-1],
            'pixelStep': step, 'evidence': {'file': str(path), 'rangeFunction': ranges[0]['fn']}}


def detect_script_scrolls(sections, lua_sources):
    """Return proven script-driven scroll groups and diagnostics for unresolved candidates."""
    children = defaultdict(list)
    declared = set()
    for name, cfg in sections.items():
        children[cfg.get('._Parent')].append(name)
        if cfg.get('._WndType') == 'WndScroll':
            declared.update(cfg.get(key) for key in ('ScrollHandle', 'ScrollContainer',
                                                     'VerScrollBar', 'HorScrollBar'))

    candidates = []
    for handle, cfg in sections.items():
        if cfg.get('._WndType') != 'Handle' or cfg.get('PixelScroll') != '1' or handle in declared:
            continue
        owner = cfg.get('._Parent')
        if owner not in sections or sections[owner].get('._WndType') == 'WndScroll':
            continue
        siblings = children[owner]
        tracks = [n for n in siblings if sections[n].get('._WndType') == 'WndNewScrollBar'
                  and sections[n].get('Type') == '1']
        if not tracks or declared.intersection(tracks):
            continue
        visited, root = {handle}, owner
        while sections[root].get('._Parent') in sections and root not in visited:
            visited.add(root)
            root = sections[root]['._Parent']
        if root not in visited:
            candidates.append((handle, root, siblings, tracks))
    if not candidates:
        return [], []

    scripts = defaultdict(list)
    for path, source in lua_sources:
        if 'SetItemStartRelPos' in source and 'OnItemMouseWheel' in source:
            panel, functions = _functions(path, source)
            binding = _script_binding(path, functions)
            if binding:
                scripts[(panel, binding['handle'])].append(binding)

    matches, warnings = [], []
    for handle, root, siblings, tracks in candidates:
        direct_handles = [n for n in siblings if sections[n].get('._WndType') in
                          ('Handle', 'TreeLeaf', 'FlexHandle')]
        compatible = [b for b in scripts[(root, handle)] if b['track'] in tracks]
        reason = None
        if len(direct_handles) != 1 or len(tracks) != 1 or len(compatible) != 1:
            reason = 'Cannot establish one clipped Handle, one vertical sibling track and one matching Lua binding'
        else:
            binding = compatible[0]
            buttons = (binding['decrement'], binding['increment'])
            thumbs = [n for n in children[binding['track']] if sections[n].get('._WndType') == 'WndButton']
            if len(set(buttons)) != 2 or not all(n in siblings and sections[n].get('._WndType') == 'WndButton'
                                                 for n in buttons) or len(thumbs) != 1:
                reason = 'Script scrollbar requires two distinct sibling buttons and one direct thumb'
            else:
                thumb = thumbs[0]
                matches.append(dict(binding, thumb=thumb))
                slide = sections[binding['track']].get('SlideBtn')
                if slide and slide != thumb:
                    warnings.append({'code': 'script_scroll_slidebtn_mismatch', 'node': binding['track'],
                                     'reason': f'SlideBtn={slide}; the only direct WndButton is {thumb}'})
        if reason:
            warnings.append({'code': 'script_scroll_unconfirmed', 'node': handle, 'reason': reason,
                             'candidateHandles': direct_handles, 'candidateTracks': tracks})
    return matches, warnings
