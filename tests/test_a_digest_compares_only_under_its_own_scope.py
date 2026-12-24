import json
import subprocess
import pytest
from core.doctor_checks.verdicts import _check_milestone_tree_matches_verdict as check
from core.utils import delivery_scope as ds


@pytest.fixture
def repo(tmp_path):
    def git(*a):
        return subprocess.run(["git", "-C", str(tmp_path), *a], check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("config", "user.email", "t@t")
    git("config", "user.name", "t")
    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology/notes.json").write_text("{}")
    (tmp_path / "a.py").write_text("x=1\n")
    git("add", "-A")
    git("commit", "-qm", "x")
    sha = git("rev-parse", "HEAD")

    def record(**kw):
        e = {"sha": sha, "delivered_tree_sha256": ds.committed_tree_digest(tmp_path, sha), **kw}
        (tmp_path / ".methodology/state.json").write_text(json.dumps({"current_phase": 5, "phase_completed": {"4": e}}))
    return tmp_path, record


@pytest.mark.parametrize("stamp", [True, False])
def test_widening_the_volatile_list_accuses_no_finished_phase(repo, monkeypatch, stamp):
    root, record = repo
    record(**({"digest_scope": ds.digest_scope_id()} if stamp else {}))
    assert check(root) == []
    monkeypatch.setattr(ds, "HARNESS_VOLATILE_PATHS", ds.HARNESS_VOLATILE_PATHS | {".methodology/notes.json"})
    assert check(root) == []


def test_a_wrong_tree_under_the_same_scope_is_still_reported(repo):
    root, record = repo
    record(digest_scope=ds.digest_scope_id(), delivered_tree_sha256="0" * 64)
    assert len(check(root)) == 1
