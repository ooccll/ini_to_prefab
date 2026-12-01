from ui_dependency_tool.scanner import scan


def collect(tmp_path, lua):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    ini = default / "Panel.ini"
    ini.write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[Window]
._WndType=WndWindow
._Parent=Panel
[List]
._WndType=Handle
._Parent=Window
[Item1]
._WndType=Handle
._Parent=List
""", encoding="utf-8")
    ini.with_suffix(".lua").write_text(lua, encoding="utf-8")
    report, _ = scan(ini)
    return report["records"]


def test_method_receiver_evaluated_once_before_arguments(tmp_path):
    rows = collect(tmp_path, '''
local view = {host = Station.Lookup("Normal/Panel/Window", ""), count = 0}
function view:render(section)
    self.host:AppendItemFromIni("Panel.ini", section)
end
local function getView()
    view.count = view.count + 1
    return view
end
getView():render(FormatString("Item<d0>", view.count))
''')
    assert rows[0]["status"] == "resolved"
    assert {(r["host_node"], r["target_node"]) for r in rows[0]["relations"]} == {("List", "Item1")}


def test_deep_getters_and_recursive_getter(tmp_path):
    getters = ["local function frame1() return Wnd.LookupWindow('Panel') end"]
    getters += [f"local function frame{i}() return frame{i - 1}() end" for i in range(2, 9)]
    rows = collect(tmp_path, "\n".join(getters) + '''
local view = frame8()
view:Lookup("Window", ""):AppendItemFromIni("Panel.ini", "Item1")
local function cycle() return cycle() end
cycle():AppendItemFromIni("Panel.ini", "Item1")
''')
    assert [row["status"] for row in rows] == ["resolved", "unresolved"]


def test_runtime_child_proves_parent_without_guessing_its_section(tmp_path):
    rows = collect(tmp_path, '''
local root = Wnd.LookupWindow("Panel")
local list = root:Lookup("Window", "")
local child = list:Lookup(0)
child:AppendItemFromIni("Panel.ini", "Item1")
child:GetRoot():Lookup("Window", ""):AppendItemFromIni("Panel.ini", "Item1")
child:GetParent():AppendItemFromIni("Panel.ini", "Item1")
root:GetFirstChild():GetParent():Lookup("Window", ""):AppendItemFromIni("Panel.ini", "Item1")
list:Lookup(999):GetParent():AppendItemFromIni("Panel.ini", "Item1")
child:ChangeRelation(anotherList)
child:GetParent():AppendItemFromIni("Panel.ini", "Item1")
''')
    assert [row["status"] for row in rows] == ["unresolved", "resolved", "resolved", "resolved", "unresolved", "unresolved"]
    assert all(row["relations"][0]["host_path"] == "Panel/Window/List" for row in rows[1:4])


def test_format_string_respects_shadowing_and_unsupported_expressions(tmp_path):
    records = collect(tmp_path, '''
local host = Station.Lookup("Normal/Panel/Window", "")
local num = tostring(1)
host:AppendItemFromIni("Panel.ini", FormatString("<D1><d0>", num, "Item"))
host:AppendItemFromIni("Panel.ini", FormatString("Item{D0 + 1}", 0))
local FormatString = unknownFormatter
host:AppendItemFromIni("Panel.ini", FormatString("Item<D0>", 1))
''')
    assert [row["status"] for row in records] == ["resolved", "unresolved", "unresolved"]


def test_optional_lookup_or_open_returns_the_same_frame(tmp_path):
    records = collect(tmp_path, '''
local function visible()
    local panel = Wnd.LookupWindow("Panel")
    if panel:IsVisible() then return panel end
end
local panel = visible() or Wnd.OpenWindow("Panel")
panel:Lookup("Window", ""):AppendItemFromIni("Panel.ini", "Item1")
''')
    assert records[0]["status"] == "resolved"
    assert records[0]["relations"][0]["host_path"] == "Panel/Window/List"


def test_for_return_reaches_caller_and_respects_early_exit(tmp_path):
    rows = collect(tmp_path, '''
local host = Station.Lookup("Normal/Panel/Window", "")
local function hasReward(data)
    for _, row in pairs(data) do
        if row.enabled then return true end
    end
end
if hasReward(runtimeData) then host:AppendItemFromIni("Panel.ini", "Item1") end
local function selectItem()
    for i = 1, 2 do return "Item" .. i end
    return "List"
end
host:AppendItemFromIni("Panel.ini", selectItem())
local function stopped()
    for i = 1, 1 do
        if true then break end
        return "List"
    end
end
host:AppendItemFromIni("Panel.ini", stopped())
''')
    assert [row["status"] for row in rows] == ["resolved", "resolved", "unresolved"]
    assert [r["target_node"] for r in rows[1]["relations"]] == ["Item1"]


def test_cache_argument_types_and_arity_match_native_api(tmp_path):
    rows = collect(tmp_path, '''
local frame = Wnd.LookupWindow("Panel")
local list = frame:Lookup("Window", "")
local cache = frame:CreateItemData("Panel.ini", "Item1")
local item = list:AppendItemFromData(cache, 12)
if item:GetName() == "12" then item:AppendItemFromData(cache) end
list:AppendItemFromData(cache, {})
list:AppendItemFromData(cache, "ValidName", true)
''')
    assert [row["status"] for row in rows] == ["resolved"] * 3 + ["unresolved"] * 2
    assert rows[2]["relations"][0]["host_path"] == "Panel/Window/List/12"
