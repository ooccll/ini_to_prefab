import pytest

from ui_dependency_tool.scanner import scan


def scan_screen(tmp_path, script):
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
[Full]
._WndType=Handle
[FullChildren]
._WndType=Handle
._Parent=Full
[Short]
._WndType=Handle
[ShortChildren]
._WndType=Handle
._Parent=Short
[Child]
._WndType=Handle
""", encoding="utf-8")
    (default / "Screen.lua").write_text(script, encoding="utf-8")
    report, _ = scan(ini)
    return {row["line"]: row for row in report["records"]}


def test_cached_instances_preserve_paired_branch_state(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local full = frame:CreateItemData("Screen.ini", "Full")
local short = frame:CreateItemData("Screen.ini", "Short")
local receiver, cache, suffix
if ChooseLayout() then
    receiver, cache, suffix = frame:Lookup("", "Left"), full, "Full"
else
    receiver, cache, suffix = frame:Lookup("", "Right"), short, "Short"
end
local row = receiver:AppendItemFromData(cache)
if row:GetName() == suffix then
    row:Lookup(suffix .. "Children"):AppendItemFromIni("Screen.ini", "Child")
else
    row:AppendItemFromIni("Screen.ini", "Child")
end
''')
    assert {(r["host_node"], r["target_node"], r["instance_name"]) for r in rows[10]["relations"]} == {
        ("Left", "Full", "Full"), ("Right", "Short", "Short"),
    }
    assert {r["host_path"] for r in rows[12]["relations"]} == {
        "Screen/Root/Left/Full/FullChildren", "Screen/Root/Right/Short/ShortChildren",
    }
    assert rows[14]["status"] == "unresolved"
    assert rows[14]["relations"] == []


def test_cached_result_uses_rename_and_rejects_explicit_nil(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local full = frame:CreateItemData("Screen.ini", "Full")
local list = frame:Lookup("", "")
local invalid = list:AppendItemFromData(full, nil)
local row = list:AppendItemFromData(full, "Item_1")
if row:GetName() == "Item_1" then
    row:Lookup("FullChildren"):AppendItemFromData(full)
end
''')
    assert rows[4]["status"] == "unresolved"
    assert rows[4]["reasons"] == ["invalid_instance_name"]
    assert rows[5]["relations"][0]["instance_name"] == "Item_1"
    assert rows[7]["relations"][0]["host_path"] == "Screen/Root/Item_1/FullChildren"


@pytest.mark.parametrize(("first_check", "opposite_check"), [
    ("isFull", "not isFull"),
    ('isFull == "full"', '"full" ~= isFull'),
])
def test_closure_and_repeated_guard_observe_each_branch(tmp_path, first_check, opposite_check):
    rows = scan_screen(tmp_path, f'''local frame = Station.Lookup("Normal/Screen")
local full = frame:CreateItemData("Screen.ini", "Full")
local short = frame:CreateItemData("Screen.ini", "Short")
function Refresh(isFull)
    local receiver
    local function append(cache)
        receiver:AppendItemFromData(cache)
    end
    if {first_check} then
        receiver = frame:Lookup("", "Left")
    else
        receiver = frame:Lookup("", "Right")
    end
    if {opposite_check} then
        append(short)
    else
        append(full)
    end
end
''')
    assert {(r["host_node"], r["target_node"]) for r in rows[7]["relations"]} == {
        ("Left", "Full"), ("Right", "Short"),
    }


def test_closure_write_in_returning_branch_does_not_leak(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local full = frame:CreateItemData("Screen.ini", "Full")
local short = frame:CreateItemData("Screen.ini", "Short")
local cache
local function changeCache()
    cache = short
end
function Refresh(flag)
    cache = full
    if flag then
        changeCache()
        return
    end
    frame:Lookup("", ""):AppendItemFromData(cache)
end
''')
    assert {r["target_node"] for r in rows[14]["relations"]} == {"Full"}


def test_returned_suffix_does_not_pair_with_another_paths_captured_receiver(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local receiver
local function choose(flag)
    if flag then
        receiver = frame:Lookup("", "Left")
        return "Full"
    end
    receiver = frame:Lookup("", "Right")
    return "Short"
end
local suffix = choose(ChooseLayout())
receiver:AppendItemFromIni("Screen.ini", suffix)
''')
    assert all(r["host_node"] != "Right" or r["target_node"] != "Full" for r in rows[12]["relations"])


def test_known_branch_preserves_other_unresolved_receiver(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local full = frame:CreateItemData("Screen.ini", "Full")
local receiver
if ChooseLayout() then
    receiver = frame:Lookup("", "Left")
else
    receiver = GetRuntimeHandle()
end
receiver:AppendItemFromData(full)
''')
    assert rows[9]["status"] == "resolved"
    assert {r["host_node"] for r in rows[9]["relations"]} == {"Left"}
    assert [r["reasons"] for r in rows[9]["other_contexts"]] == [["receiver_unresolved"]]
