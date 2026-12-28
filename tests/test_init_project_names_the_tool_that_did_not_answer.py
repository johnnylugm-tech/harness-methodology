"""init-project that fails on a tool says which one.

On taskq-cool it exited 1 after "pip steps: …" with no reason printed: mypy's
cold start had outlasted the probe, and only the import list was ever shown.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli import project_cmds
from scripts.bootstrap_env import BootstrapReport


def test_the_silent_tool_is_named(tmp_path, monkeypatch, capsys):
    report = BootstrapReport(python=Path("/x/python"))
    report.still_missing_tools = ["mypy"]
    monkeypatch.setattr(project_cmds, "bootstrap_project_env", lambda _p: report)
    gh = tmp_path / "bin" / "gh"  # not logged in, so no branch-protection offer
    gh.parent.mkdir()
    gh.write_text("#!/bin/sh\nexit 1\n")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", f"{gh.parent}:{os.environ['PATH']}")
    (tmp_path / "harness_cli.py").write_text("")
    args = harness_cli.build_parser().parse_args(["init-project", "--project", str(tmp_path)])
    assert isinstance(args, argparse.Namespace)
    assert project_cmds.cmd_init_project(args) == 1
    assert "not answering `--version` after the install: mypy" in capsys.readouterr().out
