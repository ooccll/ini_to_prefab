import pytest

from ui_dependency_tool.scanner import scan


def panel(tmp_path, lua):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    (default / "Panel.ini").write_text("""[Panel]
._WndType=WndFrame
._Parent=Normal
[List]
._WndType=Handle
._Parent=Panel
[Template]
._WndType=Handle
""", encoding="utf-8")
    (default / "Panel.lua").write_text(lua, encoding="utf-8")
    report, _ = scan(default)
    return report["records"]


@pytest.mark.parametrize("lookup", [
    'Station.Lookup("Normal/Panel")',
    'Station.SearchFrame("Panel")',
    'Wnd.LookupWindow("Panel")',
])
def test_indexed_window_lookup_keeps_open_and_existing_paths(tmp_path, lookup):
    rows = panel(tmp_path, f'''local frame = {lookup}
if not frame then
    local created = Wnd.OpenWindow("Panel")
    created:Lookup("", ""):AppendItemFromIni("Panel.ini", "Template", "Opened")
else
    frame:Lookup("", ""):AppendItemFromIni("Panel.ini", "Template", "Existing")
end
''')
    assert len(rows) == 2
    assert all(row["status"] == "resolved" for row in rows)
    assert {row["relations"][0]["instance_name"] for row in rows} == {"Opened", "Existing"}


def test_is_opened_helper_does_not_hide_initialization(tmp_path):
    rows = panel(tmp_path, '''local DataModel = {}
local function IsOpened()
    local frame = Station.Lookup("Normal/Panel")
    if frame then return true end
    return false
end
function Init()
    if not IsOpened() then
        DataModel.ini = "Panel.ini"
        local frame = Wnd.OpenWindow("Panel")
        frame:Lookup("", ""):AppendItemFromIni(DataModel.ini, "Template", "Initialization")
    else
        Station.Lookup("Normal/Panel", ""):AppendItemFromIni("Panel.ini", "Template", "Existing")
    end
end
''')
    assert len(rows) == 2
    assert all(row["status"] == "resolved" for row in rows)


def test_bound_callback_frame_is_known_to_exist(tmp_path):
    rows = panel(tmp_path, '''Panel = {}
function Panel.OnFrameCreate()
    local frame = Station.Lookup("Normal/Panel")
    if not frame then
        this:Lookup("", ""):AppendItemFromIni("Panel.ini", "Template", "Impossible")
    else
        frame:Lookup("", ""):AppendItemFromIni("Panel.ini", "Template", "Bound")
    end
end
''')
    impossible, bound = rows
    assert impossible["status"] == "unresolved"
    assert not impossible["relations"]
    assert bound["status"] == "resolved"
    assert bound["relations"][0]["instance_name"] == "Bound"


def test_optional_receiver_preserves_finite_template_choices(tmp_path):
    rows = panel(tmp_path, '''local frame = Station.Lookup("Normal/Panel")
frame:AppendItemFromIni("Panel.ini", unknown and "Template" or "List")
''')
    row, = rows
    assert row["status"] == "resolved"
    assert {relation["target_node"] for relation in row["relations"]} == {"Template", "List"}
