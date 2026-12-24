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
