"""An earlier phase's Gate 1 verdict carries when nothing it was taken on has moved.

Round 119 站3. advance-phase already exempted an FR whose code had not changed
since its last Gate 1 PASS, but run-fr-step's GATE1-DELTA asked for a PASS from
*this* phase, so P5/P7/P8 re-evaluated every FR: taskq-retry, 30 evaluations of
a tree whose source and tests did not change, and resume-fr-phase sent each
unchanged FR back to TDD-RED. One rule now serves both consumers, the strict
one: the source and test roots are untouched since that PASS and the harness
that judged it is the one enforcing now.
"""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from core.quality_gate import gate1_evidence as g

SRC, TESTS = "03-development/src", "03-development/tests"
JUDGE = "f" * 40


def _git(project: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=project, check=True, capture_output=True)


def _commit(project: Path, message: str) -> None:
    _git(project, "add", "-A")
    _git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", message)


def _project(tmp_path: Path, monkeypatch, *, judged_by: str = JUDGE) -> Path:
    import core.harness_provenance as provenance

    monkeypatch.setattr(provenance, "enforcer_sha", lambda: JUDGE)
    (tmp_path / SRC / "pkg").mkdir(parents=True)
    (tmp_path / TESTS).mkdir(parents=True)
    (tmp_path / SRC / "pkg" / "a.py").write_text('def f():\n    """[FR-01]"""\n    return 1\n')
    (tmp_path / TESTS / "test_fr01.py").write_text("def test_fr01_f():\n    assert True\n")
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "state.json").write_text(json.dumps({"current_phase": 7}))
    (meth / "quality_manifest.json").write_text(json.dumps(
        {"fr_ids": ["FR-01"], "gate_results": {"gate1": {"FR-01": {"quality_complete": True}}}}))
    slot = g.per_fr_result_path(tmp_path, 1, "FR-01")
    slot.parent.mkdir(parents=True)
    slot.write_text(json.dumps({"phase": 5, "fr_id": "FR-01", "quality_complete": True,
                                "verdict": "PASS", "enforcer_sha": judged_by}))
    _git(tmp_path, "init", "-q")
    _commit(tmp_path, "feat(FR-01): Gate1 PASS — score=100.0 [phase=5]")
    return tmp_path


def test_a_verdict_on_an_unmoved_tree_carries(tmp_path, monkeypatch):
    from cli.fr_step_stages import _fr_step_already_done

    project = _project(tmp_path, monkeypatch)
    (project / "RELEASE_NOTES.md").write_text("phase 6\n")
    _commit(project, "docs(P6): release notes")
    assert g.gate1_verdict_carries("FR-01", project)
    assert _fr_step_already_done("GATE1-DELTA", "FR-01", project, phase=7) is True


def test_a_source_change_does_not_carry(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    (project / SRC / "pkg" / "b.py").write_text("X = 1\n")
    _commit(project, "fix: shared helper")
    assert g.gate1_verdict_carries("FR-01", project) is None


def test_an_uncommitted_test_edit_does_not_carry(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    (project / TESTS / "test_fr01.py").write_text("def test_fr01_f():\n    assert 1\n")
    assert g.gate1_verdict_carries("FR-01", project) is None


def test_a_verdict_another_harness_took_does_not_carry(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch, judged_by="0" * 40)
    assert g.gate1_verdict_carries("FR-01", project) is None


def test_resume_does_not_send_an_unchanged_fr_back_to_tdd(tmp_path, monkeypatch, capsys):
    from cli.fr_cmds import cmd_resume_fr_phase

    project = _project(tmp_path, monkeypatch)
    cmd_resume_fr_phase(argparse.Namespace(project=str(project), phase=7))
    assert "TDD-RED" not in capsys.readouterr().out


# Round 132 站6: the phase's own exit gate edits code after the per-FR step.
def _advance_asks(project: Path, phase: int, capsys) -> bool:
    """True when advance-phase demands a per-FR receipt FR-01 does not have."""
    from cli.advance_prechecks import _precheck_per_fr_gate1_and_phase_truth

    _precheck_per_fr_gate1_and_phase_truth(["FR-01"], [], [], phase, project)
    return "Gate 1 per-FR" in capsys.readouterr().out


def _enter(project: Path, phase: int) -> None:
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=project, text=True,
                         capture_output=True, check=True).stdout.strip()
    (project / ".methodology/state.json").write_text(json.dumps(
        {"current_phase": phase, "phase_completed": {str(phase - 1): {"sha": sha}}}))
    _commit(project, f"handover: advance to Phase {phase}")


def _exit_gate_passes(project: Path, gate: int, subject: str) -> None:
    path = project / ".methodology/quality_manifest.json"
    manifest = json.loads(path.read_text())
    manifest["gate_results"][f"gate{gate}"] = {"quality_complete": True}
    path.write_text(json.dumps(manifest))
    _commit(project, subject)


def _edit(project: Path, name: str = "b.py") -> None:
    (project / SRC / "pkg" / name).write_text("X = 1\n")


def test_phase_6_has_no_per_fr_step_so_its_exit_does_not_ask_for_one(tmp_path, monkeypatch, capsys):
    project = _project(tmp_path, monkeypatch)
    _enter(project, 6)
    _edit(project)
    _exit_gate_passes(project, 4, "release(P6): Gate4 PASS score=98.3 — pipeline complete")
    assert not _advance_asks(project, 6, capsys)
    assert g.gate1_verdict_carries("FR-01", project) is None  # Phase 7 re-evaluates it


def test_a_fix_the_exit_gate_measured_does_not_reopen_a_carried_verdict(tmp_path, monkeypatch, capsys):
    project = _project(tmp_path, monkeypatch)
    _enter(project, 8)
    _edit(project)
    assert _advance_asks(project, 8, capsys)  # nothing has measured the edit
    _exit_gate_passes(project, 4, "release(P6): Gate4 PASS score=98.3 — pipeline complete")
    assert not _advance_asks(project, 8, capsys)
    _edit(project, "c.py")
    _commit(project, "fix: after the gate")
    assert _advance_asks(project, 8, capsys)


def test_a_verdict_already_stale_on_entry_is_not_covered_by_the_exit_gate(tmp_path, monkeypatch, capsys):
    project = _project(tmp_path, monkeypatch)
    _edit(project)
    _commit(project, "fix: another FR, last phase")
    _enter(project, 8)
    _exit_gate_passes(project, 4, "release(P6): Gate4 PASS score=98.3 — pipeline complete")
    assert _advance_asks(project, 8, capsys)
