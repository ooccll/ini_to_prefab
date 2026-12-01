import pytest

from ui_dependency_tool.scanner import scan


def scan_dynamic(tmp_path, script):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    ini = default / "Screen.ini"
    ini.write_text("""[Screen]
._WndType=WndFrame
._Parent=Normal
[Root]
._WndType=Handle
._Parent=Screen
[Left]
._WndType=Handle
._Parent=Root
[Right]
._WndType=Handle
._Parent=Root
[Container]
._WndType=WndContainer
._Parent=Screen
[Row]
._WndType=Handle
[Content]
._WndType=Handle
._Parent=Row
[WindowRow]
._WndType=WndWindow
[WindowRoot]
._WndType=Handle
._Parent=WindowRow
[Child]
._WndType=Handle
""", encoding="utf-8")
    (default / "Screen.lua").write_text(script, encoding="utf-8")
    report, _ = scan(ini)
    return {row["line"]: row for row in report["records"]}


@pytest.mark.parametrize("load", [
    'list:AppendItemFromIni("Screen.ini", "Row", "Instance")',
    'list:AppendItemFromData(frame:CreateItemData("Screen.ini", "Row"), "Instance")',
])
def test_lookup_named_dynamic_instance_and_its_child(tmp_path, load):
    rows = scan_dynamic(tmp_path, f'''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
{load}
local row = list:Lookup("Instance/Content")
row:AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[5]["status"] == "resolved"
    assert rows[5]["relations"][0]["host_path"] == "Screen/Root/Left/Instance/Content"


def test_lookup_named_dynamic_window_and_root_handle(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local container = frame:Lookup("Container")
container:AppendContentFromIni("Screen.ini", "WindowRow", "Instance")
frame:Lookup("Container/instance", ""):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[4]["status"] == "resolved"
    assert rows[4]["relations"][0]["host_path"] == "Screen/Container/Instance/WindowRoot"


def test_dynamic_lookup_keeps_branch_parent_and_template_paired(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list
if RuntimeChoice() then
    list = frame:Lookup("", "Left")
    list:AppendItemFromIni("Screen.ini", "Row", "Instance")
else
    list = frame:Lookup("", "Right")
end
list:Lookup("Instance"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[9]["status"] == "resolved"
    assert {r["host_path"] for r in rows[9]["relations"]} == {"Screen/Root/Left/Instance"}
    assert rows[9]["other_contexts"][0]["reasons"] == ["receiver_unresolved"]


def test_dynamic_lookup_does_not_leak_between_independent_entries(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
function CreateRows()
    list:AppendItemFromIni("Screen.ini", "Row", "Instance")
end
function Refresh()
    list:Lookup("Instance"):AppendItemFromIni("Screen.ini", "Child")
end
''')
    assert rows[7]["status"] == "unresolved"


@pytest.mark.parametrize("mutation", [
    "list:Clear()", "list:RemoveItem(0)",
    'list:Lookup("Instance"):SetName("Other")',
    'list:Lookup("Instance"):ChangeRelation(frame:Lookup("", "Right"))',
    'list:AppendItemFromIni("Screen.ini", "Row", "Instance")',
    'list:AppendItemFromIni("Screen.ini", "Row", RuntimeName())',
])
def test_dynamic_lookup_rejects_deleted_renamed_or_ambiguous_instances(tmp_path, mutation):
    rows = scan_dynamic(tmp_path, f'''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
list:AppendItemFromIni("Screen.ini", "Row", "Instance")
{mutation}
list:Lookup("Instance"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[5]["status"] == "unresolved"


def test_dynamic_lookup_rejects_static_name_collision(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "")
list:AppendItemFromIni("Screen.ini", "Row", "Left")
list:Lookup("Left"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[4]["status"] == "unresolved"


def test_window_destroy_invalidates_dynamic_lookup(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local container = frame:Lookup("Container")
local window = container:AppendContentFromIni("Screen.ini", "WindowRow", "Instance")
window:Destroy()
container:Lookup("Instance", ""):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[5]["status"] == "unresolved"


def test_initial_clear_allows_a_new_named_instance(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
list:Clear()
list:AppendItemFromIni("Screen.ini", "Row", "Instance")
list:Lookup("Instance"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[5]["status"] == "resolved"


def test_alternative_templates_do_not_simultaneously_populate_dynamic_index(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
list:AppendItemFromIni("Screen.ini", RuntimeChoice() and "Row" or "Child")
list:Lookup("Row"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[3]["status"] == "resolved"
    assert rows[4]["status"] == "unresolved"


def test_unknown_load_cannot_preserve_an_older_matching_dynamic_index(tmp_path):
    rows = scan_dynamic(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local list = frame:Lookup("", "Left")
list:AppendItemFromIni("Screen.ini", "Row", "Instance")
list:AppendItemFromIni(RuntimeIni(), RuntimeSection(), "Instance")
list:Lookup("Instance"):AppendItemFromIni("Screen.ini", "Child")
''')
    assert rows[5]["status"] == "unresolved"
