from ui_dependency_tool.scanner import scan


def test_execute_with_this_traces_optional_item_and_root(tmp_path):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Screen.ini").write_text('''[Screen]
._WndType=WndFrame
._Parent=Normal
[Regions]
._WndType=WndScroll
._Parent=Screen
[RegionList]
._WndType=Handle
._Parent=Regions
[Region]
._WndType=Handle
._Parent=RegionList
[Servers]
._WndType=WndScroll
._Parent=Screen
[Background]
._WndType=Handle
._Parent=Servers
[ServerList]
._WndType=Handle
._Parent=Background
[Server]
._WndType=Handle
._Parent=ServerList
''', encoding="utf-8")
    (default / "Screen.lua").write_text('''local ini = "ui/Config/Default/Screen.ini"
local function addServers(frame)
    local list = frame:Lookup("Servers", "ServerList")
    list:AppendItemFromIni(ini, "Server", nil)
end
local function click()
    if this:GetName() == "Region" then
        addServers(this:GetRoot())
    elseif this:GetName() == "Missing" then
        this:AppendItemFromIni(ini, "Server", dynamicName)
    end
end
function Update(regions)
    local frame = Station.Lookup("Normal/Screen")
    local list = frame:Lookup("Regions", "")
    local selected
    for i, region in ipairs(regions) do
        local item = list:AppendItemFromIni(ini, "Region")
        if unknown then selected = item end
    end
    ExecuteWithThis(selected, click)
end
''', encoding="utf-8")

    report, _ = scan(default / "Screen.ini")
    rows = {row["line"]: row for row in report["records"]}
    server = rows[4]
    assert server["status"] == "resolved"
    assert server["relations"][0]["host_path"] == "Screen/Servers/Background/ServerList"
    assert server["relations"][0]["instance_name"] == "Server"
    assert {item["line"] for item in server["relations"][0]["evidence"]} == {4, 8, 18, 21}
    assert server["other_contexts"][0]["reasons"] == ["receiver_unresolved"]
    assert rows[10]["status"] == "unresolved"
    assert rows[10]["relations"][0]["instance_name"] == ""
