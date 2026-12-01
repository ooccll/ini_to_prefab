"""Bounded evidence for KGUI's frame-wide WndClassName event dispatch."""
from __future__ import annotations

from dataclasses import dataclass
import re
from xml.etree import ElementTree


CLASS_HELPER = "ui/script/class.lua"
# Token fingerprint of the client class(super) implementation and its private
# _class table. It ignores whitespace/comments and unrelated following code.
CLASS_FACTORY_SIGNATURE = "8400094bb3c03b6f8d8c20aed76e6ea5df986117b5ad4667c425380c14f9503a"


@dataclass
class ScriptClass:
    file: str
    line: int
    events: dict[str, tuple[int, bool]]
    prerequisites: tuple[tuple[str, int], ...]

    def fallback_evidence(self, event):
        line, continues = self.events.get(event, (self.line, True))
        return (*self.prerequisites, (self.file, self.line), (self.file, line)) if continues else None


def class_signature(nodes):
    from .source import digest

    def tokens(node):
        if node.type == "comment":
            return
        if not node.children:
            yield node.text
        for child in node.children:
            yield from tokens(child)

    return digest(b"\0".join(token for node in nodes for token in tokens(node)))


def startup_scripts(path, text):
    try:
        root = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return {}
    result = {}
    for module in root.findall("module"):
        if module.get("load") != "true":
            continue
        try:
            layer = int(module.attrib["layer"])
        except (KeyError, ValueError):
            continue
        for entry in module.findall("file"):
            source = (entry.text or "").strip()
            normalized = source.replace("\\", "/").lstrip("/").casefold()
            if normalized and normalized not in result:
                line = text.count("\n", 0, text.find(source)) + 1
                result[normalized] = (layer, (path, line))
    return result


def always_continues(function):
    from .scanner import field, txt

    body = field(function, "body")
    pending = list(body.named_children) if body else []
    while pending:
        node = pending.pop()
        if node.type in {"function_declaration", "function_definition"}:
            continue
        if node.type != "return_statement":
            pending.extend(node.named_children)
            continue
        expressions = next((child for child in node.named_children if child.type == "expression_list"), None)
        value = next((child for child in expressions.named_children if child.type != "comment"), None) if expressions else None
        while value is not None and value.type == "parenthesized_expression":
            value = next((child for child in value.named_children if child.type != "comment"), None)
        if value is None or value.type in {"nil", "false"}:
            continue
        if value.type == "number":
            try:
                if float(txt(value)) == 0:
                    continue
            except ValueError:
                pass
        # BindWndScriptClass dispatch treats any nonzero converted return as handled.
        return False
    return True


def definition(references, source):
    from .scanner import field, method_name, txt

    declarations, events = [], {}
    for variable in references:
        if variable.type != "identifier":
            return None
        parent = variable.parent
        if parent.type == "variable_list":
            assignment = parent.parent
            expressions = next((child for child in assignment.named_children if child.type == "expression_list"), None)
            values = [child for child in expressions.named_children if child.type != "comment"] if expressions else []
            if (assignment.parent.type != "chunk" or parent.named_child_count != 1
                    or len(values) != 1 or values[0].type != "function_call" or txt(field(values[0], "name")) != "class"):
                return None
            args = field(values[0], "arguments")
            if any(child.type != "comment" for child in args.named_children):
                return None
            declarations.append(assignment.start_point.row + 1)
            continue
        if (parent.type not in {"dot_index_expression", "method_index_expression", "bracket_index_expression"}
                or field(parent, "table") != variable):
            return None
        declared = parent.parent
        if declared.type != "function_declaration" or declared.parent.type != "chunk" or field(declared, "name") != parent:
            return None
        event = method_name(parent, lambda node: source[node.start_byte:node.end_byte].decode("utf-8"))
        if not event or event in events or event in {"new", "ctor", "super"}:
            return None
        events[event] = (declared.start_point.row + 1, always_continues(declared))
    if len(declarations) != 1 or any(line < declarations[0] for line, _ in events.values()):
        return None
    return declarations[0], events


def collect_script_classes(lua_sources, names, module_path, module_text, parser, cancelled):
    from .scanner import lua_string, parse_lua, txt, walk

    if not names or not module_text:
        return {}
    startup = startup_scripts(module_path, module_text)
    helpers = [path for path in lua_sources if path.casefold() == CLASS_HELPER]
    if len(helpers) != 1 or CLASS_HELPER not in startup:
        return {}
    helper = helpers[0]
    helper_tree = parse_lua(parser, lua_sources[helper].encode("utf-8"))
    helper_nodes = [node for node in helper_tree.root_node.named_children if node.type != "comment"]
    if (helper_tree.root_node.has_error or class_signature(helper_nodes[:2]) != CLASS_FACTORY_SIGNATURE
            or any(node.type != "function_declaration" or re.search(r"\b(?:class|_class)\b", txt(node))
                   for node in helper_nodes[2:])):
        return {}

    class_name = re.compile(r"\b(?:" + "|".join(re.escape(name) for name in sorted(names)) + r")\b")
    found = {}
    ambiguous = set()
    for path, text in lua_sources.items():
        if cancelled():
            raise InterruptedError("扫描已取消")
        matching = set(class_name.findall(text))
        if not matching:
            continue
        source = text.encode("utf-8")
        tree = parse_lua(parser, source)
        if tree.root_node.has_error:
            ambiguous.update(matching)
            continue
        references = {}
        for node in walk(tree.root_node):
            if node.type not in {"identifier", "string"}:
                continue
            original = source[node.start_byte:node.end_byte].decode("utf-8")
            name = lua_string(original) if node.type == "string" else original
            if name in matching:
                references.setdefault(name, []).append(node)
        for name, nodes in references.items():
            parsed = definition(nodes, source)
            started = startup.get(path.casefold())
            if (parsed is None or started is None or started[0] < startup[CLASS_HELPER][0]
                    or name in found or re.search(r"\b(?:local\s+class|function\s+class|class\s*=(?!=))", text)):
                ambiguous.add(name)
                continue
            line, events = parsed
            prerequisites = (startup[CLASS_HELPER][1], (helper, helper_nodes[1].start_point.row + 1), started[1])
            found[name] = ScriptClass(path, line, events, prerequisites)
    return {name: item for name, item in found.items() if name not in ambiguous}
