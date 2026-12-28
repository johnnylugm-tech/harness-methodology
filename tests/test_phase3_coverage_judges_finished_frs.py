"""A Phase 3 push is judged on the FRs that passed Gate 1, not on the whole plan.

The workflow pushes after a third of the FRs; CI asked every such push for 60%
of every declared test, so taskq-cool's p3-mid scored 81/197 and stayed red.
"""
from __future__ import annotations

import json
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from core.quality_gate.spec_coverage import _run_spec_coverage_check

SPEC = """# TEST_SPEC

### FR-01: one

| # | Test Function | Inputs | Type |
|---|---|---|---|
| 1 | `test_fr01_a` | `x="1"` | happy_path |
| 2 | `test_fr01_b` | `x="2"` | happy_path |

### FR-02: two

| # | Test Function | Inputs | Type |
|---|---|---|---|
| 1 | `test_fr02_a` | `x="1"` | happy_path |
| 2 | `test_fr02_b` | `x="2"` | happy_path |
"""


def _project(tmp_path: Path, passed: tuple, fr01: str = "def test_fr01_a():\n    assert 1\n\ndef test_fr01_b():\n    assert 1\n") -> Path:
    for d in (".methodology", "02-architecture", "03-development/src/pkg", "03-development/tests"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "02-architecture/TEST_SPEC.md").write_text(SPEC)
    (tmp_path / "03-development/src/pkg/__init__.py").write_text("X = 1\n")
    (tmp_path / "03-development/tests/test_fr01.py").write_text(fr01)
    (tmp_path / "03-development/tests/test_fr02.py").write_text("import not_written_yet\n")
    (tmp_path / ".methodology/quality_manifest.json").write_text(json.dumps(
        {"gate_results": {"gate1": {f: {"quality_complete": True} for f in passed}}}))
    return tmp_path


def _check(project: Path, flag: bool) -> "tuple[int, float]":
    return _run_spec_coverage_check(project, 60.0, verbose=False, gate1_passed_only=flag)


def test_an_fr_still_being_built_does_not_fail_the_push(tmp_path):
    assert _check(_project(tmp_path, ("FR-01",)), True) == (0, 100.0)


def test_a_finished_fr_that_lost_a_test_fails_it(tmp_path):
    project = _project(tmp_path, ("FR-01",), fr01="def test_fr01_a():\n    assert 0\n\ndef test_fr01_b():\n    assert 1\n")
    code, pct = _check(project, True)
    assert code == 1 and pct == 50.0


def test_once_every_fr_has_passed_the_whole_plan_is_judged(tmp_path):
    code, _ = _check(_project(tmp_path, ("FR-01", "FR-02")), True)
    assert code == 1


def test_without_the_flag_the_whole_plan_is_judged(tmp_path):
    assert _check(_project(tmp_path, ("FR-01",)), False)[0] == 1
