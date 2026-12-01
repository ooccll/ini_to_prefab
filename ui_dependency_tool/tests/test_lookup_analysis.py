from ui_dependency_tool.scanner import scan


def make_client(tmp_path, lua):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default.parent.parent / "Script").mkdir()
    (default / "A.ini").write_text("""[A]
._WndType=WndFrame
._Parent=Normal
[Host]
._WndType=WndContainer
._Parent=A
RefPath=B.ini
RefNode=Template
[Handle_A]
._WndType=Handle
._Parent=A
ExportToLua=hList
[Item]
._WndType=Handle
._Parent=Handle_A
""", encoding="gbk")
    (default / "B.ini").write_text("""[Template]
._WndType=WndContainer
[Handle_B]
._WndType=FlexHandle
._Parent=Template
[Tree]
._WndType=TreeLeaf
._Parent=Handle_B
[Nested]
._WndType=Handle
._Parent=Tree
""", encoding="gbk")
    (default / "A.lua").write_text(lua, encoding="gbk")
    return default


def test_lookup_follows_reference_mount_and_handle_subclasses(tmp_path):
    default = make_client(tmp_path, '''local frame = Station.Lookup("Normal/A")
local list = Station.Lookup("Normal/A/host/TEMPLATE", "Tree/Nested")
list:AppendItemFromIni("A.ini", "Item")
local ref = frame:Lookup("Host").Ref
ref:GetParent():Lookup("template", "Tree/Nested"):AppendItemFromIni("A.ini", "Item")
ref:Lookup(".."):Search("Nested"):AppendItemFromIni("A.ini", "Item")
ref:Search("nested"):AppendItemFromIni("A.ini", "Item")
Station.Lookup("Normal/A/Host/Template/..", ""):AppendItemFromIni("A.ini", "Item")
''')
    report, _ = scan(default)
    results = [record for record in report["records"] if record["kind"] == "lua_load"]
    assert len(results) == 5
    assert [r["status"] for r in results] == ["resolved"] * 3 + ["unresolved"] * 2
    for row in results[:3]:
        relation, = row["relations"]
        assert relation["host_ini"] == "ui/Config/Default/A.ini"
        assert relation["receiver_ini"] == "ui/Config/Default/B.ini"
        assert relation["host_path"] == "A/Host/Template/Handle_B/Tree/Nested"


def test_open_window_uses_runtime_name_and_checks_for_existing_frames(tmp_path):
    default = make_client(tmp_path, '''local frame = Wnd["LookupWindow"]("a")
frame.hList:AppendItemFromIni("A.ini", "Item")
Station.SearchFrame("A").hList:AppendItemFromIni("A.ini", "Item")
local renamed = Wnd.OpenWindow("A.ini", "Alias")
renamed.hList:AppendItemFromIni("A.ini", "Item")
renamed.Lookup(renamed, "", ""):AppendItemFromIni("A.ini", "Item")
renamed.Lookup("", ""):AppendItemFromIni("A.ini", "Item")
local conflicting = Station.OpenWindow("A.ini", "Existing")
conflicting.hList:AppendItemFromIni("A.ini", "Item")
local Station = {}
Station.OpenWindow("A.ini", "Alias").hList:AppendItemFromIni("A.ini", "Item")
''')
    (default / "Existing.ini").write_text("[Existing]\n._WndType=WndFrame\n._Parent=Normal\n", encoding="gbk")
    report, _ = scan(default)
    results = [record for record in report["records"] if record["kind"] == "lua_load"]
    assert len(results) == 7
    assert [r["status"] for r in results] == ["resolved"] * 4 + ["unresolved"] * 3
    assert [r["relations"][0]["host_path"] for r in results[:4]] == ["A/Handle_A"] * 2 + ["Alias/Handle_A"] * 2


def test_nested_references_keep_intermediate_ini_evidence(tmp_path):
    default = make_client(tmp_path, '''local list = Station.Lookup("Normal/A/Host/Template/Outer/Pane", "")
list:AppendItemFromIni("A.ini", "Item")
''')
    with (default / "B.ini").open("a", encoding="gbk") as ini:
        ini.write("[Outer]\n._WndType=WndContainer\n._Parent=Template\nRefPath=C.ini\nRefNode=Pane\n")
    (default / "C.ini").write_text(
        "[Pane]\n._WndType=WndContainer\n[Handle_C]\n._WndType=Handle\n._Parent=Pane\n", encoding="gbk"
    )
    report, _ = scan(default)
    record, = [r for r in report["records"] if r["kind"] == "lua_load"]
    assert record["status"] == "resolved"
    relation, = record["relations"]
    assert relation["receiver_ini"] == "ui/Config/Default/C.ini"
    assert {item["file"] for item in relation["evidence"]} == {
        "ui/Config/Default/A.lua", "ui/Config/Default/A.ini", "ui/Config/Default/B.ini"
    }
