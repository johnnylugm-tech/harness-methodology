"""A usage limit is a transport failure, and a Gate 1 that never ran gets no fixer.

taskq-retry P7, FR-01, sessions_spawn.log 2026-12-04T15:29:34 and :41:

    subtype=success You've hit your 5-hour limit · resets 2:40am (Asia/Taipei) · out of usage credits

`_INFRA_ERROR_RE` knew "session limit" (Round 19 站1) but not this sibling, so
the dispatch was EXECUTION_ERROR. And even a correct INFRA_ERROR changes
nothing on the GATE1 path: its fix loop sends every failed evaluation to
CODE-FIX ("You are a code fixer. Gate 1 for FR-01 could not complete"), which
met the same wall, and the loop ended by recording GATE1_BLOCKED — owner
project — for code nobody had judged.

A transport failure is retried the way an S3 block is (the evaluator again,
no fixer); the retry stays, because a dropped stream is the common case and
the next dispatch usually gets through. The usage limit itself no longer
reaches that retry: it stops the step at once with exit 55
(tests/test_an_account_limit_is_not_a_fact_about_the_tree.py), so the loop
below is driven by a stream stall, the transport failure it is still for.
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
from core import agent_spawner as core_spawner  # noqa: E402
from core.agent_spawner import _classify_dispatch_error  # noqa: E402

pytestmark = [pytest.mark.core]

_LIMIT = ("subtype=success You've hit your 5-hour limit · resets 2:40am "
          "(Asia/Taipei) · out of usage credits")


@pytest.mark.parametrize("text", [
    _LIMIT,
    "subtype=success You've hit your session limit · resets 1:20pm (Asia/Taipei)",
])
def test_the_cli_limit_notices_are_transport_failures(text):
    assert _classify_dispatch_error(text) == "INFRA_ERROR"


@pytest.mark.parametrize("text", [
    "ruff: E501 line too long — line length limit exceeded",
    "test_fr05 asserts the per-key limit of 10 requests",
])
def test_a_limit_in_ordinary_failure_text_is_not(text):
    """Counterexample: the word "limit" alone does not make a transport fault."""
    assert _classify_dispatch_error(text) == "EXECUTION_ERROR"


class _Spawner:
    """Every dispatch fails the same way; the prompts are kept."""

    def __init__(self, result: dict):
        self.result = result
        self.prompts: list[str] = []

    def spawn(self, **kwargs):
        self.prompts.append(kwargs.get("prompt") or "")
        return dict(self.result)


def _project(tmp_path: Path) -> Path:
    for sub in ("03-development/tests", "03-development/src",
                "01-requirements", ".methodology"):
        (tmp_path / sub).mkdir(parents=True, exist_ok=True)
    (tmp_path / ".methodology" / "quality_manifest.json").write_text(
        json.dumps({"fr_ids": ["FR-01"]}), encoding="utf-8")
    (tmp_path / "01-requirements" / "SRS.md").write_text(
        "### FR-01: Widget\n\nMUST accept input.\n\n---\n", encoding="utf-8")
    # Gate 1's pre-flight asks for the phase's environment check to have run.
    (tmp_path / ".sessi-work").mkdir()
    (tmp_path / ".sessi-work" / "env_check_result.json").write_text("{}", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=str(tmp_path), check=True)
    return tmp_path


def _run_gate1(project: Path, spawner) -> int:
    args = argparse.Namespace(
        phase=3, fr_id="FR-01", step="GATE1", project=str(project), src_dir=None,
        dry_run=False, strict=False, srs=None, timeout=100, max_turns=30,
        max_fix_rounds=2, no_mcp=False, no_push=True, prompt_file=None,
    )
    with mock.patch.object(core_spawner, "AgentSpawner", lambda *a, **k: spawner):
        try:
            return fr_cmds.cmd_run_fr_step(args)
        except SystemExit as exc:  # pragma: no cover - defensive
            return int(exc.code or 0)


def _step_rows(project: Path) -> list[dict]:
    ledger = project / ".methodology" / "degradations.jsonl"
    rows = [json.loads(x) for x in ledger.read_text().splitlines() if x.strip()]
    return [r for r in rows if r.get("component") == "run-fr-step:GATE1"]


_STALL = "subtype=success API Error: Stream idle timeout - no chunks received"


def test_a_gate_that_never_reached_the_model_gets_no_fixer(tmp_path):
    project = _project(tmp_path)
    spawner = _Spawner({"status": "ERROR", "error_class": "INFRA_ERROR", "exit_code": 1,
                        "output": _STALL, "transport_error": _STALL})
    _run_gate1(project, spawner)
    assert len(spawner.prompts) > 1, "the evaluator is still retried"
    assert not any("code fixer" in p.lower() for p in spawner.prompts), (
        "a CODE-FIX agent was dispatched at a Gate 1 that never ran")
    owners = {r.get("owner") for r in _step_rows(project)}
    assert owners == {"infra"}, f"the block was charged to {owners}"


def test_an_evaluator_that_ran_and_failed_still_gets_a_fixer(tmp_path):
    """Counterexample: an agent-logic failure keeps the CODE-FIX route."""
    project = _project(tmp_path)
    spawner = _Spawner({"status": "ERROR", "error_class": "EXECUTION_ERROR", "exit_code": 0,
                        "output": "Commit-required step 'GATE1' returned empty commit",
                        "transport_error": ""})
    _run_gate1(project, spawner)
    assert any("fixer" in p.lower() for p in spawner.prompts[1:]), (
        "an evaluator that ran and failed no longer reaches a fixer")
