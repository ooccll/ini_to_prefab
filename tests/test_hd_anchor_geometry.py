import pytest

from ini_to_prefab.hd_anchor_geometry import cross_widget_spec, has_cross_anchor


def sections(**fields):
    return {
        'Panel': {'._WndType': 'WndFrame'},
        'Group': {'._WndType': 'WndWindow', '._Parent': 'Panel'},
        'Target': {'._WndType': 'WndWindow', '._Parent': 'Group'},
        'Source': {'._WndType': 'WndWindow', '._Parent': 'Group', 'Width': '30', 'Height': '16',
                   'AnchorDst': '../Target', 'AnchorArgs': 'TOPLEFT,TOPLEFT,5,-7', **fields},
    }


def rect(x, y, w, h):
    return {'x': x, 'y': y, 'w': w, 'h': h}


def layout(source, target=None, *, name='Target'):
    return {'nodes': {
        'Source': {'status': 'final', 'rect': source, 'snapshot': 0},
        name: {'status': 'final', 'rect': target or rect(10, 20, 100, 60), 'snapshot': 0},
    }}


@pytest.mark.parametrize(('args', 'position', 'flags', 'margins'), [
    ('TOPLEFT,TOPLEFT,5,-7', (15, 13), 9, {'_left': 5, '_top': -7}),
    ('BOTTOMRIGHT,BOTTOMRIGHT,5,-7', (85, 57), 36, {'_right': -5, '_bottom': 7}),
    ('TOPCENTER,BOTTOMCENTER,0,-40', (45, 40), 20, {'_horizontalCenter': 0, '_bottom': 24}),
    ('TOP,TOP,999,-7', (1000, 13), 1, {'_top': -7, '_horizontalCenter': 0}),
    ('LEFT,RIGHT,5,999', (115, 500), 32, {'_right': -35, '_verticalCenter': 0}),
])
def test_relative_anchor_margins_preserve_only_the_declared_axes(args, position, flags, margins):
    cfg = sections(AnchorArgs=args)
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(*position, 30, 16)))
    assert target == 'Target' and not reason
    assert attrs['_alignFlags'] == flags
    assert {key: attrs[key] for key in margins} == margins


def test_parent_relative_single_axis_and_normal_parent_compatibility():
    cfg = sections(AnchorDst='../', AnchorArgs='RIGHT,RIGHT,0,1234')
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(80, -30, 30, 16), name='Group'))
    assert (target, attrs['_alignFlags'], reason) == ('Group', 32, None)
    cfg['Source']['AnchorArgs'] = 'CENTER,CENTER,0,0'
    assert not has_cross_anchor('Source', cfg)
    assert cross_widget_spec('Source', cfg, {}) == (None, None, None)


def test_parent_and_grandparent_targets_are_resolved_from_same_source_tree():
    cfg = sections(AnchorDst='./Child/Grandchild', AnchorArgs='TOPLEFT,TOPLEFT,-10,-20')
    cfg.update({'Child': {'._WndType': 'WndWindow', '._Parent': 'Source'},
                'Grandchild': {'._WndType': 'WndWindow', '._Parent': 'Child'}})
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(0, 0, 30, 16),
                                               rect(10, 20, 15, 10), name='Grandchild'))
    assert (target, attrs['_alignFlags'], reason) == ('Grandchild', 9, None)
    for path in ('root', '../../'):
        cfg['Source']['AnchorDst'] = path
        target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(0, 0, 30, 16), name='Panel'))
        assert (target, attrs['_top'], reason) == ('Panel', -20, None)


def test_fallback_to_frame_looks_up_window_then_item_path_without_name_guessing():
    cfg = sections(AnchorDst='group/tArGeT,Inner/FX')
    cfg.update({'Items': {'._WndType': 'Handle', '._Parent': 'Target'},
                'Inner': {'._WndType': 'FlexHandle', '._Parent': 'Items'},
                'FX': {'._WndType': 'SFX', '._Parent': 'Inner'}})
    facts = layout(rect(15, 13, 30, 16), name='FX')
    assert cross_widget_spec('Source', cfg, facts)[0] == 'FX'
    for invalid in ('group/Other,Inner/FX', 'group/tArGeT,missing/FX', 'group/tArGeT,Inner/fx',
                    '../../Bad/FX', 'Normal/OtherFrame/Target'):
        cfg['Source']['AnchorDst'] = invalid
        target, attrs, reason = cross_widget_spec('Source', cfg, facts)
        assert attrs is None and reason
    cfg['Source']['AnchorDst'] = '../Target,'
    assert cross_widget_spec('Source', cfg, layout(rect(15, 13, 30, 16), name='Items'))[0] == 'Items'


def test_case_collisions_on_windows_do_not_bind_an_arbitrary_sibling():
    cfg = sections(AnchorDst='../tArGeT')
    cfg['targET'] = {**cfg['Target']}
    assert 'Ambiguous' in cross_widget_spec('Source', cfg, layout(rect(15, 13, 30, 16)))[2]


def test_client_position_uses_generated_extents_for_different_sides_and_keeps_size_binding_separate():
    from ini_to_prefab.hd_size_anchor import separate_size_anchors

    cfg = sections(AnchorDst='client', AnchorArgs='BOTTOMLEFT,TOPRIGHT,-40,20', StretchAnchorDst='client')
    report = {'warnings': []}
    positions, size_anchors = separate_size_anchors(cfg, report)
    target, attrs, reason = cross_widget_spec('Source', positions, {}, design_sizes={
        'Source': {'w': 30, 'h': 16}, 'Panel': {'w': 100, 'h': 100}})
    assert (target, reason, attrs['_alignFlags'], attrs['_right'], attrs['_top']) == ('Panel', None, 33, 10, 4)
    assert not size_anchors and report['warnings'][0]['source']['StretchAnchorDst'] == 'client'


def test_cross_item_sibling_and_window_only_anchordefault():
    cfg = sections(AnchorDefault='1')
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(15, 13, 30, 16)))
    assert attrs is None and 'AnchorDefault' in reason
    cfg['Source']['._WndType'] = 'Image'
    cfg['Target']['._WndType'] = 'Image'
    cfg['Group']['._WndType'] = 'Handle'
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(15, 13, 30, 16)))
    assert target == 'Target' and attrs['_alignFlags'] == 9 and not reason
    cfg['Source']['AnchorDst'] = r'..\Target'
    assert cross_widget_spec('Source', cfg, layout(rect(15, 13, 30, 16)))[2] is None


def test_same_target_stretch_combines_leading_and_trailing_edges():
    cfg = sections(AnchorArgs='CENTER,CENTER,5,-7', StretchAnchorDst='../Target',
                   StretchAnchorArgs='true,-20,true,-10')
    target, attrs, reason = cross_widget_spec('Source', cfg, layout(rect(25, 18, 80, 50)))
    assert target == 'Target' and not reason
    assert attrs['_alignFlags'] == 45
    assert [attrs[k] for k in ('_left','_right','_top','_bottom')] == [15, 5, -2, 12]


@pytest.mark.parametrize('overrides', [
    {'AnchorArgs': 'LEFT,TOP,0,0'},
    {'AnchorArgs': 'TOPLEFT,BOTTOMLEFT,5,-7', 'AutoSize': '1'},
    {'AnchorArgs': 'TOPLEFT,BOTTOMLEFT,5,-7', 'Height': '42'},
    {'StretchAnchorDst': '../', 'StretchAnchorArgs': 'true,0,true,0'},
    {'AnchorDst': '', 'StretchAnchorDst': '../Target'},
    {'AnchorArgs': 'TOPLEFT,TOPLEFT,999,0'},
    {'AnchorArgs': 'TOPLEFT,TOPLEFT,nan,0'},
    {'AnchorArgs': 'TOPLEFT,TOPLEFT,0,inf'},
    {'AnchorDst': 'Source'},
])
def test_unrepresentable_relations_report_a_static_fallback(overrides):
    target, attrs, reason = cross_widget_spec('Source', sections(**overrides), layout(rect(15, 13, 30, 16)))
    assert not attrs and reason


def test_source_and_target_use_one_hidden_page_snapshot():
    cfg = sections()
    facts = layout(rect(15, 13, 30, 16))
    facts['nodes']['Source']['snapshot'] = 1
    facts['nodes']['Target']['rect']['x'] = 999
    facts['snapshots'] = [{}, {'nodes': [{'name': 'Target', 'layoutStatus': 'final',
                                          'stableRect': rect(10, 20, 100, 60)}]}]
    assert cross_widget_spec('Source', cfg, facts)[2] is None
    facts['snapshots'][1]['nodes'][0]['layoutStatus'] = 'runtime-unknown'
    assert 'same snapshot' in cross_widget_spec('Source', cfg, facts)[2]


def test_root_constraint_stays_static_with_evidence():
    cfg = sections()
    cfg['Panel'].update(AnchorDst='client', AnchorArgs='TOPLEFT,TOPLEFT,0,0')
    assert has_cross_anchor('Panel', cfg)
    assert 'no parent' in cross_widget_spec('Panel', cfg, {})[2]


def test_position_only_fullscreen_build_keeps_position_when_size_cannot_export():
    from ini_to_prefab.hd_size_anchor import separate_size_anchors

    cfg = sections(AnchorDst='client', AnchorArgs='TOP,TOP,0,9', StretchAnchorDst='client')
    report = {'warnings': []}
    positions, sizes = separate_size_anchors(cfg, report, node_targets=False, fullscreen_position=True)
    assert not sizes and report['warnings'][0]['source']['StretchAnchorDst'] == 'client'
    target, attrs, reason = cross_widget_spec('Source', positions, {}, fullscreen=True,
                                              design_sizes={'Source': {'w': 30, 'h': 16}})
    assert (target, reason, attrs['_N$targetType'], attrs['_alignFlags'], attrs['_top']) == (None, None, 1, 1, 9)
