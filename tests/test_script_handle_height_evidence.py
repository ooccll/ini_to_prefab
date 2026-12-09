from pathlib import Path
import subprocess

import pytest

from ini_to_prefab.audit import audit_ini, lua_facts, script_handle_height_facts
from ini_to_prefab.core import ConversionOptions, create_migration_plan
from ini_to_prefab.script_handle_height_evidence import detect_script_handle_heights
from ini_to_prefab.toolkit import tool


SECTIONS = {
    'Panel': {'._WndType': 'WndFrame', 'ScriptFile': r'UI\Config\Default\Panel.lua'},
    'Flow': {'._WndType': 'WndFlexContainer', '._Parent': 'Panel', 'AutoLength': '1', 'ExportToLua': 'hFlow'},
    'Body': {'._WndType': 'WndWindow', '._Parent': 'Flow'},
    'Message': {'._WndType': 'Handle', '._Parent': 'Body', 'HandleType': '3', 'ExportToLua': 'hMessage'},
}
BINDINGS = '''local hFlow = frame.hFlow
    local body = frame.hMessage'''
REFRESH = '''body:SetHeightByAllItemHeight()
    body:RefeshAnchorPosSize()
    hFlow:FormatAllContentPos()'''


def _script(*, bindings=BINDINGS, statements=REFRESH):
    return f'function Relayout(frame)\n    {bindings}\n    {statements}\nend'


def test_grouped_ini_discovers_declared_lua_and_records_height_chain(tmp_path):
    default = tmp_path / 'ui/Config/Default'
    group = default / 'Panel'
    group.mkdir(parents=True)
    source = default / 'Panel.lua'
    source.write_text(_script(statements='body:FormatAllItemPos(); ' + REFRESH), encoding='ascii')
    lua = lua_facts(group / 'Panel.ini', SECTIONS, [])

    entry, = lua['files']
    assert Path(entry['path']) == source and entry['sha256']
    assert script_handle_height_facts(SECTIONS, lua) == {
        'Message': {'container': 'Flow', 'file': str(source), 'function': 'Relayout'},
    }


@pytest.mark.parametrize('source', [
    _script(statements='--[[ ' + REFRESH + ' ]]'),
    _script(statements='local example = [=[ ' + REFRESH + ' ]=]'),
    _script(statements='local function unrelated(body) ' + REFRESH + ' end'),
    _script(statements='body = OtherMessage\n' + REFRESH),
    _script(statements='if enabled then local body = OtherMessage\n' + REFRESH + '\nend'),
    _script(bindings='local hFlow = frame.hFlow\n    frame = other\n    local body = frame.hMessage'),
    _script(bindings=BINDINGS.replace('frame.hMessage', 'other.hMessage')),
])
def test_unproven_resize_chain_is_not_evidence(source):
    assert detect_script_handle_heights(SECTIONS, [('Panel.lua', source)]) == {}


def test_multiple_sources_with_matching_exports_are_ambiguous():
    assert detect_script_handle_heights(SECTIONS, [('Panel.lua', _script()), ('Other.lua', _script())]) == {}


def test_script_resize_call_does_not_change_the_prefab_plan(tmp_path):
    client = tmp_path / 'client'
    ini = client / 'ui/Config/Default/Panel.ini'
    ini.parent.mkdir(parents=True)
    sections = {name: dict(cfg, Width='100', Height='40') for name, cfg in SECTIONS.items()}
    sections['Body'].update(StretchAnchorDst=',', StretchAnchorArgs='true,0,true,0')
    sections['Message']['HAlign'] = '1'
    commands = '\n'.join(f'set {name} {key} {value}' for name, cfg in sections.items() for key, value in cfg.items())
    subprocess.run([tool('ini_tool'), 'batch', ini, '-', '--input-encoding', 'utf8'],
                   input=commands.encode(), capture_output=True, check=True)
    caps = dict.fromkeys(('layoutAutoLength', 'layoutArrangement', 'widgetSizeAnchor'), True)
    options = ConversionOptions(ini, tmp_path / 'output', client, visual_assets={
        'hdCapabilities': caps, 'fonts': {}, 'inputs': [], 'unknowns': []})
    static = create_migration_plan(options, audit_ini(ini))['graphPlan']
    ini.with_suffix('.lua').write_text(_script(), encoding='ascii')
    audit = audit_ini(ini)
    assert 'Message' in audit['scriptHandleHeights']
    assert create_migration_plan(options, audit)['graphPlan'] == static
    names = {n['key']: n['name'] for n in static['nodes']}
    modes = {names[c['node']]: c['attrs']['_resize'] for c in static['components'] if c['type'] == 'cc.Layout'}
    assert modes == {'Flow': 1, 'Message': 0}
