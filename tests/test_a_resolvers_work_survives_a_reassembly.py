"""What the resolver and the adjudicators wrote is not lost when the hunt is re-read or re-assembled.

Round 118 review of edeb9fbc..9cef3101:

F1  bug-hunt-current and record-bug-hunt called every verify reason except "is OPEN"
    malformed — a refutation awaiting its adjudication too. A halt between the
    resolver and the adjudicators made the hunt stale, and the next launch
    re-assembled it.
F2  --assemble-pairs rebuilt the report from the pair checkpoints, which hold only
    the hunt's own `open` / verifier refutation, so every resolution written into
    the report was dropped for a reused pair.
F3  a row's own `id` replaced the computed `module#n`.
F8  an absolute finding path was kept as written, so a fix commit (git names it
    relative) never "changed the finding's file".
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.hunt import cmd_bug_hunt_current, cmd_bug_hunt_pairs, cmd_record_bug_hunt  # noqa: E402
from core.quality_gate.bug_hunt_verifier import canonical_finding_file, verify_bug_hunt_report  # noqa: E402

SRC = "03-development/src/app"
REPORT = Path(".methodology") / "bug_hunt_report.json"


def _git(project: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=project,
                          check=True, capture_output=True, text=True).stdout.strip()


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
    }))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def _ns(project: Path, **kw) -> argparse.Namespace:
    ns = {"project": str(project), "part": None, "assemble": None, "assemble_pairs": False,
          "pair": None, "chunks": 1, "lenses": "", "json": True}
    ns.update(kw)
    return argparse.Namespace(**ns)


def _row(module: str, file: str, **over) -> dict:
    row = {"module": module, "lens": "general", "severity": "high", "title": "t", "file": file,
           "line_start": 1, "reasoning": "x:1", "confidence": "high", "confirmed": True,
           "verify_evidence": "x:1", "resolution": {"status": "open"}}
    row.update(over)
    return row


def _hunt(project: Path, capsys, rows_for) -> list[dict]:
    capsys.readouterr()
    assert cmd_bug_hunt_pairs(_ns(project)) == 0
    pairs = json.loads(capsys.readouterr().out.strip().splitlines()[-1])["pairs"]
    d = project / ".sessi-work" / "bug_hunt" / "pairs"
    d.mkdir(parents=True, exist_ok=True)
    for p in pairs:
        if p["done"]:
            continue
        (d / f"{p['key']}.part-1.json").write_text(json.dumps({"findings": rows_for(p)}), encoding="utf-8")
        assert cmd_record_bug_hunt(_ns(project, pair=p["key"])) == 0
    assert cmd_record_bug_hunt(_ns(project, assemble_pairs=True)) == 0
    return json.loads((project / REPORT).read_text())["findings"]


def _cli_finding(p: dict) -> list[dict]:
    return [_row("cli", f"{SRC}/cli.py")] if p["lens"] == "general" else []


def _set_resolution(project: Path, fid: str, resolution: dict) -> None:
    report = json.loads((project / REPORT).read_text())
    for f in report["findings"]:
        if f["id"] == fid:
            f["resolution"] = resolution
    (project / REPORT).write_text(json.dumps(report))


def _current(project: Path, capsys) -> "tuple[int, str]":
    capsys.readouterr()
    rc = cmd_bug_hunt_current(_ns(project))
    return rc, json.loads(capsys.readouterr().out.strip().splitlines()[-1])["reason"]


REFUTED = {"status": "refuted", "refute_evidence": "guard at cli.py:1"}


# ── F1 ──────────────────────────────────────────────────────────────────────

def test_a_refutation_awaiting_its_adjudication_leaves_the_hunt_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt(project, capsys, _cli_finding)
    _set_resolution(project, "cli#1", REFUTED)
    rc, reason = _current(project, capsys)
    assert rc == 0, reason


def test_a_weak_resolution_leaves_the_hunt_current(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt(project, capsys, _cli_finding)
    _set_resolution(project, "cli#1", {"status": "resolved", "fix_commit": "0" * 40})
    rc, reason = _current(project, capsys)
    assert rc == 0, reason
    assert not verify_bug_hunt_report(str(project)).ok, "Gate 3 still blocks on it"


def test_a_schema_defect_is_still_malformed(tmp_path, capsys):
    """Counterexample: a status outside the vocabulary is a report nobody can read."""
    project = _project(tmp_path)
    _hunt(project, capsys, _cli_finding)
    _set_resolution(project, "cli#1", {"status": "fixed"})
    rc, reason = _current(project, capsys)
    assert rc == 1 and "malformed" in reason


# ── F2 ──────────────────────────────────────────────────────────────────────

def _foreign_change(project: Path, rel: str) -> None:
    (project / rel).write_text("def check():\n    return False\n", encoding="utf-8")
    _git(project, "commit", "-qam", "feat: unrelated")


def test_a_reused_pair_keeps_what_was_written_about_its_findings(tmp_path, capsys):
    project = _project(tmp_path)
    _hunt(project, capsys, _cli_finding)
    _set_resolution(project, "cli#1", REFUTED)
    _foreign_change(project, f"{SRC}/auth.py")
    assert _current(project, capsys)[0] == 1
    findings = _hunt(project, capsys, _cli_finding)
    assert [f["resolution"] for f in findings if f["module"] == "cli"] == [REFUTED]


def test_a_re_hunted_pair_starts_from_its_own_verdict(tmp_path, capsys):
    """Counterexample: the pair whose file changed was hunted again; nothing is carried onto it."""
    project = _project(tmp_path)
    auth = lambda p: [_row("auth", f"{SRC}/auth.py")] if p["lens"] == "correctness" else []  # noqa: E731
    _hunt(project, capsys, auth)
    _set_resolution(project, "auth#1", REFUTED)
    _foreign_change(project, f"{SRC}/auth.py")
    findings = _hunt(project, capsys, auth)
    assert [f["resolution"] for f in findings if f["module"] == "auth"] == [{"status": "open"}]


def test_a_different_row_at_the_same_place_does_not_inherit(tmp_path, capsys):
    """Counterexample: a checkpoint re-recorded with other rows under the same key."""
    project = _project(tmp_path)
    _hunt(project, capsys, _cli_finding)
    _set_resolution(project, "cli#1", REFUTED)
    report = json.loads((project / REPORT).read_text())
    report["findings"][0]["title"] = "another bug"
    (project / REPORT).write_text(json.dumps(report))
    _foreign_change(project, f"{SRC}/auth.py")
    findings = _hunt(project, capsys, _cli_finding)
    assert [f["resolution"] for f in findings if f["module"] == "cli"] == [{"status": "open"}]


# ── F3 ──────────────────────────────────────────────────────────────────────

def test_the_computed_id_wins_over_a_rows_own(tmp_path, capsys):
    project = _project(tmp_path)
    rows = lambda p: [_row("auth", f"{SRC}/auth.py", id="T-01")] if p["path"].endswith("auth.py") else []  # noqa: E731
    findings = _hunt(project, capsys, rows)
    assert [f["id"] for f in findings] == ["auth#1", "auth#2", "auth#3"]


# ── F8 ──────────────────────────────────────────────────────────────────────

def test_an_absolute_path_inside_the_project_is_its_relative_path(tmp_path):
    project = _project(tmp_path)
    assert canonical_finding_file(project, str(project / SRC / "cli.py")) == f"{SRC}/cli.py"


def test_an_absolute_path_outside_the_project_names_nothing(tmp_path):
    project = _project(tmp_path / "p")
    (tmp_path / "elsewhere.py").write_text("x = 1\n")
    assert canonical_finding_file(project, str(tmp_path / "elsewhere.py")) is None


def test_a_fix_commit_changes_a_finding_reported_by_absolute_path(tmp_path, capsys):
    project = _project(tmp_path)
    absolute = lambda p: [_row("cli", str(project / SRC / "cli.py"))] if p["lens"] == "general" else []  # noqa: E731
    findings = _hunt(project, capsys, absolute)
    assert findings[0]["file"] == f"{SRC}/cli.py"
    tests = project / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_repro.py").write_text("def test_r():\n    assert True\n")
    (project / SRC / "cli.py").write_text("x = 2\n")
    _git(project, "add", "-A")
    _git(project, "commit", "-qm", "fix(cli): t")
    _set_resolution(project, "cli#1", {"status": "resolved", "fix_commit": _git(project, "rev-parse", "HEAD"),
                                       "repro_test": "03-development/tests/test_repro.py"})
    assert verify_bug_hunt_report(str(project)).reasons == []
