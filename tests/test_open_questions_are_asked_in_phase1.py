"""What SPEC.md leaves open is put to the user once, before Phase 1 closes.

taskq-cool's SRS listed nine open items in Phase 1. Nothing asked: one stopped
the run at the Phase 2 exit, another at the Phase 3 exit, and Phase 2 was redone
in between.
"""
from __future__ import annotations

from pathlib import Path

import harness_cli
from cli.advance_prechecks import _precheck_questions_are_answered
from core.quality_gate.decision_issues import decision_issue_findings, unanswered_questions

ASK_1 = "- `FR-01-deferred: open — which characters are blocked? the round-1 set | shell metacharacters (SPEC.md:88)`"
ASK_2 = "- `FR-01-deferred-2: open — duplicate name? 422 | 409 (SPEC.md:88)`"


def _project(tmp_path: Path, *section7: str) -> Path:
    (tmp_path / ".methodology").mkdir()
    srs = tmp_path / "01-requirements/SRS.md"
    srs.parent.mkdir()
    srs.write_text("# Software Requirements Specification\n\n### FR-01: submit\n\n- **AC-1.1** see FR-01-deferred\n\n## 7. Open Issues\n\n"
                   + "\n".join(section7) + "\n", encoding="utf-8")
    return tmp_path


def test_all_questions_are_listed_together_in_their_own_words(tmp_path, capsys):
    project = _project(tmp_path, ASK_1, ASK_2)
    argv = ["open-questions", "--project", str(project)]
    assert harness_cli._dispatch(harness_cli.build_parser().parse_args(argv), argv) == 1
    out = capsys.readouterr().out
    assert "2 question(s)" in out and "which characters are blocked?" in out and "422 | 409" in out


def test_an_answer_closes_only_its_own_question(tmp_path):
    project = _project(tmp_path, "- FR-01-deferred: resolved — ; | & $ > < and backtick", ASK_2)
    assert [i for i, _ in unanswered_questions(project)] == ["FR-01-deferred-2"]


def test_a_wording_question_with_a_named_verifier_does_not_stop_phase_1(tmp_path):
    project = _project(tmp_path, "- NFR-99: Resolve SPEC.md:180 ambiguity in NFR-01 — `test_p95` measures raw rounds.")
    (project / "01-requirements/SRS.md").write_text("# SRS\n- NFR-99: Resolve SPEC.md:180\n")
    assert unanswered_questions(project) == []
    assert _precheck_questions_are_answered(1, project) is None


def test_phase_1_does_not_close_over_an_open_question(tmp_path):
    project = _project(tmp_path, ASK_1)
    assert _precheck_questions_are_answered(1, project)
    assert _precheck_questions_are_answered(2, project) is None  # Phase 2 has its own lifecycle check


def test_phase_2_registers_the_second_question_too(tmp_path):
    found = decision_issue_findings(_project(tmp_path, ASK_1, ASK_2), [], entering_phase=3)
    assert any(f.startswith("FR-01-DEFERRED-2 ") for f in found)


def test_advance_phase_asks(tmp_path, capsys):
    from cli.phase_cmds import _advance_prechecks

    assert _advance_prechecks(_project(tmp_path, ASK_1), 1)
    assert "which characters are blocked?" in capsys.readouterr().out


def test_a_project_reached_through_a_symlink_is_read(tmp_path):
    (tmp_path / "real").mkdir()
    _project(tmp_path / "real", ASK_1)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    assert unanswered_questions(tmp_path / "link")
