from contextlib import contextmanager
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("tkinter")

from ui_dependency_tool import gui
from ui_dependency_tool.report import dynamic_load_groups, save_report
from ui_dependency_tool.scanner import scan


@pytest.fixture
def source_ini(tmp_path):
    ini = tmp_path / "client/ui/Config/Default/Panel/Panel.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text("[Panel]\n._WndType=WndFrame\n._Parent=Normal\n"
                   "[Content]\n._WndType=Handle\n._Parent=Panel\n"
                   "[Template]\n._WndType=Handle\n._Parent=Content\n", encoding="utf-8")
    ini.with_suffix(".lua").write_text(
        'function Refresh(h) h:AppendItemFromIni("ui/Config/Default/Panel/Panel.ini", "Template") end\n',
        encoding="utf-8",
    )
    return ini


@pytest.fixture
def open_app(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(gui, "find_codex", lambda: "local-codex")

    def run_inline(self, operation, callback):
        self.cancel.clear()
        callback(operation(lambda _: None))

    monkeypatch.setattr(gui.App, "launch", run_inline)

    @contextmanager
    def open_window():
        try:
            root = gui.tk.Tk()
        except gui.tk.TclError as exc:
            pytest.skip(f"Tk desktop is unavailable: {exc}")
        root.withdraw()
        try:
            yield gui.App(root)
        finally:
            root.destroy()

    return open_window


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def report_bytes(output):
    return {path.name: path.read_bytes() for path in output.iterdir() if path.is_file()}


def test_fixed_scan_restores_imported_ai_and_refreshes_when_source_changes(tmp_path, source_ini, open_app, monkeypatch):
    output = tmp_path / "output"
    report_path = output / "scan.json"
    ai_workspace = tmp_path / "external-ai"
    with open_app() as app:
        app.path.set(str(source_ini))
        app.scan()
        original = read_json(report_path)
        record, = original["records"]
        assert not any(path.is_dir() for path in output.iterdir())

        monkeypatch.setattr(gui.filedialog, "askdirectory", lambda **_: str(ai_workspace))
        app.export_tasks()
        tasks = read_json(ai_workspace / "ai-tasks/tasks.json")
        assert tasks["scan_id"] == original["scan_id"]
        assert [task["id"] for task in tasks["records"]] == [record["id"]]

        response = ai_workspace / "response.json"
        response.write_text(json.dumps({
            "scan_id": original["scan_id"],
            "results": [{"id": record["id"], "status": "unresolved", "explanation": "No proof", "relations": []}],
        }), encoding="utf-8")
        monkeypatch.setattr(gui.filedialog, "askopenfilename", lambda **_: str(response))
        app.import_ai()

    with open_app() as app:
        assert Path(app.path.get()) == source_ini
        assert app.table.set(record["id"], "status") == "AI 待复核"
        assert app.table.set(record["id"], "host") == "h（未定位）"
        app.table.selection_set(record["id"])
        app.detail()
        assert "AI 未能确定关系" in app.details.get("1.0", "end").split("\n\n{", 1)[0]
        app.scan()
        assert read_json(report_path)["records"][0]["ai_reviews"][0]["explanation"] == "No proof"

        with source_ini.with_suffix(".lua").open("a", encoding="utf-8") as script:
            script.write("-- source changed\n")
        app.scan()
        refreshed = read_json(report_path)
        assert refreshed["scan_id"] != original["scan_id"]
        assert refreshed["summary"]["ai_suggestions"] == 0
        assert read_json(output / "ai-reviews.json")["scan_id"] == refreshed["scan_id"]
        assert (output / "relations.csv").is_file()
        assert (output / "conversion-manifest.json").is_file()
        assert not any(path.is_dir() for path in output.iterdir())


def test_choose_multiple_inis_analyzes_their_dynamic_loads_across_batches(tmp_path, source_ini, open_app, monkeypatch):
    ini_path = "ui/Config/Default/Panel/Panel.ini"
    import_call = 'dofile("Shared.lua")\n'
    source_ini.with_suffix(".lua").write_text(
        import_call + f'local INI = "{ini_path}"\n'
        'local content = Station.Lookup("Normal/Panel", "")\n'
        'content:AppendItemFromIni(INI, "Template")\n'
        + 'unknown:AppendItemFromIni(INI, "Template")\n' * 5,
        encoding="utf-8",
    )
    other_ini = source_ini.with_name("Other.ini")
    other_ini.write_text("[Other]\n._WndType=WndFrame\n", encoding="utf-8")
    load = f'unknown:AppendItemFromIni("{ini_path}", "Template")\n'
    other_ini.with_suffix(".lua").write_text(import_call + load, encoding="utf-8")
    source_ini.with_name("Shared.lua").write_text(load, encoding="utf-8")
    source_ini.with_name("Distractor.ini").write_text("[Distractor]\n._WndType=WndFrame\n", encoding="utf-8")
    source_ini.with_name("Distractor.lua").write_text(load, encoding="utf-8")
    with source_ini.open("a", encoding="utf-8") as config:
        config.write("[Reference]\n._Parent=Panel\nRefPath=Panel/Other.ini\nRefNode=Other\n")

    calls = []

    def mock_analyze(_exe, _model, _effort, report, _sources, ids, *_args, interface_ini, interface_context):
        calls.append((interface_ini, list(ids), interface_context))
        return {"scan_id": report["scan_id"], "results": [
            {"id": ident, "status": "unresolved", "explanation": "Test review", "relations": []}
            for ident in ids
        ]}

    monkeypatch.setattr(gui, "analyze_batch", mock_analyze)
    with open_app() as app:
        app.path.set(str(source_ini.parent))
        app.scan()
        dynamic = [record for record in app.report["records"] if record["kind"] == "lua_load"]
        panel_ids = [r["id"] for r in dynamic if r["file"].endswith("/Panel.lua")]
        other_ids = [r["id"] for r in dynamic if r["file"].endswith(("/Other.lua", "/Shared.lua"))]
        expected_ids = set(panel_ids + other_ids)
        static = {r["id"]: r["status"] for r in dynamic if r["id"] in expected_ids}
        assert len(panel_ids) == 6 and len(other_ids) == 2
        assert set(static.values()) == {"resolved", "unresolved"}

        app.search.set("Distractor.lua")
        app.populate()
        other, = app.table.get_children()
        app.table.selection_set(other)
        app.analyze()

        picker = next(widget for widget in app.root.winfo_children() if isinstance(widget, gui.tk.Toplevel))
        contents, = picker.winfo_children()
        search = next(widget for widget in contents.winfo_children() if isinstance(widget, gui.ttk.Entry))
        search.insert(0, "Panel\\Panel.ini")
        table = next(widget for widget in contents.winfo_children() if isinstance(widget, gui.ttk.Treeview))
        panel, = table.get_children()
        assert table.item(panel, "values") == ("Panel/Panel.ini", "7")
        table.selection_set(panel)
        search.delete(0, "end")
        search.insert(0, "Other.ini")
        other, = table.get_children()
        table.selection_set(other)
        search.delete(0, "end")
        assert set(table.selection()) == {panel, other}
        actions = next(widget for widget in contents.winfo_children() if isinstance(widget, gui.ttk.Frame))
        next(button for button in actions.winfo_children() if button.cget("text") == "分析").invoke()

        other_ini = "ui/Config/Default/Panel/Other.ini"
        shared, = [r["id"] for r in dynamic if r["file"].endswith("/Shared.lua")]
        assert calls == [(other_ini, other_ids, {shared: [other_ini, ini_path]}),
                         (ini_path, panel_ids[:5], {}), (ini_path, panel_ids[5:], {})]
        stored = read_json(tmp_path / "output/scan.json")["records"]
        assert {r["id"]: r["status"] for r in stored if r.get("ai_reviews")} == static


def test_analysis_button_submits_only_selected_unresolved_rows(tmp_path, source_ini, open_app, monkeypatch):
    source_ini.with_suffix(".lua").write_text(
        'local INI = "ui/Config/Default/Panel/Panel.ini"\n'
        'local content = Station.Lookup("Normal/Panel", "")\n'
        'content:AppendItemFromIni(INI, "Template")\n'
        'unknown:AppendItemFromIni(INI, "Template")\n'
        'another:AppendItemFromIni(INI, "Template")\n',
        encoding="utf-8",
    )
    calls = []

    def mock_analyze(_exe, _model, _effort, report, _sources, ids, *_args, interface_ini, interface_context):
        calls.append((interface_ini, list(ids), interface_context))
        ini = "ui/Config/Default/Panel/Panel.ini"
        return {"scan_id": report["scan_id"], "results": [
            {"id": ident, "status": "suggested", "explanation": "Selected for review", "relations": [{
                "host_ini": ini, "host_node": "Content", "host_path": "Panel/Content", "receiver_ini": ini,
                "target_ini": ini, "target_node": "Template", "instance_name": "Template",
                "evidence": [{"file": ini, "line": 4}, {"file": ini[:-4] + ".lua", "line": 4}],
            }]}
            for ident in ids
        ]}

    monkeypatch.setattr(gui, "analyze_batch", mock_analyze)
    with open_app() as app:
        app.path.set(str(source_ini))
        app.scan()
        resolved, selected, unselected = app.report["records"]
        assert [row["status"] for row in (resolved, selected, unselected)] == [
            "resolved", "unresolved", "unresolved"
        ]
        app.table.selection_set((resolved["id"], selected["id"]))
        button = next(button for button in app.buttons if button.cget("text") == "AI 分析选中项")
        button.invoke()

        assert calls == [(None, [selected["id"]], {})]
        assert app.table.set(selected["id"], "status") == "AI 待复核"
        assert app.table.set(selected["id"], "host") == "AI 建议：Content"
        assert set(app.table.selection()) == {resolved["id"], selected["id"]}
        stored = read_json(tmp_path / "output/scan.json")["records"]
        assert [row["id"] for row in stored if row.get("ai_reviews")] == [selected["id"]]
        assert stored[1]["status"] == "unresolved" and not stored[1]["relations"][0]["host_node"]

        app.table.selection_set(selected["id"])
        app.populate()
        detail = app.details.get("1.0", "end").split("\n\n{", 1)[0]
        assert "静态状态：未解析" in detail and "AI 建议（待复核）" in detail
        assert "挂载路径：Panel/Content" in detail and "模板：Panel/Panel.ini / Template" in detail
        assert "证据：ui/Config/Default/Panel/Panel.lua:4" in detail

    with open_app() as app:
        app.filter.set("未解析")
        for query in ("Content", "Panel/Content"):
            app.search.set(query)
            app.populate()
            assert app.table.get_children() == (selected["id"],)
            assert app.table.set(selected["id"], "host") == "AI 建议：Content"


def test_startup_migrates_newest_valid_timestamped_report(tmp_path, source_ini, open_app):
    output = tmp_path / "output"
    first, _ = scan(source_ini)
    latest, _ = scan(source_ini.parent)
    save_report(first, output / "20261129-103000")
    save_report(latest, output / "20261130-091200")
    save_report(first, output / "custom-export")
    invalid = output / "20261130-100000/scan.json"
    invalid.parent.mkdir()
    invalid.write_text("{", encoding="utf-8")

    with open_app() as app:
        assert Path(app.path.get()) == source_ini.parent
        assert app.report["scan_id"] == latest["scan_id"]
        assert read_json(output / "scan.json")["scan_id"] == latest["scan_id"]
        assert read_json(output / "20261130-091200/scan.json") == latest
        assert invalid.read_text(encoding="utf-8") == "{"


def test_cancel_before_saving_preserves_last_report(tmp_path, source_ini, open_app, monkeypatch):
    with open_app() as app:
        app.path.set(str(source_ini))
        app.scan()
        output = tmp_path / "output"
        before = report_bytes(output)

        def cancel_after_scan(path, progress, cancelled):
            result = scan(path, progress, cancelled)
            app.cancel.set()
            return result

        monkeypatch.setattr(gui, "scan", cancel_after_scan)
        app.path.set(str(source_ini.parent))
        with pytest.raises(InterruptedError):
            app.scan()

        assert report_bytes(output) == before


def test_failed_report_replacement_rolls_back_all_files(tmp_path, source_ini, monkeypatch):
    output = tmp_path / "output"
    previous, _ = scan(source_ini)
    refreshed, _ = scan(source_ini.parent)
    save_report(previous, output)
    before = report_bytes(output)
    original_replace = os.replace

    def reject_scan_file(source, target):
        if target == output / "scan.json":
            assert read_json(output / "unresolved.json")["scan_id"] == refreshed["scan_id"]
            raise PermissionError("scan.json is locked")
        original_replace(source, target)

    monkeypatch.setattr(os, "replace", reject_scan_file)
    with pytest.raises(PermissionError, match="scan.json is locked"):
        save_report(refreshed, output)

    assert report_bytes(output) == before
    assert not any(path.is_dir() for path in output.iterdir())


@pytest.mark.parametrize("legacy_report", [False, True], ids=["incremental-report", "legacy-report"])
def test_partial_rescans_keep_other_results_and_validate_only_selected_ai(tmp_path, source_ini, open_app, monkeypatch, legacy_report):
    panel = "ui/Config/Default/Panel/Panel.ini"
    other = "ui/Config/Default/Other/Other.ini"
    deleted = source_ini.with_name("Deleted.ini")
    deleted.write_text("[Deleted]\n._WndType=WndFrame\n", encoding="utf-8")
    deleted.with_suffix(".lua").write_text(f'unknown:AppendItemFromIni("{panel}", "Template")\n', encoding="utf-8")
    second = source_ini.parent.parent / "Other/Other.ini"
    second.parent.mkdir()
    second.write_text("[Other]\n._WndType=WndFrame\n[Item]\n._Parent=Other\n", encoding="utf-8")
    second.with_suffix(".lua").write_text(f'unknown:AppendItemFromIni("{other}", "Item")\n', encoding="utf-8")

    requests = []

    def mock_analyze(_exe, _model, _effort, report, _sources, ids, *_args, interface_ini, interface_context):
        requests.append(interface_ini)
        return {"scan_id": report["scan_id"], "results": [
            {"id": ident, "status": "unresolved", "explanation": interface_ini, "relations": []} for ident in ids
        ]}

    monkeypatch.setattr(gui, "analyze_batch", mock_analyze)
    path = tmp_path / "output/scan.json"
    if legacy_report:
        original, _ = scan(source_ini.parent)
        save_report(original, path.parent)
    with open_app() as app:
        if not legacy_report:
            app.path.set(str(source_ini.parent))
            app.scan()
        previous = {record["id"] for record in app.report["records"]}
        assert len(previous) == 2

        app.path.set(str(second))
        assert set(app.table.get_children()) == previous
        app.scan()
        groups = dynamic_load_groups(app.report)
        assert {record["id"] for record in read_json(path)["records"]} == previous | set(groups[other])

        script = source_ini.with_suffix(".lua")
        script.write_text("-- changed since scan\n" + script.read_text(encoding="utf-8"), encoding="utf-8")
        deleted.unlink()
        deleted.with_suffix(".lua").unlink()
        app.scan()
        assert set(app.table.get_children()) == previous | set(groups[other])
        app.analyze_inis({other: groups[other]})
        with pytest.raises(ValueError, match="Panel/Panel.lua"):
            app.analyze_inis({panel: groups[panel]})
        assert requests == [other]

        app.path.set(str(source_ini.parent))
        app.scan()
        refreshed = dynamic_load_groups(app.report)
        assert set(refreshed) == {panel, other}
        assert refreshed[panel] != groups[panel]
        assert refreshed[other] == groups[other]

    with open_app() as app:
        assert Path(app.path.get()) == source_ini.parent
        assert dynamic_load_groups(app.report) == refreshed
        assert app.table.set(refreshed[other][0], "status") == "AI 待复核"
        assert app.table.set(refreshed[panel][0], "status") == "未解析"


def test_local_codex_ignores_saved_executable(tmp_path, open_app, monkeypatch):
    settings = tmp_path / "settings.json"
    settings.write_text('{"codex":"obsolete.exe"}', encoding="utf-8")
    calls = []
    monkeypatch.setattr(gui, "list_models", lambda exe, *_: calls.append(exe) or [])
    with open_app() as app:
        app.refresh_models()
        assert calls == ["local-codex"]
        app.save_settings()
        assert "codex" not in read_json(settings)
        monkeypatch.setattr(gui, "find_codex", lambda: "")
        errors = []
        monkeypatch.setattr(gui.messagebox, "showerror", lambda *args: errors.append(args))
        app.refresh_models()
        app.run_analysis({})
        assert len(errors) == 2
        assert calls == ["local-codex"]
