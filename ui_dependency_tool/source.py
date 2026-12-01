from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass
import hashlib
import re
from pathlib import Path
from typing import Callable


LUA_DEPENDENCY_CALLS = ("require", "dofile", "loadfile")
ITEM_HANDLE_TYPES = {"Handle", "FlexHandle", "TreeLeaf"}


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
        self.interface_lua: dict[str, list[str]] = {}
        self.lua_dependencies: dict[str, list[str]] = {}
        self.script_classes = {}
        self.frames: dict[str, list[Ref]] = {}
        self.reference_parents: dict[Ref, Ref] = {}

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
            raise ValueError("只能读取本次扫描索引中的源文件")
        path = (self.client / record["path"]).resolve()
        allowed = (self.default.resolve(), (self.ui / "Script").resolve())
        if path != self.ui / "module_info.xml" and not any(path.is_relative_to(root) for root in allowed):
            raise ValueError("文件不在允许的源目录内")
        return path

    def read(self, raw: str, check_hash=False) -> str:
        data = self.physical(raw).read_bytes()
        if check_hash and digest(data) != self.files[raw.casefold()]["sha256"]:
            raise ValueError(f"源文件已变化，请重新扫描：{raw}")
        return decode(data)[0]

    def load(self, progress: Callable[[str], None] = lambda _: None, cancelled=lambda: False, *, select_scripts=True):
        paths = sorted(self.default.rglob("*.ini"))
        script = self.ui / "Script"
        module_file = self.ui / "module_info.xml"
        if module_file.is_file():
            paths.append(module_file)
        # Other Lua files remain available for on-demand AI reads.
        paths += sorted(self.default.rglob('*.lua'))
        if script.is_dir():
            paths += sorted(script.rglob('*.lua'))
        if not script.is_dir():
            self.warnings.append({"code": "script_directory_missing", "path": str(script)})
        lua_sources = {}
        module_text = ""
        for i, path in enumerate(paths):
            if cancelled():
                raise InterruptedError("扫描已取消")
            if i % 100 == 0:
                progress(f"建立源文件索引 {i + 1}/{len(paths)}：{path.name}")
            rel = path.relative_to(self.client).as_posix()
            try:
                resolved = path.resolve()
                if not (resolved == module_file or resolved.is_relative_to(self.default) or resolved.is_relative_to(script)):
                    raise ValueError("跳过指向扫描目录外的链接")
                rel = resolved.relative_to(self.client).as_posix()
                data = path.read_bytes()
                text, encoding = decode(data)
                self.files[rel.casefold()] = {"path": rel, "sha256": digest(data), "encoding": encoding}
                if path.suffix.casefold() == ".lua":
                    if select_scripts:
                        lua_sources[rel] = text
                elif path.suffix.casefold() == ".ini":
                    ini = self.parse_ini(rel, text)
                    self.inis[rel.casefold()] = ini
                elif resolved == module_file:
                    module_text = text
            except (OSError, RuntimeError, UnicodeError, ValueError) as exc:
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
                    matches = self.frames.setdefault(name.casefold(), [])
                    if ref not in matches:
                        matches.append(ref)

        if select_scripts:
            self._select_scripts(lua_sources, progress, cancelled, module_text)

    def resolve_script_dependency(self, source: Path, expression: str) -> Path | None:
        raw = expression.replace('\\', '/')
        relative = Path(raw if raw.lower().endswith('.lua') else raw.replace('.', '/') + '.lua')
        candidates = [relative] if relative.is_absolute() else [base / relative for base in (source.parent, self.ui / 'Script', self.client)]
        return next((path for path in candidates if path.is_file()), None)

    def _select_scripts(self, lua_sources, progress, cancelled, module_text):
        from tree_sitter import Language, Parser
        import tree_sitter_lua
        from .scanner import lua_string, parse_lua
        from .script_classes import collect_script_classes

        roots = {}
        fallback = defaultdict(dict)
        indexed = {path.casefold(): path for path in lua_sources}
        scope = self.selected_directory or self.default
        for ini in self.inis.values():
            physical = self.client / ini.path
            if not physical.is_relative_to(scope) or (self.selected_ini and physical != self.selected_ini):
                continue
            same = indexed.get(ini.path[:-4].casefold() + '.lua')
            roots[ini.path] = [same] if same else []
            if not same:
                fallback[ini.path.rsplit('/', 1)[0].casefold()][ini.path.casefold()] = ini.path

        parser = Parser(Language(tree_sitter_lua.language()))
        class_names = {section["WndClassName"] for ini in self.inis.values() for section in ini.sections.values()
                       if section.get("WndClassName")}
        self.script_classes = collect_script_classes(lua_sources, class_names, "ui/module_info.xml", module_text,
                                                    parser, cancelled)
        facts = {}

        def inspect(path):
            if path not in facts:
                references, imports = set(), []
                source = lua_sources[path].encode('utf-8')
                nodes = [parse_lua(parser, source).root_node]
                while nodes:
                    node = nodes.pop()
                    if node.type == 'comment':
                        continue
                    if node.type == 'string':
                        value = lua_string(source[node.start_byte:node.end_byte].decode('utf-8'))
                        if value and value.casefold().endswith('.ini'):
                            references.add(value.replace('\\', '/').casefold())
                        continue
                    nodes.extend(reversed(node.named_children))
                    name = node.child_by_field_name('name') if node.type == 'function_call' else None
                    if name is not None and name.text.decode('utf-8') in LUA_DEPENDENCY_CALLS:
                        args = node.child_by_field_name('arguments')
                        argument = next((child for child in args.named_children if child.type != 'comment'), None) if args else None
                        value = lua_string(source[argument.start_byte:argument.end_byte].decode('utf-8')) if argument is not None and argument.type == 'string' else None
                        imports.append((value, node.start_point.row + 1))
                facts[path] = references, imports
            return facts[path]

        # First narrow fallback candidates by filename, then require a matching Lua string literal.
        needles = {parent: re.compile('|'.join(re.escape(path.rsplit('/', 1)[1]) for path in inis))
                   for parent, inis in fallback.items()}
        for path, text in lua_sources.items():
            if cancelled():
                raise InterruptedError("扫描已取消")
            parent = path.rsplit('/', 1)[0].casefold()
            if parent not in needles or not needles[parent].search(text.casefold()):
                continue
            references, _ = inspect(path)
            matches = set()
            for reference in references:
                key = parent + '/' + reference if '/' not in reference else self.canonical(reference).casefold()
                if key in fallback[parent]:
                    matches.add(fallback[parent][key])
            for ini in matches:
                roots[ini].append(path)

        direct = {}

        def dependencies(path):
            if path not in direct:
                targets = set()
                _, imports = inspect(path)
                for literal, line in imports:
                    if literal is None:
                        self.warnings.append({'code': 'dynamic_lua_dependency', 'path': path, 'line': line})
                        continue
                    try:
                        target = self.resolve_script_dependency(self.client / path, literal)
                        known = indexed.get(self.relative(target).casefold()) if target is not None else None
                    except (OSError, RuntimeError, ValueError):
                        known = None
                    if known:
                        targets.add(known)
                    else:
                        self.warnings.append({'code': 'literal_lua_dependency_missing', 'path': path, 'expression': literal})
                direct[path] = sorted(targets, key=str.casefold)
            return direct[path]

        scanned = set()
        for i, (ini, entry) in enumerate(roots.items(), 1):
            if cancelled():
                raise InterruptedError("扫描已取消")
            if i == 1 or i % 100 == 0:
                progress(f"定位 INI 对应脚本 {i}/{len(roots)}：{Path(ini).name}")
            pending = deque(entry)
            found = set()
            limit = max(128, len(entry) * 2)
            while pending:
                if cancelled():
                    raise InterruptedError("扫描已取消")
                path = pending.popleft()
                if path in found:
                    continue
                if len(found) >= limit:
                    self.warnings.append({'code': 'interface_dependency_limit', 'path': ini})
                    break
                found.add(path)
                pending.extend(dependencies(path))
            self.interface_lua[ini] = sorted(found, key=str.casefold)
            scanned.update(found)
        self.lua_files = sorted(scanned, key=str.casefold)
        self.lua_dependencies = {path: [target for target in direct[path] if target in scanned]
                                 for path in self.lua_files if any(target in scanned for target in direct[path])}
        if self.selected_ini and not scanned:
            self.warnings.append({'code': 'interface_lua_not_found', 'path': str(self.selected_ini)})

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
        refs = self.frames.get(path.replace("\\", "/").strip("/").casefold(), [])
        return refs[0] if len(refs) == 1 else None

    def station_lookup(self, args: list, *, frame_hint: Ref | None = None) -> Ref | None:
        if not 1 <= len(args) <= 2 or any(not isinstance(arg, str) for arg in args):
            return None
        parts = [part for part in args[0].replace("\\", "/").split("/") if part]
        if len(parts) < 2:
            return None
        if (frame_hint and self.frame_layer(frame_hint).casefold() == parts[0].casefold()
                and frame_hint.runtime_path.casefold() == parts[1].casefold()):
            frame = frame_hint
        else:
            frame = self.frame("/".join(parts[:2]))
        wnd = self._tree_path(frame, "/".join(parts[2:]), window=True, allow_parent=False) if frame else None
        return self.lookup(wnd, ["", args[1]]) if wnd and len(args) == 2 else wnd

    def frame_layer(self, frame: Ref) -> str:
        ini = self.ini(frame.ini)
        return ini.sections[frame.node].get("._Parent", "") if ini else ""

    def lookup_window(self, args: list, *, frame_hint: Ref | None = None) -> Ref | None:
        if len(args) != 1 or not isinstance(args[0], str) or re.search(r"[/\\]", args[0]):
            return None
        if frame_hint and self.matches_bound_frame(args[0], frame_hint):
            return frame_hint
        frame = self.frame(args[0])
        return frame if frame and self.node_type(frame) == "WndFrame" else None

    def matches_bound_frame(self, name: str, frame: Ref) -> bool:
        if frame.runtime_path.casefold() != name.casefold():
            return False
        layer = self.frame_layer(frame).casefold()
        # SearchFrame searches across all layers. A bound sender's frame
        # resolves competing definitions in its own layer only.
        return bool(layer) and all(
            self.frame_layer(candidate).casefold() == layer
            for candidate in self.frames.get(name.casefold(), ())
        )

    @staticmethod
    def open_window_name(args: list) -> str | None:
        if not args or not isinstance(args[0], str):
            return None
        name = args[0].rsplit("/", 1)[-1] if len(args) == 1 else args[1]
        return name if isinstance(name, str) and not re.search(r"[/\\]", name) else None

    def open_window_definition(self, args: list) -> Ref | None:
        name = self.open_window_name(args)
        if name is None:
            return None
        path = args[0]
        if "." not in path:
            if len(args) > 2 and type(args[2]) is not bool:
                return None
            path += "_new.ini" if len(args) > 2 and args[2] else ".ini"
        ini = self.ini(path)
        if not ini:
            return None
        # CreateWndFrame_New reads the first INI section as the frame definition.
        node = next(iter(ini.sections), None)
        if ini.sections.get(node, {}).get("._WndType") != "WndFrame" or len(ini.chain(node)) != 1:
            return None
        return Ref(ini.path, node, ini.path, name or node)

    def open_window(self, args: list, *, frame_hint: Ref | None = None) -> Ref | None:
        name = self.open_window_name(args)
        if frame_hint and name and self.matches_bound_frame(name, frame_hint):
            return frame_hint
        frame = self.open_window_definition(args)
        if frame:
            # KWndStation::OpenFrame can return an existing frame of the same name.
            existing = self.frames.get(frame.runtime_path.casefold(), [])
            if all(ref.ini == frame.ini and ref.node == frame.node for ref in existing):
                return frame
        return None

    def node_type(self, obj: Ref) -> str:
        ini = self.ini(obj.ini)
        return ini.sections.get(obj.node, {}).get("._WndType", "") if ini else ""

    def parent(self, obj: Ref) -> Ref | None:
        if obj in self.reference_parents:
            return self.reference_parents[obj]
        ini = self.ini(obj.ini)
        node = ini.sections.get(obj.node, {}).get("._Parent", "") if ini else ""
        if ini and node in ini.sections and obj.runtime_path.endswith("/" + obj.node):
            return Ref(obj.ini, node, obj.host_ini, obj.runtime_path.rsplit("/", 1)[0])
        return None

    def reference_root(self, obj: Ref) -> Ref | None:
        ini = self.ini(obj.ini)
        cfg = ini.sections.get(obj.node, {}) if ini else {}
        target = self.ini(cfg["RefPath"]) if cfg.get("RefPath") else None
        name = cfg.get("RefNode", "")
        if (cfg.get("._WndType", "").startswith("Wnd") and target and
                target.sections.get(name, {}).get("._WndType", "").startswith("Wnd")):
            ref = Ref(target.path, name, obj.host_ini, f"{obj.runtime_path}/{name}")
            self.reference_parents[ref] = obj
            return ref
        return None

    def reference_evidence(self, obj: Ref, *, get_parent):
        visited = set()
        while self.reference_parents and isinstance(obj, Ref) and obj not in visited:
            visited.add(obj)
            mount = self.reference_parents.get(obj)
            if mount:
                ini = self.ini(mount.ini)
                yield {"file": ini.path, "line": ini.key_lines[(mount.node, "RefPath")]}
            obj = get_parent(obj)

    def child_nodes(self, obj: Ref, *, window: bool) -> list[Ref]:
        ini = self.ini(obj.ini)
        if not ini:
            return []
        children = []
        for name in ini.children.get(obj.node, []):
            kind = ini.sections[name].get("._WndType", "")
            if kind and kind.startswith("Wnd") == window:
                children.append(Ref(obj.ini, name, obj.host_ini, f"{obj.runtime_path}/{name}"))
        if window:
            ref = self.reference_root(obj)
            if ref:
                children.append(ref)
        return children

    def root_handle(self, wnd: Ref) -> Ref | None:
        handles = [ref for ref in self.child_nodes(wnd, window=False) if self.node_type(ref) in ITEM_HANDLE_TYPES]
        return handles[0] if len(handles) == 1 else None

    def registered_pages(self, obj: Ref) -> list[tuple[Ref, Ref]]:
        if self.node_type(obj) != "WndPageSet":
            return []
        ini = self.ini(obj.ini)
        cfg = ini.sections[obj.node]
        try:
            count = int(cfg.get("PageCount", "0"))
        except ValueError:
            return []

        def loaded_window(name):
            props = ini.sections[name]
            try:
                return props.get("._WndType", "").startswith("Wnd") and int(props.get("UnLoad", "0")) == 0
            except ValueError:
                return False

        if count <= 0 or not loaded_window(obj.node):
            return []
        # BuildPageRelation registers direct WndPage children using the first
        # matching Page_N entry and searches the PageSet's subtree for its tab.
        page_indexes = {}
        for key, name in cfg.items():
            if re.fullmatch(r"Page_(0|[1-9][0-9]{0,9})", key):
                index = int(key[5:])
                if index < count:
                    page_indexes[name] = min(index, page_indexes.get(name, index))
        tab_names = {cfg.get(f"CheckBox_{index}", "").casefold() for index in page_indexes.values()} - {""}
        if not tab_names:
            return []
        tabs = defaultdict(list)
        for name in ini.sections:
            if name.casefold() not in tab_names:
                continue
            chain = ini.chain(name)
            if obj.node in chain[:-1]:
                suffix = chain[chain.index(obj.node) + 1:]
                if all(loaded_window(part) for part in suffix):
                    tabs[name.casefold()].append(Ref(obj.ini, name, obj.host_ini,
                                                    "/".join([obj.runtime_path, *suffix])))
        pairs = []
        for name in ini.children.get(obj.node, ()):
            index = page_indexes.get(name)
            if index is None or ini.sections[name].get("._WndType") != "WndPage" or not loaded_window(name):
                continue
            candidates = tabs[cfg.get(f"CheckBox_{index}", "").casefold()]
            if len(candidates) == 1 and self.node_type(candidates[0]) == "WndCheckBox":
                pairs.append((Ref(obj.ini, name, obj.host_ini, f"{obj.runtime_path}/{name}"), candidates[0]))
        return pairs

    def _tree_path(self, obj: Ref, path: str, *, window: bool, get_parent=None, allow_parent=True,
                   find_child=None) -> Ref | None:
        get_parent = get_parent or self.parent
        for part in path.replace("\\", "/").strip("/").split("/"):
            if not part:
                continue
            if part == ".." and allow_parent:
                obj = get_parent(obj)
                if not isinstance(obj, Ref) or self.node_type(obj).startswith("Wnd") != window:
                    return None
                continue
            if not window and self.node_type(obj) not in ITEM_HANDLE_TYPES:
                return None
            if find_child is not None:
                obj = find_child(obj, part, window=window)
                if not isinstance(obj, Ref):
                    return None
                continue
            expected = part.casefold() if window else part
            matches = [ref for ref in self.child_nodes(obj, window=window)
                       if (ref.node.casefold() if window else ref.node) == expected]
            if len(matches) != 1:
                return None
            obj = matches[0]
        return obj

    def lookup(self, obj: Ref, args: list, *, get_parent=None, find_child=None) -> Ref | None:
        if not args or any(not isinstance(a, str) for a in args) or len(args) > 2:
            return None
        kind = self.node_type(obj)
        if kind.startswith("Wnd"):
            wnd = self._tree_path(obj, args[0], window=True, get_parent=get_parent, find_child=find_child)
            if len(args) == 1 or wnd is None:
                return wnd
            handle = self.root_handle(wnd)
            if not args[1] or not handle:
                return handle
            return self._tree_path(handle, args[1], window=False, get_parent=get_parent, find_child=find_child)
        if kind in ITEM_HANDLE_TYPES and len(args) == 1 and args[0]:
            return self._tree_path(obj, args[0], window=False, get_parent=get_parent, find_child=find_child)
        return None

    def search(self, obj: Ref, args: list) -> Ref | None:
        if len(args) != 1 or not isinstance(args[0], str) or not args[0]:
            return None
        name = args[0]
        kind = self.node_type(obj)
        if not kind.startswith("Wnd") and kind not in ITEM_HANDLE_TYPES:
            return None
        pending = [(obj, frozenset())]
        matches = []
        for _ in range(4096):
            if not pending:
                return matches[0] if len(matches) == 1 else None
            ref, ancestors = pending.pop()
            identity = (ref.ini, ref.node)
            if identity in ancestors:
                continue
            kind = self.node_type(ref)
            actual = ref.runtime_path.rsplit("/", 1)[-1]
            if kind.startswith("Wnd"):
                if ref != obj and actual.casefold() == name.casefold():
                    matches.append(ref)
                handle = self.root_handle(ref)
                children = self.child_nodes(ref, window=True) + ([handle] if handle else [])
            else:
                if actual == name:
                    matches.append(ref)
                children = self.child_nodes(ref, window=False) if kind in ITEM_HANDLE_TYPES else []
            if len(matches) > 1:
                return None
            ancestors = ancestors | {identity}
            pending.extend((child, ancestors) for child in children)
        return None

    def exported(self, obj: Ref, field: str) -> Ref | None:
        if field == "Ref":
            ref = self.reference_root(obj)
            if ref:
                return ref
        ini = self.ini(obj.ini)
        if not ini or len(ini.chain(obj.node)) != 1 or "/" in obj.runtime_path:
            return None
        chains = [ini.chain(name) for name, cfg in ini.sections.items() if cfg.get("ExportToLua") == field]
        matches = [chain for chain in chains if chain[0] == obj.node]
        if len(matches) == 1:
            return Ref(obj.ini, matches[0][-1], obj.host_ini, "/".join([obj.runtime_path, *matches[0][1:]]))
        return None
