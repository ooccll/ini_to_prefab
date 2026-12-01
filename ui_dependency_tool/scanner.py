"""Bounded Lua syntax analysis. Unknown values never become guessed node identities."""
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

from .source import Ref, Sources, Template, digest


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
MAX_FILE_STEPS = 240000
MAX_ENTRY_STEPS = 20000
UNKNOWN = None
NIL = object()
ABSENT = object()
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


@dataclass(frozen=True)
class OptionalRef:
    """One proven UI reference, or nil when that path does not select an item."""

    ref: Ref


@dataclass(frozen=True)
class StringPrefix:
    prefix: str


@dataclass(frozen=True)
class Alternatives:
    values: tuple


def alternatives(values):
    options = []
    for value in values:
        for item in value.values if isinstance(value, Alternatives) else (value,):
            if item is not UNKNOWN and item is not NIL and not isinstance(item, (str, int, float, Template, StringPrefix)):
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
    if value is UNKNOWN or isinstance(value, OptionalRef):
        return UNKNOWN
    return value is not NIL and value is not False


class Analyzer:
    def __init__(self, sources: Sources, path: str, parser: Parser):
        self.sources, self.path = sources, path
        self.text = sources.read(path, check_hash=True)
        self.original_source = self.text.encode("utf-8")
        self.tree = parse_lua(parser, self.original_source)
        self.records: dict[int, dict] = {}
        self.variants: dict[int, list[dict]] = {}
        self.stack: list[int] = []
        self.steps = 0
        self.step_limit = MAX_FILE_STEPS
        self.analysis_limited = False
        self.function_locals = {}
        self.conditional_writes = {}
        self.loop_multiplicity = 1
        self.function_name = "<文件顶层>"
        self.depth = 0
        self.fields: dict[tuple, object] = {}
        self.parents: dict[Ref, Ref] = {}
        self.created: dict[Ref, list[int]] = {}
        self.instance_names: dict[Ref, str] = {}
        self.moved: set[Ref] = set()
        self.renamed: set[Ref] = set()
        self.locals: list[set[str]] = []
        self.globals: dict = {}
        self.base: dict = {}
        self.module = ""
        self.module_table: dict = {}
        self.open_witnesses: list[tuple[list[str], int]] = []
        self.frame_registrations: list[tuple[Ref, object, object, int]] = []
        self.branch_writes: dict | None = None
        self.shared_tables: set[int] = set()
        self.functions: list[Function] = []
        self.bound_this = UNKNOWN
        self.callback_evidence: list[list[dict]] = []
        self.scan_calls()

    def call_parts(self, node):
        name = field(node, "name")
        args = field(node, "arguments")
        return name, [arg for arg in args.named_children if arg.type != "comment"] if args else []

    def original(self, node):
        return self.original_source[node.start_byte:node.end_byte].decode("utf-8") if node is not None else ""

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
            if txt(name) in ("Wnd.OpenWindow", "Station.OpenWindow") and args and all(a.type == "string" for a in args):
                open_calls.append((txt(field(name, "table")), [lua_string(self.original(a)) for a in args], node.start_point.row + 1))
            if method not in APIS:
                continue
            parent = node.parent
            function = "<文件顶层>"
            while parent:
                if parent.type in ("function_declaration", "function_definition"):
                    function = txt(field(parent, "name")) or "<匿名函数>"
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
            return self.module_table[name]
        return self.globals[name].value if name in self.globals else UNKNOWN

    def unshadowed(self, name, env):
        return name not in env and name not in self.globals and name not in self.module_table

    def value(self, node, env):
        if node is None:
            return UNKNOWN
        self.steps += 1
        if self.steps > self.step_limit:
            self.analysis_limited = True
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
            return binding.value if binding is not None else self.global_value(name)
        if kind == "parenthesized_expression":
            return self.value(node.named_children[0], env)
        if kind == "function_definition":
            return Function(node, "<匿名函数>", env.copy())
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
                    return alternatives(obj.get(option) if type(option) in (str, int) else UNKNOWN for option in key.values)
                return obj.get(key) if type(key) in (str, int) else UNKNOWN
            if isinstance(obj, OptionalRef):
                obj = obj.ref
            if isinstance(obj, Ref) and isinstance(key, str):
                return self.fields.get((obj, key), UNKNOWN) if (obj, key) in self.fields else self.sources.exported(obj, key)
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
                    if not isinstance(left, (OptionalRef, StringPrefix)) and not isinstance(right, (OptionalRef, StringPrefix)):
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

    def assign(self, target, value, env):
        if target.type == "identifier":
            name = txt(target)
            if name in env:
                env[name].value = value
            elif self.module:
                self.write_shared(self.module_table, name, value)
            else:
                self.write_shared(self.globals, name, Binding(value))
        elif target.type in ("dot_index_expression", "bracket_index_expression", "method_index_expression"):
            table = self.value(field(target, "table"), env)
            key = self.value(field(target, "field"), env) if target.type == "bracket_index_expression" else method_name(target, self.original)
            if isinstance(table, dict):
                if type(key) in (str, int):
                    if id(table) in self.shared_tables or table is self.module_table:
                        self.write_shared(table, key, value)
                    else:
                        table[key] = value
                elif key is UNKNOWN:
                    for item in table.copy():
                        self.write_shared(table, item, UNKNOWN)
            elif isinstance(table, Ref) and isinstance(key, str):
                location = (table, key)
                if isinstance(value, (Ref, Template, Function)):
                    old = self.fields.get(location, value)
                    self.write_shared(self.fields, location, value if old == value else UNKNOWN)
                elif location in self.fields or self.sources.exported(table, key):
                    self.write_shared(self.fields, location, UNKNOWN)

    def write_shared(self, table, key, value):
        if self.branch_writes is not None:
            self.branch_writes.setdefault((id(table), key), (table, key, table.get(key, ABSENT)))
        table[key] = value

    def explore_branch(self, node, env):
        previous, self.branch_writes = self.branch_writes, {}
        try:
            flow = self.scoped_block(node, env)
            changes = {location: (table, key, old, table[key])
                       for location, (table, key, old) in self.branch_writes.items()}
            return flow, changes
        finally:
            for table, key, old in self.branch_writes.values():
                if old is ABSENT:
                    table.pop(key, None)
                else:
                    table[key] = old
            self.branch_writes = previous

    def join_branch_writes(self, branches):
        locations = {location: detail for branch in branches for location, detail in branch.items()}
        for location, (table, key, old, _) in locations.items():
            values = [branch[location][3] if location in branch else old for branch in branches]
            values = [value.value if isinstance(value, Binding) else UNKNOWN if value is ABSENT else value
                      for value in values]
            value = self.join_values(values)
            self.write_shared(table, key, Binding(value) if table is self.globals else value)

    def invoke(self, fn: Function, args: list, *, event_this=None, call_line=None):
        token = fn.node.start_byte
        if token in self.stack or len(self.stack) >= 5 or self.steps > self.step_limit:
            return UNKNOWN
        self.stack.append(token)
        if token not in self.function_locals:
            self.function_locals[token] = self.local_names(fn.node)
        self.locals.append(self.function_locals[token])
        previous_limit = self.step_limit
        if len(self.stack) == 1:
            self.step_limit = min(self.steps + MAX_ENTRY_STEPS, MAX_FILE_STEPS)
        old_name, self.function_name = self.function_name, fn.name
        env = dict(fn.closure)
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
            return self.join_values([*returned, NIL] if falls_through else returned, keep_alternatives=True)
        finally:
            self.stack.pop()
            self.step_limit = previous_limit
            self.locals.pop()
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

    def block(self, node, env):
        if node is None:
            return True, []
        returns = []
        for statement in node.named_children:
            if self.steps > self.step_limit:
                self.analysis_limited = True
                return False, [UNKNOWN]
            kind = statement.type
            if kind == "variable_declaration":
                assignment = next((c for c in statement.named_children if c.type == "assignment_statement"), None)
                if assignment:
                    self.statement_assignment(assignment, env, local=True)
                else:
                    for c in statement.named_children:
                        if c.type == "variable_list":
                            for name in c.named_children:
                                env[txt(name)] = Binding(NIL)
            elif kind == "assignment_statement":
                self.statement_assignment(statement, env)
            elif kind == "function_declaration":
                name = field(statement, "name")
                fn = Function(statement, txt(name), env.copy())
                if name.type == "identifier" and txt(statement).startswith("local "):
                    env[txt(name)] = Binding(fn)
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
                falls_through, values = self.if_block(statement, env)
                returns.extend(values)
                if not falls_through:
                    return False, returns
            elif kind == "for_statement":
                self.for_block(statement, env)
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

    def if_block(self, statement, env):
        continuations = []
        effects = []
        returns = []
        uncertain = False
        arms = [statement, *[n for n in statement.named_children if n.type in ("elseif_statement", "else_statement")]]
        for arm in arms:
            branch = self.clone(env) if uncertain else env
            condition = field(arm, "condition")
            feasible = truth(self.value(condition, branch)) if condition is not None else True
            if feasible is False:
                continue
            body = field(arm, "consequence") or field(arm, "body")
            if not uncertain and feasible is True:
                return self.scoped_block(body, env)
            if not uncertain:
                uncertain = True
                branch = self.clone(env)
            (falls_through, values), changes = self.explore_branch(body, branch)
            returns.extend(values)
            if falls_through:
                continuations.append(branch)
                effects.append(changes)
            if feasible is True:
                break
        else:
            continuations.append(env.copy())
            effects.append({})
        if uncertain and continuations:
            self.merge(env, continuations)
            self.join_branch_writes(effects)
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
            return
        names, rows = self.loop_values(clause, env)
        if rows == []:
            return
        ordered = clause.type == "for_numeric_clause"
        if rows is not None and body is not None and self.loop_has_interdependent_rows(body, env, names, rows, ordered):
            rows = None
        sequential = rows is not None and ordered
        if not sequential:
            self.invalidate_conditional_writes(statement, env)
        if rows is None:
            rows = [(UNKNOWN,) * len(names)]
        branches = [env.copy()]
        branch = None
        previous, self.loop_multiplicity = self.loop_multiplicity, self.loop_multiplicity * len(rows)
        try:
            for row in rows:
                self.steps += 1
                if not sequential or branch is None:
                    memo = {}
                    branch = self.clone(env, memo)
                loop_values = {name: self.clone_value(value, memo) for name, value in zip(names, row)}
                self.scoped_block(body, branch, loop_values)
                if not sequential:
                    branches.append(branch)
        finally:
            self.loop_multiplicity = previous
        # Each row contributes its own bindings. Avoid asserting a final value
        # for writes when iteration order or execution of the body is unknown.
        self.merge(env, [branch] if sequential else branches)

    def loop_has_interdependent_rows(self, body, env, names, rows, ordered):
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

        for child in walk(body):
            if child.type in ("break_statement", "return_statement", "goto_statement"):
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
                if target.type in ("dot_index_expression", "bracket_index_expression") and refers_to_table(field(target, "table")):
                    return True
        return False

    def scoped_block(self, node, env, loop_values=None):
        loop_values = loop_values or {}
        names = set(loop_values)
        if node is not None:
            for statement in node.named_children:
                if statement.type == "variable_declaration":
                    variables = next((child for child in walk(statement) if child.type == "variable_list"), None)
                    if variables is not None:
                        names.update(txt(child) for child in variables.named_children if child.type == "identifier")
                elif statement.type == "function_declaration" and txt(statement).startswith("local "):
                    names.add(txt(field(statement, "name")))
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
            memo[id(value)] = {}
            memo[id(value)].update({key: cls.clone_value(item, memo) for key, item in value.items()})
        return memo[id(value)]

    @classmethod
    def clone(cls, env, memo=None):
        memo = {} if memo is None else memo
        return {key: Binding(cls.clone_value(binding.value, memo)) for key, binding in env.items()}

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
            if isinstance(left, Alternatives):
                return len(left.values) == len(right.values) and all(equal(a, b, seen) for a, b in zip(left.values, right.values))
            return left == right
        if not values:
            return UNKNOWN
        if all(equal(value, values[0]) for value in values[1:]):
            return values[0]
        if all(value is NIL or isinstance(value, (Ref, OptionalRef)) for value in values):
            refs = {value.ref if isinstance(value, OptionalRef) else value for value in values if value is not NIL}
            if len(refs) == 1:
                return OptionalRef(refs.pop())
        return alternatives(values) if keep_alternatives else UNKNOWN

    def merge(self, env, branches):
        for key in set().union(*(b.keys() for b in branches)):
            values = [b[key].value if key in b else UNKNOWN for b in branches]
            value = self.join_values(values)
            if key in env:
                env[key].value = value
            else:
                env[key] = Binding(value)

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
            env[name].value = UNKNOWN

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

    def call(self, node, env):
        name, arg_nodes = self.call_parts(node)
        args = [self.value(a, env) for a in arg_nodes]
        method = method_name(name, self.original)
        receiver = self.value(field(name, "table"), env)
        if isinstance(receiver, OptionalRef) and not any(isinstance(arg, Alternatives) for arg in args):
            # Lua can only complete this call on the non-nil path.
            receiver = receiver.ref
            if name.type != "method_index_expression" and args and isinstance(args[0], OptionalRef):
                args[0] = args[0].ref
        if isinstance(receiver, Ref) and (receiver in self.moved or receiver in self.renamed):
            receiver = UNKNOWN
        if method in APIS:
            if name.type != "method_index_expression":
                if isinstance(receiver, Ref) and args and args[0] == receiver:
                    args = args[1:]
                else:
                    receiver = UNKNOWN
            return self.load_call(node, method, receiver, args, name.type != "method_index_expression" and isinstance(receiver, Ref))
        if isinstance(receiver, Ref):
            if method == "SetName":
                self.renamed.add(receiver)
                return UNKNOWN
            if method == "ChangeRelation":
                self.moved.add(receiver)
                for offset in self.created.get(receiver, []):
                    for variant in self.variants.get(offset, []):
                        if "reparenting_requires_review" not in variant["reasons"]:
                            variant["reasons"].append("reparenting_requires_review")
                return UNKNOWN
            method_args = args if name.type == "method_index_expression" else args[1:] if args and args[0] == receiver else None
            if method_args is not None:
                if (method == "RegisterEvent" and 1 <= len(method_args) <= 2
                        and self.sources.node_type(receiver) == "WndFrame"):
                    event = method_args[0] if isinstance(method_args[0], str) else UNKNOWN
                    callback = method_args[1] if len(method_args) == 2 else NIL
                    if len(method_args) == 1 or isinstance(callback, Function):
                        registration = (receiver, event, callback, node.start_point.row + 1)
                        if registration not in self.frame_registrations:
                            self.frame_registrations.append(registration)
                if method == "Lookup":
                    return self.sources.lookup(receiver, method_args, get_parent=self.parent)
                if method == "Search":
                    return self.sources.search(receiver, method_args)
                if method == "GetParent" and not method_args:
                    return self.parent(receiver)
                if method == "GetRoot" and not method_args:
                    return self.root(receiver)
                if method == "GetName" and not method_args:
                    return self.instance_names.get(receiver) if receiver in self.created else receiver.runtime_path.rsplit("/", 1)[-1]
        fn = self.value(name, env)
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
            if library == "Station" and method == "Lookup":
                return self.sources.station_lookup(args)
            if (library, method) in {("Station", "SearchFrame"), ("Wnd", "LookupWindow")}:
                return self.sources.lookup_window(args)
            if method == "OpenWindow":
                if len(args) >= 2 and args[1] is NIL and isinstance(args[0], str):
                    args[1] = args[0].rsplit("/", 1)[-1]
                witness = (args[:3], node.start_point.row + 1)
                if self.sources.open_window_definition(witness[0]) and witness not in self.open_witnesses:
                    self.open_witnesses.append(witness)
                return self.sources.open_window(args)
        if callee == "IsMobileStreamingEnable" and not args and self.unshadowed(callee, env):
            return False  # The default client scan uses the non-streaming profile.
        if callee == "ExecuteWithThis" and self.unshadowed(callee, env):
            self.execute_with_this(node, args)
        return UNKNOWN

    def frame_callbacks(self):
        tables = {name: binding.value for name, binding in self.globals.items() if isinstance(binding.value, dict)}
        for name, table in tables.items():
            callbacks = {key: value for key, value in table.items()
                         if (key in FRAME_EVENTS or key == "OnEvent") and isinstance(value, Function)}
            if not callbacks:
                continue
            frames = [ref for ref in self.sources.frames.get(name.casefold(), []) if ref.node == name
                      and self.sources.ini(ref.ini).sections[ref.node].get("._WndType") == "WndFrame"]
            witnesses = {}
            for args, line in self.open_witnesses:
                ref = self.sources.open_window_definition(args)
                if ref and ref.runtime_path == name:
                    witnesses.setdefault(ref, line)
            if len(frames) != 1 or (witnesses and any(frame not in frames for frame in witnesses)):
                frames = list(witnesses) if len(witnesses) == 1 else []
            for frame in frames:
                ini = self.sources.ini(frame.ini)
                evidence = [{"file": frame.ini, "line": ini.lines[frame.node]}]
                if frame in witnesses:
                    evidence.append({"file": self.path, "line": witnesses[frame]})
                yield frame, callbacks, evidence

    def invoke_frame_callback(self, fn, frame, args, evidence):
        self.callback_evidence.append([*evidence, {"file": self.path, "line": fn.node.start_point.row + 1}])
        try:
            self.invoke(fn, args, event_this=frame)
        finally:
            self.callback_evidence.pop()

    def state_checkpoint(self, functions):
        tables = {}
        bindings = {}

        def capture(value):
            if isinstance(value, Binding) and value not in bindings:
                bindings[value] = value.value
                capture(value.value)
            elif isinstance(value, dict) and id(value) not in tables:
                tables[id(value)] = (value, dict(value))
                for child in value.values():
                    capture(child)
            elif isinstance(value, Function):
                capture(value.closure)

        for value in (self.globals, self.module_table, self.base, self.fields, *functions):
            capture(value)
        self.shared_tables = set(tables)

        def restore():
            for table, contents in tables.values():
                table.clear()
                table.update(contents)
            for binding, value in bindings.items():
                binding.value = value

        return restore

    def execute_with_this(self, node, args):
        if len(args) < 2 or not isinstance(args[1], Function):
            return
        element = args[0].ref if isinstance(args[0], OptionalRef) else args[0]
        if not isinstance(element, Ref) or element in self.moved or element in self.renamed:
            return
        origins = [self.records[offset]["line"] for offset in self.created.get(element, [])]
        self.callback_evidence.append([{"file": self.path, "line": line}
                                       for line in [*origins, node.start_point.row + 1]])
        try:
            self.invoke(args[1], args[2:], event_this=element)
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
        positions = APIS[method]
        index = 0 if method == "AppendItemFromData" else positions[1]
        source = positions[0]
        if (index < len(args) and isinstance(args[index], Alternatives)
                and not (source is not None and source < len(args) and isinstance(args[source], Alternatives))):
            values = [self.load_call(node, method, receiver, [*args[:index], option, *args[index + 1:]], explicit_self)
                      for option in args[index].values]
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
        instance_name = renamed if isinstance(renamed, str) else ""
        if method == "AppendItemFromIni" and isinstance(target, str) and (positions[2] >= len(args) or renamed is NIL):
            instance_name = target
        evidence = [{"file": self.path, "line": node.start_point.row + 1}]
        if isinstance(template, Template):
            evidence.append({"file": template.file, "line": template.line})
        if isinstance(receiver, Ref):
            evidence.extend(item for item in self.sources.reference_evidence(receiver, get_parent=self.parent)
                            if item not in evidence)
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
        relation["reasons"] = reasons
        variants = self.variants.setdefault(node.start_byte, [])
        if relation not in variants:
            variants.append(relation)
        if ini and isinstance(target, str) and target in ini.sections:
            if method == "CreateItemData":
                return Template(ini.path, target, self.path, node.start_point.row + 1)
            if isinstance(receiver, Ref) and renamed != "":
                # A dynamic instance name is retained as an expression, never a template rename.
                instance = renamed if isinstance(renamed, str) and renamed else target
                raw_index = positions[2] + int(explicit_self) if positions[2] is not None else None
                if positions[2] is not None and len(args) > positions[2] and (renamed is UNKNOWN or isinstance(renamed, StringPrefix)):
                    instance = "{" + self.original(arg_nodes_at(node, raw_index)) + "}"
                created = Ref(ini.path, target, receiver.host_ini, receiver.runtime_path + "/" + instance)
                self.parents[created] = receiver
                self.created.setdefault(created, []).append(node.start_byte)
                if instance_name:
                    self.instance_names[created] = instance_name
                return created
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
                            binding.value = UNKNOWN
                        elif name in self.module_table:
                            self.module_table[name] = UNKNOWN
        entries = list(self.frame_callbacks())
        initialized = set()
        for frame, callbacks, evidence in entries:
            fn = callbacks.get("OnFrameCreate")
            if fn and fn not in initialized:
                self.invoke_frame_callback(fn, frame, [], evidence)
                initialized.add(fn)

        # Every independent entry starts from the same frame initialization state.
        restore = self.state_checkpoint(initial)
        handled = set(initialized)
        for frame, callbacks, evidence in entries:
            for event, fn in callbacks.items():
                if event in {"OnFrameCreate", "OnEvent"}:
                    continue
                self.invoke_frame_callback(fn, frame, [], evidence)
                restore()
                handled.add(fn)
        entry_context = {frame: (callbacks, evidence) for frame, callbacks, evidence in entries}
        for frame, event, callback, line in list(self.frame_registrations):
            callbacks, evidence = entry_context.get(frame, ({}, []))
            fn = callbacks.get("OnEvent") if callback is NIL else callback
            if fn:
                self.invoke_frame_callback(fn, frame, [event],
                                           [*evidence, {"file": self.path, "line": line}])
                restore()
                handled.add(fn)
        for fn in initial:
            if fn not in handled:
                self.invoke(fn, [])
                restore()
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
            if self.analysis_limited:
                record["analysis_limit_reached"] = True
            yield record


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
            analyzer = Analyzer(sources, path, parser)
            if analyzer.records:
                records.extend(analyzer.analyze())
            if analyzer.tree.root_node.has_error:
                sources.warnings.append({"code": "lua_parse_error", "path": path})
            if analyzer.analysis_limited:
                sources.warnings.append({"code": "analysis_limit_reached", "path": path})
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            sources.warnings.append({"code": "lua_analysis_failed", "path": path, "message": str(exc)})
            if analyzer:
                existing = {r["id"] for r in records}
                for offset, record in analyzer.records.items():
                    if record["id"] not in existing:
                        records.append(dict(record, relations=analyzer.variants.get(offset, []),
                                            status="unresolved", reasons=["lua_analysis_failed"]))
    report = {"schema_version": 1, "tool_version": "1.2.0", "created_at": datetime.now(timezone.utc).isoformat(),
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
    report['limits'].append('Lua 检测范围由 INI 对应脚本及字面量脚本依赖决定；其他公共模块由 AI 按需读取')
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
    identity = ['ini-entry-desktop', report['scan_mode'], str(report['selected_ini'] or report['selected_directory']),
                *[f["path"] + ":" + f["sha256"] for f in report["files"]]]
    report["scan_id"] = digest("\n".join(identity).encode())
    report["summary"] = summary(report)
    return report, sources
