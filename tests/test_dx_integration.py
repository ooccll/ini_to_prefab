import json
from pathlib import Path
import shutil
import struct
import subprocess

import pytest

from ini_to_prefab import pipeline
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.hd_hit_area import polygon_from_mask
from ini_to_prefab.hd_rich_text import preview_runs
from ini_to_prefab.planning import validate_localization_tables
from ini_to_prefab.toolkit import call_json, tool
from test_existing_components_only import build
from test_hd_frame_drag import RECT


def mask(rows):
    bits = sum((pixel == '#') << i for i, pixel in enumerate(''.join(rows)))
    w, h = len(rows[0]), len(rows)
    return struct.pack('<II', w, h) + bits.to_bytes((w * h + 7) // 8, 'little')


@pytest.mark.parametrize('rows', [
    ['###', '#.#', '###'], ['#..', '..#'], ['#.', '.#'], ['...'], ['.' * 199 + '#' + '.' * 200],
])
def test_ineligible_mask_never_fills_holes_or_drops_islands(rows):
    with pytest.raises(ValueError):
        polygon_from_mask(mask(rows))


def test_hit_area_bit_order_dimensions_and_quantized_y_axis():
    polygon = polygon_from_mask(mask(['##..', '....', '....']))
    assert {(p['x'], p['y']) for p in polygon} == {(0, 1), (.5, 1), (.5, .67), (0, .67)}
    with pytest.raises(ValueError):
        polygon_from_mask(mask(['###'])[:-1])


def test_control_tip_state_precedence_and_missing_key():
    fields = {'._WndType': 'WndCheckBox', '._Parent': 'Root', 'DisableCheck': '1', 'CheckedWhenCreate': '1',
              'OrgTip': '2', '$Tip': 'any', '$TipChecked': 'checked', '$TipDisable': r'off\nnow\r',
              'ShowTipType': '2', 'TipBgFrame': '3', 'TipRichText': '1'}
    builder, objects, report = build({
        'Check': fields, 'Placeholder': dict(fields, **dict.fromkeys(('$Tip', '$TipChecked', '$TipDisable'), 'TiP')),
        'Missing': {'._WndType': 'WndButton', '._Parent': 'Root', '$Tip': 'absent'}},
        visual_assets={'hdCapabilities': {'hoverTips': True}})
    check, placeholder = [o for o in objects if o['__type__'] == 'cc.Toggle']
    assert check['buttonTipsText'] == 'off\nnow\\r' and check['buttonTipsPosition'] == 3
    assert 'buttonTipsEnabled' not in placeholder
    binding = builder.visual_bindings['Check']['hoverTips']
    assert binding['selectedField'] == '$TipDisable'
    assert set(binding['differences']) == {'$TipDisable', '$TipChecked', 'TipRichText', 'TipBgFrame'}
    assert any(w.get('node') == 'Missing' and not w['mapped'] for w in report['warnings'])


def test_missing_checked_tip_uses_valid_common_key_in_same_table():
    cfg = {'._WndType': 'WndCheckBox', '._Parent': 'Root', '$TipChecked': 'missing',
           'CheckedWhenCreate': '1', '$Tip': 'base'}
    table = 'Scheme/Case/string.txt'
    assets = {'hdCapabilities': {'hoverTips': True}, 'localization': {'clientRoot': '.',
              'tables': {table: {'tablePath': table, 'entries': {'base': {'value': 'common'}}}}}}
    builder, objects, _ = build({'Check': cfg}, visual_assets=assets)
    check = next(o for o in objects if o['__type__'] == 'cc.Toggle')
    assert check['buttonTipsText'] == 'common' and check['buttonTipsKey'] == 'base'
    assert '$TipChecked' in builder.visual_bindings['Check']['hoverTips']['differences']


def test_retired_buttonext_drag_fields_only_preserve_the_static_hit_area(tmp_path, monkeypatch):
    from ini_to_prefab.toolkit import read_json
    from test_hd_frame_drag import components, hd_assets, source_ini
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    project = hd_assets(tmp_path).parent
    ext = project.parent / 'engine/cocos2d/core/components/CCButtonExt.js'
    with ext.open('a') as stream:
        stream.write('targetDragEnabled: _targetDragMode: dragTarget: _freedrag:')
    client, ini = source_ini(tmp_path, {'IsCustomDragable': '1', **RECT}, nested=True)
    result = pipeline.automatic_convert(ini, client_root=client, prefab_root=project / 'assets/Candidate',
                                        atlas_output_root=project / 'assets/UIAtlas2/Converted')
    assert result.ok, result.report.get('error')
    caps = result.report['hdCapabilities']
    assert not caps['targetDrag'] and caps['buttonTouch']
    objects = read_json(result.prefab_path)
    assert not any(o['__type__'] == 'cc.LuaBind' for o in objects)
    assert [w['node'] for w in result.report['warnings'] if w['code'] == 'frame_drag_target_unavailable'] == [
        'Screen', 'Dialog']
    for name in ('Screen', 'Dialog'):
        owner_id = next(i for i, o in enumerate(objects) if o['__type__'] == 'cc.Node' and o['_name'] == name)
        area = objects[objects[owner_id]['_children'][0]['__id__']]
        controls = components(objects, area)
        assert 'cc.Button' in controls and controls['cc.Widget']['_target'] == {'__id__': owner_id}
        assert 'cc.ButtonTargetDrag' not in controls
        assert '_targetDragMode' not in controls['cc.ButtonExt'] and '_N$dragTarget' not in controls['cc.ButtonExt']
        assert not result.report['visualBindings'][name]['frameDrag']['windowDragMapped']


def test_final_graph_shares_five_tables_between_tips_labels_and_rich_text():
    nodes = [{'key': str(i), 'name': f'Node{i}'} for i in range(7)]
    def ref(i, table, kind):
        attrs = ({'key': 'K', 'tablePath': table} if kind == 'cc.Localization' else
                 {'buttonTipsEnabled': True, 'buttonTipsTable': table, 'buttonTipsKey': 'K'})
        return {'node': str(i), 'type': kind, 'attrs': attrs}
    refs = [ref(i, f'T{i}', 'cc.Localization') for i in range(4)]
    refs.extend([ref(4, 'T4', 'cc.Toggle'), ref(5, 'T4', 'cc.Button'), ref(6, 'T5', 'cc.Button')])
    graph = {'nodes': nodes, 'components': refs}
    refs[-1]['attrs']['_enabled'] = False
    assert len(validate_localization_tables(graph)) == 5
    refs[-1]['attrs']['_enabled'] = True
    with pytest.raises(ValueError, match=r'6 张.*T5（Node6）'):
        validate_localization_tables(graph)


def test_rich_run_keeps_escaping_newlines_and_only_verified_font_styles():
    label = {'_spacingX': 0, '_N$file': {'__uuid__': 'font'}}
    styles = {'5': {'stroke': 0, 'shadow': 0, 'uuid': 'font', 'color': [255, 0, 0], 'size': 17}}
    raw = r'<text>text="A & <KEY Use>\n\"B\""font=5</text>'
    assert preview_runs(raw, label, {}, styles) == (
        '<color=#ff0000><size=17>A &amp; [Use]<br/>"B"</size></color>', 'A & [Use]\n"B"')
    for invalid in (raw.replace('font=5', 'font=9'), raw.replace('font=5', 'image=5'), raw + '<img/>'):
        with pytest.raises(ValueError):
            preview_runs(invalid, label, {}, styles)


@pytest.mark.parametrize('constraint', ['parent_layout', 'incoming_anchor', 'child', 'width_anchor', 'auto_tip'])
def test_rich_text_keeps_static_box_for_source_constraints(constraint):
    from test_hd_button_fonts import NORMAL

    source = {'Width': '72', 'Height': '20', 'MultiLine': '1', 'ShowAll': '1'}
    caption = {'._WndType': 'Text', '._Parent': 'Root', '$Text': 'Caption'}
    sections = {'Caption': caption}
    if constraint == 'parent_layout':
        sections['Flow'] = {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '100', 'Height': '80',
                            'HandleType': '3'}
        caption['._Parent'] = 'Flow'
    elif constraint == 'incoming_anchor':
        sections['Panel'] = {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '100', 'Height': '80'}
        sections['Items'] = {'._WndType': 'Handle', '._Parent': 'Panel', 'Width': '100', 'Height': '80'}
        caption['._Parent'] = 'Items'
        sections['Follower'] = {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '18', 'Height': '20',
                                'AnchorDst': 'Panel,Caption', 'AnchorArgs': 'TOPLEFT,TOPRIGHT,0,0'}
    elif constraint == 'child':
        sections['Icon'] = {'._WndType': 'Image', '._Parent': 'Caption', 'Width': '12', 'Height': '12'}
    elif constraint == 'width_anchor':
        sections['Target'] = {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '72', 'Height': '20'}
        source.update(StretchAnchorDst='Target', StretchAnchorArgs='true,0,false,0')
    elif constraint == 'auto_tip':
        source['AutoTip'] = '1'
    caption.update(source)
    raw = '<text>text="Rich caption"</text>'
    table = 'Scheme/Case/string.txt'
    assets = {'hdCapabilities': {'localization': True, 'richLocalization': True, 'widgetSizeAnchor': True,
                                'labelResizeHeight': True, 'labelOverflow': True},
              'localization': {'clientRoot': '.', 'tables': {table: {'entries': {'Caption': {'value': raw}}}}}}

    builder, objects, report = build(sections, visual_assets=assets, font_uuid=NORMAL, strings={'Caption': raw})

    node = objects[builder.node_ids['Caption']]
    assert (node['_contentSize']['width'], node['_contentSize']['height']) == (72, 20)
    components = {objects[ref['__id__']]['__type__']: objects[ref['__id__']] for ref in node['_components']}
    label = components['cc.Label']
    assert 'cc.RichText' not in components and 'cc.Localization' not in components
    assert label['_N$overflow'] == 1 and label['_enableWrapText']
    assert label['_string'] == 'Rich caption'
    bindings = builder.visual_bindings['Caption']
    assert not bindings['localization']['mapped'] and bindings['localization']['sourceValue'] == raw
    size = bindings['richTextSize']
    assert not size['mapped'] and size['reason']
    warning, = (w for w in report['warnings'] if w['code'] == 'hd_rich_text_size_static')
    assert warning['node'] == 'Caption' and warning['reason'] == size['reason']
    assert all(warning['source'][key] == value for key, value in source.items())


DX = DEFAULT_ASSETS_ROOT.parent
CLIENT = Path('G:/HD/sword3-products/client')


def native_nodes(tree):
    yield tree
    for child in tree.get('children', []):
        yield from native_nodes(child)


@pytest.mark.skipif(not (DX / 'packages/creator-luacpp-support/bin/flatc.exe').is_file()
                    or not shutil.which('node'), reason='requires installed DX exporter')
def test_auto_length_lists_round_trip_with_source_children(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client = tmp_path / 'client'
    scheme = client / 'ui/Scheme/Elem'
    scheme.mkdir(parents=True)
    for filename in ('Font.ini', 'fontlist.ini'):
        (scheme / filename).write_text('[0]\n', encoding='ascii')
    ini = client / 'AutoLength.ini'
    sections = {'Root': {'._WndType': 'WndFrame', 'Width': 400, 'Height': 400}}
    children = {'Rows': ['RowsA', '__LayoutEmpty'], 'Columns': ['ColumnsA', 'ColumnsB']}
    for name, kind, child_kind in [('Rows', 'WndList', 'WndListNode'), ('Columns', 'WndTreeList', 'WndTreeNode')]:
        sections[name] = {'._Parent': 'Root', '._WndType': kind, 'Width': 50, 'Height': 45, 'AutoLength': 1,
                          'FlexDirection': 2 if name == 'Rows' else 0, 'Wrap': 1}
        for child in children[name]:
            sections[child] = {'._Parent': name, '._WndType': child_kind, 'Width': 30, 'Height': 25}
    batch = '\n'.join(f'set {name} {key} {value}' for name, cfg in sections.items() for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=batch.encode('utf8'), capture_output=True, check=True)
    result = pipeline.automatic_convert(ini, client_root=client, imported_font_root=DEFAULT_ASSETS_ROOT / 'Fonts',
                                        out_root=tmp_path / 'package', lua_paths=[])
    assert result.ok, result.report.get('error')
    export = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), result.prefab_path, DX],
                            capture_output=True, encoding='utf8', check=True, timeout=90)
    nodes = {n['object']['node']['name']: n for n in native_nodes(json.loads(export.stdout)['root'])
             if n['object_type'] == 'Layout'}
    for name, axis, dimension in [('Rows', 0, 'height'), ('Columns', 1, 'width')]:
        n = nodes[name]
        assert n['object']['layoutType'] == 'Grid' and n['object']['resizeMode'] == 'Container'
        assert n['object'].get('startAxis', 0) == axis
        assert [child['object']['name'] for child in n['children']] == children[name]
        binding = result.report['visualBindings'][name]['layoutArrangement']
        assert binding['autoLengthAxis'] == dimension
        assert 'emptyLayoutNode' not in binding


@pytest.mark.parametrize(('caps', 'carrier'), [
    ({'globalAlpha': True, 'globalAlphaLegacyWidget': False}, 'cc.FollowGlobalUIAlpha'),
    ({'globalAlpha': True}, 'cc.Widget'),
    ({'globalAlpha': True, 'globalAlphaLegacyWidget': True}, 'cc.Widget'),
    ({'globalAlpha': False}, None),
])
def test_common_alpha_uses_the_installed_carrier_and_preserves_layout(caps, carrier):
    from ini_to_prefab.core import add_position_widgets
    from ini_to_prefab.hd_alpha import bind_global_alpha

    image = {'._WndType': 'Image', '._Parent': 'Root', 'Image': 'art', 'Frame': '0',
             'Width': '20', 'Height': '20', 'Alpha': '61', 'CommonAlpha': '1'}
    builder, objects, report = build({
        'Paint': image,
        'Neighbor': dict(image, CommonAlpha='0'),
        'Group': image,
        'Child': {**image, '._Parent': 'Group', 'CommonAlpha': '0'},
    }, visual_assets={'hdCapabilities': caps})
    add_position_widgets(objects, builder.sections, 'Root', report)
    bind_global_alpha(objects, builder, caps)
    paint = objects[builder.node_ids['Paint']]
    components = [objects[ref['__id__']] for ref in paint['_components']]
    widget, = [c for c in components if c['__type__'] == 'cc.Widget']
    markers = [c for c in components if c['__type__'] == 'cc.FollowGlobalUIAlpha']
    assert widget['_alignFlags']
    assert widget.get('followGlobalUIAlpha', False) == (carrier == 'cc.Widget')
    assert len(markers) == (carrier == 'cc.FollowGlobalUIAlpha')
    assert all(c['_enabled'] and c['node'] == {'__id__': builder.node_ids['Paint']} for c in markers)
    assert paint['_opacity'] == (255 if carrier else 61)
    assert objects[builder.node_ids['Neighbor']]['_opacity'] == 61
    assert objects[builder.node_ids['Group']]['_opacity'] == 61
    fallback = {w['node'] for w in report['warnings'] if w['code'] == 'hd_common_alpha_static'}
    assert fallback == ({'Group'} if carrier else {'Group', 'Paint'})
    assert 'globalAlpha' not in builder.visual_bindings.get('Neighbor', {})


def test_old_dx_and_vk_capabilities(tmp_path):
    from ini_to_prefab.target_creator import load_hd_project
    from test_hd_frame_drag import hd_assets
    project = hd_assets(tmp_path).parent
    ext = project.parent / 'engine/cocos2d/core/components/CCButtonExt.js'
    with ext.open('a') as stream:
        stream.write('checkedNormalFontSchemeId: labelTransTarget:')
    parser = project / 'packages/creator-luacpp-support/core/parser'
    (parser / 'Toggle.js').write_text('toggleStates(buttonExt) checkedNormalFontSchemeId buttonTransList')
    manifest = {'inputs': []}
    assert load_hd_project(project, manifest)
    caps = manifest['hdCapabilities']
    assert caps['buttonTouch'] and caps['toggleFonts'] and not caps['toggleFontOwnerIsToggle']
    assert not any(caps[k] for k in ('targetDrag', 'buttonHitPolygon', 'hoverTips', 'globalAlpha',
                                     'nodeLoadPrefabEditorOnly', 'richLocalization'))
    assert load_hd_project(project.with_name('project'), {'inputs': []}) is None

    # Some older DX installations serialize the same native Node flag via Widget.
    (ext.parent / 'CCWidget.js').write_text('followGlobalUIAlpha: {}')
    (parser / 'Widget.js').write_text('return data.followGlobalUIAlpha')
    (parser / 'Node.js').write_text('this._properties.followGlobalUIAlpha = widgetAlpha')
    (parser.parent.parent / 'CreatorReader.fbs').write_text('followGlobalUIAlpha:bool = false;')
    legacy = {'inputs': []}
    load_hd_project(project, legacy)
    assert legacy['hdCapabilities']['globalAlpha'] and legacy['hdCapabilities']['globalAlphaLegacyWidget']


@pytest.mark.skipif(not (DX / 'packages/creator-luacpp-support/bin/flatc.exe').exists() or not shutil.which('node'),
                    reason='requires installed DX exporter')
def test_current_dx_exports_old_buttonext_font_binding():
    from test_hd_button_fonts import NORMAL
    sections = {'Check': {'._WndType': 'WndCheckBox', '._Parent': 'Root', 'UncheckFont': '0',
                          'MouseOverFont': '1', 'MouseDownFont': '2', 'DisableFont': '3', 'CheckFont': '4'},
                'Handle': {'._WndType': 'Handle', '._Parent': 'Check'},
                'Caption': {'._WndType': 'Text', '._Parent': 'Handle', '$Text': 'Title', 'OrgText': '1'}}
    assets = {'hdCapabilities': {'toggleFonts': True},
              'targetFontSchemes': {'schemes': {str(i): {'uuid': NORMAL, 'color': [240]*3, 'size': 16,
                  'stroke': 0, 'shadow': 0} for i in range(5)}, 'colors': {}, 'rejected': {}}}
    _, objects, _ = build(sections, visual_assets=assets, font_uuid=NORMAL)
    assert next(o for o in objects if o['__type__'] == 'cc.ButtonExt')['checkedNormalFontSchemeId'] == 4
    export = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), '-', DX],
                            input=json.dumps(objects), capture_output=True, encoding='utf8', timeout=60)
    assert export.returncode == 0, export.stderr
    toggle = next(n['object'] for n in native_nodes(json.loads(export.stdout)['root']) if n['object_type'] == 'Toggle')
    state, = toggle['buttonTransList']
    assert state['labelTarget'] == 'Handle/Caption' and state['checkedNormalFontSchemeId'] == 4
    assert state['fontSchemes'] == dict(normalId=0, hoverId=1, pressedId=2, disabledId=3)


@pytest.mark.skipif(not (DX.parent / 'engine/cocos2d/core/components/CCLayoutCellMargin.js').is_file(),
                    reason='requires installed DX layout and Widget extensions')
def test_prop_rows_and_background_after_size_widgets_and_layout_refresh(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client = tmp_path / 'client'
    scheme = client / 'ui/Scheme/Elem'
    scheme.mkdir(parents=True)
    for filename in ('Font.ini', 'fontlist.ini'):
        (scheme / filename).write_text('[0]\n', encoding='ascii')
    ini = client / 'PropRows.ini'
    window = {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': 367, 'Height': 0, 'StretchAnchorDst': ','}
    handle = {'._WndType': 'Handle', 'HandleType': 3, 'HAlign': 1, 'Width': 500}
    sections = {
        'Screen': {'._WndType': 'WndFrame', 'Width': 500, 'Height': 120},
        'Card': {'._WndType': 'WndWindow', '._Parent': 'Screen', 'Width': 500, 'Height': 120,
                 'StretchAnchorDst': 'Flow', 'StretchAnchorArgs': 'true,0,true,20'},
        'Decoration': {'._WndType': 'Handle', '._Parent': 'Card', 'Width': 400, 'Height': 120},
        'Background': {'._WndType': 'Image', '._Parent': 'Decoration', 'Width': 400, 'Height': 120,
                       'StretchAnchorDst': '../../Flow', 'StretchAnchorArgs': 'true,56,true,20'},
        'Flow': {'._WndType': 'WndFlexContainer', '._Parent': 'Card', 'Width': 500, 'Height': 400,
                 'AutoLength': 1, 'FlexDirection': 2, 'Wrap': 1, 'AlignItems': 1, 'JustifyContent': 1},
        'Items': {**window, 'FlexMarginTop': 28, 'FlexMarginBottom': 8},
        'ItemHandle': {**handle, '._Parent': 'Items', 'Height': 45},
        'Icon': {'._WndType': 'Handle', '._Parent': 'ItemHandle', 'Width': 52, 'Height': 45},
        'Message': {**window, 'FlexMarginTop': 4, 'FlexMarginBottom': 18},
        'MessageHandle': {**handle, '._Parent': 'Message', 'Height': 50, 'RowSpacing': 1},
        'Buttons': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'Width': 300, 'Height': 28},
    }
    batch = '\n'.join(f'set {name} {key} {value}' for name, cfg in sections.items() for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=batch.encode(), check=True, capture_output=True)
    result = pipeline.automatic_convert(ini, client_root=client, out_root=tmp_path / 'package',
                                        imported_font_root=DX / 'assets/Fonts', preserve_hierarchy=True)
    assert result.ok, result.report.get('error')
    refresh = result.report['layoutRefresh']
    flow = refresh['dxLayouts']['n/source/Flow']
    items, message, buttons = flow['children']
    assert (items['top'], message['gapFromPreviousBottom'], buttons['gapFromPreviousBottom']) == (28, 12, 18)
    assert (items['width'], items['height'], message['width'], message['height']) == (500, 45, 500, 50)
    assert (items['left'], message['left'], buttons['left']) == (0, 0, 100)
    assert buttons['top'] + buttons['height'] == flow['height'] == 181
    icon, = refresh['dxLayouts']['n/source/ItemHandle']['children']
    assert icon['left'] == (500 - 52) / 2
    changed = {row['key']: row for row in refresh['differences']}
    assert changed['n/source/Background']['afterWHXY'][:2] == [556, flow['height'] + 20]
    assert changed['n/source/Card']['afterWHXY'][1] == flow['height'] + 20
    assert changed['n/source/Items']['beforeWHXY'][:2] == changed['n/source/Message']['beforeWHXY'][:2] == [367, 0]
    assert refresh['runtimeVerified'] is False


@pytest.mark.skipif(not (DX / 'packages/creator-luacpp-support/bin/flatc.exe').is_file() or
                    not (DX.parent / 'engine/cocos2d/core/components/CCLayoutCellMargin.js').is_file() or
                    not shutil.which('node'), reason='requires installed DX layout margin exporter')
@pytest.mark.parametrize(('container_type', 'child_type'), [
    ('FlexHandle', 'Handle'), ('WndFlexContainer', 'WndButton'),
])
@pytest.mark.parametrize('justify', [0, 1])
def test_auto_package_round_trips_dx_layout_cell_margin(tmp_path, monkeypatch, container_type, child_type, justify):
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client = tmp_path / 'client'
    ini = client / 'LayoutMargin.ini'
    scheme = client / 'ui/Scheme/Elem'
    scheme.mkdir(parents=True)
    for filename in ('Font.ini', 'fontlist.ini'):
        (scheme / filename).write_text('[0]\n', encoding='ascii')
    margins = {'left': 3, 'top': 2, 'right': 4, 'bottom': 5}
    cell = {'._WndType': child_type, '._Parent': 'Flow', 'Width': 35, 'Height': 20}
    sections = {
        'Screen': {'._WndType': 'WndFrame', 'Width': 100, 'Height': 80},
        'Flow': {'._WndType': container_type, '._Parent': 'Screen', 'Width': 70, 'Height': 70,
                 'FlexDirection': 2, 'Wrap': 1, 'JustifyContent': justify, 'AlignItems': 1, 'AlignContent': 1},
        'MarginCell': {**cell, **{'FlexMargin' + edge.title(): value for edge, value in margins.items()}},
        'PlainCell': cell,
        'Equal': {'._WndType': container_type, '._Parent': 'Screen', 'Width': 100, 'Height': 40,
                  'FlexDirection': 2, 'Wrap': 0, 'FlexPaddingTop': 5},
    }
    for name in ('First', 'Second'):
        sections[name] = {**cell, '._Parent': 'Equal', 'FlexGrow': 1, 'FlexShrink': 1}
    batch = '\n'.join(f'set {name} {key} {value}' for name, cfg in sections.items() for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=batch.encode('utf8'), capture_output=True, check=True)
    result = pipeline.automatic_convert(ini, client_root=client, imported_font_root=DEFAULT_ASSETS_ROOT / 'Fonts',
                                        out_root=tmp_path / 'package')
    assert result.ok, result.report.get('error')
    assert result.report['hdCapabilities']['layoutCellMargin']
    refresh = result.report['layoutRefresh']
    assert refresh['runtimeVerified'] is False
    assert not ({item['node'] for item in refresh['skipped']} & {'MarginCell', 'PlainCell'})
    assert [row['node'] for row in refresh['dxLayouts']['n/source/Flow']['children']] == ['MarginCell', 'PlainCell']
    hierarchy = call_json('prefab_tool', 'tree', result.prefab_path, '--force')['root']
    prefab_flow, = (child for child in hierarchy['children'] if child['name'] == 'Flow')
    owner, plain = prefab_flow['children']
    assert [owner['name'], plain['name']] == ['MarginCell', 'PlainCell']
    ref, = (component for component in owner['components'] if component['type'] == 'cc.LayoutCellMargin')
    marker = call_json('prefab_tool', 'info', result.prefab_path, '--id', ref['id'], '--force')['object']
    assert marker['node'] == {'__id__': owner['id']} and marker['_enabled']
    assert {edge: marker['_N$margin' + edge.title()] for edge in margins} == margins
    assert all(component['type'] != 'cc.LayoutCellMargin' for component in plain['components'])
    assert owner['pos']['x'] - plain['pos']['x'] == (pytest.approx(-.5, abs=.50001) if justify else 3)
    assert owner['pos']['y'] - plain['pos']['y'] == 25
    export = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), result.prefab_path, DX],
                            capture_output=True, encoding='utf8', timeout=60)
    assert export.returncode == 0, export.stderr
    tree = json.loads(export.stdout)['root']
    flow, = (node for node in native_nodes(tree) if node['object_type'] == 'Layout'
             and node['object']['node']['name'] == 'Flow')
    assert flow['object']['layoutType'] == 'Grid'
    assert flow['object'].get('horizontalDirection', 0) == (2 if justify else 0)
    children = [child['object'].get('node', child['object']) for child in flow['children']]
    cells = {child['name']: child for child in children}
    assert cells['MarginCell']['layoutMargin'] == margins
    assert 'layoutMargin' not in cells['PlainCell']
    equal, = (node for node in native_nodes(tree) if node['object_type'] == 'Layout'
              and node['object']['node']['name'] == 'Equal')
    assert equal['object']['layoutType'] == 'Horizontal' and equal['object']['resizeMode'] == 'Children'
    for child in equal['children']:
        node = child['object'].get('node', child['object'])
        assert node['widget']['alignFlags'] == 1 and node['widget']['top'] == 5
        assert node['contentSize']['w'] == 50


@pytest.mark.skipif(not (DX / 'packages/creator-luacpp-support/bin/flatc.exe').exists() or
                    not (CLIENT / 'ui/Font/fzht_GBK.TTF').is_file() or not shutil.which('node'),
                    reason='requires installed DX exporter and source font catalog')
def test_auto_package_round_trips_new_dx_fields(tmp_path, monkeypatch):
    from PIL import Image
    monkeypatch.setattr(pipeline, 'PROJECT_ROOT', tmp_path / 'tool')
    client = tmp_path / 'client'
    ui = client / 'ui'
    for relative in ['Scheme/Elem/Font.ini', 'Scheme/Elem/fontlist.ini', 'Scheme/Elem/Color.txt', 'Font/fzht_GBK.TTF']:
        destination = ui / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(CLIENT / 'ui' / relative, destination)
    tables = ui / 'Scheme/Case'
    tables.mkdir()
    (tables / 'string.txt').write_bytes('ID\tLength\tString\nSTR_TONG_WAR_TIP\t0\t<text>text="帮会正在开战中" </text>\n'.encode('gbk'))
    (tables / 'String_ActionBarBind.txt').write_bytes('ID\tLength\tString\nSTR_ABB_PLAN\t0\t命名\n'.encode('gbk'))
    (ui / 'hit.bin').write_bytes(mask(['##..', '#...', '#...', '#...']))
    artwork = ui / 'Image/Screen/Glass.png'
    artwork.parent.mkdir(parents=True)
    Image.new('RGBA', (8, 8), 'white').save(artwork)
    frame = {'._WndType': 'WndFrame', 'Width': '100', 'Height': '80'}
    sections = {'Panel': {**frame, 'Alpha': '128', 'StringTable': 'ui/Scheme/Case/String_ActionBarBind.txt'},
                'Dialog': {**frame, '._Parent': 'Panel'},
                'Action': {'._WndType': 'WndButton', '._Parent': 'Dialog', 'Width': '25', 'Height': '30',
                           '$Tip': 'STR_ABB_PLAN', 'TipTableType': '1', 'ShowTipType': '1', 'AreaFile': 'ui/hit.bin'},
                'Check': {'._WndType': 'WndCheckBox', '._Parent': 'Dialog', 'Width': '40', 'Height': '25',
                          'UncheckFont': '0', 'MouseOverFont': '1', 'MouseDownFont': '2', 'DisableFont': '3', 'CheckFont': '4',
                          '$Tip': 'normal', '$TipChecked': 'selected', 'CheckedWhenCreate': '1', 'OrgTip': '1'},
                'TextHandle': {'._WndType': 'Handle', '._Parent': 'Check'},
                'Caption': {'._WndType': 'Text', '._Parent': 'TextHandle', 'OrgText': '1', '$Text': 'Title', 'FontScheme': '0'},
                'Art': {'._WndType': 'Handle', '._Parent': 'Dialog', 'Width': '90', 'Height': '70'},
                'Message': {'._WndType': 'Text', '._Parent': 'Art', '$Text': 'STR_TONG_WAR_TIP', 'RichText': '1',
                            'Width': '100', 'Height': '44', 'FontScheme': '0', 'EventID': '1'}}
    rich_caption = dict(sections['Message'], Width='72', Height='20', MultiLine='1', EventID='0')
    sections.update({
        'NaturalRich': dict(rich_caption, AutoSize='1'),
        'DefaultNaturalRich': {key: value for key, value in rich_caption.items() if key not in ('Width', 'Height')},
        'FixedWidthRich': dict(rich_caption, ShowAll='1'),
        'FixedWidthAutoHeightRich': dict(rich_caption, Height='0', ShowAll='0'),
        'FixedBoxRich': dict(rich_caption, ShowAll='0'),
    })
    for name, extra in [('LabelTips', {'AutoTip': '1'}),
                        ('WrappedLabel', {'MultiLine': '1'}),
                        ('VerticalLabel', {'Vertical': '1', 'VertLtoR': '1', 'MultiLine': '1'})]:
        sections[name] = {'._WndType': 'Text', '._Parent': 'Dialog', '$Text': 'Keep this entire label text',
                          'OrgText': '1', 'Width': '60', 'Height': '32', 'FontScheme': '0', **extra}
    for name, extra in [('Glass', {'ImageType': '16', 'CommonAlpha': '1', 'EventID': '1'}),
                        ('Plain', {'CommonAlpha': '1'}), ('Neighbor', {'CommonAlpha': '0'})]:
        sections[name] = {'._WndType': 'Image', '._Parent': 'Art', 'Image': 'ui/Image/Screen/Glass.png',
                          'Frame': '0', 'Width': '20', 'Height': '20', 'Alpha': '61', **extra}
    ini = ui / 'Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    batch = '\n'.join(f'set {n} {k} {v}' for n, cfg in sections.items() for k, v in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=batch.encode('utf8'), capture_output=True, check=True)
    result = pipeline.automatic_convert(ini, client_root=client, imported_font_root=DEFAULT_ASSETS_ROOT / 'Fonts',
                                        out_root=tmp_path / 'package')
    assert result.ok, result.report.get('error')
    assert call_json('prefab_tool', 'validate', result.prefab_path, '--force')['errors'] == 0
    assert set(result.report['localizationTables']) == {'Scheme/Case/string.txt', 'Scheme/Case/String_ActionBarBind.txt'}
    graph = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), result.prefab_path,
                            DX, tmp_path / 'package/project/assets'], capture_output=True, encoding='utf8', timeout=60)
    assert graph.returncode == 0, graph.stderr
    exported = {t['object'].get('node', t['object'])['name']: t for t in native_nodes(json.loads(graph.stdout)['root'])}
    nodes = {name: node['object'] for name, node in exported.items()}
    action, check = nodes['Action'], nodes['Check']
    assert action['tips']['textRef'] == {'tablePath': 'Scheme/Case/String_ActionBarBind.txt', 'key': 'STR_ABB_PLAN'}
    assert action['tips']['content'] == '命名' and action['tips']['position'] == 'FollowMouse'
    assert len(action['hitPolygon']) == 6
    assert check['tips']['content'] == 'selected'
    states, = [t for t in check['buttonTransList'] if t.get('fontSchemes')]
    assert states['fontSchemes'] == dict(normalId=0, hoverId=1, pressedId=2, disabledId=3)
    assert states['checkedNormalFontSchemeId'] == 4 and states['labelTarget'].endswith('Caption')
    assert nodes['Message__text']['textRef']['key'] == 'STR_TONG_WAR_TIP'
    assert nodes['Message__text']['text'] == '<font>帮会正在开战中</font>'
    for name, width in [('NaturalRich', 0), ('DefaultNaturalRich', 0), ('FixedWidthRich', 72),
                        ('FixedWidthAutoHeightRich', 72)]:
        assert exported[name]['object_type'] == 'RichText'
        assert nodes[name].get('maxWidth', 0) == width
        assert nodes[name]['textRef'] == nodes['Message__text']['textRef']
        binding = result.report['visualBindings'][name]['richTextSize']
        assert binding['mapped'] and binding['maxWidth'] == width
    clipped = nodes['FixedBoxRich']
    assert exported['FixedBoxRich']['object_type'] == 'Label'
    assert clipped['overflowType'] == 'Clamp' and clipped['enableWrap']
    assert clipped['node']['contentSize'] == {'w': 72, 'h': 20}
    assert clipped['labelText'] == '帮会正在开战中'
    assert 'textRef' not in clipped
    warning, = (w for w in result.report['warnings'] if w['code'] == 'hd_rich_text_size_static'
                and w['node'] == 'FixedBoxRich')
    assert warning['reason'] and not warning['mapped']
    assert {key: warning['source'][key] for key in ('Width', 'Height', 'MultiLine', 'ShowAll')} == {
        'Width': '72', 'Height': '20', 'MultiLine': '1', 'ShowAll': '0'}
    assert nodes['LabelTips']['autoTip'] and nodes['LabelTips']['overflowType'] == 'Clamp'
    assert nodes['WrappedLabel']['enableWrap'] and nodes['WrappedLabel']['overflowType'] == 'ResizeHeight'
    assert nodes['VerticalLabel']['writingMode'] == 'Vertical' and nodes['VerticalLabel']['columnDirection'] == 'LeftToRight'
    assert nodes['VerticalLabel']['enableWrap'] and nodes['VerticalLabel']['overflowType'] == 'ResizeWidth'
    assert all(nodes[name]['labelText'] == 'Keep this entire label text'
               for name in ('LabelTips', 'WrappedLabel', 'VerticalLabel'))
    # Resolve the exported references through the DX editor's two-language
    # preview contract using an isolated translation pack.
    localized = client / 'i18n/en_US/ui/Scheme/Case'
    localized.mkdir(parents=True)
    (localized / 'string.txt').write_text('ID\tLength\tString\nSTR_TONG_WAR_TIP\t0\t<text>text="At war"</text>\n', encoding='utf8')
    (localized / 'String_ActionBarBind.txt').write_text('ID\tLength\tString\nSTR_ABB_PLAN\t0\tRename\n', encoding='utf8')
    probe = """
const [plugin, ui, refs] = process.argv.slice(1);
const tables = require(plugin + '/tables'), rich = require(plugin + '/rich-text');
const values = JSON.parse(refs).map(ref => ['', 'en_US'].map(locale =>
    rich.convert(tables.resolve(ui, ref.tablePath, ref.key, locale).value, null, locale, true)));
console.log(JSON.stringify(values));
"""
    preview = subprocess.run(['node', '-e', probe, DX / 'packages/localization-editor', ui,
                              json.dumps([nodes['Message__text']['textRef'], action['tips']['textRef']])],
                             capture_output=True, encoding='utf8', check=True)
    assert json.loads(preview.stdout) == [['帮会正在开战中', 'At war'], ['命名', 'Rename']]
    assert nodes['Panel']['opacity'] == 128
    for name in ('Glass', 'Plain'):
        assert result.report['visualBindings'][name]['globalAlpha']['component'] == 'cc.FollowGlobalUIAlpha'
    background, = (child['object'] for child in exported['Glass']['children']
                   if child['object']['node']['name'] == 'Image_Bg')
    assert background['bBackgroundBlur']
    for sprite in (background, nodes['Plain']):
        assert sprite['node']['followGlobalUIAlpha'] and sprite['node'].get('opacity', 255) == 255
    assert nodes['Neighbor']['node']['opacity'] == 61 and not nodes['Neighbor']['node'].get('followGlobalUIAlpha')
