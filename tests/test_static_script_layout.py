from copy import deepcopy
from pathlib import Path
import subprocess

import pytest

from ini_to_prefab.audit import audit_ini, discover_lua_facts
from ini_to_prefab.core import ConversionOptions, create_migration_plan
from ini_to_prefab.toolkit import tool
from ini_to_prefab.widget_export import subtree_audit


def write_sections(ini, sections):
    commands = '\n'.join(f'set {name} {key} {value}' for name, cfg in sections.items()
                         for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=commands.encode(), capture_output=True, check=True)


def test_keyboard_keeps_its_sibling_target_when_shared_script_repositions_other_nodes(tmp_path):
    ini = tmp_path / 'ui/Config/Default/Login.ini'
    ini.parent.mkdir(parents=True)
    shared = 'UI/Config/Default/Shared.lua'
    write_sections(ini, {
        'Login': {'._WndType': 'WndFrame', 'Width': '1280', 'Height': '1024', 'ScriptFile': shared},
        'Password': {'._WndType': 'WndWindow', '._Parent': 'Login', 'Width': '567', 'Height': '210',
                     'AnchorDst': 'client', 'AnchorArgs': 'CENTER,CENTER,0,0'},
        'Keyboard': {'._WndType': 'WndWindow', '._Parent': 'Login', 'Width': '379', 'Height': '133',
                     'Left': '586', 'Top': '571', 'AnchorDst': '../Password',
                     'AnchorArgs': 'TOPCENTER,BOTTOMCENTER,0,-40', 'ScriptFile': shared},
    })
    (ini.parent / 'Shared.lua').write_text('other:FormatAllItemPos()', encoding='ascii')
    caps = {'crossWidgets': True, 'widgetFullscreenPosition': True}
    options = ConversionOptions(ini, tmp_path / 'output', tmp_path, visual_assets={
        'hdCapabilities': caps, 'fonts': {}, 'inputs': [], 'unknowns': []})
    result = create_migration_plan(options, audit_ini(ini))
    keyboard = next(row for row in result['positioning']['nodes'] if row['node'] == 'Keyboard')
    assert (keyboard['mode'], keyboard['target'], keyboard['alignMode']) == ('widget_cross_node', 'Password', 2)
    assert all(fact['status'] == 'final' for fact in result['layoutContract']['nodes'].values())


def test_declared_script_with_different_filename_supplies_node_and_module_evidence(tmp_path):
    default = tmp_path / 'ui/Config/Default'
    default.mkdir(parents=True)
    ini = default / 'Panel.ini'
    ini.with_suffix('.lua').write_text('-- entry point', encoding='ascii')
    script = default / 'SharedPanel.lua'
    module = default / 'PanelItems.lua'
    script.write_text('require("PanelItems")\n', encoding='ascii')
    module.write_text('frame:Lookup("Message")\n', encoding='ascii')
    sections = {'Panel': {'._WndType': 'WndFrame', 'ScriptFile': 'ui/Config/Default/SharedPanel.lua'},
                'Message': {'._WndType': 'Handle', '._Parent': 'Panel'}}
    facts = discover_lua_facts(ini, sections, [])
    assert {Path(row['path']) for row in facts['files']} == {ini.with_suffix('.lua'), script, module}
    assert any(row['sections'] == ['Message'] and row['file'] == str(module) for row in facts['evidence'])


@pytest.mark.parametrize('use_subtree', [False, True])
def test_script_measurement_and_old_audits_preserve_static_layout(tmp_path, use_subtree):
    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    sections = {
        'Panel': {'._WndType': 'WndFrame', 'ScriptFile': 'UI/Config/Default/Panel.lua'},
        'Flow': {'._WndType': 'WndFlexContainer', '._Parent': 'Panel', 'AutoLength': '1', 'ExportToLua': 'hFlow'},
        'Body': {'._WndType': 'WndWindow', '._Parent': 'Flow', 'StretchAnchorDst': ',',
                 'StretchAnchorArgs': 'true,0,true,0'},
        'Message': {'._WndType': 'Handle', '._Parent': 'Body', 'HandleType': '3', 'HAlign': '1',
                    'ExportToLua': 'hMessage'},
    }
    write_sections(ini, {name: dict(cfg, Width='100', Height='40') for name, cfg in sections.items()})
    caps = dict.fromkeys(('layoutAutoLength', 'layoutArrangement', 'widgetSizeAnchor'), True)
    options = ConversionOptions(ini, tmp_path / 'output', client, visual_assets={
        'hdCapabilities': caps, 'fonts': {}, 'inputs': [], 'unknowns': []})

    def audit():
        result = audit_ini(ini, probe_hidden_layout=True)
        return subtree_audit(result, 'Flow') if use_subtree else result

    static = create_migration_plan(options, audit())['graphPlan']
    ini.with_suffix('.lua').write_text(
        'function Relayout(frame)\n local flow = frame.hFlow\n local body = frame.hMessage\n'
        ' body:SetHeightByAllItemHeight()\n body:RefeshAnchorPosSize()\n flow:FormatAllContentPos()\nend',
        encoding='ascii')
    current = audit()
    assert 'scriptHandleHeights' not in current
    plan = create_migration_plan(options, current)
    assert plan['graphPlan'] == static
    legacy = deepcopy(current)
    del legacy['layout']['request']['scanLayoutScripts']
    legacy['scriptHandleHeights'] = {'Message': {'container': 'Flow'}}
    for fact in legacy['layout']['nodes'].values():
        fact.update(status='runtime-unknown', rect=None)
    restored = create_migration_plan(options, legacy)
    assert restored['graphPlan'] == static
    assert restored['layoutContract'] == plan['layoutContract']
    assert restored['visualFacts'] == plan['visualFacts']
    names = {n['key']: n['name'] for n in static['nodes']}
    modes = {names[c['node']]: c['attrs']['_resize'] for c in static['components'] if c['type'] == 'cc.Layout'}
    assert modes == {'Flow': 1, 'Message': 0}
