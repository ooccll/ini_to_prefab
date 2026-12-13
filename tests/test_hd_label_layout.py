import json
from pathlib import Path
import shutil
import subprocess

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.default_paths import DEFAULT_ASSETS_ROOT
from ini_to_prefab.planning import execute_plan
from ini_to_prefab.target_creator import load_hd_project
from test_dynamic_centering import Resolver, fixture as centered_fixture
from test_existing_components_only import build, plan_for


FULL_TEXT = '一段保留完整原文的长文字'
FONT_UUID = '0367ddad-800f-43e1-84af-0c19d206589f'
DX = DEFAULT_ASSETS_ROOT.parent
EXPORTER = DX / 'packages/creator-luacpp-support'


def text_section(**overrides):
    return {'._WndType': 'Text', '._Parent': 'Root', '$Text': FULL_TEXT, 'OrgText': '1',
            'Width': '60', 'Height': '22', **overrides}


def labels_in(objects):
    return {objects[obj['node']['__id__']]['_name']: obj for obj in objects if obj['__type__'] == 'cc.Label'}


def test_explicit_single_line_auto_size_overrides_show_all_zero():
    builder, objects, _ = build({
        'Free': {'._WndType': 'Handle', '._Parent': 'Root', 'HandleType': '0', 'Width': '100', 'Height': '100'},
        'Text': text_section(**{'._Parent': 'Free'}, AutoSize='1', ShowAll='0'),
        'Fixed': text_section(**{'._Parent': 'Free'}, ShowAll='0'),
    }, visual_assets={'hdCapabilities': {'labelResizeHeight': True}}, font_uuid=FONT_UUID)

    labels = labels_in(objects)
    assert labels['Text']['_N$overflow'] == 0
    assert labels['Text']['_enableWrapText'] is False
    assert labels['Fixed']['_N$overflow'] == 1
    assert builder.visual_bindings['Text']['labelAutoSize']['mapped'] is True


@pytest.mark.parametrize(('overrides', 'caps', 'font_uuid', 'target_name'), [
    pytest.param({'MultiLine': '1'}, {'labelResizeHeight': True}, FONT_UUID, 'Caption', id='wrap-width-unchanged'),
    pytest.param({'AnchorDst': 'Root', 'AnchorArgs': 'TOPLEFT,TOPLEFT,0,0'}, {'labelResizeHeight': True},
                 FONT_UUID, 'Caption', id='position-anchor'),
    pytest.param({'StretchAnchorDst': 'Root', 'StretchAnchorArgs': 'true,0,false,0'},
                 {'labelResizeHeight': True, 'widgetSizeAnchor': True}, FONT_UUID, 'Caption', id='size-anchor'),
    pytest.param({'EventID': '1'}, {'labelResizeHeight': True}, FONT_UUID, 'Caption__text', id='click-area'),
    pytest.param({'$Text': '<text>text="保持源边界"</text>'}, {'labelResizeHeight': True},
                 FONT_UUID, 'Caption', id='rich-markup'),
    pytest.param({}, {'labelResizeHeight': True}, None, 'Caption', id='font-unavailable'),
    pytest.param({}, {}, FONT_UUID, 'Caption', id='older-target'),
])
def test_unsupported_explicit_auto_size_retains_label_geometry(overrides, caps, font_uuid, target_name):
    builder, objects, _ = build({'Caption': text_section(AutoSize='1', ShowAll='0', **overrides)},
                                visual_assets={'hdCapabilities': caps}, font_uuid=font_uuid)
    assert labels_in(objects)[target_name]['_N$overflow'] == 1
    assert 'labelAutoSize' not in builder.visual_bindings.get('Caption', {})


def test_explicit_auto_size_keeps_geometry_owned_by_parent_layout_or_anchor_user():
    builder, objects, _ = build({
        'Flow': {'._WndType': 'Handle', '._Parent': 'Root', 'HandleType': '3', 'Width': '100', 'Height': '100'},
        'FlowText': text_section(**{'._Parent': 'Flow'}, AutoSize='1', ShowAll='0'),
        'Pane': {'._WndType': 'WndWindow', '._Parent': 'Root', 'Width': '100', 'Height': '100'},
        'Free': {'._WndType': 'Handle', '._Parent': 'Pane', 'HandleType': '0', 'Width': '100', 'Height': '100'},
        'Target': text_section(**{'._Parent': 'Free'}, AutoSize='1', ShowAll='0'),
        'Follower': {'._WndType': 'WndWindow', '._Parent': 'Root', 'AnchorDst': 'Pane,Target',
                     'AnchorArgs': 'TOPLEFT,TOPLEFT,0,0'},
    }, visual_assets={'hdCapabilities': {'labelResizeHeight': True}}, font_uuid=FONT_UUID)
    labels = labels_in(objects)
    assert labels['FlowText']['_N$overflow'] == 0
    assert builder.visual_bindings['FlowText']['wrapInline']['overflow'] == 'None'
    assert labels['Target']['_N$overflow'] == 1
    for name in ('FlowText', 'Target'):
        assert 'labelAutoSize' not in builder.visual_bindings.get(name, {})


@pytest.mark.parametrize(('settings', 'expected_flags', 'overflow'), [
    pytest.param({'ShowAll': '0', 'AutoEtc': '1'}, (True, False), 1, id='ellipsis'),
    pytest.param({'ShowAll': '1', 'AutoEtc': '1'}, (False, False), 0, id='show-all-wins-over-ellipsis'),
    pytest.param({'AutoEtc': '1'}, (False, False), 0, id='show-all-default'),
    pytest.param({'ShowAll': '1', 'AutoTip': '1'}, (False, True), 1, id='tips-overrides-show-all'),
    pytest.param({'AutoEtc': '1', 'AutoTip': '1'}, (True, True), 1, id='both'),
])
def test_label_overflow_preserves_legacy_precedence(settings, expected_flags, overflow):
    _, objects, _ = build({'Caption': text_section(**settings)},
                          visual_assets={'hdCapabilities': {'labelOverflow': True}}, font_uuid=FONT_UUID)

    label = labels_in(objects)['Caption']
    assert (label.get('_autoEtc', False), label.get('_autoTip', False)) == expected_flags
    assert label['_N$overflow'] == overflow
    assert label['_enableWrapText'] is False
    assert label['_string'] == label['_N$string'] == FULL_TEXT
    if any(expected_flags):
        assert [obj['node'] for obj in objects if obj['__type__'] == 'cc.LabelExt'] == [label['node']]


@pytest.mark.parametrize(('overrides', 'capabilities', 'font_uuid'), [
    pytest.param({}, {}, FONT_UUID, id='unsupported-target'),
    pytest.param({}, {'labelOverflow': True}, None, id='system-font'),
    pytest.param({'MultiLine': '1'}, {'labelOverflow': True}, FONT_UUID, id='multiline'),
    pytest.param({'$Text': 'first\nsecond'}, {'labelOverflow': True}, FONT_UUID, id='explicit-line-break'),
    pytest.param({'Vertical': '1'}, {'labelOverflow': True}, FONT_UUID, id='vertical'),
    pytest.param({'AutoSize': '1'}, {'labelOverflow': True}, FONT_UUID, id='autosize'),
    pytest.param({'Width': '0'}, {'labelOverflow': True}, FONT_UUID, id='nonpositive-width'),
    pytest.param({'Width': '0.5'}, {'labelOverflow': True}, FONT_UUID, id='truncates-to-zero-width'),
    pytest.param({'Height': '0'}, {'labelOverflow': True}, FONT_UUID, id='nonpositive-height'),
])
def test_ineligible_label_overflow_keeps_existing_display(overrides, capabilities, font_uuid):
    section = text_section(**overrides, ShowAll='0', AutoEtc='1', AutoTip='1')
    assets = {'hdCapabilities': capabilities}
    _, objects, _ = build({'Caption': section}, visual_assets=assets, font_uuid=font_uuid)
    baseline = {key: value for key, value in section.items() if key not in {'AutoEtc', 'AutoTip'}}
    _, original, _ = build({'Caption': baseline}, visual_assets=assets, font_uuid=font_uuid)

    label = labels_in(objects)['Caption']
    expected = labels_in(original)['Caption']
    assert '_autoEtc' not in label and '_autoTip' not in label
    for field in ('_N$overflow', '_enableWrapText', '_string', '_N$string'):
        assert label[field] == expected[field]


def test_fixed_auto_tip_does_not_get_measured_as_a_centered_row():
    sections, facts = centered_fixture()
    sections['Value']['AutoTip'] = '1'
    report = {'warnings': [], 'errors': []}
    builder = PrefabBuilder('Root', sections, report, Resolver(), layout_facts=facts, font_uuid=FONT_UUID,
                            visual_assets={'hdCapabilities': {'labelOverflow': True}})
    objects = builder.build()

    assert builder.layout_arrangements['Row']['layout_type'] == 4
    assert 'Value' in builder.visual_bindings['Row']['layoutArrangement']['independentLabels']
    assert objects[builder.node_ids['Row']]['_contentSize']['width'] == 222
    assert labels_in(objects)['Value']['_autoTip'] is True


def test_label_overflow_round_trips_through_installed_dx_exporter(tmp_path):
    schema = EXPORTER / 'CreatorReader.fbs'
    font = DEFAULT_ASSETS_ROOT / 'Fonts/fzht_GBK.TTF'
    if (not shutil.which('node') or not (EXPORTER / 'bin/flatc.exe').is_file()
            or not font.with_suffix(font.suffix + '.meta').is_file() or not schema.is_file()
            or 'autoTip:bool' not in schema.read_text(encoding='utf-8-sig')):
        pytest.skip('requires installed DX Label overflow exporter, Node and font')
    manifest = {'inputs': []}
    assert load_hd_project(DX, manifest)
    assert manifest['hdCapabilities']['labelOverflow']
    font_uuid = json.loads(font.with_suffix(font.suffix + '.meta').read_text(encoding='utf-8-sig'))['uuid']
    _, objects, _ = build({
        'Ellipsis': text_section(ShowAll='0', AutoEtc='1'),
        'Hover': text_section(AutoTip='1', EventID='1'),
        'Both': text_section(AutoEtc='1', AutoTip='1'),
        'Full': text_section(AutoEtc='1'),
    }, visual_assets=manifest, font_uuid=font_uuid)

    prefab = tmp_path / 'Labels.prefab'
    generation = execute_plan(plan_for(objects), prefab, tmp_path / 'generation.json')
    assert generation['ok'], generation
    assert generation['validation']['errors'] == 0
    result = subprocess.run(['node', Path(__file__).with_name('verify_hd_export.js'), prefab, DX],
                            capture_output=True, encoding='utf-8', timeout=60)
    assert result.returncode == 0, result.stderr

    def exported_labels(tree):
        if tree['object_type'] == 'Label':
            yield tree['object']['node']['name'], tree['object']
        for child in tree.get('children', []):
            yield from exported_labels(child)

    decoded = dict(exported_labels(json.loads(result.stdout)['root']))
    for name, expected in {'Ellipsis': (True, False), 'Hover__text': (False, True), 'Both': (True, True),
                           'Full': (False, False)}.items():
        label = decoded[name]
        assert (label.get('autoEtc', False), label.get('autoTip', False)) == expected
        assert label.get('overflowType', 'None') == ('Clamp' if any(expected) else 'None')
        assert label.get('enableWrap', False) is False
        assert label['fontType'] == 'TTF'
        assert label['labelText'] == FULL_TEXT
