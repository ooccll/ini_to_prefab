import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.planning import execute_plan
from ini_to_prefab.target_creator import load_hd_project
from test_existing_components_only import build, plan_for
from test_hd_label_layout import DX, EXPORTER, FONT_UUID, FULL_TEXT, labels_in, text_section


CAPABILITIES = {'labelVertical': True, 'labelResizeHeight': True}
MULTILINE_TEXT = FULL_TEXT + '\n下一行也要完整保留'


def box_for(label, objects):
    size = objects[label['node']['__id__']]['_contentSize']
    return size['width'], size['height']


@pytest.mark.parametrize(('text', 'widths', 'height'), [
    ('字' * 16, [224], 16),
    ('字' * 40, [504, 56], 27),
])
def test_handle_wrap_uses_glyph_height_even_with_negative_text_spacing(text, widths, height):
    flow = {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '514', 'Height': '80',
            'HandleType': '3', 'HAlign': '1'}
    caption = text_section(**{'._Parent': 'Flow', '$Text': text}, Width='514', Height='20',
                           HAlign='1', MultiLine='1', RowSpacing='-5')
    flow_rect = dict(x=0, y=0, w=514, h=80)
    facts = {'Root': {'rect': flow_rect}, 'Flow': {'rect': flow_rect, 'parentRect': flow_rect},
             'Caption': {'rect': dict(x=(514-max(widths))/2, y=0, w=max(widths), h=height), 'parentRect': flow_rect}}
    for fact in facts.values():
        fact.update(status='final', snapshot=0)
    lines = [dict(x=0, y=i * 11, w=w, h=16) for i, w in enumerate(widths)]
    metadata = dict(resolved=text, fontSize=14, color=[255]*4, measurementKnown=True,
                    lineCount=len(lines), lineBoxes=lines)
    _, objects, report = build({'Flow': flow, 'Caption': caption}, font_uuid=FONT_UUID,
        layout_facts={'nodes': facts, 'clipOwners': [], 'snapshots': [{}]},
        visual_facts={'nodes': {'Caption': {'text': metadata}}},
        visual_assets={'hdCapabilities': dict(CAPABILITIES, layoutArrangement=True, widgetSizeAnchor=True)})
    label = labels_in(objects)['Caption']
    assert label['_N$overflow'] == 0 and label['_enableWrapText']
    assert label['_lineHeight'] == 16
    assert box_for(label, objects) == (514, 20)
    assert objects[label['node']['__id__']]['_trs']['array'][:2] == [0, 40]
    assert any(w['code'] == 'hd_wrap_font_metrics' for w in report['warnings'])


@pytest.mark.parametrize(('settings', 'direction', 'wrap'), [
    ({}, 0, False),
    ({'VertLtoR': '1', 'MultiLine': '1'}, 1, True),
])
def test_vertical_fixed_clip_maps_direction_spacing_and_wrap(settings, direction, wrap):
    _, objects, _ = build({'Caption': text_section(Vertical='1', ShowAll='0', FontSpacing='2', RowSpacing='4',
                                                   **settings)},
                          visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label['_writingMode'] == 1
    assert label['_columnDirection'] == direction
    assert label['_verticalCharacterSpacing'] == 2
    assert label['_verticalColumnSpacing'] == 4
    assert label['_N$overflow'] == 1
    assert label['_enableWrapText'] is wrap
    assert label['_string'] == FULL_TEXT
    assert box_for(label, objects) == (60, 22)
    assert [obj['node'] for obj in objects if obj['__type__'] == 'cc.LabelExt'] == [label['node']]


def test_font_definition_can_request_vertical_writing():
    _, objects, _ = build({'Caption': text_section(FontScheme='5', ShowAll='0', FontSpacing='2')},
                          font_schemes={5: {'FontID': '7', 'FontScale': '1.5'}},
                          font_defs={7: {'Vertical': '1', 'Size': '12'}},
                          visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label['_writingMode'] == 1
    assert label['_verticalCharacterSpacing'] == 3


@pytest.mark.parametrize(('text_scheme', 'button_scheme', 'vertical'), [('42', '162', False), ('162', '42', True)])
def test_button_caption_uses_effective_writing_direction(text_scheme, button_scheme, vertical):
    sections = {
        'Button': {'._WndType': 'WndButton', '._Parent': 'Root', 'NormalFont': button_scheme},
        'Handle': {'._WndType': 'Handle', '._Parent': 'Button'},
        'Caption': text_section(**{'._Parent': 'Handle', '$Text': '片头动画'}, FontScheme=text_scheme,
                                Height='32', ShowAll='1', MultiLine='0'),
    }
    text = dict(resolved='片头动画', fontSize=15, color=[255]*4, fontScheme=button_scheme, vertical=vertical)
    _, objects, _ = build(sections, font_uuid=FONT_UUID, visual_assets={'hdCapabilities': CAPABILITIES},
                          font_schemes={42: {'FontID': '6'}, 162: {'FontID': '1'}},
                          font_defs={6: {'Vertical': '1'}, 1: {'Vertical': '0'}},
                          visual_facts={'nodes': {'Caption': {'text': text}}})

    label = labels_in(objects)['Caption']
    assert label.get('_writingMode', 0) == int(vertical)
    assert label['_enableWrapText'] is False


def test_vertical_auto_size_uses_natural_dimensions_when_source_starts_at_zero():
    _, objects, _ = build({'Caption': text_section(Vertical='1', AutoSize='1', MultiLine='1', ShowAll='0',
                                                   Width='0', Height='0', **{'$Text': MULTILINE_TEXT})},
                          visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label['_writingMode'] == 1
    assert label['_N$overflow'] == 0
    assert label['_enableWrapText'] is False
    assert label['_string'] == MULTILINE_TEXT


@pytest.mark.parametrize(('vertical', 'overflow'), [('0', 3), ('1', 5)])
def test_multiline_show_all_wraps_and_resizes_only_the_correct_axis(vertical, overflow):
    _, objects, _ = build({'Caption': text_section(Vertical=vertical, MultiLine='1', ShowAll='1',
                                                   **{'$Text': MULTILINE_TEXT})},
                          visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label.get('_writingMode', 0) == int(vertical)
    assert label['_N$overflow'] == overflow
    assert label['_enableWrapText'] is True
    assert label['_string'] == label['_N$string'] == MULTILINE_TEXT
    assert box_for(label, objects) == (60, 22)


@pytest.mark.parametrize(('vertical', 'overflow'), [('0', 0), ('1', 1)])
def test_multiline_show_all_keeps_conservative_overflow_under_parent_flow(vertical, overflow):
    _, objects, report = build({
        'Flow': {'._WndType': 'Handle', '._Parent': 'Root', 'Width': '100', 'Height': '80', 'HandleType': '3'},
        'Caption': text_section(Vertical=vertical, MultiLine='1', ShowAll='1', **{'._Parent': 'Flow'}),
    }, visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label.get('_writingMode', 0) == int(vertical)
    assert label['_N$overflow'] == overflow
    assert label['_enableWrapText'] is True
    assert box_for(label, objects) == (60, 22)
    if vertical == '1':
        assert any(w['code'] == 'hd_label_writing_mode_partial' and w['node'] == 'Caption'
                   for w in report['warnings'])
    else:
        assert any(w['code'] == 'hd_wrap_partial' and w.get('child') == 'Caption' for w in report['warnings'])


@pytest.mark.parametrize(('sibling_y', 'text', 'measured_width'), [
    (0, '补充说明' * 4, 224),
    (0, '', 0),
    (72, '补充说明' * 4, 224),
])
def test_centered_handle_preserves_declared_box_and_center_with_or_without_a_sibling(sibling_y, text, measured_width):
    sections = {
        'Flow': {'._WndType': 'Handle', '._Parent': 'Root', 'HandleType': '3',
                 'Width': '514', 'Height': '100', 'HAlign': '1', 'ContentVAlign': '1'},
        'Other': {'._WndType': 'Handle', '._Parent': 'Flow', 'Width': '80', 'Height': '20'},
        'Caption': text_section(**{'._Parent': 'Flow', '$Text': text, 'Width': '514', 'Height': '20',
                                   'HAlign': '1', 'VAlign': '1', 'MultiLine': '1'}),
    }
    rects = {'Root': (0, 0, 100, 100), 'Flow': (0, 0, 514, 100),
             'Other': (0, sibling_y, 80, 20), 'Caption': ((514 - measured_width) / 2, 73, measured_width, 16)}
    rects = {name: dict(zip(('x', 'y', 'w', 'h'), box)) for name, box in rects.items()}
    facts = {'clipOwners': [], 'nodes': {
        name: {'status': 'final', 'rect': box, 'parentRect': rects.get(sections.get(name, {}).get('._Parent'))}
        for name, box in rects.items()}}
    builder, objects, _ = build(sections, layout_facts=facts, font_uuid=FONT_UUID,
                                visual_assets={'hdCapabilities': CAPABILITIES})

    label = labels_in(objects)['Caption']
    assert box_for(label, objects) == (514, 20)
    assert label['_N$overflow'] == 0
    assert label['_enableWrapText']
    assert objects[builder.node_ids['Caption']]['_anchorPoint']['y'] == .5
    assert objects[builder.node_ids['Caption']]['_trs']['array'][:2] == [0, -31]
    assert builder.layout_arrangements['Flow']['layout_type'] == 4
    assert 'wrapInline' in builder.visual_bindings['Caption']


@pytest.mark.parametrize(('vertical', 'anchor_args', 'overflow'), [
    ('0', 'true,0,false,0', 3),
    ('0', 'false,0,true,0', 0),
    ('1', 'false,0,true,0', 5),
    ('1', 'true,0,false,0', 1),
])
def test_multiline_show_all_respects_size_anchor_on_growing_axis(vertical, anchor_args, overflow):
    _, objects, report = build({
        'Target': {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '60', 'Height': '22'},
        'Caption': text_section(Vertical=vertical, MultiLine='1', ShowAll='1', StretchAnchorDst='Target',
                                StretchAnchorArgs=anchor_args),
    }, visual_assets={'hdCapabilities': dict(CAPABILITIES, widgetSizeAnchor=True)}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label['_N$overflow'] == overflow
    assert box_for(label, objects) == (60, 22)
    assert any(w['code'] == 'hd_label_writing_mode_partial' and w['node'] == 'Caption'
               for w in report['warnings']) == (overflow not in (3, 5))


@pytest.mark.parametrize(('capabilities', 'font'), [({}, FONT_UUID), (CAPABILITIES, None)])
def test_vertical_without_target_support_or_font_keeps_original_mapping(capabilities, font):
    _, objects, report = build({'Caption': text_section(Vertical='1', MultiLine='1', ShowAll='0')},
                               visual_assets={'hdCapabilities': capabilities}, font_uuid=font)

    label = labels_in(objects)['Caption']
    assert label.get('_writingMode', 0) == 0
    assert label['_N$overflow'] == 1
    assert label['_enableWrapText'] is True
    assert label['_string'] == FULL_TEXT
    assert any(w['code'] == 'hd_label_writing_mode_partial' and w['node'] == 'Caption'
               for w in report['warnings'])


def test_vertical_negative_spacing_keeps_source_values_in_partial_report():
    _, objects, report = build({'Caption': text_section(Vertical='1', ShowAll='0', FontSpacing='-2',
                                                        RowSpacing='-3')},
                               visual_assets={'hdCapabilities': CAPABILITIES}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert label['_verticalCharacterSpacing'] == label['_verticalColumnSpacing'] == 0
    warning, = (row for row in report['warnings'] if row['code'] == 'hd_label_writing_mode_partial')
    assert warning['source']['FontSpacing'] == '-2'
    assert warning['source']['RowSpacing'] == '-3'


def test_label_writing_modes_round_trip_through_installed_dx_exporter(tmp_path):
    schema = EXPORTER / 'CreatorReader.fbs'
    font_meta = DEFAULT_ASSETS_ROOT / 'Fonts/fzht_GBK.TTF.meta'
    if (not shutil.which('node') or not (EXPORTER / 'bin/flatc.exe').is_file()
            or not font_meta.is_file() or not schema.is_file()
            or 'verticalCharacterSpacing:' not in schema.read_text(encoding='utf-8-sig')):
        pytest.skip('requires installed DX Label writing mode exporter, Node and font')
    manifest = {'inputs': []}
    assert load_hd_project(DX, manifest)
    assert all(manifest['hdCapabilities'][key] for key in CAPABILITIES)
    font_uuid = json.loads(font_meta.read_text(encoding='utf-8-sig'))['uuid']
    _, objects, _ = build({
        'VerticalClip': text_section(Vertical='1', VertLtoR='1', ShowAll='0', FontSpacing='2', RowSpacing='4'),
        'VerticalFull': text_section(Vertical='1', MultiLine='1', **{'$Text': MULTILINE_TEXT}),
        'HorizontalFull': text_section(Vertical='0', MultiLine='1', **{'$Text': MULTILINE_TEXT}),
    }, visual_assets=manifest, font_uuid=font_uuid)

    prefab = tmp_path / 'WritingModes.prefab'
    generation = execute_plan(plan_for(objects), prefab, tmp_path / 'generation.json')
    assert generation['ok'], generation
    assert generation['validation']['errors'] == 0
    result = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), prefab, DX],
                            capture_output=True, encoding='utf-8', timeout=60)
    assert result.returncode == 0, result.stderr

    decoded = {child['object']['node']['name']: child['object']
               for child in json.loads(result.stdout)['root']['children'] if child['object_type'] == 'Label'}
    clipped = decoded['VerticalClip']
    assert clipped['writingMode'] == 'Vertical'
    assert clipped['columnDirection'] == 'LeftToRight'
    assert clipped['verticalCharacterSpacing'] == 2
    assert clipped['verticalColumnSpacing'] == 4
    assert clipped['overflowType'] == 'Clamp'
    assert clipped['labelText'] == FULL_TEXT
    for name, mode in {'VerticalFull': 'ResizeWidth', 'HorizontalFull': 'ResizeHeight'}.items():
        label = decoded[name]
        assert label['overflowType'] == mode
        assert label['enableWrap'] is True
        assert label['labelText'] == MULTILINE_TEXT
