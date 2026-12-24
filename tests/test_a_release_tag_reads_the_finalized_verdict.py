import argparse
import json
import subprocess
import pytest
from cli.gate_cmds import cmd_gate4_tag

DRAFT = {"quality_complete": False, "breakdown": {}}
FINAL = {"quality_complete": True, "composite_score": 98.922, "verdict": "PASS"}


@pytest.fixture
def repo(tmp_path):
    for a in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"],
              ["commit", "-q", "--allow-empty", "-m", "x"]):
        subprocess.run(["git", "-C", str(tmp_path), *a], check=True)
    (tmp_path / ".sessi-work").mkdir()
    (tmp_path / ".methodology").mkdir()
    return tmp_path


def _tags(r):
    return subprocess.run(["git", "-C", str(r), "tag"], capture_output=True, text=True).stdout.split()


def _put(r, d, body):
    (r / d / "gate4_result.json").write_text(json.dumps(body))


def test_the_draft_beside_a_finalized_verdict_is_not_read(repo):
    _put(repo, ".sessi-work", DRAFT)
    _put(repo, ".methodology", FINAL)
    assert cmd_gate4_tag(argparse.Namespace(project=str(repo))) == 0
    assert [t.rsplit("-", 1)[1] for t in _tags(repo)] == ["score99"]


@pytest.mark.parametrize("body", [DRAFT, {"quality_complete": True}, {"quality_complete": False, "composite_score": 60}])
def test_no_tag_without_a_finalized_pass(repo, body):
    _put(repo, ".methodology", body)
    assert cmd_gate4_tag(argparse.Namespace(project=str(repo))) == 1
    assert _tags(repo) == []


def test_the_auditor_reads_the_finalized_verdict(repo):
    from cli._shared import load_harness_script
    pa = load_harness_script("phase_auditor.py")
    _put(repo, ".sessi-work", DRAFT)
    _put(repo, ".methodology", FINAL)
    a = pa.PhaseAuditor(fetcher=pa.LocalFetcher(project_root=str(repo)), phase=6)
    a.check_c10_local_state()
    assert not a.result.criticals()
