"""Validate legacy font IDs and named colors against the installed HD catalog."""
import configparser
from math import floor, isfinite
from pathlib import Path

from .fonts import font_meta
from .toolkit import sha256


def used_scheme_ids(sections):
    keys = ('FontScheme', 'PlaceholderFontScheme', 'NormalFont', 'MouseOverFont',
            'MouseDownFont', 'DisableFont', 'UncheckFont', 'CheckFont')
    result = set()
    for cfg in sections.values():
        result.update(cfg[key] for key in keys if cfg.get(key))
        kind = cfg.get('._WndType')
        if kind in {'Text', 'WndEdit'} or cfg.get('$Text'):
            result.add(cfg.get('FontScheme', '0'))
        if kind == 'WndEdit':
            result.add(cfg.get('PlaceholderFontScheme', '0'))
    return result


def _text(data):
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('gb18030')


def _rows(data):
    parser = configparser.ConfigParser(interpolation=None, delimiters=('=',), inline_comment_prefixes=(';', '#'))
    parser.optionxform = str
    parser.read_string(_text(data))
    return {str(int(key)): dict(parser[key]) for key in parser.sections() if key.isdecimal()}


def named_colors(data):
    colors = {}
    for raw in _text(data).splitlines():
        fields = raw.split()
        if len(fields) >= 4 and all(c.isascii() and c.isdecimal() and int(c) <= 255 for c in fields[1:4]):
            # Both KGUI::FindScheme and Creator's catalog use the first, case-insensitive match.
            colors.setdefault(fields[0].lower(), tuple(map(int, fields[1:4])))
    return colors


def _scheme_style(scheme, colors):
    def color(key, default):
        return colors[scheme.get(key, default).lower()]
    border = int(scheme.get('BorderSize', '0'))
    shadow = int(scheme.get('ProjectionSize', '0'))
    return (float(scheme.get('FontScale', '1')), color('Color', 'white'), border,
            color('BorderColor', 'black') if border else None, shadow,
            color('ProjectionColor', 'black') if shadow else None)


def _asset_name(definition):
    file = definition.get('File', '').replace('\\', '/').lstrip('/')
    if not file.lower().startswith('ui/font/'):
        return None
    name = file[len('ui/font/'):]
    if '/' in name or ':' in name or Path(name).suffix.lower() != '.ttf':
        return None
    return name


def prepare_schemes(hd, manifest, client_root, used_ids):
    parser = hd.project / 'packages/creator-luacpp-support/core/parser'
    if not hd.supports({
        hd.engine / 'cocos2d/core/components/CCLabelExt.js': ('fontSchemeId:', 'fontSchemeColorName:'),
        parser / 'Label.js': ('cc.LabelExt', 'FontSchemes.labelColor'),
        parser / 'FontSchemes.js': ('getSchemeStyle',),
    }) or not any(hd.supports({parser / 'Label.js': ('FontSchemes.' + method,),
                               parser / 'FontSchemes.js': (method,)})
                  for method in ('labelConfiguration', 'labelReference')):
        manifest['targetFontSchemes'] = {'schemes': {}, 'colors': {}, 'rejected': {},
                                         'reason': 'Target does not expose the HD Label font contract'}
        return
    result = {'schemes': {}, 'colors': {}, 'rejected': {}}
    manifest['targetFontSchemes'] = result
    source_dir = client_root / 'ui/Scheme/Elem'
    target_dir = hd.resources / 'Scheme/Elem'
    names = ('Font.ini', 'fontlist.ini', 'Color.txt')
    source_paths = [source_dir / name for name in names]
    target_paths = [target_dir / name for name in names]
    if not all(p.is_file() for p in source_paths + target_paths):
        result['reason'] = 'Missing source or target font catalog'
        return
    try:
        snapshots = hd.read_inputs(source_paths + target_paths)
        source_schemes, source_fonts = [_rows(snapshots[p.resolve()]) for p in source_paths[:2]]
        target_schemes, target_fonts = [_rows(snapshots[p.resolve()]) for p in target_paths[:2]]
        target_colors = named_colors(snapshots[target_paths[2].resolve()])
        source_colors = named_colors(snapshots[source_paths[2].resolve()])
    except (ValueError, configparser.Error) as exc:
        result['reason'] = f'Invalid target font catalog: {exc}'
        return
    result['colors'] = {k: list(v) for k, v in target_colors.items() if source_colors.get(k) == v}
    # FontSchemes.load() verifies every default catalog font, including unused fonts.
    asset_root = hd.project / 'assets/Fonts'
    asset_names = {_asset_name(row) for row in target_fonts.values()}
    if None in asset_names or not all((asset_root / n).is_file() for n in asset_names):
        result['reason'] = 'Missing or unsupported target catalog font'
        return
    verified_fonts = {}
    for key in sorted(used_ids):
        try:
            identity = str(int(key))
            source, target = source_schemes[identity], target_schemes[identity]
            src_def = source_fonts[str(int(source['FontID']))]
            dst_def = target_fonts[str(int(target['FontID']))]
            src_style = _scheme_style(source, source_colors)
            size = float(dst_def.get('Size', 20))
            if (_scheme_style(target, target_colors) != src_style or
                    not isfinite(size) or not 1 <= size <= 2147483647 or
                    float(src_def.get('Size', 20)) != size or
                    not 0 <= src_style[2] <= 2 or src_style[4] < 0):
                raise ValueError('Source and target scheme styles differ')
            if src_style[0] != 1:
                # Creator scales the entire Label node; KGUI scales only the glyphs.
                raise ValueError('Font scale would change node geometry')
            if (int(dst_def.get('FaceIndex', 0)) or int(dst_def.get('IsMipmap', 0))
                    or int(src_def.get('Vertical', 0)) or int(dst_def.get('Vertical', 0))):
                raise ValueError('Font face, mipmap or vertical layout requires static rendering')
            src_name, dst_name = _asset_name(src_def), _asset_name(dst_def)
            if not src_name or not dst_name:
                raise ValueError('Font scheme requires an explicit TTF')
            pair = src_name, dst_name
            if pair not in verified_fonts:
                source_font = client_root / 'ui/Font' / src_name
                target_font = asset_root / dst_name
                source_hash, target_hash = sha256(source_font), sha256(target_font)
                if source_hash != target_hash:
                    raise ValueError('Existing TTF does not match the source scheme font')
                meta = font_meta(target_font)
                hd.record_inputs({source_font: source_hash, target_font: target_hash})
                hd.read_inputs([target_font.with_name(target_font.name + '.meta')])
                verified_fonts[pair] = meta['uuid']
            result['schemes'][key] = {
                'uuid': verified_fonts[pair], 'color': list(src_style[1]), 'size': floor(size + .5),
                'stroke': src_style[2], 'strokeColor': list(src_style[3] or ()),
                'shadow': src_style[4], 'shadowColor': list(src_style[5] or ()),
            }
        except (KeyError, ValueError, OSError) as exc:
            result['rejected'][key] = str(exc)


def label_extension(builder, name, node_id, cfg, label, metadata):
    catalog = builder.visual_assets.get('targetFontSchemes')
    if catalog is None or cfg.get('._WndType') != 'Text':
        return None
    key = cfg.get('FontScheme', '0')
    scheme = catalog['schemes'].get(key)
    reason = None
    if scheme is None:
        reason = catalog.get('reason') or catalog['rejected'].get(key, 'Scheme ID not verified')
    elif metadata.get('vertical'):
        reason = 'Vertical text requires static layout'
    elif label['_N$file'] != {'__uuid__': scheme['uuid']} or label['_fontSize'] != scheme['size']:
        reason = 'Measured font asset or size differs from the configured scheme'
    elif (metadata.get('stroke', 0) != scheme['stroke'] or
          metadata.get('shadow', 0) != scheme['shadow'] or
          any(metadata.get(effect) and metadata[effect + 'Color'][:3] != scheme[effect + 'Color']
              for effect in ('stroke', 'shadow'))):
        reason = 'Measured text effects differ from the configured scheme'
    binding = {'sourceSchemeId': key, 'schemeId': None if reason else int(key)}
    if reason:
        binding['schemeReason'] = reason
        builder.report['warnings'].append({'code': 'hd_font_scheme_static', 'node': name, 'scheme': key, 'reason': reason})
    node = builder.objects[node_id]
    rgb = [node['_color'][c] for c in 'rgb']
    color = cfg.get('FontColor', '').strip()
    if color:
        binding['sourceColorName'] = color
    if color and catalog['colors'].get(color.lower()) != rgb:
        builder.report['warnings'].append({'code': 'hd_font_color_static', 'node': name, 'color': color})
        color = ''
    use_node_color = not reason and not color and rgb != scheme['color']
    if color:
        binding['colorName'] = color
    if use_node_color:
        binding['nodeColorOverride'] = rgb
    builder.visual_bindings.setdefault(name, {})['fontScheme'] = binding
    if reason and not color:
        return None
    return make_label_extension(node_id, -1 if reason else int(key), color, use_node_color)


def make_label_extension(node_id, scheme_id=-1, color='', use_node_color=False):
    from .core import _color
    return {'__type__': 'cc.LabelExt', '_name': '', '_objFlags': 0, 'node': {'__id__': node_id},
            '_enabled': True, '_id': '', 'fontID': 0, 'tenThousand': False, 'tenThousandDecimal': 0,
            'fontSchemeId': scheme_id, 'fontSchemeColorName': color,
            'fontSchemeUseNodeColor': use_node_color,
            '_enbaleGradient': False, **{'_gradientColor_' + corner: _color(255, 255, 255)
                                         for corner in ('bl', 'br', 'tl', 'tr')}}
