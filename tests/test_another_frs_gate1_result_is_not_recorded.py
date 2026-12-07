"""One FR's Gate 1 result is never recorded under another FR, and FR steps do not run at once.

Round 119 站2. taskq-retry P7 ran FR-02, FR-03 and FR-01's GATE1-DELTA together
("one at a time" was prompt text); FR-02's commit carries FR-03's result and
FR-02 recorded 100.0 where P5 and P8 on the same tree recorded 99.23.
finalize-gate read the shared `.sessi-work/gate1_result.json` and, when its fr_id
disagreed, only renamed the per-FR file — the verdict, score, manifest entry and
receipt still went to --fr-id.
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



def test_another_frs_result_is_not_recorded_under_this_fr(monkeypatch, tmp_path):
    _setup(monkeypatch, tmp_path)
    code, out = _finalize(monkeypatch, tmp_path, phase=7, cli_fr="FR-02", json_fr="FR-03")
    scores_path = tmp_path / ".methodology" / ".gate1_scores.json"
    scores = json.loads(scores_path.read_text()) if scores_path.exists() else {}
    assert code != 0, out[-400:]
    assert (scores.get("7") or {}).get("FR-02") is None, scores


def test_a_second_fr_step_waits_for_the_first(tmp_path):
    import subprocess
    import sys
    import time

    from core.atomic_io import file_lock

    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology" / "state.json").write_text('{"current_phase": 7}')
    repo = Path(__file__).resolve().parents[1]
    cmd = [sys.executable, str(repo / "harness_cli.py"), "run-fr-step", "--phase", "7",
           "--fr-id", "FR-99", "--step", "GATE1-DELTA", "--project", str(tmp_path)]
    with file_lock(tmp_path / ".sessi-work" / "run_fr_step.lock"):
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(3)
        still_waiting = proc.poll() is None
    proc.wait(timeout=120)
    assert still_waiting, "run-fr-step ran while another FR step held the project"
