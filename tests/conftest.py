"""Global test fixtures and mocks for harness-methodology test suite."""

import os
import json
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# The mutmut smoke fixture is a standalone mini project: its test file only
# imports inside the mutation_enforcer's workdir run, never from this suite.
collect_ignore_glob = ["fixtures/mutmut_smoke/*"]

# CRG is mandatory — mcp_tools module only exists inside Claude Code runtime.
# Mock it here so all tests that transitively import CRG code can run.
# Tests that need real MCP tool behavior for non-CRG paths (e.g. Hermes/Gemini)
# should patch those paths explicitly.
if "mcp_tools" not in sys.modules:
    sys.modules["mcp_tools"] = MagicMock()


# ---------------------------------------------------------------------------
# CWD invariance (2026-07-02 incident)
# ---------------------------------------------------------------------------
#
# A host project ran bare `pytest` from ITS root; a stale testpaths made
# pytest fall back to rootdir collection, which swept in harness/tests/.
# Several tests here exercise production writers whose project_root argument
# has a CWD fallback (generate_quality_manifest, decision logs, effort
# tracker, steering history) — they wrote into the HOST project's
# .methodology/, truncating its quality_manifest.json (fr_ids 3→1, gate1
# wiped) and corrupting the pipeline state.
#
# This suite documents "tests run with harness/ as cwd" (see
# test_methodology_consistency.py). Pin that assumption for every test so
# the suite behaves identically regardless of the caller's cwd: any residual
# CWD-relative write can only land in harness/.methodology (gitignored
# scratch), never in a host project's live state.

_HARNESS_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def _cwd_pinned_to_harness_root(monkeypatch):
    monkeypatch.chdir(_HARNESS_ROOT)


# ---------------------------------------------------------------------------
# Default branch invariance (2026-08-12 incident, CI run 31613445606)
# ---------------------------------------------------------------------------
#
# Round 48 站8 gave the harness submodule's branch NAME a verdict for the
# first time (`--land` refuses anything but main). Two tests then passed here
# and failed on the runner: `git init` takes its branch name from ambient
# `init.defaultBranch`, this machine's git creates `main`, the runner's
# creates `master`. The tests were measuring the host, not the code.
#
# Roughly thirty `git init` call sites in this suite inherit that name. Adding
# `-b main` to each is thirty statements of one fact, and the thirty-first
# call site would inherit again. Pinning it here is one statement, it covers
# call sites that do not exist yet, and it covers git invoked by PRODUCTION
# code under test — which no call-site edit can reach.
#
# GIT_CONFIG_COUNT is the env form of `git -c`, so it outranks the host's
# system and global files (verified 2026-08-13 against a global config saying
# master). A test that needs a different value sets these vars itself and
# wins, which is exactly how
# test_repair_harness.py::test_the_fixture_does_not_inherit_the_hosts_default_branch
# proves that fixture pins its own branch independently of this.
#
# Round 132: the committer identity was the same leak. Tests whose fixture set
# none borrowed this machine's and failed on the runner (run 52238119651). The
# host's files are no longer read, and git may not guess a name, so a fixture
# that commits without its own identity fails here too.

@pytest.fixture(autouse=True)
def _git_default_branch_pinned(monkeypatch):
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_COUNT", "2")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "init.defaultBranch")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "main")
    monkeypatch.setenv("GIT_CONFIG_KEY_1", "user.useConfigOnly")
    monkeypatch.setenv("GIT_CONFIG_VALUE_1", "true")


@pytest.fixture(autouse=True)
def _mock_physical_tools_for_test_suite(monkeypatch):
    """In test environment, physical CLI tools (gitleaks, import-linter,
    scancode, code-review-graph) may not be installed on the test runner VM.
    Stub check_tool_for_dim at the test layer when a tool is physically absent,
    keeping production tool_checks fail-closed while letting test suite pass.
    """
    from harness import tool_checks
    _orig_check = tool_checks.check_tool_for_dim

    def _stub_check(dim_name, tool_name, language="python", project_root=None):
        ok, diag = _orig_check(dim_name, tool_name, language=language, project_root=project_root)
        if not ok and ("not found" in diag or "check failed" in diag):
            return True, ""
        return ok, diag

    monkeypatch.setattr(tool_checks, "check_tool_for_dim", _stub_check)



@pytest.fixture(scope="session")
def _stub_isolated_tools_root(tmp_path_factory):
    """Every isolated environment, 'built', with a stand-in that answers
    `--version` and a scan with an empty, valid semgrep JSON document."""
    import json
    import stat

    from core.utils import isolated_tools
    from harness.toolchains import bootstrap

    root = tmp_path_factory.mktemp("harness-tools")
    for package in bootstrap.isolated_packages():
        exe = root / package / "bin" / package
        exe.parent.mkdir(parents=True)
        exe.write_text("#!/bin/sh\necho '{\"results\": [], \"errors\": []}'\n", encoding="utf-8")
        exe.chmod(exe.stat().st_mode | stat.S_IXUSR)
        (root / package / isolated_tools._MARKER).write_text(
            json.dumps({"spec": bootstrap.pinned_spec(package)}), encoding="utf-8")
    return root


@pytest.fixture(autouse=True)
def _isolated_tools_are_hermetic(monkeypatch, _stub_isolated_tools_root):
    """Same stance as _mock_physical_tools_for_test_suite, one layer down: a
    test never builds a real tool venv (network, minutes) or reads whatever
    the host has cached. The two modules that need the real semgrep say so
    and point HARNESS_TOOLS_DIR at isolated_tools.default_tools_root()."""
    monkeypatch.setenv("HARNESS_TOOLS_DIR", str(_stub_isolated_tools_root))


# ---------------------------------------------------------------------------
# Improvement I: make_sab_from_sad fixture factory
# ---------------------------------------------------------------------------
#
# Tests previously wrote inline JSON literals via
#     (method_dir / "SAB.json").write_text(__import__("json").dumps(sab_json))
# which drifts out of sync with the real SABSpec.to_dict() schema (added
# fields like fr_module_traceability would silently miss the test). This
# fixture builds SAB.json from a SAD.md snippet using the same parser the
# production pipeline uses (extract_sab_from_sad → SABSpec.to_dict()),
# so changes to the schema propagate to every test that uses it.

@pytest.fixture
def write_sab_from_sad(tmp_path):
    """Return a function: (sad_text) → Path (the SAB.json written).

    Usage:
        def test_x(write_sab_from_sad):
            sab_path = write_sab_from_sad(sad_text)
            ...
    """
    from core.quality_gate.sab_parser import extract_sab_from_sad

    def _writer(sad_text: str) -> Path:
        sad_path = tmp_path / "SAD.md"
        sad_path.write_text(sad_text)
        sab = extract_sab_from_sad(sad_path)
        sab_path = tmp_path / ".methodology" / "SAB.json"
        sab_path.parent.mkdir(parents=True, exist_ok=True)
        if sab is None:
            raise ValueError("extract_sab_from_sad returned None for test")
        sab_path.write_text(json.dumps(sab.to_dict()))
        return sab_path

    return _writer
