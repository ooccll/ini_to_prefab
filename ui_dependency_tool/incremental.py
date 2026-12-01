"""Combine scans of one client without replacing evidence outside the refreshed scope."""
from __future__ import annotations

import json
from pathlib import Path

from .source import digest


def path_key(path):
    return path.replace("\\", "/").casefold()


def file_index(report):
    return {path_key(entry["path"]): entry for entry in report["files"]}


def scan_entries(report):
    if "entry_ini" in report:
        return report["entry_ini"]
    return [entry["path"] for entry in report["files"] if entry["path"].casefold().endswith(".ini")]


def explicit_scripts(report):
    if "interface_lua" in report:
        return report["interface_lua"]
    if report.get("selected_ini"):
        return {report["selected_ini"]: report.get("analyzed_lua", [])}
    return {}


def interface_scripts(report):
    analyzed = report.get("analyzed_lua")
    if analyzed is None:
        analyzed = [row["file"] for row in report["records"] if row["file"].casefold().endswith(".lua")]
    scripts = {path_key(path): path for path in analyzed}
    dependencies = {path_key(path): targets for path, targets in report.get("lua_dependencies", {}).items()}
    explicit = {path_key(ini): paths for ini, paths in explicit_scripts(report).items()}
    result = {}
    for ini in scan_entries(report):
        key = path_key(ini)
        if key in explicit:
            result[ini] = [scripts[path_key(path)] for path in explicit[key] if path_key(path) in scripts]
            continue
        pending = [key[:-4] + ".lua"]
        visited = set()
        while pending:
            path = path_key(pending.pop())
            if path not in scripts or path in visited:
                continue
            visited.add(path)
            pending.extend(dependencies.get(path, []))
        result[ini] = [scripts[path] for path in sorted(visited)]
    return result


def input_hashes(paths, index):
    result = {}
    for path in paths:
        key = path_key(path)
        entry = index.get(key) or index.get("ui/config/default/" + key)
        if entry:
            result[entry["path"]] = entry["sha256"]
    return result


def relation_paths(relations):
    for relation in relations:
        yield from (relation.get(key, "") for key in ("host_ini", "receiver_ini", "target_ini"))
        yield from (evidence["file"] for evidence in relation.get("evidence", []))


def snapshot_record(record, index):
    snapshot = dict(record)
    if "input_hashes" not in snapshot:
        source = record["file"]
        relations = record["relations"] + record.get("other_contexts", [])
        snapshot["input_hashes"] = input_hashes([source, source[:-4] + ".ini", *relation_paths(relations)], index)
    if record.get("ai_reviews"):
        snapshot["ai_reviews"] = [review if "input_hashes" in review else dict(
            review, input_hashes=input_hashes(relation_paths(review["relations"]), index)
        ) for review in record["ai_reviews"]]
    return snapshot


def snapshot_entries(report, index):
    if "entry_inputs" in report:
        return report["entry_inputs"]
    return {ini: input_hashes([ini, *scripts], index) for ini, scripts in interface_scripts(report).items()}


def scan_path(report):
    selected = report.get("selected_ini") or report.get("selected_directory")
    return report.get("last_scan_path") or (str(Path(report["ui_root"]).parent / selected) if selected else report["default_root"])


def merge_scans(previous, current):
    """Refresh whole analyzed Lua files and declarations within the selected source scope."""
    current_index = file_index(current)
    if previous and Path(previous["ui_root"]) != Path(current["ui_root"]):
        previous = None
    old_index = file_index(previous) if previous else {}
    old_records = {row["id"]: snapshot_record(row, old_index) for row in previous["records"]} if previous else {}
    current_lua = {path_key(path) for path in current["analyzed_lua"]}
    directory = current.get("selected_directory")
    ini = current.get("selected_ini")
    selected_directory = path_key(directory).rstrip("/") + "/" if directory else ""
    selected_files = {path_key(ini), path_key(ini)[:-4] + ".lua"} if ini else set()
    client_prefix = path_key(str(Path(current["ui_root"]).parent)).rstrip("/") + "/"

    def source_key(path):
        return path_key(path).removeprefix(client_prefix)

    def in_scope(path):
        key = source_key(path)
        if ini:
            return key in selected_files
        return not directory or key.startswith(selected_directory)

    old_associations = interface_scripts(previous) if previous and (ini or directory) else {}
    preserved = {path_key(path) for owner, scripts in old_associations.items() if not in_scope(owner) for path in scripts}
    retired = {path_key(path) for owner, scripts in old_associations.items() if in_scope(owner) for path in scripts} - preserved

    def refreshed(path):
        key = source_key(path)
        if key in current_lua or key in retired:
            return True
        return in_scope(path) and (key not in preserved or key not in current_index)

    records = {ident: row for ident, row in old_records.items() if not refreshed(row["file"])}
    for row in current["records"]:
        snapshot = snapshot_record(row, current_index)
        old = old_records.get(row["id"])
        if old and old["status"] == row["status"] and old["input_hashes"] == snapshot["input_hashes"]:
            reviews = [review for review in old.get("ai_reviews", []) if all(
                current_index.get(path_key(path), {}).get("sha256") == expected
                for path, expected in review["input_hashes"].items()
            )]
            if reviews:
                snapshot["ai_reviews"] = reviews
        records[row["id"]] = snapshot

    def merge_paths(old, new, replace):
        paths = {path_key(path): path for path in old if not replace(path)}
        paths.update((path_key(path), path) for path in new)
        return sorted(paths.values(), key=path_key)

    previous = previous or {}
    entries = merge_paths(scan_entries(previous) if previous else [], scan_entries(current), in_scope)
    analyzed_lua = merge_paths(previous.get("analyzed_lua", []), current["analyzed_lua"], refreshed)
    analyzed_ini = merge_paths(previous.get("analyzed_ini", scan_entries(previous) if previous else []),
                               current.get("analyzed_ini", scan_entries(current)), in_scope)
    dependencies = {path: targets for path, targets in previous.get("lua_dependencies", {}).items() if not refreshed(path)}
    dependencies.update(current.get("lua_dependencies", {}))
    associations = {path: scripts for path, scripts in old_associations.items() if not in_scope(path)}
    associations.update(interface_scripts(current))
    entry_inputs = {path: hashes for path, hashes in snapshot_entries(previous, old_index).items() if not in_scope(path)} if previous else {}
    entry_inputs.update(snapshot_entries(current, current_index))
    warnings = [warning for warning in previous.get("warnings", [])
                if warning["code"] != "script_directory_missing"
                and not refreshed(warning["path"]) and warning not in current["warnings"]]
    ordered = sorted(records.values(), key=lambda r: (path_key(r["file"]), r["line"], r["id"]))
    identity = [current.get("tool_version"), current["ui_root"], entry_inputs, analyzed_lua,
                [(row["id"], row["status"], row["input_hashes"]) for row in ordered],
                [(entry["path"], entry["sha256"]) for entry in current["files"]]]
    scan_id = digest(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return dict(current, scan_mode="incremental", selected_ini=None, selected_directory=None,
                last_scan_path=scan_path(current), entry_ini=entries, entry_inputs=entry_inputs,
                analyzed_ini=analyzed_ini, analyzed_lua=analyzed_lua, lua_dependencies=dependencies,
                interface_lua=associations, records=ordered, warnings=warnings + current["warnings"],
                scope=[*entries, *analyzed_lua], scan_id=scan_id)
