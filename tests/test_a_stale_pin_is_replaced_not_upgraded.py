"""A pinned distribution at another version is unsatisfied, and is uninstalled before the pin is installed (an in-place 32.4.1 -> 33.0.0 upgrade deletes licensedcode-index files)."""
from __future__ import annotations

import subprocess


# F2 — a pinned distribution at another version is unsatisfied, and is replaced.
def _venv(tmp_path, log):
    bindir = tmp_path / ".venv" / "bin"
    bindir.mkdir(parents=True)
    py = bindir / "python"
    py.write_text("#!/bin/sh\n"
                  f'printf "%s\\n" "$*" >> "{log}"\n'
                  'case "$*" in *scancode-toolkit==*) '
                  'echo "scancode-toolkit 32.4.1 installed, pin is 33.0.0"; exit 3 ;; esac\n'
                  "exit 0\n")
    py.chmod(0o755)


def test_a_pinned_distribution_at_another_version_is_unsatisfied(tmp_path, monkeypatch):
    from harness import tool_checks
    from scripts import bootstrap_env

    _venv(tmp_path, tmp_path / "log")
    monkeypatch.setattr(tool_checks, "run_tool_check", lambda *_a, **_k: True)
    result = bootstrap_env.unsatisfied_tools(tmp_path)
    assert any(r.startswith("scancode") and "32.4.1" in r for r in result), result


def test_a_stale_pin_is_uninstalled_before_the_install(tmp_path):
    from scripts import bootstrap_env

    calls = []

    def run(argv, **_k):
        calls.append(list(argv))
        rc = 3 if ("-c" in argv and argv[-1].startswith("scancode-toolkit==")) else 0
        return subprocess.CompletedProcess(argv, rc, "", "")

    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    answers = [["scancode (scancode-toolkit 32.4.1 installed, pin is 33.0.0)"], []]
    bootstrap_env.bootstrap(tmp_path, run=run, probe=lambda _p: answers.pop(0))
    uninstall = next(i for i, c in enumerate(calls) if c[2:4] == ["pip", "uninstall"])
    install = next(i for i, c in enumerate(calls)
                   if c[2:4] == ["pip", "install"] and "scancode-toolkit==33.0.0" in c)
    assert calls[uninstall][-1] == "scancode-toolkit" and uninstall < install
    assert not any(c[2:4] == ["pip", "uninstall"] and c[-1] != "scancode-toolkit" for c in calls)
