"""A finding's `file` is read in one coordinate system: relative to the project root.

Measured on taskq-retry (P4, Gate 3): 15 of 48 findings named `src/...` (relative
to 03-development/) and 33 named `03-development/src/...`. The verifier compared
the finding's file with `git show --name-only <fix_commit>` as strings, so three
resolved highs whose fix commits DID change the file were judged malformed, and
adversarial_review scored 0 in all three Gate 3 rounds.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.hunt import cmd_record_bug_hunt  # noqa: E402
from core.quality_gate.bug_hunt_verifier import (  # noqa: E402
    canonical_finding_file,
    verify_bug_hunt_report,
)

SRC = "03-development/src/app"
REPORT = Path(".methodology") / "bug_hunt_report.json"


def _git(project: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=project,
                          check=True, capture_output=True, text=True).stdout.strip()


def _project(tmp_path: Path) -> Path:
    for rel in (f"{SRC}/auth.py", f"{SRC}/cli.py", "03-development/tests/test_auth.py",
                "pkg_a/util.py", "pkg_b/util.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x = 1\n", encoding="utf-8")
    meth = tmp_path / ".methodology"
    meth.mkdir()
    (meth / "state.json").write_text(json.dumps({"current_phase": 4, "language": "python"}))
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "init")
    return tmp_path


def _finding(file: str, **res) -> dict:
    return {"id": "auth#1", "module": "auth", "lens": "correctness", "severity": "high", "title": "t",
            "file": file, "line_start": 1, "reasoning": "auth.py:1", "confidence": "high", "confirmed": True,
            "verify_evidence": "auth.py:1", "resolution": res or {"status": "open"}}


def _write(project: Path, findings: list) -> None:
    (project / REPORT).write_text(json.dumps({"generated_at": "x", "git_sha": "x", "lenses": [],
                                              "findings": findings}))


def _fix(project: Path) -> str:
    (project / SRC / "auth.py").write_text("x = 2\n", encoding="utf-8")
    (project / "03-development/tests/test_auth.py").write_text("def test_x():\n    assert True\n")
    _git(project, "commit", "-qam", "fix(auth): t")
    return _git(project, "rev-parse", "HEAD")


def test_a_path_that_exists_is_its_own_canonical_form(tmp_path):
    assert canonical_finding_file(_project(tmp_path), f"{SRC}/auth.py") == f"{SRC}/auth.py"


def test_a_path_relative_to_a_subdirectory_resolves_to_the_one_project_file(tmp_path):
    assert canonical_finding_file(_project(tmp_path), "src/app/auth.py") == f"{SRC}/auth.py"


def test_a_dot_directory_is_not_mistaken_for_a_relative_prefix(tmp_path):
    project = _project(tmp_path)
    (project / ".github").mkdir()
    (project / ".github" / "ci.py").write_text("x = 1\n")
    assert canonical_finding_file(project, ".github/ci.py") == ".github/ci.py"
    assert canonical_finding_file(project, f"./{SRC}/auth.py") == f"{SRC}/auth.py"


def test_an_ambiguous_or_unknown_path_resolves_to_nothing(tmp_path):
    project = _project(tmp_path)
    assert canonical_finding_file(project, "util.py") is None
    assert canonical_finding_file(project, "src/app/ghost.py") is None


def test_a_fix_commit_is_matched_whichever_way_the_finding_spells_the_file(tmp_path):
    project = _project(tmp_path)
    sha = _fix(project)
    _write(project, [_finding("src/app/auth.py", status="resolved", fix_commit=sha,
                              repro_test="03-development/tests/test_auth.py")])
    verdict = verify_bug_hunt_report(str(project))
    assert verdict.ok, verdict.reasons


def test_a_fix_commit_that_does_not_touch_the_file_is_still_a_defect(tmp_path):
    project = _project(tmp_path)
    sha = _fix(project)
    _write(project, [_finding("src/app/cli.py", status="resolved", fix_commit=sha,
                              repro_test="03-development/tests/test_auth.py")])
    verdict = verify_bug_hunt_report(str(project))
    assert not verdict.ok
    assert any("does not change" in r for r in verdict.reasons)


def test_the_recorded_report_names_every_file_from_the_project_root(tmp_path):
    project = _project(tmp_path)
    part = project / ".sessi-work" / "bug_hunt" / "part-1.json"
    part.parent.mkdir(parents=True)
    rows = [_finding("src/app/auth.py") | {"id": "auth#1", "severity": "low"},
            _finding("src/app/ghost.py") | {"id": "auth#2", "severity": "low"}]
    part.write_text(json.dumps({"findings": rows}))
    ns = argparse.Namespace(project=str(project), part=None, assemble=1, assemble_pairs=False,
                            pair=None, chunks=1, lenses="")
    assert cmd_record_bug_hunt(ns) == 0
    files = [f["file"] for f in json.loads((project / REPORT).read_text())["findings"]]
    assert files == [f"{SRC}/auth.py", "src/app/ghost.py"], "unresolvable paths are kept, not guessed"
