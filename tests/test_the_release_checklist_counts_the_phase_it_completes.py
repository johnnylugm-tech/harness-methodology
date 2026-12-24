"""RELEASE_CHECKLIST.md is rendered while Phase 7 is being completed, and says so.

advance-phase --completed 7 renders it into the handover commit, and
`phase_completed["7"]` names that commit, so it is written after. The document
therefore always read "missing P7" (taskq-retry). It also stated only the
critical/high findings: "0 unresolved" beside 22 confirmed medium/low ones.
"""
from __future__ import annotations

import json
from pathlib import Path

from scripts.phase8_doc_gen import generate


def _project(tmp_path: Path, done: "list[int]") -> Path:
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "state.json").write_text(json.dumps(
        {"current_phase": 8, "phase_completed": {str(n): {"sha": "a"} for n in done}}))
    finding = {"confirmed": True, "resolution": {"status": "open"}}
    (meth / "bug_hunt_report.json").write_text(json.dumps({"findings": [
        {**finding, "id": "a#1", "severity": "medium"}, {**finding, "id": "b#1", "severity": "low"},
        {**finding, "id": "c#1", "severity": "low"}]}))
    return tmp_path


def _row(project: Path, label: str, **kw) -> str:
    text = generate(project, **kw)["release_path"].read_text(encoding="utf-8")
    return next(ln for ln in text.splitlines() if ln.startswith(f"| {label}"))


def test_the_phase_being_completed_is_not_missing(tmp_path):
    project = _project(tmp_path, [1, 2, 3, 4, 5, 6])
    assert "P1–P7 recorded" in _row(project, "Phases P1–P7", completing_phase=7)


def test_a_phase_that_really_has_no_record_is_still_named(tmp_path):
    project = _project(tmp_path, [1, 2, 3, 4, 6])
    assert "missing P5" in _row(project, "Phases P1–P7", completing_phase=7)
    assert "missing P5, P7" in _row(project, "Phases P1–P7")


def test_open_medium_and_low_findings_are_stated(tmp_path):
    assert "1 medium, 2 low open" in _row(_project(tmp_path, [1]), "Confirmed medium/low")


def test_advance_phase_names_the_phase_it_is_completing(tmp_path, monkeypatch):
    import scripts.phase8_doc_gen as gen
    from cli import advance_steps

    seen: dict = {}
    monkeypatch.setattr(gen, "generate", lambda project, **kw: seen.update(kw) or {"config_path": tmp_path / "x"})
    advance_steps._advance_step_seed_p8_archive(8, tmp_path)
    assert seen == {"completing_phase": 7}
