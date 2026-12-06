"""Every reader of the source root asks ProjectLayout, as Round 116 decided.

Round 116 站1 (4d322ebd) made `ProjectLayout.active_src_dir` answer with the
root that holds files — `03-development/src`, or `src/` when the code is there.
Sites that still wrote the literal "03-development/src" answered for a `src/`
project with a directory holding none of its code:

  * Gate 1 DELTA change detection (`fr_code_changed_since_last_gate1`) diffed
    `03-development/src`, so a source edit never re-opened the FR's Gate 1;
  * the TDD prompts told the agent to write its code there;
  * `amend-sab`'s default scanned there and found no module to register.

Every corpus project uses `03-development/src`, so the counterexample matters
as much as the fix: for them the resolved root is the same string as before.
"""

from __future__ import annotations

import os
import subprocess

import pytest

from cli.fr_prompts import _build_fr_step_prompt
from core.quality_gate.gate1_evidence import fr_code_changed_since_last_gate1
from core.quality_gate.sab_amender import discover_modules

pytestmark = [pytest.mark.core]


def _git(repo, *args):
    env = {**os.environ, "GIT_AUTHOR_DATE": "2026-12-01T00:00:00+00:00",
           "GIT_COMMITTER_DATE": "2026-12-01T00:00:00+00:00"}
    subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True)


def _project(root, src_rel):
    src = root / src_rel / "app"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text("")
    (src / "runner.py").write_text('def run():\n    """[FR-02] run."""\n    return 1\n')
    tests = root / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "test_fr02.py").write_text("def test_fr02():\n    assert True\n")
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "t@t")
    _git(root, "config", "user.name", "t")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "feat(FR-02): Gate1 PASS — score=99.0 [phase=4]")
    return root


@pytest.fixture
def root_src(tmp_path):
    return _project(tmp_path, "src")


def test_a_source_edit_reopens_the_fr_in_a_src_project(root_src):
    (root_src / "src" / "app" / "runner.py").write_text(
        'def run():\n    """[FR-02] run."""\n    return 2\n')
    _git(root_src, "commit", "-qam", "fix: runner")
    assert fr_code_changed_since_last_gate1("FR-02", root_src) is True


def test_the_prompt_names_the_src_project_root(root_src):
    prompt = _build_fr_step_prompt("TDD-GREEN", "FR-02", 3, root_src, None)
    assert "`src/`" in prompt and "03-development/src" not in prompt


def test_amend_sab_scans_the_src_project_root(root_src):
    assert "app.runner" in discover_modules(root_src)


def test_a_phase_dir_project_resolves_as_before(tmp_path):
    """Counterexample: the corpus layout keeps its old answer."""
    project = _project(tmp_path, "03-development/src")
    assert "app.runner" in discover_modules(project)
    prompt = _build_fr_step_prompt("TDD-GREEN", "FR-02", 3, project, None)
    assert "`03-development/src/`" in prompt
