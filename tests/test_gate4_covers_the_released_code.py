"""Phase 8 does not close on a Gate 4 verdict about other code.

P7 and P8 re-run Gate 1 per FR and commit what that fixes. 9 of 13 corpus
projects with a Gate 4 PASS changed source or tests after it, under a release
checklist and a tag that still named the earlier measurement.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from datetime import date
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.gate_cmds import cmd_gate4_tag
from cli.phase_cmds import cmd_advance_phase
from core.quality_gate.gate1_evidence import moved_since_gate_pass

PASS = "release(P6): Gate4 PASS score=98.3 — pipeline complete"


def _git(project: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=project,
                          check=True, capture_output=True, text=True).stdout.strip()


def _commit(project: Path, message: str) -> str:
    _git(project, "add", "-A")
    _git(project, "commit", "-q", "--allow-empty", "-m", message)
    return _git(project, "rev-parse", "HEAD")


def _project(tmp_path: Path, standing: bool = True) -> Path:
    for d in (".methodology", "03-development/src", "03-development/tests", "08-config"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "03-development/src/a.py").write_text("X = 1\n")
    (tmp_path / "03-development/tests/test_a.py").write_text("def test_a():\n    assert 1\n")
    (tmp_path / ".methodology/state.json").write_text(json.dumps({"current_phase": 8}))
    (tmp_path / ".methodology/quality_manifest.json").write_text(json.dumps(
        {"gate_results": {"gate4": {"score": 98.3, "quality_complete": standing}}}))
    (tmp_path / ".methodology/gate4_result.json").write_text(json.dumps(
        {"composite_score": 98.3, "quality_complete": standing}))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "config", "user.name", "t")  # the commands under test commit and tag too
    _git(tmp_path, "config", "user.email", "t@t")
    _commit(tmp_path, PASS)
    return tmp_path


def test_documents_after_the_pass_change_nothing(tmp_path):
    project = _project(tmp_path)
    (project / "08-config/CONFIG_RECORDS.md").write_text("x")
    _commit(project, "docs(P8): records")
    sha, moved = moved_since_gate_pass(project, 4)
    assert sha and moved == []


def test_a_committed_or_uncommitted_change_is_named(tmp_path):
    project = _project(tmp_path)
    (project / "03-development/tests/test_a.py").write_text("def test_a():\n    assert 2\n")
    _commit(project, "test(FR-01): more")
    (project / "03-development/src/a.py").write_text("X = 2\n")
    assert moved_since_gate_pass(project, 4)[1] == [
        "03-development/src/a.py", "03-development/tests/test_a.py"]


def test_a_commit_that_quotes_the_pass_is_not_the_pass(tmp_path):
    project = _project(tmp_path)
    first = _git(project, "rev-parse", "HEAD")
    (project / "03-development/src/a.py").write_text("X = 3\n")
    _git(project, "commit", "-qam", f"fix: undo\n\nafter {PASS}")
    assert moved_since_gate_pass(project, 4) == (first, ["03-development/src/a.py"])


def test_a_pass_that_was_rolled_back_does_not_stand(tmp_path):
    """finalize-gate rolls the manifest back when the push fails; its commit stays."""
    assert moved_since_gate_pass(_project(tmp_path, standing=False), 4) == (None, [])


def test_advance_phase_refuses_phase_8_and_names_the_files(tmp_path, capsys):
    project = _project(tmp_path)
    (project / "03-development/src/a.py").write_text("X = 2\n")
    _commit(project, "fix(FR-01): x")
    rc = cmd_advance_phase(argparse.Namespace(project=str(project), completed_phase=8))
    assert rc != 0
    err = capsys.readouterr().err
    assert "Gate 4 did not measure the code being released" in err and "a.py" in err


def test_a_closed_phase_8_is_not_asked_again_about_ticket_work(tmp_path):
    from cli.advance_prechecks import _precheck_gate4_measured_this_code

    project = _project(tmp_path)
    (project / "03-development/src/a.py").write_text("X = 2\n")
    assert _precheck_gate4_measured_this_code(8, project)
    (project / ".methodology/state.json").write_text(json.dumps({"current_phase": 9}))
    assert _precheck_gate4_measured_this_code(8, project) is None


def test_a_second_pass_on_one_day_gets_its_own_tag(tmp_path):
    project = _project(tmp_path)
    args = argparse.Namespace(project=str(project))
    base = f"harness-v4-{date.today():%Y%m%d}-score98"
    assert cmd_gate4_tag(args) == 0 and cmd_gate4_tag(args) == 0
    assert _git(project, "tag").split() == [base]
    second = _commit(project, PASS)
    assert cmd_gate4_tag(args) == 0
    assert _git(project, "tag").split() == [base, f"{base}-r2"]
    assert _git(project, "rev-parse", f"{base}-r2^{{commit}}") == second


def test_a_rerun_in_phase_8_does_not_send_the_reader_back_to_phase_7(tmp_path):
    from harness.git_strategy import GitStrategy

    project = _project(tmp_path)
    GitStrategy(project, push=False).commit_and_push_gate(4, 6, 98.3)
    text = (project / "HANDOVER.md").read_text(encoding="utf-8")
    assert "phase8_plan.md" in text and "phase7_plan.md" not in text


def test_a_pass_no_release_tag_holds_still_owes_one(tmp_path):
    project = _project(tmp_path)
    argv = ["gate-covers", "--gate", "4", "--released", "--project", str(project)]

    def ask() -> int:
        return harness_cli._dispatch(harness_cli.build_parser().parse_args(argv), argv)

    assert ask() == 2
    cmd_gate4_tag(argparse.Namespace(project=str(project)))
    assert ask() == 0


def test_a_second_gate_4_keeps_the_reviewed_release_notes(tmp_path):
    from cli.gate_cmds import _generate_gate4_deliverables

    project = _project(tmp_path)
    notes = project / "RELEASE_NOTES.md"
    _generate_gate4_deliverables(project, 6)
    assert "Gate 4" in notes.read_text()  # Phase 6: the baseline
    notes.write_text("# Release Notes\n\n## Known limitations\n\n- one\n")
    approvals = project / ".methodology/agent_b_approvals"
    approvals.mkdir()
    (approvals / "RELEASE_NOTES.md.json").write_text("{}")
    _generate_gate4_deliverables(project, 6)
    assert "Known limitations" in notes.read_text()


def test_a_re_rendered_checklist_keeps_what_phase_8_wrote(tmp_path):
    """The re-check re-renders after its tag; a relaunched Phase 8 has already written both documents."""
    from scripts.phase8_doc_gen import generate

    project = _project(tmp_path)
    generate(project)
    config, checklist = (project / "08-config" / n for n in ("CONFIG_RECORDS.md", "RELEASE_CHECKLIST.md"))
    human = "\n## Human Context (P8 append)\n\n- Rollback owner: the project owner\n"
    config.write_text(config.read_text().replace("{{config}}", "SQLite") + human)
    checklist.write_text(checklist.read_text() + human)
    (project / ".methodology/gate4_result.json").write_text(json.dumps(
        {"composite_score": 91.5, "quality_complete": True}))
    before = config.read_text()
    generate(project)
    assert config.read_text() == before
    assert "composite 91.5" in checklist.read_text() and "98.3" not in checklist.read_text()
    assert checklist.read_text().endswith(human)
