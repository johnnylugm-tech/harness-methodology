"""deferred_fixes.md is written by the framework from what it recorded, not by an agent.

Measured on taskq-retry (P4, Gate 3 exhausted 3 rounds): the recorder agent was
told to write CRG as an open `- [ ]` item only "if RC != 0". RC was 0 and it
wrote `- [ ]` anyway; D4 (100%) too. `advance-phase` exits 17 on any open item,
so two passing checks would have blocked the phase after Gate 3 passed.

The open items now come from finalize-gate's own block reasons
(.methodology/last_block.json) and verify-gate's recorded checks
(gate_verify.jsonl); a passing check gets no checkbox.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.gates import cmd_write_deferred_fixes  # noqa: E402
from cli.phase_cmds import _check_deferred_fixes_resolved  # noqa: E402
from core.quality_gate.block_reason import BlockReason, write_block_json  # noqa: E402

DEFERRED = Path(".methodology") / "deferred_fixes.md"


def _project(tmp_path: Path, *, verify: "dict | None" = None, block_gate: "int | None" = 3) -> Path:
    meth = tmp_path / ".methodology"
    meth.mkdir()
    if verify is not None:
        rows = [{"gate": 2, "checks": {"spec_coverage_rc": 1, "crg_rc": 1}},
                {"gate": 3, "checks": verify}]
        (meth / "gate_verify.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    if block_gate is not None:
        reason = BlockReason(kind="dimension_below_threshold",
                             headline="adversarial_review scored 0.0, needs 100.0 (gap 100.0)",
                             remediation="close the bug-hunt findings", items=["adversarial_review"])
        write_block_json(tmp_path, gate_num=block_gate, phase=4, fr_id=None,
                         result=SimpleNamespace(score=98.9, rounds_used=3), reasons=[reason])
    return tmp_path


def _write(project: Path) -> str:
    ns = argparse.Namespace(project=str(project), gate=3, phase=4, d4_threshold=80.0)
    assert cmd_write_deferred_fixes(ns) == 0
    return (project / DEFERRED).read_text(encoding="utf-8")


def _open(text: str) -> list[str]:
    return [ln for ln in text.splitlines() if ln.lstrip().startswith("- [ ]")]


def test_block_json_carries_the_reasons_finalize_gate_derived(tmp_path):
    project = _project(tmp_path)
    doc = json.loads((project / ".methodology" / "last_block.json").read_text())
    assert (doc["gate"], doc["phase"], doc["fr_id"], doc["score"], doc["rounds"]) == (3, 4, None, 98.9, 3)
    assert doc["reasons"][0]["kind"] == "dimension_below_threshold"
    assert doc["reasons"][0]["items"] == ["adversarial_review"]


def test_passing_checks_get_no_checkbox(tmp_path):
    text = _write(_project(tmp_path, verify={"spec_coverage_rc": 0, "crg_rc": 0}))
    opened = _open(text)
    assert len(opened) == 1 and "adversarial_review" in opened[0] and "needs 100.0" in opened[0]
    assert "D4 spec-coverage" in text and "CRG architecture" in text
    assert not any("D4" in ln or "CRG" in ln for ln in opened)


def test_a_failing_check_is_an_open_item(tmp_path):
    opened = _open(_write(_project(tmp_path, verify={"spec_coverage_rc": 1, "crg_rc": 0})))
    assert any("D4 spec-coverage" in ln and "rc=1" in ln for ln in opened)
    assert not any("CRG" in ln for ln in opened)


def test_an_unmeasured_check_is_open_not_assumed_passing(tmp_path):
    opened = _open(_write(_project(tmp_path, verify=None)))
    assert any("D4 spec-coverage" in ln and "not measured" in ln for ln in opened)
    assert any("CRG architecture" in ln and "not measured" in ln for ln in opened)


def test_a_block_record_for_another_gate_is_not_used(tmp_path):
    opened = _open(_write(_project(tmp_path, verify={"spec_coverage_rc": 0, "crg_rc": 0}, block_gate=2)))
    assert len(opened) == 1 and "no recorded block reasons" in opened[0]


def test_advance_is_blocked_only_by_the_real_items(tmp_path):
    project = _project(tmp_path, verify={"spec_coverage_rc": 0, "crg_rc": 0})
    text = _write(project)
    assert _check_deferred_fixes_resolved(project) == 17
    (project / DEFERRED).write_text(text.replace("- [ ]", "- [x]"), encoding="utf-8")
    assert _check_deferred_fixes_resolved(project) == 0


def test_a_blocked_gate_writes_the_json_beside_last_block_md(tmp_path):
    from cli.gate_cmds import _format_block_diagnostic

    (tmp_path / ".methodology").mkdir()
    dim = SimpleNamespace(name="adversarial_review", score=0.0, threshold=100.0)
    result = SimpleNamespace(score=98.9, rounds_used=3, open_critical=0, open_high=0,
                             dimensions=[dim], quality_complete=False)
    exc = SimpleNamespace(result=result, details=None)
    _format_block_diagnostic(exc, 3, 4, None, 3, tmp_path)
    assert (tmp_path / ".methodology" / "last_block.md").is_file()
    doc = json.loads((tmp_path / ".methodology" / "last_block.json").read_text())
    assert doc["gate"] == 3 and any("adversarial_review" in r["headline"] for r in doc["reasons"])


# Round 118 站9 (review #3): the ledger has one reader. A ledger it cannot use
# leaves the checks open (no measurement is not a pass) and the item says why.
def _ledger_items(tmp_path: Path, raw: bytes) -> list[str]:
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "gate_verify.jsonl").write_bytes(raw)
    return [ln for ln in _open(_write(tmp_path)) if "D4" in ln or "CRG" in ln]


def test_a_corrupt_ledger_is_named_not_called_unmeasured(tmp_path):
    good = json.dumps({"gate": 3, "checks": {"spec_coverage_rc": 0, "crg_rc": 0}})
    opened = _ledger_items(tmp_path, (good + "\n{not json\n").encode())
    assert len(opened) == 2 and all("gate_verify.jsonl line 2 is not valid JSON" in ln for ln in opened), opened


def test_an_unreadable_ledger_is_named_and_refused(tmp_path):
    from core.quality_gate.gate_verify import has_matching_pass

    opened = _ledger_items(tmp_path, b"\xff\xfe{not utf-8")
    assert len(opened) == 2 and all("gate_verify.jsonl is unreadable" in ln for ln in opened), opened
    ok, why = has_matching_pass(tmp_path, 3)
    assert ok is False and "gate_verify.jsonl is unreadable" in why
