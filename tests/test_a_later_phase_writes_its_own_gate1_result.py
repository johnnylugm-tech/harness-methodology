"""A later phase's Gate 1 PASS is written to the FR's own result, and a receipt over an older one is a finding.

Round 119 站1. finalize-gate's per-FR writer refused to overwrite any PASS, so
`gate_results/gate1/FR-xx.json` stayed at its Phase 3 result for the rest of the
run (taskq-retry, taskq-open, taskq-final: 10/10 `phase: 3`) and every later
receipt digested that file — taskq-retry FR-02's P3..P8 receipts carry one sha.
The verifier skipped any phase mismatch, so nothing said so.
"""
from __future__ import annotations

import io
import json
from pathlib import Path

import harness_cli as _hc  # noqa: F401  entry-first before cli imports
from harness_cli import cmd_finalize_gate

_DIMS = ["linting", "type_safety", "test_coverage", "architecture_constraints"]


def _setup(monkeypatch, tmp_path: Path) -> None:
    import yaml

    import core.quality_gate.gate_thresholds as _gt

    meth = tmp_path / ".methodology"
    meth.mkdir(parents=True, exist_ok=True)
    (meth / "quality_manifest.json").write_text(json.dumps(
        {"fr_ids": ["FR-01", "FR-02", "FR-03"], "gate_results": {"gate1": {}}}))
    cfg = tmp_path / "g1.yaml"
    cfg.write_text(yaml.dump({"gate": 1, "dimensions": [
        {"name": n, "threshold": 80, "weight": 0.25} for n in _DIMS]}))
    monkeypatch.setattr(_gt, "gate_config_path", lambda g: cfg)


def _finalize(monkeypatch, tmp_path: Path, *, phase: int, cli_fr: str, json_fr: str,
              score: float = 100.0):
    """Drive the real finalize-gate with the agent's result file for *json_fr*."""
    sessi = tmp_path / ".sessi-work"
    (sessi / "sentinels").mkdir(parents=True, exist_ok=True)
    breakdown = {n: {"score": min(100.0, score + i), "threshold": 80, "score_source": "framework"}
                 for i, n in enumerate(_DIMS)}
    (sessi / "gate1_result.json").write_text(json.dumps({
        "gate": 1, "phase": phase, "fr_id": json_fr, "score": score,
        "quality_complete": True, "open_critical_count": 0, "open_high_count": 0,
        "breakdown": breakdown}))
    (sessi / "sentinels" / f"g1_p{phase}_{cli_fr.lower().replace('-', '')}.flag").write_text("t")
    (tmp_path / ".methodology" / "state.json").write_text(
        json.dumps({"state": "ACTIVE", "current_phase": phase}))

    class Args:
        pass
    a = Args()
    a.gate = 1  # type: ignore[attr-defined]
    a.phase = phase  # type: ignore[attr-defined]
    a.project = str(tmp_path)  # type: ignore[attr-defined]
    a.fr_id = cli_fr  # type: ignore[attr-defined]
    a.force = False  # type: ignore[attr-defined]
    a.no_git = True  # type: ignore[attr-defined]
    out = io.StringIO()
    monkeypatch.setattr("sys.stdout", out)
    try:
        code = cmd_finalize_gate(a)  # type: ignore[arg-type]
    except SystemExit as exc:
        code = exc.code
    return code, out.getvalue()


def _slot(tmp_path: Path) -> dict:
    return json.loads((tmp_path / ".methodology/gate_results/gate1/FR-01.json").read_text())


def test_a_later_phase_pass_is_written(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    assert _finalize(monkeypatch, tmp_path, phase=3, cli_fr="FR-01", json_fr="FR-01")[0] == 0
    code, out = _finalize(monkeypatch, tmp_path, phase=5, cli_fr="FR-01", json_fr="FR-01", score=95.0)
    assert code == 0, out
    assert _slot(tmp_path)["phase"] == 5


def test_a_same_phase_pass_is_not_overwritten(monkeypatch, tmp_path):
    """Counterexample: the guard's own case — a second run in the same phase."""
    _setup(monkeypatch, tmp_path)
    _finalize(monkeypatch, tmp_path, phase=5, cli_fr="FR-01", json_fr="FR-01", score=100.0)
    _finalize(monkeypatch, tmp_path, phase=5, cli_fr="FR-01", json_fr="FR-01", score=91.0)
    assert _slot(tmp_path)["composite_score"] == 100.0


def test_a_schema3_receipt_over_an_older_phases_result_is_a_finding(monkeypatch, tmp_path):
    from core.quality_gate import gate1_evidence

    _setup(monkeypatch, tmp_path)
    assert _finalize(monkeypatch, tmp_path, phase=3, cli_fr="FR-01", json_fr="FR-01")[0] == 0
    sentinels = tmp_path / ".sessi-work" / "sentinels"
    p3 = next(sentinels.glob("g1_p3_*.finalized"))
    receipt = json.loads(p3.read_text())
    receipt["phase"] = 5
    (sentinels / p3.name.replace("g1_p3_", "g1_p5_")).write_text(json.dumps(receipt))
    gate1_evidence.record_gate_timestamp(tmp_path, 5, 1, "FR-01")
    problems = gate1_evidence.verify_finalize_evidence(tmp_path, 1, 5, "FR-01")
    assert any("still holds the phase 3 result" in p for p in problems), problems
