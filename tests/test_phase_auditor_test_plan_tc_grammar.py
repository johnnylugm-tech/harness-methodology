"""Regression: C5's TEST_PLAN depth check must read the framework's own tc_id
grammar, and count test cases rather than mentions.

Bug: `_check_test_plan_depth` counted `re.findall(r"TC-\\d+", content)`. That
pattern only knows the `TC-01` shape of templates/TEST_PLAN.md; the canonical
tc_id the framework itself prescribes (templates/TEST_INVENTORY.yaml:
`TC-FR01-01`, `TC-N09-01`) never matches it. taskq-retry's TEST_PLAN carries
231 canonical IDs and was reported CRITICAL "only has 0 TC(s)", blocking P4
advance. The four corpus projects that did get past P4 with canonical IDs
(taskq-final, -super, -new, taskq) each carry exactly three hand-added alias
rows (`TC-1 / TC-2 / TC-3`) — the regex was being satisfied, not the check.

Fix: match `TC-` + optional uppercase prefix + digits + optional `-segment`s,
and count unique IDs, so one case mentioned four times is one case and a
placeholder (`TC-FRxx-nn`, `TC-ID`) is none.
"""
from __future__ import annotations

from scripts.phase_auditor import PhaseAuditor
from tests.test_phase_auditor_fr_coverage_regex import FakeFetcher


def _c5_test_plan(plan: str):
    auditor = PhaseAuditor(FakeFetcher({  # type: ignore[arg-type]
        "04-testing/TEST_PLAN.md": plan,
        "04-testing/TEST_RESULTS.md": "results",
    }), phase=4)
    auditor._check_test_plan_depth()
    return [f for f in auditor.result.findings if f.check_id == "C5"][0]


def test_canonical_tc_ids_are_counted():
    finding = _c5_test_plan(
        "| TC-FR01-01 | positive |\n| TC-FR01-02 | negative |\n| `TC-N09-01` | nfr |\n")
    assert finding.severity == "PASS", finding.title
    assert "3 test case" in finding.title


def test_the_template_tc_ids_still_count():
    finding = _c5_test_plan("| TC-01 | a |\n| TC-02 | b |\n| TC-03 | c |\n")
    assert finding.severity == "PASS", finding.title


def test_one_case_mentioned_many_times_is_one_case():
    finding = _c5_test_plan("TC-01 covers it. See TC-01. TC-01 again. TC-01.")
    assert finding.severity != "PASS", finding.title


def test_placeholders_are_not_test_cases():
    finding = _c5_test_plan("ID format: TC-FRxx-nn, TC-ID, TC-XX, TC-XX-NNa")
    assert finding.severity == "CRITICAL", finding.title
