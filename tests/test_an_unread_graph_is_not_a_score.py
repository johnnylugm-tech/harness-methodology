"""Round 139: an architecture score needs a graph that was read, over files it covers."""
from __future__ import annotations

import json
import sqlite3
import subprocess
from argparse import Namespace
from contextlib import closing
from pathlib import Path
from subprocess import CompletedProcess

import pytest

from cli.checks.gates import cmd_crg_arch_check
from harness.crg_independent import (
    CrgIndependentError, graph_file_set, graph_node_counts, run_independent_crg,
)


def _project(root: Path, counts: "dict[str, int]", kind: str = "kind") -> Path:
    """A git-less project whose graph holds `counts[path]` functions per file."""
    db = root / ".code-review-graph" / "graph.db"
    db.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db)) as con:
        con.execute(f"CREATE TABLE nodes (file_path TEXT, {kind} TEXT)")
        for rel, n in counts.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text("x = 1\n", encoding="utf-8")
            con.executemany("INSERT INTO nodes VALUES (?, ?)",
                            [(str(root / rel), k) for k in ["File"] + ["Function"] * n])
        con.commit()
    return db


@pytest.fixture
def crg(monkeypatch):
    """The CLI and the dump, answering with one community that names 30 files."""
    dump = {"communities": [{"name": "app", "size": 99, "cohesion": 0.1,
                             "files": [f"/p/src/a{i}.py" for i in range(30)]}]}
    monkeypatch.setattr("harness.crg_independent.shutil.which", lambda _: "/bin/code-review-graph")
    real = subprocess.run

    def fake(cmd, **kw):
        if cmd[0] == "git":  # the delivered-file listing shares subprocess
            return real(cmd, **kw)
        return CompletedProcess(cmd, 0, json.dumps(dump), "")

    monkeypatch.setattr("harness.crg_independent.subprocess.run", fake)


@pytest.mark.parametrize("name", ["we#ird", "q?x", "50%25"])
def test_a_path_sqlite_would_misread_still_counts_the_god_file(tmp_path, crg, name):
    root = tmp_path / name
    db = _project(root, {"src/god.py": 80})
    assert graph_file_set(db) == {str((root / "src/god.py").resolve())}
    assert run_independent_crg(str(root), str(root / ".sessi-work"))["architecture_score"] == 70


@pytest.mark.parametrize("breakage", ["missing", "corrupt", "no kind column"])
def test_a_graph_that_cannot_be_read_blocks(tmp_path, crg, breakage):
    db = _project(tmp_path, {"src/god.py": 80},
                  kind="node_kind" if breakage == "no kind column" else "kind")
    if breakage == "missing":
        db.unlink()
    elif breakage == "corrupt":
        db.write_bytes(b"x" * 4096)
    with pytest.raises(CrgIndependentError, match="node counts could not be read"):
        run_independent_crg(str(tmp_path), str(tmp_path / ".sessi-work"))


def test_a_readable_graph_of_an_empty_project_is_not_a_failure(tmp_path):
    assert graph_node_counts(_project(tmp_path, {}), str(tmp_path)) == {}


def test_ci_refuses_a_graph_that_misses_a_delivered_file(tmp_path, crg, capsys):
    _project(tmp_path, {"src/a.py": 1})
    (tmp_path / "src" / "unseen.py").write_text("x = 1\n", encoding="utf-8")
    args = Namespace(project=str(tmp_path), threshold=None, baseline=None)
    assert cmd_crg_arch_check(args) == 1
    assert "src/unseen.py" in capsys.readouterr().out


def test_a_live_exclude_is_not_reported_as_a_no_op(tmp_path, crg, capsys):
    """The excluded file is in the graph but not among the community's 30."""
    _project(tmp_path, {"src/a0.py": 1, "src/gen.py": 80, "src/types.py": 0})
    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology" / "harness_config.json").write_text(
        json.dumps({"crg_excludes": ["src/gen.py", "src/types.py", "gone/*"]}), encoding="utf-8")
    metrics = run_independent_crg(str(tmp_path), str(tmp_path / ".sessi-work"))
    arch = metrics["community_cohesion"]
    assert arch["excludes_files_matched"] == {"src/gen.py": 1, "src/types.py": 1, "gone/*": 0}
    no_ops = [ln for ln in capsys.readouterr().err.splitlines() if "no-op" in ln]
    assert len(no_ops) == 1 and "gone/*" in no_ops[0]
    assert (metrics["architecture_score"], arch["total"]) == (100, 1)
    # what the gate and its record still read beside the score
    assert [c["name"] for c in arch["low_cohesion"]] == ["app"]
    assert arch["_community_oversized"] == 50
    assert not {"total_all", "excluded_test_communities", "excludes_matched"} & set(arch)
