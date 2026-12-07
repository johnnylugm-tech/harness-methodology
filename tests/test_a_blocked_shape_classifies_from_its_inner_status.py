"""A precondition blocker classifies from the signal, not from the verdict.

`infra_precondition_blocked` read only `error_class`. The corpus strips that
field on purpose (a replayed verdict would hide every registry fix), and since
Round 41 an entry carrying `transport_error` is re-derived from that field
alone — empty for a blocked step, because the model was reached and answered.
So every blocked shape exported since then read UNCLASSIFIED: 11 of
taskq-retry's 22, 114 of 127 unclassified shapes across 22 local projects.
`inner_status`, which the verdict was made from, was in the corpus all along.
"""

from __future__ import annotations

import pytest

from core.failure_modes import classify_entry

pytestmark = [pytest.mark.core]

_BLOCKED = ("Sub-agent reported inner status 'INFRA_BLOCKED': the step could not "
            "run because a precondition failed. Verbatim sub-agent reply follows —")


@pytest.mark.parametrize("inner", ["INFRA_BLOCKED", "PRECONDITION_BLOCKED"])
def test_an_exported_blocked_shape_is_a_precondition_block(inner):
    shape = {"role": "developer", "status": "ERROR", "inner_status": inner,
             "transport_error": "", "regression_flags": {},
             "error_output": _BLOCKED.replace("INFRA_BLOCKED", inner)}
    assert classify_entry(shape)["mode_id"] == "infra_precondition_blocked"


def test_a_missing_commit_with_a_plain_inner_status_is_not():
    """Counterexample: the rule sits ahead of the missing-commit rule."""
    shape = {"role": "developer", "status": "ERROR", "inner_status": "OK",
             "transport_error": "", "regression_flags": {},
             "error_output": "Commit-required step 'GATE1-DELTA' returned empty commit (status='OK')"}
    assert classify_entry(shape)["mode_id"] == "commit_required_step_no_commit"


def test_the_schema_retry_cap_is_a_specification_failure():
    shape = {"role": "hunt-0-0-confirm", "status": "ERROR",
             "error_output": "TelemetrySafeError: agent({schema}): StructuredOutput retry cap (5) "
                             "exceeded — 5 failed calls with no valid output"}
    out = classify_entry(shape)
    assert (out["mode_id"], out["mast_category"]) == (
        "structured_output_schema_violation", "specification")


@pytest.mark.parametrize("text", [
    "subtype=success API Error: Response stalled mid-stream. The response above may be incomplete.",
    "Error: agent stalled on all 6 attempts (no progress for 180000ms each)",
    '[claude-code:unrecognized_model] {"model":"MiniMax-M3[1m]","query_source":"sdk"}',
])
def test_the_runtime_stall_and_model_notices_are_transport(text):
    assert classify_entry({"status": "ERROR", "error_output": text})["mode_id"] == "infra_error_transient"


@pytest.mark.parametrize("text", [
    "The worker stalled while the agent wrote the retry model — see FR-03.",
    "schema says StructuredOutput is optional",
])
def test_ordinary_text_about_stalls_and_models_is_not(text):
    """Counterexample: the words, not the notices."""
    assert classify_entry({"status": "ERROR", "error_output": text})["mode_id"] == "UNCLASSIFIED"
