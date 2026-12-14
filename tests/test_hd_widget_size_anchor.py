import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.core import ConversionOptions, convert_ini
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.target_creator import load_hd_project
from ini_to_prefab.toolkit import call_json, read_json


def window(x, y, w, h, **fields):
    return {'._WndType': 'WndWindow', '._Parent': 'Root', 'Left': x, 'Top': y,
            'Width': w, 'Height': h, **fields}


def write_ini(folder, **nodes):
    sections = {'Root': {'._WndType': 'WndFrame', 'Width': 400, 'Height': 300}, **nodes}
    path = folder / 'SizeAnchor.ini'
    lines = [line for name, fields in sections.items()
             for line in [f'[{name}]', *(f'{key}={value}' for key, value in fields.items()), '']]
    path.write_text('\n'.join(lines), encoding='ascii')
    return path


@pytest.fixture
def size_anchor_ini(tmp_path):
    return write_ini(tmp_path,
        PositionTarget=window(10, 20, 41, 37),
        SizeTarget=window(68, 40, 80, 50),
        Follower=window(14, 25, 30, 16, AnchorDst='PositionTarget', AnchorArgs='TOPLEFT,TOPLEFT,4,5',
                        StretchAnchorDst='SizeTarget', StretchAnchorArgs='true,-8,false,9'),
        SizeOnly=window(10, 48, 70, 73, StretchAnchorDst='SizeTarget'))


def capabilities(size_anchor=True):
    return {'images': {}, 'fonts': {}, 'inputs': [], 'unknowns': [],
            'hdCapabilities': {'crossWidgets': True, 'widgetSizeAnchor': size_anchor}}


def convert(path, assets):
    options = ConversionOptions(path, path.parent / 'Candidate', path.parent, visual_assets=assets)
    result = convert_ini(options)
    assert result.ok, result.report
    return result


def node_and_widget(objects, name):
    node = next(obj for obj in objects if obj.get('__type__') == 'cc.Node' and obj['_name'] == name)
    widgets = [objects[ref['__id__']] for ref in node['_components']
               if objects[ref['__id__']]['__type__'] == 'cc.Widget']
    assert len(widgets) == 1
    return node, widgets[0]


def _screen_sections():
    return {
        'Root': {'._WndType': 'WndFrame', '._Parent': 'Topmost', 'Width': 3000, 'Height': 1900,
                 'DummyWnd': 1, 'Left': 4, 'Top': 0},
        'List': window(32, 20, 376, 971, AnchorDst='client', AnchorArgs='TOPLEFT,TOPLEFT,32,20'),
        'Info': window(1503, 364, 364, 418, AnchorDst='client', AnchorArgs='TOPRIGHT,TOPRIGHT,56,306'),
        'Back': window(52, 999, 130, 26, AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,40,-51'),
        'Next': window(945, 995, 294, 41, AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMRIGHT,-305,-35'),
        'Body': window(1736, 944, 249, 83, AnchorDst='client', AnchorArgs='BOTTOMCENTER,RIGHTCENTER,-146,310',
                       AutoSize=1),
        'Filters': window(42, 66, 200, 60),
        'First': window(0, 17, 44, 26, **{'._Parent': 'Filters'}),
        'Local': window(1600, 200, 100, 70),
        'Outside': window(-220, 600, 200, 60),
        'Empty': window(0, 0, 0, 0),
    }


def test_fullscreen_mixed_offsets_and_plain_window_auto_size_refresh_in_dx(tmp_path):
    assets = capabilities()
    assets['hdCapabilities']['widgetFullscreenPosition'] = True
    ini = write_ini(tmp_path, **_screen_sections())
    project = tmp_path / 'project'
    project.mkdir()
    (project / 'project.json').write_text('{"version":"2.4.9","ui_solution":"hd"}', encoding='utf8')
    result = convert_ini(ConversionOptions(ini, project / 'assets/Prefab', tmp_path, visual_assets=assets))
    assert result.ok, result.report
    objects = call_json('prefab_tool', 'info', result.prefab_path, '--id', 'all', '--force')['objects']
    root = objects[objects[0]['data']['__id__']]
    assert (root['_contentSize']['width'], root['_contentSize']['height']) == (3000, 1900)
    assert not root['_components']
    _, body = node_and_widget(objects, 'Body')
    _, filters = node_and_widget(objects, 'Filters')
    assert (body['_alignFlags'], body['_right'], body['_verticalCenter']) == (34, 21.5, -268.5)
    assert (filters['_alignFlags'], filters['_left'], filters['_top']) == (9, 42, 66)
    for widget in (body, filters):
        assert (widget['_N$targetType'], widget['_target'], widget['alignMode']) == (1, None, 2)
    for name in ('First', 'Local', 'Outside', 'Empty'):
        node, widget = node_and_widget(objects, name)
        assert widget['_target'] == node['_parent']
    assert [w['node'] for w in result.report['warnings'] if w['code'] == 'hd_frame_offset_fullscreen'] == ['Filters']
    assert not any(w['code'] == 'hd_cross_widget_static' and w['node'] == 'Body' for w in result.report['warnings'])

    for width, height in ((1280, 960), (1920, 1080)):
        expected = {'Filters': (42, 66), 'First': (42, 83), 'Info': (width - 308, 306),
                    'Body': (width - 146 - 249 / 2, height / 2 + 310 - 83)}
        query = {'select': {'any': [dict(field='name', op='exact', value=n) for n in expected]},
                 'include': ['world']}
        state = call_json('prefab_render', 'query', result.prefab_path, '--request', '-',
                          '--dx-widget-rect', f'0,0,{width},{height}', request=query)['data']
        assert len(state['nodes']) == len(expected)
        for node in state['nodes']:
            rect = node['world']['selfBoundingBox']
            assert (rect['x'], height - rect['y'] - rect['height']) == expected[node['name']]


@pytest.mark.parametrize('case', ['old-engine', 'missing-corner', 'explicit-parent', 'ordinary-frame',
                                  'root-anchor', 'size-binding', 'disabled-anchor'])
def test_screen_offsets_do_not_override_local_placement(tmp_path, case):
    nodes = _screen_sections()
    assets = capabilities()
    assets['hdCapabilities']['widgetFullscreenPosition'] = case != 'old-engine'
    if case == 'missing-corner':
        del nodes['Next']
    if case == 'explicit-parent':
        nodes['Filters'].update(AnchorDst='Root', AnchorArgs='TOPLEFT,TOPLEFT,42,66')
    if case == 'ordinary-frame':
        nodes['Root']['DummyWnd'] = 0
    if case == 'root-anchor':
        nodes['Root'].update(AnchorDst='client', AnchorArgs='CENTER,CENTER,0,0')
    if case == 'size-binding':
        nodes['Filters'].update(StretchAnchorDst='Root', StretchAnchorArgs='true,-2800,false,0')
    if case == 'disabled-anchor':
        nodes['Filters'].update(AnchorDefault=1, AnchorDst='client', AnchorArgs='TOPLEFT,TOPLEFT,10,10')
    result = convert(write_ini(tmp_path, **nodes), assets)
    _, widget = node_and_widget(read_json(result.prefab_path), 'Filters')
    assert widget.get('_N$targetType', 0) == 0
    assert not any(w['code'] == 'hd_frame_offset_fullscreen' for w in result.report['warnings'])


@pytest.mark.parametrize('kind,stretch', [('Handle', False), ('WndWindow', True)])
def test_mixed_anchor_still_requires_fixed_extent_for_items_and_size_followers(tmp_path, kind, stretch):
    assets = capabilities()
    assets['hdCapabilities']['widgetFullscreenPosition'] = True
    fields = window(10, 20, 150, 60, AutoSize=1, AnchorDst='client',
                    AnchorArgs='BOTTOMCENTER,RIGHTCENTER,-146,310', **{'._WndType': kind})
    if stretch:
        fields.update(StretchAnchorDst='Root', StretchAnchorArgs='true,-250,false,0')
    result = convert(write_ini(tmp_path, Child=fields), assets)
    assert any(w['code'] == 'hd_cross_widget_static' and w['node'] == 'Child'
               and 'fixed source extent' in w['reason'] for w in result.report['warnings'])


@pytest.mark.parametrize(('stretch', 'custom_image', 'handle_area'), [
    (True, False, False), (False, False, False), (True, True, False), (True, False, True),
])
def test_button_image_follows_only_mapped_visual_size_constraints(tmp_path, stretch, custom_image, handle_area):
    button = window(14, 25, 72, 16, Image='ui/Image/thumb.png', **{'._WndType': 'WndButton'})
    if stretch:
        button.update(StretchAnchorDst='SizeTarget', StretchAnchorArgs='true,-8,false,0')
    if custom_image:
        button.update(ImageWidth=50)
    nodes = {'Button': button, 'SizeTarget': window(68, 40, 80, 50)}
    if handle_area:
        button['DummyWnd'] = 1
        nodes['HitArea'] = {'._WndType': 'Handle', '._Parent': 'Button',
                            'Width': 110, 'Height': 35, 'EventID': 512}
    result = convert(write_ini(tmp_path, **nodes), capabilities())
    objects = read_json(result.prefab_path)
    host, host_widget = node_and_widget(objects, 'Button')
    control = next(objects[r['__id__']] for r in host['_components']
                   if objects[r['__id__']]['__type__'] == 'cc.Button')
    image = objects[control['_N$target']['__id__']]
    assert image['_name'] == 'Image_Bg'
    widgets = [objects[r['__id__']] for r in image['_components']
               if objects[r['__id__']]['__type__'] == 'cc.Widget']
    if not stretch or custom_image or handle_area:
        assert not widgets
        return
    widget, = widgets
    assert host_widget['sizeAnchorWidth'] and not host_widget['sizeAnchorHeight']
    assert widget['alignMode'] == 2 and widget['_alignFlags'] == 8
    assert widget['sizeAnchorTarget'] == image['_parent']
    assert widget['sizeAnchorWidth'] and not widget['sizeAnchorHeight']
    assert image['_contentSize'] == host['_contentSize']


def test_button_image_follows_layout_only_on_the_child_resize_axis():
    from ini_to_prefab.button_image_layout import bind_button_image_sizes
    from test_native_mapping import build

    builder, objects, _ = build({
        'Group': {**window(0, 0, 150, 50), '._WndType': 'WndContainer', 'ContainerType': '1'},
        'Button': {**window(0, 0, 72, 16), '._WndType': 'WndButton', '._Parent': 'Group', 'Image': 'thumb.png'},
    })
    parent_layout = next(obj for obj in objects if obj['__type__'] == 'cc.Layout')
    parent_layout.update({'_resize': 2, '_N$layoutType': 2})  # Vertical CHILDREN resize.
    bind_button_image_sizes(objects, builder)
    image, widget = node_and_widget(objects, 'Image_Bg')
    assert widget['alignMode'] == 2 and widget['_alignFlags'] == 5
    assert widget['_target'] == image['_parent'] == {'__id__': builder.node_ids['Button']}


@pytest.mark.parametrize('cross_widgets', [False, True])
def test_client_position_uses_root_with_or_without_hd_cross_widgets(tmp_path, cross_widgets):
    path = write_ini(tmp_path, Group=window(20, 30, 100, 75),
                     Logo=window(25, 62, 40, 15, **{'._Parent': 'Group'},
                                 AnchorDst='client', AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,30,-20'))
    assets = capabilities()
    assets['hdCapabilities']['crossWidgets'] = cross_widgets
    result = convert(path, assets)
    objects = read_json(result.prefab_path)
    logo, widget = node_and_widget(objects, 'Logo')
    assert widget['_target'] == objects[0]['data']
    assert (widget['_alignFlags'], widget['_left'], widget['_bottom']) == (12, 30, 20)
    assert logo['_trs']['array'][:2] == [-20, -205]
    assert any(w['code'] == 'client_anchor_as_root' and w['node'] == 'Logo' for w in result.report['warnings'])


@pytest.mark.parametrize('size_anchor_supported', [True, False])
def test_prefab_preserves_separate_size_anchor_and_source_geometry(size_anchor_ini, size_anchor_supported):
    result = convert(size_anchor_ini, capabilities(size_anchor_supported))
    objects = read_json(result.prefab_path)
    follower, widget = node_and_widget(objects, 'Follower')
    size_only, size_only_widget = node_and_widget(objects, 'SizeOnly')
    assert (follower['_contentSize']['width'], follower['_contentSize']['height']) == (72, 16)
    assert (size_only['_contentSize']['width'], size_only['_contentSize']['height']) == (80, 50)

    if not size_anchor_supported:
        assert 'sizeAnchorTarget' not in widget and 'sizeAnchorTarget' not in size_only_widget
        assert any(w['code'] == 'hd_cross_widget_static' and w['node'] == 'Follower'
                   for w in result.report['warnings'])
        return

    assert objects[widget['_target']['__id__']]['_name'] == 'PositionTarget'
    assert objects[widget['sizeAnchorTarget']['__id__']]['_name'] == 'SizeTarget'
    assert (widget['_alignFlags'], widget['_left'], widget['_top']) == (9, 4, 5)
    assert widget['alignMode'] == 2
    assert widget['sizeAnchorWidth'] is True
    assert widget['sizeAnchorWidthOffset'] == -8
    assert widget['sizeAnchorHeight'] is False
    assert widget['sizeAnchorHeightOffset'] == 0

    assert objects[size_only_widget['sizeAnchorTarget']['__id__']]['_name'] == 'SizeTarget'
    assert size_only_widget['sizeAnchorWidth'] is size_only_widget['sizeAnchorHeight'] is True
    assert size_only_widget['sizeAnchorWidthOffset'] == size_only_widget['sizeAnchorHeightOffset'] == 0


@pytest.mark.parametrize('mutual_width', [True, False])
def test_mutual_size_links_are_checked_per_axis(tmp_path, mutual_width):
    ini = write_ini(tmp_path,
        A=window(14, 25, 72, 16, StretchAnchorDst='B', StretchAnchorArgs='true,0,false,0'),
        B=window(68, 40, 72, 50, StretchAnchorDst='A',
                 StretchAnchorArgs='true,0,false,0' if mutual_width else 'false,0,true,2'))
    result = convert(ini, capabilities())
    objects = read_json(result.prefab_path)
    _, a_widget = node_and_widget(objects, 'A')
    _, b_widget = node_and_widget(objects, 'B')
    warnings = {w['node'] for w in result.report['warnings'] if w['code'] == 'hd_size_widget_static'}

    if mutual_width:
        assert 'sizeAnchorTarget' not in a_widget and 'sizeAnchorTarget' not in b_widget
        assert warnings == {'A', 'B'}
    else:
        assert objects[a_widget['sizeAnchorTarget']['__id__']]['_name'] == 'B'
        assert a_widget['sizeAnchorWidth'] is True and a_widget['sizeAnchorHeight'] is False
        assert objects[b_widget['sizeAnchorTarget']['__id__']]['_name'] == 'A'
        assert b_widget['sizeAnchorWidth'] is False and b_widget['sizeAnchorHeight'] is True
        assert not warnings


def test_width_cycle_leaves_valid_height_following_on_same_widget(tmp_path):
    ini = write_ini(tmp_path,
        A=window(14, 25, 72, 53, StretchAnchorDst='B', StretchAnchorArgs='true,0,true,3'),
        B=window(68, 40, 72, 50, StretchAnchorDst='A', StretchAnchorArgs='true,0,false,0'),
        C=window(0, 0, 72, 10, StretchAnchorDst='A', StretchAnchorArgs='true,0,false,0'))
    result = convert(ini, capabilities())
    objects = read_json(result.prefab_path)
    _, a_widget = node_and_widget(objects, 'A')
    _, b_widget = node_and_widget(objects, 'B')
    assert objects[a_widget['sizeAnchorTarget']['__id__']]['_name'] == 'B'
    assert a_widget['sizeAnchorWidth'] is False
    assert a_widget['sizeAnchorHeight'] is True and a_widget['sizeAnchorHeightOffset'] == 3
    assert 'sizeAnchorTarget' not in b_widget
    _, downstream = node_and_widget(objects, 'C')
    assert objects[downstream['sizeAnchorTarget']['__id__']]['_name'] == 'A'
    assert downstream['sizeAnchorWidth'] is True
    assert {w['node'] for w in result.report['warnings'] if w['code'] == 'hd_size_widget_static'} == {'A', 'B'}


def test_following_handle_keeps_layout_and_turns_off_content_sizing(tmp_path):
    ini = write_ini(tmp_path, Items={
        '._WndType': 'Handle', '._Parent': 'Root', 'HandleType': 3, 'AutoSize': 1,
        'StretchAnchorDst': '../', 'StretchAnchorArgs': 'true,-4,false,0',
    })
    result = convert(ini, capabilities())
    objects = read_json(result.prefab_path)
    items, widget = node_and_widget(objects, 'Items')
    layout = next(objects[r['__id__']] for r in items['_components'] if objects[r['__id__']]['__type__'] == 'cc.Layout')
    assert layout['_enabled'] and layout['_resize'] == 0
    assert objects[widget['sizeAnchorTarget']['__id__']]['_name'] == 'Root'
    assert widget['sizeAnchorWidthOffset'] == -4


def test_out_of_range_offset_is_reported_only_for_the_affected_axis(tmp_path):
    ini = write_ini(tmp_path, Follower=window(10, 12, 20, 42, StretchAnchorDst='root',
                                              StretchAnchorArgs='true,1e80,true,-4'))
    result = convert(ini, capabilities())
    _, widget = node_and_widget(read_json(result.prefab_path), 'Follower')
    assert widget['sizeAnchorWidth'] is False
    assert widget['sizeAnchorHeight'] and widget['sizeAnchorHeightOffset'] == -4
    warnings = [w for w in result.report['warnings'] if w['code'] == 'hd_size_widget_static']
    assert [w['axes'] for w in warnings] == [['width']]


def test_unresolved_size_target_preserves_the_valid_position_anchor(tmp_path):
    ini = write_ini(tmp_path,
        Follower=window(72, 45, 72, 16, AnchorDst='PositionTarget', AnchorArgs='TOPLEFT,TOPLEFT,4,5',
                        StretchAnchorDst='Missing', StretchAnchorArgs='true,0,false,0'),
        PositionTarget=window(68, 40, 80, 50))
    result = convert(ini, capabilities())
    objects = read_json(result.prefab_path)
    _, widget = node_and_widget(objects, 'Follower')
    assert objects[widget['_target']['__id__']]['_name'] == 'PositionTarget'
    assert (widget['_alignFlags'], widget['_left'], widget['_top']) == (9, 4, 5)
    assert 'sizeAnchorTarget' not in widget
    warning = next(w for w in result.report['warnings']
                   if w['code'] == 'hd_size_widget_static' and w['node'] == 'Follower')
    assert warning['source'] == {'StretchAnchorDst': 'Missing', 'StretchAnchorArgs': 'true,0,false,0'}


def test_centered_parent_size_anchor_keeps_center_constraints(tmp_path):
    ini = write_ini(tmp_path,
        Follower=window(20, 3, 370, 280, AnchorDst='../', AnchorArgs='CENTER,CENTER,5,-7',
                        StretchAnchorDst='../', StretchAnchorArgs='true,-30,true,-20'))
    result = convert(ini, capabilities())
    objects = read_json(result.prefab_path)
    _, widget = node_and_widget(objects, 'Follower')
    assert widget['_target'] == widget['sizeAnchorTarget']
    assert objects[widget['_target']['__id__']]['_name'] == 'Root'
    assert (widget['_alignFlags'], widget['_horizontalCenter'], widget['_verticalCenter']) == (18, 5, 7)
    assert (widget['sizeAnchorWidthOffset'], widget['sizeAnchorHeightOffset']) == (-30, -20)


@pytest.mark.skipif(not DEFAULT_ASSETS_ROOT.is_dir() or not shutil.which('node'),
                    reason='requires the installed HD Creator project and Node.js')
def test_installed_hd_exporter_keeps_both_widget_targets(size_anchor_ini):
    project = DEFAULT_ASSETS_ROOT.parent
    assets = {'images': {}, 'fonts': {}, 'inputs': [], 'unknowns': []}
    if not load_hd_project(project, assets) or not assets['hdCapabilities']['widgetSizeAnchor']:
        pytest.skip('installed HD Creator does not support Widget size anchors')
    result = convert(size_anchor_ini, assets)
    script = Path(__file__).with_name('verify_hd_export.js')
    decoded = subprocess.run(['node', str(script), str(result.prefab_path), str(project)],
                             capture_output=True, check=True, encoding='utf-8', timeout=45)
    nodes = {child['object']['name']: child['object'] for child in json.loads(decoded.stdout)['root']['children']}
    widget = nodes['Follower']['widget']
    assert widget['targetNodeId'] == nodes['PositionTarget']['widgetNodeId']
    assert widget['sizeAnchor'] == {
        'targetNodeId': nodes['SizeTarget']['widgetNodeId'], 'width': True, 'widthOffset': -8.0,
    }
    assert nodes['SizeOnly']['widget']['sizeAnchor'] == {
        'targetNodeId': nodes['SizeTarget']['widgetNodeId'], 'width': True, 'height': True,
    }


def test_fullscreen_widget_targets_round_trip_independently(tmp_path):
    project = DEFAULT_ASSETS_ROOT.parent
    schema = project / 'packages/creator-luacpp-support/CreatorReader.fbs'
    if not shutil.which('node') or not schema.is_file() or 'enum WidgetTargetType' not in schema.read_text('utf8'):
        pytest.skip('requires the DX fullscreen Widget exporter')
    assets = {'images': {}, 'fonts': {}, 'inputs': [], 'unknowns': []}
    load_hd_project(project, assets)
    assert assets['hdCapabilities']['widgetFullscreenPosition'] and assets['hdCapabilities']['widgetFullscreenSize']
    path = write_ini(tmp_path,
        Root={'._WndType': 'WndFrame', 'Width': 400, 'Height': 300,
              'AnchorDst': 'client', 'AnchorArgs': 'CENTER,CENTER,0,0'},
        Panel=window(10, 20, 80, 50),
        Logo=window(25, 12, 40, 15, **{'._Parent': 'Panel'}, AnchorDst='client',
                    AnchorArgs='BOTTOMLEFT,BOTTOMLEFT,30,-20', StretchAnchorDst='root',
                    StretchAnchorArgs='false,0,true,-8'),
        Strip=window(14, 25, 30, 16, AnchorDst='Panel', AnchorArgs='TOPLEFT,TOPLEFT,4,5',
                     StretchAnchorDst='client', StretchAnchorArgs='true,-12,false,9'),
        Cover=window(0, 0, 20, 20, AnchorDst='client', AnchorArgs='TOP,TOP,123,7', StretchAnchorDst='client'),
        Disabled=window(0, 0, 20, 20, AnchorDst='client', AnchorArgs='CENTER,CENTER,0,0', AnchorDefault=1))
    result = convert(path, assets)
    objects = read_json(result.prefab_path)
    for name in ('Root', 'Logo', 'Cover'):
        _, widget = node_and_widget(objects, name)
        assert (widget['_N$targetType'], widget['_target'], widget['alignMode']) == (1, None, 2)
    _, logo = node_and_widget(objects, 'Logo')
    assert (logo['_alignFlags'], logo['_left'], logo['_bottom']) == (12, 30, 20)
    _, cover = node_and_widget(objects, 'Cover')
    assert (cover['_alignFlags'], cover['_top'], cover['sizeAnchorTarget']) == (1, 7, None)
    assert node_and_widget(objects, 'Disabled')[1].get('_N$targetType', 0) == 0
    skipped = {row['node'] for row in result.report['layoutRefresh']['skipped']
               if row['reason'] == 'dx_fullscreen_widget_requires_viewport'}
    assert skipped == {'Root', 'Logo', 'Strip', 'Cover'}
    assert not any(row['code'] == 'client_anchor_as_root' for row in result.report['warnings'])

    decoded = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), result.prefab_path, project],
                             check=True, capture_output=True, encoding='utf8', timeout=45)
    root = json.loads(decoded.stdout)['root']
    children = {child['object']['name']: child for child in root['children']}
    assert root['object']['widget']['targetType'] == 'Fullscreen'
    panel = children['Panel']
    logo = panel['children'][0]['object']['widget']
    assert logo['targetType'] == 'Fullscreen' and 'targetNodeId' not in logo
    assert logo['sizeAnchor'] == {'targetNodeId': root['object']['widgetNodeId'], 'height': True, 'heightOffset': -8}
    strip = children['Strip']['object']['widget']
    assert strip['targetNodeId'] == panel['object']['widgetNodeId']
    assert strip['sizeAnchor'] == {'targetType': 'Fullscreen', 'width': True, 'widthOffset': -12}
    cover = children['Cover']['object']['widget']
    assert cover['targetType'] == 'Fullscreen' and 'targetNodeId' not in cover
    assert cover['sizeAnchor'] == {'targetType': 'Fullscreen', 'width': True, 'height': True}


def test_fullscreen_size_respects_transformed_axes_and_button_paint(tmp_path):
    assets = capabilities()
    assets['hdCapabilities']['widgetFullscreenSize'] = True
    path = write_ini(tmp_path,
        Group=window(10, 20, 80, 50, PivotScaleX=2),
        Nested=window(0, 0, 50, 25, **{'._Parent': 'Group'}, StretchAnchorDst='client'),
        Button=window(1, 2, 80, 30, **{'._WndType': 'WndButton'}, Image='ui/Image/thumb.png',
                      StretchAnchorDst='client', StretchAnchorArgs='true,-10,false,0'))
    result = convert(path, assets)
    objects = read_json(result.prefab_path)
    _, nested = node_and_widget(objects, 'Nested')
    assert nested['sizeAnchorHeight'] and not nested['sizeAnchorWidth']
    assert any(w['code'] == 'hd_size_widget_static' and w['node'] == 'Nested' and w['axes'] == ['width']
               for w in result.report['warnings'])
    image, paint = node_and_widget(objects, 'Image_Bg')
    assert paint['sizeAnchorTarget'] == image['_parent']
    assert paint['sizeAnchorWidth'] and not paint['sizeAnchorHeight']
