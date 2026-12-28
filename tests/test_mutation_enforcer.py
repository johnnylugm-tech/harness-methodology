"""Unit tests for ``core.quality_gate.mutation_enforcer``.

These tests focus on the path-resolution helpers and the public entry
point's contract (without actually invoking mutmut). End-to-end mutmut
behaviour is covered by the agent's gate-evaluation protocol in
``evaluate_dimension.md``, not here.

Regression coverage includes Bug #41 (setup.cfg rewrite), Bug #42
(stash/restore), Bug #43 (no-setup.cfg fallback), and Bug #91
(sys.executable instead of hardcoded "python" so Homebrew Python 3.11+
can invoke pytest through mutmut).
"""
import configparser
import json
import subprocess
import sys
from pathlib import Path

import pytest

from core.quality_gate.mutation_enforcer import (
    _resolve_test_dir,
    _resolve_mutmut_workdir,
    _abs_paths_to_mutate,
    _read_paths_to_exclude,
    _detect_data_only_files,
    _copy_setup_cfg_to_workdir,
    _find_source_setup_cfg,
    _paths_to_exclude_flag,
    _count_mutmut_results,
    _mutmut_subprocess_env,
)


@pytest.fixture(autouse=True)
def _faked_mutmut_is_a_supported_one(monkeypatch):
    """Tests here fake `shutil.which("mutmut")`; say which mutmut it is.

    Round 80 站2 gave `_compute_mutation_score` a version precondition — this
    module reads mutmut 2.x's sqlite result cache, and 3.x has none, which is
    how a run that mutated nothing used to arrive at the gate as a score of
    0.0. Every test below that fakes an install points `which` at a path that
    does not exist, so asking the real binary its version answers "unreadable"
    and the precondition refuses before the behaviour under test is reached.

    The precondition itself is exercised for real in
    tests/test_zero_mutants_is_not_zero_percent.py — both the refusal and the
    positive control — so faking it here masks nothing that is untested.
    """
    import core.quality_gate.mutation_enforcer as _me

    monkeypatch.setattr(_me, "mutmut_major_version", lambda _path: 2)


# ---------------------------------------------------------------------------
# _resolve_mutmut_workdir
# ---------------------------------------------------------------------------


def test_resolve_mutmut_workdir_falls_back_to_dev_src(tmp_path):
    """No [mutmut] section → default to 03-development/src."""
    cwd, paths = _resolve_mutmut_workdir(tmp_path)
    assert cwd == tmp_path
    assert paths == "03-development/src"


def test_resolve_mutmut_workdir_reads_root_section(tmp_path):
    """[mutmut] at project root wins over hardcoded default."""
    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_mutate = custom/src\n",
        encoding="utf-8",
    )
    cwd, paths = _resolve_mutmut_workdir(tmp_path)
    assert cwd == tmp_path
    assert paths == "custom/src"


def test_resolve_mutmut_workdir_subdir_override(tmp_path):
    """[mutmut] in a nested setup.cfg flips cwd to that subdirectory."""
    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_mutate = 03-development/src\n",
        encoding="utf-8",
    )
    sub = tmp_path / "03-development"
    sub.mkdir()
    (sub / "setup.cfg").write_text("[mutmut]\n", encoding="utf-8")
    cwd, paths = _resolve_mutmut_workdir(tmp_path)
    assert cwd == sub
    assert paths == "src"


# ---------------------------------------------------------------------------
# Round 29 Station 2: SAB scope_layers → paths_to_mutate
# ---------------------------------------------------------------------------


def test_resolve_mutmut_workdir_reads_only_setup_cfg(tmp_path):
    """Round 30 站2 — ONE source at mutation time.

    Round 29 had this function parse SAB.json when setup.cfg carried no key, so
    the scope was decided in two places with no rule for disagreement. The SAB
    is still the upstream SSOT; it reaches setup.cfg at the P2→P3 handoff
    (cli/phase_cmds.py::_regenerate_mutmut_scope), which is also the only place
    the derived value can land in a reviewable commit.

    A SAB sitting next to a scope-less setup.cfg must therefore change nothing.
    """
    import json as _json
    (tmp_path / ".methodology").mkdir()
    (tmp_path / ".methodology" / "SAB.json").write_text(_json.dumps({
        "nfr_dimension_mapping": {"NFR-08": "mutation_testing"},
        "nfr_traceability": {"NFR-08": {"scope_layers": ["service"]}},
        "layers": [{"name": "service", "modules": ["taskq_plus.service"]}],
    }))

    cwd, paths = _resolve_mutmut_workdir(tmp_path)
    assert cwd == tmp_path
    assert paths == "03-development/src", (
        "mutation time must read setup.cfg only — a live SAB parse here is the "
        "second source Round 30 站2 removed"
    )


def test_resolve_mutmut_workdir_reads_the_generated_setup_cfg(tmp_path):
    """The value the P2→P3 generator wrote is the value mutation time uses."""
    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_mutate = 03-development/src/taskq_plus/service, "
        "03-development/src/taskq_plus/storage\n",
        encoding="utf-8",
    )
    _cwd, paths = _resolve_mutmut_workdir(tmp_path)
    assert paths == (
        "03-development/src/taskq_plus/service, 03-development/src/taskq_plus/storage"
    )


# ---------------------------------------------------------------------------
# _abs_paths_to_mutate
# ---------------------------------------------------------------------------


def test_abs_paths_to_mutate_single(tmp_path):
    result = _abs_paths_to_mutate(tmp_path, "src")
    assert result == str((tmp_path / "src").resolve())


def test_abs_paths_to_mutate_comma_separated(tmp_path):
    result = _abs_paths_to_mutate(tmp_path, "a, b , c")
    parts = result.split(",")
    assert len(parts) == 3
    assert all(p.startswith("/") for p in parts)


# ---------------------------------------------------------------------------
# _read_paths_to_exclude (Bug G regression)
# ---------------------------------------------------------------------------


def test_read_paths_to_exclude_splits_on_whitespace(tmp_path):
    """configparser returns the value as one string — mutmut 2.x then
    iterates characters, producing a broken exclude list. We must split
    on whitespace ourselves before passing via --paths-to-exclude."""
    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_exclude = config.py constants.py models.py\n",
        encoding="utf-8",
    )
    result = _read_paths_to_exclude(tmp_path)
    assert result == ["config.py", "constants.py", "models.py"]


def test_read_paths_to_exclude_missing(tmp_path):
    """No [mutmut] section → empty list, no exception."""
    (tmp_path / "setup.cfg").write_text("[other]\n", encoding="utf-8")
    assert _read_paths_to_exclude(tmp_path) == []


def test_read_paths_to_exclude_empty_value(tmp_path):
    (tmp_path / "setup.cfg").write_text("[mutmut]\n", encoding="utf-8")
    assert _read_paths_to_exclude(tmp_path) == []


# ---------------------------------------------------------------------------
# _paths_to_exclude_flag (regression: mutmut CLI is single-string only)
# ---------------------------------------------------------------------------


def test_paths_to_exclude_flag_single_value():
    """One exclude → one --paths-to-exclude flag with that value."""
    assert _paths_to_exclude_flag(["config.py"]) == "--paths-to-exclude=config.py"


def test_paths_to_exclude_flag_multiple_joined_comma():
    """Multiple excludes → SINGLE flag, comma-joined. Multiple flags on the
    command line would collapse to the last one (mutmut's option has
    type=click.STRING, no multiple=True)."""
    flag = _paths_to_exclude_flag(["config.py", "constants.py", "models.py"])
    assert flag == "--paths-to-exclude=config.py,constants.py,models.py"
    assert flag.count("--paths-to-exclude=") == 1, (
        "Must be exactly one --paths-to-exclude flag, not multiple"
    )


# ---------------------------------------------------------------------------
# _detect_data_only_files
# ---------------------------------------------------------------------------


def test_detect_data_only_files_excludes_known_names(tmp_path):
    (tmp_path / "config.py").write_text("X = 1\n", encoding="utf-8")
    (tmp_path / "constants.py").write_text("Y = 2\n", encoding="utf-8")
    (tmp_path / "__init__.py").write_text("", encoding="utf-8")
    result = _detect_data_only_files([tmp_path])
    assert "config.py" in result
    assert "constants.py" in result
    assert "__init__.py" in result


def test_detect_data_only_files_keeps_logic_files(tmp_path):
    (tmp_path / "engine.py").write_text(
        "def run():\n    if True:\n        return 1\n",
        encoding="utf-8",
    )
    result = _detect_data_only_files([tmp_path])
    assert "engine.py" not in result


def test_detect_data_only_files_handles_tab_indent(tmp_path):
    """Tab-indented logic must not be mis-classified as data-only."""
    (tmp_path / "tab_logic.py").write_text(
        "def run():\n\tif True:\n\t\treturn 1\n",
        encoding="utf-8",
    )
    result = _detect_data_only_files([tmp_path])
    assert "tab_logic.py" not in result


def test_detect_data_only_files_handles_two_space_indent(tmp_path):
    """2-space-indented logic must not be mis-classified as data-only."""
    (tmp_path / "two_space.py").write_text(
        "def run():\n  if True:\n    return 1\n",
        encoding="utf-8",
    )
    result = _detect_data_only_files([tmp_path])
    assert "two_space.py" not in result


# ---------------------------------------------------------------------------
# _copy_setup_cfg_to_workdir
# ---------------------------------------------------------------------------


def test_copy_setup_cfg_to_workdir(tmp_path):
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\npaths_to_mutate = 03-development/src\n",
                       encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/tests")
    # Bug #41 fix: the [mutmut] section is rewritten — runner is added,
    # tests_dir is set to the absolute path, backup/disable stripped.
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["mutmut"]["paths_to_mutate"] == "03-development/src"
    assert cp["mutmut"]["runner"] == f"{sys.executable} -m pytest -x"
    assert cp["mutmut"]["tests_dir"] == "/abs/tests"


def test_copy_setup_cfg_to_workdir_no_setup_cfg(tmp_path):
    """No setup.cfg + no abs_test_dir → the [mutmut] rewrite is still written.

    Round 35 站1 changed this. "No file written" was a consequence of the
    early `return` that also skipped the testpaths write for every project
    with a setup.cfg — removing the branch removes both. What lands now is
    the [mutmut] section this function built (runner rebased onto
    sys.executable, Bug #91) and no [tool:pytest], because with no test
    directory there is nothing to point pytest at.
    """
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir))
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["mutmut"]["runner"] == f"{sys.executable} -m pytest -x"
    assert "tool:pytest" not in cp


def test_copy_setup_cfg_no_project_cfg_writes_both_sections(tmp_path):
    """Bug #43 v2 + Finding #1: no project setup.cfg + abs_test_dir → workdir
    setup.cfg must contain BOTH [mutmut] (runner, tests_dir) AND
    [tool:pytest] (testpaths). Previously a fresh ConfigParser was used,
    silently discarding the [mutmut] section built earlier in the function.
    """
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    assert (workdir / "setup.cfg").exists(), "setup.cfg must be generated"
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["mutmut"]["runner"] == f"{sys.executable} -m pytest -x"
    assert cp["mutmut"]["tests_dir"] == "/abs/path/tests"
    assert cp["tool:pytest"]["testpaths"] == "/abs/path/tests"


# ---------------------------------------------------------------------------
# Bug #41: [mutmut] section rewrite for temp-workdir context
# ---------------------------------------------------------------------------


def test_copy_setup_cfg_rewrites_runner_pytest(tmp_path):
    """Project has runner=pytest → workdir setup.cfg has runner=python -m pytest."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\nrunner = pytest\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["mutmut"]["runner"] == f"{sys.executable} -m pytest -x"


@pytest.mark.parametrize("project_runner", ["pytest", ""])
def test_copy_setup_cfg_runner_uses_sys_executable_bug_91(tmp_path, project_runner):
    """Bug #91: runner must be sys.executable-based, not hardcoded "python -m pytest".

    Modern macOS (Homebrew Python 3.11+) and PEP 394-compliant systems
    do not provide a `python` symlink — only `python3` / `python3.11`.
    Hardcoding the runner to `python -m pytest` causes mutmut's Popen
    to throw FileNotFoundError [Errno 2] No such file or directory: 'python'.
    The fix uses sys.executable (the interpreter actually running the
    framework), which always resolves to a real binary, including inside
    a virtualenv.
    """
    src_cfg = tmp_path / "setup.cfg"
    if project_runner:
        src_cfg.write_text(f"[mutmut]\nrunner = {project_runner}\n", encoding="utf-8")
    else:
        src_cfg.write_text("[mutmut]\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    runner = cp["mutmut"]["runner"]
    assert not runner.startswith("python "), (
        f"runner still hardcoded to 'python ...' form (Bug #91 not fixed): {runner!r}"
    )
    assert runner == f"{sys.executable} -m pytest -x", (
        f"runner must be sys.executable + ' -m pytest -x', got {runner!r}"
    )


def test_copy_setup_cfg_runner_warning_for_custom_runner_bug_91(tmp_path, capsys):
    """Bug #91: custom runner scripts are left untouched (and warned).

    When the project uses a non-well-known runner (e.g. `make test`),
    the framework should NOT overwrite it with sys.executable, because
    the custom runner may not be Python at all. The framework logs a
    warning to stderr so the operator knows the runner may not be
    workdir-aware.
    """
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\nrunner = make test\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    # Custom runner preserved verbatim.
    assert cp["mutmut"]["runner"] == "make test"
    # Operator warned on stderr.
    captured = capsys.readouterr()
    assert "runner is custom" in captured.err, (
        f"expected stderr warning about custom runner, got: {captured.err!r}"
    )


@pytest.mark.parametrize("project_runner", [
    "python3 -m pytest -x --assert=plain --no-header -q /abs/project/tests/",
    "python3 -m pytest -x",
    "python -m pytest --tb=short -q",
    "pytest --tb=short",
])
def test_copy_setup_cfg_runner_prefix_match_bug_116(tmp_path, project_runner):
    """Bug #116: well-known runner with extra flags must be normalised to sys.executable.

    Exact-match on _WELL_KNOWN_RUNNERS missed forms like
    'python3 -m pytest -x --assert=plain … /abs/path/tests/'.
    The runner was kept as-is, so on machines where `python3` resolves
    to an older interpreter the mutmut baseline test fails and score = 0.
    Prefix matching fixes this: any runner starting with a well-known
    base is normalised to '{sys.executable} -m pytest'.
    """
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(f"[mutmut]\nrunner = {project_runner}\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    runner = cp["mutmut"]["runner"]
    assert runner == f"{sys.executable} -m pytest -x", (
        f"Bug #116: well-known-prefix runner was not normalised to sys.executable; "
        f"input={project_runner!r} output={runner!r}"
    )


def test_copy_setup_cfg_overrides_tests_dir(tmp_path):
    """Project has tests_dir=tests (relative) → workdir has the absolute path."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\ntests_dir = tests\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["mutmut"]["tests_dir"] == "/abs/path/tests"


def test_copy_setup_cfg_strips_backup(tmp_path):
    """Project has backup=1 → key is removed (Bug #42 hook)."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\nbackup = 1\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert "backup" not in cp["mutmut"]


def test_copy_setup_cfg_strips_disable(tmp_path):
    """Project has disable lines → removed (project disables can hide mutants)."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\ndisable = 1,2,3\n",
        encoding="utf-8",
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert "disable" not in cp["mutmut"]


def test_copy_setup_cfg_promotes_pytest_testpaths_to_absolute(tmp_path):
    """Bug #43: relative [tool:pytest] testpaths gets promoted to absolute
    so pytest 8.x discovers tests regardless of internal --rootdir resolution.
    """
    project = tmp_path / "proj"
    project.mkdir()
    tests = project / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text("def test_x(): assert True\n", encoding="utf-8")
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[tool:pytest]\ntestpaths = 03-development/tests\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), str(tests))
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["tool:pytest"]["testpaths"] == str(tests.resolve())


def test_copy_setup_cfg_leaves_absolute_pytest_testpaths_alone(tmp_path):
    """Bug #43: an already-absolute testpaths is left untouched (no double-resolve)."""
    project = tmp_path / "proj"
    project.mkdir()
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[tool:pytest]\ntestpaths = /abs/path/to/tests\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), "/abs/path/to/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["tool:pytest"]["testpaths"] == "/abs/path/to/tests"


def test_copy_setup_cfg_promotes_pythonpath_to_absolute_bug_106(tmp_path):
    """Bug #106: relative [tool:pytest] pythonpath is promoted to absolute.

    pytest reads `pythonpath` from setup.cfg during early startup and inserts
    it into sys.path. A relative value (e.g. `pythonpath = src`) in the
    workdir mutmut creates resolves to `<workdir>/src` which doesn't exist,
    silently breaking imports of the project's own package — observed as
    `ModuleNotFoundError: No module named 'taskq'` on integration-test.
    """
    project = tmp_path / "proj"
    project.mkdir()
    src_dir = project / "03-development" / "src"
    src_dir.mkdir(parents=True)
    (src_dir / "taskq").mkdir()
    (src_dir / "taskq" / "__init__.py").write_text("", encoding="utf-8")
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[tool:pytest]\npythonpath = 03-development/src\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), str(project / "tests"))
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["tool:pytest"]["pythonpath"] == str(src_dir.resolve())


def test_copy_setup_cfg_leaves_absolute_pythonpath_alone_bug_106(tmp_path):
    """Bug #106: already-absolute [tool:pytest] pythonpath is untouched (no double-resolve)."""
    project = tmp_path / "proj"
    project.mkdir()
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[tool:pytest]\npythonpath = /abs/path/to/src\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["tool:pytest"]["pythonpath"] == "/abs/path/to/src"


def test_copy_setup_cfg_warns_on_nonexistent_pythonpath_bug_106(tmp_path, capsys):
    """Bug #106: relative pythonpath that doesn't resolve → log warning, leave original.

    Preserves existing misconfigured-project behavior (ModuleNotFoundError)
    rather than silently changing to a different broken state.
    """
    project = tmp_path / "proj"
    project.mkdir()
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[tool:pytest]\npythonpath = does/not/exist\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    # Value unchanged
    assert cp["tool:pytest"]["pythonpath"] == "does/not/exist"
    # Warning emitted
    captured = capsys.readouterr()
    assert "pythonpath" in captured.err
    assert "does/not/exist" in captured.err


def test_copy_setup_cfg_no_pytest_section_gets_one(tmp_path):
    """A project setup.cfg without [tool:pytest] must still leave the workdir
    a pytest target.

    Round 35 站1. This test previously asserted `"tool:pytest" not in cp` —
    the defect, written down as an expectation. mutmut's baseline runs pytest
    with cwd=workdir, so a workdir cfg with no testpaths collects nothing and
    the dimension reports 0.0; measured on a live project whose setup.cfg
    carried only `[coverage:run]`.
    """
    project = tmp_path / "proj"
    project.mkdir()
    src_cfg = project / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\npaths_to_mutate = src/\n",
        encoding="utf-8",
    )
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert cp["tool:pytest"]["testpaths"] == "/abs/tests"
    assert cp["mutmut"]["tests_dir"] == "/abs/tests"


def test_copy_setup_cfg_adds_mutmut_section_if_missing(tmp_path):
    """Project has no [mutmut] section → function injects one with all required keys."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[tool:pytest]\ntestpaths = tests\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    assert "mutmut" in cp
    assert cp["mutmut"]["runner"] == f"{sys.executable} -m pytest -x"
    assert cp["mutmut"]["tests_dir"] == "/abs/tests"


def test_copy_setup_cfg_leaves_custom_runner_alone(tmp_path, capsys):
    """Project uses a custom runner (e.g. make test) → don't override, log warn."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text("[mutmut]\nrunner = make test\n", encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/tests")
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    # Custom runner preserved
    assert cp["mutmut"]["runner"] == "make test"
    # Warning logged
    assert "custom" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Bug #142: mutmut's pytest invocation inherits the full parent environment
# with no override, so any pytest11-autoloaded plugin installed in the
# invoking venv (e.g. pytest-testmon) loads into the mutant-evaluation
# pytest process. testmon crashed fingerprinting a source file inside
# mutmut's ephemeral workdir (IsADirectoryError), burning three Gate 2
# rounds at score=0 with zero mutants evaluated before a single mutant was
# scored. Fix: default-deny (PYTEST_DISABLE_PLUGIN_AUTOLOAD=1) + explicit
# allow-list driven by flags already present in the resolved [mutmut]
# runner string.
# ---------------------------------------------------------------------------


def test_mutmut_subprocess_env_disables_plugin_autoload_by_default(tmp_path):
    """Plain default runner (no custom flags) → PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
    set, no PYTEST_ADDOPTS added."""
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    env = _mutmut_subprocess_env(str(workdir))
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert "PYTEST_ADDOPTS" not in env


def test_mutmut_subprocess_env_reenables_xdist_when_runner_has_dash_n(tmp_path):
    """Custom runner with `-n 8 --dist=loadfile` (taskq-advance's actual
    runner shape) must re-enable xdist via PYTEST_ADDOPTS, or parallel test
    execution silently breaks under autoload-disable."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\nrunner = /path/to/venv/bin/python -m pytest -n 8 --dist=loadfile -x --tb=no -q\n",
        encoding="utf-8",
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    env = _mutmut_subprocess_env(str(workdir))
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    assert "-p xdist" in env["PYTEST_ADDOPTS"]


def test_mutmut_subprocess_env_reenables_cov_when_runner_has_cov_flag(tmp_path):
    """--cov=pkg in the runner must re-enable pytest_cov. Uses an absolute
    venv path (not a bare "python3 -m pytest" prefix) so the runner is
    classified custom and preserved verbatim by _copy_setup_cfg_to_workdir
    (Bug #116's prefix-normalisation would otherwise strip --cov before this
    code ever sees it — the runner shape every real generated setup.cfg
    actually uses, see Bug #91)."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\nrunner = /path/to/venv/bin/python -m pytest --cov=taskq_plus -q\n",
        encoding="utf-8",
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    env = _mutmut_subprocess_env(str(workdir))
    assert "-p pytest_cov" in env["PYTEST_ADDOPTS"]


def test_mutmut_subprocess_env_no_addopts_side_effect_on_default_runner(tmp_path):
    """The well-known-runner normalisation path (sys.executable -m pytest,
    no extra flags) must not add PYTEST_ADDOPTS — asserts the negative so a
    future change to the token regexes can't silently start matching `-m`
    or `pytest` themselves."""
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")  # no source cfg
    env = _mutmut_subprocess_env(str(workdir))
    assert "PYTEST_ADDOPTS" not in env


def test_mutmut_subprocess_env_preserves_parent_pytest_addopts(tmp_path, monkeypatch):
    """A developer's own shell-level PYTEST_ADDOPTS must be appended to, not
    clobbered by, the xdist/cov re-enable — losing it would silently change
    unrelated pytest behaviour the developer relies on outside mutmut."""
    monkeypatch.setenv("PYTEST_ADDOPTS", "--strict-markers")
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\nrunner = /path/to/venv/bin/python -m pytest -n 4 -q\n",
        encoding="utf-8",
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    env = _mutmut_subprocess_env(str(workdir))
    assert "--strict-markers" in env["PYTEST_ADDOPTS"]
    assert "-p xdist" in env["PYTEST_ADDOPTS"]


def test_mutmut_subprocess_env_regression_testmon_incident_bug_142(tmp_path):
    """Regression for the reproduced incident (taskq-advance Gate 2, three
    rounds at score=0): a project's runner carried an absolute venv path
    (`/path/to/venv/bin/python -m pytest --testmon -x --tb=no -q`), which
    did not match _WELL_KNOWN_RUNNERS' relative-form prefixes and was left
    untouched (correct — Bug #91/#116 territory). The crash class this fix
    prevents is NOT specific to testmon: any pytest11-autoloaded plugin the
    runner doesn't explicitly ask for is now excluded by
    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1, so a plugin never mentioned in the
    runner string (like the testmon example below) gets no PYTEST_ADDOPTS
    re-enable and cannot autoload into the mutant-evaluation pytest process
    — this test asserts that outcome, not a testmon-specific detector."""
    src_cfg = tmp_path / "setup.cfg"
    src_cfg.write_text(
        "[mutmut]\nrunner = /path/to/venv/bin/python -m pytest --testmon -x --tb=no -q\n",
        encoding="utf-8",
    )
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(tmp_path, str(workdir), "/abs/path/tests")
    env = _mutmut_subprocess_env(str(workdir))
    assert env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"
    # No allow-list entry recognises "--testmon" — nothing re-enables it.
    assert env.get("PYTEST_ADDOPTS", "") == "" or "testmon" not in env["PYTEST_ADDOPTS"]


# ---------------------------------------------------------------------------
# _resolve_test_dir
# ---------------------------------------------------------------------------


def test_resolve_test_dir_project_root_dev_tests(tmp_path):
    """Standard tts-new layout: 03-development/tests wins over root/tests."""
    dev = tmp_path / "03-development" / "tests"
    dev.mkdir(parents=True)
    (tmp_path / "tests").mkdir()
    result = _resolve_test_dir(tmp_path, tmp_path)
    assert result == str(dev.resolve())


def test_resolve_test_dir_project_root_falls_back(tmp_path):
    """No dev/tests → fall back to root/tests, then root/test."""
    (tmp_path / "tests").mkdir()
    result = _resolve_test_dir(tmp_path, tmp_path)
    assert result == str((tmp_path / "tests").resolve())


def test_resolve_test_dir_project_root_test_singular(tmp_path):
    """`test/` (no 's') is also a valid fallback."""
    (tmp_path / "test").mkdir()
    result = _resolve_test_dir(tmp_path, tmp_path)
    assert result == str((tmp_path / "test").resolve())


def test_resolve_test_dir_no_tests_returns_none(tmp_path):
    """No test dir anywhere → None (caller must hard-error)."""
    assert _resolve_test_dir(tmp_path, tmp_path) is None


# ---------------------------------------------------------------------------
# run_mutation_precheck — Bug: paths_to_mutate used as single literal path
# ---------------------------------------------------------------------------


def test_run_mutation_precheck_rejects_missing_paths(tmp_path, monkeypatch):
    """Bug: comma-separated paths_to_mutate was joined as one literal path,
    so src_dir.exists() was always False and the precheck silently returned
    (True, '') — bypassing the TDD-PRECHECK gate entirely.

    Fix: split on commas and fail on any missing entry.
    """
    import core.quality_gate.mutation_enforcer as me

    # Create a partial setup: core/ exists with foo.py, but bar.py is absent.
    core_dir = tmp_path / "core"
    core_dir.mkdir()
    (core_dir / "foo.py").write_text("", encoding="utf-8")
    # bar.py intentionally NOT created.

    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_mutate = core/foo.py,core/bar.py\n",
        encoding="utf-8",
    )

    # Ensure mutmut is found so we don't early-return on the shutil.which check.
    monkeypatch.setattr("shutil.which", lambda _: "/bin/true")
    monkeypatch.setattr("core.utils.lang_patterns.project_language", lambda _: "python")

    result = me.run_mutation_precheck(tmp_path)

    # Must NOT silently return (True, ''); missing paths must be reported.
    assert result != (True, ""), (
        f"BUG: run_mutation_precheck silently returned (True, '') for "
        f"missing core/bar.py. Expected a non-empty failure message. Got: {result}"
    )
    # Missing paths must be reported as a failure, not success (the docstring's
    # own stated intent: "fail on any missing entry").
    assert result[0] is False, (
        f"BUG: run_mutation_precheck returned success=True for missing "
        f"core/bar.py — a misconfigured paths_to_mutate must block, not pass. Got: {result}"
    )
    # The fix reports which paths are missing.
    assert "missing" in result[1] or "bar.py" in result[1], (
        f"Expected failure message mentioning 'missing' or 'bar.py', got: {result}"
    )


def test_resolve_test_dir_subdir_override(tmp_path):
    """When mutmut cwd is a subdir (setup.cfg override), search
    tests/test at the subdir level, not project root."""
    sub = tmp_path / "03-development"
    (sub / "tests").mkdir(parents=True)
    # project-root tests/ exists but should NOT match — cwd is at sub.
    (tmp_path / "tests").mkdir()
    result = _resolve_test_dir(sub, tmp_path)
    assert result == str((sub / "tests").resolve())


def test_resolve_test_dir_subdir_override_fallback(tmp_path):
    """Subdir-override + no tests at subdir level → None.

    We deliberately do not fall back to project root tests/ because the
    override scenario assumes tests are siblings of the source.
    """
    sub = tmp_path / "03-development"
    sub.mkdir()
    (tmp_path / "tests").mkdir()
    assert _resolve_test_dir(sub, tmp_path) is None

def test_l1_mutmut_cache_persistence(tmp_path, monkeypatch):
    """Test L1: precheck starts with a FRESH workdir when no prior cache
    exists. The updated cache is post-copied back to the project.

    With Bug #42 fix, the contract is now:
    - If a prior .mutmut-cache existed in the project, it is stashed before
      mutmut starts and restored after mutmut finishes (the workdir
      contains a copy of the stashed cache, but mutmut's run will overwrite
      it with the fresh result, and the finally block restores the stash).
    - If no prior cache existed, the workdir starts empty; the post-copy
      from the workdir to the project root is the only way the project
      gains a new cache.

    This test exercises the "no prior cache" path (the simpler one).
    """
    import core.quality_gate.mutation_enforcer as me

    # Controlled workdir so we can inspect it during the fake subprocess call
    fake_workdir = tmp_path / "fake_workdir"
    fake_workdir.mkdir()

    mkdtemp_calls: list[str] = []
    stash_dir_path = tmp_path / "fake_stash"
    stash_dir_path.mkdir()
    def fake_mkdtemp(prefix="", **_kw):
        if prefix.startswith("_mutmut_cache_stash"):
            mkdtemp_calls.append(str(stash_dir_path))
            return str(stash_dir_path)
        mkdtemp_calls.append(str(fake_workdir))
        return str(fake_workdir)
    monkeypatch.setattr(me.tempfile, "mkdtemp", fake_mkdtemp)

    # No prior cache in project (intentionally do NOT create .mutmut-cache)

    # Bypass all the setup helpers
    (tmp_path / "src").mkdir()
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _paths: str(tmp_path / "src"))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tmp_path / "tests"))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda _p, _w, _td, **kw: None)
    monkeypatch.setattr(me.shutil, "which", lambda _cmd: "/usr/bin/mutmut")

    workdir_had_cache_before_run: list[bool] = []
    updated_cache = b"updated-cache-bytes"

    def fake_subprocess_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = ""
            stderr = ""

        if cmd[0] == "mutmut" and len(cmd) > 1 and cmd[1] == "run":
            # Record whether workdir already had a cache (it must NOT — no
            # prior cache, no stash, fresh workdir).
            workdir_had_cache_before_run.append((fake_workdir / ".mutmut-cache").exists())
            # Simulate mutmut writing an updated cache after run
            (fake_workdir / ".mutmut-cache").write_bytes(updated_cache)
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_subprocess_run)

    ok, msg = me.run_mutation_precheck(tmp_path)
    assert ok, msg

    # Fresh run: workdir must NOT have had the old cache when mutmut started
    assert workdir_had_cache_before_run == [False], (
        "old .mutmut-cache was pre-copied into workdir — precheck must start fresh"
    )
    # Post-copy: updated cache was written back to project
    assert (tmp_path / ".mutmut-cache").read_bytes() == updated_cache, (
        "updated cache was not post-copied back to project"
    )


# ---------------------------------------------------------------------------
# Bug #42: stash/restore of .mutmut-cache around precheck
# ---------------------------------------------------------------------------


def test_run_mutation_precheck_promotes_workdir_cache_on_success(tmp_path, monkeypatch):
    """Pre-existing cache in project must be preserved after successful precheck."""
    import core.quality_gate.mutation_enforcer as me

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    initial_cache = b"original-cache-bytes"
    (tmp_path / ".mutmut-cache").write_bytes(initial_cache)

    # Separate stash dir from workdir dir (the real code uses two distinct
    # tempfile.mkdtemp calls; this test simulates both).
    stash_dir_path = tmp_path / "fake_stash"
    stash_dir_path.mkdir()
    workdir_path = tmp_path / "fake_workdir"
    workdir_path.mkdir()

    mkdtemp_calls: list[str] = []
    def fake_mkdtemp(prefix="", **_kw):
        if prefix.startswith("_mutmut_cache_stash"):
            mkdtemp_calls.append(str(stash_dir_path))
            return str(stash_dir_path)
        mkdtemp_calls.append(str(workdir_path))
        return str(workdir_path)
    monkeypatch.setattr(me.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _p: str(tmp_path / "src"))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tmp_path / "tests"))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda _p, _w, _td, **kw: None)
    monkeypatch.setattr(me.shutil, "which", lambda _cmd: "/usr/bin/mutmut")

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = ""
            stderr = ""

        if cmd[0] == "mutmut" and cmd[1] == "run":
            (workdir_path / ".mutmut-cache").write_bytes(b"workdir-cache")
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_run)

    me.run_mutation_precheck(tmp_path)

    # Original cache replaced by workdir's output.
    assert (tmp_path / ".mutmut-cache").read_bytes() == b"workdir-cache", (
        "stashed cache was incorrectly restored instead of promoting workdir cache"
    )


def test_run_mutation_precheck_no_partial_cache_left_on_failure(tmp_path, monkeypatch):
    """If no prior cache existed and precheck fails, no partial cache should remain."""
    import core.quality_gate.mutation_enforcer as me

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    # Intentionally do NOT create .mutmut-cache

    fake_workdir = tmp_path / "fake_workdir"
    fake_workdir.mkdir()

    monkeypatch.setattr(me.tempfile, "mkdtemp", lambda **_kw: str(fake_workdir))
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _p: str(tmp_path / "src"))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tmp_path / "tests"))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda _p, _w, _td, **kw: None)
    monkeypatch.setattr(me.shutil, "which", lambda _cmd: "/usr/bin/mutmut")

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 99  # simulate mutmut failure
            stdout = ""
            stderr = "simulated crash"
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_run)

    ok, msg = me.run_mutation_precheck(tmp_path)
    assert not ok

    # No partial cache was left behind.
    assert not (tmp_path / ".mutmut-cache").exists(), (
        "partial .mutmut-cache was left behind after precheck failure"
    )


def test_run_mutation_precheck_passes_autoload_disabled_env_to_mutmut_run(tmp_path, monkeypatch):
    """Bug #142 wiring: the `mutmut run` subprocess.run call inside
    run_mutation_precheck must receive env= with plugin autoload disabled.
    _copy_setup_cfg_to_workdir runs for real (not stubbed) so the workdir's
    setup.cfg exists when _mutmut_subprocess_env reads it back."""
    import core.quality_gate.mutation_enforcer as me

    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()

    captured: list[dict] = []

    def fake_run(cmd, **kwargs):
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        if cmd[0] == "mutmut" and cmd[1] == "run":
            captured.append(kwargs)
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _p: str(tmp_path / "src"))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tmp_path / "tests"))
    monkeypatch.setattr(me.shutil, "which", lambda _cmd: "/usr/bin/mutmut")

    me.run_mutation_precheck(tmp_path)

    assert captured, "mutmut run was never invoked"
    assert captured[0]["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"


def test_apply_mutmut_to_workdir_runs_in_workdir(tmp_path, monkeypatch):
    """Bug #42 safety: mutmut apply must run in the workdir, not the project root."""
    import core.quality_gate.mutation_enforcer as me
    calls: dict = {}

    def fake_run(cmd, **kwargs):
        calls["cmd"] = cmd
        calls["kwargs"] = kwargs
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_run)
    me._apply_mutmut_to_workdir(5, "/tmp/_mutmut_run.abc")
    assert calls["cmd"] == ["mutmut", "apply", "5"]
    assert calls["kwargs"]["cwd"] == "/tmp/_mutmut_run.abc"


# ---------------------------------------------------------------------------
# Bug #105: compute_mutation_score is the publish-side counterpart to
# run_mutation_precheck. finalize-gate's LLM agent runs `mutmut run` from
# project root, where Bug #91's workdir-isolated runner rewrite does not
# apply — on macOS Homebrew Python 3.11+ (no `python` symlink) mutmut 2.x
# crashes with FileNotFoundError. compute_mutation_score runs mutmut in a
# workdir (with the runner fix) AND promotes the cache to project root so
# downstream consumers can read `mutmut results` without rerunning.
# ---------------------------------------------------------------------------


def test_stryker_score_does_not_count_timeout_as_killed(tmp_path):
    """Timeout mutants must count as survived, not killed — matching the
    mutmut path's documented policy (_count_mutmut_results: 'timeout →
    counts as survived, per evaluate_dimension.md: tests took too long,
    mutant may have escaped'). Counting Timeout as Killed inflates the
    score and hides real test performance regressions."""
    import core.quality_gate.mutation_enforcer as me

    reports_dir = tmp_path / "reports" / "mutation"
    reports_dir.mkdir(parents=True)
    (reports_dir / "mutation.json").write_text(json.dumps({
        "files": {
            "src/mod.py": {
                "mutants": [
                    {"status": "Killed"},
                    {"status": "Killed"},
                    {"status": "Timeout"},
                    {"status": "Survived"},
                ]
            }
        }
    }), encoding="utf-8")

    ok, score, msg = me._compute_stryker_score(tmp_path)

    assert ok is True
    # 2 killed / 4 total = 50.0 — Timeout must NOT be added to killed (which
    # would incorrectly give 3/4 = 75.0).
    assert score == 50.0
    assert "killed=2" in msg


def test_compute_mutation_score_fails_when_src_dir_missing(tmp_path, monkeypatch):
    """A missing paths_to_mutate source directory means mutmut never ran —
    the docstring's own contract is 'success: True iff mutmut ran AND
    produced parseable output'. Returning success=True here (score 0.0)
    let a misconfigured setup.cfg silently pass the mutation_testing gate
    dimension instead of blocking it."""
    import core.quality_gate.mutation_enforcer as me

    # tmp_path has no 03-development/src at all — default paths_to_mutate
    # resolves to a directory that doesn't exist.
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, msg = me.compute_mutation_score(tmp_path)

    assert ok is False, f"BUG: compute_mutation_score returned success=True for a missing source dir. Got: {(ok, score, msg)}"
    # Round 35 站2: None, not 0.0 — the framework did not measure.
    assert score is None
    assert "does not exist" in msg


def test_compute_mutation_score_promotes_cache_to_project_root(tmp_path, monkeypatch):
    """Bug #105: on success, workdir cache MUST be copied to project root."""
    import core.quality_gate.mutation_enforcer as me
    # ProjectLayout defaults to 03-development/src + 03-development/tests.
    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        is_results = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            # Bug #108: score is now read from the sqlite cache, not
            # emoji counts. Populate the cache with 2 ok_killed + 1
            # bad_survived so the score is 2/3 * 100 = 66.7.
            _make_fake_mutmut_cache(
                Path(cwd) / ".mutmut-cache",
                ["ok_killed", "ok_killed", "bad_survived"],
            )
            return _R(0, "", "")
        if is_results:
            return _R(0, "Survived 🙁 (1)\n", "")
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, msg = me.compute_mutation_score(tmp_path)

    assert ok, f"compute_mutation_score returned not-ok: {msg}"
    assert score == pytest.approx(66.7), f"expected 2/3*100=66.7, got {score}"
    assert "killed=2" in msg and "survived=1" in msg
    # Bug #105 contract: cache promoted to project root.
    assert (tmp_path / ".mutmut-cache").exists()


def test_compute_mutation_score_does_not_promote_on_failure(tmp_path, monkeypatch):
    """Bug #105: if mutmut crashes, the project-root cache MUST stay untouched
    so callers can distinguish 'we ran mutmut and it failed' from 'we have
    valid prior results'."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        return _R(1, "boom", "mutmut crashed")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, _msg = me.compute_mutation_score(tmp_path)

    assert not ok
    # Round 35 站2: None, not 0.0 — the framework did not measure.
    assert score is None
    assert not (tmp_path / ".mutmut-cache").exists()


def test_compute_mutation_score_publishes_partial_cache_on_timeout(tmp_path, monkeypatch):
    """Bug v26 (2026-08-02 P3 Gate 2 plateau): when mutmut runs out of the
    STALL_TIMEOUTS["mutation"] cap (60 min on Python 3.11 + mutmut 2.x +
    service+storage scope), the workdir cache holds the partial mutants it
    already evaluated. Without this publish, every retry starts from zero —
    which is exactly what bit the run-all-by-workflow P1-P8 run for 3 rounds
    in a row. mutmut 2.x's get_cached_mutation_statuses
    (`mutmut/__init__.py:709-720`) skips non-UNTESTED mutants, so a partial
    cache is a free head-start: publish it so the next call resumes."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            # Pretend mutmut evaluated 2 mutants before the watchdog fired.
            _make_fake_mutmut_cache(
                Path(cwd) / ".mutmut-cache",
                ["ok_killed", "ok_killed"],
            )
            raise subprocess.TimeoutExpired(cmd, 3600)
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, msg = me.compute_mutation_score(tmp_path)

    assert not ok, f"timeout must return ok=False; got {(ok, score, msg)}"
    # Round 35 站2: None, not 0.0 — the framework did not measure.
    assert score is None
    # The contract: project-root cache now exists with the partial data so
    # the next run can resume.
    assert (tmp_path / ".mutmut-cache").exists(), (
        "partial cache must be published to project root on timeout"
    )
    # Spot-check the published cache has the same schema the workdir had.
    import sqlite3
    published = sqlite3.connect(str(tmp_path / ".mutmut-cache"))
    n = published.execute("SELECT COUNT(*) FROM Mutant").fetchone()[0]
    assert n == 2, f"expected 2 partial mutants in published cache, got {n}"
    # And the message tells the operator about the resume affordance.
    assert "partial cache" in msg, f"timeout msg must mention partial cache; got: {msg!r}"
    assert "resume" in msg, f"timeout msg must mention resume affordance; got: {msg!r}"


def test_compute_mutation_score_does_not_publish_empty_cache_on_timeout(tmp_path, monkeypatch):
    """Bug v26 negative case: if mutmut timed out before evaluating ANY
    mutants, the workdir cache is empty / missing. Publishing a zero-byte
    file would make mutmut treat it as a fresh empty cache on the next
    run (the resume path only skips non-UNTESTED rows, not 'cache file
    present but empty'). Skip the publish."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            # Workdir cache is created by mutmut but never gets a row written
            # because it timed out on first evaluation — leave it absent.
            raise subprocess.TimeoutExpired(cmd, 3600)
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, _score, msg = me.compute_mutation_score(tmp_path)

    assert not ok
    assert "partial cache" not in msg, (
        f"timeout with empty workdir cache must NOT mention partial cache; got: {msg!r}"
    )
    assert not (tmp_path / ".mutmut-cache").exists(), (
        "empty workdir cache must NOT be published (would shadow resume)"
    )


def test_compute_mutation_score_general_exception_does_not_publish(tmp_path, monkeypatch):
    """Bug v26 negative case: TimeoutExpired is the only path that gets the
    partial-cache treatment. A generic Exception (e.g. mutmut not installed
    after shutil.which passes the check) must NOT publish — it didn't run
    long enough to have meaningful partial state, and publishing would
    confuse downstream callers into thinking there's resume data."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            # Simulate the workdir cache getting populated then a non-timeout
            # crash (e.g. disk full on the cache copy).
            _make_fake_mutmut_cache(Path(cwd) / ".mutmut-cache", ["ok_killed"])
            raise OSError("disk full")
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, _msg = me.compute_mutation_score(tmp_path)

    assert not ok
    # Round 35 站2: None, not 0.0 — the framework did not measure.
    assert score is None
    assert not (tmp_path / ".mutmut-cache").exists(), (
        "non-timeout exceptions must not publish partial cache"
    )


# ---------------------------------------------------------------------------
# Bugs 5 + 6: multi-value testpaths / pythonpath (space-separated)
# ---------------------------------------------------------------------------


def test_testpaths_multi_value_not_joined_as_single_path(tmp_path):
    """Bug 5: testpaths = 'tests other_tests' must not be joined as one bogus path.

    pytest accepts space-separated testpaths (valid INI syntax). The bug joins
    the whole string as a single relative path, producing the non-existent
    '<cfg_dir>/tests other_tests' — pytest then finds nothing.
    """
    import core.quality_gate.mutation_enforcer as me

    cfg = tmp_path / "setup.cfg"
    cfg.write_text("[tool:pytest]\ntestpaths = tests other_tests\n", encoding="utf-8")
    # Create both directories so the split-resolve produces real absolute paths.
    (tmp_path / "tests").mkdir()
    (tmp_path / "other_tests").mkdir()
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    me._copy_setup_cfg_to_workdir(tmp_path, str(workdir), str(tmp_path / "tests"))
    written = (workdir / "setup.cfg").read_text()
    # Must not contain the bogus joined path.
    assert "tests other_tests" not in written, (
        f"Multi-value testpaths wrongly joined as a single literal path: {written}"
    )


def test_pythonpath_multi_value_not_left_broken(tmp_path):
    """Bug 6: pythonpath = 'src lib' must not be left as a broken relative path.

    pytest accepts space-separated pythonpath entries. The bug treats the
    whole string as one path, resolves it as '<cfg_dir>/src lib' (which does
    not exist), and leaves the broken string in place — causing
    ModuleNotFoundError for both packages.
    """
    import core.quality_gate.mutation_enforcer as me

    cfg = tmp_path / "setup.cfg"
    cfg.write_text("[tool:pytest]\npythonpath = src lib\n", encoding="utf-8")
    # Create both directories so split-resolve produces real absolute paths.
    (tmp_path / "src").mkdir()
    (tmp_path / "lib").mkdir()
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    me._copy_setup_cfg_to_workdir(tmp_path, str(workdir), str(tmp_path / "tests"))
    written = (workdir / "setup.cfg").read_text()
    # Must not leave the broken relative "src lib" string unchanged.
    assert "pythonpath = src lib" not in written, (
        f"Multi-value pythonpath left as broken relative string: {written}"
    )


# ---------------------------------------------------------------------------
# Bug 7: _copy_setup_cfg_to_workdir ignores nested cwd from _resolve_mutmut_workdir
# ---------------------------------------------------------------------------


def test_copy_setup_cfg_uses_nested_cwd_setup_cfg_not_project_root(tmp_path):
    """Bug 7: when _resolve_mutmut_workdir returns a nested cwd that has its
    own setup.cfg, _copy_setup_cfg_to_workdir MUST read that nested setup.cfg,
    not always the project-root one.

    Real scenario: project root has a minimal setup.cfg (no [tool:pytest]
    pythonpath), but 03-development/setup.cfg has pythonpath = src.
    _resolve_mutmut_workdir detects the nested [mutmut] section and returns
    cwd=03-development/. _copy_setup_cfg_to_workdir must use 03-development/
    as the config source so pythonpath is preserved in the workdir copy.
    """
    import core.quality_gate.mutation_enforcer as me

    # Root setup.cfg: has [mutmut] but no pythonpath — the bug would use this.
    (tmp_path / "setup.cfg").write_text(
        "[mutmut]\npaths_to_mutate = 03-development/src\n",
        encoding="utf-8",
    )
    # Nested cwd has a setup.cfg with pythonpath.
    nested = tmp_path / "03-development"
    nested.mkdir()
    (nested / "setup.cfg").write_text(
        "[tool:pytest]\npythonpath = src\n",
        encoding="utf-8",
    )
    src_dir = nested / "src"
    src_dir.mkdir()
    tests_dir = nested / "tests"
    tests_dir.mkdir()

    # Simulate what run_mutation_precheck does: pass cwd=nested.
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    me._copy_setup_cfg_to_workdir(tmp_path, str(workdir), str(tests_dir), cwd=nested)

    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    # The workdir setup.cfg must contain the pythonpath from the nested
    # 03-development/setup.cfg, NOT whatever the root setup.cfg has.
    # If Bug 7 is present, pythonpath will be absent or come from root.
    assert cp.has_option("tool:pytest", "pythonpath"), (
        "pythonpath missing from workdir setup.cfg — "
        "_copy_setup_cfg_to_workdir read project-root setup.cfg instead of "
        "the nested cwd's setup.cfg"
    )
    assert cp["tool:pytest"]["pythonpath"] == str(src_dir.resolve()), (
        f"pythonpath should be resolved to {src_dir.resolve()}, "
        f"got {cp['tool:pytest']['pythonpath']!r}"
    )


# Bug #105 (follow-up): when workdir cache never materializes (all source
# excluded), a pre-existing project-root cache must be deleted so downstream
# LLM agents cannot read stale scores.
def test_stale_cache_removed_when_workdir_cache_absent(tmp_path, monkeypatch):
    """When workdir cache never materializes, a stale project-root cache must be deleted."""
    import core.quality_gate.mutation_enforcer as me

    # Pre-existing stale cache at project root.
    stale_cache = tmp_path / ".mutmut-cache"
    stale_cache.write_text("old stale data")

    # Minimal project layout.
    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    # Fake mutmut run that produces 0 mutants (all excluded → no cache created
    # in workdir). The workdir cache (.mutmut-cache) will NOT exist.
    class FakeRes:
        returncode = 0
        stdout = "TotalMutants = 0\n"
        stderr = ""

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results":
            return FakeRes()
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    ok, score, msg = me.compute_mutation_score(tmp_path)

    # This test's subject is the stale cache, and it stays the subject: a run
    # that produced no workdir cache must not leave a prior run's score
    # readable at project root.
    assert not stale_cache.exists(), (
        f"Stale cache should be deleted, but still exists at {stale_cache}"
    )
    # Round 80 站2 changed the verdict this fixture produces. It fakes a run
    # with `TotalMutants = 0` and no workdir cache, which is the zero-mutant
    # path — previously `ok=True, score=0.0`, now unscoreable, because nothing
    # was mutated and 0.0 is what a suite that killed nothing scores. The
    # `assert ok` that used to be the first line here was incidental to the
    # cache question; asserting the contract is the honest replacement.
    assert ok is False, f"expected unscoreable for a zero-mutant run, got {msg!r}"
    assert score is None, (
        f"a run that mutated nothing must not hand the gate a number; got {score!r}"
    )
    # Pinned to the refusal's own words. `ok is False` alone was green with the
    # refusal removed, because the fall-through then divides by a zero total
    # and the broad handler returns "Error running mutmut: division by zero" —
    # also (False, None). The counter-proof found that, not a code read.
    assert "0 mutants" in msg, (
        f"the verdict has to say nothing was mutated, not merely fail; got {msg!r}"
    )


def test_compute_mutation_score_uses_sys_executable_for_runner(tmp_path, monkeypatch):
    """Bug #91 / #105: setup.cfg rewrite pins the runner to sys.executable so
    mutmut 2.x's hardcoded `python` fallback never gets a chance to crash on
    macOS Homebrew Python 3.11+ (no `python` symlink)."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")
    (tmp_path / "setup.cfg").write_text("[metadata]\nname=proj\n")

    captured_setup_cfgs: list = []

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            cfg_text = (Path(cwd) / "setup.cfg").read_text()
            captured_setup_cfgs.append(cfg_text)
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    me.compute_mutation_score(tmp_path)

    assert captured_setup_cfgs, "workdir setup.cfg was never created"
    workdir_cfg = captured_setup_cfgs[0]
    # Bug #91 contract: runner must be sys.executable, not bare `python`.
    # ConfigParser writes with spaces around `=`, so match accordingly.
    assert f"runner = {sys.executable} -m pytest" in workdir_cfg, (
        f"runner not pinned to sys.executable; got:\n{workdir_cfg}"
    )


def test_compute_mutation_score_passes_autoload_disabled_env_to_mutmut_run(tmp_path, monkeypatch):
    """Bug #142 wiring: the `mutmut run` subprocess.run call inside
    compute_mutation_score must receive env= with plugin autoload disabled.
    Mirrors test_compute_mutation_score_uses_sys_executable_for_runner's
    pattern — real workdir path, _copy_setup_cfg_to_workdir runs for real."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")
    (tmp_path / "setup.cfg").write_text("[metadata]\nname=proj\n")

    captured: list[dict] = []

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            captured.append(kwargs)
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    me.compute_mutation_score(tmp_path)

    assert captured, "mutmut run was never invoked"
    assert captured[0]["env"]["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] == "1"


def test_compute_mutation_score_no_mutmut_returns_no_score(tmp_path, monkeypatch):
    """Bug #105: if mutmut is not installed, return cleanly rather than
    crashing, so the gate prompt can surface a blocking message.

    Round 35 站2 renamed this: the score is None, not zero. An uninstalled
    tool is the clearest case of the distinction — nothing was mutated, so
    there is no ratio, and "0% of mutants killed" would be a claim about the
    project's tests that nobody made.
    """
    import core.quality_gate.mutation_enforcer as me

    monkeypatch.setattr(me.shutil, "which", lambda name: None if name == "mutmut" else "/usr/bin/python3")

    ok, score, msg = me.compute_mutation_score(tmp_path)
    assert not ok
    # Round 35 站2: None, not 0.0 — the framework did not measure.
    assert score is None
    assert "mutmut not installed" in msg.lower()


def test_cmd_mutation_test_score_exits_zero_on_success(tmp_path, monkeypatch):
    """Bug #105: the CLI command must exit 0 on success and print machine-readable JSON."""
    import core.quality_gate.mutation_enforcer as me
    from harness_cli import cmd_mutation_test_score

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        cwd = kwargs.get("cwd", "")
        is_run = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "run"
        is_results = isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results"
        if is_run and cwd.startswith("/tmp/_mutmut_score."):
            # Bug #108: score is now read from the sqlite cache.
            # 1 ok_killed + 2 bad_survived → 1/3 * 100 = 33.3.
            _make_fake_mutmut_cache(
                Path(cwd) / ".mutmut-cache",
                ["ok_killed", "bad_survived", "bad_survived"],
            )
            return _R(0, "", "")
        if is_results:
            return _R(0, "Survived 🙁 (2)\n", "")
        return _R(0, "", "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)

    import argparse
    import io
    import contextlib
    args = argparse.Namespace(project=str(tmp_path))
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = cmd_mutation_test_score(args)
    out = buf.getvalue().strip()
    assert rc == 0, f"expected exit 0, got {rc}; output={out!r}"
    payload = json.loads(out)
    assert payload["success"] is True
    assert payload["score"] == pytest.approx(33.3)
    assert payload["cache_path"] == str(tmp_path / ".mutmut-cache")


class _R:
    """Lightweight stand-in for subprocess.CompletedProcess (avoids the
    'R redefined inside a function' Pyright warning)."""
    def __init__(self, returncode: int, stdout: str, stderr: str) -> None:
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


# ---------------------------------------------------------------------------
# _find_source_setup_cfg (Bug #106b: nested layout discovery)
# ---------------------------------------------------------------------------


def test_find_source_setup_cfg_returns_root_when_present(tmp_path):
    """Bug #106b: root-level setup.cfg wins when both exist."""
    project = tmp_path / "proj"
    project.mkdir()
    root_cfg = project / "setup.cfg"
    root_cfg.write_text("[tool:pytest]\n", encoding="utf-8")
    (project / "03-development").mkdir()
    (project / "03-development" / "setup.cfg").write_text(
        "[tool:pytest]\npythonpath = src\n", encoding="utf-8"
    )
    assert _find_source_setup_cfg(project) == root_cfg


def test_find_source_setup_cfg_falls_back_to_nested(tmp_path):
    """Bug #106b: when no root setup.cfg, use 03-development/setup.cfg.

    This is the actual production case: integration-test has the project's
    setup.cfg under 03-development/ (the ProjectLayout.phase3_development_dir),
    not at project root.
    """
    project = tmp_path / "proj"
    project.mkdir()
    (project / "03-development").mkdir()
    nested_cfg = project / "03-development" / "setup.cfg"
    nested_cfg.write_text("[tool:pytest]\npythonpath = src\n", encoding="utf-8")
    assert _find_source_setup_cfg(project) == nested_cfg


def test_find_source_setup_cfg_returns_none_when_neither_exists(tmp_path):
    """Bug #106b: no setup.cfg anywhere returns None (caller falls through to
    the 'no setup.cfg' branch that generates a minimal config)."""
    project = tmp_path / "proj"
    project.mkdir()
    assert _find_source_setup_cfg(project) is None


def test_copy_setup_cfg_reads_nested_layout_and_promotes_pythonpath_bug_106b(tmp_path):
    """Bug #106b: end-to-end — a project with setup.cfg under 03-development/
    has its pythonpath preserved (not dropped) when copied to workdir.

    This is the regression that broke the integration-test finalize-gate:
    the function used to look for project/setup.cfg only, hit the
    'no setup.cfg' branch, and generated a minimal config without
    pythonpath = src, causing ModuleNotFoundError on taskq.
    """
    project = tmp_path / "proj"
    project.mkdir()
    dev = project / "03-development"
    dev.mkdir()
    src_dir = dev / "src"
    src_dir.mkdir()
    (src_dir / "taskq").mkdir()
    (src_dir / "taskq" / "__init__.py").write_text("", encoding="utf-8")
    (dev / "setup.cfg").write_text(
        "[tool:pytest]\npythonpath = src\naddopts = -ra\n",
        encoding="utf-8",
    )
    tests_dir = dev / "tests"
    tests_dir.mkdir()
    workdir = project / "workdir"
    workdir.mkdir()
    _copy_setup_cfg_to_workdir(project, str(workdir), str(tests_dir))
    cp = configparser.ConfigParser()
    cp.read(str(workdir / "setup.cfg"), encoding="utf-8")
    # pythonpath must be promoted to absolute (Bug #106)
    assert cp["tool:pytest"]["pythonpath"] == str(src_dir.resolve())
    # addopts must be preserved (we only rewrite specific keys)
    assert cp["tool:pytest"]["addopts"] == "-ra"


# ---------------------------------------------------------------------------
# _count_mutmut_results (Bug #108: read score from sqlite cache)
# ---------------------------------------------------------------------------


def _make_fake_mutmut_cache(path: Path, statuses: list[str]) -> None:
    """Create a fake mutmut 2.x cache with the right schema and the given
    Mutant.status rows. Mirrors what mutmut 2.x actually writes.
    """
    import sqlite3
    db = sqlite3.connect(str(path))
    db.executescript(
        """
        CREATE TABLE SourceFile (id INTEGER PRIMARY KEY, filename TEXT);
        CREATE TABLE Mutant (
            id INTEGER PRIMARY KEY,
            srcfile_id INTEGER,
            line INTEGER,
            column INTEGER,
            status TEXT
        );
        INSERT INTO SourceFile VALUES (1, 'fake.py');
        """
    )
    for i, status in enumerate(statuses, start=1):
        db.execute(
            "INSERT INTO Mutant VALUES (?, ?, ?, ?, ?)",
            (i, 1, 1, 0, status),
        )
    db.commit()
    db.close()


def test_count_mutmut_results_typical_mix_bug_108(tmp_path):
    """Bug #108: typical mix of ok_killed and bad_survived is counted
    correctly. The previous emoji-counting logic would report 0 killed
    because mutmut results only prints 🙁 for survivors.
    """
    cache = tmp_path / ".mutmut-cache"
    _make_fake_mutmut_cache(
        cache,
        ["ok_killed"] * 113 + ["bad_survived"] * 115,
    )
    killed, survived = _count_mutmut_results(cache)
    assert killed == 113
    assert survived == 115


def test_count_mutmut_results_timeout_and_suspicious_count_as_survived(tmp_path):
    """Bug #108: per evaluate_dimension.md, timeout and suspicious mutants
    count as survived (the test infrastructure couldn't definitively kill
    them in reasonable time).
    """
    # Round 133: the names come from mutmut. This test used to spell them
    # "timeout" and "suspicious", as the query did, and mutmut writes neither.
    from mutmut import BAD_SURVIVED, BAD_TIMEOUT, OK_KILLED, OK_SUSPICIOUS

    cache = tmp_path / ".mutmut-cache"
    _make_fake_mutmut_cache(
        cache, [OK_KILLED, BAD_SURVIVED, BAD_TIMEOUT, OK_SUSPICIOUS],
    )
    killed, survived = _count_mutmut_results(cache)
    assert killed == 1
    assert survived == 3


def _run_with_exit_code(entry, tmp_path, monkeypatch, code, results=""):
    """Call *entry* with a mutmut that exits *code*, having killed one mutant
    and timed out on another."""
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src" / "pkg"
    src.mkdir(parents=True)
    (src / "mod.py").write_text("def f():\n    return 1\n")
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir()
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        if cmd[:2] == ["mutmut", "run"]:
            _make_fake_mutmut_cache(
                Path(kwargs["cwd"]) / ".mutmut-cache", ["ok_killed", "bad_timeout"])
            return _R(code, "", "")
        return _R(0, results, "")

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(
        me.shutil, "which", lambda n: "/usr/bin/mutmut" if n == "mutmut" else None)
    return getattr(me, entry)(tmp_path)


@pytest.mark.parametrize("code", [2, 4, 6, 8, 14])
def test_an_exit_code_that_carries_verdicts_is_a_measurement(tmp_path, monkeypatch, code):
    """Round 133: mutmut ORs 2 (survived), 4 (timed out) and 8 (suspicious)."""
    ok, score, msg = _run_with_exit_code(
        "compute_mutation_score", tmp_path, monkeypatch, code)
    assert (ok, score) == (True, 50.0), msg


@pytest.mark.parametrize("code", [1, 3, 7, -9, -6, 126, 127])
def test_an_exit_code_that_reports_a_failure_is_not_a_measurement(tmp_path, monkeypatch, code):
    """Bit 0 is mutmut's fatal error; a signal or a shell code is not a mask."""
    ok, score, _msg = _run_with_exit_code(
        "compute_mutation_score", tmp_path, monkeypatch, code)
    assert (ok, score) == (False, None)


def test_the_precheck_does_not_pass_on_timeouts(tmp_path, monkeypatch):
    ok, msg = _run_with_exit_code(
        "run_mutation_precheck", tmp_path, monkeypatch, 4,
        results="Timed out ⏰ (1)\n\n---- mod.py (1) ----\n\n2\n")
    assert not ok
    assert "1 surviving mutant" in msg


def test_count_mutmut_results_ignores_pending_and_infra_failures(tmp_path):
    """Bug #108: pending/checking/no_tests/skipped/check_failed are
    infrastructure states, not mutant verdicts. They should be ignored
    (not counted as killed OR survived).
    """
    cache = tmp_path / ".mutmut-cache"
    _make_fake_mutmut_cache(
        cache,
        ["ok_killed", "pending", "checking", "no_tests", "skipped", "check_failed"],
    )
    killed, survived = _count_mutmut_results(cache)
    assert killed == 1
    assert survived == 0


def test_count_mutmut_results_missing_cache_returns_zeros(tmp_path):
    """Bug #108: missing cache file → (0, 0). Caller treats as no score."""
    cache = tmp_path / "does-not-exist"
    killed, survived = _count_mutmut_results(cache)
    assert killed == 0
    assert survived == 0


# ---------------------------------------------------------------------------
# Bug: mutmut results returncode never checked
# ---------------------------------------------------------------------------


def test_mutmut_results_crash_returns_false(tmp_path, monkeypatch):
    """mutmut results returning non-zero must be treated as a precheck failure.

    A crashed mutmut results subprocess (returncode=1, empty stdout, non-empty
    stderr) was treated as a clean precheck pass because `out = res.stdout.strip()`
    evaluated to '' and `if out:` was False, causing `_precheck_ok = True`.
    The fix checks `res.returncode != 0` before reading stdout.
    """
    import core.quality_gate.mutation_enforcer as me

    # Minimal project layout so run_mutation_precheck doesn't early-exit.
    src = tmp_path / "03-development" / "src"
    src.mkdir(parents=True)
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_run(cmd, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results":
            # mutmut results crashes: this is the bug we're testing
            class ErrorResult:
                returncode = 1
                stdout = ""
                stderr = "mutmut: error: no results yet"
            return ErrorResult()
        # mutmut run succeeds
        class SuccessResult:
            returncode = 0
            stdout = ""
            stderr = ""
        return SuccessResult()

    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me, "_write_survivors_artifact", lambda *a, **k: None)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "03-development/src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _paths: str(src))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tests))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda _p, _w, _td, **kw: None)

    ok, msg = me.run_mutation_precheck(tmp_path)
    assert ok is False, f"Expected False for crashed mutmut results, got ({ok}, {msg!r})"
    assert "return code 1" in msg, f"Expected error message to mention return code, got: {msg!r}"


# Bug: corrupt sqlite cache indistinguishable from zero mutants
# ---------------------------------------------------------------------------


def test_zero_mutants_from_corrupt_cache_returns_false(tmp_path, monkeypatch):
    """Zero mutants from sqlite but non-zero from text output must fail.

    When `_count_mutmut_results` returns (0, 0) because the sqlite cache is
    corrupt or unreadable, but `mutmut results` stdout contains a non-zero
    TotalMutants line, `compute_mutation_score` must return False — not a false
    clean pass — so that a corrupt cache cannot report a passing score.
    """
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src"
    src.mkdir(parents=True)
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    def fake_count(*a, **k):
        return (0, 0)  # sqlite says 0 (corrupt cache)

    class FakeRes:
        returncode = 0
        stdout = "TotalMutants = 42\nSurvived(3)"
        stderr = ""

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results":
            return FakeRes()
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(me, "_count_mutmut_results", fake_count)
    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me, "_write_survivors_artifact", lambda *a, **k: None)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "03-development/src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _paths: str(src))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tests))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda _p, _w, _td, **kw: None)

    ok, score, msg = me.compute_mutation_score(tmp_path)
    assert ok is False, f"Expected False for corrupt-cache mismatch, got ({ok}, {score}, {msg!r})"
    assert "42" in msg, f"Expected error message to mention text-output total 42, got: {msg!r}"


# Bug: bare except swallows sqlite errors, making them indistinguishable from zero mutants
# --------------------------------------------------------------------------------------


def test_sqlite_error_not_swallowed_as_zero_mutants(tmp_path, monkeypatch):
    """Sqlite failures in _count_mutmut_results must propagate as errors.

    A bare `except Exception: return 0, 0` was swallowing all sqlite failures
    (locked db, corrupt file, missing table). The fix re-raises specific
    exceptions (sqlite3.Error, OSError, IOError) so compute_mutation_score's
    broad `except Exception` handler converts them to a (False, 0.0, "Error...")
    failure response instead of a false clean pass.
    """
    import sqlite3
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src"
    src.mkdir(parents=True)
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text("def test_x(): pass\n")

    # _count_mutmut_results reads from workdir_cache = Path(workdir)/".mutmut-cache".
    # compute_mutation_score creates workdir via tempfile.mkdtemp(...).
    # We mock mkdtemp to return a predictable path so we can create the cache there.
    fake_workdir = tmp_path / "_mutmut_workdir"
    fake_workdir.mkdir()

    def fake_mkdtemp(prefix=None, dir=None):
        return str(fake_workdir)

    # Create the cache file that _count_mutmut_results will try to open.
    # Content doesn't matter since sqlite3.connect is patched to raise.
    (fake_workdir / ".mutmut-cache").write_text("dummy", encoding="utf-8")

    def raising_connect(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    class FakeRes:
        returncode = 0
        stdout = "TotalMutants = 0\n"
        stderr = ""

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[1] == "results":
            return FakeRes()
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(sqlite3, "connect", raising_connect)
    monkeypatch.setattr(me.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me, "_write_survivors_artifact", lambda *a, **k: None)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "03-development/src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _paths: str(src))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tests))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda *a, **kw: None)

    ok, score, msg = me.compute_mutation_score(tmp_path)
    # Before fix: ok=True, score=0.0, msg="mutmut produced 0 mutants" — sqlite error
    #              swallowed as zero mutants (false clean pass).
    # After fix:  ok=False, error message from compute_mutation_score's broad
    #             except Exception handler mentioning the sqlite error.
    assert ok is False, (
        f"Expected ok=False when sqlite raises OperationalError, "
        f"got ok={ok}, score={score}, msg={msg!r}"
    )
    assert "OperationalError" in msg or "database is locked" in msg, (
        f"Expected error message to mention the sqlite error, got: {msg!r}"
    )


# ---------------------------------------------------------------------------
# Round: _compute_mutation_score must restore a mutant left by a killed
# mutmut subprocess (custody() parity with run_mutation_precheck)
# ---------------------------------------------------------------------------


def test_compute_mutation_score_restores_source_when_subprocess_is_killed(tmp_path, monkeypatch):
    """A mutmut child killed externally mid-mutant must not leave the mutant behind.

    mutmut mutates ``paths_to_mutate`` files in place at their real project
    path (see ``source_tree_lock.py`` / ``tree_custody.py`` docstrings).
    ``run_mutation_precheck`` wraps its identical ``mutmut run`` subprocess
    call in ``core.tree_custody.custody()``, which restores + byte-verifies
    the watched files in a ``finally`` regardless of how the subprocess
    exits. ``_compute_mutation_score`` — the function actually invoked by
    the live `harness_cli.py mutation-test-score` CLI path — historically
    guarded the same call with ``source_tree_lock`` alone, which serialises
    concurrent readers but does nothing to restore a mutant left by a killed
    child. taskq-new reproduced this exact gap: an agent's `kill -9`/`pkill`
    of a stalled mutmut/pytest child (not raising `TimeoutExpired` — an
    *external* kill of the child, distinct from `run_isolated`'s own
    internal timeout) left mutated source shipped in a release commit
    (`1745c79 release(P6): Gate4 PASS score=94.6`, three files).

    This simulates exactly that: the fake `run_isolated` mutates the
    watched file on disk (as mutmut would mid-mutant) and returns a
    completed-process-shaped result with a signal-killed returncode
    (-9) *without raising* — precisely what `subprocess.Popen.communicate()`
    returns when an unrelated process SIGKILLs the child, as opposed to
    `run_isolated`'s own timeout path which raises `TimeoutExpired`.
    """
    import core.quality_gate.mutation_enforcer as me

    src = tmp_path / "03-development" / "src"
    src.mkdir(parents=True)
    tests = tmp_path / "03-development" / "tests"
    tests.mkdir(parents=True)
    (tests / "test_x.py").write_text("def test_x(): pass\n", encoding="utf-8")

    watched_file = src / "module.py"
    original_content = "def f():\n    return 1\n"
    watched_file.write_text(original_content, encoding="utf-8")

    fake_workdir = tmp_path / "_mutmut_workdir"
    fake_workdir.mkdir()

    def fake_mkdtemp(prefix=None, dir=None):
        return str(fake_workdir)

    def fake_run(cmd, *args, **kwargs):
        if isinstance(cmd, list) and len(cmd) >= 2 and cmd[0] == "mutmut" and cmd[1] == "run":
            # Simulate mutmut mid-mutant: the live source file is rewritten
            # exactly as an applied-but-unreverted mutant would be, then the
            # child is reported as SIGKILLed (-9) with no exception raised —
            # the shape an external `kill -9`/`pkill` of the child produces,
            # NOT `run_isolated`'s own TimeoutExpired path.
            watched_file.write_text("def f():\n    return 2\n", encoding="utf-8")

            class Killed:
                returncode = -9
                stdout = ""
                stderr = ""
            return Killed()
        class R:
            returncode = 0
            stdout = ""
            stderr = ""
        return R()

    monkeypatch.setattr(me.tempfile, "mkdtemp", fake_mkdtemp)
    monkeypatch.setattr(me, "run_isolated", fake_run)
    monkeypatch.setattr(me.shutil, "which", lambda name: "/usr/bin/mutmut" if name == "mutmut" else None)
    monkeypatch.setattr(me, "_resolve_mutmut_workdir", lambda _p: (tmp_path, "03-development/src"))
    monkeypatch.setattr(me, "_is_editable_install", lambda _p: False)
    monkeypatch.setattr(me, "_read_paths_to_exclude", lambda _p: [])
    monkeypatch.setattr(me, "_detect_data_only_files", lambda _p: [])
    monkeypatch.setattr(me, "_abs_paths_to_mutate", lambda _cwd, _paths: str(src))
    monkeypatch.setattr(me, "_resolve_test_dir", lambda _cwd, _p: str(tests))
    monkeypatch.setattr(me, "_copy_setup_cfg_to_workdir", lambda *a, **kw: None)

    ok, score, msg = me.compute_mutation_score(tmp_path)

    assert ok is False, (
        f"external kill (returncode -9) must be reported as a failed run, "
        f"got ok={ok}, score={score}, msg={msg!r}"
    )
    assert watched_file.read_text(encoding="utf-8") == original_content, (
        "BUG: the mutant survived on disk after a killed mutmut child — "
        "_compute_mutation_score is not custody()-protected like its "
        "run_mutation_precheck sibling, so the next `git add -A` release "
        "commit would ship this mutant as if it were real project code "
        "(reproduces taskq-new's 1745c79 incident)."
    )

    from core.tree_custody import open_custody_ids
    assert open_custody_ids(tmp_path) == [], (
        "custody was left open after the call returned — a subsequent "
        "release commit would be blocked by assert_no_open_custody() even "
        "though the tree was actually restored cleanly"
    )

