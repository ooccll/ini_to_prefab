from types import SimpleNamespace

import pytest

from ini_to_prefab.core import _size, _trs, _vec2
from ini_to_prefab.hd_scroll_motion import scrollbar_motion


def _node(width, height, x=0, y=0):
    return {'_contentSize': _size(width, height), '_trs': _trs(x, y),
            '_anchorPoint': _vec2(.5, .5), '_opacity': 255, '_components': []}


def _test_bar(vertical=True, extent=230, track_length=100, handle_length=20,
              alternate_cross=0, owner=None, wire=None):
    sections = {'Scroll': {'._WndType': 'WndScroll', **(owner or {})},
                'Bar': {'._WndType': 'WndNewScrollBar', **(wire or {})},
                'Thumb': {'._WndType': 'WndButton'}}
    if vertical:
        bar = _node(10, track_length)
        thumb = _node(10, handle_length, alternate_cross, (track_length - handle_length) / 2)
        content = _node(100, extent, 0, (100 - extent) / 2)
    else:
        bar = _node(track_length, 10)
        thumb = _node(handle_length, 10, (handle_length - track_length) / 2, alternate_cross)
        content = _node(extent, 100, (extent - 100) / 2)
    return SimpleNamespace(objects=[_node(100, 100), bar, thumb, content], sections=sections)


def _motion(builder, vertical):
    return scrollbar_motion(builder, 'Scroll', 'Bar', 'Thumb', vertical=vertical,
                            owner_id=0, bar_id=1, thumb_id=2, content_id=3)


@pytest.mark.parametrize('vertical,step', [(True, 13), (False, 10)])
def test_fixed_handle_preserves_cross_axis_and_uses_owner_step(vertical, step):
    builder = _test_bar(vertical, alternate_cross=2,
                        owner={'SetpSize': '13', 'ScrollButtonDown': 'Down', 'ScrollButtonRight': 'Right'},
                        wire={'PageStepCount': '8', 'StepCount': '11', 'AutoHideSlideButton': '1'})
    attrs, limits = _motion(builder, vertical)
    assert attrs['fixedHandleLength']
    assert attrs['scrollStep'] == attrs['wheelScrollStep'] == step
    assert not attrs['enableAutoHide']
    assert any('整数步' in reason for reason in limits)
    assert any('按住连发' in reason for reason in limits)
    assert any('PageStepCount' in reason for reason in limits)


def test_auto_size_reports_ratio_and_cross_axis_differences():
    eps = _test_bar(extent=200, handle_length=50, wire={'AutoResizeSlideButton': '1', 'PageStepCount': '10'})
    attrs, limits = _motion(eps, True)
    assert not attrs['fixedHandleLength']
    assert not any('PageStepCount' in reason for reason in limits)
    eps.objects[2]['_trs']['array'][0] += 2
    assert any('居中' in reason for reason in _motion(eps, True)[1])
    mismatch = _test_bar(extent=225, handle_length=50, wire={'AutoResizeSlideButton': '1', 'PageStepCount': '10'})
    assert any('比例不同' in reason for reason in _motion(mismatch, True)[1])


@pytest.mark.parametrize('extent', [0, 99, 100])
def test_no_initial_overflow_does_not_prevent_fixed_handle_mapping(extent):
    attrs, limits = _motion(_test_bar(extent=extent), True)
    assert attrs['fixedHandleLength'] and attrs['wheelScrollStep'] == 10
    assert any('初始无溢出' in reason for reason in limits)


@pytest.mark.parametrize('page', [0, 3, 10])
def test_no_overflow_auto_size_preserves_binding_and_reports_page_distance(page):
    builder = _test_bar(extent=100, handle_length=100,
                        wire={'AutoResizeSlideButton': '1', 'PageStepCount': str(page)})
    attrs, limits = _motion(builder, True)
    assert not attrs['fixedHandleLength'] and any('初始无溢出' in reason for reason in limits)
    assert any('PageStepCount' in reason for reason in limits) is (page != 10)


def test_inertia_and_dual_axis_not_reported_as_equivalent():
    attrs, limits = _motion(_test_bar(owner={
        'SetpSize': '13', 'AnimateWheelScrolling': '1', 'WheelScrollSpeed': '.5',
        'VerScrollBar': 'V', 'HorScrollBar': 'H'}), True)
    assert attrs['scrollStep'] == 13 and attrs['wheelScrollStep'] == 0
    assert any('惯性速度' in reason for reason in limits)
    assert any('已有横向偏移' in reason for reason in limits)


@pytest.mark.parametrize('bad', ['transformed', 'alpha', 'thumb-travel', 'content-offset', 'thumb-offset', 'locked'])
def test_geometry_differences_preserve_motion_fields(bad):
    builder = _test_bar(handle_length=100 if bad == 'thumb-travel' else 20)
    if bad == 'transformed':
        builder.objects[3]['_trs']['array'][8] = 2
    elif bad == 'alpha':
        builder.objects[2]['_opacity'] = 120
    elif bad == 'content-offset':
        builder.objects[3]['_trs']['array'][1] -= 1
    elif bad == 'thumb-offset':
        builder.objects[2]['_trs']['array'][1] -= 1
    elif bad == 'locked':
        builder.sections['Bar']['LockShowAndHide'] = '1'
    attrs, limits = _motion(builder, True)
    assert attrs['fixedHandleLength'] and attrs['scrollStep'] == 10
    warning = {'transformed': '变换', 'alpha': '透明度', 'thumb-travel': '行程',
               'content-offset': '内容起点', 'thumb-offset': '初始偏移', 'locked': '隐藏'}[bad]
    assert any(warning in reason for reason in limits)
