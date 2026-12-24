"""Phase 7 seeds its register from the project at hand, not from one test bed.

The prompt named four risks of an early `taskq` SPEC (breaker deadlock, stale
cache …) to every project; taskq-retry's register opens with a note that its
SPEC has no such rows. It also sent the agent to `.sessi-work/issue_registry.json`,
which every advance clears, and never named the report holding 22 open findings.
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name", ["phase7-risk.js", "run-all.js"])
def test_the_prompt_reads_the_findings_and_names_no_test_bed_risk(name):
    text = (ROOT / ".claude" / "workflows" / name).read_text(encoding="utf-8")
    assert "breaker deadlock" not in text and "issue_registry.json. For each risk" not in text
    step = text[text.index("RISK_REGISTER: write "):][:900]
    assert ".methodology/bug_hunt_report.json" in step and "cites its id verbatim" in step


@pytest.mark.parametrize("name", ["phase4-testing.js", "run-all.js"])
def test_the_test_plan_reuses_the_inventorys_case_ids(name):
    """TEST_INVENTORY.yaml already numbers cases from Phase 1; numbered again from
    01, 51 of taskq-retry's TEST_PLAN ids named a different test."""
    text = (ROOT / ".claude" / "workflows" / name).read_text(encoding="utf-8")
    step = text[text.index("YOU ARE THE P4 TEST PLAN AUTHOR"):][:1600]
    assert "TEST_INVENTORY.yaml (if present)" in step and "keeps that tc_id" in step
