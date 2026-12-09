"""Recognize a scripted Handle height update followed by a Flex refresh."""

import re
from collections import Counter, defaultdict

from .script_scroll_evidence import _ID, _OPEN, _functions


def height_candidates(sections):
    exports = Counter(cfg['ExportToLua'] for cfg in sections.values() if cfg.get('ExportToLua'))
    for handle, cfg in sections.items():
        if cfg.get('._WndType') != 'Handle' or cfg.get('HandleType') != '3':
            continue
        owner = sections.get(cfg.get('._Parent'), {})
        container = owner.get('._Parent')
        flex = sections.get(container, {})
        if (owner.get('._WndType') != 'WndWindow' or flex.get('._WndType') != 'WndFlexContainer'
                or flex.get('AutoLength') != '1' or flex.get('FlexDirection', '2') != '2'):
            continue
        handle_export, container_export = cfg.get('ExportToLua'), flex.get('ExportToLua')
        if exports[handle_export] == exports[container_export] == 1:
            yield handle, container, handle_export, container_export


def _outer_bindings(tokens):
    """Record only locals in the function scope, outside callbacks and branches."""
    bindings = defaultdict(list)
    depth = 0
    for index, token in enumerate(tokens):
        if token in _OPEN:
            depth += 1
        elif token in ('end', 'until'):
            depth -= 1
        if depth != 1 or token != 'local' or index + 6 >= len(tokens):
            continue
        name, assignment, frame, dot, field, following = tokens[index + 1:index + 7]
        if (assignment == '=' and dot == '.' and all(re.fullmatch(_ID, p) for p in (name, frame, field))
                and re.fullmatch(_ID, following) and following not in {'and', 'or'}):
            bindings[field].append((index + 1, name, frame))
    return bindings


def _alias_receivers_only(tokens, name, declaration, stop):
    # A receiver can call methods, but reassignment, shadowing, aliasing, or
    # passing it elsewhere before the refresh leaves the receiver uncertain.
    return all(tokens[i + 1] == ':' and tokens[i - 1] != 'function'
               for i in range(declaration + 1, stop)
               if tokens[i] == name and tokens[i - 1] not in {'.', ':'})


def _resize_chain(tokens, bindings, handle_export, container_export):
    handles, containers = bindings.get(handle_export, ()), bindings.get(container_export, ())
    if len(handles) != 1 or len(containers) != 1:
        return False
    (handle_index, handle, frame), = handles
    (container_index, container, other_frame), = containers
    if frame != other_frame or len({handle, container, frame}) != 3:
        return False
    first, last = sorted((handle_index, container_index))
    if any(tokens[i + 1] != '.' or tokens[i + 3] == '='
           for i in range(first, last) if tokens[i] == frame):
        return False

    sequence = [handle, ':', 'SetHeightByAllItemHeight', '(', ')',
                handle, ':', 'RefeshAnchorPosSize', '(', ')',
                container, ':', 'FormatAllContentPos', '(', ')']
    depth = 0
    matches = 0
    for i, token in enumerate(tokens):
        if token in _OPEN:
            depth += 1
        elif token in ('end', 'until'):
            depth -= 1
        if (depth == 1 and i > last and tokens[i - 1] not in {'.', ':'}
                and tokens[i:i + len(sequence)] == sequence
                and _alias_receivers_only(tokens, handle, handle_index, i)
                and _alias_receivers_only(tokens, container, container_index, i)):
            matches += 1
    return matches == 1


def detect_script_handle_heights(sections, lua_sources):
    candidates = tuple(height_candidates(sections))
    if not candidates:
        return {}
    matches = defaultdict(list)
    for path, source in lua_sources:
        if 'SetHeightByAllItemHeight' not in source:
            continue
        _, functions = _functions(path, source)
        for name, body in functions.items():
            tokens = [token for token in body.split() if token != ';']
            bindings = _outer_bindings(tokens)
            for handle, container, handle_export, container_export in candidates:
                if _resize_chain(tokens, bindings, handle_export, container_export):
                    matches[handle].append({'container': container, 'file': str(path), 'function': name})
    return {handle: evidence[0] for handle, evidence in matches.items() if len(evidence) == 1}
