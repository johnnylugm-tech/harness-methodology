"""Round 47 站3 — the executor the six detection points never had.

Before this module the framework could say a tool was missing in six places
and put one there in none:

    cli/project_cmds.py:348   init-project [11/11]
    cli/phase_cmds.py:2090    run-phase (every phase entry, P1 included)
    cli/gate_cmds.py:1081     run-gate
    cli/gate_cmds.py:1553     finalize-gate
    cli/fr_cmds.py:1594       fr-step Gate 1 preflight
    cli/gate_cmds.py:270      _finalize_env_result (env-check)

All six printed a sentence of prose and returned non-zero. This is Round 43's
pattern at the environment layer — detected, with no executor — crossed with
Round 36's: the repair knowledge existed, in seven contradicting copies, and
was never executable. Station 1 made it a single fact; this makes it an action.

WHO CALLS IT. Repair belongs to callers that intend to change the tree, never
to ones that measure it. Round 43 站1 established that rule when it moved the
traceability auto-fix out of `preflight_traceability` (whose docstring promised
it mutated nothing) and into `run-phase`. So five of the six are wired and
finalize-gate is deliberately not: finalize-gate is the JUDGE. A tool that
vanished between run-gate and finalize-gate is a fact worth blocking on, not
one to paper over.

WHAT IT WILL NOT DO. 老闆's Round 47 boundary is pip into the project's own
venv. gitleaks is a Go binary, make is a platform toolchain, and the JS tools
belong to the project's package.json — for those the advice is printed and the
call still blocks. Running brew or sudo would change host state the framework
cannot undo.

WHY IT RE-PROBES. `pip install` exiting 0 is a claim about a resolve, not
evidence a tool is runnable. Round 24's pattern — a field existing is not the
field being true — applies unchanged, and station 2 measured the other
direction too: a pip round can fail on one unbuildable package
(scancode-toolkit needs ICU headers) while every tool it promised is already
present. The probe decides; pip's exit code is a diagnostic.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import harness.toolchains.bootstrap as _ssot
from harness.ssot_manifest import scaffold_project_manifest_from_ssot, ScaffoldOutcome

__all__ = [
    "RepairOutcome",
    "repair_missing_tools",
    "PROJECT_MANIFESTS",
    "ProjectDepsOutcome",
    "project_manifest",
    "install_project_dependencies",
    "scaffold_project_manifest_from_ssot",
]

# What a Python project uses to DECLARE what it needs, most specific first.
# The framework installs from one of these or from nothing: reconstructing a
# dependency list from imports, or from `pip freeze` of whatever happens to be
# installed, would make the framework the author of one of the project's own
# deliverables. 老闆's Round 47 ruling: block, and do not guess.
PROJECT_MANIFESTS: tuple[str, ...] = (
    "requirements.lock",
    "requirements.txt",
    "pyproject.toml",
    "package.json",
)


@dataclass
class RepairOutcome:
    """What was attempted, what pip said, and what is still true afterwards."""

    attempted_steps: list[str] = field(default_factory=list)
    unfixable: list[str] = field(default_factory=list)
    still_missing: list[str] = field(default_factory=list)
    pip_failures: list[str] = field(default_factory=list)
    skipped_reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.still_missing and not self.unfixable

    def advice_for(self, tool_id: str) -> str:
        """What a human must do for a tool the framework will not install."""
        return _ssot.install_advice(tool_id) or (
            f"no install path registered for {tool_id!r} — see "
            f"harness/toolchains/bootstrap.py"
        )

    def report_lines(self) -> list[str]:
        """Operator-facing detail: what is still absent and whose move it is."""
        lines: list[str] = []
        for tool_id in self.unfixable:
            lines.append(f"  ✗ {tool_id} — {self.advice_for(tool_id)}")
        for tool_id in self.still_missing:
            if tool_id in self.unfixable:
                continue
            lines.append(
                f"  ✗ {tool_id} — install attempted and it is still not "
                f"resolvable; {self.advice_for(tool_id)}"
            )
        lines.extend(f"  [pip] {failure}" for failure in self.pip_failures)
        return lines


def _installer_python(project: Path) -> str:
    """The interpreter pip runs under: the project's venv, else this one.

    The fallback is not a convenience — CI has no project venv (it installs
    into the runner's system python), and station 0's premise 3 measured that
    the only CI job running run-phase installs everything first, so repair
    cannot fire there anyway. One resolution rule covers both without a
    CI-shaped branch.
    """
    from scripts.bootstrap_env import venv_python

    found = venv_python(project)
    return str(found) if found is not None else sys.executable


def _default_reprobe(tool_ids: "list[str]", project: Path) -> list[str]:
    """Re-ask each tool's own check_cmd, venv-scoped like the gate will."""
    from core.utils.venv_env import venv_scoped_env
    from harness.tool_checks import run_spec_check
    from harness.toolchains.registry import TOOL_SPECS

    env = venv_scoped_env(project)
    still: list[str] = []
    for tool_id in tool_ids:
        spec = TOOL_SPECS.get(tool_id)
        if spec is None:
            still.append(tool_id)
            continue
        try:
            if not run_spec_check(spec, cwd=str(project), env=env):
                still.append(tool_id)
        except Exception as exc:  # pylint: disable=broad-exception-caught
            # Fail CLOSED and say so — a probe that raised did not measure.
            print(
                f"[WARN] env-repair: probe for {tool_id!r} raised ({exc}) — "
                f"counting it as still missing",
                file=sys.stderr,
            )
            still.append(tool_id)
    return still


def _pip_targets(tool_ids: "list[str]") -> "tuple[dict[str, list[str]], list[str]]":
    """Split *tool_ids* into {step -> packages to install} and the unfixable.

    gate-extras is installed PER PACKAGE rather than as the whole round.
    Station 2 measured why: scancode-toolkit fails to build on a host without
    ICU headers, and a single pip invocation is all-or-nothing, so asking for
    the whole round would deny import-linter and code-review-graph over an
    unrelated package's native dependency.
    """
    targets: dict[str, list[str]] = {}
    unfixable: list[str] = []
    for tool_id in tool_ids:
        step = _ssot.step_for_tool(tool_id)
        if step is None:
            unfixable.append(tool_id)
            continue
        package = _ssot.package_for_tool(tool_id)
        targets.setdefault(step, [])
        if package:
            targets[step].append(package)
    return targets, unfixable


def repair_missing_tools(
    project: "Path | str",
    tool_ids: "list[str]",
    *,
    run=subprocess.run,
    reprobe=_default_reprobe,
) -> RepairOutcome:
    """Install what pip can install, then re-measure. One attempt, no loop.

    A retry loop here would turn a broken index or a native-build failure into
    minutes of silence; the caller blocks with the true cause instead
    (Round 24's block_reason contract).
    """
    outcome = RepairOutcome()
    root = Path(project)
    tool_ids = list(dict.fromkeys(tool_ids))  # stable, de-duplicated
    if not tool_ids:
        return outcome

    isolated = [t for t in tool_ids if _ssot.isolated_package_for_tool(t)]
    targets, outcome.unfixable = _pip_targets([t for t in tool_ids if t not in isolated])
    fixable = [t for t in tool_ids if t not in outcome.unfixable]

    # An isolated tool is built in its own venv, never in the project's.
    from core.utils import isolated_tools

    isolated_names = dict.fromkeys(
        pkg for pkg in map(_ssot.isolated_package_for_tool, isolated) if pkg
    )
    for package in isolated_names:
        try:
            isolated_tools.ensure(package, _ssot.pinned_spec(package), run=run)
            outcome.attempted_steps.append(f"isolated:{package}")
        except isolated_tools.IsolatedInstallError as exc:
            outcome.pip_failures.append(f"isolated:{package}: {str(exc)[-400:]}")

    if targets:
        python = _installer_python(root)
        for step_name, packages in targets.items():
            step = next(s for s in _ssot.PIP_STEPS if s.name == step_name)
            args = packages or list(_ssot.pip_args(step))
            from scripts.bootstrap_env import replace_stale_pins
            replace_stale_pins(python, args, run=run)
            proc = run(
                [python, "-m", "pip", "install", *args],
                capture_output=True,
                text=True,
            )
            outcome.attempted_steps.append(step_name)
            if getattr(proc, "returncode", 1) != 0:
                outcome.pip_failures.append(
                    f"{step_name}: {(getattr(proc, 'stderr', '') or '')[-400:]}"
                )

    outcome.still_missing = reprobe(fixable, root) if fixable else []
    _record(root, tool_ids, outcome)
    return outcome


@dataclass
class ProjectDepsOutcome:
    """Whether the PROJECT's own runtime dependencies could be installed."""

    manifest: "Path | None" = None
    installed: bool = False
    blocked_reason: str = ""

    @property
    def ok(self) -> bool:
        return not self.blocked_reason


def _manifest_search_roots(project: Path) -> "list[Path]":
    """Where a manifest may live, using the layout SSOT rather than a guess.

    Measured 2026-08-12 across the five live projects: taskq-plus declares its
    dependencies at `03-development/requirements.txt`, not at the repo root —
    which is the canonical layout this framework itself imposes
    (ProjectLayout.phase3_development_dir). A root-only search would have
    reported "declares nothing" about a project that declares plainly, and
    then blocked it. Looking only where the framework already looks is the
    difference between a precondition and a false accusation.
    """
    from core.utils.project_layout import ProjectLayout

    roots = [project]
    try:
        layout = ProjectLayout(project)
        for candidate in (layout.phase3_development_dir, layout.active_src_dir.parent):
            if candidate not in roots and candidate.is_dir():
                roots.append(candidate)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        print(f"[WARN] env-repair: could not resolve the project layout "
              f"({exc}) — searching the repo root only", file=sys.stderr)
    return roots


def _declares_dependencies(manifest: Path) -> bool:
    """A pyproject.toml that only configures tools ([tool.*]) declares nothing."""
    if manifest.name != "pyproject.toml":
        return True
    import tomllib

    try:
        return "project" in tomllib.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True


def project_manifest(project: "Path | str") -> "Path | None":
    """The first dependency manifest *project* declares, or None."""
    root = Path(project)
    for search_root in _manifest_search_roots(root):
        for name in PROJECT_MANIFESTS:
            candidate = search_root / name
            if candidate.is_file() and _declares_dependencies(candidate):
                return candidate
    return None


def install_project_dependencies(
    project: "Path | str", *, language: str = "python", run=subprocess.run,
    scaffold_missing: bool = True,
) -> ProjectDepsOutcome:
    """Install what the project DECLARES it needs — never what it appears to use.

    Round 47 站5b. This is the other half of the environment: the framework's
    own toolchain comes from harness/toolchains/bootstrap.py, and a project's
    runtime dependencies come from the project. taskq-advance is the live case
    — its SPEC's NFR-07 requires requirements.txt, requirements.lock and
    08-config/SBOM.json, and `ls`/`find` show none of the three exist.

    A missing manifest BLOCKS and names itself. It is not an NFR-07 verdict:
    that requirement is enforced by its own tests (Round 46 站1 made their
    skipping visible). This is the installer stating its precondition — it was
    asked to prepare an environment and nothing declares what that environment
    is. The two happen to point at the same file; they are different facts with
    different owners, and conflating them would be Round 38's shape (one
    dimension, several enforcers).

    `scaffold_missing=False` (CI, `install-project-deps`) installs a manifest
    that exists and otherwise reports nothing declared: CI must not author one.
    """
    outcome = ProjectDepsOutcome()
    root = Path(project)

    if language != "python":
        # Not a silent no-op: leaving a false pass is worse than leaving a gap.
        outcome.blocked_reason = (
            f"project language is {language!r}; Round 47 implements the Python "
            f"bootstrap only. Install this project's dependencies yourself "
            f"(npm ci / equivalent) — the framework will not pretend it did."
        )
        return outcome

    manifest = project_manifest(root)
    if manifest is None and not scaffold_missing:
        return outcome
    if manifest is None:
        # SSOT scaffold fallback: SPEC.md / SAD.md / SRS.md are SSOTs the user
        # already confirmed in P0/P1/P2. Auto-scaffolding a requirements.txt
        # from them is executing the user's confirmed decisions, not framework
        # inference. (Round 47 站5b forbids inference from imports / pip freeze,
        # not transcription of user-declared SSOT content.) If the SSOT is
        # absent or yields no deps, fall through to the BLOCK.
        scaffold = scaffold_project_manifest_from_ssot(root, language)
        if scaffold.manifest_path is not None:
            _record_scaffold(root, scaffold)
            print(
                f"[REPAIR] env-check: scaffolded {scaffold.manifest_path.name} "
                f"from SSOT ({len(scaffold.dependencies)} deps, "
                f"sources: {', '.join(scaffold.source_files) or '(none)'})",
                file=sys.stderr,
            )
            manifest = scaffold.manifest_path
        else:
            outcome.blocked_reason = (
                "no dependency manifest AND no SSOT to scaffold from: none of "
                + ", ".join(PROJECT_MANIFESTS)
                + " exists in "
                + ", ".join(str(r) for r in _manifest_search_roots(root))
                + ", and no SSOT (SPEC.md / SAD.md / SRS.md) yielded any "
                "transcribable dependencies. The framework will not infer a "
                "dependency list from imports or from `pip freeze` — that "
                "would make the framework the author of one of the project's "
                "deliverables. Add the manifest, then re-run."
            )
            return outcome

    outcome.manifest = manifest
    if manifest.name in ("requirements.txt", "requirements.lock"):
        args = ["-r", str(manifest)]
    elif manifest.name == "pyproject.toml":
        args = [str(root)]
    else:  # package.json reached with language == "python"
        outcome.blocked_reason = (
            f"{manifest.name} is the only manifest present but the project's "
            f"language is python — the two disagree; fix state.json or add a "
            f"Python manifest."
        )
        return outcome

    proc = run(
        [_installer_python(root), "-m", "pip", "install", *args],
        capture_output=True,
        text=True,
    )
    if getattr(proc, "returncode", 1) != 0:
        outcome.blocked_reason = (
            f"installing from {manifest.name} failed:\n"
            f"{(getattr(proc, 'stderr', '') or '')[-400:]}"
        )
        return outcome

    # Round 113 站7: the test suite this environment exists to run needs the
    # dev manifest too, and nothing installed one — not the scaffolded one,
    # not one the project wrote itself. It sits beside the runtime manifest.
    dev_manifest = manifest.parent / "requirements-dev.txt"
    if manifest.name in ("requirements.txt", "requirements.lock") and dev_manifest.is_file():
        proc = run(
            [_installer_python(root), "-m", "pip", "install", "-r", str(dev_manifest)],
            capture_output=True,
            text=True,
        )
        if getattr(proc, "returncode", 1) != 0:
            outcome.blocked_reason = (
                f"installing from {dev_manifest.name} failed:\n"
                f"{(getattr(proc, 'stderr', '') or '')[-400:]}"
            )
            return outcome
    outcome.installed = True
    return outcome


def _record(project: Path, requested: "list[str]", outcome: RepairOutcome) -> None:
    """Every repair attempt lands in the degradation ledger.

    Auto-installing removes a loud signal: a host that was failing every run is
    now quietly succeeding. The ledger is what keeps "this machine needs
    repairing every time" answerable instead of invisible — same reason
    Round 46 站2 put skip counts there.
    """
    try:
        from core.degradation_ledger import record_degradation

        record_degradation(
            project,
            "gate:env-repair",
            f"{len(requested)} tool(s) missing, "
            f"{len(requested) - len(outcome.still_missing) - len(outcome.unfixable)} repaired",
            why=("; ".join(outcome.pip_failures)[:300] if outcome.pip_failures else ""),
            data={
                "requested": requested,
                "attempted_steps": outcome.attempted_steps,
                "unfixable": outcome.unfixable,
                "still_missing": outcome.still_missing,
                "installer_python": _installer_python(project),
                "ci": bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")),
            }, owner="infra"
        )
    except Exception as exc:  # pylint: disable=broad-exception-caught
        print(f"[WARN] env-repair: could not write the degradation ledger: {exc}",
              file=sys.stderr)


def _record_scaffold(project: Path, scaffold: "ScaffoldOutcome") -> None:
    """Record SSOT scaffold actions so auto-install stays answerable.

    SSOT scaffold writes a requirements.txt and pip-installs it without human
    approval. That is an even louder signal than repair — the framework is
    transcribing user SSOT content into a project deliverable. The ledger
    entry makes the action visible in the audit trail (who scaffolded, what
    was scaffolded, which SSOTs were parsed, which tokens were filtered out).
    """
    # One row per file written: the row is unfinished_scaffolded_manifest's
    # first witness of authorship, and it names the file (Round 113 站7).
    written = [
        (scaffold.manifest_path, scaffold.dependencies),
        (scaffold.dev_manifest_path, scaffold.dev_dependencies),
    ]
    for manifest_path, deps in written:
        if manifest_path is None:
            continue
        try:
            from core.degradation_ledger import record_degradation

            record_degradation(
                project,
                "gate:env-repair",
                f"SSOT scaffold wrote {manifest_path.name} "
                f"({len(deps)} deps from "
                f"{len(scaffold.source_files)} SSOT file(s))",
                why=("; ".join(scaffold.warnings)[:300] if scaffold.warnings else ""),
                data={
                    "manifest_path": str(manifest_path),
                    "source_files": scaffold.source_files,
                    "dependencies": deps,
                    "warnings": scaffold.warnings[:20],  # cap to keep ledger small
                    "installer_python": _installer_python(project),
                    "ci": bool(os.environ.get("CI") or os.environ.get("GITHUB_ACTIONS")),
                }, owner="harness"
            )
        except Exception as exc:  # pylint: disable=broad-exception-caught
            print(f"[WARN] env-repair: could not write scaffold ledger entry: {exc}",
                  file=sys.stderr)
