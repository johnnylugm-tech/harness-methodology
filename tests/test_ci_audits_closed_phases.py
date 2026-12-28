"""The structure audit asks for the documents of closed phases only.

It runs on every push, and the advance commit moves current_phase before the
new phase has written a line: every push was red until its last document.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.project_cmds import cmd_audit_structure


def _dimensions(tmp_path: Path, phase: "int | None", capsys) -> dict:
    (tmp_path / ".methodology").mkdir(exist_ok=True)
    if phase is not None:
        (tmp_path / ".methodology/state.json").write_text(json.dumps({"current_phase": phase}))
    req = tmp_path / "01-requirements"
    req.mkdir(exist_ok=True)
    cmd_audit_structure(argparse.Namespace(project=str(tmp_path), json=True, output=None))
    out = capsys.readouterr().out
    return out


def test_the_phase_in_progress_is_not_asked_for(tmp_path, capsys):
    out = _dimensions(tmp_path, 2, capsys)
    assert "02-architecture" not in out


def test_a_closed_phase_with_a_missing_document_still_fails(tmp_path, capsys):
    out = _dimensions(tmp_path, 3, capsys)
    assert "02-architecture" in out


def test_without_a_recorded_phase_everything_up_to_8_is_asked_for(tmp_path, capsys):
    out = _dimensions(tmp_path, None, capsys)
    assert "08-config" in out and "09-maintenance" not in out
