import pytest

from ini_to_prefab.core import add_position_widgets
from ini_to_prefab.planning import symbolic_plan
from ini_to_prefab.toolkit import call_json
from test_native_mapping import build


def scene(vertical=True, *, implicit=False, external_arrow=False, **overrides):
    bar_key = 'VerScrollBar' if vertical else 'HorScrollBar'
    prev, next_ = ('ScrollButtonUp', 'ScrollButtonDown') if vertical else ('ScrollButtonLeft', 'ScrollButtonRight')
    sections = {
        'Scroll': {'._WndType': 'WndScroll', '._Parent': 'Root', 'Width': '100', 'Height': '100',
                   'ScrollHandle': 'Content', bar_key: 'Track', prev: 'arrowprev', next_: 'ArrowNext',
                   'SetpSize': '20'},
        'Content': {'._WndType': 'Handle', '._Parent': 'Scroll',
                    'Width': '100' if vertical else '200', 'Height': '200' if vertical else '100'},
        'Track': {'._WndType': 'WndNewScrollBar', '._Parent': 'Scroll',
                  'Width': '14' if vertical else '100', 'Height': '100' if vertical else '14',
                  'Type': '1' if vertical else '0', 'PageStepCount': '5' if vertical else '10'},
        'Thumb': {'._WndType': 'WndButton', '._Parent': 'Track',
                  'Width': '12' if vertical else '30', 'Height': '30' if vertical else '12'},
        'ArrowContainer': {'._WndType': 'WndWindow', '._Parent': 'Track'},
        'ArrowPrev': {'._WndType': 'WndButton', '._Parent': 'ArrowContainer', 'Width': '14', 'Height': '14'},
        'ArrowNext': {'._WndType': 'WndButton', '._Parent': 'Scroll' if external_arrow else 'ArrowContainer',
                      'Width': '14', 'Height': '14'},
    }
    if not implicit:
        sections['Track']['SlideBtn'] = 'Thumb'
    for name, fields in overrides.items():
        sections.setdefault(name, {}).update(fields)
    return sections


def build_hd(sections, *, layout_arrangement=False, **kwargs):
    return build(sections, visual_assets={
        'hdCapabilities': {'interactiveScrollbar': True, 'layoutArrangement': layout_arrangement},
        'fonts': {}, 'images': {},
    }, **kwargs)


def inset_scene(content_overrides=None):
    return scene(
        external_arrow=True,
        Scroll={'Width': '103', 'Height': '194', 'ScrollHandle': '', 'ScrollContainer': 'Content'},
        Content={'._WndType': 'WndContainer', 'ContainerType': '1', 'Top': '7', 'Width': '103',
                 'Height': '175', **(content_overrides or {})},
        Track={'Left': '98', 'Top': '8', 'Width': '2', 'Height': '169'},
        Thumb={'Left': '-3', 'Width': '7'},
        Row={'._WndType': 'WndWindow', '._Parent': 'Content', 'Width': '121', 'Height': '35'},
    )


@pytest.mark.parametrize(('base_top', 'base_bottom'), [(0, 0), (3, 4)])
def test_inset_window_container_keeps_initial_row_position_and_binds_scrollbar(base_top, base_bottom):
    sections = inset_scene({'PaddingTop': str(base_top), 'PaddingBottom': str(base_bottom)})
    baseline, before, _ = build(sections)
    builder, objects, report = build_hd(sections, layout_arrangement=True,
                                        lua_referenced_sections={'ArrowNext'})
    scroll_id, content_id = (builder.node_ids[name] for name in ('Scroll', 'Content'))
    content = objects[content_id]
    row = objects[builder.node_ids['Row']]
    source_content = before[baseline.node_ids['Content']]
    source_row = before[baseline.node_ids['Row']]
    layout = next(o for o in objects if o['__type__'] == 'cc.Layout')
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    bar = objects[scroll['_N$verticalScrollBar']['__id__']]

    assert content['_parent'] == {'__id__': scroll_id}
    assert row['_parent'] == {'__id__': content_id}
    assert content['_contentSize'] == layout['_layoutSize'] == objects[scroll_id]['_contentSize']
    assert content['_trs']['array'][:2] == [0, 0]
    assert row['_trs']['array'][1] == source_row['_trs']['array'][1] + source_content['_trs']['array'][1]
    assert (layout['_N$paddingTop'], layout['_N$paddingBottom']) == (base_top + 7, base_bottom + 12)
    assert (layout['_resize'], layout['_N$layoutType']) == (0, 3)
    assert layout['_N$startAxis'] == 1
    arrangement = builder.visual_bindings['Content']['layoutArrangement']
    assert arrangement['target']['start_axis'] == 1
    assert arrangement['padding']['PaddingTop'] == base_top + 7
    assert arrangement['padding']['PaddingBottom'] == base_bottom + 12
    assert scroll['content'] == scroll['_N$content'] == {'__id__': content_id}
    assert scroll['showScrollBar'] and scroll['vertical'] and not scroll['horizontal']
    assert not scroll['cancelInnerEvents']
    assert bar['__type__'] == 'cc.Scrollbar' and bar['fixedHandleLength']
    assert objects[bar['handleButton']['__id__']]['node'] == {'__id__': builder.node_ids['Thumb']}
    assert 'decrementButton' in bar
    next_id = builder.node_ids['ArrowNext']
    assert objects[bar['incrementButton']['__id__']]['node'] == {'__id__': next_id}
    assert objects[next_id]['_parent'] == {'__id__': builder.node_ids['Track']}
    source_position = before[baseline.node_ids['ArrowNext']]['_trs']['array'][:2]
    arrow_position = objects[next_id]['_trs']['array'][:2]
    track_position = objects[builder.node_ids['Track']]['_trs']['array'][:2]
    assert [a + b for a, b in zip(arrow_position, track_position)] == source_position
    binding = builder.visual_bindings['Track']['nativeScrollbar']
    assert binding['contentPadding'] == {'top': 7, 'bottom': 12, 'sourceHeight': 175, 'targetHeight': 194}
    assert binding['contentStartAxis'] == 'VERTICAL'
    assert binding['references']['incrementButton'] == 'ArrowNext'
    assert binding['reparentedArrows'] == [{'node': 'ArrowNext', 'sourceParent': 'Scroll', 'targetParent': 'Track'}]
    assert any(w['code'] == 'native_scrollbar_partial' and w['node'] == 'Track' for w in report['warnings'])
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])


@pytest.mark.parametrize(('row_widths', 'start_axis'), [([121] * 5, 1), ([35, 35], 0), ([121] * 6, 0)],
                         ids=['single-column', 'multiple-columns', 'exceeds-column-height'])
def test_inset_grid_switches_axis_only_for_oversized_rows_that_fit_in_one_column(row_widths, start_axis):
    sections = inset_scene()
    sections['Row']['Width'] = str(row_widths[0])
    for index, width in enumerate(row_widths[1:], start=1):
        sections[f'Row{index}'] = dict(sections['Row'], Width=str(width))
    _, objects, _ = build_hd(sections, layout_arrangement=True)
    layout, = [obj for obj in objects if obj['__type__'] == 'cc.Layout']
    assert layout['_N$startAxis'] == start_axis
    content = objects[layout['node']['__id__']]
    assert layout['_resize'] == (0 if start_axis else 1)
    assert content['_anchorPoint']['y'] == (0.5 if start_axis else 1)


@pytest.mark.parametrize('content_overrides', [{'ContainerType': '0'}, {'Width': '102'}, {'Height': '188'}],
                         ids=['without-layout', 'different-cross-width', 'extends-beyond-viewport'])
def test_unsupported_inset_window_container_keeps_source_geometry(content_overrides):
    builder, objects, report = build_hd(inset_scene(content_overrides), layout_arrangement=True)
    content = objects[builder.node_ids['Content']]
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    source_height = int(content_overrides.get('Height', '175'))
    assert content['_contentSize']['height'] == source_height
    assert content['_trs']['array'][1] + (1 - content['_anchorPoint']['y']) * source_height == 194 / 2 - 7
    assert objects[scroll['_N$verticalScrollBar']['__id__']]['node'] == {'__id__': builder.node_ids['Track']}
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])


@pytest.mark.parametrize(('vertical', 'implicit', 'step'), [(True, False, 20), (False, True, 10)])
def test_binds_buttons_and_native_units_in_both_directions(tmp_path, vertical, implicit, step):
    builder, objects, report = build_hd(scene(vertical, implicit=implicit))
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    axis = 'vertical' if vertical else 'horizontal'
    assert scroll[axis] and scroll['showScrollBar']
    assert not scroll['horizontal' if vertical else 'vertical']
    assert scroll['_N$' + axis + 'ScrollBar'] == {'__id__': objects.index(track)}
    assert track['node'] == {'__id__': builder.node_ids['Track']}
    assert track['_scrollView'] == {'__id__': objects.index(scroll)}
    assert track['_N$direction'] == int(vertical)
    assert track['fixedHandleLength'] and not track['enableAutoHide']
    assert track['scrollStep'] == track['wheelScrollStep'] == step
    for field, name in [('handleButton', 'Thumb'), ('decrementButton', 'ArrowPrev'), ('incrementButton', 'ArrowNext')]:
        button = objects[track[field]['__id__']]
        assert button['__type__'] == 'cc.Button' and button['node'] == {'__id__': builder.node_ids[name]}
    bindings = builder.visual_bindings['Track']['nativeScrollbar']
    assert bindings['interactionMapped'] and bindings['thumb'] == 'Thumb'
    assert bindings['references'] == {'handleButton': 'Thumb', 'decrementButton': 'ArrowContainer/ArrowPrev',
                                      'incrementButton': 'ArrowContainer/ArrowNext'}
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])
    path = tmp_path / 'hd-scroll.prefab'
    call_json('prefab_tool', 'create', path, '--force', '--allow-unknown', '--plan', '-',
              request=symbolic_plan(objects, 'hd-scrollbar'))
    assert call_json('prefab_tool', 'validate', path, '--force')['errors'] == 0


@pytest.mark.parametrize(('vertical', 'custom_image'), [(True, False), (False, False), (True, True)])
def test_auto_sized_thumb_image_follows_the_button_in_creator(vertical, custom_image):
    thumb = {'Image': 'thumb.png', 'Width': '14' if vertical else '50',
             'Height': '50' if vertical else '14'}
    if custom_image:
        thumb['ImageWidth'] = '12'
    sections = scene(vertical, Track={'AutoResizeSlideButton': '1'}, Thumb=thumb)
    builder, objects, report = build_hd(sections)
    scrollbar, = [o for o in objects if o['__type__'] == 'cc.Scrollbar']
    assert not scrollbar['fixedHandleLength']
    button = objects[scrollbar['handleButton']['__id__']]
    image = objects[button['_N$target']['__id__']]
    assert image['_name'] == 'Image_Bg'
    widgets = [objects[r['__id__']] for r in image['_components']
               if objects[r['__id__']]['__type__'] == 'cc.Widget']
    if custom_image:
        assert not widgets
    else:
        widget, = widgets
        assert widget['alignMode'] == 2 and widget['_target'] == button['node']
        assert widget['_alignFlags'] == (5 if vertical else 40)
        for edge in ('_top', '_bottom', '_left', '_right'):
            assert widget[edge] == 0
        assert image['_contentSize'] == objects[builder.node_ids['Thumb']]['_contentSize']
    assert any(w['code'] == 'native_scrollbar_partial' and any('只应用初始 Widget' in text for text in w['limitations'])
               for w in report['warnings']) is (not custom_image)


@pytest.mark.parametrize('vertical', [True, False])
def test_scroll_sibling_arrow_moves_onto_track_at_same_position(vertical):
    sections = scene(vertical, external_arrow=True, Track={'Left': '7', 'Top': '9'},
                     ArrowNext={'Left': '75', 'Top': '80', 'Width': '12', 'Height': '10'})
    builder, objects, report = build_hd(sections)
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    arrow_id = builder.node_ids['ArrowNext']
    track_id = builder.node_ids['Track']
    arrow = objects[arrow_id]
    track_node = objects[track_id]
    assert objects[track['incrementButton']['__id__']]['node'] == {'__id__': arrow_id}
    assert arrow['_parent'] == {'__id__': track_id}
    assert {'__id__': arrow_id} in track_node['_children']
    assert {'__id__': arrow_id} not in objects[builder.node_ids['Scroll']]['_children']
    arrow_xy = arrow['_trs']['array'][:2]
    bar_xy = track_node['_trs']['array'][:2]
    assert [a + b for a, b in zip(arrow_xy, bar_xy)] == [31, -35]
    assert [arrow['_contentSize'][axis] for axis in ('width', 'height')] == [12, 10]
    assert arrow['_active'] is True

    add_position_widgets(objects, builder.sections, 'Root', report)
    widget = next(objects[ref['__id__']] for ref in arrow['_components']
                  if objects[ref['__id__']]['__type__'] == 'cc.Widget')
    assert widget['_target'] == {'__id__': track_id}
    assert (widget['_left'], widget['_top']) == (75 - 7, 80 - 9)
    binding = builder.visual_bindings['Track']['nativeScrollbar']
    assert binding['references']['incrementButton'] == 'ArrowNext'
    assert binding['reparentedArrows'] == [{'node': 'ArrowNext', 'sourceParent': 'Scroll', 'targetParent': 'Track'}]


@pytest.mark.parametrize('vertical', [True, False])
@pytest.mark.parametrize('extent', ['80', '200'])
def test_hidden_track_accepts_both_declared_sibling_arrows(vertical, extent):
    sections = scene(vertical, external_arrow=True, Track={'LockShowAndHide': '1'},
                     Content={'Height' if vertical else 'Width': extent},
                     ArrowPrev={'._Parent': 'Scroll', 'Width': '0', 'Height': '0'})
    builder, objects, _ = build_hd(sections)
    bar = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    track = objects[builder.node_ids['Track']]
    assert not track['_active']
    for field, name in [('decrementButton', 'ArrowPrev'), ('incrementButton', 'ArrowNext')]:
        ref = {'__id__': builder.node_ids[name]}
        assert objects[bar[field]['__id__']]['node'] == ref
        assert objects[ref['__id__']]['_parent'] == bar['node']
        assert objects[ref['__id__']]['_active']
        assert track['_children'].count(ref) == 1
        assert ref not in objects[builder.node_ids['Scroll']]['_children']


def test_sibling_arrow_compensates_for_track_scale():
    builder, objects, _ = build_hd(scene(external_arrow=True, Track={'PivotScaleX': '2'},
                                         ArrowNext={'Left': '75', 'Width': '12', 'PivotScaleX': '3'}))
    arrow = objects[builder.node_ids['ArrowNext']]
    track = objects[builder.node_ids['Track']]
    assert arrow['_parent'] == {'__id__': builder.node_ids['Track']}
    parent, local = track['_trs']['array'], arrow['_trs']['array']
    assert parent[0] + parent[7] * local[0] == pytest.approx(31)
    assert parent[7] * local[7] == pytest.approx(3)


def test_collapsed_track_still_binds_sibling_arrow_and_reports_position_limit():
    builder, objects, _ = build_hd(scene(external_arrow=True, Track={'PivotScaleX': '0'}))
    binding = builder.visual_bindings['Track']['nativeScrollbar']
    assert binding['references']['incrementButton'] == 'ArrowNext'
    assert objects[builder.node_ids['ArrowNext']]['_parent'] == {'__id__': builder.node_ids['Track']}
    assert any('ArrowNext' in s and '不可逆' in s for s in binding['limitations'])


def test_scroll_moved_arrow_preserves_an_authored_viewport_anchor():
    builder, objects, _ = build_hd(scene(external_arrow=True, ArrowNext={
        'Left': '75', 'Top': '80', 'AnchorDst': 'Scroll', 'AnchorArgs': 'LEFT,TOP,75,80',
    }))
    arrow_id = builder.node_ids['ArrowNext']
    widget = next(obj for obj in objects if obj['__type__'] == 'cc.Widget' and obj['node'] == {'__id__': arrow_id})
    assert objects[arrow_id]['_parent'] == {'__id__': builder.node_ids['Track']}
    assert widget['_target'] == {'__id__': builder.node_ids['Scroll']}
    assert (widget['_left'], widget['_top']) == (75, 80)


def test_empty_source_scroll_arrow_keeps_geometry_and_reports_empty_hit_area():
    builder, objects, _ = build_hd(scene(external_arrow=True, ArrowNext={'Width': '0', 'Height': '0'}))
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    arrow = objects[builder.node_ids['ArrowNext']]
    assert 'incrementButton' in track
    assert arrow['_contentSize']['width'] == arrow['_contentSize']['height'] == 0
    assert any('ArrowNext' in row and 'empty hit area' in row
               for row in builder.visual_bindings['Track']['nativeScrollbar']['limitations'])


def test_scroll_arrow_in_other_branch_preserves_hierarchy_and_reports_projection():
    builder, objects, report = build_hd(scene(ArrowNext={'._Parent': 'OtherBranch'},
        OtherBranch={'._WndType': 'WndWindow', '._Parent': 'Scroll'}))
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    assert 'decrementButton' in track and 'incrementButton' not in track
    arrow = objects[builder.node_ids['ArrowNext']]
    assert arrow['_parent'] == {'__id__': builder.node_ids['OtherBranch']}
    limitations = builder.visual_bindings['Track']['nativeScrollbar']['limitations']
    assert any('ArrowNext' in s and 'outside' in s for s in limitations)
    assert any(w['code'] == 'native_scrollbar_partial' for w in report['warnings'])


def test_scroll_arrow_with_lua_referenced_descendant_moves_to_track():
    builder, objects, _ = build_hd(scene(external_arrow=True,
        ArrowLabel={'._WndType': 'Text', '._Parent': 'ArrowNext'}), lua_referenced_sections={'ArrowLabel'})
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    arrow_id, label_id = (builder.node_ids[name] for name in ('ArrowNext', 'ArrowLabel'))
    assert objects[track['incrementButton']['__id__']]['node'] == {'__id__': arrow_id}
    assert objects[arrow_id]['_parent'] == {'__id__': builder.node_ids['Track']}
    assert objects[label_id]['_parent'] == {'__id__': arrow_id}
    binding = builder.visual_bindings['Track']['nativeScrollbar']
    assert binding['references']['incrementButton'] == 'ArrowNext'


def test_locked_scroll_arrow_is_bound_and_stays_hidden():
    builder, objects, _ = build_hd(scene(external_arrow=True, ArrowNext={'LockShowAndHide': '1'}))
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    arrow = objects[builder.node_ids['ArrowNext']]
    assert objects[track['incrementButton']['__id__']]['node'] == {'__id__': builder.node_ids['ArrowNext']}
    assert arrow['_active'] is False
    assert arrow['_parent'] == {'__id__': builder.node_ids['Track']}


def test_stale_slidebtn_preserves_the_unique_direct_runtime_thumb():
    builder, objects, report = build_hd(scene(Track={'SlideBtn': 'Others'}))
    track, = (obj for obj in objects if obj['__type__'] == 'cc.Scrollbar')
    assert objects[track['handleButton']['__id__']]['node'] == {'__id__': builder.node_ids['Thumb']}
    binding = builder.visual_bindings['Track']['nativeScrollbar']
    assert binding['sourceSlideBtn'] == 'Others'
    assert any(w['code'] == 'native_scrollbar_partial' and
               any('SlideBtn=Others' in message for message in w['limitations'])
               for w in report['warnings'])


@pytest.mark.parametrize('locked_arrow', [False, True])
def test_no_overflow_scroll_controls_use_visibility_before_hidden_probe(locked_arrow):
    hidden = ('Track', 'ArrowPrev', 'ArrowNext')
    sections = scene(external_arrow=True, Content={'Height': '80'},
                     ArrowNext={'LockShowAndHide': str(int(locked_arrow))})
    facts = {
        'nodes': {name: {'status': 'runtime-unknown',
                         'visibility': {'paintEligible': True, 'blockingAncestor': None}}
                  for name in ('Root', *sections)},
        'snapshots': [{'nodes': [
            {'name': name, 'visibility': {
                'paintEligible': False, 'blockingAncestor': name, 'reason': 'hidden-state',
            }}
            for name in hidden
        ]}],
        'clipOwners': [],
    }
    builder, objects, _ = build_hd(sections, layout_facts=facts)
    assert all(objects[builder.node_ids[name]]['_active'] for name in ('Track', 'ArrowPrev'))
    assert objects[builder.node_ids['ArrowNext']]['_active'] is not locked_arrow
    assert any(obj['__type__'] == 'cc.Scrollbar' for obj in objects)


@pytest.mark.parametrize('overrides', [
    {'Scroll': {'ScrollButtonDown': ''}}, {'ArrowNext': {'._WndType': 'Image'}},
    {'Track': {'Type': '0'}}, {'Track': {'._Parent': 'Content'}},
    {'Scroll': {'ScrollHandle': 'Track'}}, {'Scroll': {'ScrollHandle': ''}},
    {'ExtraThumb': {'._WndType': 'WndButton', '._Parent': 'Track'}},
    {'Track': {'LockShowAndHide': '1'}}, {'Thumb': {'PivotScaleX': '.8'}},
    {'Track': {'Alpha': '0'}}, {'ExtraTrack': {'._WndType': 'WndNewScrollBar', '._Parent': 'Scroll', 'Type': '1'}},
])
def test_bind_resolvable_references_independently(overrides):
    builder, objects, report = build_hd(scene(**overrides))
    scroll, = [o for o in objects if o['__type__'] == 'cc.ScrollView']
    bar = objects[scroll['_N$verticalScrollBar']['__id__']]
    assert scroll['_enabled'] and scroll['vertical'] and not scroll['horizontal']
    assert scroll['content'] == {'__id__': builder.node_ids['Content']}
    assert bar['node'] == {'__id__': builder.node_ids['Track']}
    assert objects[bar['node']['__id__']]['_parent'] == scroll['node']
    thumb = 'ExtraThumb' if 'ExtraThumb' in overrides else 'Thumb'
    assert objects[bar['handleButton']['__id__']]['node'] == {'__id__': builder.node_ids[thumb]}
    assert 'decrementButton' in bar
    missing_next = overrides.get('Scroll', {}).get('ScrollButtonDown') == '' or 'ArrowNext' in overrides
    assert ('incrementButton' in bar) is not missing_next
    hidden = 'LockShowAndHide' in overrides.get('Track', {})
    transparent = 'Alpha' in overrides.get('Track', {})
    assert scroll['showScrollBar'] is not (hidden or transparent)
    assert (bar['wheelScrollStep'] == 0) is (hidden or transparent)
    assert objects[builder.node_ids['Track']]['_active'] is not hidden
    if transparent:
        assert bar['_opacity'] == objects[builder.node_ids['Track']]['_opacity'] == 0
    assert not any(w['code'] == 'native_scrollbar_unmapped' for w in report['warnings'])


def test_missing_thumb_preserves_track_reference_and_optional_buttons():
    sections = scene()
    del sections['Thumb']
    b, objects, report = build_hd(sections)
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    bar = objects[scroll['_N$verticalScrollBar']['__id__']]
    assert bar['node'] == {'__id__': b.node_ids['Track']} and not bar['_enabled']
    assert 'handleButton' not in bar and 'decrementButton' in bar and 'incrementButton' in bar
    assert scroll['vertical'] and scroll['content'] == {'__id__': b.node_ids['Content']}
    assert any(w['code'] == 'native_scrollbar_partial' for w in report['warnings'])


def test_shared_track_binds_its_actual_owner_and_keeps_other_view():
    sections = scene(OtherScroll={'._WndType': 'WndScroll', '._Parent': 'Root', 'VerScrollBar': 'Track'})
    b, objects, report = build_hd(sections)
    views = {o['node']['__id__']: o for o in objects if o['__type__'] == 'cc.ScrollView'}
    assert views[b.node_ids['Scroll']]['_N$verticalScrollBar']
    other = views[b.node_ids['OtherScroll']]
    assert other['vertical'] and '_N$verticalScrollBar' not in other
    assert objects[other['content']['__id__']]['_parent'] == other['node']
    assert [w['scroll'] for w in report['warnings'] if w['code'] == 'native_scrollbar_unmapped'] == ['OtherScroll']


def test_two_axes_claiming_one_track_keep_both_scroll_directions():
    b, objects, report = build_hd(scene(Scroll={'HorScrollBar': 'track'}, Track={'Type': '0'}))
    view = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    assert view['horizontal'] and view['vertical'] and '_N$verticalScrollBar' not in view
    assert objects[view['_N$horizontalScrollBar']['__id__']]['node'] == {'__id__': b.node_ids['Track']}
    assert [w['direction'] for w in report['warnings'] if w['code'] == 'native_scrollbar_unmapped'] == ['vertical']


def test_track_lift_preserves_position_scale_and_inherited_visibility():
    sections = scene(Wrapper={'._WndType': 'WndWindow', '._Parent': 'Scroll', 'Width': '50', 'Height': '60',
                              'PivotScaleX': '2', 'Alpha': '128', 'LockShowAndHide': '1'},
                     Track={'._Parent': 'Wrapper', 'Left': '3', 'Alpha': '128'})
    old, before, _ = build(sections)
    b, objects, _ = build_hd(sections)
    track = objects[b.node_ids['Track']]
    wrapper_trs = before[old.node_ids['Wrapper']]['_trs']['array']
    source_trs = before[old.node_ids['Track']]['_trs']['array']
    scroll, = [obj for obj in objects if obj['__type__'] == 'cc.ScrollView']
    assert track['_parent'] == scroll['node']
    assert objects[scroll['node']['__id__']]['_parent'] == {'__id__': b.node_ids['Scroll']}
    assert objects[b.node_ids['Wrapper']]['_parent'] == {'__id__': b.node_ids['Scroll']}
    assert track['_trs']['array'][0] == pytest.approx(wrapper_trs[0] + wrapper_trs[7] * source_trs[0])
    assert track['_trs']['array'][7] == pytest.approx(wrapper_trs[7] * source_trs[7])
    assert not track['_active'] and track['_opacity'] == 64


def test_shared_direction_button_is_not_attached_to_either_axis():
    sections = scene(
        Scroll={'HorScrollBar': 'TrackH', 'ScrollButtonLeft': 'ArrowPrev',
                'ScrollButtonRight': 'ArrowRight'},
        Content={'Width': '200'},
        TrackH={'._WndType': 'WndNewScrollBar', '._Parent': 'Scroll', 'Width': '100', 'Height': '14'},
        ThumbH={'._WndType': 'WndButton', '._Parent': 'TrackH', 'Width': '30', 'Height': '12'},
        RightContainer={'._WndType': 'WndWindow', '._Parent': 'TrackH'},
        ArrowRight={'._WndType': 'WndButton', '._Parent': 'RightContainer', 'Width': '14', 'Height': '14'},
    )
    builder, objects, report = build_hd(sections)
    scroll = next(o for o in objects if o['__type__'] == 'cc.ScrollView')
    assert scroll['vertical'] and scroll['horizontal']
    tracks = [obj for obj in objects if obj['__type__'] == 'cc.Scrollbar']
    assert len(tracks) == 2
    assert all('decrementButton' not in track and 'incrementButton' in track for track in tracks)
    assert all(any('shared' in row for row in builder.visual_bindings[name]['nativeScrollbar']['limitations'])
               for name in ('Track', 'TrackH'))


def test_arrow_disabled_in_source_keeps_binding_and_disabled_state():
    _, objects, report = build_hd(scene(ArrowNext={'ButtonDisable': '1'}))
    bar = next(obj for obj in objects if obj['__type__'] == 'cc.Scrollbar')
    assert 'decrementButton' in bar and 'incrementButton' in bar
    assert objects[bar['incrementButton']['__id__']]['_N$interactable'] is False
    assert any('Button.interactable' in reason
               for w in report['warnings'] if w['code'] == 'native_scrollbar_partial'
               for reason in w['limitations'])
