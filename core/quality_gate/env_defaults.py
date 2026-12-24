"""Environment defaults the SPEC states versus the ones the code falls back to.

`config_liveness` asks whether a key read in code is declared anywhere; it does
not ask what the code does when the key is unset. taskq-retry's SPEC table gives
`TASKQ_MAX_CONCURRENT` 8, `TASKQ_TASK_TIMEOUT` 10.0 and a `TASKQ_DB_URL`; its
config.py falls back to 4 and 300.0 and raises KeyError. Eight corpus projects
disagree with their own table the same way.

Only literals are compared: a default the code computes, one supplied by an
`except KeyError` or `"KEY" in os.environ` branch, and a table cell that is
prose rather than one code span, are not judged.
"""
from __future__ import annotations

import ast
import re

_KEY = re.compile(r"`?([A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+)`?")
_SPAN = re.compile(r"`([^`]*)`")
_JS_READ = re.compile(
    r"process\.env(?:\.([A-Z][A-Z0-9_]+)|\[\s*['\"]([A-Z][A-Z0-9_]+)['\"]\s*\])"
    r"\s*(?:\|\||\?\?)\s*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(-?\d+(?:\.\d+)?)\b)")


def spec_env_defaults(spec_text: str) -> dict[str, str]:
    """`{KEY: default}` from every SPEC table with a default/預設 column."""
    out: dict[str, str] = {}
    column = None
    for line in spec_text.splitlines():
        if not line.lstrip().startswith("|"):
            column = None
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if column is None:
            column = next((i for i, c in enumerate(cells) if i and re.search(r"預設|default", c, re.I)), -1)
            continue
        key = _KEY.fullmatch(cells[0])
        if key and 0 < column < len(cells):
            span = _SPAN.fullmatch(cells[column])
            if span:
                out.setdefault(key.group(1), span.group(1).strip().strip("'\""))
    return out


_ENVIRON = ("os.environ", "environ")
_READERS = ("os.environ.get", "environ.get", "os.getenv", "getenv",
            "os.environ.setdefault", "environ.setdefault")


def _valued(nodes: "list") -> "tuple[bool, set[str]]":
    """(returns a value, targets given a value); None is not a value."""
    returns, targets = False, set()
    for node in (n for root in nodes for n in ast.walk(root)):
        value = getattr(node, "value", None)
        if value is None or (isinstance(value, ast.Constant) and value.value is None):
            continue
        if isinstance(node, ast.Return):
            returns = True
        elif isinstance(node, ast.Assign):
            targets |= {ast.unparse(t) for t in node.targets}
        elif isinstance(node, ast.AnnAssign):
            targets.add(ast.unparse(node.target))
    return returns, targets


def _catches_key_error(handler: ast.ExceptHandler) -> bool:
    caught = {ast.unparse(n) for n in ast.walk(handler.type)} if handler.type else {"KeyError"}
    return bool(caught & {"KeyError", "LookupError", "Exception", "BaseException"})


def _absence_supplied(tree: ast.AST) -> "tuple[set[int], set[str]]":
    """Subscript nodes in a `try`, and keys tested by a branch, for which the
    code supplies a value when the key is unset.

    A guard alone is not a default: taskq-api's `if "TASKQ_RATE_BURST" not in
    os.environ: return None` switches off the limit its SPEC sets to 20.
    """
    def supplied(absent: "list", present: "list") -> bool:
        returns, targets = _valued(absent)
        if returns or targets:
            return True
        inside = {id(n) for root in present for n in ast.walk(root)}
        elsewhere = [n for n in ast.walk(tree)
                     if isinstance(n, (ast.Assign, ast.AnnAssign)) and id(n) not in inside]
        return bool(_valued(present)[1] & _valued(elsewhere)[1])

    nodes: "set[int]" = set()
    keys: "set[str]" = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            handler = next((h for h in node.handlers if _catches_key_error(h)), None)
            if handler and supplied(handler.body, node.body):
                nodes |= {id(n) for stmt in node.body for n in ast.walk(stmt)}
        elif isinstance(node, (ast.If, ast.IfExp)):
            for test in ast.walk(node.test):
                if (isinstance(test, ast.Compare) and isinstance(test.left, ast.Constant)
                        and isinstance(test.ops[0], (ast.In, ast.NotIn))
                        and ast.unparse(test.comparators[0]) in _ENVIRON):
                    when_true, when_false = node.body, node.orelse
                    absent, present = ((when_false, when_true) if isinstance(test.ops[0], ast.In)
                                       else (when_true, when_false))
                    if isinstance(absent, list) and isinstance(present, list):
                        ok = supplied(absent, present)
                    else:                              # `x if "K" in os.environ else y`
                        ok = not (isinstance(absent, ast.Constant) and absent.value is None)
                    if ok:
                        keys.add(str(test.left.value))
    return nodes, keys


def _literal(default: "ast.expr | None") -> "str | None":
    """The default as text, or None when absent, empty or computed."""
    try:
        value = ast.literal_eval(default) if default is not None else None
    except (ValueError, TypeError, SyntaxError):
        return None
    return str(value) if isinstance(value, (str, int, float)) and value != "" else None


def _python_reads(text: str) -> "list[tuple[str, int, str | None, bool]]":
    """(key, line, literal default or None, required) for each os.environ/getenv read."""
    reads: "list[tuple[str, int, str | None, bool]]" = []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    nodes, keys = _absence_supplied(tree)
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and ast.unparse(node.value) in _ENVIRON:
            if isinstance(node.ctx, ast.Load) and isinstance(node.slice, ast.Constant):
                key = str(node.slice.value)
                reads.append((key, node.lineno, None, id(node) not in nodes and key not in keys))
        elif (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
              and ast.unparse(node.func) in _READERS):
            default = node.args[1] if len(node.args) > 1 else next(
                (k.value for k in node.keywords if k.arg == "default"), None)
            reads.append((str(node.args[0].value), node.lineno, _literal(default), False))
    return reads


def _same(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except ValueError:
        return a == b or (a.lower() == b.lower() and a.lower() in ("true", "false"))


def env_default_drift(spec_text: str, sources: "dict[str, str]", language: str) -> list[dict]:
    """Keys whose literal code default is not the SPEC's, or that have none at all.

    *sources* is `{relative path: text}` of the delivered source.
    """
    declared = spec_env_defaults(spec_text)
    if not declared:
        return []
    reads: dict[str, list] = {}
    for rel, text in sorted(sources.items()):
        if language == "python":
            rows = _python_reads(text)
        else:
            rows = [(m[1] or m[2], text.count("\n", 0, m.start()) + 1,
                     next((g for g in m.group(3, 4, 5) if g is not None), None), False)
                    for m in _JS_READ.finditer(text)]
        for key, line, literal, required in rows:
            if key in declared:
                reads.setdefault(key, []).append((f"{rel}:{line}", literal, required))
    out = []
    for key, found in sorted(reads.items()):
        want = declared[key]
        for where, literal, _req in found:
            if literal is not None and not _same(literal, want):
                out.append({"key": key, "spec": want, "code": literal, "where": where})
        if all(req for _w, _l, req in found):
            out.append({"key": key, "spec": want, "code": None, "where": found[0][0]})
    return out
