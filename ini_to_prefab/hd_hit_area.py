"""Convert the KAreaTester bit grid into a verified DX button outline."""
import json
import math
import struct
from pathlib import Path

from .visual import source_asset


def _turn(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _intersect(a, b, c, d):
    return (all(max(min(a[i], b[i]), min(c[i], d[i])) <= min(max(a[i], b[i]), max(c[i], d[i])) for i in (0, 1))
            and _turn(a, b, c) * _turn(a, b, d) <= 0 and _turn(c, d, a) * _turn(c, d, b) <= 0)


def _spans(bits):
    while bits:
        start = (bits & -bits).bit_length() - 1
        filled = bits >> start
        length = (filled ^ (filled + 1)).bit_length() - 1
        yield start, start + length
        bits ^= ((1 << length) - 1) << start


def _contour(rows):
    edges = {}

    def add(a, b):
        if a in edges:
            raise ValueError('命中轮廓存在点接触')
        edges[a] = b
        if len(edges) > 100000:
            raise ValueError('命中轮廓过于复杂')

    for y, row in enumerate(rows):
        above = rows[y - 1] if y else 0
        below = rows[y + 1] if y + 1 < len(rows) else 0
        for x, end in _spans(row & ~above):
            add((x, y), (end, y))
        for x, end in _spans(row & ~below):
            add((end, y + 1), (x, y + 1))
        for x, end in _spans(row):
            add((x, y + 1), (x, y))
            add((end, y), (end, y + 1))
    if not edges:
        raise ValueError('位图没有命中像素')
    start = point = next(iter(edges))
    loop = []
    while True:
        loop.append(point)
        point = edges.pop(point)
        if point == start:
            break
    if edges:
        raise ValueError('位图包含孔或多个独立区域')
    return [p for i, p in enumerate(loop) if _turn(loop[i - 1], p, loop[(i + 1) % len(loop)])]


def _simplify(points):
    # Remove the least-area corner first, then validate topology and pixel hits
    # on the stored grid. Complex masks that fail either check stay rectangular.
    if len(points) > 2048:
        raise ValueError('轮廓顶点过多，无法可靠精简')
    while len(points) > 50:
        n = len(points)
        index = min(range(n), key=lambda i: abs(_turn(points[i - 1], points[i], points[(i + 1) % n])))
        points.pop(index)


def _verify(points, rows, width, height):
    n = len(points)
    if n < 3 or len(set(points)) != n:
        raise ValueError('量化后存在重合顶点或过窄区域')
    edges = list(zip(points, points[1:] + points[:1]))
    for i, (a, b) in enumerate(edges):
        c = points[(i + 2) % n]
        if not _turn(a, b, c) and sum((b[k] - a[k]) * (c[k] - b[k]) for k in (0, 1)) < 0:
            raise ValueError('量化后轮廓折返')
        for j in range(i + 2, n):
            if (i, j) != (0, n - 1) and _intersect(a, b, *edges[j]):
                raise ValueError('量化后轮廓自交')
    for y, original in enumerate(rows):
        center = 100 * (y + .5) / height
        cuts = sorted((a[0] + (center - a[1]) * (b[0] - a[0]) / (b[1] - a[1])) * width / 100
                      for a, b in edges if (a[1] > center) != (b[1] > center))
        raster = 0
        for left, right in zip(cuts[::2], cuts[1::2]):
            start, end = math.ceil(left - .5), math.ceil(right - .5)
            raster |= ((1 << (end - start)) - 1) << start
        if raster != original:
            raise ValueError('精简或量化改变了源像素中心的命中结果')


def polygon_from_mask(data):
    if len(data) < 8:
        raise ValueError('位图文件头不完整')
    width, height = struct.unpack_from('<II', data)
    if not 0 < width * height <= 8_388_608 or max(width, height) > 32768:
        raise ValueError('位图尺寸无效或过大')
    if len(data) != 8 + (width * height + 7) // 8:
        raise ValueError('位图数据长度与宽高不符')
    mask = (1 << width) - 1
    rows = []
    for start in range(0, width * height, width):
        offset = 8 + start // 8
        chunk = data[offset:8 + (start + width + 7) // 8]
        rows.append((int.from_bytes(chunk, 'little') >> (start % 8)) & mask)
    points = _contour(rows)
    _simplify(points)
    # Round in DX bottom-left coordinates, matching Math.round at half steps.
    grid = [((200*x + width) // (2*width), (200*(height-y) + height) // (2*height)) for x, y in points]
    _verify([(x, 100-y) for x, y in grid], rows, width, height)
    return [{'x': x / 100, 'y': y / 100} for x, y in grid]


def prepare_hit_areas(hd, manifest, client, sections_by_root):
    if not manifest['hdCapabilities'].get('buttonHitPolygon'):
        return
    from .button_hit_geometry import handle_hit_areas

    areas = manifest.setdefault('hitAreas', {})
    for sections in sections_by_root:
        handle_areas = handle_hit_areas(sections)
        for name, cfg in sections.items():
            raw = cfg.get('AreaFile')
            if cfg.get('._WndType') != 'WndButton' or not raw or raw in areas or name in handle_areas:
                continue
            try:
                path = source_asset(Path(client), raw).resolve()
                if not path.is_relative_to(Path(client).resolve()):
                    raise ValueError('命中位图位于源客户端之外')
                if path.stat().st_size > 8 + 1048576:
                    raise ValueError('命中位图过大')
                areas[raw] = {'polygon': polygon_from_mask(hd.read_inputs([path])[path])}
            except FileNotFoundError:
                hd.record_absence(path)
                areas[raw] = {'reason': f'缺少命中位图 {path}'}
            except (ValueError, OSError) as exc:
                areas[raw] = {'reason': str(exc)}


def bind_hit_areas(objects, builder):
    from .button_hit_geometry import handle_hit_areas
    from .hd_widget_graph import _source_components, _export_nodes
    from .node_identity import source_node_ids
    sources = {name: cfg for name, cfg in builder.sections.items() if cfg.get('AreaFile')}
    if not sources:
        return
    nodes = source_node_ids(objects)
    components = _source_components(objects)
    counts, projected = _export_nodes(objects, components, objects[0]['data']['__id__'])
    handle_areas = handle_hit_areas(builder.sections)
    for name, cfg in sources.items():
        if name in handle_areas:
            builder.visual_bindings.setdefault(name, {})['hitArea'] = {
                'source': cfg['AreaFile'], 'mapped': False, 'reason': '哑窗口使用直属 Handle 的鼠标事件区域'}
            continue
        owner = nodes.get(name)
        button = components.get(owner, {}).get('cc.Button')
        if counts[owner] != 1 or projected.get(owner) == owner:
            button = None
        size = objects[owner]['_contentSize'] if owner is not None else {}
        _bind_hit_area(builder, name, cfg, button, size)


def _bind_hit_area(builder, name, cfg, button, size):
    file = cfg['AreaFile']
    entry = builder.visual_assets.get('hitAreas', {}).get(file, {})
    reason = entry.get('reason')
    if cfg.get('._WndType') != 'WndButton' or button is None:
        reason = '命中节点未唯一导出为普通 Button'
    elif min(size['width'], size['height']) <= 0:
        reason = '按钮矩形尺寸无效'
    elif not entry:
        reason = '目标缺少位图转换能力或资源未核验'
    binding = {'source': file, 'mapped': not bool(reason)}
    builder.visual_bindings.setdefault(name, {})['hitArea'] = binding
    if reason:
        binding['reason'] = reason
        builder.report['warnings'].append({'code': 'hd_hit_area_rectangular', 'node': name, **binding})
    else:
        button.update(buttonHitPolygonEnabled=True, buttonHitPolygon=json.dumps(entry['polygon'], separators=(',', ':')))
        binding['vertices'] = len(entry['polygon'])
