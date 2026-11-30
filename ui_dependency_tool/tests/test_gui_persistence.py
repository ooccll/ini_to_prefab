from contextlib import contextmanager
import json
import os
from pathlib import Path

import pytest

pytest.importorskip("tkinter")

from ui_dependency_tool import gui
from ui_dependency_tool.report import save_report
from ui_dependency_tool.scanner import scan


@pytest.fixture
def source_ini(tmp_path):
    ini = tmp_path / "client/ui/Config/Default/Panel/Panel.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text("[Panel]\n._WndType=WndFrame\n[Template]\n._WndType=Handle\n._Parent=Panel\n", encoding="utf-8")
    ini.with_suffix(".lua").write_text(
        'function Refresh(h) h:AppendItemFromIni("ui/Config/Default/Panel/Panel.ini", "Template") end\n',
        encoding="utf-8",
    )
    return ini


@pytest.fixture
def open_app(tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "home_dir", lambda: tmp_path)
    monkeypatch.setattr(gui, "find_codex", lambda: "")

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
