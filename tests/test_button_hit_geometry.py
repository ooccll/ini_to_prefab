from collections import OrderedDict

import pytest

from ini_to_prefab.button_hit_geometry import bind_handle_hit_areas
from ini_to_prefab.core import PrefabBuilder, add_position_widgets
from ini_to_prefab.hd_hit_area import bind_hit_areas
from ini_to_prefab.layout import compare_local_layout
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from ini_to_prefab.validation import inspect_layout_refresh


class Resolver:
    def resolve(self, *args):
        return None


def source(kind='WndButton'):
    return OrderedDict({
        'Root': {'._WndType': 'WndFrame', 'Width': '400', 'Height': '180'},
        'Btn': {'._WndType': kind, '._Parent': 'Root', 'Left': '100', 'Top': '30',
                'Width': '80', 'Height': '40', 'DummyWnd': '1'},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Btn', 'Left': '-12', 'Top': '4',
                   'Width': '120', 'Height': '64', 'EventID': '768'},
        'Icon': {'._WndType': 'Image', '._Parent': 'Handle', 'Left': '2', 'Top': '6',
                 'Width': '20', 'Height': '20'},
        'Adornment': {'._WndType': 'WndWindow', '._Parent': 'Btn', 'Left': '15', 'Top': '8',
                      'Width': '90', 'Height': '30', 'AnchorDst': '../',
                      'AnchorArgs': 'RIGHT,RIGHT,25,3'},
    })


def fact(rect, parent=None):
    return {'status': 'final', 'rect': dict(zip(('x', 'y', 'w', 'h'), rect)),
            'parentRect': dict(zip(('x', 'y', 'w', 'h'), parent)) if parent else None}


def build(sections, root='Root', *, layout=None, assets=None):
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder(root, sections, report, Resolver(), layout_facts=layout, visual_assets=assets)
    objects = builder.build()
    add_position_widgets(objects, sections, root, report)
    return builder, objects


def node(builder, name):
    return builder.objects[builder.node_ids[name]]


def widget(builder, name):
    return next(builder.objects[ref['__id__']] for ref in node(builder, name)['_components']
                if builder.objects[ref['__id__']]['__type__'] == 'cc.Widget')


def assert_centered(control):
    assert control['_anchorPoint'] == {'__type__': 'cc.Vec2', 'x': 0.5, 'y': 0.5}


def test_system_menu_friend_uses_centered_handle_and_keeps_image_at_original_position():
    sections = source()
    sections['Root'].update(Width='44', Height='48')
    sections['Btn'].update(Left='4', Top='11', Width='36', Height='36')
    sections['Handle'].update(Left='-4', Top='-3', Width='52', Height='47')
    builder, objects = build(sections)

    effective = bind_handle_hit_areas(objects, builder)

    assert_centered(node(builder, 'Btn'))
    assert effective['Btn'] == [52, 47, 4, -7.5]
    assert node(builder, 'Handle')['_trs']['array'][:2] == [0, 0]
    image = next(o for o in objects if o.get('_name') == 'Image_Bg')
    assert image['_trs']['array'][:2] == [-4, 2.5]
    assert image['_contentSize'] == {'__type__': 'cc.Size', 'width': 36, 'height': 36}
    assert (widget(builder, 'Btn')['_left'], widget(builder, 'Btn')['_top']) == (0, 8)
    assert (widget(builder, 'Handle')['_left'], widget(builder, 'Handle')['_top']) == (0, 0)


@pytest.mark.parametrize('kind', ['WndButton', 'WndCheckBox'])
def test_offset_hit_area_preserves_final_layout_and_visual_subtree(tmp_path, kind):
    sections = source(kind)
    root, button, handle = (0, 0, 400, 180), (100, 30, 80, 40), (88, 34, 120, 64)
    layout = {'clipOwners': [], 'snapshots': [{'coordinateSpace': {'root': 'Root'}}],
              'nodes': {'Root': fact(root), 'Btn': fact(button, root), 'Handle': fact(handle, button),
                        'Icon': fact((90, 40, 20, 20), handle), 'Adornment': fact((115, 38, 90, 30), button)}}
    # Measured geometry wins over the raw dimensions of the Handle.
    sections['Handle'].update(Width='999', Left='999')
    builder, objects = build(sections, layout=layout)
    original_positions = {name: node(builder, name)['_trs']['array'][:2]
                          for name in ('Btn', 'Handle', 'Icon', 'Adornment')}
    old_adornment_widget = widget(builder, 'Adornment').copy()

    effective = bind_handle_hit_areas(objects, builder)

    assert node(builder, 'Btn')['_contentSize'] == {'__type__': 'cc.Size', 'width': 120, 'height': 64}
    assert_centered(node(builder, 'Btn'))
    assert effective['Btn'] == [120, 64, -52, 24]
    for name in ('Handle', 'Adornment'):
        old_x, old_y = original_positions[name]
        assert node(builder, name)['_trs']['array'][:2] == [old_x - 8, old_y + 16]
    assert node(builder, 'Icon')['_trs']['array'][:2] == original_positions['Icon']
    assert widget(builder, 'Adornment')['_right'] == old_adornment_widget['_right'] + 28
    assert widget(builder, 'Adornment')['_verticalCenter'] == old_adornment_widget['_verticalCenter'] + 16
    assert builder.visual_bindings['Handle']['itemEvents']['mappedTo'] == 'Btn'
    assert builder.visual_bindings['Btn']['handleHitArea']['hitRect'] == {
        'left': -52, 'bottom': -48, 'width': 120, 'height': 64}

    def hits(x, y):
        attrs = node(builder, 'Btn')
        w, h = (attrs['_contentSize'][field] for field in ('width', 'height'))
        ax, ay = (attrs['_anchorPoint'][axis] for axis in ('x', 'y'))
        # Sample the same points relative to the original button origin.
        px, py = attrs['_trs']['array'][:2]
        x += original_positions['Btn'][0] - px
        y += original_positions['Btn'][1] - py
        return 0 <= x + ax * w <= w and 0 <= y + ay * h <= h

    assert hits(-51, 0) and hits(67, -47)
    assert not hits(-53, 0) and not hits(69, 0) and not hits(0, 17)

    graph = symbolic_plan(objects, 'fixture')
    path = tmp_path / 'widget-refresh.prefab'
    call_json('prefab_tool', 'create', str(path), '--plan', '-', '--force', '--allow-unknown', request=graph)
    state = call_json('prefab_render', 'state', str(path), '--canvas-w', '400', '--canvas-h', '180')
    refreshed = compare_local_layout(dict(layout, buttonHitGeometry=effective), state)
    assert refreshed['ok'], refreshed
    assert inspect_layout_refresh(path, graph)['differences'] == []


@pytest.mark.parametrize('dummy,events', [('0', '512'), ('1', '0'), ('1', '256'), ('1', '2048')])
@pytest.mark.parametrize('kind', ['WndButton', 'WndCheckBox'])
def test_other_event_flags_do_not_replace_button_bounds(kind, dummy, events):
    sections = source(kind)
    sections['Btn']['DummyWnd'] = dummy
    sections['Handle']['EventID'] = events
    builder, objects = build(sections)

    assert bind_handle_hit_areas(objects, builder) == {}
    assert node(builder, 'Btn')['_contentSize']['width'] == 80
    assert all(objects[ref['__id__']]['__type__'] != 'cc.Button'
               for ref in node(builder, 'Handle')['_components'])


def test_root_button_uses_hit_center_even_when_bounds_exclude_its_old_pivot():
    sections = source()
    del sections['Root']
    del sections['Btn']['._Parent']
    sections['Handle'].update(Left='80', Top='50', Width='15', Height='20', EventID='0x200')
    builder, objects = build(sections, root='Btn')

    assert bind_handle_hit_areas(objects, builder) == {'Btn': [15, 20, 47.5, -40]}
    assert node(builder, 'Btn')['_trs']['array'][:2] == [47.5, -40]
    assert_centered(node(builder, 'Btn'))
    assert node(builder, 'Handle')['_trs']['array'][:2] == [0, 0]


@pytest.mark.parametrize('transform,hit_rect', [
    ({'PivotScaleX': '2', 'PivotScaleY': '0.5'}, (-112, -32, 240, 32)),
    ({'PivotX': '0.25', 'PivotScaleX': '-1'}, (-112, -48, 120, 64)),
    ({'PivotRotate': '1.5707963'}, (-24, -76, 64, 120)),
])
def test_axis_aligned_handle_transform_uses_transformed_hit_bounds(transform, hit_rect):
    sections = source()
    sections['Handle'].update(transform)
    builder, objects = build(sections)
    transforms = {name: node(builder, name)['_trs']['array'].copy()
                  for name in ('Btn', 'Handle', 'Icon')}

    bind_handle_hit_areas(objects, builder)

    hit = builder.visual_bindings['Btn']['handleHitArea']['hitRect']
    assert tuple(hit.values()) == pytest.approx(hit_rect)
    assert_centered(node(builder, 'Btn'))
    left, bottom, width, height = hit_rect
    dx, dy = left + width / 2, bottom + height / 2
    for name, sign in [('Btn', 1), ('Handle', -1), ('Icon', 0)]:
        old = transforms[name]
        expected = [old[0] + sign * dx, old[1] + sign * dy, *old[2:]]
        assert node(builder, name)['_trs']['array'] == pytest.approx(expected)


def test_rotated_scaled_button_translates_hit_center_in_parent_space_only():
    sections = source()
    sections['Btn'].update(PivotX='0.25', PivotY='0.75', PivotRotate='1.5707963267948966',
                           PivotScaleX='2', PivotScaleY='0.5')
    builder, objects = build(sections)
    effective = bind_handle_hit_areas(objects, builder)

    assert_centered(node(builder, 'Btn'))
    # The local offset (28, -6) becomes (-3, -56) after scaling and clockwise rotation.
    assert effective['Btn'] == pytest.approx([120, 64, -83, -26])
    assert node(builder, 'Handle')['_trs']['array'][:2] == [0, 0]
    image = next(o for o in objects if o.get('_name') == 'Image_Bg')
    assert image['_trs']['array'][:2] == [-8, 16]


def test_nested_button_and_descendant_widget_keep_their_design_offsets():
    sections = source()
    sections['Nested'] = {**sections['Btn'], '._Parent': 'Btn', 'Left': '16', 'Top': '1'}
    sections['NestedHandle'] = {**sections['Handle'], '._Parent': 'Nested', 'Left': '10',
                                'Top': '-1', 'Width': '90', 'Height': '44'}
    builder, objects = build(sections)
    alignment = widget(builder, 'Nested')
    alignment.update(_target={'__id__': builder.node_ids['NestedHandle']},
                     _descendantBaseline={'x': 10, 'y': 5, 'width': 80, 'height': 40})
    # Binding the child first must still report its final parent-relative center.
    sections.move_to_end('Handle')
    effective = bind_handle_hit_areas(objects, builder)

    assert_centered(node(builder, 'Nested'))
    assert effective['Nested'] == [90, 44, 23, 14]
    assert alignment['_descendantBaseline'] == {'x': 17, 'y': 20, 'width': 90, 'height': 44}
    assert node(builder, 'NestedHandle')['_trs']['array'][:2] == [0, 0]


def test_unexportable_center_shift_keeps_original_node_and_children():
    builder, objects = build(source())
    button = node(builder, 'Btn')
    button['_trs']['array'][7] = 1e38
    before = button['_trs']['array'].copy()
    assert bind_handle_hit_areas(objects, builder) == {}
    assert button['_contentSize']['width'] == 80 and button['_trs']['array'] == before
    assert node(builder, 'Handle')['_trs']['array'][:2] == [8, -16]
    assert '超出可导出范围' in builder.visual_bindings['Btn']['handleHitArea']['reason']


@pytest.mark.parametrize('changes,expected', [
    ({'PivotRotate': '0.5'}, '独立变换'), ({'Width': '0'}, '有效尺寸'),
    ({'LockShowAndHide': '1'}, '直属 Handle 隐藏'),
])
@pytest.mark.parametrize('kind', ['WndButton', 'WndCheckBox'])
def test_unrepresentable_handle_keeps_static_geometry_and_source_facts(kind, changes, expected):
    sections = source(kind)
    sections['Handle'].update(changes)
    builder, objects = build(sections)

    assert bind_handle_hit_areas(objects, builder) == {}
    assert node(builder, 'Btn')['_contentSize']['width'] == 80
    assert builder.visual_bindings['Handle']['itemEvents']['unsupportedMask'] & 512
    binding = builder.visual_bindings['Btn']['handleHitArea']
    assert not binding['mapped'] and binding['sourceHandles'] == {'Handle': 768}
    assert expected in binding['reason']
    assert any(w['code'] == 'button_handle_hit_area_static' for w in builder.report['warnings'])


def test_dummy_button_uses_handle_even_when_window_area_file_is_declared():
    sections = source()
    sections['Btn']['AreaFile'] = 'mask.bin'
    assets = {'hitAreas': {'mask.bin': {'polygon': [{'x': 0, 'y': 0}, {'x': 1, 'y': 0}, {'x': 0, 'y': 1}]}}}
    builder, objects = build(sections, assets=assets)

    bind_handle_hit_areas(objects, builder)
    bind_hit_areas(objects, builder)

    button = next(obj for obj in objects if obj.get('__type__') == 'cc.Button')
    assert not button.get('buttonHitPolygonEnabled')
    binding = builder.visual_bindings['Btn']
    assert binding['handleHitArea']['mapped']
    assert binding['hitArea']['source'] == 'mask.bin' and not binding['hitArea']['mapped']


def test_checkbox_with_multiple_event_areas_keeps_source_masks_and_original_size():
    sections = source('WndCheckBox')
    sections['Second'] = dict(sections['Handle'], EventID='512')
    builder, objects = build(sections)
    assert bind_handle_hit_areas(objects, builder) == {}
    binding = builder.visual_bindings['Btn']['handleHitArea']
    assert not binding['mapped'] and binding['sourceHandles'] == {'Handle': 768, 'Second': 512}
    assert node(builder, 'Btn')['_contentSize']['width'] == 80
    for name, mask in binding['sourceHandles'].items():
        assert builder.visual_bindings[name]['itemEvents']['unsupportedMask'] == mask


@pytest.mark.parametrize('event', ['256', '512'])
def test_checkbox_handle_keeps_sprite_on_its_original_rectangle_without_hd_extensions(event):
    sections = source('WndCheckBox')
    sections['Btn'].update(Image='button.png', Frame='0', ImageRelX='3', ImageWidth='17')
    sections['Handle']['EventID'] = event
    builder, objects = build(sections)
    toggle = next(o for o in objects if o['__type__'] == 'cc.Toggle')
    image = objects[toggle['_N$target']['__id__']]
    assert image['_parent'] == toggle['node']
    size, position = image['_contentSize'].copy(), image['_trs']['array'].copy()
    assert size['width'] == 17
    effective = bind_handle_hit_areas(objects, builder)
    if event == '512':
        assert effective['Btn'][:2] == [120, 64]
        position[0] -= 8
        position[1] += 16
    else:
        assert effective == {}
    assert image['_contentSize'] == size and image['_trs']['array'] == position


@pytest.mark.parametrize('kind', ['WndButton', 'WndCheckBox'])
def test_layout_controlled_button_keeps_original_footprint(kind):
    sections = source(kind)
    sections['Root'].update({'._WndType': 'WndContainer', 'ContainerType': '1'})
    builder, objects = build(sections)

    assert bind_handle_hit_areas(objects, builder) == {}
    assert node(builder, 'Btn')['_contentSize']['width'] == 80
    assert 'Layout' in builder.visual_bindings['Btn']['handleHitArea']['reason']


def test_widget_dependent_on_button_retains_relative_margins_and_original_size():
    sections = source()
    sections['Dependent'] = {'._WndType': 'WndWindow', '._Parent': 'Root', 'Left': '220', 'Width': '100', 'Height': '10'}
    builder, objects = build(sections)
    dependent = widget(builder, 'Dependent')
    button = {'__id__': builder.node_ids['Btn']}
    dependent.update(_target=button, _alignFlags=8, _left=1.5, _isAbsLeft=False,
                     sizeAnchorTarget=button, sizeAnchorWidth=True, sizeAnchorWidthOffset=20)

    bind_handle_hit_areas(objects, builder)

    assert dependent['_left'] == pytest.approx(1.1)
    assert dependent['sizeAnchorWidthOffset'] == -20
    assert dependent['_originalWidth'] == 100


def test_scaled_button_keeps_enabled_parent_widget_alignment():
    sections = source()
    sections['Btn'].update(AnchorDst='../', AnchorArgs='TOPLEFT,TOPLEFT,60,20')
    builder, objects = build(sections)
    node(builder, 'Btn')['_trs']['array'][7:9] = [-2, 1.5]
    alignment = widget(builder, 'Btn')
    alignment.update(_target={'__id__': builder.node_ids['Root']}, _enabled=True)

    bind_handle_hit_areas(objects, builder)

    assert alignment['_left'] == 4
    assert alignment['_top'] == 26
    anchor = node(builder, 'Btn')['_anchorPoint']
    assert_centered(node(builder, 'Btn'))
    x, y = node(builder, 'Btn')['_trs']['array'][:2]
    assert -200 + alignment['_left'] + (1 - anchor['x']) * 120 * 2 == x == -76
    assert 90 - alignment['_top'] + (anchor['y'] - 1) * 64 * 1.5 == y == 16


def test_scaled_button_with_nonparent_widget_retains_static_layout():
    builder, objects = build(source())
    node(builder, 'Btn')['_trs']['array'][7] = 2
    widget(builder, 'Btn')['_target'] = {'__id__': builder.node_ids['Adornment']}

    assert bind_handle_hit_areas(objects, builder) == {}
    assert node(builder, 'Btn')['_contentSize']['width'] == 80
    assert '非直属父节点' in builder.visual_bindings['Btn']['handleHitArea']['reason']
