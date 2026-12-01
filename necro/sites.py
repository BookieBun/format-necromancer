"""Static facts about every read in a generated parser.

The gate classifies bytes from how the generated code reads them (loop shape and
where the size comes from), never from the names the schema author chose.
"""

import ast
from dataclasses import dataclass, replace

STREAM_CALLS = {"size", "pos", "is_eof"}


@dataclass(frozen=True)
class Loop:
    kind: str  # "eos", "until", "until_stream", "literal", "field", "stream"
    count: int = 0  # only for "literal"


@dataclass(frozen=True)
class Site:
    method: str
    size: str  # "number", "eos", "const", "field", "stream", "term"
    const: int = 0
    is_str: bool = False
    magic: bool = False
    attr: str = None  # attribute the value is stored in, when there is one


@dataclass
class ModuleFacts:
    sites: dict  # line -> Site
    loops: dict  # line -> tuple of Loop, outermost first
    owner: dict  # line -> class name
    trivial: set  # classes whose whole parse is a single value


def _names_stream(node):
    """Is this expression a Kaitai stream? Includes the local made by the `io:` key."""
    text = ast.dump(node)
    return "_io" in text or "Name(id='io'" in text


def _is_stream_derived(node, tainted):
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
            if sub.func.attr in STREAM_CALLS and _names_stream(sub.func.value):
                return True
        if isinstance(sub, ast.Attribute) and sub.attr in tainted:
            return True
    return False


def _constant_value(node):
    """Value of an expression made only of literals and operators, else None."""
    allowed = (ast.Constant, ast.BinOp, ast.UnaryOp, ast.operator, ast.unaryop)
    if not all(isinstance(sub, allowed) for sub in ast.walk(node)):
        return None
    value = eval(compile(ast.Expression(node), "<constant>", "eval"), {"__builtins__": {}})
    return value if isinstance(value, int) else None


def _parameter_names(tree):
    """class name -> names of its parameters, in constructor order."""
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for child in node.body:
                if isinstance(child, ast.FunctionDef) and child.name == "__init__":
                    names = [a.arg for a in child.args.args[1:]]
                    found[node.name] = names[:names.index("_io")] if "_io" in names else []
    return found


def _tainted_names(tree):
    """Computed values and parameters that depend on the stream length or position."""
    properties = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef)
        and any(isinstance(d, ast.Name) and d.id == "property" for d in node.decorator_list)
    ]
    parameters = _parameter_names(tree)
    constructions = [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and parameters.get(node.func.attr)
    ]
    tainted = set()
    while True:
        added = False
        for call in constructions:
            for name, argument in zip(parameters[call.func.attr], call.args):
                if name not in tainted and _is_stream_derived(argument, tainted):
                    tainted.add(name)
                    added = True
        for node in properties:
            if node.name in tainted:
                continue
            for stmt in ast.walk(node):
                if (
                    isinstance(stmt, ast.Assign)
                    and any(isinstance(t, ast.Attribute) and t.attr == f"_m_{node.name}" for t in stmt.targets)
                    and not any(isinstance(c, ast.Call) and getattr(c.func, "attr", "") == "_read"
                                for c in ast.walk(node))
                    and _is_stream_derived(stmt.value, tainted)
                ):
                    tainted.add(node.name)
                    added = True
        if not added:
            return tainted


def _loop_of(node, tainted):
    if isinstance(node, ast.For):
        call = node.iter
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "range" and len(call.args) == 1:
            constant = _constant_value(call.args[0])
            if constant is not None:
                return Loop("literal", constant)
            return Loop("stream" if _is_stream_derived(call.args[0], tainted) else "field")
        return Loop("field")
    if _is_stream_derived(node.test, tainted):
        return Loop("eos")
    # "while True: ... if <condition>: break" is repeat-until
    for stmt in node.body:
        if isinstance(stmt, ast.If) and any(isinstance(s, ast.Break) for s in stmt.body):
            return Loop("until_stream" if _is_stream_derived(stmt.test, tainted) else "until")
    return Loop("until")


def _read_site(call, tainted, is_str, magic):
    method = call.func.attr
    if method == "read_bytes_full":
        return Site(method, "eos", is_str=is_str, magic=magic)
    if method.startswith("read_bytes_term"):
        # args: terminator, include, consume, eos_error. Without eos_error it may run to the end.
        eos_error = call.args[3] if len(call.args) > 3 else None
        lenient = isinstance(eos_error, ast.Constant) and eos_error.value is False
        return Site(method, "eos" if lenient else "term", is_str=is_str, magic=magic)
    if method == "read_bytes":
        arg = call.args[0]
        constant = _constant_value(arg)
        if constant is not None:
            return Site(method, "const", constant, is_str=is_str, magic=magic)
        size = "stream" if _is_stream_derived(arg, tainted) else "field"
        return Site(method, size, is_str=is_str, magic=magic)
    return Site(method, "number")


def _magic_attributes(function):
    """Attributes compared against constant bytes (Kaitai `contents`)."""
    found = set()
    for node in ast.walk(function):
        if (
            isinstance(node, ast.If)
            and isinstance(node.test, ast.UnaryOp)
            and isinstance(node.test.op, ast.Not)
            and isinstance(node.test.operand, ast.Compare)
        ):
            compare = node.test.operand
            right = compare.comparators[0]
            if (
                isinstance(compare.ops[0], ast.Eq)
                and isinstance(right, ast.Constant)
                and isinstance(right.value, bytes)
                and isinstance(compare.left, ast.Attribute)
            ):
                found.add(compare.left.attr)
    return found


def analyse(source: str) -> ModuleFacts:
    tree = ast.parse(source)
    tainted = _tainted_names(tree)
    facts = ModuleFacts(sites={}, loops={}, owner={}, trivial=set())

    def visit_function(function, class_name):
        magic = _magic_attributes(function)

        def walk(node, loops, is_str, target):
            if isinstance(node, ast.stmt) or isinstance(node, ast.expr):
                line = getattr(node, "lineno", None)
                if line is not None:
                    facts.owner[line] = class_name
                    if loops:
                        facts.loops.setdefault(line, loops)
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                attribute = node.targets[0]
                target = attribute.attr if isinstance(attribute, ast.Attribute) else None
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == "decode":
                    is_str = True
                elif node.func.attr.startswith("read_") and _names_stream(node.func.value):
                    if node.lineno in facts.sites:
                        raise ValueError(f"two reads on generated line {node.lineno}")
                    site = _read_site(node, tainted, is_str, target in magic)
                    facts.sites[node.lineno] = replace(site, attr=target)
                elif node.func.attr == "append" and isinstance(node.func.value, ast.Attribute):
                    target = node.func.value.attr
            if isinstance(node, (ast.For, ast.While)):
                inner = loops + (_loop_of(node, tainted),)
                for child in node.body:
                    walk(child, inner, is_str, target)
                return
            for child in ast.iter_child_nodes(node):
                walk(child, loops, is_str, target)

        for stmt in function.body:
            walk(stmt, (), False, None)

    def visit_class(node):
        for child in node.body:
            if isinstance(child, ast.ClassDef):
                visit_class(child)
            elif isinstance(child, ast.FunctionDef) and not child.name.startswith(("_write", "_check")):
                visit_function(child, node.name)
                if child.name == "_read":
                    values = 0
                    looped = False
                    for sub in ast.walk(child):
                        looped = looped or isinstance(sub, (ast.For, ast.While))
                        if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                            name = sub.func.attr
                            values += name == "_read" or name.startswith("read_")
                    if values == 1 and not looped:
                        facts.trivial.add(node.name)

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            visit_class(node)
    return facts
