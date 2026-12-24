"""Round 121: a scan's answer does not depend on the directories above the project.

Four scans tested an exclusion list against the ABSOLUTE path, so a project
under a directory named `harness`, `build` or `tests` was scanned as if it had
no files, and each read as clean.
"""
import shutil

import pytest

from core.quality_gate import boundary_realism
from core.traceability.scanner import scan_fr_annotations
from core.utils.delivery_scope import iter_delivered_files
from scripts.build_trace_attestation import build_attestation, write_attestation
from scripts.spec_logic_checker import SpecLogicChecker
from scripts.verify_trace_attestation import EXIT_CLEAN, EXIT_MISMATCH, verify_attestation

pytestmark = [pytest.mark.core]

#: Assembled, so this file is not itself evidence for the framework's own FRs.
TAG = '"""[FR' + '-01]"""\n'
PARENTS = ("neutral", "harness", "build", "tests", "venv")


def _project(root):
    (root / "tests").mkdir(parents=True)
    (root / "app").mkdir()
    (root / "app" / "runner.py").write_text(TAG + 'def run(x):\n    return x\n')
    (root / "tests" / "conftest.py").write_text(
        "import pytest\nfrom app import runner\n\n\n@pytest.fixture(autouse=True)\n"
        "def fake(monkeypatch):\n    monkeypatch.setattr(runner, 'run', lambda x: 1)\n")
    return root


@pytest.mark.parametrize("parent", PARENTS)
def test_the_scans_see_the_same_files_everywhere(tmp_path, parent):
    project = _project(tmp_path / parent / "proj")
    assert len(list(iter_delivered_files(project))) == 2
    (project / ".methodology").mkdir()
    (project / ".methodology" / "SAB.json").write_text('{"high_risk_modules": ["app.runner"]}')
    assert scan_fr_annotations(project, "python") == {"FR-01": ["app/runner.py"]}
    assert len(boundary_realism.stubbed_attributes(project)) == 1
    assert SpecLogicChecker(project).scan_python_files().files_checked == 1


@pytest.mark.parametrize("inner", ("harness", "build", "venv"))
def test_the_same_names_inside_the_project_are_still_skipped(tmp_path, inner):
    project = _project(tmp_path / "proj")
    (project / inner).mkdir()
    (project / inner / "x.py").write_text(TAG)
    assert scan_fr_annotations(project, "python") == {"FR-01": ["app/runner.py"]}


def test_an_attestation_verifies_under_another_directory_name(tmp_path):
    first = _project(tmp_path / "alpha")
    write_attestation(first, build_attestation(first))
    second = tmp_path / "harness"
    shutil.copytree(first, second)
    assert verify_attestation(second)[0] == EXIT_CLEAN
    (second / "app" / "extra.py").write_text(TAG)
    assert verify_attestation(second)[0] == EXIT_MISMATCH
