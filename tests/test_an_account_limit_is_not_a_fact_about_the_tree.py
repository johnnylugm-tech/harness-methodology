"""An account usage limit lifts on its own clock, not when the tree changes.

taskq-open FR-04 TDD-RED, 2026-10-04 (sessions_spawn.log, degradations.jsonl):

    13:45:59 / 13:46:01  INFRA_ERROR  "You've hit your session limit · resets 4:20pm (Asia/Taipei)"
    13:46:04             dispatch refused — identical failure already recorded
    16:21:03 / 16:21:06  dispatch refused — identical failure already recorded

The two 16:21 refusals came after the stated reset, and told the operator
"Nothing has changed since those attempts". Round 41 站3's refusal rests on an
identical prompt against an identical tree producing an identical answer; a
usage window is the one transport failure that premise does not cover.

Nor is it an FR outcome. The workflow's wrapper agent was still running at
13:46:04, so what it receives is run-fr-step's exit code: 36 parked the FR,
and a plain 1/2 would have recorded a Gate 1 FAIL for code nobody judged. It
gets EX_FR_STEP_ACCOUNT_LIMIT, which the workflow turns into its existing
`session_limit_blocked` halt ("resume after quota reset").

The step here is TDD-IMPROVE (no TEST_SPEC pre-flight to stage); the refusal
is keyed on (FR, step, tree, signature), so the step is immaterial.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from unittest import mock

import pytest

import harness_cli  # noqa: F401  entry-first load order
import cli.fr_cmds as fr_cmds  # noqa: E402
from cli.exit_codes import EX_FR_STEP_ACCOUNT_LIMIT, EX_STEP_REPEATED_FAILURE  # noqa: E402
from core import agent_spawner as core_spawner  # noqa: E402

pytestmark = [pytest.mark.core]

_LIMIT = "subtype=success You've hit your session limit · resets 4:20pm (Asia/Taipei)"
_IDLE = "subtype=success API Error: Stream idle timeout - no chunks received"


class _Fails:
    def __init__(self, text: str):
        self.text = text
        self.calls = 0

    def spawn(self, **kwargs):
        self.calls += 1
        return {"status": "ERROR", "error_class": "INFRA_ERROR", "exit_code": 1,
                "output": self.text, "transport_error": self.text}


def _project(tmp_path: Path) -> Path:
    for sub in ("03-development/tests", "03-development/src",
                "01-requirements", ".methodology"):
        (tmp_path / sub).mkdir(parents=True, exist_ok=True)
    (tmp_path / ".methodology" / "quality_manifest.json").write_text(
        json.dumps({"fr_ids": ["FR-04"]}), encoding="utf-8")
    (tmp_path / "01-requirements" / "SRS.md").write_text(
        "### FR-04: Widget\n\nMUST accept input.\n\n---\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(tmp_path), check=True)
    return tmp_path


def _run(project: Path, spawner) -> int:
    args = argparse.Namespace(
        phase=3, fr_id="FR-04", step="TDD-IMPROVE", project=str(project), src_dir=None,
        dry_run=False, strict=False, srs=None, timeout=100, max_turns=30,
        max_fix_rounds=3, no_mcp=False, no_push=True, prompt_file=None,
    )
    with mock.patch.object(core_spawner, "AgentSpawner", lambda *a, **k: spawner):
        try:
            return fr_cmds.cmd_run_fr_step(args)
        except SystemExit as exc:  # pragma: no cover - defensive
            return int(exc.code or 0)


class _GateThenLimit:
    """GATE1 runs and fails on its merits; the fixer meets the limit."""

    def __init__(self):
        self.prompts: list[str] = []

    def spawn(self, **kwargs):
        self.prompts.append(kwargs.get("prompt") or "")
        if len(self.prompts) == 1:
            return {"status": "ERROR", "error_class": "EXECUTION_ERROR", "exit_code": 0,
                    "output": "Commit-required step 'GATE1' returned empty commit",
                    "transport_error": ""}
        return {"status": "ERROR", "error_class": "INFRA_ERROR", "exit_code": 1,
                "output": _LIMIT, "transport_error": _LIMIT}


def _gate1_project(tmp_path: Path) -> Path:
    project = _project(tmp_path)
    (project / ".sessi-work").mkdir()
    (project / ".sessi-work" / "env_check_result.json").write_text("{}", encoding="utf-8")
    return project


def _run_gate1(project: Path, spawner) -> int:
    args = argparse.Namespace(
        phase=3, fr_id="FR-04", step="GATE1", project=str(project), src_dir=None,
        dry_run=False, strict=False, srs=None, timeout=100, max_turns=30,
        max_fix_rounds=2, no_mcp=False, no_push=True, prompt_file=None,
    )
    with mock.patch.object(core_spawner, "AgentSpawner", lambda *a, **k: spawner):
        try:
            return fr_cmds.cmd_run_fr_step(args)
        except SystemExit as exc:  # pragma: no cover - defensive
            return int(exc.code or 0)


def test_the_limit_stops_the_step_with_its_own_code(tmp_path):
    project = _project(tmp_path)
    spawner = _Fails(_LIMIT)
    assert _run(project, spawner) == EX_FR_STEP_ACCOUNT_LIMIT
    assert spawner.calls == 1, "a retry was spent against the same wall"


def test_a_step_that_hit_the_usage_limit_is_tried_again_after_the_reset(tmp_path):
    project = _project(tmp_path)
    _run(project, _Fails(_LIMIT))
    _run(project, _Fails(_LIMIT))
    after_reset = _Fails(_LIMIT)
    rc = _run(project, after_reset)
    assert after_reset.calls == 1 and rc != EX_STEP_REPEATED_FAILURE, (
        "a usage limit was read as a fact about the unchanged tree and refused")


def test_a_gate1_dispatch_that_meets_the_limit_stops_too(tmp_path):
    project = _gate1_project(tmp_path)
    spawner = _Fails(_LIMIT)
    assert _run_gate1(project, spawner) == EX_FR_STEP_ACCOUNT_LIMIT
    assert spawner.calls == 1


def test_a_fixer_that_meets_the_limit_stops_the_loop(tmp_path):
    project = _gate1_project(tmp_path)
    spawner = _GateThenLimit()
    assert _run_gate1(project, spawner) == EX_FR_STEP_ACCOUNT_LIMIT
    assert len(spawner.prompts) == 2, "the loop went on after the fixer met the limit"


def test_the_limit_failure_is_on_the_ledger_as_infra(tmp_path):
    project = _project(tmp_path)
    _run(project, _Fails(_LIMIT))
    rows = [json.loads(x) for x in (project / ".methodology" / "degradations.jsonl")
            .read_text().splitlines() if x.strip()]
    mine = [r for r in rows if r.get("component") == "run-fr-step:TDD-IMPROVE"]
    assert mine and all(r.get("owner") == "infra" for r in mine)
    assert any(r.get("what") == "account usage limit reached" for r in mine)


def test_a_repeated_stream_stall_is_still_refused(tmp_path):
    """Counterexample: the failure Round 41 站3 was built for keeps its stop."""
    project = _project(tmp_path)
    _run(project, _Fails(_IDLE))
    again = _Fails(_IDLE)
    assert _run(project, again) == EX_STEP_REPEATED_FAILURE and again.calls == 0


def test_an_agent_that_writes_about_limits_is_not_stopped(tmp_path):
    """Counterexample: the notice is read from the transport, not the reply."""
    project = _project(tmp_path)
    spawner = _Fails("")
    spawner.text = ""
    def spawn(**kwargs):
        spawner.calls += 1
        return {"status": "ERROR", "error_class": "EXECUTION_ERROR", "exit_code": 0,
                "output": "FR-04 enforces the per-key session limit; you've hit your quota",
                "transport_error": ""}
    spawner.spawn = spawn
    assert _run(project, spawner) != EX_FR_STEP_ACCOUNT_LIMIT
