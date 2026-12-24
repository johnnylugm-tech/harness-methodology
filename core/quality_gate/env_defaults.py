"""Environment defaults the SPEC states versus the ones the code falls back to.

`config_liveness` asks whether a key read in code is declared anywhere; it does
not ask what the code does when the key is unset. taskq-retry's SPEC table gives
`TASKQ_MAX_CONCURRENT` 8, `TASKQ_TASK_TIMEOUT` 10.0 and a `TASKQ_DB_URL`; its
config.py falls back to 4 and 300.0 and raises KeyError. Eight corpus projects
disagree with their own table the same way.

Only literals are compared: a default the code computes, and a table cell that
is prose rather than one code span, are not judged.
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


def _python_reads(text: str) -> "list[tuple[str, int, str | None, bool]]":
    """(key, line, literal default or None, required) for each os.environ/getenv read."""
    reads: "list[tuple[str, int, str | None, bool]]" = []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    for node in ast.walk(tree):
        if isinstance(node, ast.Subscript) and ast.unparse(node.value) in ("os.environ", "environ"):
            if isinstance(node.ctx, ast.Load) and isinstance(node.slice, ast.Constant):
                reads.append((str(node.slice.value), node.lineno, None, True))
        elif (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant)
              and ast.unparse(node.func) in ("os.environ.get", "environ.get", "os.getenv", "getenv")):
            default = node.args[1] if len(node.args) > 1 else None
            literal = str(default.value) if isinstance(default, ast.Constant) and default.value not in (None, "") else None
            reads.append((str(node.args[0].value), node.lineno, literal, False))
    return reads


def _same(a: str, b: str) -> bool:
    try:
        return float(a) == float(b)
    except ValueError:
        return a == b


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
