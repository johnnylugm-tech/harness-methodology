"""A recorded bug hunt is reused while it still describes the code; a hunt in
progress keeps every pair it finished.

Measured on taskq-retry (P4): a complete hunt was recorded (53 findings), the
run then crashed one step later, and the next launch re-ran all 88 hunters
(~250M tokens) on unchanged code — twice, each time dying on the 5-hour usage
window before anything reached disk. The report carried only HEAD's sha, which
moves on any commit, so nothing could say "this hunt was run on this code".

R1  record-bug-hunt stores what it hunted (file hashes + target-set digest).
R2  bug-hunt-current: current while every hunted file is unchanged or changed
    only by the report's own fix commits; anything else is stale.
C1  record-bug-hunt --pair checkpoints one (target, lens) pair; bug-hunt-pairs
    lists which pairs are done for the content on disk now.
C2  --assemble-pairs writes the report from the checkpoints, ids assigned in
    dispatch order exactly as the workflow assigned them.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.hunt import (  # noqa: E402
    cmd_bug_hunt_current,
    cmd_bug_hunt_pairs,
    cmd_record_bug_hunt,
)

SRC = "03-development/src/app"


def _git(project: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=project, check=True,
                          capture_output=True, text=True).stdout.strip()


def _project(tmp_path: Path) -> Path:
    src = tmp_path / SRC
    src.mkdir(parents=True)
    (src / "auth.py").write_text("def check():\n    return True\n", encoding="utf-8")
    (src / "cli.py").write_text("x = 1\n", encoding="utf-8")
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "state.json").write_text(json.dumps({"current_phase": 4, "language": "python"}))
    (meth / "bug_hunt_targets.json").write_text(json.dumps({
        "generated_at": "2026-11-01T00:00:00+00:00", "git_sha": "x",
        "high_risk": [{"path": f"{SRC}/auth.py", "name": "auth", "reasons": ["declared"]}],
        "standard": [{"path": f"{SRC}/cli.py", "name": "cli"}],
        "threat_model": [{"threat_id": "T-01", "category": "spoofing", "path": f"{SRC}/auth.py",
                          "description": "forged key", "mitigation": "hmac"}],
    }))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
    _git(tmp_path, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")
    return tmp_path


def _row(module: str, *, lens: str = "correctness", confirmed: bool = False,
         severity: str = "medium", file: str = f"{SRC}/cli.py") -> dict:
    return {"module": module, "lens": lens, "severity": severity, "title": "t", "file": file,
            "line_start": 1, "reasoning": "cli.py:1", "confidence": "high", "confirmed": confirmed,
            "verify_evidence": "cli.py:1" if confirmed else "",
            "resolution": {"status": "open"} if confirmed else
            {"status": "refuted", "refute_evidence": "guard at cli.py:1"}}


def _ns(project: Path, **kw) -> argparse.Namespace:
    ns = {"project": str(project), "part": None, "assemble": None, "assemble_pairs": False,
          "pair": None, "chunks": 1, "lenses": "", "json": True}
    ns.update(kw)
    return argparse.Namespace(**ns)


def _pairs(project: Path, capsys) -> list[dict]:
    capsys.readouterr()
    assert cmd_bug_hunt_pairs(_ns(project)) == 0
    return json.loads(capsys.readouterr().out.strip().splitlines()[-1])["pairs"]


def _checkpoint(project: Path, key: str, rows: list[dict]) -> int:
    d = project / ".sessi-work" / "bug_hunt" / "pairs"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.part-1.json").write_text(json.dumps({"findings": rows}), encoding="utf-8")
    return cmd_record_bug_hunt(_ns(project, pair=key, chunks=1))


def _hunt_everything(project: Path, capsys, rows_for=lambda p: []) -> None:
    for p in _pairs(project, capsys):
        assert _checkpoint(project, p["key"], rows_for(p)) == 0
    assert cmd_record_bug_hunt(_ns(project, assemble_pairs=True)) == 0


def _current(project: Path, capsys) -> "tuple[int, dict]":
    capsys.readouterr()
    rc = cmd_bug_hunt_current(_ns(project))
    return rc, json.loads(capsys.readouterr().out.strip().splitlines()[-1])


REPORT = Path(".methodology") / "bug_hunt_report.json"


# ── C1 / C2 ──────────────────────────────────────────────────────────────────

def test_pairs_follow_the_workflows_dispatch_order(tmp_path, capsys):
    pairs = _pairs(_project(tmp_path), capsys)
    assert [(p["i"], p["lens"], p["path"].rsplit("/", 1)[-1]) for p in pairs] == [
        (0, "correctness", "auth.py"), (1, "concurrency", "auth.py"), (2, "resilience", "auth.py"),
        (3, "general", "cli.py"), (4, "threat-model", "auth.py")]
    assert len({p["key"] for p in pairs}) == 5
    assert not any(p["done"] for p in pairs)


def test_a_checkpointed_pair_is_done_until_its_file_changes(tmp_path, capsys):
    project = _project(tmp_path)
    general = _pairs(project, capsys)[3]
    assert _checkpoint(project, general["key"], [_row("cli")]) == 0
    after = _pairs(project, capsys)[3]
    assert (after["done"], after["findings"], after["confirmed"]) == (True, 1, 0)
    (project / SRC / "cli.py").write_text("x = 2\n", encoding="utf-8")
    assert _pairs(project, capsys)[3]["done"] is False


def test_a_key_that_names_no_current_pair_is_refused(tmp_path, capsys):
    project = _project(tmp_path)
    assert _checkpoint(project, "0" * 16, [_row("cli")]) == 1
    assert "not a pair" in capsys.readouterr().out


def test_a_checkpoint_row_missing_required_fields_is_refused(tmp_path, capsys):
    project = _project(tmp_path)
    key = _pairs(project, capsys)[3]["key"]
    assert _checkpoint(project, key, [{"module": "cli"}]) == 1
    assert _pairs(project, capsys)[3]["done"] is False


def test_assemble_pairs_refuses_while_a_pair_is_unrecorded(tmp_path, capsys):
    project = _project(tmp_path)
    key = _pairs(project, capsys)[0]["key"]
    assert _checkpoint(project, key, []) == 0
    assert cmd_record_bug_hunt(_ns(project, assemble_pairs=True)) == 1
    assert "4 of 5 pair(s) not recorded" in capsys.readouterr().out
    assert not (project / REPORT).exists()


def test_assemble_pairs_numbers_findings_per_module_in_dispatch_order(tmp_path, capsys):
    project = _project(tmp_path)
    rows = {"correctness": [_row("auth"), _row("auth", confirmed=True)],
            "general": [_row("cli")], "threat-model": [_row("auth", lens="threat-model")]}
    _hunt_everything(project, capsys, lambda p: rows.get(p["lens"], []))
    report = json.loads((project / REPORT).read_text())
    assert [f["id"] for f in report["findings"]] == ["auth#1", "auth#2", "cli#1", "auth#3"]
    assert (report["raw_count"], report["confirmed_count"]) == (4, 1)
    from core.quality_gate.bug_hunt_verifier import verify_bug_hunt_report
    assert verify_bug_hunt_report(str(project)).ok


# ── R1 / R2 ──────────────────────────────────────────────────────────────────

def test_the_report_records_what_it_hunted(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    report = json.loads((project / REPORT).read_text())
    assert set(report["hunted_files"]) == {f"{SRC}/auth.py", f"{SRC}/cli.py"}
    assert len(report["targets_digest"]) == 64


def test_an_unchanged_tree_is_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    _git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "docs", "--allow-empty")
    rc, out = _current(project, capsys)
    assert (rc, out["current"]) == (0, True), out


def test_a_file_changed_only_by_the_reports_fix_commit_stays_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys, lambda p: [_row("auth", confirmed=True,
                                                      file=f"{SRC}/auth.py")] if p["i"] == 0 else [])
    (project / SRC / "auth.py").write_text("def check():\n    return False\n", encoding="utf-8")
    _git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "fix(auth): t")
    report = json.loads((project / REPORT).read_text())
    report["findings"][0]["resolution"] = {"status": "resolved", "fix_commit": _git(project, "rev-parse", "HEAD")}
    (project / REPORT).write_text(json.dumps(report))
    rc, out = _current(project, capsys)
    assert (rc, out["current"]) == (0, True), out


def test_a_file_changed_by_anything_else_is_stale(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    (project / SRC / "cli.py").write_text("x = 3\n", encoding="utf-8")
    _git(project, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "feat: unrelated")
    rc, out = _current(project, capsys)
    assert (rc, out["current"]) == (1, False)
    assert "cli.py" in out["reason"]


def test_an_uncommitted_change_is_stale(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    (project / SRC / "cli.py").write_text("x = 4\n", encoding="utf-8")
    rc, out = _current(project, capsys)
    assert rc == 1 and "cli.py" in out["reason"]


def test_a_changed_target_set_is_stale(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    path = project / ".methodology" / "bug_hunt_targets.json"
    manifest = json.loads(path.read_text())
    manifest["high_risk"][0]["reasons"].append("crg_hub:high")
    manifest["generated_at"] = "2026-11-02T00:00:00+00:00"
    path.write_text(json.dumps(manifest))
    rc, out = _current(project, capsys)
    assert rc == 1 and "target" in out["reason"]


def test_regenerating_the_manifest_alone_keeps_it_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    path = project / ".methodology" / "bug_hunt_targets.json"
    manifest = json.loads(path.read_text())
    manifest.update(generated_at="2026-11-09T00:00:00+00:00", git_sha="y", sources={"declared": 1})
    path.write_text(json.dumps(manifest))
    assert _current(project, capsys)[0] == 0


def test_a_report_without_the_freshness_key_is_not_a_measurement(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys)
    report = json.loads((project / REPORT).read_text())
    del report["hunted_files"], report["targets_digest"]
    (project / REPORT).write_text(json.dumps(report))
    rc, out = _current(project, capsys)
    assert rc == 1 and "freshness key" in out["reason"]


def test_a_malformed_report_is_not_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt_everything(project, capsys, lambda p: [_row("cli")] if p["lens"] == "general" else [])
    report = json.loads((project / REPORT).read_text())
    del report["findings"][0]["severity"]
    (project / REPORT).write_text(json.dumps(report))
    rc, out = _current(project, capsys)
    assert rc == 1 and "malformed" in out["reason"]


def test_no_report_is_not_current(tmp_path, capsys):
    rc, out = _current(_project(tmp_path), capsys)
    assert rc == 1 and out["current"] is False
