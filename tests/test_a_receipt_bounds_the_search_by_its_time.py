"""The phase-scoped Gate 1 lookup is bounded by the receipt's time, not its date.

`fr_gate1_commit_sha(phase=N)` (659629be) bounds `git log --grep` with the
phase's finalize sentinel: "commits at/after the sentinel's own timestamp".
Round 32 站1 (eee5505a) turned that sentinel into a JSON receipt and the
reader kept handing the whole file to `--since`. git's approxidate reads
the JSON as a date: on taskq-retry, `ts` 2026-12-04T10:24:04Z bounded the
search at 2026-12-04 00:27:58 local, admitting FR-02's 12:17 commit from
before the receipt. Whenever the receipt's own commit is missing, an earlier
same-day commit — another phase's — answers for this phase.
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from core.quality_gate.gate1_evidence import (
    _finalize_sentinel_path,
    fr_gate1_commit_sha,
    receipt_timestamp,
)

pytestmark = [pytest.mark.core]


def _commit(repo, msg, when):
    env = {**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when}
    subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", msg],
                   cwd=repo, env=env, check=True)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.email", "t@t"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=tmp_path, check=True)
    _commit(tmp_path, "feat(FR-02): Gate1 PASS — score=99.3 [phase=4]",
            "2026-12-04T04:17:48+00:00")
    return tmp_path


def _receipt(repo, phase, ts):
    path = _finalize_sentinel_path(repo, 1, "FR-02", phase=phase)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": 2, "gate": 1, "phase": phase,
                                "fr_id": "FR-02", "ts": ts}, indent=2), encoding="utf-8")
    return path


def test_an_earlier_same_day_commit_does_not_answer_for_a_later_receipt(repo):
    _receipt(repo, 5, "2026-12-04T10:24:04.292935+00:00")
    assert fr_gate1_commit_sha("FR-02", repo, phase=5) is None


def test_the_receipts_own_commit_is_found(repo):
    """Counterexample: a commit after the receipt's time is still found."""
    _receipt(repo, 5, "2026-12-04T10:24:04.292935+00:00")
    _commit(repo, "feat(FR-02): Gate1 PASS — score=99.2 [phase=5]", "2026-12-04T10:24:05+00:00")
    sha = fr_gate1_commit_sha("FR-02", repo, phase=5)
    assert sha and "phase=5" in subprocess.run(
        ["git", "log", "-1", "--format=%s", sha], cwd=repo,
        capture_output=True, text=True).stdout


def test_a_pre_receipt_sentinel_is_read_as_its_timestamp(tmp_path):
    path = tmp_path / "s.finalized"
    path.write_text("2026-07-10T08:00:00+00:00\n", encoding="utf-8")
    assert receipt_timestamp(path) == "2026-07-10T08:00:00+00:00"
