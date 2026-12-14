import itertools
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.core import add_position_widgets
from ini_to_prefab.hd_size_anchor import SizeAnchor
from ini_to_prefab.hd_size_widget_graph import _layout_fields, bind_size_widgets, WIDTH, HEIGHT, SIZE, POSITION
from ini_to_prefab.planning import execute_plan
from ini_to_prefab.target_creator import load_hd_project
from ini_to_prefab.validation import inspect_layout_refresh
from test_existing_components_only import build, plan_for
from test_hd_label_layout import DX, EXPORTER, FONT_UUID, labels_in


CAPS = dict(layoutArrangement=True, layoutCellMargin=True, labelResizeHeight=True)


def flow(boxes, *, owner=None, items=None, caps=CAPS, metadata=None, font='test.ttf', scroll=None):
    cfg = {'._Parent': 'Root', '._WndType': 'Handle', 'HandleType': '3', 'Width': '100',
           'Height': '90', 'IgnoreInvisibleChild': '1', **(owner or {})}
    sections = {'Flow': cfg}
    rects = {'Root': dict(x=0, y=0, w=100, h=100), 'Flow': dict(x=0, y=0, w=int(cfg['Width']), h=int(cfg['Height']))}
    for name, (x, y, w, h) in boxes.items():
        sections[name] = {'._Parent': 'Flow', '._WndType': 'Handle', 'Width': str(w), 'Height': str(h),
                          **(items or {}).get(name, {})}
        rects[name] = dict(x=x, y=y, w=w, h=h)
    if scroll:
        sections['Root'] = {'._WndType': 'WndScroll', 'Width': '100', 'Height': '100', 'ScrollHandle': 'Flow'}
    nodes = {key: dict(status='final', snapshot=0, rect=r,
                       parentRect=rects.get(sections.get(key, {}).get('._Parent'))) for key, r in rects.items()}
    return build(sections, layout_facts={'nodes': nodes, 'clipOwners': [], 'snapshots': [{}]},
                 visual_facts={'nodes': {k: {'text': v} for k, v in (metadata or {}).items()}},
                 font_uuid=FONT_UUID, scroll_specs=scroll,
                 visual_assets={'hdCapabilities': caps, 'fonts': {'test': {'path': font, 'uuid': FONT_UUID}}})


def layout_of(objects):
    return next((o for o in objects if o['__type__'] == 'cc.Layout'
                 and objects[o['node']['__id__']]['_name'] == 'Flow'), None)


@pytest.mark.parametrize('h,v,c,r', list(itertools.product(range(3), range(3), range(3), range(2))))
def test_wrap_four_independent_alignments(h, v, c, r):
    top = 25.5*c
    y = top + 19*r
    boxes = {'A': (15*h, y, 30, 20), 'B': (15*h+30, y+5*v, 40, 10), 'C': (20*h, top+24*(1-r), 60, 15)}
    b, objects, _ = flow(boxes, owner=dict(HAlign=str(h), VAlign=str(v), ContentVAlign=str(c),
                                           RowReverse=str(r), RowSpacing='4'))
    layout = layout_of(objects)
    assert layout['_N$layoutType'] == 4 and layout['_resize'] == 0
    assert layout['_N$horizontalDirection'] == (0, 2, 1)[h]
    assert layout['_N$verticalDirection'] == (1, 2, 0)[c]
    assert layout['_wrapRowReverse'] == r and layout['_wrapItemVerticalAlign'] == v
    assert b.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] == 0
    assert _layout_fields(layout) == (SIZE, 0, SIZE, POSITION)


def test_wrap_defaults_do_not_depend_on_target_probes_or_override_scroll_layout():
    boxes = {'A': (0, 0, 20, 15)}
    for caps in ({}, {'layoutArrangement': True}, {'layoutWrap': False}):
        _, objects, _ = flow(boxes, caps=caps)
        layout = layout_of(objects)
        assert layout['_N$layoutType'] == 4
        assert layout['_wrapRowReverse'] == layout['_wrapItemVerticalAlign'] == 0
    _, objects, _ = flow(boxes, scroll={'Root': dict(content='Flow', layout='vertical')})
    assert layout_of(objects)['_N$layoutType'] == 2
    assert len([o for o in objects if o['__type__'] == 'cc.Layout']) == 1


@pytest.mark.parametrize('owner,item', [
    ({'HandleType': '1', 'MinRowHeight': '25'}, {}),
    ({'HandleType': '2', 'MinRowHeight': '12', 'MaxRowHeight': '16'}, {}),
    ({'HandleType': '4', 'RowReverse': '2'}, {}),
    ({'HandleType': '4'}, {'PivotRotate': '30'}),
    ({'HandleType': '4'}, {'AnchorDst': '..'}),
])
def test_wrap_incompatible_flow_preserves_static_rects_and_source(owner, item):
    b, objects, report = flow({'A': (0, 0, 30, 20)}, owner=owner, items={'A': item})
    assert layout_of(objects) is None
    assert objects[b.node_ids['A']]['_trs']['array'][:2] == [-35, 35]
    warning, = [w for w in report['warnings'] if w['code'] == 'hd_wrap_static']
    assert warning['source']['HandleType'] == owner.get('HandleType', '3') and warning['reason']


@pytest.mark.parametrize('owner,item', [
    ({'RowReverse': '2', 'HAlign': '1'}, {}),
    ({'$AppendString': 'dynamic'}, {}),
    ({'SpacingX': '2'}, {}),
    ({}, {'PivotRotate': '30'}),
    ({}, {'AnchorDst': '..'}),
    ({}, {'StretchAnchorArgs': 'true,0,false,0'}),
])
def test_type_three_keeps_wrap_when_projection_is_incomplete(owner, item):
    b, objects, report = flow({'A': (0, 0, 30, 20)}, owner=owner, items={'A': item}, caps={})
    layout = layout_of(objects)
    assert layout['_enabled'] and layout['_N$layoutType'] == 4 and layout['_wrapRowReverse'] == 0
    assert layout['_N$horizontalDirection'] == (2 if owner.get('HAlign') == '1' else 0)
    assert b.visual_bindings['Flow']['layoutArrangement']['runtimeVerified'] is False
    assert any(w['code'] == 'hd_wrap_partial' for w in report['warnings'])
    assert not any(w['code'] == 'hd_wrap_static' for w in report['warnings'])


def test_handle_wrap_keeps_hidden_children_and_warns_about_initial_offset():
    # A hidden item occupies space in the source flow. DX skips it when arranging the following Label.
    text = '现在充值游戏时间可享受：\n\n'
    meta = dict(resolved=text, fontSize=15, color=[255]*4, measurementKnown=True,
                lineCount=1, lineBoxes=[dict(w=180, h=17)])
    b, objects, report = flow({'Hidden': (0, 0, 264, 17), 'Title': (264, 0, 30, 102)},
                              owner={'Width': '299', 'Height': '260', 'IgnoreInvisibleChild': '0'},
                              items={'Hidden': {'LockShowAndHide': '1'},
                                     'Title': {'._WndType': 'Text', 'OrgText': '1', '$Text': text}},
                              metadata={'Title': meta})
    layout = layout_of(objects)
    assert layout['_enabled'] and layout['_N$layoutType'] == 4 and layout['_resize'] == 0
    assert not objects[b.node_ids['Hidden']]['_active']
    assert b.visual_bindings['Title']['wrapInline']['lineHeight'] == 17
    assert b.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] == 264
    warnings = {w['code']: w for w in report['warnings'] if w.get('node') == 'Flow'}
    assert 'hd_wrap_static' not in warnings
    assert warnings['hd_layout_hidden_space_partial']['source']['IgnoreInvisibleChild'] == '0'
    assert warnings['hd_layout_initial_offset']['maxPositionDelta'] == 264


@pytest.mark.parametrize('offset', [0.5, 1])
def test_handle_wrap_offset_only_controls_warning(offset):
    _, objects, report = flow({'A': (offset, 0, 30, 20)})
    assert layout_of(objects)['_N$layoutType'] == 4
    warnings = [w['code'] for w in report['warnings']]
    assert ('hd_layout_initial_offset' in warnings) == (offset > .5)
    assert 'hd_layout_hidden_space_partial' not in warnings


def test_hidden_child_ignored_empty_and_exact_fit():
    b, objects, _ = flow({'Hidden': (0, 0, 50, 50), 'A': (0, 0, 100, 18), 'B': (0, 16, 20, 10)},
                         owner={'RowSpacing': '-2'}, items={'Hidden': {'LockShowAndHide': '1'}})
    assert layout_of(objects)['_N$spacingY'] == -2
    assert not objects[b.node_ids['Hidden']]['_active']
    b, objects, _ = flow({})
    assert layout_of(objects)['_N$layoutType'] == 4
    assert b.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] is None


@pytest.mark.parametrize('kind', ['1', '2', '4'])
def test_special_handle_requires_matching_row_height_and_reports_limits(kind):
    _, objects, report = flow({'A': (0, 0, 90, 20), 'B': (0, 20, 70, 20)},
                              owner={'HandleType': kind, 'MinRowHeight': '20', 'MaxRowHeight': '25'})
    assert layout_of(objects)['_N$layoutType'] == 4
    assert any(w['code'] == 'hd_wrap_special_handle' for w in report['warnings'])


def test_preview_copies_are_never_emitted():
    builder, objects, report = flow({'A': (0, 0, 20, 20)}, owner={'PreviewCount': '3', 'HAlign': '2'})
    assert layout_of(objects)['_N$layoutType'] == 4
    assert len(objects[builder.node_ids['Flow']]['_children']) == 1
    warning, = [w for w in report['warnings'] if w['code'] == 'hd_layout_initial_offset']
    assert warning['source']['PreviewCount'] == '3' and warning['maxPositionDelta'] == 80


def test_autosized_handle_keeps_horizontal_resize():
    _, objects, _ = flow({'A': (0, 0, 100, 90)}, owner={'AutoSize': '1'})
    layout = layout_of(objects)
    assert layout['_N$layoutType'] == 1 and layout['_resize'] == 1


def mixed(**kwargs):
    text = '一二三四五六七八九'
    caption = {'._WndType': 'Text', 'OrgText': '1', '$Text': text, 'FontSpacing': '2', 'RowSpacing': '6',
               **kwargs.pop('caption', {})}
    meta = dict(resolved=text, fontSize=14, color=[255]*4, measurementKnown=True, lineCount=2,
                lineBoxes=[dict(w=70, h=16, x=28, y=0), dict(w=20, h=16, x=0, y=20)])
    return flow({'Icon': (0, 0, 28, 20), 'Text': (0, 2, 98, 38), 'Tail': (20, 26, 12, 12)},
                owner=dict(VAlign='1', RowSpacing='4'), items={'Text': caption},
                metadata={'Text': meta}, **kwargs)


@pytest.mark.parametrize('font', ['test.ttf', 'test.fnt'])
def test_wrap_splits_one_label_across_rows_without_multiline_or_richtext_keys(font):
    b, objects, report = mixed(font=font)
    layout = layout_of(objects)
    assert layout['_N$layoutType'] == 4 and layout['_N$spacingY'] == 4
    label = labels_in(objects)['Text']
    assert label['_N$overflow'] == 0 and label['_enableWrapText'] is False and label['_lineHeight'] == 16
    assert label['_string'] == '一二三四五六七八九'
    assert not any(o['__type__'] in ('cc.Widget', 'cc.RichText') for o in objects)
    assert len(objects[b.node_ids['Flow']]['_children']) == 3
    binding = b.visual_bindings['Text']['wrapInline']
    if font.endswith('fnt'):
        assert binding['bitmapSpacingX'] == label['_spacingX'] == 2
    else:
        assert any(w['code'] == 'hd_wrap_ttf_spacing' for w in report['warnings'])


@pytest.mark.parametrize('flags', [{}, {'AutoSize': '0', 'ShowAll': '1', 'VAlign': '0'}])
def test_ganpei_inline_multiline_keeps_declared_box_while_wrap_uses_glyph_width(flags):
    title = {'._WndType': 'Text', 'Width': '300', 'Height': '17', 'MultiLine': '1',
             'OrgText': '1', '$Text': '标题', **flags}
    meta = dict(resolved='标题', fontSize=15, color=[255]*4, measurementKnown=True,
                lineCount=1, lineBoxes=[dict(x=0, y=0, w=264, h=17)])
    b, objects, report = flow({'Text_GanpeiTitle1': (0, 0, 264, 17), 'Next': (264, 0, 30, 17)},
        owner={'Width': '299', 'Height': '260'}, items={'Text_GanpeiTitle1': title},
        metadata={'Text_GanpeiTitle1': meta})
    add_position_widgets(objects, b.sections, 'Root', report, b.layout_facts)
    label = labels_in(objects)['Text_GanpeiTitle1']
    node = objects[label['node']['__id__']]
    assert (node['_contentSize']['width'], node['_contentSize']['height']) == (300, 17)
    assert (node['_anchorPoint']['x'], node['_anchorPoint']['y']) == (.5, 1)
    assert node['_trs']['array'][:2] == [.5, 130]
    assert label['_N$overflow'] == 0 and label['_enableWrapText'] and label['_lineHeight'] == 17
    assert layout_of(objects)['_N$layoutType'] == 4
    assert b.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] == 0
    assert not any(objects[r['__id__']]['__type__'] == 'cc.Widget' for r in node['_components'])
    binding = b.visual_bindings['Text_GanpeiTitle1']['wrapInline']
    assert binding['declaredSizeMapped'] and binding['multiLine'] and not binding['autoSize']
    assert binding['showAll'] and binding['standaloneOverflow'] == 'ResizeHeight'
    warning, = (w for w in report['warnings'] if w['code'] == 'hd_wrap_inline_overflow')
    assert warning['node'] == 'Text_GanpeiTitle1'
    assert warning['source'] == {'Width': '300', 'Height': '17', 'MultiLine': '1', **flags}


@pytest.mark.parametrize(('extra', 'size', 'anchor_y', 'position', 'wrap'), [
    ({'HAlign': '2', 'VAlign': '2'}, (80, 40), 0, (-30, 18), True),
    ({'PivotY': '0.25'}, (30, 17), .75, (-5, 30.75), True),
    ({'AutoSize': '1'}, (30, 17), .5, (-5, 26.5), False),
    ({'MultiLine': '0'}, (30, 17), .5, (-5, 26.5), False),
])
def test_inline_multiline_respects_alignment_pivots_and_auto_size(extra, size, anchor_y, position, wrap):
    text = {'._WndType': 'Text', 'Width': '80', 'Height': '40', 'MultiLine': '1',
            'OrgText': '1', '$Text': '说明', **extra}
    b, objects, report = flow({'Text': (30, 10, 30, 17)}, items={'Text': text})
    node = objects[b.node_ids['Text']]
    assert (node['_contentSize']['width'], node['_contentSize']['height']) == size
    assert node['_anchorPoint']['y'] == anchor_y
    assert node['_trs']['array'][:2] == list(position)
    assert labels_in(objects)['Text']['_enableWrapText'] is wrap
    assert any(w['code'] == 'hd_wrap_inline_overflow' for w in report['warnings']) is wrap
    if 'PivotY' in extra:
        assert not b.visual_bindings['Text']['wrapInline']['declaredSizeMapped']


def test_inline_multiline_keeps_measured_box_when_another_item_uses_it_as_an_anchor():
    b, objects, _ = flow({'Text': (0, 0, 30, 17), 'Other': (30, 0, 10, 10)}, caps={}, items={
        'Text': {'._WndType': 'Text', 'Width': '80', 'Height': '40', 'MultiLine': '1'},
        'Other': {'AnchorDst': '../Text', 'AnchorArgs': 'TOPLEFT,TOPRIGHT,0,0'},
    })
    node = objects[b.node_ids['Text']]
    assert (node['_contentSize']['width'], node['_contentSize']['height']) == (30, 17)
    assert not b.visual_bindings['Text']['wrapInline']['declaredSizeMapped']
    assert labels_in(objects)['Text']['_enableWrapText']


@pytest.mark.parametrize('font,kind', [('test.ttf', 'TTF'), ('test.fnt', 'BMFont')])
def test_inline_fonts_ignore_stale_target_flags(font, kind):
    b, objects, _ = mixed(font=font, caps=dict(layoutWrap=False, layoutWrapTTF=False, layoutWrapBMFont=False))
    assert layout_of(objects)['_N$layoutType'] == 4
    assert b.visual_bindings['Text']['wrapInline']['font'] == kind


@pytest.mark.parametrize('kwargs', [
    dict(font='bad.otf'),
    dict(caption={'Vertical': '1'}), dict(caption={'EventID': '1'}), dict(caption={'AutoTip': '1'}),
])
def test_independent_label_does_not_block_parent_wrap(kwargs):
    b, objects, report = mixed(**kwargs)
    assert layout_of(objects)['_N$layoutType'] == 4
    assert b.visual_bindings['Flow']['layoutArrangement']['independentLabels'] == ['Text']
    assert any(w['code'] == 'hd_wrap_partial' and w['child'] == 'Text' for w in report['warnings'])


def test_special_label_does_not_disable_inline_siblings_or_require_source_measurements():
    text = {'._WndType': 'Text', 'OrgText': '1', '$Text': '图文', 'Width': '30', 'Height': '16'}
    b, objects, report = flow({'Tip': (0, 0, 30, 16), 'Next': (30, 0, 30, 16)},
        items={'Tip': dict(text, AutoTip='1'), 'Next': text}, caps={'labelOverflow': True})
    assert layout_of(objects)['_N$layoutType'] == 4
    assert labels_in(objects)['Tip']['_autoTip']
    assert labels_in(objects)['Next']['_N$overflow'] == 0
    assert b.visual_bindings['Next']['wrapInline']['font'] == 'TTF'
    assert b.visual_bindings['Flow']['layoutArrangement']['maxInitialOffset'] is None
    assert {w['child'] for w in report['warnings'] if w['code'] == 'hd_wrap_partial'} == {'Tip', 'Next'}


def test_wrap_size_cannot_follow_its_own_inline_text():
    builder, objects, report = mixed()
    bind_size_widgets(objects, builder.sections, report, {'Flow': SizeAnchor('Text', (0, None))})
    assert any(w['code'] == 'hd_size_widget_static' and w['node'] == 'Flow'
               and '循环' in w['reason'] for w in report['warnings'])
    assert not any(o['__type__'] == 'cc.Widget' for o in objects)


def test_fixed_label_is_atomic_and_empty_inline_releases_space():
    caption = {'._WndType': 'Text', 'RichText': '0', 'MultiLine': '1', 'OrgText': '1', '$Text': '说明'}
    _, objects, _ = flow({'Empty': (0, 0, 22, 17), 'Box': (0, 0, 70, 30), 'Next': (0, 30, 50, 18)},
                         items={'Box': caption, 'Empty': {'._WndType': 'Text', '$Text': ''}})
    assert layout_of(objects)['_N$layoutType'] == 4
    labels = labels_in(objects)
    assert labels['Box']['_N$overflow'] == 1 and labels['Box']['_enableWrapText']
    assert labels['Empty']['_N$overflow'] == 0


@pytest.mark.parametrize('typ,child', [('FlexHandle', 'Handle'), ('WndFlexContainer', 'WndWindow')])
@pytest.mark.parametrize('auto', [False, True])
def test_wrap_flex_end_center_and_margins(typ, child, auto):
    cfg = {'._WndType': typ, 'FlexDirection': '2', 'Wrap': '1', 'JustifyContent': '2',
           'AlignItems': '2', 'AlignContent': '3', 'AutoLength': str(int(auto)),
           'FlexPaddingLeft': '5', 'FlexPaddingRight': '5', 'Height': '20' if auto else '90'}
    top = 0 if auto else 70
    b, objects, _ = flow({'A': (25, top, 30, 20), 'B': (60, top+5, 35, 10)}, owner=cfg,
                         items={'A': {'._WndType': child}, 'B': {'._WndType': child, 'FlexMarginLeft': '5'}})
    layout = layout_of(objects)
    assert layout['_N$layoutType'] == 4 and layout['_resize'] == int(auto)
    assert layout['_N$horizontalDirection'] == 1 and layout['_N$verticalDirection'] == 0
    assert layout['_wrapItemVerticalAlign'] == 1 and layout['_wrapRowReverse'] == 0
    assert any(o['__type__'] == 'cc.LayoutCellMargin' and o['_N$marginLeft'] == 5 for o in objects)
    if auto:
        assert _layout_fields(layout) == (WIDTH, HEIGHT, SIZE, POSITION)
        assert not b.visual_bindings['Flow']['layoutArrangement']['keepsSizeWhileEmpty']


@pytest.mark.parametrize('typ,child', [('FlexHandle', 'Handle'), ('WndFlexContainer', 'WndWindow')])
def test_flex_wrap_still_requires_matching_initial_positions(typ, child):
    _, objects, report = flow({'A': (0, 0, 30, 20)},
                              owner={'._WndType': typ, 'Wrap': '1', 'JustifyContent': '2'},
                              items={'A': {'._WndType': child}})
    assert layout_of(objects) is None
    assert any(w['code'] == 'container_mapping_requires_decision' and '70 像素' in w['reason']
               for w in report['warnings'])


def test_wrap_preview_does_not_claim_to_have_measured_inline_text(tmp_path, monkeypatch):
    _, objects, _ = mixed()
    graph = plan_for(objects)['graphPlan']
    paths, nodes = {}, []
    for n in graph['nodes']:
        path = paths.get(n['parent'], '')
        paths[n['key']] = path = f"{path}/{n['name']}" if path else n['name']
        nodes.append(dict(path=path, contentSize=n['attrs']['_contentSize'], position=dict(x=0, y=0),
                          activeInHierarchy=True))
    monkeypatch.setattr('ini_to_prefab.validation.call_json', lambda *a: {'nodes': nodes})
    monkeypatch.setattr('ini_to_prefab.validation.preview_layout_capabilities', lambda: {'layoutArrangement'})
    (tmp_path / 'project.json').write_text('{"version":"2.4.9","ui_solution":"hd"}', encoding='utf8')
    result = inspect_layout_refresh(tmp_path / 'assets/Prefab/Example.prefab', graph)
    assert not result['dxLayouts'] and not result['runtimeVerified']
    assert {s['node'] for s in result['skipped'] if s['reason'] == 'dx_wrap_requires_engine'} == {
        'Flow', 'Icon', 'Text', 'Tail'}


@pytest.mark.parametrize('multiline', [False, True])
def test_installed_wrap_layout_and_label_round_trip(tmp_path, multiline):
    if not shutil.which('node') or not (EXPORTER / 'bin/flatc.exe').is_file():
        pytest.skip('requires installed DX exporter and Node')
    manifest = {'inputs': []}
    assert load_hd_project(DX, manifest)
    assert all(manifest['hdCapabilities'][k] for k in ('layoutWrap', 'layoutWrapTTF', 'layoutWrapBMFont'))
    subprocess.run(['node', Path(__file__).with_name('verify_layout_cell_margin.js'), DX.parent / 'engine'],
                   check=True, timeout=30)
    caption = {'MultiLine': '1', 'Width': '100', 'Height': '17'} if multiline else {}
    _, objects, _ = mixed(caps=manifest['hdCapabilities'], caption=caption)
    prefab = tmp_path / 'Wrap.prefab'
    generation = execute_plan(plan_for(objects), prefab, tmp_path / 'generation.json')
    assert generation['ok'] and generation['validation']['errors'] == 0
    result = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), prefab, DX],
                            capture_output=True, encoding='utf8', timeout=90)
    assert result.returncode == 0, result.stderr
    tree = json.loads(result.stdout)['root']['children'][0]
    layout = tree['object']
    assert layout['layoutType'] == 'Wrap' and layout['wrapRowReverse'] == 0
    assert layout['wrapItemVerticalAlign'] == 1 and layout['verticalDirection'] == 1
    label = tree['children'][1]['object']
    assert label['fontType'] == 'TTF' and label.get('overflowType', 'None') == 'None'
    assert label['lineHeight'] == 16 and label.get('enableWrap', False) is multiline
    if multiline:
        assert label['node']['anchorPoint']['y'] == 1
        assert label['node']['contentSize'] == {'w': 100, 'h': 17}
