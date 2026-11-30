from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from pathlib import Path
from typing import Callable


LUA_DEPENDENCY_CALLS = ("require", "dofile", "loadfile")


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode(data: bytes) -> tuple[str, str]:
    if data.startswith(b"\xef\xbb\xbf"):
        return data.decode("utf-8-sig"), "utf-8-sig"
    # ASCII is identical in both encodings. Legacy client files use GBK.
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("gb18030"), "gb18030"


def default_path(path: str | Path) -> Path:
    path = Path(path).resolve()
    for candidate in (path, path / "Config/Default", path / "ui/Config/Default", path / "client/ui/Config/Default"):
        if candidate.is_dir() and [p.casefold() for p in candidate.parts[-3:]] == ["ui", "config", "default"]:
            return candidate
    if path.is_dir():
        for parent in path.parents:
            if [part.casefold() for part in parent.parts[-3:]] == ['ui', 'config', 'default']:
                return parent
    raise ValueError("请选择 ui\\Config\\Default、它的子目录，或包含它的 ui／客户端目录。")


@dataclass(frozen=True)
class Ref:
    """Definition identity and, when proven, its placement in a host interface."""
    ini: str
    node: str
    host_ini: str
    runtime_path: str


@dataclass(frozen=True)
class Template:
    ini: str
    node: str
    file: str
    line: int


@dataclass
class Ini:
    path: str
    sections: dict[str, dict[str, str]]
    lines: dict[str, int]
    key_lines: dict[tuple[str, str], int]
    children: dict[str, list[str]]

    def chain(self, name: str) -> list[str]:
        chain: list[str] = []
        while name in self.sections and name not in chain:
            chain.insert(0, name)
            name = self.sections[name].get("._Parent", "")
        return chain

    def ref(self, name: str) -> Ref | None:
        if name not in self.sections:
            return None
        return Ref(self.path, name, self.path, "/".join(self.chain(name)))


class Sources:
    def __init__(self, path: str | Path):
        selected = Path(path).resolve()
        self.selected_ini = selected if selected.is_file() and selected.suffix.casefold() == '.ini' else None
        if selected.is_file() and self.selected_ini is None:
            raise ValueError('单文件检测请选择 .ini 界面文件')
        if self.selected_ini:
            root = next((p for p in selected.parents if [part.casefold() for part in p.parts[-3:]] == ['ui', 'config', 'default']), None)
            if root is None:
                raise ValueError('单界面 INI 必须位于 ui/Config/Default 目录内')
            self.default = root
        else:
            self.default = default_path(path)
        self.selected_directory = selected if selected.is_dir() and selected != self.default and selected.is_relative_to(self.default) else None
        self.ui = self.default.parent.parent
        self.client = self.ui.parent
        self.inis: dict[str, Ini] = {}
        self.files: dict[str, dict] = {}
        self.warnings: list[dict] = []
        self.lua_files: list[str] = []
        self.frames: dict[str, list[Ref]] = {}

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.client).as_posix()

    def canonical(self, raw: str) -> str:
        value = raw.replace("\\", "/").lstrip("/")
        if ":" in value or ".." in value.split("/"):
            return ""
        prefix = "ui/config/default/"
        if not value.casefold().startswith("ui/"):
            value = "ui/Config/Default/" + value
        return value if value.casefold().startswith(prefix) else ""

    def ini(self, raw: str) -> Ini | None:
        return self.inis.get(self.canonical(raw).casefold())

    def physical(self, raw: str) -> Path:
        # Only indexed text files may be read by the AI bridge.
        record = self.files.get(raw.casefold())
        if record is None:
            raise ValueError("只能读取本次扫描索引中的 INI／Lua 文件")
        path = (self.client / record["path"]).resolve()
        allowed = (self.default.resolve(), (self.ui / "Script").resolve())
        if not any(path.is_relative_to(root) for root in allowed):
            raise ValueError("文件不在允许的源目录内")
        return path

    def read(self, raw: str, check_hash=False) -> str:
        data = self.physical(raw).read_bytes()
        if check_hash and digest(data) != self.files[raw.casefold()]["sha256"]:
            raise ValueError(f"源文件已变化，请重新扫描：{raw}")
        return decode(data)[0]

    def load(self, progress: Callable[[str], None] = lambda _: None, cancelled=lambda: False):
        paths = sorted(self.default.rglob("*.ini"))
        script = self.ui / "Script"
        if self.selected_ini:
            analyzed = set(self.interface_scripts())
        elif self.selected_directory:
            analyzed = set(self.script_dependencies(sorted(self.selected_directory.rglob('*.lua')), self.selected_directory))
        else:
            analyzed = None
        # Index other scripts for on-demand AI reads, without analyzing their calls.
        paths += sorted(self.default.rglob('*.lua'))
        if script.is_dir():
            paths += sorted(script.rglob('*.lua'))
        if not script.is_dir():
            self.warnings.append({"code": "script_directory_missing", "path": str(script)})
        for i, path in enumerate(paths):
            if cancelled():
                raise InterruptedError("扫描已取消")
            rel = self.relative(path)
            if i % 100 == 0:
                progress(f"读取源文件 {i + 1}/{len(paths)}：{path.name}")
            try:
                resolved = path.resolve()
                if not (resolved.is_relative_to(self.default) or resolved.is_relative_to(script)):
                    raise ValueError("跳过指向扫描目录外的链接")
                data = path.read_bytes()
                text, encoding = decode(data)
                self.files[rel.casefold()] = {"path": rel, "sha256": digest(data), "encoding": encoding}
                if path.suffix.casefold() == ".lua":
                    if analyzed is None or resolved in analyzed:
                        self.lua_files.append(rel)
                else:
                    ini = self.parse_ini(rel, text)
                    self.inis[rel.casefold()] = ini
            except (OSError, UnicodeError, ValueError) as exc:
                self.warnings.append({"code": "source_read_failed", "path": rel, "message": str(exc)})
        for ini in self.inis.values():
            for node, cfg in ini.sections.items():
                if cfg.get("._WndType") not in ("WndFrame", "WndWindow"):
                    continue
                parent = cfg.get("._Parent", "")
                if parent and parent in ini.sections:
                    continue
                ref = ini.ref(node)
                for name in (node, (parent + "/" + node).strip("/")):
                    if ref not in self.frames.setdefault(name, []):
                        self.frames[name].append(ref)

    def interface_scripts(self):
        """Same-name first, then literal dependencies; never scan every Lua as an entry point."""
        selected = self.selected_ini
        same = selected.with_suffix('.lua')
        pending = [same] if same.is_file() else []
        if not pending:
            needle = selected.name.casefold()
            for path in sorted(selected.parent.glob('*.lua')):
                try:
                    if needle in decode(path.read_bytes())[0].casefold():
                        pending.append(path)
                except (OSError, UnicodeError):
                    continue
        found = self.script_dependencies(pending, selected)
        if not found:
            self.warnings.append({'code': 'interface_lua_not_found', 'path': str(selected)})
        return found

    def resolve_script_dependency(self, source: Path, expression: str) -> Path | None:
        raw = expression.replace('\\', '/')
        relative = Path(raw if raw.lower().endswith('.lua') else raw.replace('.', '/') + '.lua')
        candidates = [relative] if relative.is_absolute() else [base / relative for base in (source.parent, self.ui / 'Script', self.client)]
        return next((path for path in candidates if path.is_file()), None)

    def script_dependencies(self, pending, origin):
        from tree_sitter import Language, Parser
        import tree_sitter_lua
        from .scanner import lua_string
        parser = Parser(Language(tree_sitter_lua.language()))
        limit = max(128, len(pending) * 2)
        found = []
        while pending:
            path = pending.pop(0).resolve()
            if path in found or not path.is_file() or not (path.is_relative_to(self.default) or path.is_relative_to(self.ui / 'Script')):
                continue
            if len(found) >= limit:
                self.warnings.append({'code': 'interface_dependency_limit', 'path': str(origin)})
                break
            found.append(path)
            try:
                source = decode(path.read_bytes())[0]
                calls, nodes = [], [parser.parse(source.encode('utf-8')).root_node]
                while nodes:
                    node = nodes.pop()
                    nodes.extend(node.named_children)
                    name = node.child_by_field_name('name') if node.type == 'function_call' else None
                    if name is None or name.text.decode('utf-8') not in LUA_DEPENDENCY_CALLS:
                        continue
                    arguments = node.child_by_field_name('arguments')
                    argument = arguments.named_children[0] if arguments and arguments.named_children else None
                    value = lua_string(argument.text.decode('utf-8')) if argument is not None and argument.type == 'string' else None
                    if value is None:
                        self.warnings.append({'code': 'dynamic_lua_dependency', 'path': self.relative(path), 'line': node.start_point.row + 1})
                    else:
                        calls.append(value)
                for dependency in calls:
                    target = self.resolve_script_dependency(path, dependency)
                    if target:
                        pending.append(target)
                    else:
                        self.warnings.append({'code': 'literal_lua_dependency_missing', 'path': self.relative(path), 'expression': dependency})
            except (OSError, UnicodeError) as exc:
                self.warnings.append({'code': 'source_read_failed', 'path': str(path), 'message': str(exc)})
        return found

    def parse_ini(self, path: str, text: str) -> Ini:
        sections, lines, keys = {}, {}, {}
        name = ""
        for number, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith((";", "#")):
                continue
            match = re.fullmatch(r"\[([^\]]+)\]\s*(?:;.*)?", line)
            if match:
                name = match[1]
                if name in sections:
                    self.warnings.append({"code": "duplicate_section", "path": path, "node": name, "line": number})
                sections.setdefault(name, {})
                lines.setdefault(name, number)
            elif name and "=" in line:
                key, value = (part.strip() for part in line.split("=", 1))
                if key in sections[name]:
                    self.warnings.append({"code": "duplicate_key", "path": path, "node": name, "key": key, "line": number})
                    continue
                sections[name][key] = value
                keys[(name, key)] = number
        children: dict[str, list[str]] = {}
        for name, cfg in sections.items():
            children.setdefault(cfg.get("._Parent", ""), []).append(name)
        return Ini(path, sections, lines, keys, children)

    def frame(self, path: str) -> Ref | None:
        refs = self.frames.get(path.replace("\\", "/").strip("/"), [])
        return refs[0] if len(refs) == 1 else None

    def child(self, obj: Ref, path: str) -> Ref | None:
        ini = self.ini(obj.ini)
        if not ini:
            return None
        node, runtime = obj.node, obj.runtime_path
        for part in path.replace("\\", "/").strip("/").split("/"):
            if not part:
                continue
            if part not in ini.children.get(node, []):
                return None
            node = part
            runtime += "/" + part
        return Ref(obj.ini, node, obj.host_ini, runtime)

    def lookup(self, obj: Ref, args: list) -> Ref | None:
        if not args or any(not isinstance(a, str) for a in args) or len(args) > 2:
            return None
        ini = self.ini(obj.ini)
        if not ini:
            return None
        if ini.sections[obj.node].get("._WndType", "").startswith("Wnd"):
            wnd = self.child(obj, args[0])
            if len(args) == 1 or wnd is None:
                return wnd
            handles = [n for n in ini.children.get(wnd.node, []) if ini.sections[n].get("._WndType") == "Handle"]
            if len(handles) != 1:
                return None
            handle = self.child(wnd, handles[0])
            if not args[1]:
                return handle
            # Legacy Wnd Lookup's second path can include the direct Handle name.
            path = args[1].replace("\\", "/")
            if path == handles[0] or path.startswith(handles[0] + "/"):
                path = path[len(handles[0]):].lstrip("/")
            return self.child(handle, path)
        return self.child(obj, args[0]) if len(args) == 1 else None

    def exported(self, obj: Ref, field: str) -> Ref | None:
        ini = self.ini(obj.ini)
        if not ini or len(ini.chain(obj.node)) != 1 or obj.runtime_path != obj.node:
            return None
        root = ini.chain(obj.node)[0]
        names = [n for n, cfg in ini.sections.items() if cfg.get("ExportToLua") == field and ini.chain(n)[0] == root]
        return ini.ref(names[0]) if len(names) == 1 else None
