"""A Gate 1 that catches an FR up does not un-finalize a still-current exit gate.

taskq-retry P4, twice (state.json at each commit):

    1473f3b  Gate3 PASS              last_gate=3
    3c0f4f3  FR-02 Gate1 (resume)    last_gate=1   03-development unchanged since 1473f3b
    28c506d  Gate3 PASS (again)      last_gate=3
    b977fd7  FR-02 Gate1 (resume)    last_gate=1   03-development unchanged since 28c506d
    917a727  Gate3 PASS (again)      last_gate=3

FR-02's record predated a fix a Gate 3 round made (bbcba03, b56a51e); Gate 3
measured that fix. On each relaunch the Per-FR Delta caught FR-02 up, and
`_update_state_checkpoint` wrote `last_gate=1` — which `gate_finalized_cmd`
(the hunt guard, 6dfa5ede) and the gate loop's pre-flight both read as "Gate 3
not finalized", so the hunt re-entered and Gate 3 ran again.
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from cli.gate_cmds import _update_state_checkpoint
from core.quality_gate.gate1_evidence import _finalize_sentinel_path

pytestmark = [pytest.mark.core]


def _git(repo, *args, when=None):
    env = dict(os.environ)
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def _state(repo):
    return json.loads((repo / ".methodology" / "state.json").read_text())


@pytest.fixture
def p4(tmp_path):
    """A P4 project whose Gate 3 passed in a commit that also holds its round's fix."""
    repo = tmp_path
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t")
    _git(repo, "config", "user.name", "t")
    src = repo / "03-development" / "src" / "app"
    tests = repo / "03-development" / "tests"
    src.mkdir(parents=True)
    tests.mkdir(parents=True)
    (src / "executor.py").write_text('"""[FR-02]"""\n')
    (tests / "test_fr02.py").write_text("def test_fr02():\n    assert True\n")
    (repo / ".gitignore").write_text(".sessi-work/\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "feat(FR-02): Gate1 PASS — score=99.3 [phase=4]",
         when="2026-12-04T04:17:48+00:00")
    (src / "executor.py").write_text('"""[FR-02]"""\nX = 1\n')        # the round's fix
    meth = repo / ".methodology"
    meth.mkdir()
    (meth / "state.json").write_text(json.dumps({"current_phase": 4, "last_gate": 3}))
    receipt = _finalize_sentinel_path(repo, 3, None, phase=4)
    receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps({"schema": 2, "gate": 3, "phase": 4, "fr_id": None,
                                   "ts": "2026-12-04T05:05:31.5+00:00"}))
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "test(P4): Gate3 PASS score=98.9 — full test suite",
         when="2026-12-04T05:05:32+00:00")
    return repo


def test_catching_an_fr_up_keeps_the_exit_gate(p4):
    _update_state_checkpoint(p4, 1, "FR-02", gate_score=99.2, phase=4)
    assert _state(p4)["last_gate"] == 3


def test_an_uncommitted_source_change_reopens_it(p4):
    """Counterexample: the tree Gate 3 measured is no longer the tree on disk."""
    (p4 / "03-development" / "src" / "app" / "executor.py").write_text("X = 2\n")
    _update_state_checkpoint(p4, 1, "FR-02", gate_score=99.2, phase=4)
    assert _state(p4)["last_gate"] == 1


def test_a_later_test_commit_reopens_it(p4):
    """Counterexample: a commit after the gate's own touches the test root."""
    (p4 / "03-development" / "tests" / "test_fr02.py").write_text(
        "def test_fr02():\n    assert 1 == 1\n")
    _git(p4, "commit", "-qam", "test: tighten FR-02", when="2026-12-04T06:00:00+00:00")
    _update_state_checkpoint(p4, 1, "FR-02", gate_score=99.2, phase=4)
    assert _state(p4)["last_gate"] == 1


def test_no_receipt_means_no_exemption(p4):
    """Counterexample: without the gate's receipt nothing proves what it measured."""
    _finalize_sentinel_path(p4, 3, None, phase=4).unlink()
    _update_state_checkpoint(p4, 1, "FR-02", gate_score=99.2, phase=4)
    assert _state(p4)["last_gate"] == 1


def test_a_phase_without_an_exit_gate_is_unchanged(p4):
    """Counterexample: P5 has no exit gate; Gate 1 records itself as before."""
    (p4 / ".methodology" / "state.json").write_text(json.dumps({"current_phase": 5, "last_gate": 3}))
    _update_state_checkpoint(p4, 1, "FR-02", gate_score=99.2, phase=5)
    assert _state(p4)["last_gate"] == 1 and _state(p4)["last_fr"] == "FR-02"
