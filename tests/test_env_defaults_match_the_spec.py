"""An env default the SPEC states is the one the code falls back to.

taskq-retry: SPEC.md's table says TASKQ_MAX_CONCURRENT 8 and TASKQ_TASK_TIMEOUT
10.0; config.py falls back to 4 and 300.0, and TASKQ_DB_URL has no fallback. The
config-liveness preflight asked only whether each key is declared somewhere.
"""
from __future__ import annotations

from pathlib import Path

import pytest

from core.phase_hooks import PhaseHooks
from core.quality_gate.env_defaults import env_default_drift, spec_env_defaults

_SPEC = """# SPEC

| 變數 | 預設值 | 說明 |
|---|---|---|
| `APP_LIMIT` | `8` | cap |
| `APP_TIMEOUT` | `10.0` | seconds |
| `APP_URL` | `sqlite:///./a.db` | database |
| `APP_ORIGINS` | (空字串) | prose cell |

| key | meaning |
|---|---|
| `APP_OTHER` | `5` |
"""


def test_only_code_span_cells_of_a_default_column_are_read():
    assert spec_env_defaults(_SPEC) == {
        "APP_LIMIT": "8", "APP_TIMEOUT": "10.0", "APP_URL": "sqlite:///./a.db"}


def test_a_different_literal_and_a_missing_default_are_drift():
    code = ('import os\nA = int(os.environ.get("APP_LIMIT", "4"))\n'
            'B = float(os.getenv("APP_TIMEOUT", "10"))\nC = os.environ["APP_URL"]\n')
    found = env_default_drift(_SPEC, {"src/c.py": code}, "python")
    assert [(d["key"], d["code"], d["where"]) for d in found] == [
        ("APP_LIMIT", "4", "src/c.py:2"), ("APP_URL", None, "src/c.py:4")]


def test_what_is_not_a_literal_is_not_judged():
    code = ('import os\nD = os.environ.get("APP_LIMIT") or fallback()\n'
            'E = os.environ.get("APP_TIMEOUT", DEFAULT)\n'
            'F = os.environ.get("APP_URL", "")\nos.environ["APP_URL"] = "x"\nG = os.environ.get("APP_ORIGINS", "*")\n')
    assert env_default_drift(_SPEC, {"src/c.py": code}, "python") == []


@pytest.mark.parametrize("code,drift", [
    ('A = os.getenv("APP_LIMIT", default="4")', ["4"]),
    ('A = os.getenv("APP_LIMIT", -1)', ["-1"]),
    ('A = os.getenv("APP_LIMIT", default=None)', []),
    ('A = os.environ["APP_LIMIT"]', [None]),
    # a guard that supplies a value when the key is unset
    ('if "APP_LIMIT" in os.environ:\n    A = os.environ["APP_LIMIT"]\nelse:\n    A = "8"', []),
    ('A = "8"\nif "APP_LIMIT" in os.environ:\n    A = os.environ["APP_LIMIT"]', []),
    ('A = os.environ["APP_LIMIT"] if "APP_LIMIT" in os.environ else "8"', []),
    ('try:\n    A = os.environ["APP_LIMIT"]\nexcept KeyError:\n    A = "8"', []),
    ('os.environ.setdefault("APP_LIMIT", "8")\nA = os.environ["APP_LIMIT"]', []),
    ('os.environ.setdefault("APP_LIMIT", "4")\nA = os.environ["APP_LIMIT"]', ["4"]),
    # a guard that supplies none: taskq-api turns the feature off, others stop
    ('def f():\n    if "APP_LIMIT" not in os.environ:\n        return None\n    return os.environ["APP_LIMIT"]', [None]),
    ('if "APP_LIMIT" not in os.environ:\n    raise SystemExit(1)\nA = os.environ["APP_LIMIT"]', [None]),
    ('try:\n    A = os.environ["APP_LIMIT"]\nexcept KeyError as e:\n    raise ValueError("x") from e', [None]),
    ('try:\n    A = int(os.environ["APP_LIMIT"])\nexcept ValueError:\n    A = 8', [None]),
])
def test_what_the_code_does_when_the_key_is_unset(code, drift):
    spec = "| 變數 | 預設值 |\n|---|---|\n| `APP_LIMIT` | `8` |\n"
    assert [d["code"] for d in env_default_drift(spec, {"c.py": f"import os\n{code}\n"}, "python")] == drift


@pytest.mark.parametrize("default,same", [("False", True), ('"FALSE"', True), ("True", False), ('"no"', False)])
def test_a_boolean_is_compared_without_its_capital(default, same):
    spec = "| 變數 | 預設值 |\n|---|---|\n| `APP_FLAG` | `false` |\n"
    out = env_default_drift(spec, {"c.py": f'import os\nA = os.getenv("APP_FLAG", {default})\n'}, "python")
    assert (out == []) is same


def test_javascript_fallbacks_are_read():
    code = "const a = process.env.APP_LIMIT || '4'\nconst b = Number(process.env.APP_TIMEOUT ?? 10)\n"
    assert [d["key"] for d in env_default_drift(_SPEC, {"src/c.js": code}, "javascript")] == ["APP_LIMIT"]


@pytest.mark.parametrize("declared", [True, False])
def test_the_preflight_blocks_from_phase_4_and_informs_before(tmp_path: Path, declared):
    if declared:  # with and without a file that satisfies the orphan check
        (tmp_path / ".env.example").write_text("APP_LIMIT=8\n")
    (tmp_path / "SPEC.md").write_text(_SPEC)
    src = tmp_path / "03-development" / "src"
    src.mkdir(parents=True)
    (src / "c.py").write_text('import os\nA = os.environ.get("APP_LIMIT", "4")\n')
    for phase, passed in ((3, True), (4, False)):
        res = PhaseHooks(str(tmp_path), phase).preflight_config_liveness()
        assert res["passed"] is passed and [d["key"] for d in res["default_drift"]] == ["APP_LIMIT"]


def test_every_preflight_fixer_is_told_which_side_to_change():
    """A blocked agent that is not told would edit SPEC.md to match its code."""
    root = Path(__file__).resolve().parents[1]
    rule = "change the code, never SPEC.md"
    for name in ("phase4-testing", "phase5-verification", "phase6-quality", "phase7-risk", "phase8-config"):
        assert rule in (root / f".claude/workflows/{name}.js").read_text(encoding="utf-8"), name
    assert rule in (root / "scripts/plangen/blocks.py").read_text(encoding="utf-8")
