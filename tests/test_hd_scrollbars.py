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


def build_hd(sections, **kwargs):
    return build(sections, visual_assets={
        'hdCapabilities': {'interactiveScrollbar': True}, 'fonts': {}, 'images': {},
    }, **kwargs)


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


def test_scroll_arrow_with_lua_referenced_descendant_preserves_path():
    builder, objects, _ = build_hd(scene(external_arrow=True,
        ArrowLabel={'._WndType': 'Text', '._Parent': 'ArrowNext'}), lua_referenced_sections={'ArrowLabel'})
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    assert 'incrementButton' not in track
    assert objects[builder.node_ids['ArrowNext']]['_parent'] == {'__id__': builder.node_ids['Scroll']}
    assert any('ArrowNext' in row and 'Lua reference' in row
               for row in builder.visual_bindings['Track']['nativeScrollbar']['limitations'])


def test_locked_scroll_arrow_stays_hidden_at_its_source_path():
    builder, objects, _ = build_hd(scene(external_arrow=True, ArrowNext={'LockShowAndHide': '1'}))
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    arrow = objects[builder.node_ids['ArrowNext']]
    assert 'incrementButton' not in track
    assert arrow['_active'] is False
    assert arrow['_parent'] == {'__id__': builder.node_ids['Scroll']}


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


@pytest.mark.parametrize(('overrides', 'cause'), [
    ({'Scroll': {'ScrollButtonDown': ''}}, 'both direction buttons'),
    ({'ArrowNext': {'._WndType': 'Image'}}, 'not a WndButton'),
    ({'Track': {'Type': '0'}}, 'axis differs'),
    ({'Track': {'._Parent': 'Content'}}, 'direct WndNewScrollBar'),
    ({'Scroll': {'ScrollHandle': 'Track'}}, 'source handle or container type'),
    ({'ExtraThumb': {'._WndType': 'WndButton', '._Parent': 'Track'}}, 'unambiguous direct WndButton'),
    ({'Track': {'LockShowAndHide': '1'}}, 'locked source visibility'),
])
def test_invalid_source_relations_keep_static_scroll_tree(overrides, cause):
    builder, objects, report = build_hd(scene(**overrides))
    assert not any(o['__type__'] == 'cc.Scrollbar' for o in objects)
    assert not next(o for o in objects if o['__type__'] == 'cc.ScrollView')['showScrollBar']
    assert 'nativeScrollbar' not in builder.visual_bindings.get('Track', {})
    assert any(w['code'] == 'native_scrollbar_unmapped' and cause in w['reason'] for w in report['warnings'])


def test_conflicting_declarations_do_not_let_first_owner_steal_track():
    sections = scene(OtherScroll={'._WndType': 'WndScroll', '._Parent': 'Root', 'VerScrollBar': 'Track'})
    _, objects, report = build_hd(sections)
    assert not any(obj['__type__'] == 'cc.Scrollbar' for obj in objects)
    assert {w['scroll'] for w in report['warnings'] if w['code'] == 'native_scrollbar_unmapped' and
            'multiple owners' in w['reason']} == {'Scroll', 'OtherScroll'}


def test_button_with_authored_scale_or_custom_content_geometry_preserves_static_fallback():
    _, objects, report = build_hd(scene(Thumb={'PivotScaleX': '.8'}))
    assert not any(obj['__type__'] == 'cc.Scrollbar' for obj in objects)
    assert any(w['code'] == 'native_scrollbar_unmapped' and 'transforms' in w['reason'] for w in report['warnings'])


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


def test_arrow_disabled_in_source_does_not_receive_a_native_touch_listener():
    _, objects, report = build_hd(scene(ArrowNext={'ButtonDisable': '1'}))
    bar = next(obj for obj in objects if obj['__type__'] == 'cc.Scrollbar')
    assert 'decrementButton' in bar and 'incrementButton' not in bar
    assert any('authored button disabled state' in reason
               for w in report['warnings'] if w['code'] == 'native_scrollbar_partial'
               for reason in w['limitations'])
