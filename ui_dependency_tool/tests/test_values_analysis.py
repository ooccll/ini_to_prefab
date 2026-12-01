from ui_dependency_tool.scanner import scan


def scan_lua(tmp_path, lua):
    default = tmp_path / "client/ui/Config/Default"
    default.mkdir(parents=True)
    sections = ["[Screen]\n._WndType=WndFrame\n._Parent=Normal\n",
                "[Handles]\n._WndType=Handle\n._Parent=Screen\n"]
    for side in ("Left", "Right"):
        sections.append(f"[Handle_{side}]\n._WndType=Handle\n._Parent=Handles\n")
        for index in (1, 2):
            sections.append(f"[Mod_{side}{index:02d}]\n._WndType=Handle\n._Parent=Handles\n")
    ini = default / "Screen.ini"
    ini.write_text("".join(sections), encoding="utf-8")
    (default / "Screen.lua").write_text(lua, encoding="utf-8")
    report, _ = scan(ini)
    return report["records"]


def test_bounded_loops_keep_host_and_template_correlated(tmp_path):
    rows = scan_lua(tmp_path, '''for _, side in pairs({left = "Left", right = "Right"}) do
    local host = Station.Lookup("Normal/Screen", "Handle_" .. side)
    for index = # {true, true}, 1, -1 do
        host:AppendItemFromIni("Screen.ini", ("Mod_%s%02d"):format(side, index))
    end
end
''')
    record, = rows
    assert record["status"] == "resolved"
    assert {(item["host_node"], item["target_node"]) for item in record["relations"]} == {
        (f"Handle_{side}", f"Mod_{side}{index:02d}")
        for side in ("Left", "Right") for index in (1, 2)
    }


def test_finite_alternatives_preserve_unresolved_branch_and_skip_cross_product(tmp_path):
    rows = scan_lua(tmp_path, '''local host = Station.Lookup("Normal/Screen", "Handle_Left")
host:AppendItemFromIni("Screen.ini", flag and "Mod_Left01" or "Mod_Left02")
host:AppendItemFromIni("Screen.ini", flag and "Mod_Left01" or getTemplate())
host:AppendItemFromIni(flag and "Screen.ini" or "Other.ini", flag and "Mod_Left01" or "Missing")
''')
    definite, partial, correlated = rows
    assert {item["target_node"] for item in definite["relations"]} == {"Mod_Left01", "Mod_Left02"}
    assert partial["status"] == "resolved"
    assert [item["target_node"] for item in partial["relations"]] == ["Mod_Left01"]
    assert partial["other_contexts"][0]["reasons"] == ["node_expression_unresolved"]
    assert correlated["status"] == "unresolved"
    assert not any(item["target_node"] for item in correlated["relations"])


def test_helper_with_two_explicit_template_returns(tmp_path):
    rows = scan_lua(tmp_path, '''local function selectTemplate(useFirst)
    if useFirst then return "First" end
    return "Second"
end
local templates = {First = "Mod_Left01", Second = "Mod_Left02"}
local host = Station.Lookup("Normal/Screen", "Handle_Left")
host:AppendItemFromIni("Screen.ini", templates[selectTemplate(runtimeFlag)])
''')
    record, = rows
    assert record["status"] == "resolved"
    assert {item["target_node"] for item in record["relations"]} == {"Mod_Left01", "Mod_Left02"}


def test_loop_values_fall_back_for_mutated_tables_early_exits_and_large_ranges(tmp_path):
    rows = scan_lua(tmp_path, '''local host = Station.Lookup("Normal/Screen", "Handle_Left")
local sequence = {"Mod_Left01", "Mod_Left02"}
for index, section in ipairs(sequence) do
    local alias = sequence
    if index == 1 then
        alias[2] = "Mod_Left01"
    else
        host:AppendItemFromIni("Screen.ini", section)
    end
end
for index = 1, 2 do
    if index == 1 then break end
    host:AppendItemFromIni("Screen.ini", string.format("Mod_Left%02d", index))
end
for index = 1, 100000 do
    host:AppendItemFromIni("Screen.ini", string.format("Mod_Left%02d", index))
end
''')
    assert len(rows) == 3
    assert all(row["status"] == "unresolved" for row in rows)


def test_runtime_populated_sequence_keeps_symbolic_loop(tmp_path):
    rows = scan_lua(tmp_path, '''local sequence = {}
local host = Station.Lookup("Normal/Screen", "Handle_Left")
function Update()
    for index in ipairs(sequence) do
        host:AppendItemFromIni("Screen.ini", "Mod_Left01")
    end
    for index in ipairs({}) do
        host:AppendItemFromIni("Screen.ini", "Mod_Left02")
    end
end
function Populate()
    sequence[1] = "data"
end
''')
    runtime, literal = rows
    assert runtime["status"] == "resolved"
    assert literal["status"] == "unresolved"
    assert literal["reasons"] == ["unsupported_context"]


def test_numeric_loop_carries_values_between_iterations(tmp_path):
    rows = scan_lua(tmp_path, '''local host = Station.Lookup("Normal/Screen", "Handle_Left")
local section
for index = 1, 2 do
    if index == 1 then section = "Mod_Left01" end
    if index == 2 then
        host:AppendItemFromIni("Screen.ini", section or "Mod_Left02")
    end
end
''')
    record, = rows
    assert record["status"] == "resolved"
    assert [item["target_node"] for item in record["relations"]] == ["Mod_Left01"]
