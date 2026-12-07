"""A finished run's halts are in the run report, with the harness-change evidence beside them.

Round 119 站4. `run-report` listed only OPEN halts, and a run that reaches
phase 9 has none: taskq-retry stopped 15 times, ten of its halts passed only on
a newer harness (Round 114 站4's `harness_changed`, written and never read),
and its report said `open: 0, by_owner: {}`. The owner each halt recorded is
shown, not rewritten (Round 48).
"""
from __future__ import annotations

import argparse
import json

from cli.report_cmds import cmd_run_report


def test_a_resolved_halt_and_its_harness_change_are_reported(tmp_path, capsys):
    meth = tmp_path / ".methodology"
    meth.mkdir()
    rows = [
        {"ts": 1.0, "signature": "sha256:a", "phase": 4, "step": "advance", "owner": "unknown",
         "exit_code": None, "message": "Advance did not PASS", "resolved": False,
         "enforcer_sha": "old"},
        {"ts": 2.0, "signature": "sha256:a", "resolved": True, "resolution": "phase 4 completed",
         "enforcer_at_block": "old", "enforcer_at_resolution": "new", "harness_changed": True},
    ]
    (meth / "workflow_blocks.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    cmd_run_report(argparse.Namespace(project=str(tmp_path), json=True))
    blocks = json.loads(capsys.readouterr().out)["workflow_blocks"]
    assert blocks["open"] == 0
    assert blocks["resolved_after_harness_change"] == 1
    assert blocks["resolved"][0]["step"] == "advance"
    assert blocks["resolved"][0]["owner"] == "unknown"


def test_the_human_report_names_the_count(tmp_path, capsys):
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "workflow_blocks.jsonl").write_text(json.dumps(
        {"ts": 1.0, "signature": "sha256:b", "phase": 3, "step": "gate", "owner": "project",
         "message": "x", "resolved": False}) + "\n")
    cmd_run_report(argparse.Namespace(project=str(tmp_path), json=False))
    assert "resolved: 0 (passed only after a harness change: 0)" in capsys.readouterr().out
