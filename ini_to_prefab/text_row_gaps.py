"""Compare the text footprint with the next row in the same layout."""
from collections import defaultdict
from urllib.parse import unquote


def _source_rect(key, facts):
    if key.startswith('n/source/'):
        fact = facts.get(unquote(key[len('n/source/'):]), {})
        if fact.get('snapshot') == 0 and fact.get('status') in {'final', 'parent-not-final'}:
            return fact.get('rect')


def _preview_rect(node):
    box = node.get('world', {}).get('selfBoundingBox')
    if box:
        return dict(x=box['x'], y=-box['y']-box['height'], w=box['width'], h=box['height'])


def _measure(container, text, following):
    if not all((container, text, following)) or min(container['w'], text['w'], following['w']) <= 0:
        return None
    if (following['y'] <= container['y'] or following['x'] >= text['x'] + text['w']
            or text['x'] >= following['x'] + following['w']):
        return None  # Adjacent columns are not consecutive text rows.
    bottom = text['y'] + text['h']
    container_bottom = container['y'] + container['h']
    return {'containerHeight': container['h'], 'textHeight': text['h'],
            'bottomOverflow': max(0, bottom - container_bottom),
            'containerGap': following['y'] - container_bottom, 'textGap': following['y'] - bottom}


def measure_text_row_gaps(graph, preview_nodes, source_facts, *, unverified_layouts=()):
    nodes = {node['key']: node for node in graph['nodes']}
    layouts, resized, labels = {}, set(), []
    for component in graph['components']:
        key, attrs = component['node'], component['attrs']
        if not attrs.get('_enabled', True):
            continue
        if component['type'] == 'cc.Layout':
            layouts[key] = attrs
            if attrs.get('_resize') == 1:
                resized.add(key)
        elif component['type'] == 'cc.Widget' and (
                attrs.get('sizeAnchorHeight') or attrs.get('_alignFlags', 0) & 5 == 5):
            resized.add(key)
        elif component['type'] == 'cc.Label' and attrs.get('_N$overflow') == 3:
            labels.append(key)

    siblings = defaultdict(list)
    unverified = set(unverified_layouts)
    for key, node in nodes.items():
        if node['parent'] in unverified:
            unverified.add(key)
        if preview_nodes.get(key, {}).get('activeInHierarchy'):
            siblings[node['parent']].append(key)

    result = []
    for label in labels:
        container = nodes[label]['parent']
        if not container or container in resized or label not in siblings[container]:
            continue
        group = nodes[container]['parent']
        flow = layouts.get(group, {})
        if (flow.get('_N$layoutType') not in (2, 3) or flow.get('_resize') == 2
                or flow.get('_N$startAxis', 0) != 0 or container not in siblings[group]):
            continue
        for following in siblings[group][siblings[group].index(container)+1:]:
            keys = (container, label, following)
            source = _measure(*(_source_rect(key, source_facts) for key in keys))
            target = None if any(key in unverified for key in keys) else _measure(
                *(_preview_rect(preview_nodes[key]) for key in keys))
            if source or target:
                origin = 'unknown'
                if source and target:
                    origin = {(True, True): 'both', (True, False): 'sourceOnly',
                              (False, True): 'afterRefreshOnly', (False, False): 'neither'}[
                                  source['textGap'] < 0, target['textGap'] < 0]
                result.append({'container': nodes[container]['name'], 'text': nodes[label]['name'],
                               'nextRow': nodes[following]['name'], 'textKey': label,
                               'source': source, 'afterRefresh': target, 'negativeGapOrigin': origin})
                break
    return result
