"""The last dict whose status the prompts ask for is the reply, with or without `commit`/`summary`.

Round 118 review F4. f877108f preferred any dict carrying `commit` or `summary`.
A Gate 1 STOP RULE reply (`Report status INFRA_BLOCKED with the verbatim
[BLOCKED] message`) carries neither, so the [OUTPUT FORMAT] example the agent
echoed before it won: a precondition block read as DONE, and a CODE-FIX was
sent at healthy code.
"""

from __future__ import annotations

import pytest

from core.agent_spawner import _extract_inner_result_json, _validate_inner_json

pytestmark = [pytest.mark.core]

_EXAMPLE = '{"status": "DONE", "gate_score": 0, "pass": false, "commit": "<hash>", "summary": "..."}'


def test_a_blocked_reply_after_the_echoed_example_is_the_reply():
    reply = ("The format is " + _EXAMPLE + ".\nrun-gate printed [BLOCKED].\n"
             '{"status": "INFRA_BLOCKED", "message": "[BLOCKED] SAB phantom module app.x"}')
    assert _extract_inner_result_json(reply)["status"] == "INFRA_BLOCKED"
    out = _validate_inner_json({"result": reply}, "GATE1")
    assert out is not None and out["error_class"] == "INFRA"


def test_a_no_op_reply_after_the_echoed_example_is_the_reply():
    reply = "Format: " + _EXAMPLE + '\n{"status": "NOTHING_TO_DO"}'
    out = _validate_inner_json({"result": reply}, "TDD-GREEN")
    assert out is not None and out["inner_status"] == "NOTHING_TO_DO"


def test_a_quoted_project_body_spelled_like_a_status_does_not_win():
    """Counterexample: a task body `{"status": "done"}` is not the prompts' `DONE`."""
    reply = ('{"status": "DONE", "commit": "028c004", "summary": "FR-03 green"}\n'
             'The queue now answers {"status": "done", "summary": "3 tasks"}.')
    assert _extract_inner_result_json(reply)["commit"] == "028c004"


def test_a_status_that_is_not_a_string_is_skipped_not_raised():
    reply = '{"status": {"code": 1}}\n{"status": "DONE", "commit": "abc1234", "summary": "s"}'
    assert _extract_inner_result_json(reply)["commit"] == "abc1234"


# Round 118 站9 (review #1 on bdfcc4e8): a bare `DONE` has no fields to tell it
# from one the agent quotes, so it is the reply only with `commit`/`summary`.
def test_a_bare_done_quoted_after_the_verdict_does_not_replace_it():
    reply = ('{"status": "DONE", "commit": "abc1234", "summary": "FR-03 green"}\n'
             'The format asked for {"status": "DONE"}.')
    assert _extract_inner_result_json(reply)["commit"] == "abc1234"
    assert _validate_inner_json({"result": reply}, "TDD-GREEN") is None


def test_a_bare_done_alone_is_still_an_empty_commit():
    """Counterexample: with nothing else to read, a bare DONE is still the reply."""
    out = _validate_inner_json({"result": 'ok {"status": "DONE"}'}, "TDD-GREEN")
    assert out is not None and "returned empty commit" in out["output"]
