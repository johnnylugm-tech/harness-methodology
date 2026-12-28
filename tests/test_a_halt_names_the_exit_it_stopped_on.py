"""A halt that gives no exit code takes the one its command just left behind.

The CLI knew every exit code and the ledger got it only through an agent's
prose, so taskq-cool's advance and milestone halts are owned by "unknown".
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

import harness_cli
from cli.report_cmds import STEP_COMMAND
from core.fault_owner import OWNER_BY_EXIT, Owner
from core.heartbeat import last_failed_exit, record_heartbeat


def _project(tmp_path: Path, phase: int = 3) -> Path:
    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology/state.json").write_text(json.dumps({"current_phase": phase}))
    return tmp_path


def _block(project: Path, *extra: str) -> dict:
    argv = ["record-block", "--project", str(project), "--phase", "3",
            "--step", "milestone", "--message", "did not pass", *extra]
    harness_cli._dispatch(harness_cli.build_parser().parse_args(argv), argv)
    return json.loads((project / ".methodology/workflow_blocks.jsonl").read_text().splitlines()[-1])


def test_the_failed_commands_exit_names_the_owner(tmp_path):
    project = _project(tmp_path)
    rc = next(r for r, o in OWNER_BY_EXIT.items() if o == Owner.PROJECT)
    record_heartbeat(project, "push-milestone", rc)
    record_heartbeat(project, "env-check", 0)  # a later command does not erase it
    row = _block(project)
    assert (row["exit_code"], row["owner"]) == (rc, Owner.PROJECT)


def test_a_command_that_has_since_passed_or_belongs_to_another_phase_says_nothing(tmp_path):
    project = _project(tmp_path)
    record_heartbeat(project, "push-milestone", 31)
    record_heartbeat(project, "push-milestone", 0)
    assert last_failed_exit(project, "push-milestone", 3) is None
    record_heartbeat(project, "push-milestone", 31)
    assert last_failed_exit(project, "push-milestone", 4) is None


def test_a_stated_owner_wins(tmp_path):
    project = _project(tmp_path)
    record_heartbeat(project, "push-milestone", 31)
    assert _block(project, "--owner", "infra")["owner"] == "infra"


@pytest.mark.parametrize("command", sorted(set(STEP_COMMAND.values())))
def test_every_named_command_exists(command):
    sub = next(a for a in harness_cli.build_parser()._actions
               if isinstance(a, argparse._SubParsersAction))
    assert command in sub.choices


def test_the_cli_itself_leaves_the_exit_behind(tmp_path):
    project = _project(tmp_path)
    argv = ["gate4-tag", "--project", str(project)]
    assert harness_cli._dispatch(harness_cli.build_parser().parse_args(argv), argv) == 1
    assert last_failed_exit(project, "gate4-tag", 3) == 1
