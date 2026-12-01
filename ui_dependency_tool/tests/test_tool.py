from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from ui_dependency_tool.manifest import build_manifest
from ui_dependency_tool.report import dynamic_load_groups, export_tasks, merge_ai, save_report, sources_for, task_payload
from ui_dependency_tool.scanner import Analyzer, scan


@pytest.fixture
def client(tmp_path):
    root = tmp_path / "client/ui/Config/Default"
    root.mkdir(parents=True)
    (root.parent.parent / "Script").mkdir()
    (root / "A.ini").write_text("""[A]
._WndType=WndFrame
._Parent=Normal
[Wnd]
._WndType=WndContainer
._Parent=A
[Handle_List]
._WndType=Handle
._Parent=Wnd
ExportToLua=hList
[Mod]
._WndType=Handle
._Parent=Handle_List
[Other]
._WndType=Handle
._Parent=Handle_List
""", encoding="gbk")
    return root


def script(root, text):
    (root / "A.lua").write_text(text, encoding="gbk")


def test_alias_lookup_helper_and_export(client):
    script(client, '''module("A", ExportExternalLib)
local INI = 'ui/Config/Default/A.ini'
local function GetFrame() return Station.Lookup("Normal/A") end
local function Draw(h) return h:AppendItemFromIni(INI, 'Mod', 'New') end
function Update()
 local f=GetFrame()
 local h=f:Lookup('Wnd', '')
 local x=Draw(h)
 local p=f.hList
 p:AppendItemFromIni(INI, 'Other')
end
''')
    report, _ = scan(client)
    assert len(report["records"]) == 2
    assert all(r["status"] == "resolved" for r in report["records"])
    assert {r["relations"][0]["host_node"] for r in report["records"]} == {"Handle_List"}
    assert report["records"][0]["relations"][0]["instance_name"] == "New"


def test_kgui_lookup_keeps_window_and_item_paths_distinct(client):
    script(client, '''local INI = "ui/Config/Default/A.ini"
local list = Station.Lookup("normal/a/wnd", "Mod/..")
list:AppendItemFromIni(INI, "Mod")
local wnd = Station.Lookup("Normal/A"):Lookup("wNd")
local parent = wnd:Lookup("..")
local rootHandle = parent:Lookup("wnd", "")
rootHandle:AppendItemFromIni(INI, "Mod")
local wrongTree = wnd:Lookup("Handle_List")
wrongTree:AppendItemFromIni(INI, "Mod")
local wrongItemPath = wnd:Lookup("", "Handle_List")
wrongItemPath:AppendItemFromIni(INI, "Mod")
local wrongCase = wnd:Lookup("", "mod")
wrongCase:AppendItemFromIni(INI, "Mod")
''')
    report, _ = scan(client)
    resolved = [record for record in report["records"] if record["status"] == "resolved"]
    assert [record["line"] for record in resolved] == [3, 7]
    assert {record["relations"][0]["host_path"] for record in resolved} == {"A/Wnd/Handle_List"}
    assert len(report["records"]) == 5


def test_tree_leaf_load_mounts_under_the_tree_nodes_parent(client):
    with (client / "A.ini").open("a", encoding="gbk") as out:
        out.write("[Tree]\n._WndType=WndTreeList\n._Parent=A\n[Entry]\n._WndType=WndTreeNode\n._Parent=Tree\n"
                  "[Leaf]\n._WndType=WndWindow\n._Parent=Tree\n")
    script(client, '''local node = Station.Lookup("Normal/A/Tree/Entry")
node:AppendTreeLeafFromIni("ui/Config/Default/A.ini", "Leaf")
''')
    report, _ = scan(client)
    record, = report["records"]
    assert record["status"] == "resolved"
    assert record["relations"][0]["host_path"] == "A/Tree"


def test_default_desktop_streaming_condition_selects_ini_and_respects_shadowing(client):
    (client / "B.ini").write_text("[Mod]\n._WndType=Handle\n", encoding="gbk")
    script(client, '''local list = Station.Lookup("Normal/A/Wnd", "")
local ini = IsMobileStreamingEnable() and "B.ini" or "A.ini"
list:AppendItemFromIni(ini, "Mod")
local function IsMobileStreamingEnable() return true end
local overridden = IsMobileStreamingEnable() and "B.ini" or "A.ini"
list:AppendItemFromIni(overridden, "Mod")
local unknown = OtherRuntimeSwitch() and "B.ini" or "A.ini"
list:AppendItemFromIni(unknown, "Mod")
''')
    report, _ = scan(client)
    desktop, shadowed, unknown = report["records"]
    assert desktop["status"] == shadowed["status"] == "resolved"
    assert desktop["relations"][0]["target_ini"] == "ui/Config/Default/A.ini"
    assert shadowed["relations"][0]["target_ini"] == "ui/Config/Default/B.ini"
    assert unknown["reasons"] == ["ini_expression_unresolved"]
    assert any("IsMobileStreamingEnable() 取 false" in limit for limit in report["limits"])


def test_template_suffix_uses_computed_table_key_or_shows_prefix_candidates(client):
    with (client / "A.ini").open("a", encoding="gbk") as out:
        for name in ("Handle_PlayerL", "Handle_PlayerR", "Handle_Preview"):
            out.write(f"[{name}]\n._WndType=Handle\n._Parent=Handle_List\n")
    script(client, '''local L, R = 0, 1
local sides = {[L] = "L", [R] = "R", L = "literal"}
local host = Station.Lookup("Normal/A/Wnd", "")
local function AppendSide(n)
    host:AppendItemFromIni("A.ini", "Handle_Player" .. sides[n])
    for _, unused in pairs(data) do
        local sides = {"nested scope"}
    end
end
AppendSide(L)
AppendSide(R)
local template = "Handle_" .. ("Player" .. UnknownSide())
host:AppendItemFromIni("A.ini", template)
''')
    report, _ = scan(client)
    both, dynamic = report["records"]
    assert both["status"] == "resolved"
    assert {relation["target_node"] for relation in both["relations"]} == {"Handle_PlayerL", "Handle_PlayerR"}
    assert dynamic["status"] == "unresolved"
    relation, = dynamic["relations"]
    assert relation["target_node"] == "" and relation["target_prefix"] == "Handle_Player"
    assert relation["target_candidates"] == ["Handle_PlayerL", "Handle_PlayerR"]


def test_cached_template_and_anonymous_calls(client):
    script(client, '''module("A", ExportExternalLib)
local INI='ui/Config/Default/A.ini'
function OnFrameCreate() this.tpl = this:CreateItemData(INI, 'Mod') end
function Update()
 local frame=Station.Lookup('Normal/A')
 local h=frame:Lookup('Wnd','')
 h:AppendItemFromData(frame.tpl, 'Renamed')
end
RegisterEvent('EVENT', function() unknown:AppendItemFromIni(INI, 'Other') end)
''')
    report, _ = scan(client)
    assert len(report["records"]) == 3
    cached = next(r for r in report["records"] if r["method"] == "AppendItemFromData")
    assert cached["status"] == "resolved"
    assert cached["relations"][0]["target_node"] == "Mod"
    assert len(cached["relations"][0]["evidence"]) == 2
    unknown = next(r for r in report["records"] if r["method"] == "AppendItemFromIni")
    assert unknown["status"] == "unresolved"


def test_frame_callbacks_share_initialized_ui_state_and_registered_event(client):
    script(client, '''A = {}
local view = {}
local list
function A.OnFrameCreate()
    list = this:Lookup("Wnd", "")
    view.list = list
    this.cached = this:CreateItemData("A.ini", "Mod")
    this:RegisterEvent("READY")
end
function A.OnEvent(event)
    if event ~= "READY" then return end
    view.list:AppendItemFromData(this.cached)
end
function A.OnFrameBreathe()
    this:Lookup("Wnd", ""):AppendItemFromIni("A.ini", "Mod")
end
function A.OnFrameShow()
    list:AppendItemFromIni("A.ini", "Other")
end
local function OnFrameDestroy()
    this:AppendItemFromIni("A.ini", "Other")
end
''')
    report, _ = scan(client)
    cache, event, breathe, show, helper = report["records"]
    assert cache["status"] == event["status"] == breathe["status"] == show["status"] == "resolved"
    for row in (event, breathe, show):
        assert row["relations"][0]["host_path"] == "A/Wnd/Handle_List"
    assert {e["line"] for e in event["relations"][0]["evidence"] if e["file"].endswith("A.lua")} >= {7, 8, 12}
    assert helper["status"] == "unresolved"


def test_frame_creation_uses_explicit_open_evidence_for_ambiguous_name(client):
    (client / "Other.ini").write_text("[A]\n._WndType=WndFrame\n._Parent=Normal\n", encoding="gbk")
    script(client, '''module("A", ExportExternalLib)
function OnFrameCreate()
    this:CreateItemData("A.ini", "Mod")
end
''')
    report, _ = scan(client)
    assert report["records"][0]["status"] == "unresolved"
    with (client / "A.lua").open("a", encoding="gbk") as lua:
        lua.write('function Open() Wnd.OpenWindow("A") end\n')
    report, _ = scan(client)
    row, = report["records"]
    assert row["status"] == "resolved"
    assert row["relations"][0]["host_ini"] == "ui/Config/Default/A.ini"


def test_helper_return_avoids_inactive_branch_and_isolates_runtime_mutation(client):
    script(client, '''local list = Station.Lookup("Normal/A/Wnd", "")
local function Find()
    if true then return list end
    return RuntimeLookup()
end
function Update()
    Find():AppendItemFromIni("A.ini", "Mod")
end
function Skip()
    if true then return end
    list:AppendItemFromIni("A.ini", "Other")
end
''')
    report, _ = scan(client)
    reachable, skipped = report["records"]
    assert reachable["status"] == "resolved"
    assert skipped["status"] == "unresolved"
    assert skipped["reasons"] == ["unsupported_context"]


def test_lua51_legacy_escape_keeps_original_call_evidence(client):
    script(client, r'''local list = Station.Lookup("Normal/A/Wnd", "")
list:AppendItemFromIni("A.ini", "\Mod")
''')
    report, _ = scan(client)
    row, = report["records"]
    assert row["status"] == "resolved"
    assert row["line"] == 2
    assert row["source"] == r'list:AppendItemFromIni("A.ini", "\Mod")'
    assert row["relations"][0]["target_node"] == "Mod"
    assert not any(warning["code"] == "lua_parse_error" for warning in report["warnings"])


def test_comments_strings_insert_positions_and_dynamic_node(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
-- h:AppendItemFromIni(INI, 'Fake')
--[=[ h:AppendItemFromIni(INI, 'Fake') ]=]
local text=[=[h:AppendItemFromIni(INI, 'Fake')]=]
local frame=Station.Lookup('Normal/A')
local h=frame:Lookup('Wnd','')
h:InsertItemFromIni(0, false, INI, 'Mod', 'Mod'..n)
h:AppendItemFromIni(INI, 'Mod'..unknown)
''')
    report, _ = scan(client)
    assert len(report["records"]) == 2
    assert report["records"][0]["status"] == "resolved"
    assert report["records"][0]["relations"][0]["target_node"] == "Mod"
    assert report["records"][1]["status"] == "unresolved"


def test_finite_branch_preserves_choices_and_lexical_shadowing(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
local frame=Station.Lookup('Normal/A')
local h=frame:Lookup('Wnd','')
local node='Mod'
if unknown then node='Other' end
h:AppendItemFromIni(INI, node)
function Unknown(INI) h:AppendItemFromIni(INI, 'Mod') end
''')
    report, _ = scan(client)
    finite, shadowed = report["records"]
    assert finite["status"] == "resolved"
    assert {r["target_node"] for r in finite["relations"]} == {"Mod", "Other"}
    assert shadowed["status"] == "unresolved"


def test_cross_file_reference_and_invalid_target(client):
    with (client / "A.ini").open("a", encoding="gbk") as out:
        out.write("[Ref]\n._WndType=WndWindow\n._Parent=A\nRefPath=ui\\Config\\Default\\B.ini\nRefNode=Target\n")
    (client / "B.ini").write_text("[Target]\n._WndType=WndWindow\n", encoding="gbk")
    report, _ = scan(client)
    assert report["records"][0]["status"] == "resolved"
    assert report["records"][0]["relations"][0]["host_node"] == "Ref"
    assert report["records"][0]["relations"][0]["target_node"] == "Target"


def test_same_name_script_is_not_proof_and_parse_error_retained(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
function Update(h) h:AppendItemFromIni(INI, 'Mod') end
function bad(
''')
    report, _ = scan(client)
    assert len(report["records"]) == 1
    assert report["records"][0]["status"] == "unresolved"
    assert any(w["code"] == "lua_parse_error" for w in report["warnings"])


def test_ai_roundtrip_validation_and_stale_source(client, tmp_path):
    script(client, "local INI='ui/Config/Default/A.ini'\nfunction Unknown(h) h:AppendItemFromIni(INI, 'Mod') end\n")
    report, sources = scan(client)
    record = report["records"][0]
    response = {"scan_id": report["scan_id"], "results": [{"id": record["id"], "status": "suggested", "explanation": "来自调用链的证据，待复核", "relations": [{
        "host_ini": "ui/Config/Default/A.ini", "host_node": "Handle_List", "host_path": "A/Wnd/Handle_List", "receiver_ini": "ui/Config/Default/A.ini",
        "target_ini": "ui/Config/Default/A.ini", "target_node": "Mod", "instance_name": "", "evidence": [{"file": record["file"], "line": record["line"]}]}]}]}
    original = copy.deepcopy(report)
    invalid = copy.deepcopy(response)
    invalid["results"][0]["relations"][0]["target_node"] = "Missing"
    with pytest.raises(ValueError): merge_ai(report, sources, invalid)
    assert report == original
    assert merge_ai(report, sources, response) == 1
    assert report["records"][0]["status"] == "unresolved"
    output = tmp_path / "output"
    save_report(report, output)
    assert export_tasks(report, sources, output / "tasks") == 1
    instructions = (output / "tasks/instructions.md").read_text(encoding="utf-8")
    assert "从目标窗口的根 Handle" in instructions and "ExecuteWithThis(element, fn, ...)" in instructions
    assert json.loads((output / "scan.json").read_text(encoding="utf-8"))["records"][0]["ai_reviews"]
    assert (output / "relations.csv").read_bytes().startswith(b"\xef\xbb\xbf")
    with (client / "A.lua").open("a", encoding="gbk") as out: out.write("-- changed\n")
    with pytest.raises(ValueError): sources_for(report)
    with pytest.raises(ValueError): merge_ai(report, sources, response)


def test_dynamic_groups_use_host_before_script_and_include_literal_dependencies(client):
    a, b = "ui/Config/Default/A.ini", "ui/Config/Default/B.ini"
    source = (client / "A.ini").read_text(encoding="gbk")
    (client / "B.ini").write_text(source.replace("[A]", "[B]").replace("._Parent=A", "._Parent=B"), encoding="gbk")
    (client / "B.lua").write_text("-- B has its own same-name script\n", encoding="gbk")
    script(client, f'''dofile("ui/Script/Shared.lua")
unknown:AppendItemFromIni("{b}", "Mod")
Station.Lookup("Normal/B"):Lookup("Wnd", ""):AppendItemFromIni("{a}", "Mod")
''')
    shared = client.parent.parent / "Script"
    for name in ("Shared", "Loose"):
        (shared / f"{name}.lua").write_text(f'function Load(h) h:AppendItemFromIni("{a}", "Mod") end\n', encoding="gbk")
    report, _ = scan(client)
    ids = {(Path(r["file"]).name, r["line"]): r["id"] for r in report["records"]}
    assert dynamic_load_groups(report) == {
        a: [ids["A.lua", 2], ids["Shared.lua", 1]],
        b: [ids["A.lua", 3]],
    }
    assert ("Loose.lua", 1) not in ids

    report.pop("interface_lua", None)
    report.pop("lua_dependencies", None)
    assert dynamic_load_groups(report)[a] == [ids["A.lua", 2]]


def test_built_in_ai_can_review_resolved_load_without_changing_static_relations(client, tmp_path):
    script(client, '''local h=Station.Lookup("Normal/A"):Lookup("Wnd", "")
h:AppendItemFromIni("ui/Config/Default/A.ini", "Mod")
''')
    report, sources = scan(client)
    record, = report["records"]
    assert record["status"] == "resolved"
    original_relations = copy.deepcopy(record["relations"])
    suggestion = dict(original_relations[0], target_node="Other")
    response = {"scan_id": report["scan_id"], "results": [{"id": record["id"], "status": "suggested",
                                                         "explanation": "待复核", "relations": [suggestion]}]}
    ids = {record["id"]}
    with pytest.raises(ValueError):
        task_payload(report, sources, ids)
    with pytest.raises(ValueError):
        merge_ai(report, sources, response)

    assert task_payload(report, sources, ids, dynamic_only=True)["records"] == [record]
    assert merge_ai(report, sources, response, "Codex", ids, dynamic_only=True) == 1
    assert record["status"] == "resolved" and record["relations"] == original_relations
    assert record["ai_reviews"][0]["relations"] == [suggestion]
    assert not build_manifest(report)["interfaces"]["ui/Config/Default/A.ini"]["ai_templates"]

    output = tmp_path / "output"
    save_report(report, output)
    refreshed, _ = scan(client)
    save_report(refreshed, output, reuse_ai=True)
    assert refreshed["records"][0]["ai_reviews"] == record["ai_reviews"]


def test_ai_read_boundary_and_cancel(client):
    report, sources = scan(client)
    with pytest.raises(ValueError): sources.read("../secret.txt")
    with pytest.raises(InterruptedError): scan(client, cancelled=lambda: True)


def test_cancel_during_lua_analysis_aborts_scan(client, monkeypatch):
    script(client, '''local list = Station.Lookup("Normal/A"):Lookup("Wnd", "")
list:AppendItemFromIni("A.ini", "Mod")
list:AppendItemFromIni("A.ini", "Other")
''')
    cancelled = False
    load_call = Analyzer.load_call

    def cancel_after_load(analyzer, *args, **kwargs):
        nonlocal cancelled
        assert not cancelled
        result = load_call(analyzer, *args, **kwargs)
        cancelled = True
        return result

    monkeypatch.setattr(Analyzer, "load_call", cancel_after_load)
    with pytest.raises(InterruptedError, match="扫描已取消"):
        scan(client, cancelled=lambda: cancelled)


def test_closure_live_binding_and_later_local_shadow(client):
    script(client, '''local INI='ui/Config/Default/Other.ini'
local function Draw(h) h:AppendItemFromIni(INI,'Mod') end
INI='ui/Config/Default/A.ini'
local h=Station.Lookup('Normal/A'):Lookup('Wnd','')
Draw(h)
local function BeforeLocal(h) h:AppendItemFromIni(NOT_YET_LOCAL, 'Mod') end
local NOT_YET_LOCAL='ui/Config/Default/A.ini'
BeforeLocal(h)
''')
    report, _ = scan(client)
    assert report["records"][0]["status"] == "resolved"
    assert report["records"][0]["relations"][0]["target_ini"].endswith("A.ini")
    assert report["records"][1]["status"] == "unresolved"


def test_captured_mutations_and_runtime_parent(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
local function Mutate() INI=GetIni() end
function Draw()
 local h=Station.Lookup('Normal/A'):Lookup('Wnd','')
 h:AppendItemFromIni(INI,'Mod')
 local m=h:AppendItemFromIni('ui/Config/Default/A.ini','Mod','Renamed')
 local p=m:GetParent()
 p:AppendItemFromIni('ui/Config/Default/A.ini','Other')
end
''')
    report, _ = scan(client)
    assert report["records"][0]["status"] == "unresolved"
    assert report["records"][2]["relations"][0]["host_node"] == "Handle_List"


def test_reparented_instance_is_not_reported_as_final_parent(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
local h=Station.Lookup('Normal/A'):Lookup('Wnd','')
local m=h:AppendItemFromIni(INI,'Mod')
m:ChangeRelation(unknown)
m:AppendItemFromIni(INI,'Other')
''')
    report, _ = scan(client)
    assert report["records"][0]["status"] == "unresolved"
    assert "reparenting_requires_review" in report["records"][0]["reasons"]
    assert report["records"][1]["status"] == "unresolved"


def test_self_referencing_tables_keep_call_inventory(client):
    script(client, '''local T={}
T.self=T
local INI='ui/Config/Default/A.ini'
function Update()
 if unknown then local v=T end
 local h=Station.Lookup('Normal/A'):Lookup('Wnd','')
 h:AppendItemFromIni(INI, 'Mod')
end
''')
    report, _ = scan(client)
    assert len(report["records"]) == 1
    assert report["records"][0]["status"] == "resolved"
    assert not any(w["code"] == "lua_analysis_failed" for w in report["warnings"])


def test_explicit_self_and_bracket_api(client):
    script(client, '''local INI='ui/Config/Default/A.ini'
local h=Station.Lookup('Normal/A'):Lookup('Wnd','')
h.AppendItemFromIni(h, INI, 'Mod')
h['AppendItemFromIni'](h, INI, 'Other')
''')
    report, _ = scan(client)
    assert len(report["records"]) == 2
    assert all(r["status"] == "resolved" for r in report["records"])
    assert {r["relations"][0]["target_node"] for r in report["records"]} == {"Mod", "Other"}
