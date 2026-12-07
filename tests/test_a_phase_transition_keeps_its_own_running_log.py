"""A phase transition keeps .sessi-work/tmp, including the log advance-phase itself is writing.

Round 119 站7. 站6 moved P3's backgrounded advance log into
.sessi-work/tmp/advance_r<N>.log, and advance-phase's FSM transition deleted the
whole of .sessi-work (backing up and restoring only sentinels/), so the log was
unlinked under its writer and the agent's `cat` found nothing: the [BLOCKED]
text of a failed handover commit, the doctor output, everything after the
transition. The cleanup now runs in place and keeps `sentinels/` and `tmp/`.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]


def _project(tmp_path: Path) -> Path:
    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology" / "state.json").write_text(
        '{"current_phase": 3, "state": "RUNNING"}')
    work = tmp_path / ".sessi-work"
    (work / "sentinels").mkdir(parents=True)
    (work / "sentinels" / "g1_p3_fr01.flag").write_text("t")
    (work / "tmp").mkdir()
    (work / "tmp" / "gate1_FR-01.log").write_text("RC=0\n")
    (work / "gate1_result.json").write_text("{}")
    (work / "round_1").mkdir()
    (work / "round_1" / "r.json").write_text("{}")
    return tmp_path


def test_the_running_advance_log_survives_the_transition(tmp_path):
    project = _project(tmp_path)
    log = project / ".sessi-work" / "tmp" / "advance_r1.log"
    code = (
        "import argparse\n"
        "from pathlib import Path\n"
        "from cli import advance_steps\n"
        "print('LINE 1: before cleanup', flush=True)\n"
        "advance_steps._advance_step_run_fsm_transition("
        f"argparse.Namespace(completed_phase=3), None, None, Path({str(project)!r}))\n"
        "print('LINE 2: after cleanup', flush=True)\n"
    )
    with log.open("w") as out:
        subprocess.run([sys.executable, "-c", code], cwd=_REPO, stdout=out,
                       stderr=subprocess.STDOUT, check=True)
    text = log.read_text()
    assert "LINE 1: before cleanup" in text and "LINE 2: after cleanup" in text, text


def test_stale_results_go_and_sentinels_and_tmp_stay(tmp_path):
    from cli import advance_steps

    project = _project(tmp_path)
    advance_steps._advance_step_run_fsm_transition(
        argparse.Namespace(completed_phase=3), None, None, project)
    work = project / ".sessi-work"
    assert not (work / "gate1_result.json").exists()
    assert not (work / "round_1").exists()
    assert (work / "sentinels" / "g1_p3_fr01.flag").exists()
    assert (work / "tmp" / "gate1_FR-01.log").read_text() == "RC=0\n"
