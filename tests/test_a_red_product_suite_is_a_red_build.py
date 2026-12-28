"""The shipped CI job fails when the product's own tests do.

D4 ran the suite but judged only the share of declared names that passed. On a
copy of taskq-retry, one declared and one undeclared test turned red gave 98.8%
and exit 0, and an import error in one test file — nothing collected — fell back
to counting names and gave 100% and exit 0.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pytest

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.gates import cmd_spec_coverage_check

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "harness_quality_gate.yml"


def _project(tmp_path: Path, test_body: str) -> Path:
    src, tests = tmp_path / "03-development/src/pkg", tmp_path / "03-development/tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "__init__.py").write_text("X = 1\n")
    (tests / "test_ok.py").write_text("def test_ok():\n    assert 1 + 1 == 2\n")
    (tests / "test_product.py").write_text(test_body)
    return tmp_path


def _run(project: Path, *, suite_must_pass: bool) -> int:
    return cmd_spec_coverage_check(argparse.Namespace(
        project=str(project), threshold=90.0, fr_id=None, suite_must_pass=suite_must_pass))


@pytest.mark.parametrize("body", ["def test_regression():\n    assert 1 == 2\n",
                                  "import a_module_that_does_not_exist\n"])
def test_a_failing_or_uncollectable_suite_fails_the_check(tmp_path, body, capsys):
    project = _project(tmp_path, body)
    assert _run(project, suite_must_pass=True) == 1
    assert "product test suite: FAIL" in capsys.readouterr().out


@pytest.mark.parametrize("addopts", ["-rN", "--no-summary"])
def test_a_red_test_is_red_when_the_terminal_does_not_name_it(tmp_path, addopts):
    project = _project(tmp_path, "def test_regression():\n    assert 1 == 2\n")
    (project / "pytest.ini").write_text(f"[pytest]\naddopts = {addopts}\n")
    assert _run(project, suite_must_pass=True) == 1


def test_a_green_suite_passes_and_the_flag_is_opt_in(tmp_path):
    assert _run(_project(tmp_path / "green", "def test_two():\n    assert 2\n"), suite_must_pass=True) == 0
    red = _project(tmp_path / "red", "def test_regression():\n    assert 1 == 2\n")
    assert _run(red, suite_must_pass=False) == 0


def test_the_shipped_job_asks_for_it_from_phase_4():
    assert '["--suite-must-pass"] if phase >= 4 else ["--gate1-passed-only"]' in TEMPLATE.read_text(encoding="utf-8")


def test_the_log_says_why_a_test_is_red(tmp_path, capsys):
    """A CI-only failure was reported by name alone: the assertion that failed,
    and the value it measured, were in the junit report and nowhere in the log."""
    body = "def test_budget():\n    measured_ms = 41\n    assert measured_ms < 30, 'over budget'\n"
    assert _run(_project(tmp_path, body), suite_must_pass=True) == 1
    out = capsys.readouterr().out
    assert "test_product::test_budget" in out
    assert "over budget" in out and "41 < 30" in out
