"""Tests for cli/gate_cmds.py — env-check / finalize-gate / DA waivers / SAB alignment / FR-scoped overrides (split from tests/test_harness_cli.py, C1c)."""

from __future__ import annotations

import os
import shutil
import subprocess

import argparse
import json
from pathlib import Path

import harness_cli as _hc_entry  # noqa: F401  entry-first before cli imports
from cli.gate_cmds import _cmd_finalize_gate_impl, _fr_source_files_from_imports  # noqa: E402


class TestVerifyEnvCheckClaims:
    """A2: framework spot-check of env_check_result.json self-reported claims."""

    def _write(self, project: Path, payload: dict) -> None:
        work = project / ".sessi-work"
        work.mkdir(parents=True, exist_ok=True)
        (work / "env_check_result.json").write_text(json.dumps(payload))

    def test_claimed_cli_tool_missing_blocks(self, tmp_path):
        from cli.gate_cmds import _verify_env_check_claims
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "definitely_not_a_real_tool_xyz", "present": True},
        ]}})
        findings = _verify_env_check_claims(tmp_path)
        assert any("definitely_not_a_real_tool_xyz" in f for f in findings)

    def test_claimed_absent_tool_not_flagged(self, tmp_path):
        """present:false tools are not force-verified."""
        from cli.gate_cmds import _verify_env_check_claims
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "definitely_not_a_real_tool_xyz", "present": False},
        ]}})
        assert _verify_env_check_claims(tmp_path) == []

    def test_claimed_env_var_unset_blocks(self, tmp_path, monkeypatch):
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("HARNESS_A2_PROBE", raising=False)
        self._write(tmp_path, {"env_vars": {"required": [
            {"name": "HARNESS_A2_PROBE", "present": True},
        ]}})
        findings = _verify_env_check_claims(tmp_path)
        assert any("HARNESS_A2_PROBE" in f for f in findings)

    def test_present_cli_tool_passes(self, tmp_path):
        """A real tool claimed present is not flagged."""
        from cli.gate_cmds import _verify_env_check_claims
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "python3", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == []

    def test_no_result_file_no_findings(self, tmp_path):
        from cli.gate_cmds import _verify_env_check_claims
        assert _verify_env_check_claims(tmp_path) == []

    def test_annotated_venv_name_not_flagged(self, tmp_path):
        """B1: 'python3 (.venv)' annotation must be stripped before PATH check.
        The base tool 'python3' exists on PATH, so no fabrication finding.
        """
        from cli.gate_cmds import _verify_env_check_claims
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "python3 (.venv)", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == [], (
            "Annotated name 'python3 (.venv)' should resolve to 'python3' "
            "which is on PATH — must not be flagged as fabrication"
        )

    def test_python_package_not_flagged_via_import(self, tmp_path):
        """B1: Python packages (e.g. 'json') not on PATH must pass via import fallback."""
        from cli.gate_cmds import _verify_env_check_claims
        # 'json' is stdlib — always importable, never a CLI binary.
        # The old code would flag it; the new code must not.
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "json", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == [], (
            "Python stdlib module 'json' must pass via import fallback, "
            "not be flagged as fabrication just because it's not on PATH"
        )

    def test_venv_python_fallback_active_venv(self, tmp_path, monkeypatch):
        """Bug #128: semantic venv-python passes if active venv is detected."""
        from cli.gate_cmds import _verify_env_check_claims
        import sys
        self._write(tmp_path, {"cli_tools": {"required": [{"name": "venv-python", "present": True}]}})
        monkeypatch.setattr(sys, "prefix", "/mock/venv")
        monkeypatch.setattr(sys, "base_prefix", "/mock/base")
        assert _verify_env_check_claims(tmp_path) == []

    def test_venv_python_fallback_inactive_unix(self, tmp_path, monkeypatch):
        """Bug #128: semantic venv-python passes if inactive venv exists (Unix)."""
        from cli.gate_cmds import _verify_env_check_claims
        import sys
        self._write(tmp_path, {"cli_tools": {"required": [{"name": "python-venv", "present": True}]}})
        monkeypatch.setattr(sys, "prefix", "/mock/base")
        monkeypatch.setattr(sys, "base_prefix", "/mock/base")
        monkeypatch.setattr(os, "name", "posix")
        (tmp_path / ".venv" / "bin").mkdir(parents=True)
        (tmp_path / ".venv" / "bin" / "python3").touch()
        assert _verify_env_check_claims(tmp_path) == []

    def test_venv_python_fallback_inactive_windows(self, tmp_path, monkeypatch):
        """Bug #128: semantic venv-python passes if inactive venv exists (Windows)."""
        from cli.gate_cmds import _verify_env_check_claims
        import sys
        self._write(tmp_path, {"cli_tools": {"required": [{"name": "venv-python3", "present": True}]}})
        monkeypatch.setattr(sys, "prefix", "/mock/base")
        monkeypatch.setattr(sys, "base_prefix", "/mock/base")
        (tmp_path / ".venv" / "Scripts").mkdir(parents=True)
        (tmp_path / ".venv" / "Scripts" / "python.exe").touch()
        with monkeypatch.context() as m:
            m.setattr(os, "name", "nt")
            assert _verify_env_check_claims(tmp_path) == []

    def test_venv_python_fallback_fails(self, tmp_path, monkeypatch):
        """Bug #128: semantic venv-python fails if no venv detected."""
        from cli.gate_cmds import _verify_env_check_claims
        import sys
        self._write(tmp_path, {"cli_tools": {"required": [{"name": "venv-python", "present": True}]}})
        monkeypatch.setattr(sys, "prefix", "/mock/base")
        monkeypatch.setattr(sys, "base_prefix", "/mock/base")
        monkeypatch.setattr(os, "name", "posix")
        findings = _verify_env_check_claims(tmp_path)
        assert len(findings) == 1
        assert "venv-python" in findings[0]

    def test_tool_in_project_venv_bin_without_virtual_env(self, tmp_path, monkeypatch):
        """Bug #129: tools installed only in project-local .venv/bin must pass
        even when $VIRTUAL_ENV is unset. Orchestrated runs invoke
        `.venv/bin/python harness_cli.py ...` directly, which never exports
        VIRTUAL_ENV — the old $VIRTUAL_ENV-only probe was dead code there.
        """
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        (tmp_path / ".venv" / "bin").mkdir(parents=True)
        (tmp_path / ".venv" / "bin" / "faketool_only_in_venv_xyz").touch()
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "faketool_only_in_venv_xyz", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == []

    def test_import_fallback_uses_project_venv_python(self, tmp_path, monkeypatch):
        """Bug #129: the import fallback must also try the project venv's
        python, not only sys.executable — whether a plugin-only package
        (e.g. pytest-cov) passes must not depend on which interpreter
        happens to run harness_cli.
        """
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        bindir = tmp_path / ".venv" / "bin"
        bindir.mkdir(parents=True)
        # Stand-in venv python: succeeds for any `-c "import ..."` probe.
        fake_py = bindir / "python"
        fake_py.write_text("#!/bin/sh\nexit 0\n")
        fake_py.chmod(0o755)
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "pkg_only_in_project_venv_xyz", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == []

    def test_python_version_semantic_name_resolves(self, tmp_path, monkeypatch):
        """Bug #129: 'python311' is a version-semantic name for the
        `python3.11` binary — honest when that binary actually exists.
        """
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        monkeypatch.setattr(shutil, "which", lambda *_a, **_k: None)
        (tmp_path / ".venv" / "bin").mkdir(parents=True)
        (tmp_path / ".venv" / "bin" / "python3.11").touch()
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "python311", "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == []

    def test_absent_tool_still_flagged_with_venv_present(self, tmp_path, monkeypatch):
        """Anti-fraud must survive Bug #129 widening: a tool present nowhere
        (PATH, project venvs, import) is still flagged even when a project
        venv directory exists.
        """
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        (tmp_path / ".venv" / "bin").mkdir(parents=True)
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "definitely_not_a_real_tool_xyz", "present": True},
        ]}})
        findings = _verify_env_check_claims(tmp_path)
        assert any("definitely_not_a_real_tool_xyz" in f for f in findings)

    def test_python_version_semantic_wrong_version_flagged(self, tmp_path, monkeypatch):
        """Anti-fraud: 'python312' claimed when only python3.11 exists must
        still be flagged — version-semantic normalization is not a blank pass.
        """
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("VIRTUAL_ENV", raising=False)
        monkeypatch.setattr(shutil, "which", lambda *_a, **_k: None)
        (tmp_path / ".venv" / "bin").mkdir(parents=True)
        (tmp_path / ".venv" / "bin" / "python3.11").touch()
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "python312", "present": True},
        ]}})
        findings = _verify_env_check_claims(tmp_path)
        assert any("python312" in f for f in findings)

    def test_optional_missing_not_flagged_by_verifier(self, tmp_path, monkeypatch):
        """env_vars.optional_missing is trusted by design — the verifier
        never inspects it. Vars with baked-in config defaults go here."""
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("DATABASE_URL", raising=False)
        monkeypatch.delenv("REDIS_HOST", raising=False)
        self._write(tmp_path, {
            "env_vars": {
                "required": [],
                "optional_missing": ["DATABASE_URL", "REDIS_HOST"],
            },
        })
        assert _verify_env_check_claims(tmp_path) == [], (
            "optional_missing entries must NOT be flagged — they are trusted "
            "by design (same trust model as infra_services)"
        )

    def test_mixed_scenario_only_fabricated_required_is_flagged(self, tmp_path, monkeypatch):
        """Only required[].present:true is verified. optional_missing is
        untouched — even when the same var name appears there too."""
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("FAKE_MISSING_VAR_XYZ", raising=False)
        monkeypatch.delenv("DATABASE_URL", raising=False)
        self._write(tmp_path, {
            "env_vars": {
                "required": [
                    {"name": "FAKE_MISSING_VAR_XYZ", "present": True},
                ],
                "optional_missing": ["DATABASE_URL"],
            },
        })
        findings = _verify_env_check_claims(tmp_path)
        assert len(findings) == 1, f"expected 1 finding (FAKE_MISSING_VAR_XYZ only), got {findings}"
        assert any("FAKE_MISSING_VAR_XYZ" in f for f in findings)
        assert not any("DATABASE_URL" in f for f in findings), (
            "DATABASE_URL in optional_missing must NOT be flagged"
        )

    def test_real_exported_var_and_optional_missing_pass_together(self, tmp_path, monkeypatch):
        """A real exported var (PATH) in required + optional_missing entries
        — both pass; the real claim is verified, the optional entries trusted."""
        from cli.gate_cmds import _verify_env_check_claims
        monkeypatch.delenv("DATABASE_URL", raising=False)
        self._write(tmp_path, {
            "env_vars": {
                "required": [
                    {"name": "PATH", "present": True},
                ],
                "optional_missing": ["DATABASE_URL"],
            },
        })
        assert _verify_env_check_claims(tmp_path) == [], (
            "Real exported var must pass; optional_missing entry must not be flagged"
        )

    # pip-tools' shape, as a name nothing on this machine can supply by
    # accident: distribution name, CLI binary and importable module all differ.
    #   distribution name : harness-probe-fixture-pkg
    #   PATH binary       : none
    #   name.replace("-","_") -> harness_probe_fixture_pkg   (not importable)
    _TRIPLE_MISMATCH_DIST = "harness-probe-fixture-pkg"

    def _install_dist_into_project(self, project: Path, dist_name: str) -> None:
        """Put a real .dist-info under the project's src root.

        `_import_probe_spec` puts `ProjectLayout(project).active_src_dir` on the
        probe's PYTHONPATH, so a distribution installed there is one the
        PROJECT's environment has and this repo's does not — which is the
        distinction the probe has to get right.
        """
        src = project / "03-development" / "src"
        src.mkdir(parents=True, exist_ok=True)
        info = src / f"{dist_name.replace('-', '_')}-1.0.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(
            f"Metadata-Version: 2.1\nName: {dist_name}\nVersion: 1.0\n",
            encoding="utf-8",
        )

    def test_distribution_installed_in_the_project_passes(self, tmp_path):
        """pip-tools-style: distribution installed but no matching CLI/module.

        The incident (taskq-verify, 2026-08-30):
          distribution name : pip-tools
          console_scripts   : pip-compile, pip-sync   (neither named `pip-tools`)
          top-level module  : piptools                  (no separator at all)
          name.replace("-","_") → `pip_tools`           (still no match)

        The claim is legitimate — `pip show pip-tools` confirms the install —
        and `_found_on_path_or_venv` plus the plain `import` probe both miss.

        What this pins is WHOSE environment answers. env-check verifies claims
        about the PROJECT's environment, so a probe that asks the harness's own
        interpreter answers a different question: measured 2026-08-31 with
        pip-tools present in taskq-verify/.venv and absent from this repo's,
        the in-process lookup returned False and the legitimate install was
        still reported as a fabricated claim.

        So the distribution is installed HERE — under the project's src root,
        which `_import_probe_spec` puts on the probe's PYTHONPATH and which
        this repo's interpreter cannot see. No probe function is patched; the
        real chain runs (PATH → in-process distribution → registry check_cmd →
        deferred per-interpreter probe) and only the last link can pass this.
        """
        from cli.gate_cmds import _verify_env_check_claims
        self._install_dist_into_project(tmp_path, self._TRIPLE_MISMATCH_DIST)
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": self._TRIPLE_MISMATCH_DIST, "present": True},
        ]}})
        assert _verify_env_check_claims(tmp_path) == [], (
            "A distribution installed in the PROJECT must pass the probe, not "
            "be flagged as fabrication because the harness's own interpreter "
            "does not have it"
        )

    def test_distribution_absent_still_flagged(self, tmp_path):
        """Sanity pair to test_distribution_installed_in_the_project_passes:
        a package absent from every probe — PATH, distribution metadata,
        registry check_cmd, import — MUST still be flagged as fabrication.
        Pins the closed-world contract: the distribution probe expands the
        PASS set, it does not suppress legitimate fabrication findings."""
        from cli.gate_cmds import _verify_env_check_claims
        self._write(tmp_path, {"cli_tools": {"required": [
            {"name": "definitely_not_installed_xyz", "present": True},
        ]}})
        findings = _verify_env_check_claims(tmp_path)
        assert any("definitely_not_installed_xyz" in f for f in findings), (
            "Absent package must remain flagged when ALL probes miss — "
            f"got findings: {findings}"
        )


class TestCmdRunEnvCheck:
    """Bug #127: cmd_run_env_check exit code reflects ready flag."""

    def _setup_mock_result(self, project, content: str, monkeypatch) -> None:
        import shutil
        work = project / ".sessi-work"
        work.mkdir(parents=True, exist_ok=True)
        (work / "env_check_result.json").write_text(content, encoding="utf-8")
        monkeypatch.setattr(shutil, "which", lambda _: "/fake/claude")
        class FakeProc:
            returncode = 0
            stderr = ""
        monkeypatch.setattr(subprocess, "run", lambda *_, **__: FakeProc())

    # Round 20 站1 rewrote the three tests below. Their INTENT is unchanged and
    # still enforced — an environment that is not ready must exit 1, and the
    # [BLOCKED] message must say so. What changed is where "ready" comes from.
    #
    # They used to write `{"ready": true/false}` and assert the exit code
    # followed it, which pinned the defect: the sub-agent's own assertion WAS
    # the verdict, with no independent computation anywhere in the three layers
    # that read it. Round 24 (37adc43) showed that verdict flipping between two
    # runs against identical project state. `ready` is now computed by
    # env_contract.evaluate_contract from the stored classification against the
    # live environment, so these tests drive the classification instead and let
    # the exit code be derived — which is what makes them able to fail for the
    # right reason.

    def test_no_required_items_exits_0(self, tmp_path, monkeypatch):
        """A project whose docs require nothing is ready — nothing to look up."""
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(
            tmp_path,
            '{"ready": true, "env_vars": {"required": [], "optional_missing": []}}',
            monkeypatch,
        )
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 0

    def test_phase_1_does_not_demand_a_dependency_manifest(self, tmp_path, monkeypatch):
        """Round 47 站5b's precondition starts at P3, where code first exists.

        The project-dependency install blocks when nothing declares what the
        project needs. At P1 and P2 nothing has been written yet, so demanding
        a manifest there would block every project on its first command — the
        check would be right about the file and wrong about the moment. This
        pins the phase gate, which is one `if` away from silently regressing.
        """
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(
            tmp_path,
            '{"ready": true, "env_vars": {"required": [], "optional_missing": []}}',
            monkeypatch,
        )
        assert not (tmp_path / "requirements.txt").exists()

        for phase in (1, 2):
            args = argparse.Namespace(project=str(tmp_path), phase=phase, fr_id=None)
            assert cmd_run_env_check(args) == 0, (
                f"phase {phase} demanded a manifest from a project with no code yet"
            )

    def test_unset_mandatory_var_exits_1(self, tmp_path, monkeypatch, capsys):
        """A var classified mandatory but absent from the environment blocks —
        and it blocks on the MEASUREMENT, not on what the agent claimed."""
        from harness_cli import cmd_run_env_check
        monkeypatch.delenv("HARNESS_R20_ABSENT", raising=False)
        self._setup_mock_result(
            tmp_path,
            '{"ready": true, "env_vars": {"required": '
            '[{"name": "HARNESS_R20_ABSENT", "present": true}]}}',
            monkeypatch,
        )
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 1
        out, _ = capsys.readouterr()
        assert "[BLOCKED]" in out
        assert "HARNESS_R20_ABSENT" in out

    def test_agent_claim_of_ready_cannot_override_the_measurement(
        self, tmp_path, monkeypatch
    ):
        """The regression pin for this whole station.

        The agent asserts ready=true while a var it itself classified as
        required is not exported. Before Round 20 站1 that assertion WAS the
        exit code. Now the measurement wins.
        """
        from harness_cli import cmd_run_env_check
        monkeypatch.delenv("HARNESS_R20_LIES", raising=False)
        self._setup_mock_result(
            tmp_path,
            '{"ready": true, "summary": "all good!", "env_vars": {"required": '
            '[{"name": "HARNESS_R20_LIES", "present": true}]}}',
            monkeypatch,
        )
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 1

    def test_missing_ready_key_exits_1(self, tmp_path, monkeypatch):
        """No `ready` key at all: with nothing classified, there is also nothing
        to verify, so this is now the empty-contract case and exits 0. The
        not-ready path is covered by test_unset_mandatory_var_exits_1 above;
        what this still pins is that a result without `ready` does not crash."""
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(tmp_path, '{"other": "data"}', monkeypatch)
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 0

    def test_missing_file_exits_1(self, tmp_path, monkeypatch):
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(tmp_path, '{"ready": true}', monkeypatch)
        (tmp_path / ".sessi-work" / "env_check_result.json").unlink()
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 1

    def test_malformed_json_exits_1(self, tmp_path, monkeypatch):
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(tmp_path, 'not valid json', monkeypatch)
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 1

    def test_json_not_a_dict_exits_1(self, tmp_path, monkeypatch):
        from harness_cli import cmd_run_env_check
        self._setup_mock_result(tmp_path, '["ready"]', monkeypatch)
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        assert cmd_run_env_check(args) == 1

    # -- Bug #138: timeout must use artifact-based success, not process exit --

    def _setup_timeout(self, tmp_path, monkeypatch, write_result: "str | None",
                       stderr_tail: str = "") -> None:
        """Mock claude CLI + subprocess.run that raises TimeoutExpired.
        When write_result is given, the fake sub-agent writes the artifact
        (with a future mtime, definitely >= sentinel) before 'timing out' —
        simulating a sub-agent killed during post-artifact wrap-up.
        """
        import shutil
        import time as _time
        monkeypatch.setattr(shutil, "which", lambda _: "/fake/claude")
        # Every subprocess below times out; the preflight-tool probe is one, and
        # what it would say about this host is not what these tests measure.
        monkeypatch.setattr("harness.tool_checks.missing_preflight_tool_ids", lambda _p: [])
        work = tmp_path / ".sessi-work"
        def _fake_run(*_a, **_k):
            if write_result is not None:
                work.mkdir(parents=True, exist_ok=True)
                rp = work / "env_check_result.json"
                rp.write_text(write_result, encoding="utf-8")
                fut = _time.time() + 60
                os.utime(rp, (fut, fut))
            raise subprocess.TimeoutExpired(
                cmd=["claude", "-p"], timeout=300,
                output=b"partial stdout", stderr=stderr_tail.encode() or None,
            )
        monkeypatch.setattr(subprocess, "run", _fake_run)

    def test_timeout_with_fresh_artifact_ready_true_exits_0(self, tmp_path, monkeypatch):
        """Sub-agent wrote a valid ready=true artifact, then got killed during
        wrap-up (finalize / final response). The check succeeded — rc must be 0.
        """
        from harness_cli import cmd_run_env_check
        self._setup_timeout(tmp_path, monkeypatch, write_result='{"ready": true}')
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        assert cmd_run_env_check(args) == 0

    def test_timeout_with_fresh_artifact_unmet_requirement_exits_1(
        self, tmp_path, monkeypatch
    ):
        """The artifact-based timeout fallback must still block a genuinely
        unready environment. Round 20 站1: it blocks on the measurement of the
        artifact's classification, not on the `ready` the artifact asserts."""
        from harness_cli import cmd_run_env_check
        monkeypatch.delenv("HARNESS_R20_TIMEOUT_ABSENT", raising=False)
        self._setup_timeout(
            tmp_path, monkeypatch,
            write_result='{"ready": true, "env_vars": {"required": '
                         '[{"name": "HARNESS_R20_TIMEOUT_ABSENT", "present": true}]}}',
        )
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        assert cmd_run_env_check(args) == 1

    def test_timeout_without_artifact_exits_1(self, tmp_path, monkeypatch):
        """No artifact written by this spawn → genuine failure, rc 1."""
        from harness_cli import cmd_run_env_check
        self._setup_timeout(tmp_path, monkeypatch, write_result=None)
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        assert cmd_run_env_check(args) == 1

    def test_timeout_with_stale_artifact_exits_1(self, tmp_path, monkeypatch):
        """A leftover artifact from a PREVIOUS run (mtime older than this
        run's sentinel) must not be accepted as this spawn's output.
        """
        import time as _time
        from harness_cli import cmd_run_env_check
        self._setup_timeout(tmp_path, monkeypatch, write_result=None)
        work = tmp_path / ".sessi-work"
        work.mkdir(parents=True, exist_ok=True)
        rp = work / "env_check_result.json"
        rp.write_text('{"ready": true}', encoding="utf-8")
        past = _time.time() - 3600
        os.utime(rp, (past, past))
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        assert cmd_run_env_check(args) == 1

    def test_timeout_prints_partial_stderr(self, tmp_path, monkeypatch, capsys):
        """Observability: TimeoutExpired partial output must be surfaced."""
        from harness_cli import cmd_run_env_check
        self._setup_timeout(tmp_path, monkeypatch, write_result=None,
                            stderr_tail="AUTH_HINT: token refresh loop")
        monkeypatch.setattr("cli.gate_cmds._verify_env_check_claims", lambda _: [])
        args = argparse.Namespace(project=str(tmp_path), phase=1, fr_id=None)
        assert cmd_run_env_check(args) == 1
        _, err = capsys.readouterr()
        assert "AUTH_HINT: token refresh loop" in err
        assert "partial stdout" in err


class TestFrSourceFilesFromImports:
    """Tests for _fr_source_files_from_imports — AST-based FR source file detection."""

    def test_from_import_matches_module_file(self, tmp_path):
        """from foo.bar import Baz → matches foo/bar.py."""

        src = tmp_path / "src"
        src.joinpath("foo").mkdir(parents=True)
        src.joinpath("foo", "bar.py").write_text("class Baz: pass", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("from foo.bar import Baz\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert result == ["src/foo/bar.py"]

    def test_direct_import_matches_module_file(self, tmp_path):
        """import foo.bar → matches foo/bar.py."""

        src = tmp_path / "src"
        src.joinpath("foo").mkdir(parents=True)
        src.joinpath("foo", "bar.py").write_text("x = 1", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("import foo.bar\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert result == ["src/foo/bar.py"]

    def test_stdlib_only_returns_empty(self, tmp_path):
        """Test file with only stdlib imports → returns [] (fallback)."""

        src = tmp_path / "src"
        src.mkdir()
        src.joinpath("dummy.py").write_text("x = 1", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("import os\nimport sys\nfrom pathlib import Path\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert result == []

    def test_missing_test_file_returns_empty(self, tmp_path):
        """Test file doesn't exist → returns []."""

        src = tmp_path / "src"
        src.mkdir()
        src.joinpath("dummy.py").write_text("x = 1", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/nonexistent.py", "src"
        )
        assert result == []

    def test_syntax_error_returns_empty(self, tmp_path):
        """Unparseable test file → returns []."""

        src = tmp_path / "src"
        src.mkdir()
        src.joinpath("dummy.py").write_text("x = 1", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("this is not valid python {{{{{\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert result == []

    def test_mixed_imports_match_multiple_files(self, tmp_path):
        """from foo.bar import Baz + import foo.baz → matches both source files."""

        src = tmp_path / "src"
        src.joinpath("foo").mkdir(parents=True)
        src.joinpath("foo", "bar.py").write_text("class Baz: pass", encoding="utf-8")
        src.joinpath("foo", "baz.py").write_text("x = 1", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text(
            "from foo.bar import Baz\nimport foo.baz\n", encoding="utf-8"
        )

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert sorted(result) == ["src/foo/bar.py", "src/foo/baz.py"]

    def test_init_py_excluded(self, tmp_path):
        """__init__.py files are excluded even when the package is imported."""

        src = tmp_path / "src"
        src.joinpath("foo").mkdir(parents=True)
        src.joinpath("foo", "__init__.py").write_text("x = 1", encoding="utf-8")
        src.joinpath("foo", "bar.py").write_text("class Baz: pass", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("import foo\nfrom foo.bar import Baz\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        # foo/__init__.py should be excluded; only foo/bar.py should match
        assert result == ["src/foo/bar.py"]

    def test_missing_src_dir_returns_empty(self, tmp_path):
        """src_dir doesn't exist → returns []."""

        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("from foo.bar import Baz\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "nonexistent_src"
        )
        assert result == []

    def test_from_import_with_alias_subpath_match(self, tmp_path):
        """from foo.bar import BazClass adds foo.bar.BazClass, which startswith-match
        module foo.bar → correctly finds foo/bar.py."""

        src = tmp_path / "src"
        src.joinpath("foo").mkdir(parents=True)
        src.joinpath("foo", "bar.py").write_text("class BazClass: pass", encoding="utf-8")
        test = tmp_path / "tests"
        test.mkdir()
        test_file = test / "test_fr01.py"
        test_file.write_text("from foo.bar import BazClass\n", encoding="utf-8")

        result = _fr_source_files_from_imports(
            tmp_path, "tests/test_fr01.py", "src"
        )
        assert result == ["src/foo/bar.py"]


# ---------------------------------------------------------------------------
# P0-A: _mark_plan_item
# ---------------------------------------------------------------------------
# P0-B: _append_dev_log_tdd_entry
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# P2-B: W2 coverage warning logic (harness_bridge.finalize_gate)
# ---------------------------------------------------------------------------

class TestW2CoverageWarning:
    """Tests for W2 sub-100% coverage advisory emitted by finalize_gate."""

    def _run_w2_logic(self, score: float, capsys) -> str:
        """Replicate the W2 branch from finalize_gate for unit testing."""
        try:
            _cov_pct = float(score)
        except (TypeError, ValueError):
            _cov_pct = 100.0
        if _cov_pct < 100.0:
            print(
                f"[W2] test_coverage {_cov_pct:.1f}% < 100 — "
                "advance-phase requires 100% on 03-development/src. "
                "Lines not exercisable in tests: add # pragma: no cover."
            )
        return capsys.readouterr().out

    def test_w2_emitted_when_coverage_below_100(self, capsys):
        out = self._run_w2_logic(95.0, capsys)
        assert "[W2]" in out
        assert "95.0%" in out
        assert "# pragma: no cover" in out

    def test_w2_emitted_at_80_percent(self, capsys):
        out = self._run_w2_logic(80.0, capsys)
        assert "[W2]" in out

    def test_w2_not_emitted_at_100_percent(self, capsys):
        out = self._run_w2_logic(100.0, capsys)
        assert "[W2]" not in out

    def test_w2_not_emitted_above_100(self, capsys):
        # edge case: score > 100 (invalid but shouldn't crash)
        out = self._run_w2_logic(100.1, capsys)
        assert "[W2]" not in out


# =============================================================================
# Bug 3 — _check_gate4_prerequisites: da_waiver skipped when tool_score ≥ threshold
# =============================================================================

class TestGate4DaWaiverRefusal:
    """What the pre-finalize stage does with a waiver request: refuse it.

    Round 21 split collection ("permitted? evidence-backed?") from adjudication
    ("needed?"). Round 38 collapsed both: no dimension is waivable, so any
    active request blocks here and finalize_gate never sees one.

    Why, measured: a waiver was read by finalize_gate and by nothing else.
    `crg-arch-check` — CI's enforcer on every push from phase 3, and the one the
    workflow ANDs into gate4Pass — has no waiver logic, so a grant produced a
    local PASS and a red build. The remedy that reaches every enforcer is
    calibration in the committed harness_config.json.
    """

    _LONG = "x" * 130  # > _DA_EVIDENCE_MIN_CHARS (120)

    def _make_g4(self, dim: str, score: "float | None" = None) -> dict:
        """Minimal gate4_result.json satisfying all A3 checks for one waived dim.

        Breakdown uses the real field names (`score` / `threshold`, per
        harness/ssi/schemas/harness_gate_result.schema.json and every gate result
        an actual run has produced).
        """
        from cli.gate_cmds import _TIER3_DIMS

        devil_advocate = {d: True for d in _TIER3_DIMS}
        evidence = {
            d: {"challenge": self._LONG, "response": self._LONG}
            for d in _TIER3_DIMS
        }
        return {
            "devil_advocate": devil_advocate,
            "devil_advocate_evidence": evidence,
            "da_waiver": {dim: True},
            "breakdown": {dim: {"score": score, "threshold": 80}},
        }

    def _run(self, tmp_path: Path, g4: dict, monkeypatch) -> bool:
        from cli.gate_cmds import _check_gate4_prerequisites

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / "gate4_result.json").write_text(
            json.dumps(g4), encoding="utf-8"
        )
        # B2 check: needs at least one score file in round_1/scores/
        scores_dir = sessi / "round_1" / "scores"
        scores_dir.mkdir(parents=True, exist_ok=True)
        (scores_dir / "architecture.json").write_text(
            json.dumps({"round": 1, "dim": "architecture", "score": 80.0}),
            encoding="utf-8",
        )
        # B3 check: monkeypatch gate_config_path to return a minimal config
        # that does NOT require crg.reconnaissance, so tests don't need a
        # live CRG bridge artifact.
        import yaml as _yaml
        import core.quality_gate.gate_thresholds as _gt
        _minimal_cfg = tmp_path / "gate4_p6_full.yaml"
        _minimal_cfg.write_text(_yaml.dump({
            "gate": 4,
            "dimensions": [
                {"name": "linting", "threshold": 100},
                {"name": "type_safety", "threshold": 100},
                {"name": "test_coverage", "threshold": 100},
                {"name": "secrets_scanning", "threshold": 100},
            ],
        }))
        monkeypatch.setattr(_gt, "gate_config_path", lambda g: _minimal_cfg)

        return _check_gate4_prerequisites(tmp_path)

    def test_an_architecture_waiver_blocks(self, tmp_path, monkeypatch):
        """The one dimension that used to be waivable no longer is."""
        assert self._run(
            tmp_path, self._make_g4("architecture", score=50.0), monkeypatch
        ) is True

    def test_a_high_self_reported_score_does_not_excuse_the_request(
        self, tmp_path, monkeypatch
    ):
        """A request is refused on its own terms, not on the agent's number —
        which for a CRG-only dimension is null in every real gate result."""
        assert self._run(
            tmp_path, self._make_g4("architecture", score=100.0), monkeypatch
        ) is True

    def test_a_null_score_does_not_crash_the_check(self, tmp_path, monkeypatch):
        """The real shape: CRG-only dimensions carry JSON null, not a number."""
        assert self._run(
            tmp_path, self._make_g4("architecture", score=None), monkeypatch
        ) is True

    def test_a_waiver_for_any_other_dimension_blocks_too(self, tmp_path, monkeypatch):
        g4 = self._make_g4("architecture", score=50.0)
        g4["da_waiver"] = {"security": True}
        g4["devil_advocate"]["security"] = True
        g4["devil_advocate_evidence"]["security"] = {
            "challenge": self._LONG, "response": self._LONG,
        }
        assert self._run(tmp_path, g4, monkeypatch) is True

    def test_the_block_message_names_the_remedy(self, tmp_path, capsys, monkeypatch):
        """Round 24's rule: a block that does not say what to do instead is
        the defect, not the fix."""
        g4 = self._make_g4("architecture", score=50.0)
        self._run(tmp_path, g4, monkeypatch)
        err = capsys.readouterr().err
        assert "not permitted" in err
        assert "crg_excludes" in err
        assert "oversized" in err
        # Round 113 站L: cohesion is not scored, so lowering its floor cannot
        # raise the architecture score — offering it as a remedy would send the
        # agent after a knob with no effect.
        assert "crg_cohesion_healthy" not in err


# =============================================================================
# Gate 3 DA waiver — _collect_da_waivers reads gate3_result.json
# =============================================================================

class TestGate3DaWaiverRefusal:
    """Gate 3 reads the same file shape and reaches the same verdict.

    The class this replaces existed because phase4_plan.md and the phase4
    workflow claimed a Gate 3 architecture FAIL could be waived while the CLI
    only read waivers at gate 4 — a doc/code drift fixed by parametrising the
    reader. The reader is still parametrised; what changed is the answer.
    """

    _LONG = "y" * 130  # > _DA_EVIDENCE_MIN_CHARS (120)

    def _make_g3(self, dim: str, score: "float | None" = None,
                 evidence: bool = True, da_true: bool = True) -> dict:
        g3: dict = {
            "devil_advocate": {dim: da_true},
            "da_waiver": {dim: True},
            "breakdown": {dim: {"score": score, "threshold": 80}},
        }
        if evidence:
            g3["devil_advocate_evidence"] = {
                dim: {"challenge": self._LONG, "response": self._LONG}
            }
        return g3

    def _run(self, tmp_path: Path, g3: "dict | None") -> bool:
        from cli.gate_cmds import _collect_da_waivers

        if g3 is not None:
            sessi = tmp_path / ".sessi-work"
            sessi.mkdir(parents=True, exist_ok=True)
            (sessi / "gate3_result.json").write_text(json.dumps(g3), encoding="utf-8")
        return _collect_da_waivers(tmp_path, 3)

    def test_an_evidence_backed_waiver_still_blocks(self, tmp_path):
        """Evidence quality is no longer the question. Even a perfectly
        artifact-backed waiver is refused, because granting it would have been
        invisible to CI."""
        assert self._run(tmp_path, self._make_g3("architecture", score=64.7)) is True

    def test_an_unbacked_waiver_blocks(self, tmp_path):
        assert self._run(
            tmp_path, self._make_g3("architecture", score=64.7, evidence=False)) is True

    def test_no_waiver_when_devil_advocate_false(self, tmp_path):
        """`da_waiver` without a matching `devil_advocate` flag is not an
        active request — nothing to refuse."""
        assert self._run(
            tmp_path, self._make_g3("architecture", score=64.7, da_true=False)) is False

    def test_no_file_is_not_a_block(self, tmp_path):
        assert self._run(tmp_path, None) is False

    def test_a_waiver_for_any_dimension_blocks(self, tmp_path):
        assert self._run(tmp_path, self._make_g3("readability", score=64.7)) is True

    def test_gate4_reader_ignores_gate3_file(self, tmp_path):
        """_collect_da_waivers(project, 4) must not pick up gate3_result.json."""
        from cli.gate_cmds import _collect_da_waivers
        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / "gate3_result.json").write_text(
            json.dumps(self._make_g3("architecture", 64.7)), encoding="utf-8")
        assert _collect_da_waivers(tmp_path, 4) is False


# =============================================================================
# Bug 2 — finalize-gate persist: composite_score patched with harness score
# =============================================================================

class TestFinalizeGatePersistCompositeScore:
    """Bug 2: gate{N}_result.json persisted to .methodology/ must carry the
    harness-computed composite_score, not the agent's self-assessed raw value.

    Previously _cmd_finalize_gate_impl copied the file verbatim; the agent's
    raw composite_score was never updated with the weighted value computed by
    bridge.finalize_gate.
    """

    def _run_finalize(
        self,
        tmp_path: Path,
        monkeypatch,
        gate: int = 1,
        phase: int = 1,
        agent_score: float = 96.9,
        harness_score: float = 97.1288,
        src_json_text: str | None = None,
        dimensions: list | None = None,
    ) -> int:
        from harness.harness_bridge import GateResult

        # Write the source gate result (agent-assessed) to .sessi-work/
        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        gate_src = sessi / f"gate{gate}_result.json"
        if src_json_text is not None:
            gate_src.write_text(src_json_text, encoding="utf-8")
        else:
            gate_src.write_text(
                json.dumps({"composite_score": agent_score, "breakdown": {}}),
                encoding="utf-8",
            )

        (tmp_path / ".methodology").mkdir(parents=True, exist_ok=True)

        # Stub out all heavyweight helpers
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        _harness_score = harness_score

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_fr_gate1(self, *_a): return True
            def commit_and_push_gate(self, *_a): return True

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        class FakeBridge:
            def prepare_gate(self, **_):
                return object()

            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=gate,
                    score=_harness_score,
                    dimensions=dimensions or [],
                    open_critical=0,
                    open_high=0,
                    quality_complete=True,
                    rounds_used=1,
                )

        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        args = argparse.Namespace(
            project=str(tmp_path),
            gate=gate,
            phase=phase,
            fr_id=None,
        )
        return _cmd_finalize_gate_impl(args)

    def test_composite_score_patched_with_harness_score(self, tmp_path, monkeypatch):
        """Persisted gate result must carry the harness-computed score, not agent's."""
        rc = self._run_finalize(
            tmp_path, monkeypatch, agent_score=96.9, harness_score=97.1288
        )
        assert rc == 0
        persisted = json.loads(
            (tmp_path / ".methodology" / "gate1_result.json").read_text()
        )
        assert persisted["composite_score"] == round(97.1288, 4), (
            f"expected {round(97.1288, 4)}, got {persisted['composite_score']}"
        )

    def test_dimension_scores_synced_from_result_dimensions(self, tmp_path, monkeypatch):
        """Round 30: framework-owned dimension overrides (e.g. architecture via
        the independent CRG run) are computed correctly in-memory on
        result.dimensions, but the persisted file must reflect them too — not
        just the agent's raw (often null) breakdown entry."""
        from harness.harness_bridge import DimResult

        src = json.dumps({
            "composite_score": 96.9,
            "breakdown": {"architecture": {"score": None, "target": 80.0}},
        })
        rc = self._run_finalize(
            tmp_path, monkeypatch,
            src_json_text=src,
            dimensions=[DimResult(name="architecture", score=100.0, threshold=80.0)],
        )
        assert rc == 0
        persisted = json.loads(
            (tmp_path / ".methodology" / "gate1_result.json").read_text()
        )
        assert persisted["breakdown"]["architecture"]["score"] == 100.0, (
            "the framework-computed architecture score must be persisted, "
            f"not left as the agent's raw value: {persisted['breakdown']}"
        )

    def test_adversarial_review_score_synced_at_gate3(self, tmp_path, monkeypatch):
        """Round 31: confirm the Round 30 sync loop is genuinely gate-agnostic —
        adversarial_review's override (harness_bridge.py:262,
        _override_adversarial_review_dim_score) has the identical in-memory-only
        pattern as architecture's CRG override, flows through the same
        finalize_gate → result.dimensions path, and Gate 3's elif branch
        (gate_cmds.py:1808) doesn't divert persistence — so this must be fixed by
        the same generic loop, not a dimension- or gate-specific patch."""
        from harness.harness_bridge import DimResult

        src = json.dumps({
            "composite_score": 96.9,
            "breakdown": {"adversarial_review": {"score": None, "target": 80.0}},
        })
        rc = self._run_finalize(
            tmp_path, monkeypatch,
            gate=3,
            src_json_text=src,
            dimensions=[DimResult(name="adversarial_review", score=91.0, threshold=80.0)],
        )
        assert rc == 0
        persisted = json.loads(
            (tmp_path / ".methodology" / "gate3_result.json").read_text()
        )
        assert persisted["breakdown"]["adversarial_review"]["score"] == 91.0, (
            "the framework-computed adversarial_review score must be persisted "
            f"at Gate 3 too, not left as the agent's raw value: {persisted['breakdown']}"
        )

    def test_malformed_source_json_falls_back_to_verbatim(self, tmp_path, monkeypatch):
        """Malformed gate result JSON → verbatim fallback, not a crash."""
        rc = self._run_finalize(
            tmp_path, monkeypatch, src_json_text="NOT_VALID_JSON{"
        )
        assert rc == 0
        # Verbatim text written as-is
        persisted_raw = (tmp_path / ".methodology" / "gate1_result.json").read_text()
        assert persisted_raw == "NOT_VALID_JSON{"


# =============================================================================
# Bug #118 — finalize-gate must patch quality_manifest.json gate_results
# =============================================================================

class TestFinalizeGateManifestPatch:
    """Bug #118: finalize-gate must keep quality_manifest.gate_results in sync.

    Before the fix, gate_results stayed at its prior value (often null).
    The next phase's entry_gate reads gate_results.gate{N} and would block
    on null even though finalize-gate had successfully written gate{N}_result.json.

    Two patching paths:
      Gate 1: per-FR dict under gate_results.gate1.{fr_id}
      Gate 2+: composite block at gate_results.gate{N}
    """

    def _run(
        self,
        tmp_path: Path,
        monkeypatch,
        gate: int,
        phase: int,
        fr_id: str | None,
        initial_manifest: dict,
        harness_score: float = 88.5,
    ) -> tuple[int, dict]:
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / f"gate{gate}_result.json").write_text(
            json.dumps({"composite_score": harness_score}), encoding="utf-8"
        )
        meth = tmp_path / ".methodology"
        meth.mkdir(parents=True, exist_ok=True)
        manifest_path = meth / "quality_manifest.json"
        manifest_path.write_text(json.dumps(initial_manifest), encoding="utf-8")

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_fr_gate1(self, *_a): return True
            def commit_and_push_gate(self, *_a): return True

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        # Stub PhaseHooks so gate≥2 post-flight structural checks pass
        import core.phase_hooks as ph_mod
        class _FakeHooks:
            def __init__(self, *_a, **_): pass
            def postflight_artifact_links(self): return {"passed": True}
            def postflight_drift_check(self): return {"passed": True}
        monkeypatch.setattr(ph_mod, "PhaseHooks", _FakeHooks)

        # Stub PhaseTruthVerifier so HR-11 check passes (last gate of phase)
        import core.quality_gate.phase_truth_verifier as ptv_mod
        class _FakePTV:
            def __init__(self, *_a, **_): pass
            def verify(self): return {"passed": True, "total_score": 100.0}
        monkeypatch.setattr(ptv_mod, "PhaseTruthVerifier", _FakePTV)

        _score = harness_score

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=gate, score=_score, dimensions=[],
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=1,
                )

        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        args = argparse.Namespace(
            project=str(tmp_path), gate=gate, phase=phase, fr_id=fr_id,
        )
        rc = _cmd_finalize_gate_impl(args)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return rc, manifest

    def test_gate1_patches_per_fr_dict(self, tmp_path, monkeypatch):
        """Gate 1 finalize must write gate_results.gate1.{fr_id} with score."""
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}}}
        rc, manifest = self._run(
            tmp_path, monkeypatch, gate=1, phase=3, fr_id="FR-01",
            initial_manifest=initial, harness_score=91.0,
        )
        assert rc == 0
        g1 = manifest["gate_results"]["gate1"]
        assert "FR-01" in g1, f"FR-01 not patched into gate1: {g1}"
        assert g1["FR-01"]["score"] == 91.0
        assert g1["FR-01"]["quality_complete"] is True

    def test_gate2_patches_composite_block(self, tmp_path, monkeypatch):
        """Gate 2 finalize must write gate_results.gate2 composite block."""
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}, "gate2": None}}
        rc, manifest = self._run(
            tmp_path, monkeypatch, gate=2, phase=3, fr_id=None,
            initial_manifest=initial, harness_score=78.5,
        )
        assert rc == 0
        g2 = manifest["gate_results"]["gate2"]
        assert isinstance(g2, dict), f"gate2 not patched to dict: {g2}"
        assert g2["score"] == 78.5
        assert g2["quality_complete"] is True
        assert g2["gate"] == 2
        assert g2["phase"] == 3

    def test_gate1_increments_rounds_used(self, tmp_path, monkeypatch):
        """Re-finalizing Gate 1 increments rounds_used from the prior value."""
        initial = {
            "fr_ids": ["FR-01"],
            "gate_results": {"gate1": {"FR-01": {"score": 70.0, "rounds_used": 2}}},
        }
        _, manifest = self._run(
            tmp_path, monkeypatch, gate=1, phase=3, fr_id="FR-01",
            initial_manifest=initial, harness_score=88.0,
        )
        assert manifest["gate_results"]["gate1"]["FR-01"]["rounds_used"] == 3

    def test_manifest_write_is_atomic(self, tmp_path, monkeypatch):
        """quality_manifest.json must be written via atomic_write_json (F1 fix)."""
        import core.atomic_io as aio
        captured: list[Path] = []
        original = aio.atomic_write_json

        def spy(path, data, **kw):
            captured.append(Path(path))
            return original(path, data, **kw)

        monkeypatch.setattr(aio, "atomic_write_json", spy)
        monkeypatch.setattr("cli.gate_cmds.atomic_write_json", spy)

        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate2": None}}
        self._run(
            tmp_path, monkeypatch, gate=2, phase=3, fr_id=None,
            initial_manifest=initial,
        )
        manifest_writes = [p for p in captured if p.name == "quality_manifest.json"]
        assert manifest_writes, (
            "quality_manifest.json was not written via atomic_write_json (F1 regression)"
        )


# =============================================================================
# finalize-gate optimistically patches quality_manifest.json's gate_results
# BEFORE the git commit is attempted. Every phase workflow (phase3..8-*.js)
# treats quality_complete==True as the SOLE authority a gate passed. If the
# git commit fails (e.g. prepare-commit-msg hook rejects a stale trace
# attestation) after that optimistic write, the manifest must be rolled back
# to quality_complete=False and the CLI must return a non-zero exit code —
# otherwise the manifest keeps lying and downstream workflow verify steps
# wrongly conclude the gate passed and was durably committed.
# =============================================================================

class TestFinalizeGateCommitFailureRollback:
    def _run(
        self,
        tmp_path: Path,
        monkeypatch,
        gate: int,
        phase: int,
        fr_id: str | None,
        initial_manifest: dict,
        commit_ok: bool,
        post_push_calls: list | None = None,
        harness_score: float = 96.6,
    ) -> tuple[int, dict]:
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / f"gate{gate}_result.json").write_text(
            json.dumps({"composite_score": harness_score}), encoding="utf-8"
        )
        meth = tmp_path / ".methodology"
        meth.mkdir(parents=True, exist_ok=True)
        manifest_path = meth / "quality_manifest.json"
        manifest_path.write_text(json.dumps(initial_manifest), encoding="utf-8")

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)
        monkeypatch.setattr("cli._shared._post_push_self_check",
            lambda _p: (post_push_calls.append(1) if post_push_calls is not None else None) or [],
        )

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_fr_gate1(self, *_a): return commit_ok
            def commit_and_push_gate(self, *_a): return commit_ok

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        # Stub PhaseHooks so gate≥2 post-flight structural checks pass
        import core.phase_hooks as ph_mod
        class _FakeHooks:
            def __init__(self, *_a, **_): pass
            def postflight_artifact_links(self): return {"passed": True}
            def postflight_drift_check(self): return {"passed": True}
        monkeypatch.setattr(ph_mod, "PhaseHooks", _FakeHooks)

        # Stub PhaseTruthVerifier so HR-11 check passes (last gate of phase)
        import core.quality_gate.phase_truth_verifier as ptv_mod
        class _FakePTV:
            def __init__(self, *_a, **_): pass
            def verify(self): return {"passed": True, "total_score": 100.0}
        monkeypatch.setattr(ptv_mod, "PhaseTruthVerifier", _FakePTV)

        _score = harness_score

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=gate, score=_score, dimensions=[],
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=2,
                )

        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        args = argparse.Namespace(
            project=str(tmp_path), gate=gate, phase=phase, fr_id=fr_id,
        )
        rc = _cmd_finalize_gate_impl(args)
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        return rc, manifest

    def test_gate2_commit_failure_rolls_back_quality_complete(self, tmp_path, monkeypatch):
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}, "gate2": None}}
        rc, manifest = self._run(
            tmp_path, monkeypatch, gate=2, phase=3, fr_id=None,
            initial_manifest=initial, commit_ok=False,
        )
        assert rc == 6
        g2 = manifest["gate_results"]["gate2"]
        assert g2["quality_complete"] is False, (
            f"gate2.quality_complete must roll back to False on commit failure: {g2}"
        )

    def test_gate1_commit_failure_rolls_back_quality_complete(self, tmp_path, monkeypatch):
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}}}
        rc, manifest = self._run(
            tmp_path, monkeypatch, gate=1, phase=3, fr_id="FR-01",
            initial_manifest=initial, commit_ok=False,
        )
        assert rc == 6
        g1 = manifest["gate_results"]["gate1"]["FR-01"]
        assert g1["quality_complete"] is False, (
            f"gate1.FR-01.quality_complete must roll back to False on commit failure: {g1}"
        )

    def test_commit_success_keeps_quality_complete_true(self, tmp_path, monkeypatch):
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}, "gate2": None}}
        rc, manifest = self._run(
            tmp_path, monkeypatch, gate=2, phase=3, fr_id=None,
            initial_manifest=initial, commit_ok=True,
        )
        assert rc == 0
        assert manifest["gate_results"]["gate2"]["quality_complete"] is True

    def test_post_push_dirty_check_skipped_when_commit_failed(self, tmp_path, monkeypatch):
        calls: list = []
        initial = {"fr_ids": ["FR-01"], "gate_results": {"gate1": {}, "gate2": None}}
        rc, _ = self._run(
            tmp_path, monkeypatch, gate=2, phase=3, fr_id=None,
            initial_manifest=initial, commit_ok=False, post_push_calls=calls,
        )
        assert rc == 6
        assert calls == [], "_post_push_self_check must not run when the commit itself failed"


# =============================================================================
# D2 variance check must tolerate a None-scored dimension
# =============================================================================

class TestFinalizeGateNoneDimVariance:
    """Regression: the D2 score-uniformity check must not crash on score=None.

    harness_bridge legitimately emits dimensions with score=None (a not-yet-
    applicable dim — e.g. the CRG architecture override or a benchmark-less
    perf dim). finalize-gate ran statistics.pstdev/sum over the raw scores;
    a None raised TypeError AFTER the manifest patch but before the gate was
    finalized — a split-write that left gate_results recorded while the
    finalized sentinel / fr_progress were never written.
    """

    def _run_with_dims(self, tmp_path, monkeypatch, dims):
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / "gate1_result.json").write_text(
            json.dumps({"composite_score": 92.0}), encoding="utf-8"
        )
        meth = tmp_path / ".methodology"
        meth.mkdir(parents=True, exist_ok=True)
        (meth / "quality_manifest.json").write_text(
            json.dumps({"fr_ids": ["FR-01"], "gate_results": {"gate1": {}}}),
            encoding="utf-8",
        )

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda _a, _p: None)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_fr_gate1(self, *_a): return True
            def commit_and_push_gate(self, *_a): return True
        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=1, score=92.0, dimensions=dims,
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=1,
                )
        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        args = argparse.Namespace(
            project=str(tmp_path), gate=1, phase=3, fr_id="FR-01",
        )
        return _cmd_finalize_gate_impl(args)

    def test_none_scored_dim_does_not_crash_finalize(self, tmp_path, monkeypatch):
        """A None-scored dim must be skipped, not crash pstdev/sum (split-write)."""
        from harness.harness_bridge import DimResult
        dims = [
            DimResult(name="linting", score=100.0, threshold=90.0),
            DimResult(name="type_safety", score=95.0, threshold=85.0),
            DimResult(name="test_coverage", score=90.0, threshold=80.0),
            DimResult(name="architecture", score=None, threshold=80.0),  # type: ignore[arg-type]
        ]
        rc = self._run_with_dims(tmp_path, monkeypatch, dims)
        assert rc == 0, f"finalize crashed/blocked on a None-scored dim: rc={rc}"
        # The gate must actually be finalized: gate_results.gate1 patched with FR-01.
        g1 = json.loads(
            (tmp_path / ".methodology" / "quality_manifest.json").read_text()
        )["gate_results"]["gate1"]
        assert "FR-01" in g1, f"gate not finalized (split-write): {g1}"


# =============================================================================
# _check_sab_module_alignment  (Amendment Protocol, commit 631782b)
# =============================================================================

class TestSabModuleAlignmentCheck:
    """Architecture Amendment Protocol: Gate 1 must block if any .py file in src/
    is absent from SAB.json modules list.  Prior to the fix, parser.modules() was
    called on a @property (TypeError), silently caught, so the check always passed."""

    def _make_sab(self, tmp_path: Path, modules: list) -> None:
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        sab_data = {
            "layers": [{"name": "app", "modules": modules}],
            "allowed_dependencies": [],
        }
        (tmp_path / ".methodology" / "SAB.json").write_text(
            json.dumps(sab_data), encoding="utf-8"
        )

    def test_skips_when_gate_not_1(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [])
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=2) is None

    def test_skips_when_no_sab_json(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_skips_when_no_src_dir(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [])
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_blocks_on_unregistered_module(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [])  # no modules registered
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1

    def test_passes_when_all_modules_registered(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["app"])
        src = tmp_path / "src"
        src.mkdir()
        (src / "app.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_skips_init_files(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [])  # no modules registered
        src = tmp_path / "src"
        src.mkdir()
        (src / "__init__.py").write_text("")  # must not count as a module
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_prefers_03_development_src(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [])
        dev_src = tmp_path / "03-development" / "src"
        dev_src.mkdir(parents=True)
        (dev_src / "module.py").write_text("x = 1")
        fallback = tmp_path / "src"
        fallback.mkdir()  # fallback exists but should not be used
        # 03-development/src is preferred; "module" not in SAB → blocked
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1

    def test_nested_module_path(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["core.utils"])
        src = tmp_path / "src"
        (src / "core").mkdir(parents=True)
        (src / "core" / "utils.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_sab_path_notation_matches_actual(self, tmp_path):
        """SAB entries written as ``03-development/src/<pkg>/<mod>.py`` (real
        project layout — paths written by ``scripts/generate_sab.py``) must
        match actual files even though the format differs from dotted
        notation. Regression: prior to the fix, every module was reported as
        unregistered because path-format SAB entries never intersected with
        dotted-format actual module names."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(
            tmp_path,
            [
                "03-development/src/taskq/cli.py",
                "03-development/src/taskq/store.py",
                "03-development/src/taskq/executor.py",
                "03-development/src/__main__.py",
            ],
        )
        src = tmp_path / "03-development" / "src" / "taskq"
        src.mkdir(parents=True)
        for name in ("cli.py", "store.py", "executor.py"):
            (src / name).write_text("x = 1")
        (tmp_path / "03-development" / "src" / "__main__.py").write_text("")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_sab_path_notation_detects_unregistered(self, tmp_path):
        """Path-notation SAB listing must still detect unregistered modules —
        mixing SAB paths with new actual files should block Gate 1."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["03-development/src/taskq/cli.py"])
        src = tmp_path / "03-development" / "src" / "taskq"
        src.mkdir(parents=True)
        (src / "cli.py").write_text("x = 1")
        (src / "store.py").write_text("x = 1")  # not in SAB
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1

    def test_sab_mixed_dotted_and_path(self, tmp_path):
        """SAB entries may mix dotted and path notations in different layers;
        both must normalise to the same set."""
        from cli.gate_cmds import _check_sab_module_alignment
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        sab_data = {
            "layers": [
                {"name": "core", "modules": ["core.utils"]},
                {"name": "app", "modules": ["03-development/src/app/main.py"]},
            ],
            "allowed_dependencies": [],
        }
        (tmp_path / ".methodology" / "SAB.json").write_text(
            json.dumps(sab_data), encoding="utf-8"
        )
        dev_src = tmp_path / "03-development" / "src"
        dev_src.mkdir(parents=True)
        (dev_src / "core").mkdir()
        (dev_src / "core" / "utils.py").write_text("x = 1")
        (dev_src / "app").mkdir()
        (dev_src / "app" / "main.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_dict_shaped_modules_with_implemented_in_registers_correctly(self, tmp_path):
        """SAB modules may be dict-shaped {"name": ..., "implemented_in": ...}
        (the official schema form for a module whose logical name differs
        from its physical location). Regression: prior to the fix, dict
        entries silently normalised to None, making the registered set
        permanently empty."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [
            {"name": "app.cli", "implemented_in": "app.interface.cli"},
        ])
        src = tmp_path / "03-development" / "src" / "app" / "interface"
        src.mkdir(parents=True)
        (src / "cli.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_dict_shaped_modules_fall_back_to_name_when_no_implemented_in(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [{"name": "app.cli"}])
        src = tmp_path / "03-development" / "src" / "app"
        src.mkdir(parents=True)
        (src / "cli.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_dict_shaped_modules_still_blocks_on_unregistered(self, tmp_path):
        """Fixing dict-entry normalization must not disable the unregistered
        check for genuinely unregistered files."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [
            {"name": "app.cli", "implemented_in": "app.interface.cli"},
        ])
        src = tmp_path / "03-development" / "src" / "app" / "interface"
        src.mkdir(parents=True)
        (src / "cli.py").write_text("x = 1")
        (src / "store.py").write_text("x = 1")  # not in SAB → must still BLOCK
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1

    def test_sab_mixed_dict_and_string_modules(self, tmp_path):
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, [
            "app.core",
            {"name": "app.cli", "implemented_in": "app.interface.cli"},
        ])
        src = tmp_path / "03-development" / "src" / "app"
        src.mkdir(parents=True)
        (src / "core.py").write_text("x = 1")
        (src / "interface").mkdir()
        (src / "interface" / "cli.py").write_text("x = 1")
        assert _check_sab_module_alignment(str(tmp_path), gate=1) is None

    def test_unregistered_scan_matches_discover_modules_at(self, tmp_path):
        """Round 6 station 2: the (a) unregistered-direction scan now
        delegates to sab_amender.discover_modules_at instead of a locally
        re-implemented rglob loop (the two had silently diverged — this
        scan never skipped ``__pycache__``). A direct call to
        discover_modules_at on the same tree and the gate's own decision
        must agree, since they are now the same code path."""
        from cli.gate_cmds import _check_sab_module_alignment
        from core.quality_gate.sab_amender import discover_modules_at
        from core.utils.project_layout import ProjectLayout

        self._make_sab(tmp_path, ["app.core"])
        src = tmp_path / "03-development" / "src" / "app"
        src.mkdir(parents=True)
        (src / "core.py").write_text("x = 1")
        (src / "extra.py").write_text("x = 1")  # unregistered

        active_src_dir = ProjectLayout(str(tmp_path)).active_src_dir
        direct = set(discover_modules_at(active_src_dir))
        assert {"app.core", "app.extra"} <= direct
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1


# =============================================================================
# _check_sab_module_alignment — phantom branch + per-FR scoping (2026-07-08 fix)
#
# Bug: phantom detection (SAB declares a module the codebase lacks) was
# project-wide, but Gate 1 runs per-FR in sequence (P3/P5/P7/P8). Gating an
# early FR tripped on later FRs' modules that legitimately don't exist yet.
# Fix narrows the phantom set via `fr_module_traceability` before blocking.
# =============================================================================

class TestSabPhantomPerFrScoping:
    def _make_sab(self, tmp_path: Path, modules: list) -> None:
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        sab_data = {
            "layers": [{"name": "app", "modules": modules}],
            "allowed_dependencies": [],
        }
        (tmp_path / ".methodology" / "SAB.json").write_text(
            json.dumps(sab_data), encoding="utf-8"
        )

    def _make_manifest(self, tmp_path: Path, *, traceability: dict, gate1: dict) -> None:
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        manifest = {
            "fr_module_traceability": traceability,
            "gate_results": {"gate1": gate1},
        }
        (tmp_path / ".methodology" / "quality_manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )

    def _make_src(self, tmp_path: Path, *existing_modules: str) -> None:
        src = tmp_path / "src"
        src.mkdir(exist_ok=True)
        for mod in existing_modules:
            (src / f"{mod}.py").write_text("x = 1")

    def test_phantom_blocks_without_fr_id(self, tmp_path):
        """fr_id=None preserves original unscoped (global) behavior."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["taskq.cli", "taskq.cache"])
        self._make_src(tmp_path, "taskq.cli")  # taskq.cache missing
        assert _check_sab_module_alignment(str(tmp_path), gate=1) == 1

    def test_phantom_not_owned_by_current_fr_is_skipped(self, tmp_path):
        """Reproduces the P3 FR-01 false positive: FR-01 gated first, FR-04's
        module legitimately doesn't exist yet — must NOT block FR-01."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["taskq.cli", "taskq.cache"])
        self._make_src(tmp_path, "taskq.cli")  # taskq.cache (FR-04) not built yet
        self._make_manifest(
            tmp_path,
            traceability={"FR-01": "taskq.cli", "FR-04": "taskq.cache"},
            gate1={},  # no FR has passed gate1 yet
        )
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") is None

    def test_phantom_owned_by_current_fr_still_blocks(self, tmp_path):
        """A module the FR BEING GATED owns is still its own responsibility.
        Round 100 站1: PHANTOM direction (SAB→code) returns
        `EX_FR_STEP_PHANTOM_ABORT` (45) so run-fr-step's wrapper classifies it
        via `_abort_dispatch_infra_or_harness_bug` with cls='PHANTOM' and
        propagates 45 through to the workflow driver — a distinct code from
        the UNREGISTERED 25, matching the Round 25 rule that opposite
        remediation channels get distinct codes."""
        from cli.gate_cmds import _check_sab_module_alignment
        from cli.exit_codes import EX_FR_STEP_PHANTOM_ABORT
        self._make_sab(tmp_path, ["taskq.cli"])
        self._make_src(tmp_path)  # taskq.cli itself missing
        self._make_manifest(
            tmp_path,
            traceability={"FR-01": "taskq.cli"},
            gate1={},
        )
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") == EX_FR_STEP_PHANTOM_ABORT

    def test_phantom_owned_by_already_passed_fr_still_blocks(self, tmp_path):
        """A module owned by an FR that already passed Gate 1 going missing
        is a real regression, not a sequencing artifact — must still block.
        Round 100 站1: same 45-exit code as `test_phantom_owned_by_current_fr_still_blocks`."""
        from cli.gate_cmds import _check_sab_module_alignment
        from cli.exit_codes import EX_FR_STEP_PHANTOM_ABORT
        self._make_sab(tmp_path, ["taskq.cli", "taskq.cache"])
        self._make_src(tmp_path, "taskq.cli")  # taskq.cache (FR-04, already PASS) missing
        self._make_manifest(
            tmp_path,
            traceability={"FR-01": "taskq.cli", "FR-04": "taskq.cache"},
            gate1={"FR-04": {"score": 97.0, "quality_complete": True}},
        )
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") == EX_FR_STEP_PHANTOM_ABORT

    def test_phantom_unowned_module_is_skipped_at_fr_gate1(self, tmp_path):
        """A module with no FR owner in fr_module_traceability at all (e.g.
        shared/entry-layer scaffolding like config/models/__main__) is not any
        FR's TDD responsibility — blocking here only punishes whichever FR
        happens to gate first. The real enforcement point for a permanently-
        missing SAB module is preflight_sab_check (phase_hooks.py:341), which
        is unconditional and phase-gated at P4 entry, independent of
        fr_module_traceability."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, ["taskq.cli", "taskq.config"])
        self._make_src(tmp_path, "taskq.cli")  # taskq.config never traced to any FR
        self._make_manifest(
            tmp_path,
            traceability={"FR-01": "taskq.cli"},  # taskq.config absent from mapping
            gate1={},
        )
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") is None

    def test_phantom_manifest_unreadable_falls_back_to_unscoped(self, tmp_path):
        """No quality_manifest.json at all — can't determine ownership, stay
        conservative and block (same as fr_id=None). Round 100 站1: the
        `fr_id is not None` arm of `_check_sab_module_alignment` returns
        EX_FR_STEP_PHANTOM_ABORT (45) so run-fr-step can route the halt into
        the PHANTOM branch of `_abort_dispatch_infra_or_harness_bug`; the
        whole-gate arm keeps returning 1 so cmd_run_gate's own caller still
        gets a discriminator."""
        from cli.gate_cmds import _check_sab_module_alignment
        from cli.exit_codes import EX_FR_STEP_PHANTOM_ABORT
        self._make_sab(tmp_path, ["taskq.cli", "taskq.cache"])
        self._make_src(tmp_path, "taskq.cli")
        # no manifest written at all
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") == EX_FR_STEP_PHANTOM_ABORT

    def test_phantom_list_traceability_entry(self, tmp_path):
        """fr_module_traceability entries may be list[str] (an FR owning
        multiple modules), not just str — ownership lookup must handle both.
        Round 100 站1: 45 on PHANTOM direction, distinct from the legacy 1
        that this assertion used to expect."""
        from cli.gate_cmds import _check_sab_module_alignment
        from cli.exit_codes import EX_FR_STEP_PHANTOM_ABORT
        self._make_sab(tmp_path, ["taskq.cli", "taskq.store"])
        self._make_src(tmp_path)  # both missing
        self._make_manifest(
            tmp_path,
            traceability={"FR-01": ["taskq.cli", "taskq.store"]},
            gate1={},
        )
        assert _check_sab_module_alignment(str(tmp_path), gate=1, fr_id="FR-01") == EX_FR_STEP_PHANTOM_ABORT


# =============================================================================
# _print_fr_scoped_overrides_py  (FR scope uses fr_module_traceability,
# not import-based detection — commit pending)
# =============================================================================

class TestPrintFrScopedOverridesPy:
    """When ``quality_manifest.json`` declares ``fr_module_traceability[fr_id]``,
    _print_fr_scoped_overrides_py must scope coverage to that module alone,
    not to every module imported by the test file. Prior to the fix, a test
    that imported helpers from other FRs' modules reported ~1/N coverage
    instead of the true per-module coverage, blocking legitimate GATE1-DELTA
    re-evaluations in carry-forward phases (P5/P7/P8)."""

    def _setup(self, tmp_path):
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        # Project layout: 03-development/{src,tests}/<pkg>/<mod>.py
        (tmp_path / "03-development" / "src" / "taskq").mkdir(parents=True)
        (tmp_path / "03-development" / "tests").mkdir(parents=True)
        for mod in ("cache", "cli", "store"):
            (tmp_path / "03-development" / "src" / "taskq" / f"{mod}.py").write_text("x = 1")
        # config.py is imported by NO test file and claimed by NO FR. The
        # fixture previously had no such module — every module it created was
        # imported by test_fr04.py — so "narrow the scope" and "put everything
        # in the scope" produced identical output and the whole-repo-collapse
        # regression of 35214a0 passed unnoticed (Round 18 站1). Any assertion
        # that scope narrowing actually narrows needs this shape.
        (tmp_path / "03-development" / "src" / "taskq" / "config.py").write_text("y = 1")
        # Package-style claim shape: an FR names "taskq.executor" while the
        # real code lives in executor/runner.py (the "Fix III" case handled in
        # cov_utils.resolve_fr_scoped_src_files).
        _exec = tmp_path / "03-development" / "src" / "taskq" / "executor"
        _exec.mkdir()
        (_exec / "__init__.py").write_text("")
        (_exec / "runner.py").write_text("z = 1")
        (tmp_path / "03-development" / "tests" / "test_fr04.py").write_text(
            "from taskq.cli import cmd\n"
            "from taskq.store import load_task\n"
            "from taskq.cache import lookup\n"
        )
        return tmp_path

    def test_uses_fr_module_traceability_when_present(self, tmp_path, capsys):
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": "taskq.cache", "FR-01": "taskq.cli"},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        # Only the owned module (cache) should appear in the include flag.
        assert "cache.py" in out
        assert "cli.py" not in out
        # store.py is imported by the test but owned by another concern;
        # config.py is neither imported nor owned. Neither belongs in FR-04's
        # Gate 1 scope: shared/infrastructure modules are measured by Gate 2
        # (`scope: full_phase`) at P3 exit, not charged to whichever FR
        # happens to run its per-FR checkpoint first (Round 18 站1).
        assert "store.py" not in out
        assert "config.py" not in out

    def test_package_claim_does_not_leak_submodules_into_other_frs(self, tmp_path, capsys):
        """A package-style claim ("taskq.executor" covering executor/runner.py)
        must stay inside its own FR's scope. 35214a0's orphan fold compared the
        submodule's dotted name (taskq.executor.runner) against the claim set
        ({taskq.executor}), found no exact match, called it unclaimed, and
        appended it to EVERY FR's scope — so FR-04's Gate 1 coverage was
        diluted by FR-02's internals."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {
                "FR-04": "taskq.cache", "FR-02": "taskq.executor",
            },
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        assert "cache.py" in out
        assert "runner.py" not in out, (
            "FR-02's package internals leaked into FR-04's Gate 1 coverage scope"
        )

    def test_falls_back_to_imports_when_no_traceability(self, tmp_path, capsys):
        """No ``fr_module_traceability`` → fall back to import-based detection
        (preserves backward compatibility for projects that never declared
        the trace)."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {"quality_targets": {"min_coverage": 80}}
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        # All imported modules (cache, cli, store) appear because no
        # traceability declares the FR's owned module.
        for mod in ("cache.py", "cli.py", "store.py"):
            assert f"{mod}" in out, f"{mod} should appear in fallback scope"
        # ...but the fallback is still import-BASED: a module the test file
        # never imports stays out. 35214a0's orphan fold made every module
        # "unclaimed" when the trace was absent, appending all of them and
        # silently turning this narrowing into dead code (Round 18 站1).
        assert "config.py" not in out, (
            "import-based scope narrowing collapsed back to whole-repo"
        )

    def test_skips_traceability_when_owned_path_missing(self, tmp_path, capsys):
        """If fr_module_traceability points to a file that does not exist
        (e.g. stale trace after refactor), fall back to imports rather than
        reporting an empty scope."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": "taskq.deleted_module"},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        # Imports still drive scope when owned path is missing.
        assert "cache.py" in out
        assert "cli.py" in out

    def test_does_not_crash_on_dot_trace(self, tmp_path, capsys, recwarn):
        """fr_trace='.' (or '..') previously raised ValueError from
        Path.with_suffix() and aborted the entire Gate 1 run. A malformed
        trace must now warn and fall back to import-based detection."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": "."},
            "quality_targets": {"min_coverage": 80},
        }
        # Must not raise.
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        # Falls back to imports (all 3 modules appear).
        for mod in ("cache.py", "cli.py", "store.py"):
            assert mod in out, f"{mod} should appear after malformed trace"
        # And a warning was emitted.
        assert any(
            "malformed" in str(w.message) for w in recwarn.list
        ), "expected a malformed-trace warning"

    def test_does_not_crash_on_double_dot_trace(self, tmp_path, capsys, recwarn):
        """Same protection for '..' trace."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": ".."},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        for mod in ("cache.py", "cli.py", "store.py"):
            assert mod in out
        assert any("malformed" in str(w.message) for w in recwarn.list)

    def test_does_not_crash_on_traversal_segment_trace(self, tmp_path, capsys, recwarn):
        """A trace containing '..' as a path segment (e.g. 'taskq/../sub')
        must be rejected before any path is constructed."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": "taskq/../outside"},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        for mod in ("cache.py", "cli.py", "store.py"):
            assert mod in out
        assert any("malformed" in str(w.message) for w in recwarn.list)

    def test_warns_on_non_string_trace(self, tmp_path, capsys, recwarn):
        """Non-string fr_trace (int, dict, etc.) must warn and fall back
        to imports rather than silently ignoring the schema violation."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": 42},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        for mod in ("cache.py", "cli.py", "store.py"):
            assert mod in out
        assert any(
            "expected str or list[str]" in str(w.message) for w in recwarn.list
        )

    def test_accepts_list_of_traces(self, tmp_path, capsys, recwarn):
        """fr_trace may also be list[str] (multiple owned modules)."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": ["taskq.cache", "taskq.cli"]},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        # Both owned modules appear; store.py (not owned, not imported by test)
        # should not appear since traceability claims all imports already.
        assert "cache.py" in out
        assert "cli.py" in out
        assert not any("malformed" in str(w.message) for w in recwarn.list)

    def test_list_with_non_string_emits_warning(self, tmp_path, capsys, recwarn):
        """A list containing non-string entries warns and processes only
        the valid strings."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {"FR-04": ["taskq.cache", 42, None]},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        assert "cache.py" in out
        assert any(
            "non-string entries" in str(w.message) for w in recwarn.list
        )

    def test_unshared_modules_pull_in_no_sibling_test_file(self, tmp_path, capsys):
        """FR-01 and FR-04 own different modules (cli vs cache) — no sibling
        test file should be pulled into FR-04's coverage command."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        (tmp_path / "03-development" / "tests" / "test_fr01.py").write_text(
            "from taskq.cli import cmd\n"
        )
        manifest = {
            "fr_module_traceability": {"FR-04": "taskq.cache", "FR-01": "taskq.cli"},
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        assert "test_fr01.py" not in out

    def test_shared_module_pulls_in_sibling_when_actually_shared(self, tmp_path, capsys):
        """taskq.cache is claimed by both FR-01 and FR-04 (a shared module).
        FR-04's coverage command must run FR-01's test file too, not just its
        own — otherwise the file's coverage is measured against a test suite
        that only exercises FR-04's slice of it, and FR-01 adding code later
        would silently regress FR-04's next Gate-1 re-check (the FR-02
        Phase-5 incident this fixes)."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        (tmp_path / "03-development" / "tests" / "test_fr01.py").write_text(
            "from taskq.cache import lookup\n"
        )
        manifest = {
            "fr_module_traceability": {
                "FR-04": "taskq.cache",
                "FR-01": ["taskq.store", "taskq.cache"],
            },
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        assert "03-development/tests/test_fr01.py" in out

    def test_sibling_test_file_missing_on_disk_is_skipped(self, tmp_path, capsys):
        """A sibling FR claims the same module but its test file was never
        written yet (e.g. an earlier phase) — must not inject a nonexistent
        path into the pytest invocation."""
        from cli.gate_cmds import _print_fr_scoped_overrides_py
        self._setup(tmp_path)
        manifest = {
            "fr_module_traceability": {
                "FR-04": "taskq.cache",
                "FR-09": "taskq.cache",  # test_fr09.py deliberately not created
            },
            "quality_targets": {"min_coverage": 80},
        }
        _print_fr_scoped_overrides_py(
            str(tmp_path), "FR-04",
            "03-development/tests/test_fr04.py", "03-development/src",
            manifest, non_code_frs=set(), cov_threshold=80,
        )
        out = capsys.readouterr().out
        assert "test_fr09.py" not in out


class TestFinalizeGate4StateJsonWriteBeforePush:
    """Site 3: _cmd_finalize_gate_impl gate-4 branch must write state.json
    BEFORE git.commit_and_push_gate() and use atomic_write_json (not raw write_text).
    """

    def _run_with_spy(self, tmp_path, monkeypatch, gate=4, phase=6, push_ok=True):
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / f"gate{gate}_result.json").write_text(
            json.dumps({"composite_score": 90.0}), encoding="utf-8"
        )
        meth = tmp_path / ".methodology"
        meth.mkdir(parents=True, exist_ok=True)
        state_path = meth / "state.json"
        state_path.write_text(json.dumps({"existing": True}), encoding="utf-8")
        (meth / "quality_manifest.json").write_text(
            json.dumps({"gate_results": {}}), encoding="utf-8"
        )

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._check_gate4_prerequisites", lambda *_a: False)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        # Bypass structural postflight (artifact links + drift) — irrelevant to
        # the write-before-push assertion and would otherwise need a fully
        # populated phase artifact tree.
        class _FakePhaseHooks:
            def __init__(self, *_a, **_kw): pass
            def postflight_artifact_links(self): return {"passed": True}
            def postflight_drift_check(self): return {"passed": True}
        import core.phase_hooks as _ph_mod
        monkeypatch.setattr(_ph_mod, "PhaseHooks", _FakePhaseHooks)

        # Bypass PhaseTruthVerifier (HR-11) — also irrelevant; requires full
        # phase artifact tree and runs only for phase exit gates.
        class _FakePhaseTruthVerifier:
            def __init__(self, *_a, **_kw): pass
            def verify(self): return {"passed": True, "total_score": 100.0}
        import core.quality_gate.phase_truth_verifier as _ptv_mod
        monkeypatch.setattr(_ptv_mod, "PhaseTruthVerifier", _FakePhaseTruthVerifier)

        call_order: list[str] = []

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_fr_gate1(self, *_a): pass
            def commit_and_push_gate(self, *_a):
                call_order.append("commit_and_push_gate")
                return push_ok

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=gate, score=90.0, dimensions=[],
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=1,
                )

        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        from core.atomic_io import atomic_write_json as _orig_atomic

        def _spy(path, data, **_kw):
            if Path(path).name == "state.json":
                call_order.append("atomic_write_json(state.json)")
            _orig_atomic(path, data)

        monkeypatch.setattr("cli.gate_cmds.atomic_write_json", _spy)

        # capture raw write_text calls on state.json
        raw_writes: list[str] = []
        _orig_write_text = Path.write_text

        def _write_text_spy(self, *a, **kw):
            if self.name == "state.json":
                raw_writes.append("write_text(state.json)")
            return _orig_write_text(self, *a, **kw)

        monkeypatch.setattr(Path, "write_text", _write_text_spy)

        args = argparse.Namespace(
            project=str(tmp_path), gate=gate, phase=phase, fr_id=None,
        )
        rc = _cmd_finalize_gate_impl(args)
        return rc, call_order, raw_writes, state_path

    def test_gate4_state_json_written_before_commit_and_push_gate(self, tmp_path, monkeypatch):
        rc, call_order, raw_writes, state_path = self._run_with_spy(
            tmp_path, monkeypatch, gate=4, phase=6
        )
        assert rc == 0

        # 1. on-disk content
        sd = json.loads(state_path.read_text(encoding="utf-8"))
        assert sd["last_milestone_command"] == "finalize-gate --gate 4 --phase 6"
        assert sd["existing"] is True

        # 2. ordering
        idx_write = call_order.index("atomic_write_json(state.json)")
        idx_push = call_order.index("commit_and_push_gate")
        assert idx_write < idx_push, (
            f"state.json write must precede commit_and_push_gate; got: {call_order}"
        )

        # 3. must use atomic_write_json, NOT raw write_text
        assert not raw_writes, (
            f"gate-4 audit write must use atomic_write_json, not raw write_text; "
            f"raw write_text calls: {raw_writes}"
        )

    def test_reverted_on_push_failure(self, tmp_path, monkeypatch):
        """B3 (弱點強化): commit_and_push_gate failing must revert the
        optimistic last_milestone_command write — same class as the
        push-milestone/push-checkpoint reverts (dd9129b): downstream
        ci_state_helper trusts last_milestone_command alone, so a failed
        gate-4 push must not read as a completed finalize."""
        rc, _call_order, _raw_writes, state_path = self._run_with_spy(
            tmp_path, monkeypatch, gate=4, phase=6, push_ok=False
        )
        assert rc == 6
        sd = json.loads(state_path.read_text(encoding="utf-8"))
        assert "last_milestone_command" not in sd, (
            "failed gate-4 push left last_milestone_command="
            f"{sd.get('last_milestone_command')!r} in state.json — a failed "
            "finalize reads as pushed"
        )
        assert sd["existing"] is True

    def test_skip_when_state_json_missing(self, tmp_path, monkeypatch):
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / "gate4_result.json").write_text(
            json.dumps({"composite_score": 90.0}), encoding="utf-8"
        )
        (tmp_path / ".methodology").mkdir(parents=True, exist_ok=True)
        (tmp_path / ".methodology" / "quality_manifest.json").write_text(
            json.dumps({"gate_results": {}}), encoding="utf-8"
        )
        # NOTE: state.json intentionally NOT created

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._check_gate4_prerequisites", lambda *_a: False)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        # Bypass structural postflight (artifact links + drift) — irrelevant to
        # the write-before-push assertion and would otherwise need a fully
        # populated phase artifact tree.
        class _FakePhaseHooks:
            def __init__(self, *_a, **_kw): pass
            def postflight_artifact_links(self): return {"passed": True}
            def postflight_drift_check(self): return {"passed": True}
        import core.phase_hooks as _ph_mod
        monkeypatch.setattr(_ph_mod, "PhaseHooks", _FakePhaseHooks)

        # Bypass PhaseTruthVerifier (HR-11) — also irrelevant; requires full
        # phase artifact tree and runs only for phase exit gates.
        class _FakePhaseTruthVerifier:
            def __init__(self, *_a, **_kw): pass
            def verify(self): return {"passed": True, "total_score": 100.0}
        import core.quality_gate.phase_truth_verifier as _ptv_mod
        monkeypatch.setattr(_ptv_mod, "PhaseTruthVerifier", _FakePhaseTruthVerifier)

        call_order: list[str] = []

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_and_push_gate(self, *_a):
                call_order.append("commit_and_push_gate")
                return True

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=4, score=90.0, dimensions=[],
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=1,
                )

        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        args = argparse.Namespace(
            project=str(tmp_path), gate=4, phase=6, fr_id=None,
        )
        rc = _cmd_finalize_gate_impl(args)
        assert rc == 0
        # push still happened; audit write was skipped (no state.json to write)
        assert "commit_and_push_gate" in call_order


class TestFinalizeGate4PostPushDirtyWarn:
    """Site 3: _cmd_finalize_gate_impl gate-4 should warn (NOT fail) when
    post-push tree is dirty."""

    def _setup(self, tmp_path, monkeypatch, dirty_paths):
        from harness.harness_bridge import GateResult

        sessi = tmp_path / ".sessi-work"
        sessi.mkdir(parents=True, exist_ok=True)
        (sessi / "gate4_result.json").write_text(
            json.dumps({"composite_score": 90.0}), encoding="utf-8",
        )
        meth = tmp_path / ".methodology"
        meth.mkdir(parents=True, exist_ok=True)
        (meth / "state.json").write_text(
            json.dumps({"existing": True}), encoding="utf-8",
        )
        (meth / "quality_manifest.json").write_text(
            json.dumps({"gate_results": {}}), encoding="utf-8",
        )

        monkeypatch.setattr("cli.gate_cmds._finalize_gate_preflight", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_fr_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._finalize_gate_cross_checks", lambda *_a: None)
        monkeypatch.setattr("cli.gate_cmds._check_gate4_prerequisites",
                            lambda *_a: False)
        monkeypatch.setattr("cli.gate_cmds._update_state_checkpoint", lambda *_, **__: None)
        monkeypatch.setattr("core.claude_md.update_claude_md", lambda _p: None)
        from core.quality_gate import gate1_evidence as _ge
        monkeypatch.setattr(_ge, "record_gate_timestamp", lambda *_a: None)
        monkeypatch.setattr("cli._shared._generate_stage_pass", lambda *_a: None)

        class _FakePhaseHooks:
            def __init__(self, *_a, **_kw): pass
            def postflight_artifact_links(self): return {"passed": True}
            def postflight_drift_check(self): return {"passed": True}
        import core.phase_hooks as _ph_mod
        monkeypatch.setattr(_ph_mod, "PhaseHooks", _FakePhaseHooks)

        class _FakePhaseTruthVerifier:
            def __init__(self, *_a, **_kw): pass
            def verify(self): return {"passed": True, "total_score": 100.0}
        import core.quality_gate.phase_truth_verifier as _ptv_mod
        monkeypatch.setattr(_ptv_mod, "PhaseTruthVerifier", _FakePhaseTruthVerifier)

        call_order: list[str] = []

        class FakeGit:
            def ensure_gitignore(self): pass
            def commit_and_push_gate(self, *_a):
                call_order.append("commit_and_push_gate")
                return True

        monkeypatch.setattr("cli._shared._make_git", lambda *_a: FakeGit())
        monkeypatch.setattr("cli._shared._post_push_self_check",
            lambda _p: list(dirty_paths),
        )

        class FakeBridge:
            def prepare_gate(self, **_): return object()
            def finalize_gate(self, _ctx, **_):
                return GateResult(
                    gate_num=4, score=90.0, dimensions=[],
                    open_critical=0, open_high=0,
                    quality_complete=True, rounds_used=1,
                )
        import harness.harness_bridge as hb
        monkeypatch.setattr(hb, "HarnessBridge", FakeBridge)

        return call_order

    def test_warns_on_post_push_dirty(self, tmp_path, monkeypatch, capsys):
        call_order = self._setup(
            tmp_path, monkeypatch,
            dirty_paths=[".methodology/quality_manifest.json"],
        )
        args = argparse.Namespace(
            project=str(tmp_path), gate=4, phase=6, fr_id=None,
        )
        rc = _cmd_finalize_gate_impl(args)
        out = capsys.readouterr().out
        assert rc == 0
        assert "[WARN] post-push dirty tree" in out
        assert "quality_manifest.json" in out
        assert "commit_and_push_gate" in call_order

    def test_silent_on_clean(self, tmp_path, monkeypatch, capsys):
        call_order = self._setup(tmp_path, monkeypatch, dirty_paths=[])
        args = argparse.Namespace(
            project=str(tmp_path), gate=4, phase=6, fr_id=None,
        )
        rc = _cmd_finalize_gate_impl(args)
        out = capsys.readouterr().out
        assert rc == 0
        assert "[WARN] post-push dirty tree" not in out
        assert "commit_and_push_gate" in call_order


# =============================================================================
# _check_sab_module_alignment: --auto-amend-sab opt-in flag (PR: P3 IMPROVE→GATE1)
#
# Bug: when TDD-IMPROVE extracted a new .py (e.g. DRY helper like taskq._env),
# Gate 1 BLOCKed with "Unregistered modules detected" — forcing the operator
# into a hand-edit or a JS-orchestrator-prompt workaround. Fix adds an
# opt-in `--auto-amend-sab` flag that calls the idempotent `amend_sab` and
# emits an audit line. Phantom drift is NEVER auto-amended (real deletion gap).
# =============================================================================

class TestRunGateAutoAmendSab:
    """`run-gate --auto-amend-sab` opt-in: closes unregistered drift only."""

    def _make_sab(self, tmp_path: Path, modules: list) -> None:
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        sab_data = {
            "layers": [{"name": "app", "modules": modules}],
            "allowed_dependencies": [],
        }
        (tmp_path / ".methodology" / "SAB.json").write_text(
            json.dumps(sab_data), encoding="utf-8"
        )

    def _make_src(self, tmp_path: Path, *module_files: str) -> None:
        src = tmp_path / "03-development" / "src" / "app"
        src.mkdir(parents=True, exist_ok=True)
        for name in module_files:
            (src / f"{name}.py").write_text("x = 1")

    def test_default_off_still_blocks_on_unregistered(self, tmp_path, capsys):
        """Without `--auto-amend-sab` (default), unregistered drift MUST block
        — opt-in defaults preserve the strict GATE1 semantics per the
        `gate_cmds.py:940` design comment."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, modules=["app.seed"])
        self._make_src(tmp_path, "seed", "unregistered_one")

        rc = _check_sab_module_alignment(str(tmp_path), gate=1)
        out = capsys.readouterr().out
        assert rc == 1, "Default must BLOCK on unregistered drift"
        assert "Unregistered modules detected" in out
        assert "app.unregistered_one" in out

    def test_auto_amend_sab_on_closes_unregistered_drift(self, tmp_path, capsys):
        """With `auto_amend=True`, the function MUST register the new module
        to SAB.json, emit an audit line, and return None (fall-through to
        gate evaluation)."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, modules=["app.seed"])
        self._make_src(tmp_path, "seed", "extra_one")

        rc = _check_sab_module_alignment(str(tmp_path), gate=1, auto_amend=True)
        out = capsys.readouterr().out

        assert rc is None, (
            f"Expected fall-through (None) after auto-amend, got {rc}. "
            f"Output: {out}"
        )
        assert "[amend-sab] auto-registered" in out, (
            f"Audit line missing — operator cannot trace the auto-fix. Got: {out}"
        )
        assert "app.extra_one" in out

        # Confirm SAB.json was actually mutated (this is the audit point).
        sab_after = json.loads((tmp_path / ".methodology" / "SAB.json").read_text())
        registered_names = {
            m if isinstance(m, str) else m["name"]
            for layer in sab_after["layers"]
            for m in layer["modules"]
        }
        assert "app.extra_one" in registered_names
        assert "app.seed" in registered_names

    def test_auto_amend_sab_phantom_branch_unchanged(self, tmp_path, capsys):
        """Phantom drift (SAB declares, src lacks) MUST block even with
        auto_amend=True — silently removing phantoms would mask real
        deletion drift. Only the unregistered direction is auto-healable."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, modules=["app.seed", "app.never_implemented"])
        self._make_src(tmp_path, "seed")  # `never_implemented` is NOT created

        rc = _check_sab_module_alignment(str(tmp_path), gate=1, auto_amend=True)
        out = capsys.readouterr().out
        assert rc == 1, "Phantom drift MUST block — auto_amend is unregistered-only"
        assert "Phantom modules" in out
        assert "app.never_implemented" in out

    def test_auto_amend_sab_does_not_duplicate_path_form_entries(self, tmp_path, capsys):
        """Regression: `_check_sab_module_alignment` passed an ABSOLUTE src_dir
        Path into `amend_sab`, which treats src_dir as a RELATIVE prefix string
        for stripping path-form SAB entries (e.g. "03-development/src/app/seed.py").
        With the absolute path, the prefix strip silently failed, so an
        already-registered path-form module was mis-detected as unregistered
        and re-added under its dotted name — corrupting SAB.json with a
        duplicate entry for the same module. Only `extra_one` (genuinely new)
        must be added; `seed` (already registered, path form) must NOT gain a
        second "app.seed" entry."""
        from cli.gate_cmds import _check_sab_module_alignment
        self._make_sab(tmp_path, modules=["03-development/src/app/seed.py"])
        self._make_src(tmp_path, "seed", "extra_one")

        rc = _check_sab_module_alignment(str(tmp_path), gate=1, auto_amend=True)
        out = capsys.readouterr().out
        assert rc is None, f"Expected fall-through (None) after auto-amend. Output: {out}"

        sab_after = json.loads((tmp_path / ".methodology" / "SAB.json").read_text())
        modules_after = sab_after["layers"][0]["modules"]
        assert modules_after == ["03-development/src/app/seed.py", "app.extra_one"], (
            f"path-form 'seed' entry must not be duplicated as 'app.seed': {modules_after}"
        )



class TestGate4TagIdempotency:
    """Round 95. `gate4-tag` was not idempotent, and P6's prompt paid for it.

    Round 93 fixed the step-0 GUARD (a `harness-v4-*` tag on disk no longer
    means advance-phase ran) and added "you MUST still execute steps 1-3" —
    but step 2 still read `GIT-TAG (skip if step 0 found an existing tag)`.
    An agent that obeys step 0 runs `gate4-tag` on a tag that already exists;
    `git tag -a` exits 128 and this command printed `[ERROR] git tag failed`
    and returned 1, burning the retry round Round 93 had just unblocked. An
    agent that obeys step 2 skips the whole step — including the
    `git push origin --tags` inside it, which is the only place the release
    tag is pushed (`advance-phase` pushes `origin HEAD`, no `--tags`).

    Making the command idempotent removes the reason step 2 needed a skip
    clause at all, so the push runs every round, and the protection lives in
    the CLI where a human or CI caller also gets it.
    """

    def _repo(self, tmp_path: Path, score: float = 98.0) -> Path:
        subprocess.run(["git", "init", "-q"], cwd=str(tmp_path), check=True)
        subprocess.run(["git", "config", "user.email", "t@t"], cwd=str(tmp_path), check=True)
        subprocess.run(["git", "config", "user.name", "t"], cwd=str(tmp_path), check=True)
        (tmp_path / "a.txt").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.txt"], cwd=str(tmp_path), check=True)
        subprocess.run(["git", "commit", "-qm", "init"], cwd=str(tmp_path), check=True)
        (tmp_path / ".methodology").mkdir(exist_ok=True)
        (tmp_path / ".methodology" / "gate4_result.json").write_text(
            json.dumps({"quality_complete": True, "composite_score": score}), encoding="utf-8"
        )
        return tmp_path

    def _tags(self, project: Path) -> list[str]:
        out = subprocess.run(
            ["git", "-C", str(project), "tag", "-l"],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        return sorted(out)

    def test_a_second_call_with_the_same_tag_succeeds(self, tmp_path, capsys):
        from cli.gate_cmds import cmd_gate4_tag
        project = self._repo(tmp_path)
        args = argparse.Namespace(project=str(project))

        assert cmd_gate4_tag(args) == 0
        first = self._tags(project)
        assert len(first) == 1, first

        rc = cmd_gate4_tag(args)
        out = capsys.readouterr().out
        assert rc == 0, (
            "a round that already created this tag and was cut short before "
            "advance-phase must be able to re-run step 2 — this returning 1 "
            f"is the dead end Round 93 unblocked and step 2 re-created. Output:\n{out}"
        )
        assert self._tags(project) == first, "the existing tag must not be moved or duplicated"
        assert "already exists" in out

    def test_a_different_score_still_creates_its_own_tag(self, tmp_path):
        """Idempotency is per tag NAME, not "any harness-v4-* tag exists"."""
        from cli.gate_cmds import cmd_gate4_tag
        project = self._repo(tmp_path, score=98.0)
        args = argparse.Namespace(project=str(project))
        assert cmd_gate4_tag(args) == 0

        (project / ".methodology" / "gate4_result.json").write_text(
            json.dumps({"quality_complete": True, "composite_score": 99.0}), encoding="utf-8"
        )
        assert cmd_gate4_tag(args) == 0
        assert len(self._tags(project)) == 2, self._tags(project)

    def test_the_push_hint_is_still_printed_when_the_tag_already_existed(self, tmp_path, capsys):
        """The skip-clause removal in spec_phase6 relies on this: step 2 always
        reaches `git push origin --tags`, so the no-op path must not read as
        "nothing left to do"."""
        from cli.gate_cmds import cmd_gate4_tag
        project = self._repo(tmp_path)
        args = argparse.Namespace(project=str(project))
        cmd_gate4_tag(args)
        capsys.readouterr()
        cmd_gate4_tag(args)
        assert "git push origin --tags" in capsys.readouterr().out
