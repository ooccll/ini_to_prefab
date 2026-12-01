"""Static Lua syntax analysis. Unknown values never become guessed node identities."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import itertools
import math
import operator
import re
from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_lua

from . import __version__
from .source import ITEM_HANDLE_TYPES, Ref, Sources, Template, digest


APIS = {
    "AppendItemFromIni": (0, 1, 2), "AppendContentFromIni": (0, 1, 2),
    "AppendSubModuleFromIni": (0, 1, 2), "AppendTreeLeafFromIni": (0, 1, 2),
    "InsertItemFromIni": (2, 3, 4), "CreateItemData": (0, 1, None),
    "AppendItemFromData": (None, None, 1),
}
FRAME_EVENTS = {
    "OnFrameCreate", "OnFrameDestroy", "OnFrameBreathe", "OnFrameRender", "OnFrameShow", "OnFrameHide",
    "OnFrameDrag", "OnFrameDragEnd", "OnFrameDragSetPosEnd", "OnFrameFadeIn", "OnFrameFadeOut",
    "OnFrameKeyDown", "OnFrameKeyUp", "OnFrameSetFocus", "OnFrameKillFocus",
}
WINDOW_EVENTS = {
    "OnLButtonClick": "WndButton",
    "OnCheckBoxCheck": "WndCheckBox",
    "OnCheckBoxUncheck": "WndCheckBox",
    "OnEditChanged": "WndEdit",
    "OnEditSpecialKeyDown": "WndEdit",
}
CONTENT_CONTAINERS = {"WndContainer", "WndFlexContainer", "WndList", "WndTreeList", "WndTreeNode"}
# KGUI elem/Managers/itemeventmgr.h and itemeventmgr.cpp.
ITEM_EVENTS = {
    "OnItemLButtonDown": 0x01, "OnItemRButtonDown": 0x02,
    "OnItemLButtonUp": 0x04, "OnItemRButtonUp": 0x08,
    "OnItemLButtonClick": 0x10, "OnItemRButtonClick": 0x20,
    "OnItemLButtonDBClick": 0x40, "OnItemRButtonDBClick": 0x80,
    "OnItemMouseEnter": 0x100, "OnItemMouseLeave": 0x100,
}
MAX_EVENT_SENDERS = 16
CALLBACK_EVENTS = FRAME_EVENTS | WINDOW_EVENTS.keys() | ITEM_EVENTS.keys() | {"OnEvent"}
MAX_CALL_DEPTH = 12
UNKNOWN = None
NIL = object()
ABSENT = object()
PAGE_SELECTION_UNBOUND = object()
PAGE_SELECTION_AMBIGUOUS = object()
MAX_LOOP_VALUES = 16
MAX_ALTERNATIVES = 8
NUMERIC_OPERATORS = {
    "+": operator.add, "-": operator.sub, "*": operator.mul,
    "/": operator.truediv, "%": operator.mod,
}
COMPARISONS = {
    "==": operator.eq, "~=": operator.ne,
    "<": operator.lt, "<=": operator.le, ">": operator.gt, ">=": operator.ge,
}


def walk(node):
    yield node
    for child in node.named_children:
        yield from walk(child)


def txt(node):
    return node.text.decode("utf-8") if node is not None else ""


def field(node, name):
    return node.child_by_field_name(name) if node is not None else None


def method_name(node, read=txt):
    member = field(node, "method") or field(node, "field")
    return lua_string(read(member)) if member is not None and member.type == "string" else txt(member)


def lua_string(raw):
    long = re.fullmatch(r"\[(=*)\[(.*)\]\1\]", raw, re.S)
    if long:
        return re.sub(r"^\r?\n", "", long[2])
    if len(raw) < 2 or raw[0] not in "\"'":
        return None
    value = raw[1:-1]
    def replace(m):
        value = m[1]
        if value.isdigit():
            n = int(value)
            return chr(n) if n <= 255 else "\ufffd"
        mapping = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
        return mapping.get(value, value)
    return re.sub(r"\\(\d{1,3}|.)", replace, value, flags=re.S)


LUA_LEXEMES = re.compile(
    rb"""--\[(?P<comment>=*)\[.*?\](?P=comment)\]|--[^\r\n]*|\[(?P<long>=*)\[.*?\](?P=long)\]"""
    rb"""|"(?:[^"\\\r\n]|\\(?:\r\n|.))*"|'(?:[^'\\\r\n]|\\(?:\r\n|.))*'""",
    re.S,
)
LUA_ESCAPE = re.compile(rb"\\(?:\r\n|.)", re.S)


def parse_lua(parser, source):
    tree = parser.parse(source)
    if not tree.root_node.has_error:
        return tree
    # Lua 5.1 accepts unknown short-string escapes as the escaped character.
    # Keep byte offsets intact so evidence and literal evaluation use the original source.
    compatible = bytearray(source)
    for token in LUA_LEXEMES.finditer(source):
        lexeme = token[0]
        if lexeme[:1] not in (b'"', b"'"):
            continue
        for escape in LUA_ESCAPE.finditer(lexeme):
            if escape[0][1] not in b"abfnrtv0123456789\\\"'\r\n":
                compatible[token.start() + escape.start()] = ord(" ")
    return parser.parse(bytes(compatible)) if compatible != source else tree


@dataclass(eq=False)
class Function:
    node: object
    name: str
    closure: dict


@dataclass(eq=False)
class Binding:
    value: object
    conditions: frozenset = frozenset()


@dataclass(frozen=True)
class OptionalRef:
    """One proven UI reference, or nil when that path does not select an item."""

    ref: Ref


@dataclass(frozen=True)
class ChildOf:
    """A runtime-selected child, known only by its parent if the lookup succeeds."""

    parent: Ref
    window: bool


@dataclass(frozen=True)
class StringPrefix:
    prefix: str


@dataclass(frozen=True)
class Alternatives:
    values: tuple


class NavigationNames(Alternatives):
    """Names of a finite set of known UI nodes."""


@dataclass(frozen=True)
class PageChoices(Alternatives):
    owner: Ref
    pairs: tuple[tuple[Ref, Ref], ...]
    projected: tuple


@dataclass
class BranchState:
    env: dict
    writes: dict


def alternatives(values):
    options = []
    def expand(value):
        if isinstance(value, OptionalRef):
            yield value.ref
            yield NIL
        elif isinstance(value, Alternatives):
            for option in value.values:
                yield from expand(option)
        else:
            yield value
    for value in values:
        for item in expand(value):
            if item is not UNKNOWN and item is not NIL and not isinstance(item, (str, int, float, Ref, Template, StringPrefix)):
                return UNKNOWN
            if not any(type(item) is type(other) and item == other for other in options):
                options.append(item)
                if len(options) > MAX_ALTERNATIVES:
                    return UNKNOWN
    if not options:
        return UNKNOWN
    return options[0] if len(options) == 1 else Alternatives(tuple(options))


def truth(value):
    if isinstance(value, Alternatives):
        results = {truth(option) for option in value.values}
        return results.pop() if len(results) == 1 else UNKNOWN
    if value is UNKNOWN or isinstance(value, (OptionalRef, ChildOf)):
        return UNKNOWN
    return value is not NIL and value is not False


class Analyzer:
    def __init__(self, sources: Sources, path: str, parser: Parser, cancelled):
        self.sources, self.path = sources, path
        self.cancelled = cancelled
        self.text = sources.read(path, check_hash=True)
        self.original_source = self.text.encode("utf-8")
        self.tree = parse_lua(parser, self.original_source)
        self.records: dict[int, dict] = {}
        self.load_functions: set[int] = set()
        self.variants: dict[int, list[dict]] = {}
        self.stack: list[int] = []
        self.function_locals = {}
        self.captured_names = {}
        self.block_locals = {}
        self.conditional_writes = {}
        self.loop_multiplicity = 1
        self.path_multiplicity = 1
        self.function_name = "<文件顶层>"
        self.depth = 0
        self.fields: dict[tuple, object] = {}
        self.parents: dict[Ref, Ref] = {}
        self.created: dict[Ref, list[int]] = {}
        # Unlike the accumulated report provenance, these facts belong to one
        # execution path and participate in branch and entry-point rollback.
        self.dynamic_children: dict[tuple, object] = {}
        self.live_mounts: dict[Ref, tuple[tuple[str, int], ...] | None] = {}
        self.mount_context_conflicts: dict[tuple[int, object], bool] = {}
        self.read_mount_conflicts: set[tuple[int, object]] = set()
        self.mount_replay_state: dict[str, bool] = {}
        self.instance_names: dict[Ref, str] = {}
        self.moved: set[Ref] = set()
        self.reparented_children: set[ChildOf] = set()
        self.renamed: set[Ref] = set()
        self.locals: list[set[str]] = []
        self.globals: dict = {}
        self.base: dict = {}
        self.module = ""
        self.module_table: dict = {}
        self.open_witnesses: list[tuple[list[str], int]] = []
        self.open_functions: set[int] = set()
        self.frame_registrations: list[tuple[Ref, object, object, int]] = []
        self.global_registrations: list[tuple[str, Function, int]] = []
        self.branch_writes: dict | None = None
        self.branch_bindings: dict[Binding, Binding] = {}
        self.branch_origins: dict[Binding, Binding] = {}
        self.branch_local_bindings: set[Binding] = set()
        self.captured_bindings: list[set[Binding]] = []
        self.invoke_writes: list[dict] = []
        self.shared_tables: set[int] = set()
        self.functions: list[Function] = []
        self.bound_this = UNKNOWN
        self.station_frame_hint = UNKNOWN
        self.page_selections = {}
        self.callback_evidence: list[list[dict]] = []
        self.callback_names = set(CALLBACK_EVENTS)
        self.frame_layouts = {}
        self.class_fallbacks = {}
        self.scan_calls()

    def call_parts(self, node):
        name = field(node, "name")
        args = field(node, "arguments")
        return name, [arg for arg in args.named_children if arg.type != "comment"] if args else []

    def original(self, node):
        return self.original_source[node.start_byte:node.end_byte].decode("utf-8") if node is not None else ""

    def function_value(self, node, name, env):
        # Only these lexical bindings can be referenced by the function or a
        # nested closure. Copying the whole file environment into each branch
        # otherwise repeatedly clones unrelated UI tables.
        if node.id not in self.captured_names:
            self.captured_names[node.id] = {txt(child) for child in walk(node) if child.type == "identifier"}
        names = self.captured_names[node.id]
        return Function(node, name, {key: env[key] for key in env.keys() & names})

    def scan_calls(self):
        open_calls = []
        shadowed = set()
        for node in walk(self.tree.root_node):
            if node.type in ("parameters", "variable_list"):
                shadowed.update(txt(child) for child in node.named_children if child.type == "identifier")
                shadowed.update(txt(field(child, "table")) for child in node.named_children
                                if child.type in ("dot_index_expression", "bracket_index_expression")
                                and (method_name(child, self.original) == "OpenWindow"
                                     or (child.type == "bracket_index_expression" and field(child, "field").type != "string")))
            elif node.type == "function_declaration":
                declared = field(node, "name")
                if declared is not None and declared.type == "identifier":
                    shadowed.add(txt(declared))
            if node.type != "function_call":
                continue
            name, args = self.call_parts(node)
            method = method_name(name, self.original)
            if txt(name) == "ExecuteWithThis" and len(args) >= 2 and args[1].type == "string":
                self.callback_names.add(lua_string(self.original(args[1])))
            if txt(name) in ("Wnd.OpenWindow", "Station.OpenWindow") and args and all(a.type == "string" for a in args):
                open_calls.append((txt(field(name, "table")), [lua_string(self.original(a)) for a in args], node.start_point.row + 1))
            if txt(name) in ("Wnd.OpenWindow", "Station.OpenWindow"):
                parent = node.parent
                while parent:
                    if parent.type in ("function_declaration", "function_definition"):
                        self.open_functions.add(parent.start_byte)
                        break
                    parent = parent.parent
            if method not in APIS:
                continue
            parent = node.parent
            function = "<文件顶层>"
            while parent:
                if parent.type in ("function_declaration", "function_definition"):
                    function = txt(field(parent, "name")) or "<匿名函数>"
                    self.load_functions.add(parent.start_byte)
                    break
                parent = parent.parent
            identity = f"{self.path}:{node.start_point.row + 1}:{node.start_point.column + 1}:{method}"
            self.records[node.start_byte] = {
                "id": digest(identity.encode())[:20], "kind": "template_cache" if method == "CreateItemData" else "lua_load",
                "method": method, "file": self.path, "line": node.start_point.row + 1,
                "column": node.start_point.column + 1, "function": function,
                "receiver_expression": txt(field(name, "table")),
                "arguments": [self.original(a) for a in args], "source": self.original(node),
            }
        self.open_witnesses = [(args, line) for library, args, line in open_calls if library not in shadowed]

    def global_value(self, name):
        if name in self.module_table:
            self.note_mount_read(self.module_table, name)
            return self.module_table[name]
        self.note_mount_read(self.globals, name)
        return self.globals[name].value if name in self.globals else UNKNOWN

    def note_mount_read(self, table, key):
        if (self.read_mount_conflicts and not self.mount_replay_state
                and (id(table), key) in self.read_mount_conflicts):
            self.write_shared(self.mount_replay_state, "conflicted", True)

    def unshadowed(self, name, env):
        return name not in env and name not in self.globals and name not in self.module_table

    def value(self, node, env):
        if node is None:
            return UNKNOWN
        kind = node.type
        if kind == "nil":
            return NIL
        if kind in ("true", "false"):
            return kind == "true"
        if kind == "string":
            return lua_string(self.original(node))
        if kind == "number":
            try:
                raw = txt(node)
                value = float.fromhex(raw) if raw.lower().startswith("0x") else float(raw)
            except (ValueError, OverflowError):
                return UNKNOWN
            if not math.isfinite(value):
                return UNKNOWN
            return int(value) if value.is_integer() else value
        if kind == "identifier":
            name = txt(node)
            binding = env.get(name)
            if binding is None and name == "this" and self.bound_this is not UNKNOWN:
                return self.bound_this
            if binding is not None and self.read_mount_conflicts:
                self.note_mount_read(self.branch_origins.get(binding, binding), "value")
            return binding.value if binding is not None else self.global_value(name)
        if kind == "parenthesized_expression":
            return self.value(node.named_children[0], env)
        if kind == "function_definition":
            return self.function_value(node, "<匿名函数>", env)
        if kind == "table_constructor":
            table, index = {}, 1
            complete = True
            for member in node.named_children:
                if member.type != "field":
                    continue
                key = field(member, "name")
                if key is None:
                    k, index = index, index + 1
                elif key.type == "identifier" and not any(child.type == "[" for child in member.children):
                    k = txt(key)
                else:
                    k = self.value(key, env)
                value = self.value(field(member, "value"), env)
                if type(k) not in (str, int):
                    complete = False
                else:
                    table[k] = value
            return table if complete else UNKNOWN
        if kind in ("dot_index_expression", "bracket_index_expression"):
            obj = self.value(field(node, "table"), env)
            key = txt(field(node, "field")) if kind == "dot_index_expression" else self.value(field(node, "field"), env)
            if isinstance(obj, dict):
                if isinstance(key, Alternatives):
                    for option in key.values:
                        if type(option) in (str, int):
                            self.note_mount_read(obj, option)
                    return alternatives(obj.get(option) if type(option) in (str, int) else UNKNOWN for option in key.values)
                if type(key) in (str, int):
                    self.note_mount_read(obj, key)
                    return obj.get(key)
                return UNKNOWN
            if isinstance(obj, OptionalRef):
                obj = obj.ref
            if isinstance(obj, Ref) and isinstance(key, str):
                location = (obj, key)
                self.note_mount_read(self.fields, location)
                return self.fields.get(location, UNKNOWN) if location in self.fields else self.sources.exported(obj, key)
            return UNKNOWN
        if kind == "unary_expression":
            operand = field(node, "operand")
            value = self.value(operand, env)
            return self.unary_value(txt(field(node, "operator")), value, operand is not None and operand.type == "table_constructor")
        if kind == "binary_expression":
            op = txt(field(node, "operator"))
            left = self.value(field(node, "left"), env)
            if op in ("and", "or"):
                side = op == "and"
                left_truth = truth(left)
                if left_truth is not UNKNOWN and left_truth != side:
                    return left
                right = self.value(field(node, "right"), env)
                if left_truth is not UNKNOWN:
                    return right
                if isinstance(left, OptionalRef):
                    if side:
                        if isinstance(right, Ref):
                            return OptionalRef(right)
                        if isinstance(right, OptionalRef) or right is NIL:
                            return right
                        return alternatives((NIL, right))
                    if right == left.ref:
                        return left.ref
                    if right is NIL or right == left:
                        return left
                    return alternatives((left.ref, right))
                if isinstance(left, Alternatives):
                    if isinstance(right, Alternatives):
                        return UNKNOWN
                    options = []
                    for option in left.values:
                        option_truth = truth(option)
                        if option_truth is UNKNOWN:
                            options.extend((right, option))
                        else:
                            options.append(right if option_truth == side else option)
                    return alternatives(options)
                if isinstance(right, Alternatives):
                    return UNKNOWN
                return alternatives((NIL, False, right) if side else (UNKNOWN, right))
            right = self.value(field(node, "right"), env)
            return self.binary_value(op, left, right)
        if kind == "function_call":
            name, args = self.call_parts(node)
            callee = txt(name)
            if callee == "string.format" and self.unshadowed("string", env):
                return self.format_value([self.value(arg, env) for arg in args])
            if name.type == "method_index_expression" and method_name(name) == "format":
                table = field(name, "table")
                # The string metatable supports the same format function.
                while table and table.type == "parenthesized_expression":
                    table = next((part for part in table.named_children if part.type != "comment"), None)
                if table and table.type == "string":
                    return self.format_value([self.value(table, env), *[self.value(arg, env) for arg in args]])
            return self.call(node, env)
        return UNKNOWN

    @staticmethod
    def unary_value(op, value, literal_table=False):
        if op == "not":
            state = truth(value)
            return not state if state is not UNKNOWN else UNKNOWN
        if op == "-" and type(value) in (int, float):
            return -value
        if op == "#" and isinstance(value, dict):
            # Length is deterministic for a contiguous sequence of known non-nil values.
            indices = sorted(key for key, item in value.items() if type(key) is int and key > 0 and item is not NIL)
            if (indices or literal_table) and indices == list(range(1, len(indices) + 1)) and all(
                value[key] is not UNKNOWN and not isinstance(value[key], (OptionalRef, Alternatives)) for key in indices
            ):
                return len(indices)
        return UNKNOWN

    @classmethod
    def binary_value(cls, op, left, right):
        if isinstance(left, Alternatives):
            if isinstance(right, Alternatives):
                return UNKNOWN
            return alternatives(cls.binary_value(op, option, right) for option in left.values)
        if isinstance(right, Alternatives):
            return alternatives(cls.binary_value(op, left, option) for option in right.values)
        numeric = type(left) in (int, float) and type(right) in (int, float)
        if op in COMPARISONS:
            if numeric or op in ("==", "~=") and type(left) is type(right) is str:
                return COMPARISONS[op](left, right)
            if op in ("==", "~=") and left is not UNKNOWN and right is not UNKNOWN:
                if left is NIL or right is NIL or type(left) is bool or type(right) is bool:
                    if not isinstance(left, (OptionalRef, ChildOf, StringPrefix)) and not isinstance(right, (OptionalRef, ChildOf, StringPrefix)):
                        return COMPARISONS[op](left is right, True)
            return UNKNOWN
        if op == "..":
            if type(left) in (str, int, float):
                prefix = left if isinstance(left, str) else format(left, ".14g")
                if type(right) in (str, int, float):
                    return prefix + (right if isinstance(right, str) else format(right, ".14g"))
                if isinstance(right, StringPrefix):
                    return StringPrefix(prefix + right.prefix)
                if prefix and right is UNKNOWN:
                    return StringPrefix(prefix)
            if isinstance(left, StringPrefix) and (right is UNKNOWN or isinstance(right, StringPrefix) or type(right) in (str, int, float)):
                return left
        if numeric and op in NUMERIC_OPERATORS:
            try:
                result = float(NUMERIC_OPERATORS[op](left, right))
                return int(result) if result.is_integer() else result if math.isfinite(result) else UNKNOWN
            except (OverflowError, ZeroDivisionError):
                return UNKNOWN
        return UNKNOWN

    @classmethod
    def format_value(cls, args):
        if not args or not isinstance(args[0], str):
            return UNKNOWN
        choices = [i for i, arg in enumerate(args) if isinstance(arg, Alternatives)]
        if len(choices) == 1:
            index = choices[0]
            return alternatives(cls.format_value([*args[:index], value, *args[index + 1:]])
                                for value in args[index].values)
        pieces = re.split(r"(%(?:%|s|[+\- ]?0?\d{0,2}[di]))", args[0])
        values = iter(args[1:])
        for index, piece in enumerate(pieces):
            if index % 2 == 0:
                if "%" in piece:
                    return UNKNOWN
                continue
            if piece == "%%":
                pieces[index] = "%"
                continue
            value = next(values, UNKNOWN)
            if piece == "%s" and type(value) is str:
                pieces[index] = value
            elif piece[-1] in "di" and type(value) is int and -(2**31) <= value < 2**31:
                pieces[index] = piece % value
            else:
                return UNKNOWN
        return "".join(pieces)

    @staticmethod
    def ui_format_value(args):
        """KBaseScriptTable::LuaFormatString's simple <D0> substitutions."""
        if not 2 <= len(args) <= 21 or not isinstance(args[0], str):
            return UNKNOWN
        pattern, *values = args
        if len(pattern) >= 2048 or any(char in pattern for char in ("{", "}", "\\", "\0")):
            return UNKNOWN
        if re.search(r"<(?![Dd][0-9]{1,2}>)", pattern):
            return UNKNOWN
        choices = [i for i, value in enumerate(values) if isinstance(value, Alternatives)]
        if len(choices) == 1:
            i = choices[0]
            return alternatives(Analyzer.ui_format_value([pattern, *values[:i], option, *values[i + 1:]])
                                for option in values[i].values)
        strings = []
        for value in values:
            if value is NIL:
                strings.append("")
            elif isinstance(value, str) and len(value) < 2048 and "\0" not in value:
                strings.append(value)
            elif type(value) is int and abs(value) < 10**9:
                strings.append(str(value))
            else:
                return UNKNOWN
        def substitute(match):
            i = int(match[1])
            return strings[i] if i < len(strings) else ""
        formatted = re.sub(r"<[Dd]([0-9]{1,2})>", substitute, pattern)
        # The native destination is a 2048-byte buffer.
        upper_bound = sum(1 if char.isascii() else 4 for char in formatted)
        return formatted if upper_bound < 2048 else UNKNOWN

    def assign(self, target, value, env):
        if target.type == "identifier":
            name = txt(target)
            if name in env:
                binding = env[name]
                self.note_write(self.branch_origins.get(binding, binding), "value")
                self.write_binding(binding, value)
            elif self.module:
                self.write_shared(self.module_table, name, value)
            else:
                self.write_shared(self.globals, name, Binding(value))
        elif target.type in ("dot_index_expression", "bracket_index_expression", "method_index_expression"):
            table = self.value(field(target, "table"), env)
            if isinstance(table, OptionalRef):
                table = table.ref  # A field write can complete only on the non-nil path.
            key = self.value(field(target, "field"), env) if target.type == "bracket_index_expression" else method_name(target, self.original)
            if isinstance(table, dict):
                if type(key) in (str, int):
                    if id(table) in self.shared_tables or table is self.module_table:
                        self.write_shared(table, key, value)
                    else:
                        self.note_write(table, key)
                        table[key] = value
                elif key is UNKNOWN:
                    for item in table.copy():
                        self.write_shared(table, item, UNKNOWN)
            elif isinstance(table, Ref) and isinstance(key, str):
                location = (table, key)
                if key in self.callback_names:
                    self.write_shared(self.fields, location, value)
                elif value is NIL or isinstance(value, (Ref, Template, Function, dict, str, bool, int, float)):
                    old = self.fields.get(location, value)
                    self.write_shared(self.fields, location, value if old == value else UNKNOWN)
                elif location in self.fields or self.sources.exported(table, key):
                    self.write_shared(self.fields, location, UNKNOWN)

    def write_binding(self, binding, value, conditions=frozenset()):
        if self.branch_writes is not None and self.captured_bindings and binding in self.captured_bindings[-1]:
            self.write_shared(binding, "value", (value, conditions))
        else:
            binding.value, binding.conditions = value, conditions

    def write_shared(self, table, key, value):
        if not isinstance(table, Binding):
            self.note_write(table, key)
        if self.branch_writes is not None:
            self.branch_writes.setdefault((id(table), key), (table, key, self.shared_value(table, key)))
        self.set_shared_value(table, key, value)

    def note_write(self, table, key):
        if self.invoke_writes:
            self.invoke_writes[-1][(id(table), key)] = (table, key)

    @staticmethod
    def shared_value(table, key):
        return (table.value, table.conditions) if isinstance(table, Binding) else table.get(key, ABSENT)

    @staticmethod
    def set_shared_value(table, key, value):
        if isinstance(table, Binding):
            table.value, table.conditions = value
        elif value is ABSENT:
            table.pop(key, None)
        else:
            table[key] = value

    def explore_branch(self, run, env, branch, changes=()):
        previous, self.branch_writes = self.branch_writes, {}
        previous_bindings = self.branch_bindings
        previous_origins = self.branch_origins
        previous_local_bindings = self.branch_local_bindings
        redirects = {binding: branch[name] for name, binding in env.items()
                     if name in branch and binding is not branch[name]}
        self.branch_bindings = {original: redirects.get(active, active) for original, active in previous_bindings.items()}
        self.branch_bindings.update(redirects)
        self.branch_origins = {
            **previous_origins, **{active: previous_origins.get(original, original) for original, active in redirects.items()}
        }
        self.branch_local_bindings = set(branch.values())
        try:
            for table, key, _, value in changes:
                self.write_shared(table, key, value)
            flow = run()
            changes = {location: (table, key, old, self.shared_value(table, key))
                       for location, (table, key, old) in self.branch_writes.items()}
            return flow, changes
        finally:
            for table, key, old in self.branch_writes.values():
                self.set_shared_value(table, key, old)
            self.branch_writes = previous
            self.branch_bindings = previous_bindings
            self.branch_origins = previous_origins
            self.branch_local_bindings = previous_local_bindings

    def split_mount_writes(self, branches):
        mounts = {location: old for branch in branches for location, (table, _, old, _) in branch.items()
                  if table is self.live_mounts}
        return any(len({isinstance(branch[location][3] if location in branch else old, tuple)
                        for branch in branches}) > 1 for location, old in mounts.items())

    def join_branch_writes(self, branches, *, split_mount=None):
        locations = {location: detail for branch in branches for location, detail in branch.items()}
        if split_mount is None:
            split_mount = self.split_mount_writes(branches)
        for location, (table, key, old, _) in locations.items():
            values = [branch[location][3] if location in branch else old for branch in branches]
            if table is self.live_mounts:
                # One surviving instance is enough to establish a possible event sender.
                witness = next((value for value in values if isinstance(value, tuple)), ABSENT)
                self.write_shared(table, key, witness)
                continue
            if isinstance(table, Binding):
                options = [value for value, _ in values]
                value = self.join_values(options)
                if split_mount and value is UNKNOWN and any(item is not UNKNOWN for item in options):
                    self.write_shared(self.mount_context_conflicts, location, True)
                conditions = frozenset.intersection(*(conditions for _, conditions in values))
                self.write_shared(table, key, (value, conditions))
                continue
            values = [value.value if isinstance(value, Binding) else UNKNOWN if value is ABSENT else value
                      for value in values]
            if table is self.page_selections and any(value is PAGE_SELECTION_AMBIGUOUS for value in values):
                value = PAGE_SELECTION_AMBIGUOUS
            else:
                value = self.join_values(values)
            if (split_mount and table is not self.mount_context_conflicts
                    and value is UNKNOWN and any(item is not UNKNOWN for item in values)):
                self.write_shared(self.mount_context_conflicts, location, True)
            self.write_shared(table, key, Binding(value) if table is self.globals else value)

    def invoke(self, fn: Function, args: list, *, event_this=None, call_line=None):
        token = fn.node.start_byte
        if token in self.stack or len(self.stack) >= MAX_CALL_DEPTH:
            return UNKNOWN
        self.stack.append(token)
        if token not in self.function_locals:
            self.function_locals[token] = self.local_names(fn.node)
        self.locals.append(self.function_locals[token])
        outer_page_selections = self.page_selections
        if len(self.stack) == 1:
            self.page_selections = {}
        old_name, self.function_name = self.function_name, fn.name
        env = {name: self.branch_bindings.get(binding, binding) for name, binding in fn.closure.items()}
        self.captured_bindings.append(set(env.values()) - self.branch_local_bindings)
        captured = {self.branch_origins.get(binding, binding): binding for binding in env.values()}
        external_tables = [binding.value for binding in env.values() if isinstance(binding.value, dict)]
        external_tables.extend(value for value in args if isinstance(value, dict))
        writes = {}
        self.invoke_writes.append(writes)
        name = field(fn.node, "name")
        if name is not None and name.type == "method_index_expression":
            env["self"] = Binding(args[0] if args else UNKNOWN)
            args = args[1:]
        params = field(fn.node, "parameters")
        if params:
            for param, arg in itertools.zip_longest(params.named_children, args):
                if param is not None and param.type == "identifier":
                    env[txt(param)] = Binding(arg)
        old_this = self.bound_this
        if event_this is not None:
            self.bound_this = event_this
        include_call = call_line is not None and bool(self.callback_evidence)
        if include_call:
            self.callback_evidence.append([{"file": self.path, "line": call_line}])
        try:
            falls_through, returned = self.block(field(fn.node, "body"), env)
            if len(returned) + int(falls_through) > 1:
                # Return values and external writes may describe different
                # paths. A merged caller cannot assume a matching pair.
                field_keys = {key for table, key in writes.values() if isinstance(table, dict)}
                for table, key in list(writes.values()):
                    if table is self.live_mounts and falls_through:
                        # The joined fallthrough states can witness a later event,
                        # even when the function's returned value is ambiguous.
                        continue
                    if isinstance(table, Binding):
                        if table in captured:
                            self.write_binding(captured[table], UNKNOWN)
                    else:
                        self.write_shared(table, key, Binding(UNKNOWN) if table is self.globals else UNKNOWN)
                # Branches clone captured/argument tables. A write on an early
                # return may therefore name a clone rather than the table the
                # caller will read. Invalidate its written keys on the external
                # table graph too, while leaving untouched method definitions
                # available. Whole-binding replacements remain unknown above.
                pending = external_tables + [binding.value for binding in captured.values()
                                             if isinstance(binding.value, dict)]
                visited = set()
                while pending:
                    table = pending.pop()
                    if id(table) in visited:
                        continue
                    visited.add(id(table))
                    pending.extend(value for value in table.values() if isinstance(value, dict))
                    for key in table.keys() & field_keys:
                        self.write_shared(table, key, UNKNOWN)
            return self.join_values([*returned, NIL] if falls_through else returned, keep_alternatives=True)
        finally:
            self.stack.pop()
            self.page_selections = outer_page_selections
            self.locals.pop()
            self.captured_bindings.pop()
            self.invoke_writes.pop()
            if self.invoke_writes:
                self.invoke_writes[-1].update({location: write for location, write in writes.items()
                                               if not isinstance(write[0], Binding) or write[0] in captured})
            self.function_name = old_name
            self.bound_this = old_this
            if include_call:
                self.callback_evidence.pop()

    @staticmethod
    def local_names(node):
        params = field(node, "parameters")
        names = {txt(p) for p in params.named_children if p.type == "identifier"} if params else set()
        def visit(child):
            if child.type in ("function_declaration", "function_definition"):
                if child.type == "function_declaration" and txt(child).startswith("local "):
                    names.add(txt(field(child, "name")))
                return
            if child.type == "variable_declaration":
                for member in walk(child):
                    if member.type == "variable_list":
                        names.update(txt(v) for v in member.named_children if v.type == "identifier")
            for member in child.named_children:
                visit(member)
        body = field(node, "body")
        if body:
            visit(body)
        return names

    def block(self, node, env, first=0):
        if node is None:
            return True, []
        statements = node.named_children
        returns = []
        for position in range(first, len(statements)):
            if self.cancelled():
                raise InterruptedError("扫描已取消")
            statement = statements[position]
            kind = statement.type
            if kind == "variable_declaration":
                assignment = next((c for c in statement.named_children if c.type == "assignment_statement"), None)
                if assignment:
                    choice = self.statement_assignment(assignment, env, local=True)
                    if choice and position + 1 < len(statements):
                        name, choices = choice
                        if self.path_multiplicity * len(choices.values) <= MAX_ALTERNATIVES:
                            branches = self.assignment_paths(env, name, choices)
                            falls_through, values = self.follow_paths(node, position + 1, env, branches)
                            return falls_through, [*returns, *values]
                else:
                    for c in statement.named_children:
                        if c.type == "variable_list":
                            for name in c.named_children:
                                env[txt(name)] = Binding(NIL)
            elif kind == "assignment_statement":
                self.statement_assignment(statement, env)
            elif kind == "function_declaration":
                name = field(statement, "name")
                local = name.type == "identifier" and txt(statement).startswith("local ")
                if local:
                    env[txt(name)] = Binding(NIL)
                fn = self.function_value(statement, txt(name), env)
                if local:
                    env[txt(name)].value = fn
                else:
                    self.assign(name, fn, env)
                self.functions.append(fn)
            elif kind == "function_call":
                self.value(statement, env)
            elif kind == "return_statement":
                expressions = next((n for n in statement.named_children if n.type == "expression_list"), None)
                values = [self.value(n, env) for n in expressions.named_children if n.type != "comment"] if expressions else []
                return False, [*returns, values[0] if values else NIL]
            elif kind == "if_statement":
                falls_through, values, paths = self.if_block(statement, env)
                returns.extend(values)
                if paths and position + 1 < len(statements):
                    falls_through, values = self.follow_paths(node, position + 1, env, paths)
                    return falls_through, [*returns, *values]
                if paths:
                    self.merge_paths(env, paths)
                if not falls_through:
                    return False, returns
            elif kind == "for_statement":
                falls_through, values = self.for_block(statement, env)
                returns.extend(values)
                if not falls_through:
                    return False, returns
            elif kind == "do_statement":
                falls_through, values = self.scoped_block(field(statement, "body"), env)
                returns.extend(values)
                if not falls_through:
                    return False, returns
            elif kind in ("while_statement", "repeat_statement"):
                self.invalidate_conditional_writes(statement, env)
                branch = self.clone(env)
                if kind == "repeat_statement" or truth(self.value(field(statement, "condition"), branch)) is not False:
                    falls_through, values = self.scoped_block(field(statement, "body"), branch)
                    returns.extend(values)
                    if falls_through:
                        self.merge(env, [env.copy(), branch])
                    elif kind == "repeat_statement":
                        return False, returns
        return True, returns

    def assignment_paths(self, env, name, choices):
        branches = []
        for option in choices.values:
            changes = {}
            if isinstance(choices, PageChoices):
                owner = choices.owner
                old = self.page_selections.get(owner, ABSENT)
                if old is PAGE_SELECTION_UNBOUND or old == choices.pairs:
                    pairs = tuple(pair for pair, projected in zip(choices.pairs, choices.projected) if projected == option)
                    changes[(id(self.page_selections), owner)] = (self.page_selections, owner, old, pairs)
            branches.append(BranchState({**self.clone(env), name: Binding(option)}, changes))
        return branches

    def if_block(self, statement, env):
        continuations = []
        returns = []
        uncertain = False
        pending = env
        arms = [statement, *[n for n in statement.named_children if n.type in ("elseif_statement", "else_statement")]]
        for arm in arms:
            branch = self.clone(pending) if uncertain else env
            condition = field(arm, "condition")
            feasible = truth(self.value(condition, branch)) if condition is not None else True
            guard, predicate, positive = self.guard_binding(condition)
            if feasible is UNKNOWN and guard in branch:
                known = dict(branch[guard].conditions).get(predicate)
                if known is not None:
                    feasible = known == positive
            if feasible is False:
                continue
            body = field(arm, "consequence") or field(arm, "body")
            if not uncertain and feasible is True:
                falls_through, values = self.scoped_block(body, env)
                return falls_through, values, []
            if not uncertain:
                uncertain = True
                pending = self.clone(env)
                branch = self.clone(env)
            if feasible is UNKNOWN and guard in branch:
                branch[guard].conditions |= {(predicate, positive)}
                pending[guard].conditions |= {(predicate, not positive)}
                self.narrow_guard(branch[guard], predicate, positive)
                self.narrow_guard(pending[guard], predicate, not positive)
            (falls_through, values), changes = self.explore_branch(lambda: self.scoped_block(body, branch), env, branch)
            returns.extend(values)
            if falls_through:
                continuations.append(BranchState(branch, changes))
            if feasible is True:
                break
        else:
            continuations.append(BranchState(pending, {}))
        if uncertain and continuations:
            if self.path_multiplicity * len(continuations) <= MAX_ALTERNATIVES and self.distinct_ui_paths(env, continuations):
                return True, returns, continuations
            self.merge_paths(env, continuations)
        return bool(continuations), returns, []

    def guard_binding(self, node):
        positive = True
        while node:
            if node.type == "identifier":
                return txt(node), None, positive
            if node.type == "parenthesized_expression":
                node = next((child for child in node.named_children if child.type != "comment"), None)
            elif node.type == "unary_expression" and txt(field(node, "operator")) == "not":
                positive = not positive
                node = field(node, "operand")
            else:
                break
        if node and node.type == "binary_expression":
            op = txt(field(node, "operator"))
            if op in ("==", "~="):
                left, right = field(node, "left"), field(node, "right")
                if right and right.type == "identifier":
                    left, right = right, left
                if left and left.type == "identifier" and right and right.type in ("string", "true", "false", "nil"):
                    literal = self.value(right, {})
                    return txt(left), (type(literal), literal), positive == (op == "==")
        return "", None, positive

    @staticmethod
    def narrow_guard(binding, predicate, positive):
        if predicate is not None and positive:
            # Entering `mode == "Short"` establishes the actual value, not
            # just the outcome of another identical condition later on.
            binding.value = predicate[1]
        elif predicate is None and isinstance(binding.value, OptionalRef):
            binding.value = binding.value.ref if positive else NIL
        elif isinstance(binding.value, Alternatives):
            options = []
            for option in binding.value.values:
                known = truth(option) if predicate is None else (
                    UNKNOWN if option is UNKNOWN else type(option) is predicate[0] and option == predicate[1])
                if known is UNKNOWN or known == positive:
                    options.append(option)
            binding.value = alternatives(options)

    @staticmethod
    def distinct_ui_paths(env, paths):
        if len(paths) < 2:
            return False
        seen = set()
        def differs(values):
            if (any(isinstance(value, (Ref, Template, str)) for value in values)
                    and all(value is UNKNOWN or value is NIL or value is ABSENT
                            or isinstance(value, (Ref, Template, str)) for value in values)):
                return len(set(values)) > 1
            if not all(isinstance(value, dict) for value in values):
                return False
            identity = tuple(id(value) for value in values)
            if identity in seen or len(seen) >= 512:
                return False
            seen.add(identity)
            return any(differs([value.get(key, ABSENT) for value in values])
                       for key in set().union(*(value.keys() for value in values)))
        for name in env:
            values = [path.env[name].value for path in paths if name in path.env]
            if len(values) == len(paths) and differs(values):
                return True
        locations = {key: change for path in paths for key, change in path.writes.items()}
        for key, (_, _, old, _) in locations.items():
            values = [path.writes[key][3] if key in path.writes else old for path in paths]
            values = [value.value if isinstance(value, Binding) else value for value in values]
            if differs(values):
                return True
        return False

    def merge_paths(self, env, paths):
        writes = [path.writes for path in paths]
        split_mount = self.split_mount_writes(writes)
        self.merge(env, [path.env for path in paths], split_mount=split_mount)
        self.join_branch_writes(writes, split_mount=split_mount)

    def follow_paths(self, node, first, env, paths):
        # Continue with the whole branch state so receiver and template choices
        # from different arms are never paired after the join.
        previous = self.path_multiplicity
        self.path_multiplicity *= len(paths)
        returns, continuations = [], []
        try:
            for path in paths:
                (falls_through, values), changes = self.explore_branch(
                    lambda: self.block(node, path.env, first), env, path.env, path.writes.values()
                )
                returns.extend(values)
                if falls_through:
                    continuations.append(BranchState(path.env, changes))
        finally:
            self.path_multiplicity = previous
        if continuations:
            self.merge_paths(env, continuations)
        return bool(continuations), returns

    def loop_values(self, clause, env):
        if clause.type == "for_numeric_clause":
            names = [txt(field(clause, "name"))]
            start_node, stop_node = field(clause, "start"), field(clause, "end")
            start, stop = self.value(start_node, env), self.value(stop_node, env)
            step_node = field(clause, "step")
            step = self.value(step_node, env) if step_node is not None else 1
            if not all(type(n) is int and abs(n) < 2**53 for n in (start, stop, step)) or not step:
                return names, None
            count = max(0, (stop - start) // step + 1)
            if count * self.loop_multiplicity > MAX_LOOP_VALUES:
                return names, None
            if count == 0 and any(node is not None and node.type != "number" for node in (start_node, stop_node, step_node)):
                return names, None  # Initialized counters may be changed by runtime callbacks.
            return names, [(start + index * step,) for index in range(count)]

        variables = next((c for c in clause.named_children if c.type == "variable_list"), None)
        names = [txt(c) for c in variables.named_children if c.type == "identifier"] if variables else []
        expressions = next((c for c in clause.named_children if c.type == "expression_list"), None)
        parts = expressions.named_children if expressions else []
        if len(parts) != 1 or parts[0].type != "function_call":
            for part in parts:
                self.value(part, env)
            return names, None
        name, args = self.call_parts(parts[0])
        iterator = txt(name)
        if iterator not in ("pairs", "ipairs") or not self.unshadowed(iterator, env) or len(args) != 1:
            self.value(parts[0], env)
            return names, None
        table = self.value(args[0], env)
        if not isinstance(table, dict):
            return names, None
        if iterator == "ipairs":
            entries = []
            for index in itertools.count(1):
                value = table.get(index, NIL)
                if value is NIL:
                    break
                entries.append((index, value))
                if len(entries) * self.loop_multiplicity > MAX_LOOP_VALUES:
                    return names, None
        else:
            entries = [(key, value) for key, value in table.items() if value is not NIL]
            if len(entries) * self.loop_multiplicity > MAX_LOOP_VALUES:
                return names, None
        if not entries and args[0].type != "table_constructor":
            return names, None  # An initialized table may be populated between entry points.
        return names, [(*entry, *([NIL] * max(0, len(names) - len(entry)))) for entry in entries]

    def for_block(self, statement, env):
        clause, body = field(statement, "clause"), field(statement, "body")
        if clause is None:
            return True, []
        names, rows = self.loop_values(clause, env)
        if rows == []:
            return True, []
        guaranteed_iteration = rows is not None
        ordered = clause.type == "for_numeric_clause"
        iterator_table = None
        if clause.type == "for_generic_clause":
            expressions = next((c for c in clause.named_children if c.type == "expression_list"), None)
            parts = expressions.named_children if expressions else []
            if len(parts) == 1 and parts[0].type == "function_call":
                iterator, args = self.call_parts(parts[0])
                ordered = txt(iterator) == "ipairs" and self.unshadowed("ipairs", env)
                if ordered and len(args) == 1 and args[0].type == "identifier":
                    binding = env.get(txt(args[0]))
                    iterator_table = binding.value if binding else self.global_value(txt(args[0]))
                elif ordered and (len(args) != 1 or args[0].type != "table_constructor"):
                    ordered = False
        if rows is not None and body is not None and self.loop_has_interdependent_rows(body, env, names, rows, ordered, iterator_table):
            rows = None
        sequential = rows is not None and ordered
        if not sequential:
            self.invalidate_conditional_writes(statement, env)
        if rows is None:
            rows = [(UNKNOWN,) * len(names)]
        branches = [env.copy()]
        branch = None
        returns = []
        previous, self.loop_multiplicity = self.loop_multiplicity, self.loop_multiplicity * len(rows)
        try:
            for row in rows:
                if not sequential or branch is None:
                    memo = {}
                    branch = self.clone(env, memo)
                loop_values = {name: self.clone_value(value, memo) for name, value in zip(names, row)}
                falls_through, values = self.scoped_block(body, branch, loop_values)
                if values and any(child.type in ("break_statement", "goto_statement") for child in walk(body)):
                    # A jump may precede the return in this iteration.
                    values, falls_through = [UNKNOWN], True
                returns.extend(values)
                if not falls_through and guaranteed_iteration:
                    self.merge(env, [branch])
                    return False, returns
                if not sequential and falls_through:
                    branches.append(branch)
        finally:
            self.loop_multiplicity = previous
        # Each row contributes its own bindings. Avoid asserting a final value
        # for writes when iteration order or execution of the body is unknown.
        self.merge(env, [branch] if sequential else branches)
        return True, returns

    def loop_has_interdependent_rows(self, body, env, names, rows, ordered, iterator_table=None):
        table_variables = {name for name, binding in env.items() if isinstance(binding.value, dict)}
        for i, name in enumerate(names):
            if any(i < len(row) and isinstance(row[i], dict) for row in rows):
                table_variables.add(name)

        def refers_to_table(node):
            while node and node.type in ("dot_index_expression", "bracket_index_expression"):
                node = field(node, "table")
            if not node or node.type != "identifier":
                return False
            name = txt(node)
            return name in table_variables or name not in env and isinstance(self.global_value(name), dict)

        # Ordered loops may build a separate lookup table. Mutating the
        # iterated table (including aliases or row tables) still invalidates
        # the precomputed rows.
        protected = set()
        def protect(value):
            if isinstance(value, dict) and id(value) not in protected:
                protected.add(id(value))
                for member in value.values():
                    protect(member)
        protect(iterator_table)
        for row in rows:
            for value in row:
                protect(value)
        independent = {name for name, binding in env.items()
                       if isinstance(binding.value, dict) and id(binding.value) not in protected}

        def captured_value(node, scope):
            if node is None:
                return UNKNOWN
            if node.type == "identifier":
                binding = scope.get(txt(node))
                return binding.value if binding else self.global_value(txt(node))
            if node.type in {"dot_index_expression", "method_index_expression", "bracket_index_expression"}:
                table = captured_value(field(node, "table"), scope)
                member = field(node, "field") or field(node, "method")
                key = (lua_string(self.original(member)) if member and member.type == "string"
                       else txt(member) if node.type != "bracket_index_expression" else UNKNOWN)
                return table.get(key) if isinstance(table, dict) and isinstance(key, str) else UNKNOWN
            return UNKNOWN

        def exposes_iterator(value, seen=None, *, escape=False, receiver=UNKNOWN):
            seen = set() if seen is None else seen
            if id(value) in protected:
                return True
            identity = (id(value), id(receiver), escape)
            if identity in seen:
                return False
            if len(seen) >= 512:
                return True
            seen.add(identity)
            if isinstance(value, Binding):
                return exposes_iterator(value.value, seen, escape=escape)
            if isinstance(value, Function):
                scope = dict(value.closure)
                params = field(value.node, "parameters")
                for param in params.named_children if params else []:
                    if param.type == "identifier":
                        scope[txt(param)] = Binding(UNKNOWN)
                if field(value.node, "name") and field(value.node, "name").type == "method_index_expression":
                    scope["self"] = Binding(receiver)
                # A method table can contain unrelated siblings that capture
                # the iterator. Follow only helpers actually called here.
                if any(exposes_iterator(binding, seen) for binding in scope.values()):
                    return True
                body = field(value.node, "body")
                for call in walk(body) if body else []:
                    if call.type != "function_call":
                        continue
                    name, args = self.call_parts(call)
                    called = captured_value(name, scope)
                    owner = captured_value(field(name, "table"), scope)
                    if isinstance(called, Function):
                        if exposes_iterator(called, seen, receiver=owner):
                            return True
                    elif isinstance(owner, dict) and exposes_iterator(owner, seen, escape=True):
                        return True
                    if any(exposes_iterator(captured_value(part, scope), seen, escape=True)
                           for arg in args for part in walk(arg) if part.type == "identifier"):
                        return True
                return False
            return isinstance(value, dict) and any(
                exposes_iterator(member, seen, escape=escape)
                for member in value.values() if escape or not isinstance(member, Function))

        for child in walk(body):
            if child.type in ("break_statement", "goto_statement") or child.type == "return_statement" and not ordered:
                return True
            if ordered and protected and child.type == "function_call":
                name, args = self.call_parts(child)
                # Do not execute a helper twice while inspecting its effects.
                # Passing/capturing the iterator gives it permission to change
                # future rows, so precomputed ipairs values are no longer safe.
                def exposed(node):
                    if node.type != "identifier":
                        return False
                    binding = env.get(txt(node))
                    value = binding.value if binding else self.global_value(txt(node))
                    return exposes_iterator(value, escape=True)
                if any(exposed(member) for arg in args for member in walk(arg)):
                    return True
                simple = all(member.type != "function_call" for member in walk(name))
                fn = self.value(name, env) if simple else UNKNOWN
                receiver = UNKNOWN
                if name.type == "method_index_expression" and simple:
                    receiver = self.value(field(name, "table"), env)
                    fn = receiver.get(method_name(name)) if isinstance(receiver, dict) else UNKNOWN
                    if exposes_iterator(receiver):
                        return True
                if isinstance(fn, Function) and exposes_iterator(fn, receiver=receiver):
                    return True
            if child.type == "function_call" and txt(field(child, "name")) in (
                "rawset", "setmetatable", "table.insert", "table.remove", "table.sort", "table.move"
            ):
                return True
            if child.type != "assignment_statement":
                continue
            variables = next((c for c in child.named_children if c.type == "variable_list"), None)
            expressions = next((c for c in child.named_children if c.type == "expression_list"), None)
            targets = [c for c in variables.named_children if c.type != "comment"] if variables else []
            values = [c for c in expressions.named_children if c.type != "comment"] if expressions else []
            for target, value in itertools.zip_longest(targets, values):
                if target is None:
                    break
                if target.type == "identifier":
                    name = txt(target)
                    if not ordered and name not in names and name in env and child.parent.type != "variable_declaration":
                        return True
                    if refers_to_table(value):
                        table_variables.add(name)
                        independent.discard(name)
                if target.type in ("dot_index_expression", "bracket_index_expression") and refers_to_table(field(target, "table")):
                    table = field(target, "table")
                    if not ordered or table.type != "identifier" or txt(table) not in independent:
                        return True
        return False

    def scoped_block(self, node, env, loop_values=None):
        loop_values = loop_values or {}
        names = set(loop_values)
        if node is not None and node.id not in self.block_locals:
            declared = set()
            for statement in node.named_children:
                if statement.type == "variable_declaration":
                    variables = next((child for child in walk(statement) if child.type == "variable_list"), None)
                    if variables is not None:
                        declared.update(txt(child) for child in variables.named_children if child.type == "identifier")
                elif statement.type == "function_declaration" and txt(statement).startswith("local "):
                    declared.add(txt(field(statement, "name")))
            self.block_locals[node.id] = declared
        if node is not None:
            names.update(self.block_locals[node.id])
        # Preserve binding identity so assignments made before a local shadows it
        # still reach the outer binding.
        outer = {name: env.get(name) for name in names}
        for name, value in loop_values.items():
            env[name] = Binding(value)
        try:
            return self.block(node, env)
        finally:
            for name, binding in outer.items():
                if binding is None:
                    env.pop(name, None)
                else:
                    env[name] = binding

    @classmethod
    def clone_value(cls, value, memo):
        if not isinstance(value, dict):
            return value
        if id(value) not in memo:
            result = memo[id(value)] = value.copy()
            for key, item in value.items():
                if isinstance(item, dict):
                    result[key] = cls.clone_value(item, memo)
        return memo[id(value)]

    @classmethod
    def clone(cls, env, memo=None):
        memo = {} if memo is None else memo
        return {key: Binding(cls.clone_value(binding.value, memo), binding.conditions) for key, binding in env.items()}

    @staticmethod
    def join_values(values, *, keep_alternatives=False):
        def equal(left, right, seen=None):
            if left is right:
                return True
            if type(left) is not type(right):
                return False
            if isinstance(left, dict):
                seen = seen or set()
                pair = (id(left), id(right))
                if pair in seen:
                    return True
                seen.add(pair)
                return left.keys() == right.keys() and all(equal(left[k], right[k], seen) for k in left)
            if isinstance(left, PageChoices):
                return left == right
            if isinstance(left, Alternatives):
                return len(left.values) == len(right.values) and all(equal(a, b, seen) for a, b in zip(left.values, right.values))
            return left == right
        tables = {}

        def join(items, allow_alternatives=False):
            if not items:
                return UNKNOWN
            if all(equal(value, items[0]) for value in items[1:]):
                return items[0]
            if all(isinstance(value, dict) for value in items):
                identity = tuple(id(value) for value in items)
                if identity in tables:
                    return tables[identity]
                if len(tables) >= 512:
                    return UNKNOWN
                result = tables[identity] = {}
                # A differing data field does not invalidate unchanged methods
                # or other independent fields. Do not retain field alternatives:
                # their correlation with other fields/return values is unknown.
                for key in set().union(*(value.keys() for value in items)):
                    result[key] = join([value.get(key, UNKNOWN) for value in items])
                return result
            if all(value is NIL or isinstance(value, (Ref, OptionalRef)) for value in items):
                refs = {value.ref if isinstance(value, OptionalRef) else value for value in items if value is not NIL}
                if len(refs) == 1:
                    return OptionalRef(refs.pop())
            return alternatives(items) if allow_alternatives else UNKNOWN

        return join(values, keep_alternatives)

    def merge(self, env, branches, *, split_mount=False):
        for key in set().union(*(b.keys() for b in branches)):
            values = [b[key].value if key in b else UNKNOWN for b in branches]
            value = self.join_values(values)
            conditions = frozenset.intersection(*(b[key].conditions if key in b else frozenset() for b in branches))
            if key in env:
                binding = env[key]
                if (split_mount and (value is not values[0]
                        or value is UNKNOWN and any(item is not UNKNOWN for item in values))):
                    origin = self.branch_origins.get(binding, binding)
                    self.write_shared(self.mount_context_conflicts, (id(origin), "value"), True)
                self.write_binding(binding, value, conditions)
            else:
                env[key] = Binding(value, conditions)

    def invalidate_conditional_writes(self, node, env):
        if node.id not in self.conditional_writes:
            targets = set()
            for child in walk(node):
                if child.type != "assignment_statement" or child.parent.type == "variable_declaration":
                    continue
                variables = next((c for c in child.named_children if c.type == "variable_list"), None)
                if variables:
                    targets.update(txt(target) for target in variables.named_children if target.type == "identifier")
            self.conditional_writes[node.id] = targets
        for name in self.conditional_writes[node.id] & env.keys():
            value = env[name].value
            if self.locals and name in self.locals[-1]:
                if value is NIL or isinstance(value, OptionalRef) or (node.type == "if_statement" and isinstance(value, Ref)):
                    continue
            self.write_binding(env[name], UNKNOWN)

    def statement_assignment(self, node, env, local=False):
        variables = next((c for c in node.named_children if c.type == "variable_list"), None)
        expressions = next((c for c in node.named_children if c.type == "expression_list"), None)
        values = [self.value(n, env) for n in expressions.named_children] if expressions else []
        if variables:
            for i, target in enumerate(variables.named_children):
                value = values[i] if i < len(values) else UNKNOWN
                if local and target.type == "identifier":
                    env[txt(target)] = Binding(value)
                else:
                    self.assign(target, value, env)
            if local and len(variables.named_children) == len(values) == 1 and isinstance(values[0], Alternatives):
                options = values[0].values
                if (isinstance(values[0], (NavigationNames, PageChoices))
                        or any(isinstance(option, Ref) for option in options)
                        and all(isinstance(option, Ref) or option is UNKNOWN or option is NIL
                                or type(option) is bool for option in options)):
                    return txt(variables.named_children[0]), values[0]
        return None

    def call(self, node, env):
        name, arg_nodes = self.call_parts(node)
        method = method_name(name, self.original)
        receiver = self.value(field(name, "table"), env)
        # Lua evaluates the callee (including its receiver) once, before the arguments.
        if name.type in {"dot_index_expression", "bracket_index_expression", "method_index_expression"}:
            key = self.value(field(name, "field"), env) if name.type == "bracket_index_expression" else method
            obj = receiver.ref if isinstance(receiver, OptionalRef) else receiver
            if isinstance(obj, dict) and type(key) in (str, int):
                self.note_mount_read(obj, key)
                fn = obj.get(key)
            elif isinstance(obj, Ref) and isinstance(key, str):
                self.note_mount_read(self.fields, (obj, key))
                fn = self.fields.get((obj, key))
            else:
                fn = UNKNOWN
        else:
            fn = self.value(name, env)
        args = [self.value(a, env) for a in arg_nodes]
        if isinstance(receiver, OptionalRef):
            # Lua can only complete this call on the non-nil path.
            receiver = receiver.ref
            if name.type != "method_index_expression" and args and isinstance(args[0], OptionalRef):
                args[0] = args[0].ref
        if (isinstance(receiver, Alternatives) and name.type == "method_index_expression"
                and method == "GetName" and not args):
            if isinstance(receiver, PageChoices) and all(isinstance(option, Ref) for option in receiver.projected):
                names = tuple(self.navigation_call(option, method, []) for option in receiver.projected)
                return self.page_choices(receiver.owner, receiver.pairs, names)
            names = alternatives(self.navigation_call(option, method, []) if isinstance(option, Ref) else UNKNOWN
                                 for option in receiver.values)
            if isinstance(names, Alternatives) and all(isinstance(value, str) for value in names.values):
                return NavigationNames(names.values)
            return names
        if isinstance(receiver, Ref) and (receiver in self.moved or receiver in self.renamed
                                          or self.removed_dynamic_node(receiver)):
            receiver = UNKNOWN
        if method in APIS:
            if name.type != "method_index_expression":
                if isinstance(receiver, Ref) and args and args[0] == receiver:
                    args = args[1:]
                else:
                    receiver = UNKNOWN
            return self.load_call(node, method, receiver, args, name.type != "method_index_expression" and isinstance(receiver, Ref))
        if isinstance(receiver, ChildOf):
            method_args = args if name.type == "method_index_expression" else args[1:] if args and args[0] is receiver else None
            if method == "ChangeRelation" and method_args is not None:
                self.reparented_children.add(receiver)
            if method_args == [] and receiver not in self.reparented_children:
                parent = receiver.parent
                if parent not in self.moved and parent not in self.renamed:
                    if method == "GetParent":
                        return parent
                    if method == "GetRoot" and not receiver.window:
                        return self.root(parent)
                    if method in {"GetPrev", "GetNext"} and receiver.window:
                        return self.unlocated_child(parent, window=True, index=1)
            return UNKNOWN
        if isinstance(receiver, Ref):
            if method == "SetName":
                self.invalidate_dynamic_node(receiver, unknown_name=True)
                self.renamed.add(receiver)
                return UNKNOWN
            if method == "ChangeRelation":
                self.invalidate_dynamic_node(receiver)
                for new_parent in args:
                    if isinstance(new_parent, Ref):
                        window = self.sources.node_type(receiver).startswith("Wnd")
                        self.write_shared(self.dynamic_children, ("unknown", new_parent, window), True)
                self.moved.add(receiver)
                for offset in self.created.get(receiver, []):
                    for variant in self.variants.get(offset, []):
                        if "reparenting_requires_review" not in variant["reasons"]:
                            variant["reasons"].append("reparenting_requires_review")
                return UNKNOWN
            method_args = args if name.type == "method_index_expression" else args[1:] if args and args[0] == receiver else None
            if method_args is not None:
                if method in {"Clear", "RemoveItem", "RemoveItemUntilNewLine"}:
                    self.invalidate_dynamic_children(receiver)
                if method == "Destroy":
                    self.invalidate_dynamic_node(receiver)
                if method in {"ClearEvent", "RegisterEvent"} and not self.sources.node_type(receiver).startswith("Wnd"):
                    self.write_shared(self.dynamic_children, ("item_event_changed", receiver), True)
                if method == "RegisterSubModule" and isinstance(frame := self.root(receiver), Ref):
                    self.write_shared(self.dynamic_children, ("submodule_registered", frame), True)
                if (method in {"ActivePage", "AddPage", "RemovePage"}
                        and (receiver in self.page_selections or method in {"AddPage", "RemovePage"}
                             and self.sources.node_type(receiver) == "WndPageSet")):
                    if self.page_selections.get(receiver) is not PAGE_SELECTION_AMBIGUOUS:
                        self.write_shared(self.page_selections, receiver, UNKNOWN)
                if method == "Destroy" and receiver == self.station_frame_hint:
                    self.station_frame_hint = UNKNOWN
                if (method == "RegisterEvent" and 1 <= len(method_args) <= 2
                        and self.sources.node_type(receiver) == "WndFrame"):
                    event = method_args[0] if isinstance(method_args[0], str) else UNKNOWN
                    callback = method_args[1] if len(method_args) == 2 else NIL
                    if len(method_args) == 1 or isinstance(callback, Function):
                        registration = (receiver, event, callback, node.start_point.row + 1)
                        if registration not in self.frame_registrations:
                            self.frame_registrations.append(registration)
                if method in {"Lookup", "Search", "GetParent", "GetRoot", "GetName", "GetWndOwner",
                              "GetAncestor", "GetActivePage", "GetActiveCheckBox", "GetFirstChild", "GetNext", "GetPrev"}:
                    return self.navigation_call(receiver, method, method_args)
        if isinstance(fn, Function):
            return self.invoke(fn, ([receiver] if name.type == "method_index_expression" else []) + args,
                               call_line=node.start_point.row + 1)
        callee = txt(name)
        if (callee == "module" and node.parent == self.tree.root_node and self.unshadowed(callee, env)
                and args and isinstance(args[0], str) and re.fullmatch(r"[A-Za-z_]\w*", args[0])):
            module = self.global_value(args[0])
            self.module = args[0]
            self.module_table = module if isinstance(module, dict) else {}
            self.globals[self.module] = Binding(self.module_table)
        library = txt(field(name, "table"))
        if (name.type in {"dot_index_expression", "bracket_index_expression"}
                and library in {"Station", "Wnd"} and self.unshadowed(library, env)):
            frame_hint = self.station_frame_hint
            if frame_hint in self.renamed or frame_hint in self.moved:
                frame_hint = UNKNOWN
            if library == "Station" and method == "Lookup":
                return self.window_presence(self.sources.station_lookup(args, frame_hint=frame_hint), frame_hint)
            if (library, method) in {("Station", "SearchFrame"), ("Wnd", "LookupWindow")}:
                return self.window_presence(self.sources.lookup_window(args, frame_hint=frame_hint), frame_hint)
            if method == "CloseWindow" and args:
                closing = args[0].ref if isinstance(args[0], OptionalRef) else args[0]
                if isinstance(closing, str) and frame_hint and closing.casefold() == frame_hint.runtime_path.casefold():
                    closing = frame_hint
                if isinstance(closing, Ref) and self.sources.node_type(closing) == "WndFrame":
                    self.invalidate_live_mounts(closing)
                    if closing == frame_hint:
                        self.station_frame_hint = UNKNOWN
            if method == "OpenWindow":
                return self.open_window_call(args, node.start_point.row + 1, frame_hint)
        if callee == "IsMobileStreamingEnable" and not args and self.unshadowed(callee, env):
            return False  # The default client scan uses the non-streaming profile.
        if callee == "FormatString" and self.unshadowed(callee, env):
            return self.ui_format_value(args)
        if callee == "tostring" and len(args) == 1 and self.unshadowed(callee, env):
            value = args[0]
            if isinstance(value, str) or type(value) is int and abs(value) < 10**9:
                return str(value)
            if value is NIL or type(value) is bool:
                return "nil" if value is NIL else str(value).lower()
        if (callee == "RegisterEvent" and self.unshadowed(callee, env)
                and 2 <= len(args) <= 3 and isinstance(args[0], str) and isinstance(args[1], Function)):
            registration = (args[0], args[1], node.start_point.row + 1)
            if registration not in self.global_registrations:
                self.global_registrations.append(registration)
        if callee == "ExecuteWithThis" and self.unshadowed(callee, env):
            self.execute_with_this(node, args)
        return UNKNOWN

    def window_presence(self, ref, frame_hint):
        if not isinstance(ref, Ref):
            return UNKNOWN
        # An indexed definition proves identity when a lookup succeeds, but
        # only the currently dispatched frame is known to exist at this point.
        if isinstance(frame_hint, Ref) and self.root(ref) == frame_hint:
            return ref
        return OptionalRef(ref)

    def open_window_call(self, args, line, frame_hint):
        choices = [i for i, value in enumerate(args[:3]) if isinstance(value, Alternatives)]
        if len(choices) > 1:
            return UNKNOWN  # Do not invent correlations between path and name.
        if choices:
            index = choices[0]
            return alternatives(self.open_window_call([*args[:index], option, *args[index + 1:]], line, frame_hint)
                                for option in args[index].values)
        args = list(args)
        if len(args) >= 2 and args[1] is NIL and isinstance(args[0], str):
            args[1] = args[0].rsplit("/", 1)[-1]
        witness = (args[:3], line)
        if self.sources.open_window_definition(witness[0]) and witness not in self.open_witnesses:
            self.open_witnesses.append(witness)
        return self.sources.open_window(args, frame_hint=frame_hint)

    def navigation_call(self, receiver, method, args):
        if receiver in self.moved or receiver in self.renamed or self.removed_dynamic_node(receiver):
            return UNKNOWN
        if method == "Lookup":
            if (len(args) == 1 and type(args[0]) is int and args[0] >= 0
                    and self.sources.node_type(receiver) in ITEM_HANDLE_TYPES):
                return self.unlocated_child(receiver, window=False, index=args[0])
            candidates = [index for index, value in enumerate(args) if isinstance(value, Alternatives)]
            if not candidates:
                return self.sources.lookup(receiver, args, get_parent=self.parent, find_child=self.find_dynamic_child)
            if len(candidates) == 1:
                index = candidates[0]
                return alternatives(self.sources.lookup(receiver, [*args[:index], value, *args[index + 1:]],
                                                        get_parent=self.parent, find_child=self.find_dynamic_child)
                                    for value in args[index].values)
        if method == "Search":
            return self.sources.search(receiver, args)
        if method == "GetAncestor" and len(args) == 1 and isinstance(args[0], str) and args[0]:
            return self.ancestor(receiver, args[0])
        if args:
            return UNKNOWN
        if method in {"GetFirstChild", "GetNext", "GetPrev"} and self.sources.node_type(receiver).startswith("Wnd"):
            parent = receiver if method == "GetFirstChild" else self.parent(receiver)
            if isinstance(parent, Ref):
                return self.unlocated_child(parent, window=True, index=int(method != "GetFirstChild"))
            return UNKNOWN
        if method == "GetParent":
            return self.parent(receiver)
        if method == "GetRoot":
            return self.root(receiver)
        if method == "GetName":
            return self.instance_names.get(receiver) if receiver in self.created else receiver.runtime_path.rsplit("/", 1)[-1]
        if method in {"GetActivePage", "GetActiveCheckBox"}:
            index = int(method == "GetActiveCheckBox")
            selection = self.page_selections.get(receiver, ABSENT)
            if selection is ABSENT:
                selection = tuple(self.sources.registered_pages(receiver))
                if len(selection) > 1:
                    self.write_shared(self.page_selections, receiver, PAGE_SELECTION_UNBOUND)
            if not isinstance(selection, tuple):
                # No branch established which member the earlier query saw.
                self.write_shared(self.page_selections, receiver, PAGE_SELECTION_AMBIGUOUS)
                return UNKNOWN
            return self.page_choices(receiver, selection, tuple(pair[index] for pair in selection))
        if method == "GetWndOwner" and not self.sources.node_type(receiver).startswith("Wnd"):
            visited = set()
            while isinstance(receiver, Ref) and receiver not in visited:
                if self.sources.node_type(receiver).startswith("Wnd"):
                    return receiver
                visited.add(receiver)
                receiver = self.parent(receiver)
        return UNKNOWN

    def removed_dynamic_node(self, receiver):
        visited = set()
        while isinstance(receiver, Ref) and receiver not in visited:
            if ("deleted", receiver) in self.dynamic_children:
                return True
            visited.add(receiver)
            receiver = self.parent(receiver)
        return False

    def find_dynamic_child(self, parent, name, *, window):
        if self.removed_dynamic_node(parent) or ("unknown", parent, window) in self.dynamic_children:
            return UNKNOWN
        expected = name.casefold() if window else name
        key = ("child", parent, window, expected)
        dynamic = self.dynamic_children.get(key, ABSENT)
        if dynamic is UNKNOWN:
            return UNKNOWN
        static = [] if ("cleared", parent, window) in self.dynamic_children else [
            child for child in self.sources.child_nodes(parent, window=window)
            if (child.node.casefold() if window else child.node) == expected
            and not self.removed_dynamic_node(child)
        ]
        if isinstance(dynamic, Ref) and not self.removed_dynamic_node(dynamic):
            static.append(dynamic)
        return static[0] if len(static) == 1 else UNKNOWN

    def invalidate_dynamic_node(self, receiver, *, unknown_name=False):
        self.invalidate_live_mounts(receiver)
        self.write_shared(self.dynamic_children, ("deleted", receiver), True)
        parent = self.parent(receiver)
        if isinstance(parent, Ref):
            window = self.sources.node_type(receiver).startswith("Wnd")
            if unknown_name:
                self.write_shared(self.dynamic_children, ("unknown", parent, window), True)
            for key, child in list(self.dynamic_children.items()):
                if key[0] == "child" and child == receiver:
                    self.write_shared(self.dynamic_children, key, UNKNOWN)

    def invalidate_dynamic_children(self, receiver):
        window = self.sources.node_type(receiver).startswith("Wnd")
        self.invalidate_live_mounts(receiver, child_kind=window)
        self.write_shared(self.dynamic_children, ("cleared", receiver, window), True)
        for key, child in list(self.dynamic_children.items()):
            if key[0] == "child" and key[1] == receiver and key[2] == window:
                if isinstance(child, Ref):
                    self.write_shared(self.dynamic_children, ("deleted", child), True)
                self.write_shared(self.dynamic_children, key, UNKNOWN)

    def invalidate_live_mounts(self, receiver, *, child_kind=None):
        for node in list(self.live_mounts):
            current, child, visited = node, None, set()
            while isinstance(current, Ref) and current not in visited:
                if current == receiver:
                    if child_kind is None or child is not None and self.sources.node_type(child).startswith("Wnd") == child_kind:
                        self.write_shared(self.live_mounts, node, ABSENT)
                    break
                visited.add(current)
                child, current = current, self.parent(current)

    @staticmethod
    def page_choices(owner, pairs, projected):
        result = alternatives(projected)
        if isinstance(result, Alternatives) and all(type(option) is str or isinstance(option, Ref) for option in result.values):
            return PageChoices(result.values, owner, pairs, projected)
        return result

    def unlocated_child(self, parent, *, window, index):
        # Match only the ownership of an indexed child. A script can reorder
        # items, so INI declaration order cannot establish its definition.
        children = set(self.sources.child_nodes(parent, window=window))
        if len(children) <= index:
            children.update(child for child, owner in self.parents.items()
                            if owner == parent and self.sources.node_type(child).startswith("Wnd") == window)
        return ChildOf(parent, window) if len(children - self.moved) > index else UNKNOWN

    def ancestor(self, receiver, name):
        owner_pending = not self.sources.node_type(receiver).startswith("Wnd")
        visited = {receiver}
        current = self.parent(receiver)
        while isinstance(current, Ref) and current not in visited and current not in self.renamed:
            visited.add(current)
            actual = self.navigation_call(current, "GetName", [])
            if not isinstance(actual, str):
                return UNKNOWN
            window = self.sources.node_type(current).startswith("Wnd")
            if window and not owner_pending:
                actual, expected = actual.casefold(), name.casefold()
            else:
                expected = name
            if actual == expected:
                return current
            if window:
                owner_pending = False
            current = self.parent(current)
        return UNKNOWN

    def frame_callbacks(self):
        tables = {name: binding.value for name, binding in self.globals.items() if isinstance(binding.value, dict)}
        for name, table in tables.items():
            callbacks = {key: value for key, value in table.items()
                         if key in CALLBACK_EVENTS and isinstance(value, Function)}
            if not callbacks:
                continue
            frames = [ref for ref in self.sources.frames.get(name.casefold(), []) if ref.node == name
                      and self.sources.ini(ref.ini).sections[ref.node].get("._WndType") == "WndFrame"]
            witnesses = {}
            for args, line in self.open_witnesses:
                ref = self.sources.open_window_definition(args)
                if ref and ref.runtime_path == name:
                    witnesses.setdefault(ref, line)
            if witnesses:
                frames = list(witnesses)
            elif len(frames) != 1:
                frames = []
            for frame in frames:
                ini = self.sources.ini(frame.ini)
                evidence = [{"file": frame.ini, "line": ini.lines[frame.node]}]
                if frame in witnesses:
                    evidence.append({"file": self.path, "line": witnesses[frame]})
                yield frame, callbacks, evidence

    def frame_layout(self, frame):
        if frame not in self.frame_layouts:
            self.frame_layouts[frame] = list(self.layout_nodes(frame))
        return self.frame_layouts[frame]

    def layout_nodes(self, root, *, mounted=False):
        pending = [(root, frozenset(), mounted)]
        while pending:
            sender, ancestors, ignore_delay = pending.pop()
            identity = (sender.ini, sender.node)
            if identity in ancestors:
                continue
            ini = self.sources.ini(sender.ini)
            props = ini.sections[sender.node]
            kind = props.get("._WndType", "")
            window = kind.startswith("Wnd")
            try:
                unloaded = int(props.get("UnLoad", "0"), 10) != 0
            except ValueError:
                unloaded = True
            if (unloaded and not ignore_delay) or (kind == "WndFrame" and (mounted or sender != root)):
                continue
            if mounted and (sender in self.moved or sender in self.renamed
                            or self.removed_dynamic_node(sender) or props.get("Script")):
                continue
            yield sender, ini
            descendants = ancestors | {identity}
            if window:
                # Imported windows are appended with bIgnoreDelay enabled.
                children = self.sources.child_nodes(sender, window=True)
                if not mounted or ("cleared", sender, True) not in self.dynamic_children:
                    pending.extend((child, descendants, ignore_delay or self.sources.reference_parents.get(child) == sender)
                                   for child in children)
                pending.extend((child, descendants, ignore_delay) for child in self.sources.child_nodes(sender, window=False)
                               if self.sources.node_type(child) in ITEM_HANDLE_TYPES)
            elif kind in ITEM_HANDLE_TYPES and (not mounted or ("cleared", sender, False) not in self.dynamic_children):
                pending.extend((child, descendants, ignore_delay) for child in self.sources.child_nodes(sender, window=False))

    def class_fallback_evidence(self, frame, event):
        key = (frame, event)
        if key in self.class_fallbacks:
            return self.class_fallbacks[key]
        evidence = {}
        for sender, ini in self.frame_layout(frame):
            name = ini.sections[sender.node].get("WndClassName")
            if not name or not self.sources.node_type(sender).startswith("Wnd"):
                continue
            summary = self.sources.script_classes.get(name)
            allowed = summary.fallback_evidence(event) if summary else None
            if allowed is None:
                self.class_fallbacks[key] = None
                return None
            evidence[(ini.path, ini.key_lines[(sender.node, "WndClassName")])] = None
            for item in self.sources.reference_evidence(sender, get_parent=self.parent):
                evidence[(item["file"], item["line"])] = None
            evidence.update(dict.fromkeys(allowed))
        result = [{"file": path, "line": line} for path, line in evidence]
        self.class_fallbacks[key] = result
        return result

    def node_callbacks(self, frame, callbacks, evidence):
        # FireWndEvent/FireItemEvent look up the sender's root frame script
        # table, while CallObject sets this to the actual sender.
        events = callbacks.keys() & (WINDOW_EVENTS.keys() | ITEM_EVENTS.keys())
        events.update(event for (sender, event), value in self.fields.items()
                      if isinstance(value, Function) and sender.host_ini == frame.host_ini
                      and (event in WINDOW_EVENTS or event in ITEM_EVENTS))
        if not events:
            return
        candidates = {event: [] for event in events}
        for sender, ini in self.frame_layout(frame):
            props = ini.sections[sender.node]
            kind = props.get("._WndType", "")
            window = kind.startswith("Wnd")
            if not window and not props.get("Script"):
                try:
                    flags = int(props.get("EventID", "0"), 10)
                except ValueError:
                    flags = 0
                for event in events & ITEM_EVENTS.keys():
                    if flags & ITEM_EVENTS[event]:
                        candidates[event].append((sender, ini.key_lines[(sender.node, "EventID")]))
            elif window:
                for event in events & WINDOW_EVENTS.keys():
                    if kind == WINDOW_EVENTS[event]:
                        candidates[event].append((sender, ini.lines[sender.node]))
        for event in sorted(events):
            fn = callbacks.get(event)
            senders = sorted(candidates[event], key=lambda candidate: (candidate[0].ini, candidate[1]))
            if len(senders) > MAX_EVENT_SENDERS:
                # In broad handlers favor the senders named explicitly in the
                # Lua source. Other runtime event sources stay unknown.
                body = field(fn.node, "body") if fn else None
                names = {lua_string(self.original(node)) for node in walk(body) if node.type == "string"} if body else set()
                matched = [candidate for candidate in senders
                           if candidate[0].node in names or (candidate[0], event) in self.fields]
                self.sources.warnings.append({"code": "node_callback_sender_limit", "path": self.path,
                                              "event": event, "frame": frame.runtime_path,
                                              "candidates": len(senders), "analyzed": min(len(matched), MAX_EVENT_SENDERS)})
                senders = matched[:MAX_EVENT_SENDERS]
            for sender, line in senders:
                if sender in self.moved or sender in self.renamed:
                    continue
                sender_evidence = [*evidence, {"file": sender.ini, "line": line},
                                   *self.sources.reference_evidence(sender, get_parent=self.parent)]
                yield event, fn, sender, sender_evidence

    def mounted_item_callbacks(self, frame, evidence, previous_mounts):
        mounts = [(root, witness) for root, witness in self.live_mounts.items()
                  if witness and self.root(root) == frame and not self.removed_dynamic_node(root)]
        new_mounts = [(root, witness) for root, witness in mounts if previous_mounts.get(root) != witness]
        if not new_mounts:
            return
        binding = self.globals.get(frame.runtime_path)
        table = binding.value if binding else None
        events = {event: fn for event, fn in table.items()
                  if event in ITEM_EVENTS and isinstance(fn, Function)} if isinstance(table, dict) else {}
        names = {event: {lua_string(self.original(node)) for node in walk(body) if node.type == "string"}
                 for event, fn in events.items() if (body := field(fn.node, "body")) is not None}
        # A registered submodule or a class on a mounted window can consume Item events.
        allow_fallback = (("submodule_registered", frame) not in self.dynamic_children
                          and not any(ini.sections[node.node].get("WndClassName")
                                      for root, _ in mounts if self.sources.node_type(root).startswith("Wnd")
                                      for node, ini in self.layout_nodes(root, mounted=True)))
        candidates = {event: {} for event in ITEM_EVENTS}
        for root, witness in new_mounts:
            origin = [{"file": path, "line": line} for path, line in witness]
            for sender, ini in self.layout_nodes(root, mounted=True):
                props = ini.sections[sender.node]
                if props.get("._WndType", "").startswith("Wnd") or ("item_event_changed", sender) in self.dynamic_children:
                    continue
                try:
                    flags = int(props.get("EventID", "0"), 10)
                except ValueError:
                    continue
                name = self.navigation_call(sender, "GetName", [])
                if not name:
                    continue
                for event, mask in ITEM_EVENTS.items():
                    fallback = events.get(event) if allow_fallback else None
                    own = self.fields.get((sender, event), ABSENT)
                    if (flags & mask and sender not in candidates[event]
                            and (isinstance(own, Function) or fallback and own is not UNKNOWN)):
                        sender_evidence = [*evidence, *origin, {"file": ini.path, "line": ini.key_lines[(sender.node, "EventID")]},
                                           *self.sources.reference_evidence(sender, get_parent=self.parent)]
                        explicit = isinstance(own, Function) or name in names.get(event, ())
                        candidates[event][sender] = (explicit, (event, fallback, sender, sender_evidence, root))
        for event, senders in candidates.items():
            selected = list(senders.values())
            if len(selected) > MAX_EVENT_SENDERS:
                selected = [item for item in selected if item[0]][:MAX_EVENT_SENDERS]
                warning = {"code": "node_callback_sender_limit", "path": self.path, "event": event,
                           "frame": frame.runtime_path, "candidates": len(senders), "analyzed": len(selected),
                           "sender_kind": "mounted_item"}
                if warning not in self.sources.warnings:
                    self.sources.warnings.append(warning)
            yield from (item[1] for item in selected)

    def analyze_mounted_callbacks(self, initial, entries, previous_mounts):
        if not self.live_mounts or self.live_mounts == previous_mounts:
            return
        candidates = [candidate for frame, _, evidence in entries
                      for candidate in self.mounted_item_callbacks(frame, evidence, previous_mounts)]
        if not candidates:
            return
        previous_tables = self.shared_tables
        frame_registrations = list(self.frame_registrations)
        global_registrations = list(self.global_registrations)
        restore = self.state_checkpoint([*initial, *(fn for _, fn, _ in global_registrations)])
        collected = self.variants
        self.read_mount_conflicts = set(self.mount_context_conflicts)
        try:
            for event, fallback, sender, evidence, mount in candidates:
                if self.cancelled():
                    raise InterruptedError("扫描已取消")
                self.variants = {}
                self.invoke_node_callback(event, fallback, sender, [], evidence, mount=mount)
                for offset, variants in self.variants.items():
                    existing = collected.setdefault(offset, [])
                    existing.extend(relation for relation in variants if relation not in existing)
                restore()
                self.frame_registrations[:] = frame_registrations
                self.global_registrations[:] = global_registrations
        finally:
            self.variants = collected
            self.read_mount_conflicts = set()
            self.shared_tables = previous_tables

    @staticmethod
    def calls_frame(value):
        options = value.values if isinstance(value, Alternatives) else (value,)
        return any(type(option) in (int, float) and int(option) & 2 for option in options)

    def mounted_sender_cleared(self, sender, mount):
        if not self.live_mounts.get(mount):
            return True
        visited = set()
        while sender != mount and isinstance(sender, Ref) and sender not in visited:
            visited.add(sender)
            parent = self.parent(sender)
            window = self.sources.node_type(sender).startswith("Wnd")
            if ("cleared", parent, window) in self.dynamic_children:
                return True
            sender = parent
        return sender != mount

    def invoke_node_callback(self, event, fallback, sender, args, evidence, *, frame_discoverable=True, mount=None):
        own = self.fields.get((sender, event), ABSENT)
        if own is UNKNOWN:
            return
        if isinstance(own, Function):
            root = self.root(sender)
            result = self.invoke_frame_callback(own, sender, args, evidence, frame_discoverable=frame_discoverable)
            if not self.calls_frame(result) or self.root(sender) != root or self.removed_dynamic_node(sender):
                return
            if mount is not None and self.mounted_sender_cleared(sender, mount):
                return
            evidence = [*evidence, {"file": self.path, "line": own.node.start_point.row + 1}]
        if fallback:
            root = self.root(sender)
            class_evidence = self.class_fallback_evidence(root, event) if isinstance(root, Ref) else None
            if class_evidence is not None:
                dependencies = {item["file"] for item in class_evidence
                                if item["file"].endswith(".lua") and item["file"] != self.path}
                if dependencies:
                    self.sources.lua_dependencies[self.path] = sorted(
                        dependencies.union(self.sources.lua_dependencies.get(self.path, [])), key=str.casefold)
                self.invoke_frame_callback(fallback, sender, args, [*evidence, *class_evidence],
                                           frame_discoverable=frame_discoverable)
                return True
        return False

    def invoke_frame_callback(self, fn, frame, args, evidence, *, frame_discoverable=True):
        previous = self.station_frame_hint
        self.station_frame_hint = self.root(frame) if frame_discoverable else UNKNOWN
        self.callback_evidence.append([*evidence, {"file": self.path, "line": fn.node.start_point.row + 1}])
        try:
            return self.invoke(fn, args, event_this=frame)
        finally:
            self.callback_evidence.pop()
            self.station_frame_hint = previous

    def state_checkpoint(self, functions):
        tables = {}
        bindings = {}
        sequences = {}

        def capture(value):
            if isinstance(value, Binding) and value not in bindings:
                bindings[value] = (value.value, value.conditions)
                capture(value.value)
            elif isinstance(value, dict) and id(value) not in tables:
                tables[id(value)] = (value, dict(value))
                for child in value.values():
                    capture(child)
            elif isinstance(value, Function):
                capture(value.closure)
            elif isinstance(value, list) and id(value) not in sequences:
                sequences[id(value)] = (value, list(value))
                for child in value:
                    capture(child)

        for value in (self.globals, self.module_table, self.base, self.fields, self.dynamic_children,
                      self.live_mounts, self.mount_context_conflicts, self.mount_replay_state,
                      self.parents, self.created, self.instance_names, *functions):
            capture(value)
        self.shared_tables = set(tables)
        node_sets = [(value, set(value)) for value in (self.moved, self.renamed, self.reparented_children)]

        def restore():
            for table, contents in tables.values():
                table.clear()
                table.update(contents)
            for binding, (value, conditions) in bindings.items():
                binding.value, binding.conditions = value, conditions
            for sequence, contents in sequences.values():
                sequence[:] = contents
            for values, contents in node_sets:
                values.clear()
                values.update(contents)

        return restore

    def execute_with_this(self, node, args):
        if len(args) < 2:
            return
        element = args[0].ref if isinstance(args[0], OptionalRef) else args[0]
        if not isinstance(element, Ref) or element in self.moved or element in self.renamed:
            return
        origins = [self.records[offset]["line"] for offset in self.created.get(element, [])]
        self.callback_evidence.append([{"file": self.path, "line": line}
                                       for line in [*origins, node.start_point.row + 1]])
        try:
            callback = args[1]
            if isinstance(callback, str):
                own = self.fields.get((element, callback), ABSENT)
                if isinstance(own, Function):
                    result = self.invoke(own, args[2:], event_this=element)
                    if not self.calls_frame(result):
                        return
                elif not (own is NIL or own is False
                          or (own is ABSENT and not self.sources.exported(element, callback))):
                    return
                frame = self.root(element)
                name = frame.runtime_path if isinstance(frame, Ref) and frame not in self.renamed else None
                table = self.globals.get(name)
                callback = table.value.get(callback) if table and isinstance(table.value, dict) else None
            if isinstance(callback, Function):
                self.invoke(callback, args[2:], event_this=element)
        finally:
            self.callback_evidence.pop()

    def parent(self, receiver):
        if receiver in self.moved:
            return UNKNOWN
        if receiver in self.parents:
            return self.parents[receiver]
        return self.sources.parent(receiver)

    def root(self, receiver):
        visited = set()
        while isinstance(receiver, Ref) and receiver not in visited and receiver not in self.moved:
            visited.add(receiver)
            ini = self.sources.ini(receiver.ini)
            if ini and ini.sections.get(receiver.node, {}).get("._WndType") == "WndFrame":
                return receiver
            receiver = self.parent(receiver)
        return UNKNOWN

    def load_call(self, node, method, receiver, args, explicit_self=False):
        if node.start_byte not in self.records:
            return UNKNOWN
        uncertain_page = PAGE_SELECTION_AMBIGUOUS in self.page_selections.values()
        if uncertain_page:
            receiver = UNKNOWN
        if method == "AppendSubModuleFromIni" and len(args) == 4 and isinstance(receiver, Ref):
            frame = self.root(receiver)
            if isinstance(frame, Ref):
                self.write_shared(self.dynamic_children, ("submodule_registered", frame), True)
        positions = APIS[method]
        index = 0 if method == "AppendItemFromData" else positions[1]
        source = positions[0]
        if (index < len(args) and isinstance(args[index], Alternatives)
                and not (source is not None and source < len(args) and isinstance(args[source], Alternatives))):
            values, branches = [], []
            for option in args[index].values:
                value, writes = self.explore_branch(
                    lambda: self.load_call(node, method, receiver, [*args[:index], option, *args[index + 1:]], explicit_self),
                    {}, {})
                values.append(value)
                branches.append(writes)
            self.join_branch_writes(branches)
            # Branches can identify templates independently, but their created
            # instances cannot be assigned to one subsequent receiver.
            return alternatives(values) if method == "CreateItemData" else UNKNOWN
        if method == "AppendTreeLeafFromIni" and isinstance(receiver, Ref):
            source = self.sources.ini(receiver.ini)
            is_tree_node = source and source.sections[receiver.node].get("._WndType") == "WndTreeNode"
            parent = self.parent(receiver) if is_tree_node else UNKNOWN
            container = self.sources.ini(parent.ini) if isinstance(parent, Ref) and parent not in self.moved else None
            parent_type = container.sections[parent.node].get("._WndType") if container else None
            receiver = parent if parent_type in {"WndContainer", "WndFlexContainer", "WndList", "WndTreeList"} else UNKNOWN
        arg = lambda i: args[i] if i is not None and i < len(args) else UNKNOWN
        template = arg(0) if method == "AppendItemFromData" else None
        ini_raw = template.ini if isinstance(template, Template) else arg(positions[0])
        target = template.node if isinstance(template, Template) else arg(positions[1])
        ini = self.sources.ini(ini_raw) if isinstance(ini_raw, str) else None
        renamed = arg(positions[2])
        if isinstance(renamed, Alternatives):
            renamed = UNKNOWN
        if method == "AppendItemFromData" and type(renamed) is int and abs(renamed) < 10**9:
            renamed = str(renamed)  # lua_tostring accepts numbers as instance names.
        instance_name = renamed if isinstance(renamed, str) else ""
        default_name = (
            method == "AppendItemFromIni" and (positions[2] >= len(args) or renamed is NIL)
            or method == "AppendItemFromData" and positions[2] >= len(args)
        )
        if default_name and isinstance(target, str):
            instance_name = target
        invalid_cached_name = (
            method == "AppendItemFromData" and positions[2] < len(args)
            and (renamed is NIL or renamed == "" or isinstance(
                renamed, (bool, dict, Function, Ref, OptionalRef, ChildOf, Template)))
        )
        evidence = [{"file": self.path, "line": node.start_point.row + 1}]
        if isinstance(template, Template):
            evidence.append({"file": template.file, "line": template.line})
        if isinstance(receiver, Ref):
            evidence.extend(item for item in self.sources.reference_evidence(receiver, get_parent=self.parent)
                            if item not in evidence)
            ancestor, visited = receiver, set()
            while isinstance(ancestor, Ref) and ancestor not in visited:
                visited.add(ancestor)
                origin = self.dynamic_children.get(("origin", ancestor))
                if type(origin) is int:
                    item = {"file": self.path, "line": origin}
                    if item not in evidence:
                        evidence.append(item)
                ancestor = self.parent(ancestor)
            for context in self.callback_evidence:
                evidence.extend(item for item in context if item not in evidence)
        relation = {
            "host_ini": receiver.host_ini if isinstance(receiver, Ref) else "",
            "host_node": receiver.node if isinstance(receiver, Ref) else "",
            "host_path": receiver.runtime_path if isinstance(receiver, Ref) else "",
            "receiver_ini": receiver.ini if isinstance(receiver, Ref) else "",
            "target_ini": ini.path if ini else (ini_raw if isinstance(ini_raw, str) else ""),
            "target_node": target if isinstance(target, str) else "",
            "instance_name": instance_name,
            "evidence": evidence,
        }
        if isinstance(target, StringPrefix):
            relation["target_prefix"] = target.prefix
            if ini:
                relation["target_candidates"] = sorted(name for name in ini.sections if name.startswith(target.prefix))
        reasons = []
        if not isinstance(receiver, Ref):
            reasons.append("receiver_unresolved")
        if not isinstance(ini_raw, str):
            reasons.append("template_origin_unresolved" if method == "AppendItemFromData" else "ini_expression_unresolved")
        elif ini is None:
            reasons.append("target_ini_missing_or_outside_scope")
        if not isinstance(target, str):
            reasons.append("node_expression_unresolved")
        elif ini and target not in ini.sections:
            reasons.append("target_section_missing")
        if invalid_cached_name:
            reasons.append("invalid_instance_name")
        if method == "AppendItemFromData" and isinstance(receiver, Ref) and len(args) not in (1, 2):
            reasons.append("cache_argument_count_unresolved")
        if uncertain_page:
            reasons.append("page_selection_unresolved")
        if self.mount_replay_state:
            # A joined value from a different producer arm cannot prove a load.
            reasons.append("mounted_event_context_ambiguous")
        relation["reasons"] = reasons
        created = None
        if (method != "CreateItemData" and ini and isinstance(target, str) and target in ini.sections and
                isinstance(receiver, Ref) and renamed != "" and not reasons):
            instance = renamed if isinstance(renamed, str) and renamed else target
            raw_index = positions[2] + int(explicit_self)
            dynamic_name = renamed is UNKNOWN or isinstance(renamed, StringPrefix)
            if method == "AppendItemFromData" and type(renamed) in (int, float):
                dynamic_name = True
            if len(args) > positions[2] and dynamic_name:
                instance = "{" + self.original(arg_nodes_at(node, raw_index)) + "}"
            created = Ref(ini.path, target, receiver.host_ini, receiver.runtime_path + "/" + instance)
            static_name = len(args) <= positions[2] or renamed is NIL or isinstance(renamed, str)
            if static_name and not (method == "AppendContentFromIni" and len(args) == 4):
                relation["instance_path"] = created.runtime_path
        variants = self.variants.setdefault(node.start_byte, [])
        if relation not in variants:
            variants.append(relation)
        if ini and isinstance(target, str) and target in ini.sections:
            if method == "CreateItemData":
                return Template(ini.path, target, self.path, node.start_point.row + 1)
            if created:
                self.parents[created] = receiver
                self.created.setdefault(created, []).append(node.start_byte)
                self.write_shared(self.dynamic_children, ("origin", created), node.start_point.row + 1)
                if instance_name:
                    self.instance_names[created] = instance_name
                # Only names evaluated on this exact path can be looked up.
                # Dynamic expressions can collide with every name under the parent.
                window = self.sources.node_type(created).startswith("Wnd")
                known_name = instance_name or (target if len(args) <= positions[2] or renamed is NIL else "")
                if method == "AppendContentFromIni" and len(args) == 4:
                    # This legacy overload ignores the rename argument. Do not
                    # use its historical return-path approximation as an index.
                    known_name = ""
                if known_name:
                    name = known_name.casefold() if window else known_name
                    key = ("child", receiver, window, name)
                    self.write_shared(self.dynamic_children, key,
                                      created if key not in self.dynamic_children else UNKNOWN)
                    owner_type = self.sources.node_type(receiver)
                    support_item = (not window and owner_type in ITEM_HANDLE_TYPES
                                    and method in {"AppendItemFromData", "AppendItemFromIni", "InsertItemFromIni"})
                    support_window = window and method == "AppendContentFromIni" and owner_type in CONTENT_CONTAINERS
                    if support_item or support_window:
                        witness = tuple((item["file"], item["line"]) for item in evidence)
                        self.write_shared(self.live_mounts, created, witness)
                else:
                    self.write_shared(self.dynamic_children, ("unknown", receiver, window), True)
                return created
        if method != "CreateItemData" and isinstance(receiver, Ref):
            # An unmodelled load may still succeed at runtime and introduce a
            # conflicting name, so an older index is no longer conclusive.
            window = self.sources.node_type(receiver).startswith("Wnd")
            if instance_name:
                name = instance_name.casefold() if window else instance_name
                self.write_shared(self.dynamic_children, ("child", receiver, window, name), UNKNOWN)
            else:
                self.write_shared(self.dynamic_children, ("unknown", receiver, window), True)
        return UNKNOWN

    def analyze(self):
        self.block(self.tree.root_node, self.base)
        initial = list(self.functions)
        # Invalidate captured variables written by any function before independent
        # entry-point analysis; declaration order is not runtime invocation order.
        for fn in initial:
            local_names = self.local_names(fn.node)
            body = field(fn.node, "body")
            for child in walk(body) if body else []:
                if child.type != "assignment_statement" or child.parent.type == "variable_declaration":
                    continue
                variables = next((c for c in child.named_children if c.type == "variable_list"), None)
                for target in variables.named_children if variables else []:
                    name = txt(target)
                    if target.type == "identifier" and name not in local_names:
                        binding = fn.closure.get(name) or self.globals.get(name)
                        if binding:
                            binding.value, binding.conditions = UNKNOWN, frozenset()
                        elif name in self.module_table:
                            self.module_table[name] = UNKNOWN
        # Resolve constant/finite opening paths before choosing the callback
        # table's runtime frame name. Every discovery entry is isolated.
        restore_initial = self.state_checkpoint(initial)
        registrations = (list(self.frame_registrations), list(self.global_registrations))
        for fn in initial:
            if fn.node.start_byte in self.open_functions:
                self.invoke(fn, [])
                restore_initial()
                self.frame_registrations = list(registrations[0])
                self.global_registrations = list(registrations[1])
        entries = list(self.frame_callbacks())
        if len(entries) > MAX_ALTERNATIVES:
            self.sources.warnings.append({"code": "frame_context_limit", "path": self.path,
                                          "candidates": len(entries), "analyzed": MAX_ALTERNATIVES})
            entries = entries[:MAX_ALTERNATIVES]
        # Different INIs can be opened with the same script-table name. Their
        # initialized fields and lexical frame variables must never be merged.
        groups = [[entry] for entry in entries] if len(entries) > 1 else [entries]
        for group in groups:
            restore_initial()
            self.frame_registrations = list(registrations[0])
            self.global_registrations = list(registrations[1])
            self.analyze_context(initial, group)
        for offset, record in self.records.items():
            variants = self.variants.get(offset, [])
            proven = [v for v in variants if not v["reasons"]]
            record["other_contexts"] = [v for v in variants if v["reasons"]] if proven else []
            record["relations"] = proven or variants
            record["status"] = "resolved" if proven else "unresolved"
            record["reasons"] = sorted({r for v in (proven or variants) for r in v["reasons"]}) or ([] if proven else ["unsupported_context"])
            if self.tree.root_node.has_error:
                record["status"] = "unresolved"
                record["reasons"].append("lua_parse_error")
            yield record


    def analyze_context(self, initial, entries):
        initialized = set()
        for frame, callbacks, evidence in entries:
            fn = callbacks.get("OnFrameCreate")
            if fn and fn not in initialized:
                if self.invoke_node_callback("OnFrameCreate", fn, frame, [], evidence):
                    initialized.add(fn)

        self.analyze_mounted_callbacks(initial, entries, {})
        initial_mounts = self.live_mounts.copy()
        # Every independent entry starts from the same frame initialization state.
        restore = self.state_checkpoint([*initial, *(fn for _, fn, _ in self.global_registrations)])
        handled = set(initialized)
        for frame, callbacks, evidence in entries:
            own_events = {event: None for (sender, event), value in self.fields.items()
                          if sender == frame and event not in callbacks and isinstance(value, Function)}
            for event, fn in (callbacks | own_events).items():
                if event == "OnFrameCreate" or event not in FRAME_EVENTS:
                    continue
                dispatched = self.invoke_node_callback(event, fn, frame, [], evidence,
                                                       frame_discoverable=event != "OnFrameDestroy")
                if event != "OnFrameDestroy":
                    self.analyze_mounted_callbacks(initial, entries, initial_mounts)
                restore()
                if dispatched:
                    handled.add(fn)
        entry_context = {frame: (callbacks, evidence) for frame, callbacks, evidence in entries}
        for frame, event, callback, line in list(self.frame_registrations):
            callbacks, evidence = entry_context.get(frame, ({}, []))
            registration_evidence = [*evidence, {"file": self.path, "line": line}]
            if callback is NIL:
                fn = callbacks.get("OnEvent")
                if self.invoke_node_callback("OnEvent", fn, frame, [event], registration_evidence):
                    handled.add(fn)
            else:
                self.invoke_frame_callback(callback, frame, [event], registration_evidence)
                handled.add(callback)
            self.analyze_mounted_callbacks(initial, entries, initial_mounts)
            restore()
        for event, fn, line in list(self.global_registrations):
            self.callback_evidence.append([{"file": self.path, "line": line},
                                           {"file": self.path, "line": fn.node.start_point.row + 1}])
            try:
                self.invoke(fn, [event], event_this=UNKNOWN)
            finally:
                self.callback_evidence.pop()
            self.analyze_mounted_callbacks(initial, entries, initial_mounts)
            restore()
        # Keep direct load sites from starving, then prioritize proven event
        # senders ahead of unrelated no-argument helper entry points.
        for fn in initial:
            if fn not in handled and fn.node.start_byte in self.load_functions:
                self.invoke(fn, [])
                restore()
        for frame, callbacks, evidence in entries:
            for event, fn, sender, sender_evidence in self.node_callbacks(frame, callbacks, evidence):
                self.invoke_node_callback(event, fn, sender, [], sender_evidence)
                self.analyze_mounted_callbacks(initial, entries, initial_mounts)
                restore()
        for fn in initial:
            if fn not in handled and fn.node.start_byte not in self.load_functions:
                self.invoke(fn, [])
                restore()


def arg_nodes_at(node, index):
    args = field(node, "arguments")
    return next(itertools.islice((arg for arg in args.named_children if arg.type != "comment"), index, None), None) if args else None


def summary(report):
    records = report["records"]
    indexed_ini = sum(f["path"].casefold().endswith(".ini") for f in report["files"])
    indexed_lua = sum(f["path"].casefold().endswith(".lua") for f in report["files"])
    return {
        "ini_files": len(report["analyzed_ini"]) if "analyzed_ini" in report else indexed_ini,
        "indexed_ini_files": indexed_ini,
        "lua_files": len(report["analyzed_lua"]) if "analyzed_lua" in report else indexed_lua,
        "indexed_lua_files": indexed_lua,
        "records": len(records), "resolved": sum(r["status"] == "resolved" for r in records),
        "unresolved": sum(r["status"] == "unresolved" for r in records),
        "ai_suggestions": sum(bool(r.get("ai_reviews")) for r in records),
        "warnings": len(report["warnings"]),
    }


def scan(path, progress=lambda _: None, cancelled=lambda: False):
    sources = Sources(path)
    sources.load(progress, cancelled)
    seeds = [sources.inis[path.casefold()] for path in sources.interface_lua]
    if sources.selected_ini and not seeds:
        raise ValueError(f"无法读取所选的 INI：{sources.selected_ini}")
    records = []
    reference_sections = None
    if sources.selected_ini or sources.selected_directory:
        reference_sections = {ini.path.casefold(): set(ini.sections) for ini in seeds}
        pending = [(ini, name) for ini in seeds for name in ini.sections]
        visited = set()
        while pending:
            if cancelled():
                raise InterruptedError("扫描已取消")
            current, name = pending.pop()
            identity = (current.path.casefold(), name)
            if identity in visited:
                continue
            visited.add(identity)
            cfg = current.sections[name]
            target = sources.ini(cfg.get('RefPath', '')) if cfg.get('RefPath') else None
            root = cfg.get('RefNode', '')
            if not target or root not in target.sections:
                continue
            nodes = [root]
            while nodes:
                node = nodes.pop()
                allowed = reference_sections.setdefault(target.path.casefold(), set())
                if node in allowed:
                    continue
                allowed.add(node)
                pending.append((target, node))
                nodes += target.children.get(node, [])
    for ini in sources.inis.values():
        if cancelled():
            raise InterruptedError("扫描已取消")
        if reference_sections is not None and ini.path.casefold() not in reference_sections:
            continue
        for node, cfg in ini.sections.items():
            if reference_sections is not None and node not in reference_sections[ini.path.casefold()]:
                continue
            if not cfg.get("RefPath") and not cfg.get("RefNode"):
                continue
            target = sources.ini(cfg.get("RefPath", "")) if cfg.get("RefPath") else None
            reasons = []
            if not target:
                reasons.append("target_ini_missing_or_outside_scope")
            if not cfg.get("RefNode") or (target and cfg["RefNode"] not in target.sections):
                reasons.append("target_section_missing")
            line = ini.key_lines.get((node, "RefPath"), ini.lines[node])
            relation = {"host_ini": ini.path, "host_node": node, "host_path": "/".join(ini.chain(node)),
                        "receiver_ini": ini.path, "target_ini": target.path if target else cfg.get("RefPath", ""),
                        "target_node": cfg.get("RefNode", ""), "instance_name": "", "reasons": reasons,
                        "evidence": [{"file": ini.path, "line": line}]}
            records.append({"id": digest(f"{ini.path}:{node}:RefPath".encode())[:20], "kind": "ini_reference", "method": "RefPath/RefNode",
                            "file": ini.path, "line": line, "function": "", "source": f"[{node}] RefPath={cfg.get('RefPath', '')}; RefNode={cfg.get('RefNode', '')}",
                            "arguments": [cfg.get("RefPath", ""), cfg.get("RefNode", "")], "receiver_expression": node,
                            "status": "unresolved" if reasons else "resolved", "reasons": reasons, "relations": [relation]})
    parser = Parser(Language(tree_sitter_lua.language()))
    for i, path in enumerate(sources.lua_files):
        if cancelled():
            raise InterruptedError("扫描已取消")
        if i % 20 == 0:
            progress(f"分析 Lua {i + 1}/{len(sources.lua_files)}：{Path(path).name}")
        analyzer = None
        try:
            analyzer = Analyzer(sources, path, parser, cancelled)
            if analyzer.records:
                records.extend(analyzer.analyze())
            if analyzer.tree.root_node.has_error:
                sources.warnings.append({"code": "lua_parse_error", "path": path})
        except InterruptedError:
            raise
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            sources.warnings.append({"code": "lua_analysis_failed", "path": path, "message": str(exc)})
            if analyzer:
                existing = {r["id"] for r in records}
                for offset, record in analyzer.records.items():
                    if record["id"] not in existing:
                        records.append(dict(record, relations=analyzer.variants.get(offset, []),
                                            status="unresolved", reasons=["lua_analysis_failed"]))
    report = {"schema_version": 1, "tool_version": __version__, "created_at": datetime.now(timezone.utc).isoformat(),
              "default_root": str(sources.default), "ui_root": str(sources.ui), "scope": [str(sources.default), str(sources.ui / 'Script')],
              "coverage": "bounded_static_analysis", "limits": ["运行时条件与触发次数未执行", "跨文件公共函数、动态路径、无法限定的循环及未知上下文仍可能未解析", "已确定关系表示可证明的加载关系，不表示已覆盖该调用的所有运行时上下文"],
              "files": list(sources.files.values()), "records": sorted(records, key=lambda r: (r["file"], r["line"], r["id"])),
              "warnings": sources.warnings}
    report['scan_mode'] = 'interface' if sources.selected_ini else 'subdirectory' if sources.selected_directory else 'directory'
    report['selected_ini'] = sources.relative(sources.selected_ini) if sources.selected_ini else None
    report['selected_directory'] = sources.relative(sources.selected_directory) if sources.selected_directory else None
    report['entry_ini'] = [ini.path for ini in seeds]
    report['interface_lua'] = sources.interface_lua
    report['analyzed_lua'] = sources.lua_files
    report['lua_dependencies'] = sources.lua_dependencies
    report['limits'].append('加载调用检测范围由 INI 对应脚本及字面量脚本依赖决定；验证 WndClassName 事件派发时另查启动配置与已索引的类脚本')
    report['limits'].append('默认客户端静态分析按移动串流关闭处理，IsMobileStreamingEnable() 取 false')
    report['scope'] = [str(sources.selected_ini or sources.selected_directory or sources.default),
                       *[str(sources.client / p) for p in sources.lua_files]]
    if sources.selected_ini or sources.selected_directory:
        relevant = {k for k in reference_sections}
        relevant.update(relation['target_ini'].casefold() for r in records for relation in r.get('relations', []) if relation.get('target_ini'))
        report['analyzed_ini'] = [ini.path for key, ini in sources.inis.items() if key in relevant]
        allowed = relevant | {p.casefold() for p in sources.lua_files}
        report['index_warnings'] = [w for w in report['warnings'] if w.get('path', '').replace('\\', '/').casefold() not in allowed and w.get('code') in ('duplicate_key', 'duplicate_section')]
        report['warnings'] = [w for w in report['warnings'] if w not in report['index_warnings']]
    else:
        report['analyzed_ini'] = report['entry_ini']
    identity = ['ini-entry-desktop', __version__, report['scan_mode'], str(report['selected_ini'] or report['selected_directory']),
                *[f["path"] + ":" + f["sha256"] for f in report["files"]]]
    report["scan_id"] = digest("\n".join(identity).encode())
    report["summary"] = summary(report)
    return report, sources
