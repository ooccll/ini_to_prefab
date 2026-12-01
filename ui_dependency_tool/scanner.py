"""Bounded Lua syntax analysis. Unknown values never become guessed node identities."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import itertools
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
UNKNOWN = None
NIL = object()


def walk(node):
    yield node
    for child in node.named_children:
        yield from walk(child)


def txt(node):
    return node.text.decode("utf-8") if node is not None else ""


def field(node, name):
    return node.child_by_field_name(name) if node is not None else None


def method_name(node):
    member = field(node, "method") or field(node, "field")
    return lua_string(txt(member)) if member is not None and member.type == "string" else txt(member)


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


@dataclass(eq=False)
class Function:
    node: object
    name: str
    closure: dict


@dataclass
class Binding:
    value: object


@dataclass(frozen=True)
class OptionalRef:
    """One proven UI reference, or nil when that path does not select an item."""

    ref: Ref


@dataclass(frozen=True)
class StringPrefix:
    prefix: str


def truth(value):
    if value is UNKNOWN or isinstance(value, (OptionalRef, StringPrefix)):
        return UNKNOWN
    return value is not NIL and value is not False


class Analyzer:
    def __init__(self, sources: Sources, path: str, parser: Parser):
        self.sources, self.path = sources, path
        self.text = sources.read(path, check_hash=True)
        self.tree = parser.parse(self.text.encode("utf-8"))
        self.records: dict[int, dict] = {}
        self.variants: dict[int, list[dict]] = {}
        self.stack: list[int] = []
        self.steps = 0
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
        self.functions: list[Function] = []
        self.bound_this = UNKNOWN
        self.callback_evidence: list[list[dict]] = []
        self.scan_calls()

    def call_parts(self, node):
        name = field(node, "name")
        args = field(node, "arguments")
        return name, list(args.named_children) if args else []

    def scan_calls(self):
        for node in walk(self.tree.root_node):
            if node.type != "function_call":
                continue
            name, args = self.call_parts(node)
            method = method_name(name)
            if txt(name) == "module" and args and args[0].type == "string":
                self.module = lua_string(txt(args[0])) or ""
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
                "arguments": [txt(a) for a in args], "source": txt(node),
            }

    def value(self, node, env):
        if node is None:
            return UNKNOWN
        self.steps += 1
        if self.steps > 80000:
            return UNKNOWN
        kind = node.type
        if kind == "nil":
            return NIL
        if kind in ("true", "false"):
            return kind == "true"
        if kind == "string":
            return lua_string(txt(node))
        if kind == "number":
            try:
                value = float(txt(node))
                return int(value) if value.is_integer() else value
            except ValueError:
                return UNKNOWN
        if kind == "identifier":
            name = txt(node)
            binding = env.get(name)
            if binding is None and name == "this" and self.bound_this is not UNKNOWN:
                return self.bound_this
            binding = binding or self.globals.get(name)
            return binding.value if isinstance(binding, Binding) else UNKNOWN
        if kind == "parenthesized_expression":
            return self.value(node.named_children[0], env)
        if kind == "function_definition":
            return Function(node, "<匿名函数>", env.copy())
        if kind == "table_constructor":
            table, index = {}, 1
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
                if type(k) in (str, int):
                    table[k] = self.value(field(member, "value"), env)
            return table
        if kind in ("dot_index_expression", "bracket_index_expression"):
            obj = self.value(field(node, "table"), env)
            key = txt(field(node, "field")) if kind == "dot_index_expression" else self.value(field(node, "field"), env)
            if isinstance(obj, dict):
                return obj.get(key) if type(key) in (str, int) else UNKNOWN
            if isinstance(obj, Ref) and isinstance(key, str):
                return self.fields.get((obj, key)) or self.sources.exported(obj, key)
            return UNKNOWN
        if kind == "binary_expression":
            op = txt(field(node, "operator"))
            left = self.value(field(node, "left"), env)
            if op in ("and", "or"):
                left_truth = truth(left)
                if left_truth is not UNKNOWN and left_truth != (op == "and"):
                    return left
                right = self.value(field(node, "right"), env)
                return right if left_truth is not UNKNOWN else UNKNOWN
            right = self.value(field(node, "right"), env)
            if op in ("==", "~=") and type(left) in (str, bool) and type(right) is type(left):
                return (left == right) if op == "==" else (left != right)
            if op == "..":
                if type(left) in (str, int, float):
                    prefix = str(left)
                    if type(right) in (str, int, float):
                        return prefix + str(right)
                    if isinstance(right, StringPrefix):
                        return StringPrefix(prefix + right.prefix)
                    if prefix and right is UNKNOWN:
                        return StringPrefix(prefix)
                if isinstance(left, StringPrefix) and (right is UNKNOWN or isinstance(right, StringPrefix) or type(right) in (str, int, float)):
                    return left
            if type(left) in (int, float) and type(right) in (int, float) and op in ("+", "-", "*"):
                return {"+": lambda: left + right, "-": lambda: left - right, "*": lambda: left * right}[op]()
            return UNKNOWN
        if kind == "function_call":
            return self.call(node, env)
        return UNKNOWN

    def assign(self, target, value, env):
        if target.type == "identifier":
            name = txt(target)
            if self.locals and name not in self.locals[-1]:
                value = UNKNOWN  # A captured/global write is not an initialization proof.
            if name in env:
                env[name].value = value
            else:
                binding = Binding(value)
                env[name] = binding
                self.globals[name] = binding
        elif target.type == "dot_index_expression":
            table, key = self.value(field(target, "table"), env), txt(field(target, "field"))
            if isinstance(table, dict):
                table[key] = value
            elif isinstance(table, Ref):
                # Conflicting cache writes remain unknown. Do not infer arbitrary UI fields.
                if isinstance(value, Template):
                    old = self.fields.get((table, key), value)
                    self.fields[(table, key)] = value if old == value else UNKNOWN
                elif (table, key) in self.fields:
                    self.fields[(table, key)] = UNKNOWN

    def invoke(self, fn: Function, args: list, *, event_this=None, call_line=None):
        token = fn.node.start_byte
        if token in self.stack or len(self.stack) >= 5 or self.steps > 80000:
            return UNKNOWN
        self.stack.append(token)
        self.locals.append(self.local_names(fn.node))
        old_name, self.function_name = self.function_name, fn.name
        env = dict(fn.closure)
        params = field(fn.node, "parameters")
        if params:
            for param, arg in itertools.zip_longest(params.named_children, args):
                if param is not None and param.type == "identifier":
                    env[txt(param)] = Binding(arg)
        old_this = self.bound_this
        if event_this is not None:
            self.bound_this = event_this
        elif old_this is UNKNOWN and fn.name == "OnFrameCreate" and self.module:
            self.bound_this = self.sources.frame(self.module)
        include_call = call_line is not None and bool(self.callback_evidence)
        if include_call:
            self.callback_evidence.append([{"file": self.path, "line": call_line}])
        try:
            returned = self.block(field(fn.node, "body"), env)
            return returned[0] if returned else UNKNOWN
        finally:
            self.stack.pop()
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
            return []
        for statement in node.named_children:
            if self.steps > 80000:
                return []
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
                return [self.value(n, env) for n in expressions.named_children] if expressions else []
            elif kind == "if_statement":
                # Run each feasible arm. A known item name can select one event branch.
                self.invalidate_conditional_writes(statement, env)
                branches = []
                for arm in [statement, *[n for n in statement.named_children if n.type in ("elseif_statement", "else_statement")]]:
                    branch = self.clone(env)
                    condition = field(arm, "condition")
                    feasible = truth(self.value(condition, branch)) if condition is not None else True
                    if feasible is not False:
                        self.scoped_block(field(arm, "consequence") or field(arm, "body"), branch)
                        branches.append(branch)
                    if feasible is True:
                        break
                else:
                    branches.append(env.copy())
                self.merge(env, branches)
            elif kind in ("for_statement", "while_statement", "repeat_statement", "do_statement"):
                self.invalidate_conditional_writes(statement, env)
                branch = self.clone(env)
                clause = field(statement, "clause")
                loop_names = []
                if clause and clause.type == "for_numeric_clause":
                    name = field(clause, "name")
                    if name is not None:
                        loop_names.append(txt(name))
                elif clause and clause.type == "for_generic_clause":
                    names = next((c for c in clause.named_children if c.type == "variable_list"), None)
                    if names is not None:
                        loop_names.extend(txt(c) for c in names.named_children if c.type == "identifier")
                self.value(field(statement, "condition"), branch)
                self.scoped_block(field(statement, "body"), branch, loop_names)
                self.merge(env, [branch] if kind == "do_statement" else [env.copy(), branch])
            elif kind != "comment":
                # Calls inside unsupported statements still appear in the initial inventory.
                pass
        return []

    def scoped_block(self, node, env, loop_names=()):
        names = set(loop_names)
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
        for name in loop_names:
            env[name] = Binding(UNKNOWN)
        try:
            self.block(node, env)
        finally:
            for name, binding in outer.items():
                if binding is None:
                    env.pop(name, None)
                else:
                    env[name] = binding

    @staticmethod
    def clone(env):
        memo = {}
        def copy(value):
            if not isinstance(value, dict):
                return value
            if id(value) not in memo:
                memo[id(value)] = {}
                memo[id(value)].update({k: copy(v) for k, v in value.items()})
            return memo[id(value)]
        return {k: Binding(copy(v.value)) for k, v in env.items()}

    @staticmethod
    def merge(env, branches):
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
            return left == right
        # Reject disagreements rather than selecting whichever branch was visited last.
        for key in set().union(*(b.keys() for b in branches)):
            values = [b[key].value if key in b else UNKNOWN for b in branches]
            value = values[0] if all(equal(v, values[0]) for v in values[1:]) else UNKNOWN
            if value is UNKNOWN and all(v is NIL or isinstance(v, (Ref, OptionalRef)) for v in values):
                refs = {v.ref if isinstance(v, OptionalRef) else v for v in values if v is not NIL}
                if len(refs) == 1:
                    value = OptionalRef(refs.pop())
            if key in env:
                env[key].value = value
            else:
                env[key] = Binding(value)

    def invalidate_conditional_writes(self, node, env):
        for child in walk(node):
            if child.type != "assignment_statement" or child.parent.type == "variable_declaration":
                continue
            variables = next((c for c in child.named_children if c.type == "variable_list"), None)
            if variables:
                for target in variables.named_children:
                    name = txt(target)
                    if target.type != "identifier" or name not in env:
                        continue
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
        method = method_name(name)
        receiver = self.value(field(name, "table"), env)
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
            if method == "Lookup":
                return self.sources.lookup(receiver, args)
            if method == "GetParent":
                return self.parent(receiver)
            if method == "GetRoot":
                return self.root(receiver)
            if method == "GetName":
                return self.instance_names.get(receiver) if receiver in self.created else receiver.node
        fn = self.value(name, env)
        if isinstance(fn, Function):
            return self.invoke(fn, ([receiver] if name.type == "method_index_expression" else []) + args,
                               call_line=node.start_point.row + 1)
        callee = txt(name)
        if callee == "Station.Lookup" and "Station" not in env and "Station" not in self.globals:
            return self.sources.station_lookup(args)
        if callee == "IsMobileStreamingEnable" and not args and callee not in env and callee not in self.globals:
            return False  # The default client scan uses the non-streaming profile.
        if callee == "ExecuteWithThis" and callee not in env and callee not in self.globals:
            self.execute_with_this(node, args)
        return UNKNOWN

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
        ini = self.sources.ini(receiver.ini)
        parent = ini.sections.get(receiver.node, {}).get("._Parent", "") if ini else ""
        if ini and parent in ini.sections and receiver.runtime_path.endswith("/" + receiver.node):
            return Ref(receiver.ini, parent, receiver.host_ini, receiver.runtime_path.rsplit("/", 1)[0])
        return UNKNOWN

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
        if method == "AppendTreeLeafFromIni" and isinstance(receiver, Ref):
            source = self.sources.ini(receiver.ini)
            is_tree_node = source and source.sections[receiver.node].get("._WndType") == "WndTreeNode"
            parent = self.parent(receiver) if is_tree_node else UNKNOWN
            container = self.sources.ini(parent.ini) if isinstance(parent, Ref) and parent not in self.moved else None
            parent_type = container.sections[parent.node].get("._WndType") if container else None
            receiver = parent if parent_type in {"WndContainer", "WndFlexContainer", "WndList", "WndTreeList"} else UNKNOWN
        positions = APIS[method]
        arg = lambda i: args[i] if i is not None and i < len(args) else UNKNOWN
        template = arg(0) if method == "AppendItemFromData" else None
        ini_raw = template.ini if isinstance(template, Template) else arg(positions[0])
        target = template.node if isinstance(template, Template) else arg(positions[1])
        ini = self.sources.ini(ini_raw) if isinstance(ini_raw, str) else None
        renamed = arg(positions[2])
        instance_name = renamed if isinstance(renamed, str) else ""
        if method == "AppendItemFromIni" and isinstance(target, str) and (positions[2] >= len(args) or renamed is NIL):
            instance_name = target
        evidence = [{"file": self.path, "line": node.start_point.row + 1}]
        if isinstance(template, Template):
            evidence.append({"file": template.file, "line": template.line})
        if isinstance(receiver, Ref):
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
                    instance = "{" + txt(arg_nodes_at(node, raw_index)) + "}"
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
        # Initialize proven template caches before analyzing consumers.
        initial.sort(key=lambda f: f.name != "OnFrameCreate")
        for fn in initial:
            self.invoke(fn, [])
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
            if self.steps > 80000:
                record["analysis_limit_reached"] = True
            yield record


def arg_nodes_at(node, index):
    args = field(node, "arguments")
    return args.named_children[index] if args and index < len(args.named_children) else None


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
            if analyzer.steps > 80000:
                sources.warnings.append({"code": "analysis_limit_reached", "path": path})
        except (OSError, UnicodeError, ValueError, RecursionError) as exc:
            sources.warnings.append({"code": "lua_analysis_failed", "path": path, "message": str(exc)})
            if analyzer:
                existing = {r["id"] for r in records}
                for offset, record in analyzer.records.items():
                    if record["id"] not in existing:
                        records.append(dict(record, relations=analyzer.variants.get(offset, []),
                                            status="unresolved", reasons=["lua_analysis_failed"]))
    report = {"schema_version": 1, "tool_version": "1.1.1", "created_at": datetime.now(timezone.utc).isoformat(),
              "default_root": str(sources.default), "ui_root": str(sources.ui), "scope": [str(sources.default), str(sources.ui / 'Script')],
              "coverage": "bounded_static_analysis", "limits": ["运行时条件与触发次数未执行", "跨文件公共函数、动态路径、循环值和未知上下文保留为未解析", "已确定关系表示可证明的加载关系，不表示已覆盖该调用的所有运行时上下文"],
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
