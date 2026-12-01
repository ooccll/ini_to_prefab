from ui_dependency_tool.tests.test_template_data_flow import scan_screen


def test_early_return_and_data_writes_keep_unchanged_table_methods(tmp_path):
    rows = scan_screen(tmp_path, '''local Model, View = {}, {}
function Model.Reset()
    Model.data = nil
end
function View.Update(frame)
    frame:Lookup("", "Left"):AppendItemFromIni("Screen.ini", "Child")
end
local function Close()
    if not Station.Lookup("Normal/Screen") then return end
    Model.Reset()
    View.last = nil
end
function Open()
    Close()
    Model.Reset()
    View.Update(Station.Lookup("Normal/Screen"))
end
''')
    row, = rows.values()
    assert row["status"] == "resolved"
    assert {relation["host_node"] for relation in row["relations"]} == {"Left"}


def test_conditional_method_overwrite_is_not_preserved_as_unchanged(tmp_path):
    rows = scan_screen(tmp_path, '''local View = {}
function View.Update(frame)
    frame:Lookup("", "Left"):AppendItemFromIni("Screen.ini", "Child")
end
function Open()
    if runtimeFlag then View.Update = GetRuntimeHandler() end
    View.Update(Station.Lookup("Normal/Screen"))
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"
    assert all(not relation["host_node"] for relation in row["relations"])


def test_captured_table_reassignment_does_not_keep_original_methods(tmp_path):
    rows = scan_screen(tmp_path, '''local View = {}
function View.Update(frame)
    frame:Lookup("", "Left"):AppendItemFromIni("Screen.ini", "Child")
end
local function replace(flag)
    if flag then
        View = {}
        return "Full"
    end
    return "Short"
end
function Open()
    replace(runtimeFlag)
    View.Update(Station.Lookup("Normal/Screen"))
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"


def test_early_return_method_override_is_not_restored_from_other_path(tmp_path):
    rows = scan_screen(tmp_path, '''local View = {}
function View.Update(frame)
    frame:Lookup("", "Left"):AppendItemFromIni("Screen.ini", "Child")
end
local function close(flag)
    if flag then
        View.Update = GetRuntimeHandler()
        return
    end
    View.data = nil
end
function Open()
    close(runtimeFlag)
    View.Update(Station.Lookup("Normal/Screen"))
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"


def test_table_data_write_does_not_pair_with_other_paths_return(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local state = {}
local function choose(flag)
    if flag then
        state.receiver = frame:Lookup("", "Left")
        return "Full"
    end
    state.receiver = frame:Lookup("", "Right")
    return "Short"
end
function Open()
    local suffix = choose(runtimeFlag)
    state.receiver:AppendItemFromIni("Screen.ini", suffix)
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"
    assert all(not relation["host_node"] for relation in row["relations"])


def test_cyclic_table_merges_preserve_methods_without_recursing_forever(tmp_path):
    rows = scan_screen(tmp_path, '''local View = {}
View.self = View
function View.Update(frame)
    frame:Lookup("", "Left"):AppendItemFromIni("Screen.ini", "Child")
end
function Open()
    local index = 0
    while runtimeFlag do
        View.data = "changing"
        index = index + 1
    end
    View.self.Update(Station.Lookup("Normal/Screen"))
end
''')
    row, = rows.values()
    assert row["status"] == "resolved"


def test_early_return_write_through_alias_invalidates_callers_original_table(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local state = {receiver = frame:Lookup("", "Right")}
local function choose(flag)
    local alias = state
    if flag then
        alias.receiver = frame:Lookup("", "Left")
        return "Full"
    end
    return "Short"
end
function Open()
    local suffix = choose(runtimeFlag)
    state.receiver:AppendItemFromIni("Screen.ini", suffix)
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"


def test_argument_table_write_is_not_paired_with_another_return_path(tmp_path):
    rows = scan_screen(tmp_path, '''local frame = Station.Lookup("Normal/Screen")
local function choose(state, flag)
    if flag then
        state.receiver = frame:Lookup("", "Left")
        return "Full"
    end
    return "Short"
end
function Open()
    local state = {receiver = frame:Lookup("", "Right")}
    local suffix = choose(state, runtimeFlag)
    state.receiver:AppendItemFromIni("Screen.ini", suffix)
end
''')
    row, = rows.values()
    assert row["status"] == "unresolved"
