from collections import OrderedDict

import pytest

from ini_to_prefab.core import PrefabBuilder
from ini_to_prefab.planning import EXISTING_COMPONENT_TYPES, execute_plan, symbolic_plan
from ini_to_prefab.toolkit import read_json, verify_tools


class Resolver:
    def resolve(self, image, frame, image_type=0):
        return {'uuid': f'frame-{frame}', 'atlas_uuid': 'atlas', 'width': 20, 'height': 20}


def build(children, **kwargs):
    sections = OrderedDict({'Root': {'._WndType': 'WndFrame', 'Width': '100', 'Height': '100'}, **children})
    report = {'warnings': [], 'errors': []}
    b = PrefabBuilder('Root', sections, report, Resolver(), **kwargs)
    return b, b.build(), report


def plan_for(objects, warnings=None):
    return {'kind': 'ini-migration-plan', 'inputs': [], 'resources': [],
        'toolHashes': {r['path']: r['actual'] for r in verify_tools()['files']},
        'graphPlan': symbolic_plan(objects, 'existing-only'), 'simplifications': [], 'bindings': {},
        'warnings': warnings or [], 'adapterContract': {'required': False}}


def test_native_conversion_does_not_generate_scripts_or_disable_layout(tmp_path):
    b, objects, report = build({
        'Handle': {'._WndType': 'Handle', '._Parent': 'Root', 'HandleType': '3', 'Width': '100', 'Height': '50'},
        'Item': {'._WndType': 'Image', '._Parent': 'Handle', 'Width': '20', 'Height': '20'},
        'Text': {'._WndType': 'Text', '._Parent': 'Root', 'Width': '50', 'Height': '20',
                 '$Text': 'long text', 'OrgText': '1', 'AutoEtc': '1'},
        'Flex': {'._WndType': 'FlexHandle', '._Parent': 'Root'},
        'Bar': {'._WndType': 'WndNewScrollBar', '._Parent': 'Root'},
        'Toggle': {'._WndType': 'WndCheckBox', '._Parent': 'Root', 'Image': 'a',
                   'CheckAndEnable': '2', 'UnCheckAndEnable': '1'},
        'Animate': {'._WndType': 'Animate', '._Parent': 'Root', 'Image': 'a', 'Group': '2'},
    }, visual_assets={'fonts': {}, 'images': {'a': {'rawPath': 'a', 'groups': {
        '1': [{'frame_index': 1, 'interval_ms': 100}],
        '2': [{'frame_index': 2, 'interval_ms': 100}, {'frame_index': 3, 'interval_ms': 200}]}}}})
    plan = plan_for(objects, report['warnings'])
    assert all(c['type'] in EXISTING_COMPONENT_TYPES for c in plan['graphPlan']['components'])
    layout = next(c for c in plan['graphPlan']['components'] if c['type'] == 'cc.Layout')
    assert layout['attrs']['_enabled'] is True
    assert b.visual_bindings['Animate']['playbackImplemented'] is False
    assert any(w['code'] == 'native_behavior_partial' and w['node'] == 'Toggle' for w in report['warnings'])
    assert any(w['code'] == 'container_mapping_requires_decision' and w['node'] == 'Flex' for w in report['warnings'])
    out = tmp_path / 'assets/Prefab/Test.prefab'
    execute_plan(plan, out, tmp_path / 'generation.json', dry_run=True)
    assert not (tmp_path / 'assets').exists()
    result = execute_plan(plan, out, tmp_path / 'generation.json')
    assert result['ok'] and result['validation']['errors'] == 0
    assert 'runtimeAssets' not in result
    assert not (tmp_path / 'assets/Scripts').exists()
    assert not (tmp_path / 'assets/Animation').exists()
    assert not list(tmp_path.rglob('*.js'))
    assert all(o['__type__'].startswith('cc.') for o in read_json(out))


@pytest.mark.parametrize('runtime_assets,component', [([{'path': 'Scripts/old.js'}], None),
    ([], '7ff48jQPlZVAruFHuweAq70'), ([], 'cc.LegacyInventedComponent')])
@pytest.mark.parametrize('dry_run', [True, False])
def test_old_script_plans_are_rejected_before_any_write(tmp_path, runtime_assets, component, dry_run):
    _, objects, _ = build({})
    plan = plan_for(objects)
    plan['runtimeAssets'] = runtime_assets
    if component:
        plan['graphPlan']['components'].append({'key': 'old', 'node': plan['graphPlan']['root'],
                                              'type': component, 'attrs': {}})
    with pytest.raises(ValueError, match='regenerate'):
        execute_plan(plan, tmp_path / 'assets/Prefab/Old.prefab', tmp_path / 'report.json', dry_run=dry_run)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('settings,mode,partial', [
    ({'Type': '2', 'MultiLine': '0', 'Password': '0'}, 6, False),  # LoginRename / Edit_Answer
    ({'Type': '2'}, 6, False),
    ({'Type': '2', 'MultiLine': '1'}, 0, False),
    ({'Type': '2', 'MultiLine': '1', 'Password': '1'}, 6, False),
    ({'Type': '1'}, 6, True),
    ({'Type': '1', 'MultiLine': '1'}, 0, True),
    ({'Type': '0'}, 2, False),
    ({'Type': '0', 'MultiLine': '1'}, 2, True),
    ({}, 2, False),
])
def test_native_editbox_input_mode(settings, mode, partial):
    _, objs, report = build({'Edit': {'._WndType': 'WndEdit', '._Parent': 'Root', **settings}})
    edit = next(obj for obj in objs if obj['__type__'] == 'cc.EditBox')
    assert edit['_N$inputMode'] == mode
    warnings = [w for w in report['warnings'] if w['code'] == 'editbox_input_mode_partial']
    assert len(warnings) == int(partial)
    if partial:
        assert warnings[0]['node'] == 'Edit'
        assert warnings[0]['source'] == {key: settings.get(key, '0') for key in ('Type', 'MultiLine', 'Password')}


def test_native_editbox_keeps_correct_references_and_placeholder_styles():
    _, objs, report = build({'Edit': {'._WndType': 'WndEdit', '._Parent': 'Root', 'Width': '100', 'Height': '40',
        'PaddingLeft': '4', 'PaddingRight': '6', 'PaddingTop': '3', 'PaddingBottom': '5',
        '$Text': 'KEY', 'TableType': '0', '$Placeholder': 'KEY', 'PlaceholderTableType': '1',
        'PlaceholderFontScheme': '2', 'PlaceholderFontColor': 'red', 'PlaceholderAlpha': '123',
        'PlaceholderHAlign': '2', 'PlaceholderVAlign': '0', 'Password': '1'}},
        string_tables={0: {'KEY': 'global'}, 1: {'KEY': 'private'}}, colors={'red': (250, 0, 0)},
        visual_assets={'images': {}, 'fonts': {}, 'fontStyles': {'2': {'fontUuid': 'font2', 'fontSize': 24, 'color': [0, 0, 0]}}})
    edit = next(o for o in objs if o.get('__type__') == 'cc.EditBox')
    assert edit['_string'] == 'global'
    assert edit['_N$inputFlag'] == 0 and edit['_N$inputMode'] == 2
    assert 'textLabel' not in edit and 'inputFlag' not in edit
    text, placeholder = (objs[edit[key]['__id__']] for key in ('_N$textLabel', '_N$placeholderLabel'))
    assert placeholder['_string'] == 'private'
    assert text['__type__'] == placeholder['__type__'] == 'cc.Label'
    assert text['_string'] == '\u25cf' * 6
    assert placeholder['_N$file'] == {'__uuid__': 'font2'} and placeholder['_fontSize'] == 24
    node = objs[placeholder['node']['__id__']]
    assert node['_contentSize']['width'] == 90 and node['_contentSize']['height'] == 32
    assert node['_opacity'] == 123 and node['_color']['r'] == 250
    assert any(w['code'] == 'native_behavior_partial' and w['node'] == 'Edit' for w in report['warnings'])
