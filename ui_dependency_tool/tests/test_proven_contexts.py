import pytest

from ui_dependency_tool.report import sources_for
from ui_dependency_tool.scanner import scan


def test_kgui_node_events_use_the_actual_sender_and_its_frame(tmp_path, monkeypatch):
    monkeypatch.setattr("ui_dependency_tool.scanner.MAX_EVENT_SENDERS", 1)
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[Apply]
._WndType=WndButton
._Parent=Panel
[List]
._WndType=Handle
._Parent=Panel
[Click]
._WndType=Image
._Parent=List
EventID=272
[HoverOnly]
._WndType=Image
._Parent=List
EventID=256
[Template]
._WndType=Handle
[OtherButton]
._WndType=WndButton
._Parent=Panel
""", encoding="utf-8")
    (default / "Panel.lua").write_text("""local ini = "ui/Config/Default/Panel.ini"
Panel = {}
function Panel.OnLButtonClick()
    if this:GetName() == "Apply" then
        local list = this:GetRoot():Lookup("", "")
        list:AppendItemFromIni(ini, "Template", "FromButton")
    end
end
function Panel.OnItemLButtonClick()
    if this:GetName() == "Click" then
        local list = this:GetParent()
        list:AppendItemFromIni(ini, "Template", "FromItem")
    elseif this:GetName() == "HoverOnly" then
        local list = this:GetParent()
        list:AppendItemFromIni(ini, "Template", "NoClick")
    end
end
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    records = {record["line"]: record for record in report["records"]}
    assert records[6]["status"] == records[12]["status"] == "resolved"
    assert records[15]["status"] == "unresolved"
    warning, = [item for item in report["warnings"] if item["code"] == "node_callback_sender_limit"]
    assert (warning["event"], warning["candidates"], warning["analyzed"]) == ("OnLButtonClick", 2, 1)
    for call_line, sender_line in [(6, 4), (12, 13)]:
        relation, = records[call_line]["relations"]
        assert relation["host_path"] == "Panel/List"
        assert any(item["file"].endswith("/Panel.ini") and item["line"] == sender_line
                   for item in relation["evidence"])


def test_item_callback_analyzes_named_sender_after_long_uncertain_branch(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    ini = """[Panel]
._WndType=WndFrame
._Parent=Normal
[Tabs]
._WndType=WndPageSet
._Parent=Panel
[Page]
._WndType=WndPage
._Parent=Tabs
[PageRoot]
._WndType=Handle
._Parent=Page
[Status]
._WndType=Handle
._Parent=PageRoot
[Click]
._WndType=Image
._Parent=Status
EventID=272
[HoverOnly]
._WndType=Image
._Parent=Status
EventID=256
[Template]
._WndType=Handle
"""
    options = ", ".join(f'"Option{index}"' for index in range(32))
    # The bounded loop and repeated calls evaluate over 32,000 arguments.
    refresh_calls = "        refreshOptions()\n" * 64
    lua = f"""local function refreshOptions()
    for index = 1, 16 do
        RefreshRows(index, {options})
    end
end
local function attach(frame)
    local tabs = frame:Lookup("Tabs")
    tabs:ActivePage("Page")
    local page = tabs:Lookup("Page")
    local status = page:Lookup("", "Status")
    status:AppendItemFromIni("Panel.ini", "Template")
end
Panel = {{}}
function Panel.OnItemLButtonClick()
    local name = this:GetName()
    if IsRefreshingOptions() then
{refresh_calls}    elseif name == "Click" then
        attach(this:GetRoot())
    elseif name == "HoverOnly" then
        local status = this:GetRoot():Lookup("Tabs/Page", "Status")
        status:AppendItemFromIni("Panel.ini", "Template", "Unexpected")
    end
end
"""
    panel = default / "Panel.ini"
    panel.write_text(ini, encoding="utf-8")
    (default / "Panel.lua").write_text(lua, encoding="utf-8")

    report, _ = scan(panel)
    attached, hover_only = report["records"]
    assert attached["status"] == "resolved"
    assert hover_only["status"] == "unresolved"
    relation, = attached["relations"]
    assert relation["host_path"] == "Panel/Tabs/Page/PageRoot/Status"
    assert relation["target_node"] == "Template"
    ini_lines = {item["line"] for item in relation["evidence"] if item["file"].endswith("/Panel.ini")}
    assert ini.splitlines().index("EventID=272") + 1 in ini_lines
    assert ini.splitlines().index("EventID=256") + 1 not in ini_lines
    call_line = lua.splitlines().index("        attach(this:GetRoot())") + 1
    assert {"file": attached["file"], "line": call_line} in relation["evidence"]


def test_native_sender_overrides_control_fallback_to_the_frame_handler(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[List]
._WndType=Handle
._Parent=Panel
[Blocked]
._WndType=WndButton
._Parent=Panel
[Forward]
._WndType=WndButton
._Parent=Panel
[Unknown]
._WndType=WndButton
._Parent=Panel
[Row]
._WndType=Handle
""", encoding="utf-8")
    (default / "Panel.lua").write_text("""local ini = "ui/Config/Default/Panel.ini"
Panel = {}
function Panel.OnFrameCreate()
    this:Lookup("Blocked").OnLButtonClick = function()
        local list = this:GetRoot():Lookup("", "")
        list:AppendItemFromIni(ini, "Row", "FromOwnHandler")
    end
    this:Lookup("Forward").OnLButtonClick = function() return 2 end
    this:Lookup("Unknown").OnLButtonClick = GetHandler()
    this:Lookup("Forward"):RegisterEvent("CHILD_ONLY")
end
function Panel.OnLButtonClick()
    local list = this:GetRoot():Lookup("", "")
    if this:GetName() == "Blocked" then
        list:AppendItemFromIni(ini, "Row", "NoFallback")
    elseif this:GetName() == "Forward" then
        list:AppendItemFromIni(ini, "Row", "Fallback")
    elseif this:GetName() == "Unknown" then
        list:AppendItemFromIni(ini, "Row", "UnprovenFallback")
    end
end
function Panel.OnEvent(event)
    if event == "CHILD_ONLY" then
        this:Lookup("", ""):AppendItemFromIni(ini, "Row")
    end
end
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    records = {record["line"]: record for record in report["records"]}
    assert records[6]["status"] == records[17]["status"] == "resolved"
    assert records[15]["status"] == records[19]["status"] == records[24]["status"] == "unresolved"
    fallback, = records[17]["relations"]
    assert fallback["host_path"] == "Panel/List"
    assert any(item["file"].endswith(".lua") and item["line"] == 8 for item in fallback["evidence"])


def test_native_frame_fallback_observes_classes_in_mounted_ini_branches(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[List]
._WndType=Handle
._Parent=Panel
[Button]
._WndType=WndButton
._Parent=Panel
[Delay]
._WndType=WndButton
._Parent=Panel
UnLoad=2
[Mount]
._WndType=WndWindow
._Parent=Panel
RefPath=ui/Config/Default/Extra.ini
RefNode=Attached
[Row]
._WndType=Handle
""", encoding="utf-8")
    extra = default / "Extra.ini"
    source = """[Attached]
._WndType=WndWindow
[Class]
._WndType=WndWindow
._Parent=Attached
WndClassName=Consumer
UnLoad=1
[Detached]
._WndType=WndWindow
"""
    extra.write_text(source, encoding="utf-8")
    (default / "Panel.lua").write_text("""local ini = "ui/Config/Default/Panel.ini"
Panel = {}
Consumer = {}
function Consumer.new()
    local function consume() return true end
    return {OnLButtonClick = consume, OnFrameCreate = consume, OnFrameShow = consume, OnEvent = consume}
end
function Panel.OnLButtonClick()
    local list = this:GetRoot():Lookup("", "")
    if this:GetName() == "Button" then
        list:AppendItemFromIni(ini, "Row", "FromButton")
    elseif this:GetName() == "Delay" then
        list:AppendItemFromIni(ini, "Row", "FromUnloaded")
    end
end
function Panel.OnFrameCreate()
    this:Lookup("", ""):AppendItemFromIni(ini, "Row", "FromCreate")
end
function Panel.OnFrameShow()
    this:Lookup("", ""):AppendItemFromIni(ini, "Row", "FromShow")
end
function Panel.OnEvent()
    this:Lookup("", ""):AppendItemFromIni(ini, "Row", "FromDefaultEvent")
end
local frame = Wnd.OpenWindow("Panel")
frame.OnFrameBreathe = function()
    this:Lookup("", ""):AppendItemFromIni(ini, "Row", "FromOwnBreathe")
end
frame:RegisterEvent("Refresh")
frame:RegisterEvent("Explicit", function()
    this:Lookup("", ""):AppendItemFromIni(ini, "Row", "FromExplicitEvent")
end)
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    statuses = {record["arguments"][2].strip('"'): record["status"]
                for record in report["records"] if record["kind"] == "lua_load"}
    assert statuses == {"FromButton": "unresolved", "FromUnloaded": "unresolved",
                        "FromCreate": "unresolved", "FromShow": "unresolved", "FromDefaultEvent": "unresolved",
                        "FromOwnBreathe": "resolved", "FromExplicitEvent": "resolved"}

    extra.write_text(source.replace("._Parent=Attached", "._Parent=Detached"), encoding="utf-8")
    report, _ = scan(default / "Panel.ini")
    statuses = {record["arguments"][2].strip('"'): record["status"]
                for record in report["records"] if record["kind"] == "lua_load"}
    assert statuses["FromUnloaded"] == "unresolved"
    assert set(statuses.values()) == {"resolved", "unresolved"}
    assert [key for key, value in statuses.items() if value == "unresolved"] == ["FromUnloaded"]


def test_class_fallback_uses_event_specific_startup_and_lua_evidence(tmp_path):
    ui = tmp_path / "client/ui"
    default = ui / "Config/Default"
    scripts = ui / "Script"
    default.mkdir(parents=True)
    scripts.mkdir()
    (ui / "module_info.xml").write_text("""<modules>
    <module name="base" load="true" layer="1"><file>ui/Script/class.lua</file></module>
    <module name="shared" load="true" layer="2"><file>ui/Script/Common.lua</file></module>
</modules>
""", encoding="utf-8")
    # The no-super constructor and vtable behavior recognized from the client.
    (scripts / "class.lua").write_text("""local _class = {}
function class(super)
    local class_type = {}
    class_type.ctor = false
    class_type.super = super
    class_type.new = function(...)
        local obj = {}
        do
            local create
            create = function(c,...)
                if c.super then create(c.super,...) end
                if c.ctor then c.ctor(obj,...) end
            end
            create(class_type,...)
        end
        setmetatable(obj,{__index=_class[class_type]})
        return obj
    end
    local vtbl = {}
    _class[class_type] = vtbl
    setmetatable(class_type,{__newindex=function(t,k,v) vtbl[k]=v end})
    if super then
        setmetatable(vtbl,{__index=function(t,k)
            local ret=_class[super][k]
            vtbl[k]=ret
            return ret
        end})
    end
    return class_type
end
""", encoding="utf-8")
    common = scripts / "Common.lua"
    class_source = """Common = class()
function Common:OnFrameShow()
    local function nested() return true end
    if this then return false end
    return 0
end
function Common:OnLButtonClick()
    if this then return 1 end
end
"""
    common.write_text(class_source, encoding="utf-8")
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[Button]
._WndType=WndButton
._Parent=Panel
WndClassName=Common
[List]
._WndType=Handle
._Parent=Panel
[Row]
._WndType=Handle
""", encoding="utf-8")
    (default / "Panel.lua").write_text("""Panel = {}
function Panel.OnFrameCreate()
    this:Lookup("", ""):AppendItemFromIni("Panel.ini", "Row", "Create")
end
function Panel.OnFrameShow()
    this:Lookup("", ""):AppendItemFromIni("Panel.ini", "Row", "Show")
end
function Panel.OnLButtonClick()
    this:GetRoot():Lookup("", ""):AppendItemFromIni("Panel.ini", "Row", "Click")
end
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    records = {record["line"]: record for record in report["records"]}
    assert [record["status"] for record in records.values()] == ["resolved", "resolved", "unresolved"]
    assert report["lua_dependencies"]["ui/Config/Default/Panel.lua"] == ["ui/Script/class.lua", "ui/Script/Common.lua"]
    evidence = {(item["file"], item["line"]) for item in records[6]["relations"][0]["evidence"]}
    assert ("ui/module_info.xml", 3) in evidence and ("ui/Script/Common.lua", 2) in evidence
    roots = sources_for(report, ids={records[6]["id"]})
    assert roots.read("ui/module_info.xml", check_hash=True).startswith("<modules>")

    module_info = ui / "module_info.xml"
    startup = module_info.read_text(encoding="utf-8")
    module_info.write_text(startup + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="module_info.xml"):
        sources_for(report, ids={records[6]["id"]})
    without_module = {**report, "files": [item for item in report["files"] if item["path"] != "ui/module_info.xml"]}
    with pytest.raises(ValueError, match="文件清单已变化"):
        sources_for(without_module)
    legacy = {**without_module, "tool_version": "1.2.0"}
    assert sources_for(legacy).read("ui/Script/Common.lua").splitlines() == class_source.splitlines()
    module_info.write_text(startup, encoding="utf-8")

    common.write_text(class_source + "Common[GetKey()] = function() return 1 end\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Common.lua"):
        sources_for(report, ids={records[6]["id"]})
    rescanned, _ = scan(default / "Panel.ini")
    assert all(record["status"] == "unresolved" for record in rescanned["records"])


def test_named_execute_with_this_honors_the_sender_handler(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[Action]
._WndType=Handle
._Parent=Panel
[Row]
._WndType=Handle
""", encoding="utf-8")
    (default / "Panel.lua").write_text("""local ini = "ui/Config/Default/Panel.ini"
Panel = {}
function Panel.Run()
    this:AppendItemFromIni(ini, "Row", "RootHandler")
end
function Panel.OnFrameCreate()
    local action = this:Lookup("", "")
    ExecuteWithThis(action, "Run")
    action.LocalRun = function()
        this:AppendItemFromIni(ini, "Row", "SenderHandler")
    end
    ExecuteWithThis(action, "LocalRun")
    action.Run = action.LocalRun
    ExecuteWithThis(action, "Run")
    action.Run = function() return 2 end
    ExecuteWithThis(action, "Run")
    action.Run = GetHandler()
    ExecuteWithThis(action, "Run")
end
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    records = {record["line"]: record for record in report["records"]}
    root_handlers = records[4]["relations"]
    assert all(relation["host_path"] == "Panel/Action" for relation in root_handlers)
    invocation_lines = {item["line"] for relation in root_handlers for item in relation["evidence"]
                        if item["file"].endswith(".lua") and item["line"] in {8, 14, 16, 18}}
    assert invocation_lines == {8, 16}
    assert records[10]["status"] == "resolved"
    assert all(relation["host_path"] == "Panel/Action" for relation in records[10]["relations"])


def test_global_registration_supplies_the_event_name_and_keeps_this_unbound(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[List]
._WndType=Handle
._Parent=Panel
[REFRESH_Row]
._WndType=Handle
""", encoding="utf-8")
    (default / "Panel.lua").write_text("""local ini = "ui/Config/Default/Panel.ini"
RegisterEvent("REFRESH", function(event)
    local list = Station.Lookup("Normal/Panel"):Lookup("", "")
    list:AppendItemFromIni(ini, event .. "_Row")
    this:AppendItemFromIni(ini, event .. "_Row")
end)
""", encoding="utf-8")

    report, _ = scan(default / "Panel.ini")
    records = {record["line"]: record for record in report["records"]}
    assert records[4]["status"] == "resolved"
    relation, = records[4]["relations"]
    assert relation["target_node"] == "REFRESH_Row"
    assert relation["host_path"] == "Panel/List"
    assert any(item["file"].endswith(".lua") and item["line"] == 2 for item in relation["evidence"])
    assert records[5]["status"] == "unresolved"
