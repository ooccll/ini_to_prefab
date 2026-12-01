from ui_dependency_tool.scanner import scan


def scan_pages(tmp_path, script, duplicate_layer=None):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    ini = default / "A.ini"
    ini.write_text("""[A]
._WndType=WndFrame
._Parent=Normal
[Tabs]
._WndType=WndPageSet
._Parent=A
PageCount=7
Page_0=Left
CheckBox_0=lefttab
Page_1=Right
CheckBox_1=RightTab
Page_2=BrokenPage
CheckBox_2=MissingTab
Page_3=PlainWindow
CheckBox_3=RightTab
Page_4=wrongcase
CheckBox_4=RightTab
Page_5=DelayedPage
CheckBox_5=DelayedPageTab
Page_6=UnregisteredPage
CheckBox_6=DelayedTab
[TabBar]
._WndType=WndContainer
._Parent=Tabs
[LeftTab]
._WndType=WndCheckBox
._Parent=TabBar
[RightTab]
._WndType=WndCheckBox
._Parent=Tabs
[DelayedPageTab]
._WndType=WndCheckBox
._Parent=Tabs
[DelayedTabBar]
._WndType=WndContainer
._Parent=Tabs
UnLoad=1
[DelayedTab]
._WndType=WndCheckBox
._Parent=DelayedTabBar
[Left]
._WndType=WndPage
._Parent=Tabs
[LeftItems]
._WndType=Handle
._Parent=Left
[LeftNested]
._WndType=Handle
._Parent=LeftItems
[Right]
._WndType=WndPage
._Parent=Tabs
[RightItems]
._WndType=Handle
._Parent=Right
[WrongCase]
._WndType=WndPage
._Parent=Tabs
[BrokenPage]
._WndType=WndPage
._Parent=Tabs
[PlainWindow]
._WndType=WndWindow
._Parent=Tabs
[FreePage]
._WndType=WndPage
._Parent=Tabs
[DelayedPage]
._WndType=WndPage
._Parent=Tabs
UnLoad=1
[UnregisteredPage]
._WndType=WndPage
._Parent=Tabs
[LeftTemplate]
._WndType=Handle
[RightTemplate]
._WndType=Handle
[OtherTemplate]
._WndType=Handle
""", encoding="gbk")
    if duplicate_layer:
        (default / "Duplicate.ini").write_text(
            f"[A]\n._WndType=WndFrame\n._Parent={duplicate_layer}\n", encoding="gbk"
        )
    (default / "A.lua").write_text(script, encoding="gbk")
    report, _ = scan(ini)
    return [row for row in report["records"] if row["kind"] == "lua_load"]


def test_active_page_candidates_follow_registered_pairs(tmp_path):
    rows = scan_pages(tmp_path, '''local tabs = Station.Lookup("Normal/A/Tabs")
local page = tabs:GetActivePage()
local name = page:GetName()
if name == "Left" then
    page:Lookup("", ""):AppendItemFromIni("A.ini", "LeftTemplate")
elseif name == "Right" then
    page:Lookup("", ""):AppendItemFromIni("A.ini", "RightTemplate")
else
    page:Lookup("", ""):AppendItemFromIni("A.ini", "OtherTemplate")
end
local check = tabs:GetActiveCheckBox():GetName()
if check == "LeftTab" then
    tabs:Lookup("Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
elseif check == "RightTab" then
    tabs:Lookup("Right", ""):AppendItemFromIni("A.ini", "RightTemplate")
else
    tabs:Lookup("Left", ""):AppendItemFromIni("A.ini", "OtherTemplate")
end
''')
    left = ("A/Tabs/Left/LeftItems", "LeftTemplate")
    right = ("A/Tabs/Right/RightItems", "RightTemplate")
    assert [{(item["host_path"], item["target_node"]) for item in row["relations"]}
            for row in rows] == [{left}, {right}, set(), {left}, {right}, set()]


def test_item_owner_and_named_ancestor_follow_runtime_parents(tmp_path):
    rows = scan_pages(tmp_path, '''local item = Station.Lookup("Normal/A/Tabs/Left", "LeftNested")
item:GetWndOwner():Lookup("", ""):AppendItemFromIni("A.ini", "LeftTemplate")
item:GetAncestor("tAbS"):Lookup("Right", ""):AppendItemFromIni("A.ini", "RightTemplate")
item:GetAncestor("LeftItems"):AppendItemFromIni("A.ini", "OtherTemplate")
item:GetAncestor("leftitems"):AppendItemFromIni("A.ini", "OtherTemplate")
item:GetAncestor("left"):Lookup("", ""):AppendItemFromIni("A.ini", "OtherTemplate")
''')
    assert [row["status"] for row in rows] == ["resolved", "resolved", "resolved", "unresolved", "unresolved"]
    assert [row["relations"][0]["host_path"] for row in rows[:3]] == [
        "A/Tabs/Left/LeftItems", "A/Tabs/Right/RightItems", "A/Tabs/Left/LeftItems"
    ]


def test_lookup_consumes_one_finite_path_without_crossing_arguments(tmp_path):
    rows = scan_pages(tmp_path, '''local tabs = Station.Lookup("Normal/A/Tabs")
local items = tabs:Lookup(flag and "Left" or "Right", "")
if items:GetParent():GetName() == "Left" then
    items:AppendItemFromIni("A.ini", "LeftTemplate")
else
    items:AppendItemFromIni("A.ini", "RightTemplate")
end
local uncertain = tabs:Lookup(flag and "Left" or "Right", flag and "LeftNested" or "")
uncertain:AppendItemFromIni("A.ini", "OtherTemplate")
''')
    assert [row["status"] for row in rows] == ["resolved", "resolved", "unresolved"]
    assert [row["relations"][0]["host_path"] for row in rows[:2]] == [
        "A/Tabs/Left/LeftItems", "A/Tabs/Right/RightItems"
    ]


def test_active_page_and_checkbox_cannot_form_inconsistent_pairs(tmp_path):
    rows = scan_pages(tmp_path, '''local tabs = Station.Lookup("Normal/A/Tabs")
function CheckPair()
    local page = tabs:GetActivePage()
    local tab = tabs:GetActiveCheckBox()
    if page:GetName() == "Left" and tab:GetName() == "RightTab" then
        page:Lookup("", ""):AppendItemFromIni("A.ini", "OtherTemplate")
    end
    if page:GetName() == "Left" and tab:GetName() == "LeftTab" then
        page:Lookup("", ""):AppendItemFromIni("A.ini", "LeftTemplate")
    end
end
function CheckDirectGuard()
    if tabs:GetActivePage():GetName() == "Left" then
        local page = tabs:GetActivePage()
        if page:GetName() == "Right" then
            page:Lookup("", ""):AppendItemFromIni("A.ini", "OtherTemplate")
        end
    end
end
function CheckChangedSelection()
    local oldPage, ignored = tabs:GetActivePage(), tabs:ActivePage("Right")
    local snapshot = oldPage
    if snapshot:GetName() == "Left" then
        local tab = tabs:GetActiveCheckBox()
        if tab:GetName() == "LeftTab" then
            snapshot:Lookup("", ""):AppendItemFromIni("A.ini", "OtherTemplate")
        end
    end
end
''')
    assert [row["status"] for row in rows] == ["unresolved", "resolved", "unresolved", "unresolved"]
    assert rows[1]["relations"][0]["host_path"] == "A/Tabs/Left/LeftItems"
    assert "page_selection_unresolved" in rows[2]["reasons"]
    assert "page_selection_unresolved" in rows[3]["reasons"]


def test_bound_frame_resolves_same_layer_duplicates_only_in_its_context(tmp_path):
    rows = scan_pages(tmp_path, '''module("A", ExportExternalLib)
function Open() return Wnd.OpenWindow("A", "A") end
function OnFrameShow()
    Station.Lookup("Normal/A/Tabs/Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
    Wnd.LookupWindow("A"):Lookup("Tabs/Right", ""):AppendItemFromIni("A.ini", "RightTemplate")
    Open():Lookup("Tabs/Left", ""):AppendItemFromIni("A.ini", "OtherTemplate")
    Wnd.CloseWindow("A")
    Station.Lookup("Normal/A/Tabs/Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
end
function OnFrameDestroy()
    Station.Lookup("Normal/A/Tabs/Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
end
function Unbound()
    Station.Lookup("Normal/A/Tabs/Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
    Wnd.LookupWindow("A"):Lookup("Tabs/Right", ""):AppendItemFromIni("A.ini", "RightTemplate")
    Open():Lookup("Tabs/Left", ""):AppendItemFromIni("A.ini", "OtherTemplate")
end
''', duplicate_layer="Normal")
    assert [row["status"] for row in rows] == ["resolved"] * 3 + ["unresolved"] * 5
    assert [row["relations"][0]["host_path"] for row in rows[:3]] == [
        "A/Tabs/Left/LeftItems", "A/Tabs/Right/RightItems", "A/Tabs/Left/LeftItems"
    ]


def test_name_only_lookup_stays_ambiguous_across_layers(tmp_path):
    rows = scan_pages(tmp_path, '''module("A", ExportExternalLib)
function Open() return Wnd.OpenWindow("A", "A") end
function OnFrameShow()
    Station.Lookup("Normal/A/Tabs/Left", ""):AppendItemFromIni("A.ini", "LeftTemplate")
    Wnd.LookupWindow("A"):Lookup("Tabs/Right", ""):AppendItemFromIni("A.ini", "RightTemplate")
    Open():Lookup("Tabs/Left", ""):AppendItemFromIni("A.ini", "OtherTemplate")
end
''', duplicate_layer="TopMost")
    assert [row["status"] for row in rows] == ["resolved", "unresolved", "unresolved"]
