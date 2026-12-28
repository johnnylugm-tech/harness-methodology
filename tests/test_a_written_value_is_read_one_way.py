"""One reading of what a document states, asked by everything that reads it.

Round 135, from a review of Rounds 132-134: an id was found by one pattern and
its line by another, a value beside Chinese text was not seen, and a record kept
its old commit after the release was measured again.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from core.quality_gate.decision_issues import deferred_ids_from_srs, unanswered_questions


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.mark.parametrize("line, issue_id", [
    ("See FR-01-deferred-note for context.", "FR-01-DEFERRED-NOTE"),
    ("FR-01-deferred-2的決定尚未定案", "FR-01-DEFERRED-2"),
    ("FR-01-deferred的決定尚未定案", "FR-01-DEFERRED"),
])
def test_every_id_is_asked_with_the_line_that_names_it(tmp_path, line, issue_id):
    _write(tmp_path, "01-requirements/SRS.md", f"# SRS\n{line}\n")
    assert deferred_ids_from_srs(tmp_path) == {issue_id}
    assert [text for _, text in unanswered_questions(tmp_path)] == [line]


def test_a_question_is_named_as_srs_writes_it(tmp_path):
    _write(tmp_path, "01-requirements/SRS.md", "# SRS\nFR-01-deferred-Note: open — which?\n")
    assert [i for i, _ in unanswered_questions(tmp_path)] == ["FR-01-deferred-Note"]


def test_a_setting_above_the_project_counts_because_pytest_reads_it(tmp_path):
    """The run starts in a temp workdir; only the tests path leads pytest to a config."""
    from core.quality_gate.mutation_resume import inputs_digest

    project, elsewhere = tmp_path / "project", tmp_path / "elsewhere"
    elsewhere.mkdir()
    tests = _write(project, "tests/test_a.py", "def test_a(pytestconfig):\n    print(pytestconfig.inipath)\n").parent
    above = _write(tmp_path, "pyproject.toml", "[tool.pytest.ini_options]\n")
    out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", str(tests)], cwd=elsewhere,
                         capture_output=True, text=True).stdout
    assert str(above.resolve()) in out
    before = inputs_digest(project, [], tests)
    above.write_text("[tool.pytest.ini_options]\naddopts = '-x'\n", encoding="utf-8")
    assert inputs_digest(project, [], tests) != before


def test_only_an_fr_key_names_an_frs_modules(tmp_path, monkeypatch):
    from core.quality_gate import sab_parser
    from core.traceability.scanner import scan_sad_fr_modules

    sad = _write(tmp_path, "SAD.md", "x")
    monkeypatch.setattr(sab_parser, "declared_fr_modules", lambda _p: {"FR-01": ["app.a"], "AC-01": ["app.b"]})
    assert scan_sad_fr_modules(sad) == {"FR-01": ["app.a"]}


def test_a_value_stated_in_a_code_block_is_listed():
    """All 28 spans inside corpus SPEC code blocks state the product; none is shell."""
    from scripts.canonical_diff import unowned_values

    spec = "# Schema\n```sql\n-- `messages.content` holds the masked text only\n```\n"
    assert unowned_values(spec, "# SRS\n") == {"Schema": ["messages.content"]}


def test_a_value_beside_chinese_text_is_owned():
    from scripts.canonical_diff import unowned_values

    assert unowned_values("# Schema\n`tasks` table\n", "# SRS\n## FR-01 x\n建立tasks表\n") == {}
    assert unowned_values("# Schema\n`tasks` table\n", "# SRS\n## FR-01 x\nsubtasks\n") == {"Schema": ["tasks"]}


@pytest.mark.parametrize("rel", ["pyproject.toml", "pytest.ini", "conftest.py", "03-development/conftest.py",
                                 "03-development/tests/pytest.ini"])
def test_a_changed_pytest_setting_ends_a_resumable_run(tmp_path, rel):
    from core.quality_gate.mutation_resume import inputs_digest

    src, tests = tmp_path / "03-development/src", tmp_path / "03-development/tests"
    _write(src, "a.py", "X = 1\n")
    _write(tests, "test_a.py", "def test_a(): pass\n")
    _write(tmp_path, rel, "a = 1\n")
    before = inputs_digest(tmp_path, [src], tests)
    _write(tmp_path, rel, "a = 2\n")
    assert inputs_digest(tmp_path, [src], tests) != before


def test_a_cache_whose_mark_stays_is_not_resumed(tmp_path, monkeypatch):
    from core.quality_gate import mutation_resume as m

    cache = tmp_path / ".mutmut-cache"
    m.mark_interrupted(cache, "d")
    assert m.was_interrupted_on(cache, "d")
    cache.chmod(0o444)
    real = sqlite3.connect
    monkeypatch.setattr(m.sqlite3, "connect", lambda path: real(f"file:{path}?mode=ro", uri=True))
    m.clear_mark(cache)
    assert not cache.exists()


@pytest.mark.parametrize("gate", [2, 3])
def test_only_gate_4_has_a_release_tag_to_ask_for(tmp_path, capsys, gate):
    from cli.checks.gates import cmd_gate_covers

    assert cmd_gate_covers(argparse.Namespace(project=str(tmp_path), gate=gate, released=True)) == 1
    assert "only Gate 4 does" in capsys.readouterr().err


def test_a_re_rendered_record_names_the_commit_that_was_measured(tmp_path):
    from scripts.phase8_doc_gen import generate

    def commit(message: str) -> str:
        for args in (["init", "-q"], ["commit", "-q", "--allow-empty", "-m", message]):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=tmp_path, check=True)
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=tmp_path, check=True,
                              capture_output=True, text=True).stdout.strip()

    _write(tmp_path, ".methodology/state.json", json.dumps({"current_phase": 8}))
    first = commit("one")
    generate(tmp_path)
    record = tmp_path / "08-config/CONFIG_RECORDS.md"
    record.write_text(record.read_text(encoding="utf-8").replace("{{config}}", "SQLite")
                      + "\n## Human Context (P8 append)\n\n- Git Commit: kept as written\n", encoding="utf-8")
    second = commit("two")
    generate(tmp_path)
    text = record.read_text(encoding="utf-8")
    assert f"- Git Commit: {second}" in text and first not in text.split("## 5.")[0]
    assert "| Development | SQLite |" in text and text.endswith("- Git Commit: kept as written\n")
