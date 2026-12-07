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


# Round 118 站9 (review #4b on bdfcc4e8). pip rolls a failed uninstall back, so
# installing the pin then is the in-place upgrade the uninstall exists to avoid;
# and the restored version is the probe's own line, not stdout's first words.
def _blocking_runner(*, probe_out="scancode-toolkit 32.4.1 installed, pin is 33.0.0\n",
                     uninstall_rc=0, install_rc=1, stale=("scancode-toolkit",)):
    calls: list[list[str]] = []

    def run(argv, **_k):
        calls.append(list(argv))
        if "-c" in argv:
            name = argv[-1].partition("==")[0]
            if name in stale:
                return subprocess.CompletedProcess(argv, 3, probe_out.replace("scancode-toolkit", name), "")
            return subprocess.CompletedProcess(argv, 0, "", "")
        if argv[2:4] == ["pip", "uninstall"]:
            rc = uninstall_rc if argv[-1] == stale[-1] else 0
            return subprocess.CompletedProcess(argv, rc, "", "ERROR: Cannot uninstall" if rc else "")
        if argv[2:4] == ["pip", "install"] and any("==33.0.0" in a for a in argv):
            return subprocess.CompletedProcess(argv, install_rc, "", "ERROR: network unreachable")
        return subprocess.CompletedProcess(argv, 0, "", "")

    return run, calls


def _installs(calls):
    return [c[4:] for c in calls if c[2:4] == ["pip", "install"]]


def test_the_restored_version_is_read_from_the_probes_own_line():
    run, calls = _blocking_runner(
        probe_out="WARNING: startup noise\nscancode-toolkit 32.4.1 installed, pin is 33.0.0\n")
    proc = bootstrap_env.install_replacing_stale_pins("py", ("scancode-toolkit==33.0.0",), run=run)
    assert _installs(calls)[-1] == ["scancode-toolkit==32.4.1"]
    assert "restored scancode-toolkit==32.4.1" in proc.stderr


def test_a_pin_that_could_not_be_uninstalled_is_not_upgraded_in_place():
    run, calls = _blocking_runner(uninstall_rc=1, install_rc=0)
    proc = bootstrap_env.install_replacing_stale_pins("py", ("scancode-toolkit==33.0.0", "mutmut==3.3.1"), run=run)
    assert proc.returncode != 0
    assert _installs(calls) == [["mutmut==3.3.1"]], calls
    assert "could not uninstall scancode-toolkit" in proc.stderr and "Cannot uninstall" in proc.stderr
    assert "restored" not in proc.stderr


def test_a_lone_pin_that_could_not_be_uninstalled_runs_no_install():
    run, calls = _blocking_runner(uninstall_rc=1, install_rc=0)
    proc = bootstrap_env.install_replacing_stale_pins("py", ("scancode-toolkit==33.0.0",), run=run)
    assert proc.returncode != 0 and _installs(calls) == []


def test_the_other_stale_pins_are_still_replaced():
    run, calls = _blocking_runner(uninstall_rc=1, install_rc=0, stale=("import-linter", "scancode-toolkit"))
    proc = bootstrap_env.install_replacing_stale_pins(
        "py", ("import-linter==33.0.0", "scancode-toolkit==33.0.0"), run=run)
    assert proc.returncode != 0
    assert [c[-1] for c in calls if c[2:4] == ["pip", "uninstall"]] == ["import-linter", "scancode-toolkit"]
    assert _installs(calls) == [["import-linter==33.0.0"]]
