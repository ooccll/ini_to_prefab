from ui_dependency_tool.tests.test_template_data_flow import scan_screen


def test_guard_proves_value_used_in_path_and_cache_key(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local templates = {Left = "Full", Right = "Short"}
function Update(side)
    if side == "Left" then
        frame:Lookup("", side):AppendItemFromIni("Screen.ini", templates[side])
    elseif "Right" == side then
        frame:Lookup("", side):AppendItemFromIni("Screen.ini", templates[side])
    else
        frame:Lookup("", side):AppendItemFromIni("Screen.ini", templates[side])
    end
end
''')
    assert {r['host_node'] for r in rows[5]['relations']} == {'Left'}
    assert {r['target_node'] for r in rows[5]['relations']} == {'Full'}
    assert {r['host_node'] for r in rows[7]['relations']} == {'Right'}
    assert {r['target_node'] for r in rows[7]['relations']} == {'Short'}
    assert rows[9]['status'] == 'unresolved'


def test_shared_configuration_keeps_correlated_path_and_template(tmp_path):
    rows = scan_screen(tmp_path, '''local settings = {}
if choose then
    settings.host = "Left"
    settings.template = "Full"
else
    settings.host = "Right"
    settings.template = "Short"
end
local frame = Station.Lookup("Normal/Screen")
frame:Lookup("", settings.host):AppendItemFromIni("Screen.ini", settings.template)
''')
    row = rows[10]
    assert row['status'] == 'resolved'
    assert {(r['host_node'], r['target_node']) for r in row['relations']} == {('Left', 'Full'), ('Right', 'Short')}


def test_shared_module_initialization_preserves_unknown_path(tmp_path):
    rows = scan_screen(tmp_path, '''module("Screen", ExportExternalLib)
local settings = {}
function Init()
    if runtime then settings.ini = "Screen.ini" else settings.ini = GetIni() end
    local frame = Station.Lookup("Normal/Screen")
    frame:Lookup("", "Left"):AppendItemFromIni(settings.ini, "Full")
end
''')
    row = rows[6]
    assert row['status'] == 'resolved'
    assert row['relations'][0]['target_node'] == 'Full'
    assert any('ini_expression_unresolved' in r['reasons'] for r in row['other_contexts'])
