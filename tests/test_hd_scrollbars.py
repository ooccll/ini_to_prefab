import pytest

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


def build_hd(sections):
    return build(sections, visual_assets={
        'hdCapabilities': {'interactiveScrollbar': True}, 'fonts': {}, 'images': {},
    })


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


def test_scroll_arrow_outside_track_preserves_hierarchy_and_reports_projection():
    builder, objects, report = build_hd(scene(external_arrow=True))
    track = next(o for o in objects if o['__type__'] == 'cc.Scrollbar')
    assert 'decrementButton' in track and 'incrementButton' not in track
    arrow = objects[builder.node_ids['ArrowNext']]
    assert arrow['_parent'] == {'__id__': builder.node_ids['Scroll']}
    limitations = builder.visual_bindings['Track']['nativeScrollbar']['limitations']
    assert any('ArrowNext' in s and 'outside' in s for s in limitations)
    assert any(w['code'] == 'native_scrollbar_partial' for w in report['warnings'])


@pytest.mark.parametrize(('overrides', 'cause'), [
    ({'Scroll': {'ScrollButtonDown': ''}}, 'both direction buttons'),
    ({'ArrowNext': {'._WndType': 'Image'}}, 'not a WndButton'),
    ({'Track': {'SlideBtn': 'Others'}}, 'unambiguous direct WndButton'),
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
