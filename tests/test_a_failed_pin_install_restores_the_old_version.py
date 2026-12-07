"""A pin uninstalled before an install that then fails is put back.

Round 118 review F5. ad731d9c uninstalls a pinned distribution installed at
another version before `pip install` (an in-place 32.4.1 -> 33.0.0 upgrade
deletes licensedcode-index's files). Nothing reinstalled it when the install
failed — offline, a resolver conflict — so a tool an in-place upgrade would
have left at its old version was gone. Same in env_repair's caller.
"""
from __future__ import annotations

import subprocess

from scripts import bootstrap_env


def _runner(install_rc: int):
    calls: list[list[str]] = []

    def run(argv, **_k):
        calls.append(list(argv))
        if "-c" in argv and argv[-1].startswith("scancode-toolkit=="):
            return subprocess.CompletedProcess(argv, 3, "scancode-toolkit 32.4.1 installed, pin is 33.0.0\n", "")
        if argv[2:4] == ["pip", "install"] and "scancode-toolkit==33.0.0" in argv:
            return subprocess.CompletedProcess(argv, install_rc, "", "ERROR: network unreachable")
        return subprocess.CompletedProcess(argv, 0, "", "")

    return run, calls


ARGS = ("scancode-toolkit==33.0.0", "mutmut==3.3.1")


def test_a_failed_install_reinstalls_what_was_uninstalled():
    run, calls = _runner(install_rc=1)
    proc = bootstrap_env.install_replacing_stale_pins("py", ARGS, run=run)
    assert proc.returncode == 1
    installs = [c for c in calls if c[2:4] == ["pip", "install"]]
    assert installs[-1][4:] == ["scancode-toolkit==32.4.1"]
    assert "restored scancode-toolkit==32.4.1" in proc.stderr
    assert "network unreachable" in proc.stderr


def test_a_successful_install_restores_nothing():
    """Counterexample: the new pin is in place; the old version stays out."""
    run, calls = _runner(install_rc=0)
    proc = bootstrap_env.install_replacing_stale_pins("py", ARGS, run=run)
    assert proc.returncode == 0
    assert [c[4:] for c in calls if c[2:4] == ["pip", "install"]] == [list(ARGS)]


def test_bootstrap_reports_the_restore(tmp_path):
    run, _calls = _runner(install_rc=1)
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    answers = [["scancode (scancode-toolkit 32.4.1 installed, pin is 33.0.0)"], ["scancode"]]
    report = bootstrap_env.bootstrap(tmp_path, run=run, probe=lambda _p: answers.pop(0))
    assert any("restored scancode-toolkit==32.4.1" in f for f in report.failures), report.failures


def test_env_repair_restores_too(tmp_path):
    from harness import env_repair

    run, calls = _runner(install_rc=1)
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    outcome = env_repair.repair_missing_tools(tmp_path, ["scancode"], run=run, reprobe=lambda ids, _r: list(ids))
    assert any(c[2:4] == ["pip", "install"] and c[4:] == ["scancode-toolkit==32.4.1"] for c in calls)
    assert any("restored scancode-toolkit==32.4.1" in f for f in outcome.pip_failures), outcome.pip_failures
