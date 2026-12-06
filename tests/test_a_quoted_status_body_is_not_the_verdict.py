"""A JSON body the agent quotes is not the reply's verdict.

taskq-retry P7, FR-09 (health checks), sessions_spawn.log 2026-12-06T11:18:28:
the Gate 1 evaluator replied

    {"status": "DONE", "gate_score": 100.0, "pass": true, ..., "commit": "028c004", ...}

and then described its run in prose, quoting what `/healthz` returns —
`{"status": "ok"}` (03-development/src/taskq_api/api/routes_health.py:16).
`_extract_inner_result_json` kept the LAST dict carrying a `status`, so the
health body became the verdict: `Commit-required step 'GATE1-DELTA' returned
empty commit (status='OK')`, EXECUTION_ERROR, for a step whose commit 028c004
is in git.

Every `[OUTPUT FORMAT]` in cli/fr_prompts/ asks for `commit` and `summary`
beside `status`; a dict that carries them is the reply's own verdict.
"""

from __future__ import annotations

import pytest

from core.agent_spawner import _extract_inner_result_json, _validate_inner_json

pytestmark = [pytest.mark.core]

_VERDICT = ('{"status": "DONE", "gate_score": 100.0, "pass": true, "failing_dims": [], '
            '"commit": "028c004", "summary": "FR-09 Gate1 PASS 100; all dims 100, 8/8 tests"}')


def test_the_verdict_wins_over_a_status_body_quoted_after_it():
    reply = (_VERDICT + "\n\nFR-09 passed Gate 1 with a score of 100.0.\n"
             "- `/healthz` returns `{\"status\": \"ok\"}` with 200.\n")
    assert _extract_inner_result_json(reply)["commit"] == "028c004"
    assert _validate_inner_json({"result": reply}, "GATE1-DELTA") is None


def test_a_bare_status_reply_is_still_read():
    """Counterexample: no dict carries the contract fields — the old rule holds,
    so an unattended no-op is still caught."""
    reply = 'Nothing left here.\n{"status": "NOTHING_TO_DO"}'
    out = _validate_inner_json({"result": reply}, "TDD-GREEN")
    assert out is not None and out["error_class"] == "EXECUTION_ERROR"


def test_the_last_verdict_still_wins_over_an_earlier_one():
    """Counterexample: the agent quotes the prompt's example verdict first."""
    reply = ('The format is {"status": "DONE", "commit": "<hash>", "summary": "..."}.\n'
             + _VERDICT)
    assert _extract_inner_result_json(reply)["commit"] == "028c004"


def test_a_reported_blocker_is_still_a_blocker():
    reply = ('{"status": "PRECONDITION_BLOCKED", "commit": null, "summary": "RED is not red"}'
             '\nThe API answers {"status": "ok"}.')
    out = _validate_inner_json({"result": reply}, "TDD-IMPROVE")
    assert out is not None and out["error_class"] == "INFRA"
