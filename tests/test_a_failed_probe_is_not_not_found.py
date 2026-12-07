"""A tool probe that ran and failed is reported with its exit code, not as "not found"."""
from __future__ import annotations

import subprocess

import pytest

# F3 — a probe that ran and failed is not "not found".
@pytest.mark.parametrize("rc,expect,reject", [
    (1, "exited 1: PluginError: did not find any 'pre_scan' hooks", "not found"),
    (127, "not found", "exited"),
])
def test_the_probe_failure_says_what_happened(monkeypatch, tmp_path, rc, expect, reject):
    from harness import tool_checks

    # conftest's autouse stub turns every "not found"/"check failed" diag into
    # a pass; this test is about the diag itself, so it needs the real function.
    monkeypatch.undo()

    def fake(cmd, **_k):
        return subprocess.CompletedProcess(cmd, rc, "PluginError: did not find any 'pre_scan' hooks\n", "")

    monkeypatch.setattr(tool_checks.subprocess, "run", fake)
    ok, diag = tool_checks.check_tool_for_dim("license_compliance", "scancode", "python",
                                              project_root=str(tmp_path))
    assert ok is False and expect in diag and reject not in diag, diag


# Round 118 站9 (review #2): the reason is the probe that decided. A second run
# to explain the first can answer differently, and doubles a failing probe.
def test_a_failed_probe_runs_once_and_its_reason_is_that_run(monkeypatch, tmp_path):
    from harness import tool_checks

    monkeypatch.undo()
    calls = []

    def fake(cmd, **_k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 1 if len(calls) == 1 else 0, f"run {len(calls)}\n", "")

    monkeypatch.setattr(tool_checks.subprocess, "run", fake)
    ok, diag = tool_checks.check_tool_for_dim("license_compliance", "scancode", "python",
                                              project_root=str(tmp_path))
    assert (ok, len(calls)) == (False, 1), (ok, calls, diag)
    assert "exited 1: run 1" in diag, diag
