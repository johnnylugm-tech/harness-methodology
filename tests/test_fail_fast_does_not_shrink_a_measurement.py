"""A project's `addopts = -x` stops its own runs, never the framework's counts.

taskq-cool put `-x` in setup.cfg after the harness took mutmut's away. One red
test then left every measurement with the tests before it: 14 outcomes of 223,
coverage unreadable, and an attestation "mismatch — code changed" on a tree
nobody had changed.
"""
from __future__ import annotations

from pathlib import Path

from core.quality_gate.test_suite_run import run_suite


def _project(tmp_path: Path) -> Path:
    src, tests = tmp_path / "03-development/src/pkg", tmp_path / "03-development/tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "__init__.py").write_text("X = 1\n")
    (tmp_path / "setup.cfg").write_text("[tool:pytest]\naddopts = -x\n")
    (tests / "test_a.py").write_text("def test_red():\n    assert 1 == 2\n")
    (tests / "test_b.py").write_text("def test_one():\n    assert 1\n\ndef test_two():\n    assert 2\n")
    return tmp_path


def test_every_test_is_counted_when_the_project_stops_at_the_first_failure(tmp_path):
    outcomes = run_suite(_project(tmp_path)).test_outcomes
    assert len(outcomes) == 3, outcomes


def test_a_mismatch_names_what_moved():
    from scripts.verify_trace_attestation import _what_moved

    text = _what_moved({"FR-01": {"tested": True}, "FR-02": 1}, {"FR-01": {"tested": False}, "FR-02": 1})
    assert "FR-01.tested: True -> False" in text and "FR-02" not in text


def test_every_pytest_tool_a_gate_scores_from_counts_every_test():
    from harness.toolchains.registry import TOOL_SPECS

    specs = [spec for spec in TOOL_SPECS.values() if spec.cmd and spec.cmd[0] == "pytest"]
    assert specs and all("--maxfail=0" in spec.cmd for spec in specs)


def test_a_mismatch_names_the_red_tests(tmp_path):
    from scripts.build_trace_attestation import build_attestation, write_attestation
    from scripts.verify_trace_attestation import verify_attestation

    project = _project(tmp_path)
    (project / ".methodology/trace").mkdir(parents=True)
    attested = build_attestation(project)
    attested["content_sha256"] = "0" * 64
    write_attestation(project, attested)
    code, message = verify_attestation(project)
    assert code == 1 and "[red]" in message and "test_red" in message


def test_no_coverage_measurement_is_left_to_the_projects_fail_fast():
    import re

    root = Path(__file__).resolve().parents[1]
    left = [f"{path.relative_to(root)}:{n}"
            for top in ("cli", "core", "harness", "scripts") for path in (root / top).rglob("*.py")
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if re.search(r'"pytest", .*"--cov', line) and "NO_FAIL_FAST_FLAG" not in line
            and "--maxfail=0" not in line]
    assert left == []
