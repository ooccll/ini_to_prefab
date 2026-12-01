import pytest

from ui_dependency_tool.scanner import scan


def scan_callbacks(tmp_path, script, *, event_id=16):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    panel = default / "Panel.ini"
    panel.write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[Pages]
._WndType=WndPageSet
._Parent=Panel
[Page]
._WndType=WndPage
._Parent=Pages
[Root]
._WndType=Handle
._Parent=Page
[Left]
._WndType=Handle
._Parent=Root
[Right]
._WndType=Handle
._Parent=Root
[Slot]
._WndType=WndContainer
._Parent=Panel
""", encoding="utf-8")
    (default / "Rows.ini").write_text(f"""[Row]
._WndType=Handle
[Go]
._WndType=Handle
._Parent=Row
EventID={event_id}
[Result]
._WndType=Handle
[WindowRow]
._WndType=WndWindow
[WindowHandle]
._WndType=Handle
._Parent=WindowRow
[WindowGo]
._WndType=Handle
._Parent=WindowHandle
EventID={event_id}
""", encoding="utf-8")
    (default / "Panel.lua").write_text(script, encoding="utf-8")
    report, _ = scan(panel)
    return {row["line"]: row for row in report["records"]}


CLICK_HANDLER = '''Panel = {}
local function click(frame, side)
    local destination = frame:Lookup("Pages/Page", side)
    destination:AppendItemFromIni("Rows.ini", "Result")
end
function Panel.OnItemLButtonClick()
    if this:GetName() == "Go" then
        click(this:GetRoot(), this:GetParent():GetParent():GetName())
    elseif this:GetName() == "WindowGo" then
        click(this:GetRoot(), "Left")
    end
end
'''


def test_cached_template_child_dispatches_from_registered_event(tmp_path):
    script = CLICK_HANDLER + '''function Panel.OnFrameCreate()
    this:RegisterEvent("FILL_ROWS")
end
function Panel.OnEvent(event)
    if event == "FILL_ROWS" then
        local list = this:Lookup("Pages/Page", "Left")
        local data = this:CreateItemData("Rows.ini", "Row")
        for i = 1, 2 do
            list:AppendItemFromData(data, "Row" .. i)
        end
    end
end
'''
    rows = scan_callbacks(tmp_path, script)
    assert rows[4]["status"] == "resolved"
    assert {relation["host_path"] for relation in rows[4]["relations"]} == {"Panel/Pages/Page/Root/Left"}
    for relation in rows[4]["relations"]:
        evidence = {(item["file"], item["line"]) for item in relation["evidence"]}
        assert ("ui/Config/Default/Panel.lua", 21) in evidence
        assert ("ui/Config/Default/Rows.ini", 6) in evidence


def test_direct_template_children_keep_alternative_hosts(tmp_path):
    rows = scan_callbacks(tmp_path, CLICK_HANDLER + '''function Panel.OnFrameCreate()
    if RuntimeChoice() then
        this:Lookup("Pages/Page", "Left"):AppendItemFromIni("Rows.ini", "Row", "Instance")
    else
        this:Lookup("Pages/Page", "Right"):AppendItemFromIni("Rows.ini", "Row", "Instance")
    end
end
''')
    assert rows[4]["status"] == "resolved"
    paths = {relation["host_path"]: {item["line"] for item in relation["evidence"]
                                      if item["file"].endswith("/Panel.lua")}
             for relation in rows[4]["relations"]}
    assert set(paths) == {"Panel/Pages/Page/Root/Left", "Panel/Pages/Page/Root/Right"}
    assert 15 in paths["Panel/Pages/Page/Root/Left"] and 17 not in paths["Panel/Pages/Page/Root/Left"]
    assert 17 in paths["Panel/Pages/Page/Root/Right"] and 15 not in paths["Panel/Pages/Page/Root/Right"]


@pytest.mark.parametrize(("creation", "mutation", "event_id"), [
    (False, "", 16),
    (True, "", 256),
    (True, "list:Clear()", 16),
    (True, 'row:Lookup("Go"):SetName("Renamed")', 16),
    (True, 'row:Lookup("Go"):ClearEvent()', 16),
    (True, 'row:Lookup("Go").OnItemLButtonClick = RuntimeCallback()', 16),
], ids=["cache-only", "hover-only", "cleared", "renamed", "event-cleared", "unknown-handler"])
def test_dynamic_item_click_needs_a_live_witness(tmp_path, creation, mutation, event_id):
    if creation:
        load = 'local row = list:AppendItemFromIni("Rows.ini", "Row", "Instance")'
    else:
        load = 'local cached = this:CreateItemData("Rows.ini", "Row")'
    script = CLICK_HANDLER + f'''function Panel.OnFrameCreate()
    local list = this:Lookup("Pages/Page", "Left")
    {load}
    {mutation}
end
'''
    rows = scan_callbacks(tmp_path, script, event_id=event_id)
    assert rows[4]["status"] == "unresolved"


@pytest.mark.parametrize("clear", [False, True], ids=["survives", "cleared-after-join"])
def test_mount_on_function_fallthrough_after_early_return(tmp_path, clear):
    cleanup = "list:Clear()" if clear else ""
    rows = scan_callbacks(tmp_path, f'''Panel = {{}}
function Panel.OnItemLButtonClick()
    this:GetRoot():Lookup("Pages/Page", "Right"):AppendItemFromIni("Rows.ini", "Result")
end
local function add_row(list)
    if RuntimeChoice() then return end
    list:AppendItemFromIni("Rows.ini", "Row")
end
function Panel.OnFrameCreate()
    local list = this:Lookup("Pages/Page", "Left")
    add_row(list)
    {cleanup}
end
''')
    assert rows[3]["status"] == ("unresolved" if clear else "resolved")
    if not clear:
        relation, = rows[3]["relations"]
        assert relation["host_path"] == "Panel/Pages/Page/Root/Right"
        assert {"file": "ui/Config/Default/Panel.lua", "line": 7} in relation["evidence"]


@pytest.mark.parametrize("storage", ["node", "captured-table", "global"], ids=["node", "table", "global"])
def test_conflicting_fields_cannot_supply_a_mount_from_another_arm(tmp_path, storage):
    prefix, getter, target = {
        "node": ("", "frame.destination", "this.destination"),
        "captured-table": ("local destinations = {}\n", "destinations.current", "destinations.current"),
        "global": ("", "destination", "destination"),
    }[storage]
    script = prefix + f'''Panel = {{}}
function Panel.OnItemLButtonClick()
    local frame = this:GetRoot()
    if {getter} == "Right" then
        frame:Lookup("Pages/Page", "Right"):AppendItemFromIni("Rows.ini", "Result")
    end
end
function Panel.OnFrameCreate()
    if RuntimeChoice() then
        {target} = "Left"
        this:Lookup("Pages/Page", "Left"):AppendItemFromIni("Rows.ini", "Row")
    else
        {target} = "Right"
    end
end
'''
    rows = scan_callbacks(tmp_path, script)
    assert rows[5 + prefix.count("\n")]["status"] == "unresolved"


def test_conflicted_click_branch_does_not_taint_its_sibling(tmp_path):
    rows = scan_callbacks(tmp_path, '''Panel = {}
function Panel.OnItemLButtonClick()
    local frame = this:GetRoot()
    if RuntimeChoice() then
        if frame.destination == "Right" then
            frame:Lookup("Pages/Page", "Right"):AppendItemFromIni("Rows.ini", "Result")
        end
    elseif this:GetName() == "Go" then
        frame:Lookup("Pages/Page", "Left"):AppendItemFromIni("Rows.ini", "Result")
    end
end
function Panel.OnFrameCreate()
    if RuntimeChoice() then
        this.destination = "Left"
        this:Lookup("Pages/Page", "Left"):AppendItemFromIni("Rows.ini", "Row")
    else
        this.destination = "Right"
    end
end
''')
    assert rows[6]["status"] == "unresolved"
    relation, = rows[9]["relations"]
    assert rows[9]["status"] == "resolved" and relation["host_path"] == "Panel/Pages/Page/Root/Left"


@pytest.mark.parametrize("argument", ['"Panel"', 'this'])
def test_closing_frame_invalidates_its_mounted_senders(tmp_path, argument):
    rows = scan_callbacks(tmp_path, CLICK_HANDLER + f'''function Panel.OnFrameCreate()
    this:Lookup("Pages/Page", "Left"):AppendItemFromIni("Rows.ini", "Row")
    Station.CloseWindow({argument})
end
''')
    assert rows[4]["status"] == "unresolved"


@pytest.mark.parametrize("destroy", [False, True], ids=["live-window", "destroyed-window"])
def test_dynamic_window_child_click_requires_live_window(tmp_path, destroy):
    mutation = "window:Destroy()" if destroy else ""
    rows = scan_callbacks(tmp_path, CLICK_HANDLER + f'''function Panel.OnFrameCreate()
    local window = this:Lookup("Slot"):AppendContentFromIni("Rows.ini", "WindowRow", "Instance")
    {mutation}
end
''')
    assert rows[4]["status"] == ("unresolved" if destroy else "resolved")


@pytest.mark.parametrize(("forward", "clear"), [(0, False), (2, False), (2, True)],
                         ids=["own-only", "call-frame", "cleared-by-own-handler"])
def test_dynamic_sender_callback_controls_frame_fallback(tmp_path, forward, clear):
    cleanup = "this:GetParent():Clear()" if clear else ""
    rows = scan_callbacks(tmp_path, CLICK_HANDLER + f'''function Panel.OnFrameCreate()
    local list = this:Lookup("Pages/Page", "Left")
    local row = list:AppendItemFromIni("Rows.ini", "Row", "Instance")
    row:Lookup("Go").OnItemLButtonClick = function()
        this:GetRoot():Lookup("Pages/Page", "Right"):AppendItemFromIni("Rows.ini", "Result")
        {cleanup}
        return {forward}
    end
end
''')
    own, = rows[17]["relations"]
    assert rows[17]["status"] == "resolved" and own["host_path"] == "Panel/Pages/Page/Root/Right"
    assert rows[4]["status"] == ("resolved" if forward and not clear else "unresolved")
