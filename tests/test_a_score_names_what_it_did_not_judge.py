"""The files a project's own declarations took out of a score stand beside it.

taskq-retry's Gate 4 reported error_handling 95 judged over 6 files; 31 carried
`pragma: no error-handling`, and only the tool's raw output said so.
"""
from __future__ import annotations

import json

from harness.harness_bridge import _record_exempt_files
from scripts.generate_quality_report import _build_scope_notes


def _runs(exempt: int) -> dict:
    return {"error_handling": ("ast-error-handling", json.dumps(
        {"total": 6, "with_handler": 6, "exempt_count": exempt,
         "exempt_files": ["a.py"][:exempt]}), 0)}


def test_the_exempted_files_reach_the_gate_result():
    raw: dict = {"breakdown": {"error_handling": {"score": 95.0}}}
    _record_exempt_files(raw, _runs(31))
    assert raw["breakdown"]["error_handling"] == {"score": 95.0, "exempted_files": {
        "files_judged": 6, "files_exempted": 31, "exempted": ["a.py"]}}


def test_nothing_exempted_or_not_run_adds_nothing():
    for runs in (_runs(0), {}, {"error_handling": ("t", "not json", 1)}):
        raw: dict = {"breakdown": {"error_handling": {"score": 95.0}}}
        _record_exempt_files(raw, runs)
        assert raw["breakdown"]["error_handling"] == {"score": 95.0}


def test_the_quality_report_states_both():
    notes = "\n".join(_build_scope_notes({"breakdown": {
        "test_coverage": {"coverage_denominator": {
            "statements_delivered": 867, "statements_omitted": 28, "statements_measured": 839,
            "omitted_files": ["src/__main__.py"]}},
        "error_handling": {"exempted_files": {"files_judged": 6, "files_exempted": 31}}}}))
    assert "28 of 867 statements" in notes and "`src/__main__.py`" in notes
    assert "judged 6 file(s); 31 carry" in notes
    assert _build_scope_notes({"breakdown": {}})[0].startswith("- Nothing")
