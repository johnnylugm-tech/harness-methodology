"""`init-project --ci-only` (doctor's REDEPLOY_COMMAND) writes the CI workflow and nothing else."""
from __future__ import annotations

import argparse


# F1 — `--ci-only` writes the CI workflow and nothing else.
def test_ci_only_writes_the_workflow_and_touches_nothing_else(tmp_path, monkeypatch):
    from cli import project_cmds as pc

    def _forbidden(*_a, **_k):
        raise AssertionError("--ci-only reached a step outside the CI workflow")

    for name in ("_auto_offer_branch_protection", "_setup_branch_protection",
                 "bootstrap_project_env", "_init_phase_dirs", "_init_copy_templates"):
        monkeypatch.setattr(pc, name, _forbidden)
    wf = tmp_path / ".github" / "workflows" / "harness_quality_gate.yml"
    wf.parent.mkdir(parents=True)
    wf.write_text("# drifted\n")
    args = argparse.Namespace(project=str(tmp_path), phase=1, language=None,
                              test_runner=None, overwrite=True, ci_only=True,
                              gitleaks_only=False, setup_branch_protection=False)
    assert pc.cmd_init_project(args) == 0
    assert wf.read_text() == pc._harness_workflow_template()
    assert sorted(p.name for p in tmp_path.iterdir()) == [".github"]
