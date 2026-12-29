"""Gate evaluation commands (run-gate, finalize-gate, env-check pair, gate4-tag, mutation-test-score).

Extracted verbatim from harness_cli.py (方案六); helpers moved home in
絞殺者續章 S4 — this module no longer imports harness_cli (all
dependencies are direct stdlib/core/harness imports). harness_cli still
re-exports the cmd_* names, so `from harness_cli import cmd_x` works.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:
    from harness.harness_bridge import GateBlockedError

from cli import _shared
from cli._shared import gate_result_paths, gate_verdict_paths
from core import claude_md
from core.atomic_io import atomic_write_json, file_lock, state_lock_path
from core.canonical_form import canonical_form
from core.harness_config import get_timeout, get_value
from core.phase_topology import EXIT_GATE_MAP
from core.quality_gate import env_contract
from core.quality_gate import gate1_evidence
from core.quality_gate.block_reason import derive_block_reasons, write_block_json
from core.quality_gate.quality_report_verify import verify_quality_report
from core.degradation_ledger import record_degradation
from cli.exit_codes import (
    EX_FR_STEP_PHANTOM_ABORT,
    EX_HARNESS_BUG,
    EX_RETIRED_FEATURE_FLAG,
)
from core.quality_gate.da_waiver import WAIVABLE_DIMENSIONS
from core.quality_gate import spec_coverage
from core.quality_gate.cov_utils import resolve_fr_scoped_src_files
from core.quality_gate.cov_utils import shared_owner_test_files
from core.quality_gate.cov_utils import _fr_source_files_from_imports  # noqa: F401  (re-export: tests/cli/test_gate_cmds_cli.py imports it from here)
from core.quality_gate.spec_coverage import _get_test_directories, _git_test_patterns
from core.state_io import StateCorruptError, load_quality_manifest, load_state
from core.utils.script_loader import load_harness_script
from core.utils.timefmt import utc_now_iso
from harness import tool_checks
from core.utils.project_layout import ProjectLayout
from core.quality_gate.mutation_enforcer import (
    MUTATION_SCORE_ARTIFACT,
    MUTATION_SCORE_PROVENANCE_KEY,
    compute_mutation_score,
)


def cmd_run_gate(args: argparse.Namespace) -> int:
    """OTEL span wrapper for run-gate. Business logic in _cmd_run_gate_impl."""
    try:
        from core.observability import init_tracer
        _tracer = init_tracer(Path(getattr(args, "project", ".")).resolve())
    except Exception as exc:
        print(f"[WARN] run-gate: OTEL tracer init failed, proceeding without tracing: {exc}", file=sys.stderr)
        _tracer = None
    if _tracer is None:
        return _cmd_run_gate_impl(args)
    with _tracer.start_as_current_span("run_gate") as _span:
        _span.set_attribute("harness.gate", getattr(args, "gate", 1))
        _span.set_attribute("harness.phase", getattr(args, "phase", 0))
        _fr = getattr(args, "fr_id", None)
        if _fr:
            _span.set_attribute("harness.fr_id", str(_fr))
        _span.set_attribute("harness.delta", bool(getattr(args, "delta", False)))
        _exit = _cmd_run_gate_impl(args)
        _span.set_attribute("harness.exit_code", _exit)
        _span.set_attribute("harness.blocked", _exit != 0)
        return _exit


def cmd_finalize_gate(args: argparse.Namespace) -> int:
    """OTEL span wrapper for finalize-gate. Business logic in _cmd_finalize_gate_impl."""
    try:
        from core.observability import init_tracer
        _tracer = init_tracer(Path(getattr(args, "project", ".")).resolve())
    except Exception as exc:
        print(f"[WARN] finalize-gate: OTEL tracer init failed, proceeding without tracing: {exc}", file=sys.stderr)
        _tracer = None
    if _tracer is None:
        return _cmd_finalize_gate_impl(args)
    with _tracer.start_as_current_span("finalize_gate") as _span:
        _span.set_attribute("harness.gate", args.gate)
        _span.set_attribute("harness.phase", args.phase)
        _fr = getattr(args, "fr_id", None)
        if _fr:
            _span.set_attribute("harness.fr_id", str(_fr))
        try:
            _exit = _cmd_finalize_gate_impl(args)
        except Exception as _exc:
            from opentelemetry.trace import StatusCode  # type: ignore[import-not-found]
            _span.record_exception(_exc)
            _span.set_status(StatusCode.ERROR, str(_exc))
            raise
        _span.set_attribute("harness.exit_code", _exit)
        _span.set_attribute("harness.blocked", _exit != 0)
        # score/quality_complete are set by _impl on the success path via args._span_*
        _score = getattr(args, "_span_score", None)
        if _score is not None:
            _span.set_attribute("harness.score", float(_score))
            _span.set_attribute("harness.quality_complete",
                                bool(getattr(args, "_span_quality_complete", False)))
        return _exit


def _write_blocked_env_check_result(project: str, blocked_reason: "str | None") -> None:
    """Persist a ready=false env_check_result.json when dependency install fails.

    Without this, a successful earlier run leaves the file claiming the env is
    ready while the current install failure returns RC=1, and downstream
    readers (workflow JS anti-fabrication cross-check, operators inspecting
    the file) see a contradictory state: the installer just told us install
    failed, but the file still says ready. The blocked reason belongs in the
    file for the same reason the summary belongs in it on the success path —
    it is the only place that survives the harness subprocess exit. Schema
    mirrors the success-path fields the workflow already reads, so consumers
    do not need a new branch.
    """
    _blocked_result_path = Path(project) / ".sessi-work" / "env_check_result.json"
    _blocked_result_path.parent.mkdir(parents=True, exist_ok=True)
    _blocked: dict[str, object] = {
        "ready": False,
        "blocked_reason": blocked_reason,
        "summary": f"env-check blocked at install: {blocked_reason}",
        "env_vars": {"required": [], "optional_missing": []},
        "cli_tools": {"required": []},
        "infra_services": {"required": [], "docker_compose_services": []},
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
    _blocked_result_path.write_text(
        json.dumps(_blocked, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def cmd_run_env_check(args: argparse.Namespace) -> int:
    """Print project-aware environment evaluation prompt for Claude.

    Reads SAD.md + SRS.md from the target project, constructs an evaluation
    prompt that asks Claude to identify required env vars, CLI tools, and
    infrastructure services by reading the project's own documentation,
    then verify each against the current environment.

    Claude must evaluate inline and write .sessi-work/env_check_result.json.
    """
    from harness.harness_bridge import HarnessBridge

    project = str(Path(args.project).resolve())
    fr_id = getattr(args, "fr_id", None) or None

    bridge = HarnessBridge()
    ctx = bridge.prepare_env_check(
        project_root=project,
        phase=args.phase,
        fr_id=fr_id,
    )

    if not ctx.sad_excerpt and not ctx.srs_excerpt:
        print(
            "[WARN] Neither SAD.md nor SRS.md found in project. "
            "Env check will have no project context to evaluate.",
            file=sys.stderr,
        )

    # Ensure .sessi-work/ exists before writing the sentinel and result.
    Path(ctx.work_dir).mkdir(parents=True, exist_ok=True)

    # ── Round 47 站5b: the project's own runtime dependencies ────────────────
    # Phase 3 onward only. That is where the project first has code whose
    # declared dependencies must be installed; at P1/P2 there is nothing to
    # declare yet, and demanding a manifest then would block every project on
    # its first command. Done BEFORE the evaluation, not inside the verdict,
    # so preparing and judging stay apart.
    # A missing manifest blocks and says so — 老闆's ruling: 阻擋，且不猜測依賴.
    if args.phase >= 3:
        from harness.env_repair import install_project_dependencies
        from harness.toolchains import get_project_language
        _deps = install_project_dependencies(
            Path(project), language=get_project_language(project)
        )
        if _deps.installed:
            print(f"[REPAIR] env-check: installed project dependencies from "
                  f"{_deps.manifest.name if _deps.manifest else '?'}")
        if not _deps.ok:
            _write_blocked_env_check_result(project, _deps.blocked_reason)
            print(
                f"\n[BLOCKED] env-check: {_deps.blocked_reason}\n"
                f"  Fix: add the manifest that declares this project's runtime\n"
                f"  dependencies, then re-run:\n"
                f"    python harness_cli.py run-env-check --phase {args.phase} "
                f"--project {project}\n"
                f"  This is the installer stating its precondition, not a verdict on\n"
                f"  any NFR — a requirement that names these files is enforced by its\n"
                f"  own tests, separately."
            )
            return 1

    # Write sentinel so finalize-env-check can verify run-env-check was called.
    sf = _sentinel_env_path(Path(project))
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(f"{datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8")
    print(f"[SENTINEL] {sf.relative_to(Path(project))} written.")

    # ── Round 20 站1: classification is cached, verification never is ────────
    # The sub-agent is needed to CLASSIFY (does this project run without FOO?),
    # a question the project's docs answer. Whether FOO is exported right now is
    # measured, not judged. When the documents behind a stored classification
    # have not changed, there is nothing left for an LLM to decide — and asking
    # it anyway is what produced Round 24's contradiction: the same var, the
    # same unchanged docs, classified two different ways in two runs.
    _fingerprint = env_contract.compute_source_fingerprint(
        ctx.sad_excerpt, ctx.srs_excerpt, ctx.docker_compose_excerpt
    )
    _contract = env_contract.load_contract(project)
    if not getattr(args, "force_reclassify", False) and env_contract.contract_is_current(
        _contract, _fingerprint
    ):
        assert _contract is not None  # contract_is_current is False for None
        print("[INFO] env_contract.json current (source unchanged) — verifying "
              "deterministically, no sub-agent needed.")
        return _finalize_env_result(project, env_contract.evaluate_contract(_contract, project))

    # Spawn sub-agent to perform the env check inline.
    # Uses bypassPermissions so the agent can run psql, docker, etc.
    # --setting-sources "" blocks user-level CLAUDE.md/hooks (isolation).
    prompt = ctx.evaluation_prompt()
    cli = shutil.which("claude")
    if not cli:
        print("[ERROR] claude CLI not found.", file=sys.stderr)
        return 1

    cmd = [
        cli, "-p", prompt,
        "--output-format", "json",
        "--max-turns", "70",
        "--no-session-persistence",
        "--setting-sources", "",
        "--permission-mode", "bypassPermissions",
        "--disable-slash-commands",
        "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
    ]
    print("[INFO] Spawning env-check sub-agent...")
    from core.agent_spawner import _child_env
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=get_timeout("env_check", project),
            cwd=str(Path(project).resolve()),
            env=_child_env(),
        )
    except subprocess.TimeoutExpired as _te:
        # Observability (same class as the sessions_spawn ERROR fix):
        # TimeoutExpired carries the partial captured output — print its tail
        # so a timeout is never a black box.
        for _label, _stream in (("stdout", _te.output), ("stderr", _te.stderr)):
            if _stream:
                _txt = (_stream.decode("utf-8", "replace")
                        if isinstance(_stream, bytes) else str(_stream))
                print(f"[TIMEOUT-{_label}] ...{_txt[-500:]}", file=sys.stderr)
        # Bug #138 root-cause fix (2026-07-02): "process exited within the
        # timeout" is the wrong success proxy. The check has already succeeded
        # once env_check_result.json is (re)written — the sub-agent's
        # post-artifact wrap-up (finalize-env-check + final response) can
        # legitimately outlive the timeout (observed: artifact at 143s, kill
        # at 300s). Fall through to the artifact verification below when the
        # artifact was written by THIS spawn (mtime >= this run's sentinel);
        # fail only when it wasn't. A leftover artifact from a previous run
        # is older than the sentinel and is NOT accepted.
        _rp = Path(project) / ".sessi-work" / "env_check_result.json"
        try:
            _fresh = _rp.exists() and _rp.stat().st_mtime >= sf.stat().st_mtime
        except OSError:
            _fresh = False
        if not _fresh:
            print(
                f"[ERROR] env-check sub-agent timed out after "
                f"{get_timeout('env_check', project)}s without writing "
                f"env_check_result.json.",
                file=sys.stderr,
            )
            return 1
        print(
            "[WARN] env-check sub-agent timed out during wrap-up, but "
            "env_check_result.json was written by this run — proceeding "
            "with artifact verification.",
            file=sys.stderr,
        )
        proc = None

    if proc is not None and proc.returncode != 0:
        print(f"[ERROR] env-check sub-agent failed (exit {proc.returncode}).", file=sys.stderr)
        if proc.stderr:
            print(proc.stderr[:500], file=sys.stderr)
        return 1

    result_path = Path(project) / ".sessi-work" / "env_check_result.json"
    if not result_path.exists():
        print("[ERROR] env-check sub-agent did not write env_check_result.json.", file=sys.stderr)
        return 1

    _fab = _verify_env_check_claims(Path(project))
    if _fab:
        print("[ERROR] env-check agent fabricated claims:\n  " + "\n  ".join(_fab), file=sys.stderr)
        return 1

    # Round 20 站1: distil the agent's CLASSIFICATION into a versioned contract,
    # then discard its measurements. What it decided (which vars this project
    # needs) is worth keeping and reviewing; what it observed (which were set at
    # that moment) is re-measured below and would be stale immediately.
    try:
        _raw_result = json.loads(result_path.read_text(encoding="utf-8"))
        if not isinstance(_raw_result, dict):
            raise ValueError("env_check_result.json is not a JSON object")
    except (ValueError, OSError) as _rr_exc:
        print(f"[ERROR] env-check result unreadable: {_rr_exc}", file=sys.stderr)
        return 1
    from core.harness_provenance import enforcer_sha
    _new_contract = env_contract.derive_contract_from_result(
        _raw_result, _fingerprint, enforcer_sha()
    )
    _cp = env_contract.write_contract(project, _new_contract)
    print(f"[INFO] env_contract.json written: {_cp}")
    return _finalize_env_result(project, env_contract.evaluate_contract(_new_contract, project))


def _finalize_env_result(project: str, evaluated: dict) -> int:
    """Persist a computed env-check result and return the exit code it implies.

    `ready` here is always a MEASUREMENT (env_contract.evaluate_contract), never
    a sub-agent's assertion — that is the whole point of Round 20 站1. Both paths
    into this function (contract-current fast path, and post-dispatch) go
    through it, so there is exactly one place where readiness becomes an exit
    code.

    Bug #127 (2026-06-27) established that the exit code must reflect readiness
    so workflows can branch on `$?` instead of parsing free-form LLM output;
    that contract is unchanged. The result file keeps its original schema, so
    finalize-env-check and the workflow JS cross-check need no changes.
    """
    # ── Round 47 站5a: two lists, one verdict ────────────────────────────────
    # `evaluated` answers the contract's question: are the env vars and tools
    # THIS PROJECT's documents declare present? It has never been asked whether
    # the tools the FRAMEWORK needs to score a gate are. Measured 2026-08-12,
    # "registry requires, contract never mentions" across five live projects:
    # taskq 16/16, run-all-by-workflow 16/16, taskq-plus 14/16, taskq-renew
    # 12/16, taskq-advance 11/16 (whose contract names pip-licenses, which the
    # framework never runs). All of them reported ready=true.
    #
    # The two lists are NOT merged. cli_tools entries are probed by
    # probe_cli_tools, which resolves PATH binaries and importable packages;
    # registry keys are tool_ids, several of which are neither
    # (ast-assertions, readability-v2, pytest-cov, system-verification each
    # carry their own check_cmd precisely because `which` cannot answer for
    # them). Merging would push ast-assertions into a binary probe that must
    # fail. Each list keeps its own prober; the verdict takes both, here —
    # the one place Round 20 站1 left owning readiness → exit code.
    _tools_ok, _missing_tools = tool_checks.verify_all_gate_tools(str(project))
    if not _tools_ok:
        from harness.env_repair import repair_missing_tools
        _outcome = repair_missing_tools(
            Path(project), tool_checks.all_missing_gate_tool_ids(str(project))
        )
        if _outcome.attempted_steps:
            print(f"[REPAIR] env-check: installed {', '.join(_outcome.attempted_steps)}")
        _tools_ok, _missing_tools = tool_checks.verify_all_gate_tools(str(project))
    if not _tools_ok:
        evaluated = dict(evaluated)
        evaluated["ready"] = False
        evaluated["gate_tools_missing"] = list(_missing_tools)
        evaluated["summary"] = (
            (evaluated.get("summary", "") + " | " if evaluated.get("summary") else "")
            + "framework gate tools absent: " + "; ".join(_missing_tools)
        )

    result_path = Path(project) / ".sessi-work" / "env_check_result.json"
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(
        json.dumps(evaluated, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    if not evaluated.get("ready"):
        print(
            f"[BLOCKED] env-check: {evaluated.get('summary', 'environment not ready')}.\n"
            f"  Verified against {env_contract.CONTRACT_RELPATH} AND the gate configs;\n"
            f"  details in {result_path}.\n"
            f"  Fix: export the missing variable(s) / install the missing tool(s), then\n"
            f"  re-run: python harness_cli.py run-env-check --phase <N> --project {project}\n"
            f"  Repair installs pip packages into the project venv and nothing else;\n"
            f"  install commands for the rest: harness/toolchains/bootstrap.py.\n"
            f"  If an item is listed there in error, correct its classification in\n"
            f"  {env_contract.CONTRACT_RELPATH} (it is a reviewable, version-controlled\n"
            f"  file) or re-run with --force-reclassify."
        )
        return 1
    print(f"[INFO] env-check complete. Result: {result_path}")
    return 0


def cmd_finalize_env_check(args: argparse.Namespace) -> int:
    """Verify env_check_result.json and report environment readiness.

    Reads the result written by Claude after inline evaluation, validates
    the sentinel exists (anti-fabrication), and prints a pass/fail summary.
    Exits 0 when ready, 1 when items are missing.
    """
    from harness.harness_bridge import HarnessBridge

    project = Path(args.project).resolve()
    fr_id = getattr(args, "fr_id", None) or None

    # Sentinel check — prevent fabricated results
    sf = _sentinel_env_path(project)
    if not sf.exists():
        print(
            f"\n[BLOCKED] Sentinel not found: {sf.relative_to(project)}\n"
            f"  Fix: `run-env-check` must be called before finalize-env-check.\n"
            f"  Writing env_check_result.json directly is not permitted."
        )
        return 1

    # Staleness check: env_check_result.json must not predate the sentinel.
    # This catches cases where an old result file is reused after a new
    # run-env-check invocation without re-running the evaluation.
    sentinel_time: datetime | None = None
    try:
        sentinel_time = datetime.fromisoformat(sf.read_text(encoding="utf-8").strip())
    except (ValueError, OSError):
        pass  # non-fatal — sentinel exists, timestamp unreadable

    if sentinel_time is not None:
        result_path = project / ".sessi-work" / "env_check_result.json"
        if result_path.exists():
            try:
                _data = json.loads(result_path.read_text(encoding="utf-8"))
                _checked_at_str = _data.get("checked_at", "")
                if _checked_at_str:
                    _checked_at = datetime.fromisoformat(
                        _checked_at_str.replace("Z", "+00:00")
                    )
                    # Allow 10 s tolerance for the sentinel being written
                    # just before the sub-agent starts.
                    if _checked_at < sentinel_time - timedelta(seconds=10):
                        print(
                            "[WARN] env_check_result.json predates the sentinel — "
                            "result may be from a previous run. "
                            "Re-run: python harness_cli.py run-env-check "
                            f"--phase {args.phase} --project {project}"
                        )
            except (ValueError, OSError, KeyError):
                pass  # malformed JSON handled by finalize_env_check

    bridge = HarnessBridge()
    ctx = bridge.prepare_env_check(
        project_root=str(project),
        phase=args.phase,
        fr_id=fr_id,
    )

    ready, message = bridge.finalize_env_check(ctx)

    print(f"\n{'='*60}")
    print(f"finalize-env-check: Phase {args.phase} | project: {project.name}")
    print(f"{'='*60}")
    print(f"\n{message}")

    if ready:
        print(f"\n[READY] Environment is ready for Phase {args.phase} development.")
        return 0
    else:
        print("\n[BLOCKED] Fix the missing items above, then re-run run-env-check.")
        return 1


def _free_release_tag(project: Path, base: str) -> str:
    """*base*, or `<base>-rN` when *base* names a commit an earlier Gate 4 passed at.

    Round 132 站6. Gate 4 can pass twice on one day at one score, on different
    code. The existing tag stays the record of the first pass; the second gets
    its own name. A tag at or after the latest PASS commit is already right.
    """
    from core.quality_gate.gate1_evidence import moved_since_gate_pass

    gate_sha, _ = moved_since_gate_pass(project, 4)
    name, n = base, 1
    while gate_sha:
        found = subprocess.run(  # nosec B603 B607
            ["git", "-C", str(project), "rev-parse", "-q", "--verify", f"refs/tags/{name}^{{commit}}"],
            capture_output=True, text=True)
        if found.returncode != 0 or subprocess.run(  # nosec B603 B607
                ["git", "-C", str(project), "merge-base", "--is-ancestor", gate_sha,
                 found.stdout.strip()], capture_output=True).returncode == 0:
            break
        n += 1
        name = f"{base}-r{n}"
    return name


def cmd_gate4_tag(args: argparse.Namespace) -> int:
    """Create annotated git tag for Gate 4 pass using composite score from gate4_result.json.

    Reads the FINALIZED gate4 verdict (`gate_verdict_paths`, never the
    .sessi-work/ draft), extracts composite_score, and creates:
      harness-v4-YYYYMMDD-score<SCORE>

    Usage:
      python harness_cli.py gate4-tag --project .
    """
    project = Path(args.project).resolve()

    # Locate gate4_result.json
    candidates = gate_verdict_paths(project, 4)
    g4_path = next((p for p in candidates if p.exists()), None)
    if g4_path is None:
        print("[ERROR] gate4_result.json not found. Run finalize-gate --gate 4 first.")
        return 1

    try:
        g4 = json.loads(g4_path.read_text(encoding="utf-8"))
        score = g4.get("composite_score", g4.get("total_score"))
    except Exception as exc:
        print(f"[ERROR] Failed to parse gate4_result.json: {exc}")
        return 1

    # A release tag states "Gate 4 passed at this score". Without a finalized
    # PASS and a number there is nothing to state, and a pushed tag cannot be
    # taken back quietly: three projects carry `...-scoreXX` on origin.
    if g4.get("quality_complete") is not True:
        print(f"[BLOCKED] gate4-tag: {g4_path} is not a finalized PASS "
              f"(quality_complete={g4.get('quality_complete')!r}). "
              f"Fix: run finalize-gate --gate 4, then re-run.")
        return 1
    try:
        score_str = str(int(round(float(score))))
    except (TypeError, ValueError, OverflowError):
        print(f"[BLOCKED] gate4-tag: {g4_path} has no usable composite_score "
              f"({score!r}). Fix: run finalize-gate --gate 4, then re-run.")
        return 1

    from datetime import date as _date
    today = _date.today().strftime("%Y%m%d")
    tag_name = _free_release_tag(project, f"harness-v4-{today}-score{score_str}")
    tag_msg = f"Gate 4 PASS (score {score_str})"

    # Round 95: idempotent on the tag NAME. `git tag -a` exits 128 on an
    # existing tag, and this command turned that into `return 1`, which is
    # what made P6's Tag & Advance prompt carry a skip clause — "2. GIT-TAG
    # (skip if step 0 found an existing tag)" — that also skipped the
    # `git push origin --tags` inside the same step. advance-phase pushes
    # `origin HEAD` with no `--tags`, so the release tag stayed local; and
    # Round 93's "you MUST still execute steps 1-3" then contradicted the
    # skip clause, leaving an agent to pick which instruction to disobey.
    #
    # Making the command safe to repeat removes the reason the prompt needed
    # either, and puts the protection where a human or CI caller also gets it
    # rather than in one prompt's step numbering.
    #
    # `rev-parse --verify`, not `git tag -l <name>`: the latter takes a glob
    # pattern and answers by printing, so it needs stdout parsing and would
    # misread a name containing pattern characters.
    _existing = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(project), "rev-parse", "-q", "--verify",
         f"refs/tags/{tag_name}"],
        capture_output=True, text=True,
    )
    if _existing.returncode == 0:
        # Deliberately NOT `git tag -f`: this tag records "Gate 4 passed at
        # this score on this date", and moving it would rewrite that record
        # to point somewhere else. If the name is taken, the release it names
        # is already tagged.
        print(f"[OK] Tag already exists: {tag_name} — not re-created.")
        print("  To push: git push origin --tags")
        return 0

    result = subprocess.run(  # nosec B603 B607
        ["git", "-C", str(project), "tag", "-a", tag_name, "-m", tag_msg],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print(f"[ERROR] git tag failed:\n{result.stderr.strip()}")
        return 1

    print(f"[OK] Created tag: {tag_name} ({tag_msg})")
    print("  To push: git push origin --tags")
    return 0


def cmd_mutation_test_score(args: argparse.Namespace) -> int:
    """Compute mutation_testing score by running mutmut in a temp workdir.

    Bug #105: this is the publish-side counterpart to the in-process
    `run_mutation_precheck`. finalize-gate's mutation_testing dimension is
    evaluated by an LLM sub-agent that previously ran `mutmut run` directly
    from the project root, where Bug #91's runner rewrite (workdir-only) did
    not apply. On macOS Homebrew Python 3.11+ this crashes with
    FileNotFoundError 'python', leaving the .mutmut-cache empty and the
    score at 0.

    This command wraps :func:`compute_mutation_score`, which runs mutmut
    in a workdir (with the Bug #41 setup.cfg rewrite + Bug #91 runner fix
    applied) and PROMOTES the workdir cache to project root on success.
    The LLM agent should call this command instead of running
    `mutmut run` itself.

    Exit codes:
      0 — mutmut ran and produced a score (printed as JSON)
      1 — mutmut missing / crashed / no parseable output
    """
    project = Path(args.project).resolve()
    if not project.exists():
        print(f"[ERROR] project root not found: {project}", file=sys.stderr)
        return 1
    success, score, msg = compute_mutation_score(project)
    # Machine-readable single-line JSON, easy for the LLM agent to parse.
    import json as _json
    print(_json.dumps({
        "success": success,
        "score": score,
        "message": msg,
        "cache_path": str(project / ".mutmut-cache"),
    }, ensure_ascii=False))
    return 0 if success else 1




# --- helpers moved verbatim from harness_cli.py (絞殺者續章 S4b) ---

def _sentinel_env_path(project: Path) -> Path:
    """Return the sentinel file path for env-check."""
    d = project / ".sessi-work" / "sentinels"
    return d / "env_check.flag"


def _verify_env_check_claims(project: Path) -> "list[str]":
    """A2: independently re-verify the cli_tools / env_vars the env-check agent
    claimed present. Returns fabrication findings (empty = all claims hold up).

    Only claims of `present: true` are checked here — this is the FABRICATION
    check ("the agent said present, is it?"), and it is deliberately
    one-directional: it exists to catch invented claims, not to adjudicate
    classification. What the agent reports as absent/optional is judged by
    core.quality_gate.env_verify + the project's env_contract.json instead
    (Round 20 站1). infra_services (DB/docker) stay agent-reported — the
    framework cannot reliably probe them here.

    The probing itself moved to core/quality_gate/env_verify.py so that the
    same deterministic checks can compute `ready` without any agent claim to
    check against. This function's behaviour is unchanged; the 19 tests in
    tests/cli/test_gate_cmds_cli.py::TestVerifyEnvCheckClaims are the parity net.
    """
    from core.quality_gate.env_verify import probe_cli_tools, probe_env_var
    result_path = project / ".sessi-work" / "env_check_result.json"
    if not result_path.exists():
        return []
    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return []
    findings: list[str] = []

    claimed_tools = [
        str(t["name"])
        for t in data.get("cli_tools", {}).get("required", [])
        if isinstance(t, dict) and t.get("present") and t.get("name")
    ]
    for raw_name, found in probe_cli_tools(claimed_tools, project).items():
        if not found:
            findings.append(
                f"cli_tool '{raw_name}': claimed present, but not found on PATH, "
                f"in $VIRTUAL_ENV/bin/, or via Python import"
            )

    for v in data.get("env_vars", {}).get("required", []):
        if isinstance(v, dict) and v.get("present") and v.get("name"):
            name = str(v["name"])
            if not probe_env_var(name):
                findings.append(f"env_var '{name}': claimed present, but not set")
    return findings


# --- gate evaluation engine (moved verbatim from harness_cli.py, S4h) ---

# Tier 3 dimensions that require Devil's Advocate (A3) and high-score confirmation (A4)
_TIER3_DIMS: frozenset[str] = frozenset({
    "architecture", "readability", "error_handling", "documentation", "performance",
})
# Per-dim score file directory (relative to project root) — legacy fallback only


def _check_fr_test_file_exists(project: Path, fr_id: str) -> tuple[bool, str]:
    """Gate 1: verify a test file exists for the given FR (TDD RED phase).

    Accepts test_fr07.py or test_fr7.py naming. Skips non-standard FR-IDs.
    Called during cmd_finalize_gate Gate 1 path.
    """
    m = re.match(r"FR-(\d+)", fr_id, re.IGNORECASE)
    if not m:
        return True, ""
    num = m.group(1).zfill(2)
    test_dirs = _get_test_directories(project)
    if not test_dirs:
        test_dirs = [project / "tests"]  # default fallback
        
    patterns = [f"test_fr{num}.py", f"test_fr{str(int(num))}.py"]
    for test_dir in test_dirs:
        for pat in patterns:
            if (test_dir / pat).exists():
                return True, ""
    return False, (
        f"[BLOCKED] FR test file missing: tests/test_fr{num}.py\n"
        "  TDD requires a test file BEFORE implementation is merged.\n"
        "  Create tests/test_fr{num}.py with at minimum one failing test."
    )

def _check_red_phase_ordering(project: Path, fr_id: str) -> tuple[bool, str]:
    """D1 extension: test first commit must be an ancestor of source first commit.

    Uses git ancestry (merge-base --is-ancestor) rather than author timestamps:
    immune to clock skew, sub-second jitter, and glob mis-matches that pick up
    wrong files in nested test directories (e.g. 03-development/tests/).

    Source exclude uses :(glob,exclude) magic pathspec to recursively skip ALL
    test directories and test files, regardless of nesting depth — fixing the
    issue where :(exclude)tests/ only excluded the repo-root tests/ directory.

    Supports configurable source_patterns in project.json for non-standard layouts.
    TDD_JITTER_TOLERANCE is no longer needed and is ignored.
    """
    m = re.match(r"FR-(\d+)", fr_id, re.IGNORECASE)
    if not m:
        return True, ""
    num = m.group(1).zfill(2)
    num_raw = str(int(num))
    test_patterns = _git_test_patterns(project, num, num_raw)

    def _first_sha(patterns: list[str],
                   exclude_globs: list[str] | None = None) -> str | None:
        """Return the SHA of the earliest 'A'dd commit matching any pattern.

        Uses --format='%at %H' to get timestamp + SHA, then returns the SHA
        of the earliest match (handles files added, deleted, re-added).
        exclude_globs uses :(glob,exclude) pathspec — recursively excludes any
        path matching the pattern at any directory depth.
        """
        cmd = ["git", "-C", str(project), "log", "--diff-filter=A",
               "--format=%at %H", "--"]
        cmd.extend(patterns)
        if exclude_globs:
            for exc in exclude_globs:
                cmd.append(f":(glob,exclude){exc}")
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
        except subprocess.TimeoutExpired:
            return None
        best: tuple[float, str] | None = None
        for line in r.stdout.splitlines():
            parts = line.strip().split(" ", 1)
            if len(parts) == 2:
                try:
                    ts, sha = float(parts[0]), parts[1].strip()
                    if best is None or ts < best[0]:
                        best = (ts, sha)
                except ValueError:
                    continue
        return best[1] if best else None

    test_sha = _first_sha(test_patterns)
    if test_sha is None:
        return False, (
            f"[BLOCKED] D1-RED: tests/test_fr{num}.py has no git history.\n"
            "  Commit the failing test BEFORE implementing the source."
        )

    # Source glob patterns — :(glob,exclude) recursively excludes ALL test
    # directories at any depth (fixes the 03-development/tests/ mis-match).
    src_patterns = [
        f":(glob)**/fr{num_raw}*",
        f":(glob)**/*fr_{num_raw}*",
        f":(glob)**/*fr{num}*",
    ]
    _src_exclude = ["**/tests/**", "**/test_*.py"]

    config_path = project / "project.json"
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text())
            overrides = config.get("source_patterns", {})
            fr_overrides = overrides.get(f"FR-{num_raw}", overrides.get(f"FR-{num}", []))
            if fr_overrides:
                src_patterns = fr_overrides if isinstance(fr_overrides, list) else [fr_overrides]
        except (json.JSONDecodeError, OSError):
            pass

    src_sha = _first_sha(src_patterns, exclude_globs=_src_exclude)
    if src_sha is None:
        return True, ""   # no source committed yet — TDD-RED phase is valid

    # Ancestry check: test_sha must be an ancestor of src_sha.
    # exit 0 → test came before source → OK (RED before GREEN).
    # exit 1 → source is not descended from test → source committed first → BLOCKED.
    try:
        anc = subprocess.run(
            ["git", "-C", str(project), "merge-base", "--is-ancestor",
             test_sha, src_sha],
            capture_output=True, timeout=10,
        )
        if anc.returncode != 0:
            return False, (
                f"[BLOCKED] D1-RED: Source was committed before test for {fr_id}.\n"
                f"  test commit : {test_sha[:12]}\n"
                f"  source commit: {src_sha[:12]}\n"
                "  TDD requires RED (failing test commit) → GREEN (source commit).\n"
                "  The test file's first commit must be an ancestor of the source "
                "file's first commit on the current branch."
            )
    except subprocess.TimeoutExpired:
        return True, ""   # ancestry check timed out → fail-open (non-fatal)
    return True, ""

def _non_code_coverage_instruction(cov_threshold: "int | None") -> str:
    """What to tell the agent to do with a non-code FR's `test_coverage`.

    Round 109 站6. This sentence used to read "Score this dimension as
    {cov_threshold} (= threshold)" unconditionally, and `cov_threshold` came
    from `min_coverage_floor`, which answered the framework's own 80.0 for a
    project that had declared nothing. So the framework handed the agent a
    number it had invented, in prose, to be written back as a measured score
    — the sharpest form of the defect that station is about.

    With no declared floor there is no number to give. An unscored dimension
    is a state this framework already handles (`_stage_absent_dimensions`
    blocks on it, Round 60), which is why the instruction routes there rather
    than inventing a threshold or silently dropping the dimension.
    """
    if cov_threshold is None:
        return ("Leave this dimension UNSCORED and say why: this project "
                "declares no `quality_targets.min_coverage`, so there is no "
                "threshold to score a non-code FR against.\n")
    return (f"Score this dimension as {cov_threshold} (= threshold). "
            f"Infrastructure/config FRs are exempt from coverage measurement.\n")


def _print_fr_scoped_overrides_py(
    project: str,
    fr_id: str,
    test_file: str,
    src_dir: str,
    manifest_data: dict,
    *,
    non_code_frs: set[str],
    cov_threshold: "int | None",
) -> None:
    """Print Gate-1 FR-scoped tool commands for a Python project."""
    # Resolution logic (fr_module_traceability → owned path, package-dir glob
    # fallback, AST-import detection, manual fr_scope_overrides) lives in
    # core.quality_gate.cov_utils so cli/fr_cmds.py's COVERAGE-FIX prompt can
    # reuse the SAME per-FR scope instead of measuring the whole src tree.
    src_files = resolve_fr_scoped_src_files(project, fr_id, test_file, src_dir, manifest_data)

    if not src_files and fr_id in non_code_frs:
        print(
            f"\n[FR-SCOPED TOOL OVERRIDES — {fr_id}]\n"
            f"Gate 1 scope is single_fr. Replace the project-wide defaults in\n"
            f"evaluate_dimension.md with these FR-scoped commands:\n\n"
            f"test_coverage — {fr_id} is declared as a non-code FR "
            f"(no scoreable source to measure):\n"
            f"  echo 'NON_CODE_FR: coverage not applicable'\n"
            f"  {_non_code_coverage_instruction(cov_threshold)}"
            f"  Set tool_evidence = 'non-code FR: {fr_id} declared in fr_non_code'\n\n"
            f"linting — lint only the FR source directory:\n"
            f"  python3 -m ruff check {src_dir}/ --extend-ignore RUF001,RUF002,RUF003 2>&1 | head -200\n\n"
            f"type_safety — type-check only the FR source directory:\n"
            f"  python3 -m pyright {src_dir}/ --outputjson 2>&1 | head -200\n"
        )
        return

    if src_files:
        include_flag = ",".join(src_files)
        # A declared source file can be owned by more than one FR (e.g. a
        # shared CLI dispatch file) — see shared_owner_test_files()'s
        # docstring. Run every co-owning FR's test file alongside this FR's
        # own one so the shared file's coverage isn't measured against a
        # test suite that only exercises a slice of it.
        sibling_tests = [
            t for t in shared_owner_test_files(fr_id, manifest_data, str(Path(test_file).parent))
            if (Path(project) / t).exists()
        ]
        test_targets = " ".join([test_file] + sibling_tests)
        # Round 95. Round 94 collapsed a 3-variant chain to one command and
        # took two things with it that the chain's bug had nothing to do with.
        #
        # The bug is real but narrow: `coverage run -m pytest --cov=X`
        # double-instruments and collects nothing. The variant removed HERE
        # never passed `--cov=` to pytest — measured, `coverage run -m pytest
        # T && coverage json --include=...` reports the FR's own number with
        # no warning — so the runner swap is right and the two losses are not:
        #
        #   SCOPE  a whole-tree `--cov-report=term-missing` is not this FR's
        #          number. Gate 1 is single_fr and the harness re-scores from
        #          .coverage itself (harness_bridge `s4_rescopes_to_fr`), so
        #          the RECORDED score survives — but `s4_score_verdict`'s
        #          `fabrication` is `harness < threshold <= agent`, and an
        #          agent reading a whole-tree TOTAL of 85 while its own two
        #          modules sit at 70 gets blocked for fabricating a number
        #          this file printed the command for.
        #   SCHEMA score.py R9 re-derives the percentage from `tool_outputs`
        #          and only recognises coverage/istanbul JSON. Term output
        #          returns None and R9 skips in silence.
        #
        # So: pytest-cov runs the suite (single instrumentation), then
        # `coverage json --include` reads the same .coverage back at this FR's
        # scope into a file — pytest writes its own summary to stdout, so a
        # report chained onto stdout is not parseable evidence. `.sessi-work/`
        # is gitignored by the framework's own _GITIGNORE_ENTRIES (Round 53).
        _fr_report = f".sessi-work/coverage_{fr_id}.json"
        cov_cmd = (
            f"  python3 -m pytest {test_targets} "
            f"--cov={src_dir} --cov-report= \\\n"
            f"    && python3 -m coverage json --include=\"{include_flag}\" "
            f"-o {_fr_report}"
        )
        cov_note = (
            f"  (FR source files detected: {', '.join(src_files)})\n"
            f"  (record tool_outputs = {_fr_report} — score.py R9 re-derives "
            f"the % from it)"
        )
        if sibling_tests:
            cov_note += (
                f"\n  (shared source file(s) also owned by other FRs — "
                f"running their test files too: {', '.join(sibling_tests)})"
            )
    else:
        # Fallback: test file absent or no imports matched — use full src dir.
        # Round 94's runner swap is kept here unchanged: with no FR scope to
        # filter to, the whole-tree number IS the answer this branch has, so
        # neither of the two losses above applies to it.
        cov_cmd = (
            f"  python3 -m pytest {test_file} "
            f"--cov={src_dir} --cov-report=term-missing"
        )
        cov_note = f"  (fallback: {src_dir} — test file not found or no imports detected)"

    # Round 95: the heading says what the command below it does. It read
    # "measure only <FR>'s source files" over both branches, which is false
    # over the fallback — and was false over BOTH of them for the length of
    # Round 94, while the six tests that check this function still passed
    # because `cache.py` had moved from the command into the note beside it.
    cov_heading = (
        f"test_coverage — measure only {fr_id}'s source files:"
        if src_files else
        f"test_coverage — no FR scope resolved; measuring all of {src_dir}:"
    )
    print(
        f"\n[FR-SCOPED TOOL OVERRIDES — {fr_id}]\n"
        f"Gate 1 scope is single_fr. Replace the project-wide defaults in\n"
        f"evaluate_dimension.md with these FR-scoped commands:\n\n"
        f"{cov_heading}\n"
        f"{cov_cmd}\n"
        f"{cov_note}\n\n"
        f"linting — lint only the FR source directory:\n"
        f"  python3 -m ruff check {src_dir}/ --extend-ignore RUF001,RUF002,RUF003 2>&1 | head -200\n\n"
        f"type_safety — type-check only the FR source directory:\n"
        f"  python3 -m pyright {src_dir}/ --outputjson 2>&1 | head -200\n"
    )

def _print_fr_scoped_overrides_js(
    project: str,
    fr_id: str,
    num_str: str,
    test_dir_str: str,
    *,
    non_code: bool,
    cov_threshold: "int | None",
) -> None:
    """Print Gate-1 FR-scoped tool commands for a JS/TS project.

    Per-FR scoping uses the test-TITLE filter (-t "test_frNN") instead of a
    source-file include list: the harness naming convention guarantees every
    FR test title starts with test_frNN, and both vitest and jest support
    title filtering natively.
    """
    from harness.toolchains import get_project_language, get_project_test_runner
    language = get_project_language(project)
    runner = get_project_test_runner(project) or "vitest"

    if non_code:
        print(
            f"\n[FR-SCOPED TOOL OVERRIDES — {fr_id}]\n"
            f"Gate 1 scope is single_fr. Replace the project-wide defaults in\n"
            f"evaluate_dimension.md with these FR-scoped commands:\n\n"
            f"test_coverage — {fr_id} is declared as a non-code FR "
            f"(no scoreable source to measure):\n"
            f"  echo 'NON_CODE_FR: coverage not applicable'\n"
            f"  {_non_code_coverage_instruction(cov_threshold)}"
            f"  Set tool_evidence = 'non-code FR: {fr_id} declared in fr_non_code'\n\n"
            f"linting — lint the project (eslint scope comes from eslint.config.mjs):\n"
            f"  npx --no-install eslint . -f json 2>&1 | head -200\n\n"
            f"type_safety — type-check the project:\n"
            f"  npx --no-install tsc --noEmit --pretty false 2>&1; echo \"tsc exit=$?\"\n"
        )
        return

    if runner == "jest":
        cov_cmd = (
            f"  npx --no-install jest -t \"test_fr{num_str}\" --coverage --ci \\\n"
            f"    --coverageReporters=json-summary --coverageReporters=text"
        )
    else:
        cov_cmd = (
            f"  npx --no-install vitest run {test_dir_str} -t \"test_fr{num_str}\" "
            f"--coverage \\\n"
            f"    --coverage.reporter=json-summary --coverage.reporter=text"
        )
    tsc_cmd = (
        "npx --no-install tsc -p tsconfig.checkjs.json --noEmit --pretty false"
        if language == "javascript"
        else "npx --no-install tsc --noEmit --pretty false"
    )
    print(
        f"\n[FR-SCOPED TOOL OVERRIDES — {fr_id}]\n"
        f"Gate 1 scope is single_fr. Replace the project-wide defaults in\n"
        f"evaluate_dimension.md with these FR-scoped commands:\n\n"
        f"test_coverage — run only {fr_id}'s tests (title filter), then read\n"
        f"coverage/coverage-summary.json total.lines.pct:\n"
        f"{cov_cmd}\n"
        f"  (convention: every {fr_id} test title starts with test_fr{num_str})\n\n"
        f"linting — eslint scope comes from eslint.config.mjs:\n"
        f"  npx --no-install eslint . -f json 2>&1 | head -200\n\n"
        f"type_safety — type-check the project (tsconfig owns the include set):\n"
        f"  {tsc_cmd} 2>&1; echo \"tsc exit=$?\"\n"
    )

def _normalize_sab_module_to_dotted(mod: object) -> Optional[str]:
    """Normalise a SAB ``modules`` entry into a dotted module name.

    Delegates to `core.quality_gate.sab_amender.normalize_sab_module_to_dotted`
    — the single source of truth for this normalization — so this alignment
    check and `amend_sab` can never silently disagree about which modules
    are "registered".
    """
    from core.quality_gate.sab_amender import normalize_sab_module_to_dotted
    return normalize_sab_module_to_dotted(mod)

def _filter_phantoms_for_fr(project: str, fr_id: str, phantoms: set[str]) -> set[str]:
    """Narrow a global phantom-module set to what `fr_id`'s Gate 1 should block on.

    Gate 1 runs once per FR, in sequence (P3/P5/P7/P8 per harness/CLAUDE.md's
    Gate Status Reference). A phantom module is only this FR's problem when
    it's owned by `fr_id` itself, or owned by an FR that has ALREADY passed
    Gate 1 (real regression — that FR claimed done but the module is now
    missing). A module owned by an FR not yet gated simply hasn't been built
    yet by sequencing, not by drift.

    A module with NO owner in `fr_module_traceability` (shared/entry-layer
    scaffolding like config/models/__main__) is not skipped here even though
    it isn't blocked — it's simply not blockable at this per-FR gate, because
    no single FR's TDD loop is responsible for building it, so blocking here
    only punishes whichever FR happens to be gated first (2026-07-08 false-
    block: taskq.config/models/breaker/store/__main__ have no FR owner and
    would BLOCK any early FR forever). The real, unconditional enforcement
    point for a permanently-missing SAB module is `preflight_sab_check`
    (core/phase_hooks.py:341), which checks every SAB-layer module against
    disk regardless of FR ownership, gated at P4 entry (`self.phase >= 4`) —
    that already closes the original 6436ab6 orphan case; this per-FR gate
    doesn't need to duplicate it.

    Ownership lookup reuses `fr_module_traceability` — the same manifest
    field `_print_fr_scoped_overrides_py`/`_js` already use for per-FR
    scoping — and `_normalize_sab_module_to_dotted` so ownership keys and
    the phantom set being filtered agree on format. Manifest missing OR
    unreadable → stay conservative and return `phantoms` unfiltered
    (original behavior) — a manifest that legitimately parses to {} is NOT
    the same case and falls through to real (empty) ownership data below.
    """
    if not ProjectLayout(project).quality_manifest_path.exists():
        return phantoms
    try:
        manifest = load_quality_manifest(project)
    except StateCorruptError:
        return phantoms

    gate1_results = manifest.get("gate_results", {}).get("gate1", {})
    passed_frs = {
        fr for fr, result in gate1_results.items()
        if isinstance(result, dict) and result.get("quality_complete") is True
    }

    owner_of: dict[str, str] = {}
    for owner_fr, entries in manifest.get("fr_module_traceability", {}).items():
        mods = [entries] if isinstance(entries, str) else (entries if isinstance(entries, list) else [])
        for m in mods:
            dotted = _normalize_sab_module_to_dotted(m)
            if dotted is not None:
                owner_of.setdefault(dotted, owner_fr)

    return {
        mod for mod in phantoms
        if owner_of.get(mod) == fr_id or owner_of.get(mod) in passed_frs
    }

def _check_sab_module_alignment(
    project: str,
    gate: int,
    fr_id: Optional[str] = None,
    *,
    auto_amend: bool = False,
) -> Optional[int]:
    """Gate 1 Architecture Amendment Protocol: block on bidirectional SAB drift.

    Returns 1 when gate==1 and either:
      (a) unregistered: at least one .py file in src/ is absent from SAB.json, OR
      (b) phantom: SAB.json declares modules the codebase has not implemented.
    Returns None when the check is skipped (gate != 1, SAB.json missing, no src dir),
    when SAB and codebase are symmetrically aligned, or — if `auto_amend=True` —
    when an unregistered drift was auto-amended (audit log via `[amend-sab]
    auto-registered:` line; the change is on disk so the operator can still
    review via `git diff .methodology/SAB.json` and `git commit`).

    Phantom drift is NEVER auto-amended: a module registered in SAB but absent
    from `src/` is a real deletion gap that should surface, not silently vanish.
    Only the `(a) unregistered` direction is auto-healable.

    SAB ``modules`` entries may be expressed in either dotted
    (``taskq.cli``) or path (``03-development/src/taskq/cli.py``) form;
    both are normalised to dotted names before comparison so the check
    agrees with `drift_detector.sab_module_to_path_variants`.

    Unregistered detection (the (a) branch, Round 6 station 2) delegates
    the on-disk scan to `core.quality_gate.sab_amender.discover_modules_at`
    instead of a locally re-implemented rglob loop — the two versions had
    silently diverged (this one never skipped ``__pycache__``), which is
    exactly the class of drift `phantom_modules` below was already
    centralised to prevent for the (b) branch.

    Phantom detection (the (b) branch) closes the silent gap that previously
    let P2 architecture planning register `taskq.config` / `taskq.models`
    layers survive into P4 uncaught. The implementation delegates to
    `core.quality_gate.sab_amender.phantom_modules` so this check, the
    standalone `amend-sab` CLI, and `preflight_sab_check` (P4+) all agree
    on what "phantom" means — three callers, one definition.

    Bug class: P2-SAB-drift — first surfaced 2026-07-06 during phase4-testing
    E2E, where preflight_sab_check BLOCKED with "Layer config: 1 modules
    missing from codebase" because nothing had enforced (b) at any earlier
    gate. Pushing the symmetric check down to Gate 1 forces amendment at
    the earliest point where recovery is still cheap (P2 amendment protocol
    or P3 implementation).

    Per-FR scoping (2026-07-08 fix): the (b) phantom check above is
    project-wide by construction, but Gate 1 is documented/designed as
    per-FR (see harness/CLAUDE.md Gate Status Reference, and
    `_print_fr_scoped_overrides_py`/`_js` using the same
    `fr_module_traceability` mapping). Phase 3 gates FRs sequentially, so
    gating an early FR (e.g. FR-01) was tripping on later FRs' modules that
    legitimately don't exist yet — see `_filter_phantoms_for_fr`. Passing
    `fr_id` narrows the phantom set to that FR's own scope before deciding
    whether to block; `fr_id=None` preserves the original unscoped check.

    `auto_amend` (2026-07-21 add): opt-in escape hatch for CI / batch flows.
    When True and `unregistered` is non-empty, `core.quality_gate.sab_amender
    .amend_sab` is invoked (idempotent — `cmd_amend_sab`'s own SSOT) to
    register the new modules in the LAST layer, the audit line is emitted,
    and the function falls through to the phantom branch (return None). The
    operator must still `git add .methodology/SAB.json && git commit` to
    persist the change — `amend_sab` deliberately does not commit.
    """
    if gate != 1:
        return None
    sab_path = Path(project) / ".methodology" / "SAB.json"
    src_dir = ProjectLayout(project).active_src_dir
    if not (sab_path.exists() and src_dir.exists()):
        return None
    try:
        sab_data = json.loads(sab_path.read_text(encoding="utf-8"))
        sab_modules: set[str] = set()
        for layer in sab_data.get("layers", []):
            for mod in layer.get("modules", []):
                dotted = _normalize_sab_module_to_dotted(mod)
                if dotted is not None:
                    sab_modules.add(dotted)

        from core.quality_gate.sab_amender import (
            container_packages, discover_modules_at,
        )
        actual_modules: set[str] = set(discover_modules_at(src_dir))
        # Round 101: the tree's own root package is the container of all the
        # layers, not a member of one. `missing_modules` reads the same
        # function; this block computes the difference itself, so it has to
        # read it too or Gate 1 demands a layer for `taskq_api` on every
        # project while `amend_sab` refuses to invent one.
        _containers = container_packages(actual_modules)

        unregistered = actual_modules - sab_modules - _containers
        if unregistered:
            if auto_amend:
                from core.quality_gate.sab_amender import amend_sab
                # amend_sab/normalize_sab_module_to_dotted treat src_dir as a
                # RELATIVE prefix string (e.g. "03-development/src") used to
                # strip path-form SAB entries — src_dir here is the ABSOLUTE
                # Path from ProjectLayout, so it must be relativized first.
                # Passing it absolute silently breaks path-form prefix
                # stripping and duplicates already-registered path-form
                # modules under their dotted name.
                _src_dir_rel = str(src_dir.relative_to(Path(project).resolve()))
                added = amend_sab(Path(project), src_dir=_src_dir_rel, dry_run=False)
                if added:
                    print(f"[amend-sab] auto-registered: {sorted(added)}")
                    print("[amend-sab] review via `git diff .methodology/SAB.json` "
                          "and `git commit` to persist (auto-amend does NOT commit).")
                # Fall through — re-scan SAB so the phantom branch sees the updated state.
                sab_data = json.loads(sab_path.read_text(encoding="utf-8"))
                sab_modules = {
                    dotted
                    for layer in sab_data.get("layers", [])
                    for mod in layer.get("modules", [])
                    for dotted in [_normalize_sab_module_to_dotted(mod)]
                    if dotted is not None
                }
                unregistered = actual_modules - sab_modules - _containers
                if not unregistered:
                    # Auto-amend fully closed the gap — continue to phantom check.
                    pass
                else:
                    # amend_sab did not close the gap: from Round 101 that is
                    # the ONLY way to get here, and it means those modules name
                    # no layer this SAB declares. Re-running amend-sab produces
                    # the same refusal — it never reads SAD.md — so the remedy
                    # names the document that decides layers.
                    from core.quality_gate.sab_amender import UNPLACEABLE_REMEDY
                    print(
                        f"\n[BLOCKED] run-gate: Architecture Amendment Protocol violation.\n"
                        f"Unregistered modules detected after auto-amend: {unregistered}\n"
                        f"Fix: their names state no layer this SAB declares, so this "
                        f"framework did not choose one for them — "
                        f"{UNPLACEABLE_REMEDY}"
                    )
                    return 1
            else:
                print(
                    f"\n[BLOCKED] run-gate: Architecture Amendment Protocol violation.\n"
                    f"Unregistered modules detected: {unregistered}\n"
                    f"Fix: you must create an Amendment PR to update SAB.json and SAD.md "
                    f"before Gate 1 evaluation can proceed."
                )
                return 1

        # Phantom check: SAB declares modules the codebase lacks. Use the
        # shared helper so the message + handling stay in sync with
        # `preflight_sab_check` (P4+) and the standalone `amend-sab` CLI.
        from core.quality_gate.sab_amender import phantom_modules as _phantom
        phantoms = set(_phantom(sab_data, actual_modules))
        if phantoms and fr_id:
            phantoms = _filter_phantoms_for_fr(project, fr_id, phantoms)
        if phantoms:
            print(
                f"\n[BLOCKED] run-gate: Architecture Amendment Protocol violation.\n"
                f"Phantom modules declared in SAB.json but not implemented in codebase: {sorted(phantoms)}\n"
                f"Fix: you must either:\n"
                f"  (a) implement them in 03-development/src/<module>.py, OR\n"
                f"  (b) amend SAB.json to remove them from the layer's modules list\n"
                f"      (and sync the SAD.md sections that reference the removed modules — "
                f"amend-sab does not edit SAD.md).\n"
                f"Phantom drift caught here (Gate 1) so recovery is still cheap — "
                f"otherwise P4 preflight will block on the same drift with no path back to P2 amendment."
            )
            # Round 100 站1. Distinguish PHANTOM direction (SAB→code) from
            # the legacy UNREGISTERED 25: `_abort_dispatch_infra_or_harness_bug`
            # in cli/fr_cmds.py routes this code to `_abort_dispatch_infra...`
            # with cls="PHANTOM", which returns EX_FR_STEP_PHANTOM_ABORT (45).
            # When `fr_id` is absent (whole-gate run, not a run-fr-step
            # dispatch path) the framework caller has no aggregator and the
            # gate must surface its own discriminator — keep returning 1 so
            # cmd_run_gate's downstream surfaces the BLOCKED line above.
            return EX_FR_STEP_PHANTOM_ABORT if fr_id else 1
    except Exception as e:
        print(f"Warning: SAB Module Alignment Check failed to parse: {e}")
    return None

def _cmd_run_gate_impl(args: argparse.Namespace) -> int:
    """
    Phase 1: prepare gate context and print evaluation instructions for Claude.

    Claude must evaluate inline and write .sessi-work/gate{N}_result.json,
    then call `finalize-gate` to complete threshold checks and git operations.

    Delta-check mode (--delta, P5/P7/P8): skips full re-evaluation when FR
    code hasn't changed since last Gate 1. Previous score is reused.
    """
    delta = getattr(args, "delta", False)
    fr_id = getattr(args, "fr_id", None) or None

    # ── Delta-check: skip re-evaluation if FR code unchanged ────────────
    if delta and fr_id:
        project_path = Path(args.project).resolve()
        manifest = load_quality_manifest(project_path, lenient=True)
        prev_score = (
            manifest.get("gate_results", {})
            .get("gate1", {})
            .get(fr_id, {})
            .get("score")
        )
        if prev_score is not None:
            print(f"\n{'='*60}")
            print(f"DELTA-CHECK: {fr_id} — reusing previous Gate 1 score ({prev_score})")
            print("  (No code changes detected or delta-mode active)")
            print(f"{'='*60}")
            return 0

    from harness.harness_bridge import HarnessBridge

    project = str(Path(args.project).resolve())

    # Round 60 站2: a config that still switches a dimension off is refused
    # before anything else runs. The three flags that could do that are
    # retired (core.harness_config.RETIRED_FEATURES) — silently ignoring the
    # key would leave the project believing a dimension was excluded while
    # the gate scored it, which is a worse state than either answer.
    #
    # One enforcement point, and it is this one: run-gate is the entrance
    # every gate passes through, and after the retirement the key changes
    # nothing in the judgement, so finalize-gate needs no second copy of the
    # check (the R47 站3 asymmetry — run-gate PREPARES, finalize-gate JUDGES).
    from core.harness_config import _read_raw, retired_disabling_keys
    _retired = retired_disabling_keys((_read_raw(project) or {}).get("features"))
    if _retired:
        print(
            "\n[BLOCKED] run-gate: .methodology/harness_config.json switches "
            "off dimension(s) that can no longer be switched off:\n"
            + "".join(f"  ✗ features.{k}: false\n" for k in _retired)
            + "\n  A dimension is measured, or the gate blocks and the run "
            "routes to repair.\n"
            "  Remove the key(s). If the tool genuinely cannot run here that "
            "is an INFRA\n  block with a repair route, not a scoring exemption."
        )
        return EX_RETIRED_FEATURE_FLAG

    # Block evaluation before printing the prompt — prevents fabrication via
    # "evaluate without tools, then install stub to pass finalize-gate".
    _tools_ok, _missing_tools = tool_checks.verify_gate_tools(args.gate, project)
    if not _tools_ok:
        # Round 47 站3: run-gate PREPARES an evaluation, so it may repair.
        # finalize-gate JUDGES one and deliberately may not — a tool that
        # vanished between the two is a fact worth blocking on.
        from harness.env_repair import repair_missing_tools
        _outcome = repair_missing_tools(
            Path(project), tool_checks.missing_gate_tool_ids(args.gate, project)
        )
        if _outcome.attempted_steps:
            print(f"\n[REPAIR] run-gate: installed {', '.join(_outcome.attempted_steps)}")
        _tools_ok, _missing_tools = tool_checks.verify_gate_tools(args.gate, project)
    if not _tools_ok:
        print(
            f"\n[BLOCKED] run-gate: required tools not installed for Gate {args.gate}:\n"
            + "".join(f"  ✗ {m}\n" for m in _missing_tools)
            + "\n  Repair was attempted and did not resolve them.\n"
            "  tool_score=null is not accepted for Tier 1/2 dimensions (R8).\n"
            "  Install commands: harness/toolchains/bootstrap.py."
        )
        return 8

    # Architecture Amendment Protocol: Module Alignment Check (Gate 1)
    _amend_result = _check_sab_module_alignment(
        project, args.gate, fr_id,
        auto_amend=getattr(args, "auto_amend_sab", False),
    )
    if _amend_result is not None:
        return _amend_result

    bridge = HarnessBridge()

    print(f"\n{'='*60}\nrun-gate: Gate {args.gate} | Phase {args.phase}\n{'='*60}")

    ctx = bridge.prepare_gate(
        gate_num=args.gate,
        project_root=project,
        phase=args.phase,
        fr_id=fr_id,
    )

    print(ctx.evaluation_prompt())

    # Gate 1 scope is single_fr — inject FR-scoped tool command overrides so
    # the evaluator only measures coverage for this FR's source files, not the
    # entire project (which dilutes the score with other FRs at 0%).
    if fr_id and args.gate == 1:
        # I: use canonical_form() — handles all variants (FR-01, fr01, FR_01, etc.)
        try:
            _canon = canonical_form(fr_id)
        except ValueError:
            _canon = fr_id
        _num_match = re.match(r"FR-(\d+)", _canon)
        _num_str = (
            _num_match.group(1).zfill(2)
            if _num_match
            else _canon
        )
        _layout = ProjectLayout(project)
        _test_dir_str = _layout.get_relative_str(_layout.active_test_dir)
        _test_file = f"{_test_dir_str}/test_fr{_num_str}.py"
        _src_dir = _layout.get_relative_str(_layout.active_src_dir)

        # Load quality_manifest for per-FR overrides (scope + non-code flag).
        _manifest_data = load_quality_manifest(project, lenient=True)

        # Issue 3 (generalized): non-code FRs (Docker Compose, SQL, YAML) have
        # no scoreable source. When scope is empty and the FR is declared
        # non-code, bypass coverage measurement and assign threshold directly.
        # quality_manifest.json: {"fr_non_code": ["FR-15"]} — the pre-v2.8 key
        # fr_non_python is honored as an alias.
        _non_code_frs = (
            set(_manifest_data.get("fr_non_code", []))
            | set(_manifest_data.get("fr_non_python", []))
        )
        from core.quality_gate import min_coverage_floor
        _cov_floor = min_coverage_floor(_manifest_data)
        _cov_threshold = None if _cov_floor is None else int(_cov_floor)
        if _cov_threshold is None:
            # Round 109 站6. `int(None)` used to be a TypeError waiting for the
            # first project that declared nothing; the number itself was worse
            # than the crash — see `_non_code_coverage_instruction`.
            from core.degradation_ledger import record_degradation
            from core.fault_owner import Owner
            record_degradation(
                project, "gate:coverage-floor",
                "no declared coverage floor for the FR-scoped overrides",
                why=("quality_manifest.json declares no "
                     "`quality_targets.min_coverage`. Declare it under "
                     "quality_targets in the SAB block of SAD.md"),
                owner=Owner.PROJECT)

        from core.utils.lang_patterns import project_language as _proj_lang
        _language = _proj_lang(Path(project))
        if _language in ("javascript", "typescript"):
            _print_fr_scoped_overrides_js(
                project, fr_id, _num_str, _test_dir_str,
                non_code=fr_id in _non_code_frs, cov_threshold=_cov_threshold,
            )
        else:
            _print_fr_scoped_overrides_py(
                project, fr_id, _test_file, _src_dir, _manifest_data,
                non_code_frs=_non_code_frs, cov_threshold=_cov_threshold,
            )

    print("\n" + "─" * 60)
    print("NEXT STEP: Evaluate the dimensions above, then run:")
    fr_flag = f" --fr-id {fr_id}" if fr_id else ""
    print(
        f"  python harness_cli.py finalize-gate --gate {args.gate} "
        f"--phase {args.phase} --project {args.project}{fr_flag}"
    )
    print("─" * 60)

    # Write sentinel so finalize-gate can verify run-gate was actually called.
    # Without this file, finalize-gate will block to prevent fabricated gate scores.
    # v2.13: pass args.phase so the sentinel is scoped to this phase (Bug #121).
    sf = _shared._sentinel_path(Path(project), args.gate, fr_id, phase=args.phase)
    sf.parent.mkdir(parents=True, exist_ok=True)
    sf.write_text(f"{datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8")
    print(f"[SENTINEL] {sf.relative_to(Path(project))} written.")
    return 0

_SCORES_SUBDIR = Path(".sessi-work") / "round_1" / "scores"

def _find_latest_round_dir(project: Path) -> "tuple[Path, int] | None":
    """Return (scores_dir, round_number) for the highest-numbered round_N with score files.

    Looks for .sessi-work/round_N/scores/*.json directories and returns the one
    with the largest N that actually contains score files.  Falls back to None
    if .sessi-work doesn't exist or no round directories have score files.
    """
    sessi = project / ".sessi-work"
    if not sessi.is_dir():
        return None
    rounds: list[tuple[Path, int]] = []
    for d in sessi.iterdir():
        if d.is_dir() and d.name.startswith("round_"):
            suffix = d.name[len("round_"):]
            if suffix.isdigit():
                rounds.append((d, int(suffix)))
    rounds.sort(key=lambda x: x[1], reverse=True)
    for rd, rn in rounds:
        scores_dir = rd / "scores"
        if list(scores_dir.glob("*.json")):
            return scores_dir, rn
    return None

_DA_EVIDENCE_MIN_CHARS = 120  # minimum length for challenge / response to count as real

def _validate_da_evidence(dim: str, g4: dict) -> "str | None":
    """A3 hardening: verify a Tier 3 dim's Devil's Advocate challenge is artifact-backed.

    A bare `devil_advocate.<dim>: true` is no longer sufficient — the agent must record
    the actual challenge under `devil_advocate_evidence.<dim>` with substantive
    `challenge` and `response` text. Returns a violation message, or None if valid.
    """
    evidence = g4.get("devil_advocate_evidence", {})
    if not isinstance(evidence, dict) or dim not in evidence:
        return (f"'{dim}': devil_advocate.{dim}=true but devil_advocate_evidence.{dim} is missing. "
                f"Record the actual DA challenge (a Claude sub-agent challenger persona's "
                f"critique + the defence) — a bare boolean is not accepted.")
    entry = evidence[dim]
    if not isinstance(entry, dict):
        return f"'{dim}': devil_advocate_evidence.{dim} must be an object with challenge + response."
    for field in ("challenge", "response"):
        val = str(entry.get(field, "")).strip()
        if len(val) < _DA_EVIDENCE_MIN_CHARS:
            return (f"'{dim}': devil_advocate_evidence.{dim}.{field} is too short "
                    f"({len(val)} chars < {_DA_EVIDENCE_MIN_CHARS}) — provide the real "
                    f"{field}, not a placeholder.")
    return None

def _load_gate_result_json(project: Path, gate: int) -> dict:
    """Load gate{gate}_result.json from the standard candidate locations.

    Candidate order (first parseable hit wins): .sessi-work/ (agent-written,
    freshest), .methodology/ (persisted by a previous finalize-gate), project
    root. Returns {} when no candidate exists or parses.
    """
    result_candidates = [
        project / ".sessi-work" / f"gate{gate}_result.json",
        project / ".methodology" / f"gate{gate}_result.json",
        project / f"gate{gate}_result.json",
    ]
    for candidate in result_candidates:
        if candidate.exists():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except Exception as _e:
                print(f"[Gate {gate}] ⚠ Could not parse {candidate}: {_e} — skipping extended checks",
                      file=sys.stderr)
    return {}

def _collect_da_waivers(project: Path, gate: int, gres: "dict | None" = None) -> bool:
    """Refuse any DA score-threshold waiver request, and say what to do instead.

    Round 38 emptied ``WAIVABLE_DIMENSIONS``, so every request is impermissible
    and this function has one job: notice the request and block on it. Silently
    ignoring an agent-written ``da_waiver`` would be worse than rejecting one —
    the agent would believe a threshold had been lifted and keep re-submitting
    a gate that cannot pass.

    Why the waiver went away is in ``core/quality_gate/da_waiver.py``: it was
    read by ``finalize_gate`` and by nothing else, while ``crg-arch-check`` —
    the enforcer CI runs on every push from phase 3, and the one the workflow
    ANDs into ``gate{N}Pass`` — never knew waivers existed. The remedy that
    reaches every enforcer is calibration in ``harness_config.json``, because
    that file is committed.

    Returns True when a request was found (the gate must block), else False.

    Note: the .methodology/ candidate can carry a waiver persisted from a
    previous finalize-gate run (parity with the long-standing Gate 4
    behavior); .sessi-work/ is checked first so a fresh agent-written file
    always wins.
    """
    blocked = False
    g = _load_gate_result_json(project, gate) if gres is None else gres
    if not g:
        return blocked
    devil_advocate: dict = g.get("devil_advocate", {})
    _da_waiver_raw: dict = g.get("da_waiver", {})
    for _dim, _waived in _da_waiver_raw.items():
        if not (_waived and devil_advocate.get(_dim, False)):
            continue
        assert _dim not in WAIVABLE_DIMENSIONS  # empty since Round 38
        print(
            f"\n[BLOCKED] Gate {gate} (A3): da_waiver for '{_dim}' is not permitted.\n"
            f"  No dimension's threshold can be waived. A waiver was only ever read by\n"
            f"  finalize-gate; `crg-arch-check` — which CI runs on every push from phase 3\n"
            f"  and which the workflow ANDs into gate{gate}Pass — has no waiver logic, so a\n"
            f"  granted waiver produced a local PASS and a red build, and this loop then\n"
            f"  spent its rounds on a remedy that could not clear the check.\n"
            f"  Fix, in order of preference:\n"
            f"    1. Fix the architecture: split oversized files (>50 graph nodes).\n"
            f"       A file of ~100 nodes is a finding, not a measurement artifact,\n"
            f"       and is deliberately not calibratable.\n"
            f"    2. If CRG counts tooling or generated code as product code, list it in `crg_excludes`\n"
            f"       (fnmatch globs over repo-relative paths) in .methodology/harness_config.json.\n"
            f"       That file is committed, so CI applies the same calibration this gate\n"
            f"       does; a waiver never reached CI at all.\n"
            f"  Then remove da_waiver.{_dim} from gate{gate}_result.json and re-run.",
            file=sys.stderr,
        )
        blocked = True
    return blocked

def _check_gate4_prerequisites(project: Path) -> bool:
    """
    Run all Gate 4 blocking prerequisites before calling bridge.finalize_gate.

    Returns True if any prerequisite fails. Round 38 dropped the second
    element: there is no set of waived dimensions to hand on, because no
    threshold can be waived.

    Checks:
        A3 — devil_advocate: each marked-done Tier 3 dim (and every da_waiver) must carry a
             real `devil_advocate_evidence` artifact (challenge + response, not a bare boolean)
        B2 — per-dim score files exist in latest round_N/scores/ and have correct round field

    Non-blocking advisory: A5 issue_registry_path (contents are agent-written).
    Removed: A2 model_used (constant "claude" after MCP backends dropped),
    A4 high_score_confirmations (self-attested boolean ceremony).
    """
    blocked = False

    # ── Load gate4_result.json for A2/A3/A4/A5 ───────────────────────
    g4 = _load_gate_result_json(project, 4)

    if g4:
        # (A2 model_used removed — after the MCP backends were dropped every dim
        # is evaluated by the Claude sub-agent, so the field was a constant "claude"
        # with zero verification value.)

        # ── A3: Devil's Advocate for Tier 3 dims ─────────────────────
        devil_advocate: dict = g4.get("devil_advocate", {})
        if not devil_advocate:
            print(
                "\n[BLOCKED] Gate 4 (A3): 'devil_advocate' field missing from gate4_result.json.\n"
                "  Fix: for each Tier 3 dimension, add devil_advocate: {dim: true/false}.\n"
                f"  Required dims: {sorted(_TIER3_DIMS)}",
                file=sys.stderr,
            )
            blocked = True
        else:
            not_done = [d for d in _TIER3_DIMS if not devil_advocate.get(d, False)]
            if not_done:
                print(
                    "\n[BLOCKED] Gate 4 (A3): Devil's Advocate challenge not completed for:\n"
                    + "\n".join(f"  - {d}" for d in sorted(not_done)) + "\n"
                    "  For each Tier 3 dim, dispatch a Claude sub-agent with a challenger persona\n"
                    "  to critique the evaluation, then set devil_advocate.<dim> = true AND record\n"
                    "  the challenge under devil_advocate_evidence.<dim> in gate4_result.json.",
                    file=sys.stderr,
                )
                blocked = True
            else:
                # A3 hardening: each marked-done Tier 3 dim must be artifact-backed.
                _da_problems = [
                    msg for d in sorted(_TIER3_DIMS)
                    if devil_advocate.get(d, False) and (msg := _validate_da_evidence(d, g4))
                ]
                if _da_problems:
                    print(
                        "\n[BLOCKED] Gate 4 (A3): Devil's Advocate evidence missing or insufficient:\n"
                        + "\n".join(f"  - {m}" for m in _da_problems),
                        file=sys.stderr,
                    )
                    blocked = True
                else:
                    # DA challenge complete + artifact-backed. A score-threshold
                    # waiver request is still refused here (shared with the
                    # Gate 3 path; see _collect_da_waivers).
                    blocked = _collect_da_waivers(project, 4, gres=g4) or blocked

        # ── A5: Issue Registry (advisory only — no longer blocks) ─────
        # The registry contents are agent-written; "exists + non-empty" never
        # verified anything an agent couldn't trivially satisfy. Downgraded to a
        # non-blocking advisory.
        issue_registry_path_str: str = g4.get("issue_registry_path", "")
        if not issue_registry_path_str:
            print("[Gate 4] (A5, advisory): 'issue_registry_path' not set in gate4_result.json.",
                  file=sys.stderr)
        else:
            issue_registry: Optional[Path] = (project / issue_registry_path_str) if not Path(issue_registry_path_str).is_absolute() else Path(issue_registry_path_str)
            # Containment check: agent-controlled path must resolve inside the
            # project root. Blocking traversal (`../../etc/passwd`) probes here
            # even though the registry contents are only advisory.
            from harness.harness_bridge import path_escapes_root
            try:
                if issue_registry and path_escapes_root(issue_registry, project):
                    print(
                        f"[Gate 4] (A5, advisory): issue_registry_path escapes project root "
                        f"({issue_registry}); refusing to read.",
                        file=sys.stderr,
                    )
                    issue_registry = None
            except (OSError, RuntimeError):
                issue_registry = None
            if issue_registry is not None and not issue_registry.exists():
                print(f"[Gate 4] (A5, advisory): issue registry not found: {issue_registry}",
                      file=sys.stderr)
            elif issue_registry is not None:
                try:
                    registry_data = json.loads(issue_registry.read_text(encoding="utf-8"))
                    if not registry_data:
                        print(f"[Gate 4] (A5, advisory): issue registry is empty: {issue_registry}",
                              file=sys.stderr)
                except json.JSONDecodeError:
                    print(f"[Gate 4] (A5, advisory): issue registry is not valid JSON: {issue_registry}",
                          file=sys.stderr)

    # ── B2: Per-dim score files (latest round, stale-round detection) ────
    _b2_latest = _find_latest_round_dir(project)
    _b2_round: int | None = None
    if _b2_latest is None:
        # Fallback to hardcoded round_1 path for backward compat
        scores_dir = project / _SCORES_SUBDIR
    else:
        scores_dir, _b2_round = _b2_latest

    if not scores_dir.is_dir():
        print(
            f"\n[BLOCKED] Gate 4 (B2): Per-dimension score directory not found.\n"
            f"  Expected: {scores_dir}\n"
            "  Fix: write individual <dim>.json files for each evaluated dimension.",
            file=sys.stderr,
        )
        blocked = True
    else:
        score_files = list(scores_dir.glob("*.json"))
        if not score_files:
            print(
                f"\n[BLOCKED] Gate 4 (B2): No per-dimension score files found in {scores_dir}.\n"
                "  Fix: write <dim>.json (e.g. architecture.json, linting.json) for each evaluated dimension.",
                file=sys.stderr,
            )
            blocked = True
        else:
            # Stale-round detection: each score file's "round" field must match the directory number.
            if _b2_round is not None:
                stale_files = []
                for sf in score_files:
                    try:
                        _sf_data = json.loads(sf.read_text(encoding="utf-8"))
                        _sf_round = _sf_data.get("round")
                        # Only flag if "round" is explicitly set to a different value.
                        # Missing "round" is caught by score.py R1 (required field) — not stale.
                        if _sf_round is not None and _sf_round != _b2_round:
                            stale_files.append(
                                f"{sf.name} (round={_sf_round!r}, expected {_b2_round})"
                            )
                    except Exception as exc:
                        print(f"[WARN] Gate 4 (B2) stale-round check: {sf.name} unparseable "
                              f"(caught separately by score.py R1): {exc}", file=sys.stderr)
                if stale_files:
                    print(
                        f"\n[BLOCKED] Gate 4 (B2): Stale score files detected in {scores_dir}:\n"
                        + "\n".join(f"  - {s}" for s in stale_files) + "\n"
                        "  Score files were copied from an earlier round without re-evaluation.\n"
                        "  Re-run the SSI evaluation for each stale dimension.",
                        file=sys.stderr,
                    )
                    blocked = True
                else:
                    print(
                        f"[Gate 4] B2: {len(score_files)} per-dim score file(s) found "
                        f"(round={_b2_round}) ✅",
                        file=sys.stderr,
                    )
            else:
                print(f"[Gate 4] B2: {len(score_files)} per-dim score file(s) found ✅", file=sys.stderr)

    # ── B3: CRG recon output existence ────────────────────────────────
    # If the gate config declares crg.reconnaissance: true, the CRG bridge
    # must have been executed before finalize-gate is called.  The canonical
    # evidence is .sessi-work/crg_reconnaissance.json (written by the CRG
    # reconnaissance protocol).
    # A missing or empty file means CRG was never run — architecture-tier
    # scores derived from CRG data are therefore groundless.
    try:
        import yaml as _yaml
        from core.quality_gate.gate_thresholds import gate_config_path as _gcp4
        _crg_cfg_path = _gcp4(4)
        # Round 30 站3: an unreadable gate-4 config must not leave
        # `_crg_recon_required` at its "nothing required" default. The
        # config is a framework-owned asset tracked by git — if it cannot
        # be read, the run has no idea what Gate 4 requires, and a silent
        # False here is the same "abstain reads as pass" the round removes.
        if not _crg_cfg_path.exists():
            print(f"[Gate 4] B3: [BLOCKED] gate config missing: {_crg_cfg_path}\n"
                  f"  This is a framework-owned asset tracked by git — its absence\n"
                  f"  means the harness checkout is incomplete, so Gate 4's own\n"
                  f"  requirements cannot be read.\n"
                  f"  Fix: restore the harness checkout, then re-run:\n"
                  f"    git -C harness status && git -C harness checkout -- "
                  f"harness/gate_configs", file=sys.stderr)
            blocked = True
            _crg_recon_required = False
        else:
            try:
                _crg_cfg = _yaml.safe_load(_crg_cfg_path.read_text(encoding="utf-8"))
                _crg_recon_required = bool(
                    (_crg_cfg or {}).get("crg", {}).get("reconnaissance")
                )
            except (_yaml.YAMLError, OSError) as _b3_cfg_exc:
                print(f"[Gate 4] B3: [BLOCKED] gate config unreadable: "
                      f"{_crg_cfg_path} ({_b3_cfg_exc})\n"
                      f"  Gate 4's requirements cannot be read, so no verdict is\n"
                      f"  possible. Fix: repair the YAML, then re-run:\n"
                      f"    python harness_cli.py finalize-gate --gate 4 --phase 6 "
                      f"--project .", file=sys.stderr)
                blocked = True
                _crg_recon_required = False
        if _crg_recon_required:
            recon_file = project / ".sessi-work" / "crg_reconnaissance.json"
            recon_exists = recon_file.is_file() and recon_file.stat().st_size > 0
            if not recon_exists:
                print(
                    "\n[BLOCKED] Gate 4 (B3): CRG reconnaissance output not found.\n"
                    f"  Expected: {recon_file} (non-empty)\n"
                    "  Gate 4 config declares crg.reconnaissance: true — the CRG bridge\n"
                    "  must be executed before finalize-gate to provide architecture-tier\n"
                    "  evaluation context.\n"
                    "  Run the CRG reconnaissance protocol, then re-run:\n"
                    "    python harness_cli.py finalize-gate --gate 4 --phase 6 --project .",
                    file=sys.stderr,
                )
                blocked = True
            else:
                print(
                    f"[Gate 4] B3: CRG recon output found "
                    f"({recon_file.name}, {recon_file.stat().st_size} bytes) ✅",
                    file=sys.stderr,
                )
    except Exception as _b3exc:
        print(f"[Gate 4] B3: CRG recon check error ({_b3exc}) — skipping", file=sys.stderr)

    return blocked

def _finalize_gate_preflight(args: argparse.Namespace, project_path: Path) -> "int | None":
    """S0: tool availability + commit interval + sentinel check."""
    project = str(project_path)
    fr_id = getattr(args, "fr_id", None) or None

    # S0a: Tool availability.
    #
    # Round 47 站3 wired env repair into the five callers that PREPARE
    # (init-project, run-phase, run-gate, run-fr-step, env-check) and
    # deliberately not into this one. finalize-gate is the judge: a tool that
    # was there when run-gate produced the evidence and is gone now means the
    # evidence and the verdict were measured against different environments.
    # That is a fact worth blocking on, not one to install over.
    _tools_ok, _missing_tools = tool_checks.verify_gate_tools(args.gate, project)
    if not _tools_ok:
        print(
            f"\n[BLOCKED] Required tools not installed for Gate {args.gate}:\n"
            + "".join(f"  ✗ {m}\n" for m in _missing_tools)
            + "\n  Install the missing tools and re-run run-gate, then finalize-gate.\n"
            "  finalize-gate does not repair the environment on purpose — it judges\n"
            "  evidence, and repairing here would judge a tree the evidence never saw.\n"
            "  Tool scores must come from actual tool execution, not estimation."
        )
        return 8

    # S0b: Commit interval enforcement (P1 — prevent batch fabrication).
    # Per-FR isolation: pass fr_id so distinct FRs finalizing in the same
    # 2s window are not falsely flagged as batch fabrication.
    _interval_ok, _interval_msg = gate1_evidence.check_commit_intervals(
        project, args.phase, args.gate, fr_id
    )
    if not _interval_ok:
        print(f"\n[BLOCKED] Commit interval violation: {_interval_msg}")
        print("  Re-run per-FR evaluations with genuine evidence and natural spacing.")
        return 1

    # Sentinel: run-gate must have been called before finalize-gate
    # v2.13: pass args.phase so the path matches what run-gate wrote
    # in the same phase (Bug #121 — no cross-phase sentinel reuse).
    # Round 2026-08-23: --force bypasses the sentinel check so an operator
    # can re-finalize when the sentinel was lost/rolled-back but the
    # gate evidence still exists on disk (e.g. FR-99 case: gate1_result.json
    # has quality_complete=true, manifest score>=score_gate; the only thing
    # missing is the git commit and the manifest stamp). WARNING: --force
    # does NOT bypass the tool-availability check above (S0a) — that is
    # too dangerous to skip because it would let finalize-gate judge a tree
    # the evidence never saw.
    #
    # Code-review follow-up (2026-08-23): --force alone used to bypass the
    # sentinel unconditionally — for ANY FR/gate, including one that never
    # called run-gate at all — which is exactly the fabrication this
    # sentinel exists to block ("Writing gate{N}_result.json directly
    # without run-gate is not permitted"). The FR-99 recovery shape this
    # was built for always has genuine evidence on disk; require it, so
    # --force narrows back to that recovery case instead of a blanket
    # bypass. Reuses the same gate-agnostic loader `_collect_da_waivers`
    # and friends already use (_load_gate_result_json), and the same
    # fr_id-match already enforced at the per-FR-file write site below.
    sf = _shared._sentinel_path(project_path, args.gate, fr_id, phase=args.phase)
    _forced = bool(getattr(args, "force", False))
    if not sf.exists() and _forced:
        _evidence = _load_gate_result_json(project_path, args.gate)
        _evidence_is_real = bool(_evidence) and (
            fr_id is None or _evidence.get("fr_id") == fr_id
        )
        if not _evidence_is_real:
            print(
                f"\n[BLOCKED] --force cannot bypass the run-gate sentinel: no "
                f"gate{args.gate}_result.json evidence"
                + (f" for {fr_id}" if fr_id else "")
                + f" exists at any candidate location, so there is nothing "
                f"genuine to re-finalize.\n"
                f"  Run: python harness_cli.py run-gate --gate {args.gate} "
                f"--phase {args.phase}"
                + (f" --fr-id {fr_id}" if fr_id else "")
                + f" --project {args.project}"
            )
            return 1
    if not sf.exists() and not _forced:
        print(
            f"\n[BLOCKED] run-gate --gate {args.gate} --phase {args.phase}"
            + (f" --fr-id {fr_id}" if fr_id else "")
            + f" --project {args.project}"
            f"\n  must be called before finalize-gate."
            f"\n  Missing sentinel: {sf.relative_to(project_path)}"
            f"\n  Writing gate{{N}}_result.json directly without run-gate is not permitted."
            f"\n  To re-finalize without re-running run-gate, pass --force."
        )
        return 1

    return None

def _finalize_gate_fr_checks(args: argparse.Namespace, project_path: Path) -> "int | None":
    """I-2/I-3/I-4: Gate 1 per-FR checks (test file existence, RED ordering, spec coverage)."""
    fr_id = getattr(args, "fr_id", None) or None
    _active_tests = ProjectLayout(project_path).active_test_dir

    # Round 113 站F: a test that launches the suite it belongs to (or
    # `make verify-system`) re-enters the run that is measuring it — at every
    # gate, for every FR. The harness runs both itself.
    if _active_tests.is_dir():
        from core.quality_gate.self_invoking_tests import self_invoking_tests
        _reentrant = self_invoking_tests(project_path)
        if _reentrant:
            print("[BLOCKED] test(s) that launch the suite they belong to:")
            for _row in _reentrant:
                print(f"  {_row}")
            print("  → the harness runs both itself: its own suite run feeds the "
                  "zero-skip check (phase_truth_verifier), and `make verify-system` "
                  "runs at Gates 2-4. Record the criterion in TEST_SPEC.md as "
                  "`Deferred: AC-… — <that executor>, not a TEST_SPEC case.` and "
                  "remove the test.")
            return 1

    # The result file is the authority on whose verdict it is (the per-FR
    # writer below already says so). Taking it for another FR records that
    # FR's verdict, score and receipt under this one — taskq-retry P7: FR-02
    # committed FR-03's result and recorded 100.0 (99.23 in P5 and P8 on the
    # same tree). `--force` stays the operator's explicit override.
    if fr_id and not getattr(args, "force", False):
        _res_path = project_path / ".sessi-work" / f"gate{args.gate}_result.json"
        try:
            _res_fr = json.loads(_res_path.read_text(encoding="utf-8")).get("fr_id")
        except (OSError, ValueError, AttributeError):
            _res_fr = None
        if _res_fr and _res_fr != fr_id:
            print(f"[BLOCKED] {_res_path.relative_to(project_path)} is {_res_fr}'s "
                  f"result, not {fr_id}'s — nothing was recorded. Re-run Gate "
                  f"{args.gate} for {fr_id}; one FR's gate at a time.")
            return 1

    # I-2: FR test file existence
    if args.gate == 1 and fr_id and _active_tests.is_dir():
        _fr_ok, _fr_msg = _check_fr_test_file_exists(project_path, fr_id)
        if not _fr_ok:
            print(_fr_msg)
            return 8

    # I-3: RED phase ordering
    if args.gate == 1 and fr_id and _active_tests.is_dir():
        _red_ok, _red_msg = _check_red_phase_ordering(project_path, fr_id)
        if not _red_ok:
            print(_red_msg)
            return 1

    # I-4: Spec Coverage (Gate 1, threshold 40%)
    if args.gate == 1 and fr_id and (ProjectLayout(project_path).test_spec_path).exists():
        _sc1_code, _ = spec_coverage._run_spec_coverage_check(
            project_path, 40.0, fr_id=fr_id, verbose=True
        )
        if _sc1_code != 0:
            # Round 87 站2: the remedy is printed by the function that computed
            # the finding (`spec_coverage._undelivered_remedy`, reached through
            # the verbose=True above). The sentence that used to be duplicated
            # here and at the Gate 2-4 site said "add test cases for the
            # uncovered TEST_SPEC.md sections" — three statements of one
            # instruction, and the cheapest way to obey it was a correctly
            # named stub, which is exactly what the check then scored.
            # Round 99 站2: the percentage went too. Round 87 took the
            # remedy out of this line and left the CAUSE in, and the cause is
            # not knowable here — three of the four ways this returns 1 are
            # structural and report 0.0 as a placeholder, so "0.0% < 40%"
            # describes a measurement that was never taken.
            print(f"\n[BLOCKED] Gate 1 spec-coverage [{fr_id}] did not pass")
            print("  → the reason and what closes it are listed above, "
                  "under [spec-coverage]; then re-run.")
            return 1

    return None

def _stamp_enforcer_provenance(project_path: Path, gate: int) -> None:
    """Record WHICH harness commit is finalizing this gate, into the gate result.

    A gate result says what was measured and against what thresholds; it never
    said who measured. taskq's Gate 2 went BLOCK -> PASS on an unchanged
    composite of 96.7 either side of a submodule bump, and nothing in the
    result file connected the two (see core/harness_provenance.py for the
    timeline). Reading the artifact alone, the gate flipped on identical
    evidence.

    Additive and best-effort: a missing/corrupt result file, or an unwritable
    tree, leaves the gate verdict exactly as it was. Provenance is a record OF
    a decision, never an input to one — it must not be able to block a gate.
    Readers must use `.get("enforcer_sha")`; every result written before this
    station lacks the field.
    """
    from core.harness_provenance import enforcer_sha, enforcer_surface
    for path in gate_result_paths(project_path, gate):
        if not path.exists():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                continue
            data["enforcer_sha"] = enforcer_sha()
            data["enforcer_surface"] = enforcer_surface()
            path.write_text(json.dumps(data, indent=2, ensure_ascii=False),
                            encoding="utf-8")
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[WARN] could not stamp enforcer provenance into {path.name}: {exc}",
                  file=sys.stderr)


def _patch_mutation_score(project_path: Path, gate: int) -> None:
    """Replace the agent's mutation_testing score with the framework's.

    Round 31 站2. Absence is handled by S4, which blocks a passing claim with
    no artifact behind it; here a missing file simply means there is nothing
    to patch (the dimension may be disabled, or the gate may already be
    failing). What must never happen is the reverse — a verdict recording a
    number the framework did not compute — which is what every mutation score
    in this repo's history has been.

    Round 35 站2: the artifact can now also say the framework RAN and could
    not measure (`score: null`). There is no number to patch in then — score.py
    R8 forbids a null one and the gate blocks on `infra_fail` regardless — but
    the evidence line must stop describing a measurement that did not happen.
    Measured on a live Gate 2: the agent's evidence read "framework override
    applies" while `framework_override` was absent from that entry, because
    the override had never run.
    """
    artifact = project_path / MUTATION_SCORE_ARTIFACT
    result = project_path / ".sessi-work" / f"gate{gate}_result.json"
    if not artifact.is_file() or not result.is_file():
        return
    try:
        data = json.loads(artifact.read_text(encoding="utf-8"))
        raw_score = data["score"]
        score = None if raw_score is None else float(raw_score)
        gr = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
        print(f"[WARN] could not patch mutation score into result: {exc}",
              file=sys.stderr)
        return

    entry = gr.setdefault("breakdown", {}).setdefault("mutation_testing", {})
    if score is None:
        entry["tool_evidence"] = (
            f"framework: compute_mutation_score could not measure — "
            f"{data.get('could_not_measure') or 'no reason recorded'}. The "
            f"score beside this line is not a measurement."
        )
    else:
        entry["score"] = score
        # Round 72 站2: the sentence names its own source. Without the
        # provenance stamp both writers put in the payload, "framework:
        # compute_mutation_score →" is a claim about who measured this that
        # nothing here established — taskq-new's gate4_result.json carries that
        # exact string in front of a number rebuilt by hand from a stale cache.
        # The block itself is _mutation_artifact_violations'; this is the other
        # half, because a verdict is stopped and its evidence line is kept.
        if MUTATION_SCORE_PROVENANCE_KEY in data:
            entry["tool_evidence"] = (
                f"framework: compute_mutation_score → killed={data.get('killed')} "
                f"survived={data.get('survived')} score={score} "
                f"[scope: {data.get('paths_to_mutate')}, "
                f"{data.get('mutated_files')} files, "
                f"excluded: {data.get('paths_to_exclude') or 'none'}]"
            )
        else:
            entry["tool_evidence"] = (
                f"{MUTATION_SCORE_ARTIFACT} carries no "
                f"`{MUTATION_SCORE_PROVENANCE_KEY}` — this framework did not "
                f"write it, so {score} is a number read out of a file, not one "
                f"it measured. Run `harness_cli.py mutation-test-score "
                f"--project .`."
            )
    entry["framework_override"] = True
    try:
        result.write_text(json.dumps(gr, indent=2, ensure_ascii=False),
                          encoding="utf-8")
    except OSError as exc:
        print(f"[WARN] could not write patched mutation score: {exc}",
              file=sys.stderr)


def _patch_verify_target_evidence(project_path: Path, gate: int) -> None:
    """Replace the agent's `execute_verification_target` sentence with the
    framework's own findings.

    Round 73 站4, and the same shape as `_patch_mutation_score` above: the
    score was already the framework's and the sentence beside it was not.
    `tool_evidence` for this dimension has no writer anywhere in this
    repository — taskq-new's committed Gate 4 carries

        "make verify-system exited 0 … migrate-roundtrip: PASS precedes.
         NFR-12 satisfied."

    written by the agent, and the last clause is false. AC-N12.1 requires the
    recipe to chain `alembic upgrade head`, the full suite, a service smoke
    and a `downgrade base` round-trip; the delivered Makefile runs a
    `reset_db()` call and a uvicorn smoke, and `verify-system` does not depend
    on the `test:` target that exists two lines above it.

    Nothing here starts deciding that. The framework's two checks are whether
    the recipe reaches the delivered entry point (`verify_target`) and whether
    it executes the boundaries the suite stubs (`verify_system_reach`); which
    steps a requirement asked for has no executor, and Round 43's rule is that
    a check with no executor is written down rather than invented. What
    changes is that the dimension states what it did decide and stops
    certifying a requirement nobody measured.

    Silent when the dimension is not in this gate's breakdown (Round 53 站5a:
    only a gate that runs it may speak for it) and when the recipe cannot be
    read — that is a sentence too, not an empty string (Rounds 32/35).
    """
    from core.quality_gate.verify_target import (
        STATUS_EXPANDED, STATUS_MISSING, verify_target_findings,
        verify_target_name,
    )

    result = project_path / ".sessi-work" / f"gate{gate}_result.json"
    if not result.is_file():
        return
    try:
        gr = json.loads(result.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"[WARN] could not read gate result to patch verify-target "
              f"evidence: {exc}", file=sys.stderr)
        return
    entry = (gr.get("breakdown") or {}).get("execute_verification_target")
    if not isinstance(entry, dict):
        return

    findings = verify_target_findings(project_path)
    target = verify_target_name()
    if findings["status"] == STATUS_MISSING:
        # A JS project has no Makefile at all, and its runner scored this
        # dimension; rewriting that evidence into a claim about a Makefile
        # would be this station's own defect.
        return
    if findings["status"] != STATUS_EXPANDED:
        entry["tool_evidence"] = (
            f"framework: verify_target_findings could not read `make {target}` "
            f"— {findings['reason'] or 'no reason recorded'}. The score beside "
            f"this line is `make {target}`'s exit code and nothing about what "
            f"it ran."
        )
    else:
        swallowed = findings["swallowed_product"]
        lines = findings["entrypoint_lines"]
        entry["tool_evidence"] = (
            f"framework: verify_target_findings → `make {target}` reaches the "
            f"delivered package on {len(lines)} step(s): "
            f"{'; '.join(lines) or 'none — the target is tautological'}. "
            + ("no step swallows the product's verdict."
               if not swallowed else
               f"{len(swallowed)} step(s) swallow it: "
               + "; ".join(f"{r['idiom']} in `{r['line']}`" for r in swallowed))
            + " Which steps a requirement asked the recipe to chain is not "
              "decided here and is not claimed."
        )
    try:
        result.write_text(json.dumps(gr, indent=2, ensure_ascii=False),
                          encoding="utf-8")
    except OSError as exc:
        print(f"[WARN] could not write patched verify-target evidence: {exc}",
              file=sys.stderr)


def build_persisted_gate_result(
    framework_view: "dict | None", agent_view: dict,
) -> dict:
    """The document to commit: the framework's corrections over the agent's file.

    Round 67 站1. `finalize_gate` reads `.sessi-work/gate{N}_result.json` and
    then corrects it — S4 writes back a score it reproduced itself,
    `_mark_framework_na` turns an unverified null into a framework-verified
    N/A, `_mark_stubbed_boundary_dimensions` records that a dimension was
    measured over a suite that replaced its own boundary. The persist step
    then re-read the same file from disk and copied four top-level fields plus
    one field per dimension (`score`) onto it, so every other correction was
    dropped.

    The comment that used to sit at the copy loop recorded this once already,
    from Round 30: the corrected per-dimension score never reached the
    persisted breakdown, and Round 30 answered it by adding `score` to the
    list. Rounds 50 and 51 then added `score_source` upstream and nobody came
    back. Measured on taskq-cc's committed gate4_result.json (2026-08-21):
    sixteen dimensions, zero `score_source`, beside a `measurement_scope`
    that names two of them as unscored — the only field that could explain
    that denominator is the one the list did not carry.

    So the rule is not a longer list. Where the framework spoke, the framework
    wins; where it did not, the agent's field stands (`rounds_used`,
    per-dimension `tests_passed`, the devil's-advocate block — real fields
    nothing upstream touches, and dropping them would trade one silent loss
    for another).

    `framework_view` is None for any caller that has no finalized result to
    hand, in which case this is the agent's document unchanged — the behaviour
    every path had before this function existed.
    """
    doc = dict(agent_view)
    if not isinstance(framework_view, dict):
        return doc

    for key, value in framework_view.items():
        if key != "breakdown":
            doc[key] = value

    fw_breakdown = framework_view.get("breakdown")
    if not isinstance(fw_breakdown, dict):
        return doc

    ag_breakdown = agent_view.get("breakdown")
    merged = dict(ag_breakdown) if isinstance(ag_breakdown, dict) else {}
    for name, entry in fw_breakdown.items():
        base = merged.get(name)
        merged[name] = (
            {**base, **entry} if isinstance(base, dict) and isinstance(entry, dict)
            else entry
        )
    doc["breakdown"] = merged
    return doc


def _record_undelivered_tests(
    args: argparse.Namespace, project_path: Path
) -> "list[dict]":
    """Put the declared-but-absent test names where the verdict can be re-read.

    Two destinations, for the two questions. The degradation ledger answers
    "what did this run not deliver?", in the shape every other recorder there
    uses. `args._spec_undelivered` carries the list
    to the gate-result patch block so the committed artifact answers "what was
    this score computed over?" without counting a second time.

    Returns the list so a caller can act on it; today nobody does — the
    threshold ladder (Gate 1 40, G2/G3/G4 60/80/90) is stated, not derived,
    and replacing one stated number with a stricter stated number is not a
    fix. What changes here is that a pass over the ladder no longer erases
    what it passed over.
    """
    # Round 87 站1: the same outcomes `_run_spec_coverage_check` scored with.
    # Without this argument this call is a THIRD statement of "delivered" —
    # presence-only — and the ledger row would contradict the gate result it
    # sits beside, which is the exact defect shape this round is repairing.
    outcomes = spec_coverage._live_test_outcomes(project_path)
    report = spec_coverage.spec_coverage_report(
        project_path, test_outcomes=outcomes
    )
    missing = [
        {"test_fn": m["test_fn"], "type": m["type"],
         "derivation": m["derivation"], "fr_id": m["fr_id"],
         "why": m.get("why", "absent")}
        for m in report["missing"]
    ]
    args._spec_undelivered = missing  # type: ignore[attr-defined]
    args._spec_declared = report["declared"]  # type: ignore[attr-defined]
    args._spec_denominator = _denominator_provenance(  # type: ignore[attr-defined]
        project_path, report, outcomes)
    if missing:
        from core.degradation_ledger import record_degradation
        by_why: dict = {}
        for m in missing:
            by_why[m["why"]] = by_why.get(m["why"], 0) + 1
        record_degradation(
            project_path, "spec:undelivered",
            f"{len(missing)} of {report['declared']} declared tests have no "
            f"passing result ({by_why})",
            why=("TEST_SPEC.md names them and this run's report does not "
                 "record them as passed; spec-coverage scored "
                 f"{report['implemented']}/{report['declared']} "
                 f"= {report['pct']:.1f}%"),
            data={"missing": missing}, owner="project"
        )
    return missing


def _denominator_provenance(
    project_path: Path, report: dict, outcomes: "dict | None"
) -> dict:
    """What this score's denominator was counted from, beside the score.

    Round 87 站2. Round 73 站1 / Round 74 站1-2 fixed the TEST_SPEC parser so
    it stopped silently dropping the Deferred-NFR table's rows. Measured on
    taskq-redo's TEST_SPEC.md with both parsers: the old one reads 97
    declarations, the current one reads 130. The same delivered tree therefore
    moved from 65/97 = 67.01% (over Gate 2's 60) to 72/130 = 55.38% (under it),
    and the project closed the gap with 29 correctly-named stubs.

    Both parser fixes were right. What was missing is that a run records the
    score and not the population it is a ratio of, so a change of that size
    left no trace in any committed artifact — Round 44's judged-tree /
    recorded-tree, one layer over. `_record_undelivered_tests`'s own docstring
    has said since Round 42 that the ladder is "stated, not derived"; a stated
    threshold compared against a quantity that can change under it needs the
    quantity written down.
    """
    import hashlib

    spec_path = ProjectLayout(project_path).test_spec_path
    try:
        digest = hashlib.sha256(spec_path.read_bytes()).hexdigest()
    except OSError:
        digest = ""
    return {
        "test_spec_sha256": digest,
        "rows_declared": report["declared"],
        "rows_unread": len(report.get("unread") or []),
        "delivery_basis": "ran-and-passed" if outcomes is not None else "presence-only",
    }


def _finalize_gate_cross_checks(args: argparse.Namespace, project_path: Path) -> "int | None":
    """I-5/I-6: Gates 2-4 D4 spec-coverage + PR 4 trace dimension.

    NOTE: HR-10/HR-01 A/B audit removed — see comment in _cmd_finalize_gate_impl.
    """
    # I-5: D4 Spec Coverage (Gates 2-4, unified v2.6)
    # Thresholds: Gate2=60%, Gate3=80%, Gate4=90%.
    if args.gate >= 2 and (ProjectLayout(project_path).test_spec_path).exists():
        # F-2.4 fix: source the threshold from the canonical constant
        # in `spec_tracking_checker` to prevent silent divergence if
        # either side is updated independently.
        from core.quality_gate.spec_tracking_checker import SPEC_COV_THRESHOLDS
        _sc_threshold = SPEC_COV_THRESHOLDS.get(args.gate, 60.0)
        _sc_code, _ = spec_coverage._run_spec_coverage_check(
            project_path, _sc_threshold, verbose=True
        )
        # Round 42 站2: the names travel with the number. The percentage
        # already reaches the verdict, the artifact and the quality report —
        # taskq-renew's `traceability` score IS 81/89*100 to the last digit —
        # while the eight declared-but-absent tests behind it reached stdout
        # and nothing else. Recorded whether or not the check passed: a run
        # over its threshold with eight missing performance and
        # crash-atomicity cases is exactly the run nobody re-derives later.
        _record_undelivered_tests(args, project_path)
        if _sc_code != 0:
            # Round 87 站2 — see the Gate 1 site: one producer, one remedy.
            # Round 99 站2 — and one cause. This wrote the comparison without
            # the word "threshold", which is why the first draft of that
            # round's guard, keyed on the word, would have left it standing.
            print(f"\n[BLOCKED] Gate {args.gate} spec-coverage did not pass")
            print("  → the reason and what closes it are listed above, "
                  "under [spec-coverage]; then re-run.")
            return 1

    # ── Round 31 站2: mutation_testing's score is the framework's ────
    # Same shape as the trace override below: the agent has no standing to
    # author this number. compute_mutation_score reads the sqlite cache after
    # running mutmut with the framework's workdir isolation and SAB-derived
    # scope; whatever it wrote into .methodology/mutation_score.json is what
    # the verdict records. S4 already blocks a passing claim that the artifact
    # does not support — this is the other half: the recorded number.
    if args.gate >= 2:
        _patch_mutation_score(project_path, args.gate)

    # ── Round 73 站4: this dimension's sentence is the framework's too ──
    # The score has been the framework's since the ToolSpec ran `make
    # verify-system` itself; `tool_evidence` had no writer at all, so the
    # agent's prose stood — taskq-new's Gate 4 reads "NFR-12 satisfied" over a
    # recipe that runs one and a half of that requirement's four steps.
    # Which steps a requirement asked for still has no executor and is not
    # claimed here; what the framework did decide is what the line now says.
    _patch_verify_target_evidence(project_path, args.gate)

    # ── I-6: PR 4 closed-loop trace dimension (Gates 2-4) ───────────
    # Fuses 4a (FR→code→test, 100% over IN_PROGRESS+VERIFIED FRs) with
    # 4b (TEST_SPEC→test, gate-specific threshold). Merged = min(4a, 4b).
    # Skipped if no SAD.md and no [FR-XX] annotations (project not at P3+).
    # The framework-computed score is patched into gate{N}_result.json
    # breakdown so it flows through bridge.finalize_gate (same pattern as
    # _crg_overrides_applied for the architecture dimension).
    if args.gate >= 2:
        try:
            from core.quality_gate.spec_tracking_checker import (
                compute_trace_dimension,
            )
            _trace = compute_trace_dimension(project_path, args.gate)
            if _trace.get("error"):
                print(f"\n[WARN] trace dimension error: {_trace['error']}",
                      file=sys.stderr)
            _t_4a = _trace["4a_fr_to_test_pct"]
            _t_4b = _trace["4b_test_spec_pct"]
            _t_4c = _trace.get("4c_nfr_to_test_pct")
            _t_merged = _trace["merged_pct"]
            _t_passed = _trace["passed"]
            print(
                f"\n[trace] Gate {args.gate} | "
                f"4a (FR→code→test): {_t_4a:.1f}% ≥ {_trace['threshold_4a']}%  "
                f"4b (TEST_SPEC→test): {_t_4b:.1f}% ≥ {_trace['threshold_4b']:.1f}%  "
                f"4c (NFR→test): {_t_4c if _t_4c is None else round(_t_4c, 1)}%  "
                f"merged: {_t_merged:.1f}%  "
                f"{'PASS' if _t_passed else 'FAIL'}"
            )
            if _trace["active_uncoded"]:
                print(f"  active FRs without code: {_trace['active_uncoded']}")
            if _trace["active_untested"]:
                print(f"  active FRs without test: {_trace['active_untested']}")
            if _trace.get("nfr_untested"):
                print(f"  NFRs without test coverage: {_trace['nfr_untested']}")
            if _trace.get("nfr_not_test_verified"):
                print(f"  NFRs whose every criterion is deferred to a non-test verifier: "
                      f"{_trace['nfr_not_test_verified']}")
            # ── Patch trace score into gate{N}_result.json breakdown ─────
            # Same pattern as the architecture CRG override in
            # harness_bridge.finalize_gate (line ~1418): the framework
            # overrides the agent's score for trace because the agent has
            # no tool to compute it.
            _gp = project_path / ".sessi-work" / f"gate{args.gate}_result.json"
            if _gp.exists():
                try:
                    _gr = json.loads(_gp.read_text(encoding="utf-8"))
                    _gr.setdefault("breakdown", {}).setdefault(
                        "traceability", {}
                    )["score"] = _t_merged
                    _gr["breakdown"]["traceability"]["tool_evidence"] = (
                        f"framework: compute_trace_dimension(gate={args.gate}) → "
                        f"4a={_t_4a:.1f}% 4b={_t_4b:.1f}% 4c={_t_4c} merged={_t_merged:.1f}%"
                    )
                    _gr["breakdown"]["traceability"]["threshold"] = float(
                        _trace["threshold_effective"]
                    )
                    _gr["breakdown"]["traceability"]["framework_override"] = True
                    _gp.write_text(
                        json.dumps(_gr, indent=2, ensure_ascii=False),
                        encoding="utf-8",
                    )
                except (OSError, json.JSONDecodeError) as _gp_err:
                    print(f"[WARN] could not patch trace score into result: {_gp_err}",
                          file=sys.stderr)
            if not _t_passed:
                print(
                    f"\n[BLOCKED] Gate {args.gate} trace dimension "
                    f"merged {_t_merged:.1f}% < threshold "
                    f"(4a={_trace['threshold_4a']}%, "
                    f"4b={_trace['threshold_4b']:.1f}%)\n"
                    f"  Fix: close the FR→code→test (4a) or TEST_SPEC→test (4b) "
                    f"traceability gap, whichever is lower, then re-run."
                )
                return 1
        except Exception as e:
            # Framework-side error: fail-closed at G2+ (don't silently pass)
            print(f"\n[BLOCKED] compute_trace_dimension raised: {e}\n"
                  f"  Fix: investigate the exception above (likely a malformed "
                  f"TRACEABILITY_MATRIX.md or missing SAD.md) before re-running.",
                  file=sys.stderr)
            return 1

    return None  # all cross-checks passed

def _reject_gate_pass(project_path: Path, gate: int, fr_id: str | None, rc: int) -> int:
    """Refuse a gate that scored but did not finish; the manifest must say so.

    finalize-gate patches gate_results.quality_complete=True before its
    remaining blocking checks run; every early return after that point goes
    through here so the manifest never claims a gate the state does not.
    """
    _mark_gate_commit_failed(project_path, gate, fr_id,
                             reason=f"gate blocked (exit {rc}) before it was finalized")
    return rc

def _mark_gate_commit_failed(
    project_path: Path, gate: int, fr_id: str | None,
    reason: str = "git commit did not land",
) -> None:
    """Roll back gate_results.quality_complete after a failed git commit.

    finalize-gate optimistically patches quality_manifest.json's gate_results
    BEFORE attempting the git commit. Every phase workflow (phase3..8-*.js)
    treats quality_complete==True as the SOLE authority that a gate passed —
    it never inspects this CLI's exit code. If `git commit` is rejected
    (e.g. prepare-commit-msg hook stale trace attestation) after that
    optimistic write, the on-disk manifest still reads True even though
    nothing landed in git. Flip it back so quality_complete==True always
    implies "durably committed".
    """
    _mfst = project_path / ".methodology" / "quality_manifest.json"
    if not _mfst.exists():
        return
    try:
        _mfst_json = load_quality_manifest(project_path)
        _gr = _mfst_json.get("gate_results", {}) or {}
        if gate == 1:
            _actual_fr = fr_id or "unknown"
            _entry = (_gr.get("gate1") or {}).get(_actual_fr)
        else:
            _entry = _gr.get(f"gate{gate}")
        if isinstance(_entry, dict):
            _entry["quality_complete"] = False
            _entry["commit_landed"] = False
            atomic_write_json(_mfst, _mfst_json)
            print(f"  [WARN] {reason} — rolled back quality_complete "
                  f"to False for gate{gate}" + (f"/{fr_id}" if fr_id else ""))
            # Surface hook rejection details captured by git_strategy._commit
            _diag = project_path / ".sessi-work" / "last_commit_blocked.txt"
            if _diag.exists():
                try:
                    _diag_text = _diag.read_text(encoding="utf-8")
                    print(f"  [DIAG] Hook rejection details:\n{_diag_text[:2000]}")
                except OSError:
                    pass
    except (OSError, StateCorruptError) as _mf_err:
        print(f"  [WARN] Could not roll back quality_manifest.json after commit failure: {_mf_err}")

def _cmd_finalize_gate_impl(args: argparse.Namespace) -> int:
    """
    Phase 2: read gate{N}_result.json, check thresholds, update manifest, git.

    Called after Claude has completed inline evaluation and written the result file.
    Delegates preflight/fr/cross-checks to section helpers; handles bridge + post-flight.

    NOTE: HR-10/HR-01 A/B audit (sessions_spawn.log entry-count + distinct-session
    enforcement) was REMOVED. The log is a plain agent-writable file; proof of an
    independent Agent B review cannot be derived from it. P1/P2 quality is enforced
    by the Agent B deliverable review itself; P3+ by tool-scored gates and S4.
    AgentSpawner still records dispatches to sessions_spawn.log as a non-blocking debug trail.
    """
    from harness.harness_bridge import HarnessBridge, GateBlockedError

    project_path = Path(args.project).resolve()
    project = str(project_path)
    bridge = HarnessBridge()
    fr_id = getattr(args, "fr_id", None) or None

    if args.gate == 1 and fr_id:
        # Backfill quality_manifest.json's fr_module_traceability[fr_id] from
        # SAB.json before any scoring runs, so every per-FR coverage-scope
        # reader below (S4 cross-validation included) sees a resolvable
        # scope for an FR whose module path SAB.json already declares —
        # see core.state_io.sync_missing_fr_traceability for why this can
        # legitimately be missing (Phase-2-frozen manifest vs. a
        # framework-owned FR whose path is only decided in Phase 3).
        from core.state_io import sync_missing_fr_traceability
        sync_missing_fr_traceability(
            project_path, fr_id, load_quality_manifest(project_path, lenient=True))

    print(f"\n{'='*60}\nfinalize-gate: Gate {args.gate} | Phase {args.phase}\n{'='*60}")

    if (code := _finalize_gate_preflight(args, project_path)) is not None:
        return code
    # Stamp before the checks that can return early: a BLOCKED verdict needs
    # provenance at least as much as a PASS does — taskq's 96.7 BLOCK is
    # exactly the record that turned out to be unattributable.
    _stamp_enforcer_provenance(project_path, args.gate)
    if (code := _finalize_gate_fr_checks(args, project_path)) is not None:
        return code
    if (code := _finalize_gate_cross_checks(args, project_path)) is not None:
        return code

    # ── Gate 4 extra enforcement (A1/A2/A3/A4/A5/B2) ─────────────────
    if args.gate == 4:
        _gate4_block = _check_gate4_prerequisites(Path(project))
        if _gate4_block:
            return 5
    elif args.gate == 3:
        # Gate 3 honors the same artifact-backed DA waivers (from
        # gate3_result.json) — waiver collection only, none of the Gate 4
        # A3-completeness/A5/B2/B3 prerequisites apply at this gate.
        _g3_block = _collect_da_waivers(Path(project), 3)
        if _g3_block:
            return 5

    # Rebuild context (loads config; skips CRG recon second time since recon file already exists)
    ctx = bridge.prepare_gate(
        gate_num=args.gate,
        project_root=project,
        phase=args.phase,
        fr_id=fr_id,
    )

    try:
        result = bridge.finalize_gate(ctx)
        # Surface score/quality_complete to OTEL span wrapper via args (Namespace allows
        # dynamic attributes; wrapper reads _span_score/_span_quality_complete after _impl).
        args._span_score = result.score  # type: ignore[attr-defined]
        args._span_quality_complete = result.quality_complete  # type: ignore[attr-defined]
        print(f"\nGATE {args.gate} PASSED")
        print(f"  score           : {result.score:.1f}")
        print(f"  quality_complete: {result.quality_complete}")
        print(f"  open_critical   : {result.open_critical}")
        print(f"  open_high       : {result.open_high}")

        # The finalize receipt is written at the END of this function, after
        # every check that can still block and after the registries it has to
        # agree with (Round 32 站1). It used to be written here — ~250 lines
        # and five blocking `return`s earlier — so a gate that failed
        # post-flight, tripped the identical-scores fabrication detector, or
        # missed Phase Truth still left behind the file advance-phase reads as
        # proof that it passed.

        # ── Persist gate result to .methodology/ (phase-persistent evidence) ──
        # gate{N}_result.json is written by the agent to .sessi-work/, which is
        # (a) gitignored and (b) wiped by advance-phase's rmtree. The PhaseAuditor
        # C10 check needs gate4_result.json as Gate 4 PASS evidence in CI. Copy the
        # just-finalized result to .methodology/ where it is committable and survives
        # the phase-transition cleanup.
        for _gp_src in (
            project_path / ".sessi-work" / f"gate{args.gate}_result.json",
            project_path / f"gate{args.gate}_result.json",
        ):
            if _gp_src.exists():
                _gp_dst = project_path / ".methodology" / f"gate{args.gate}_result.json"
                try:
                    _gp_dst.parent.mkdir(parents=True, exist_ok=True)
                    # Patch composite_score with the harness-computed weighted value.
                    # The agent writes its own self-assessed score to gate{N}_result.json;
                    # the harness recomputes it from breakdown weights.  Without this
                    # patch the persisted file would still carry the agent's raw score.
                    try:
                        # Round 67 站1: the agent's file is the floor, not the
                        # document. finalize_gate corrected `raw` in place and
                        # stashed it; merging it over the disk copy is what
                        # carries S4's write-backs, `framework_na` and
                        # `stubbed_boundary` into the committed artifact. The
                        # per-dimension whitelist below became a no-op the day
                        # this line landed — see build_persisted_gate_result.
                        _gp_json = build_persisted_gate_result(
                            getattr(ctx, "finalized_result", None),
                            json.loads(_gp_src.read_text(encoding="utf-8")),
                        )
                        _gp_json["composite_score"] = round(result.score, 4)
                        # P6-BUG-13: also patch harness-computed fields so that
                        # PhaseAuditor C10 and advance-phase can read gate PASS
                        # status from the committable .methodology/ copy without
                        # requiring a manual post-finalize patch.
                        _gp_json["quality_complete"] = result.quality_complete
                        _gp_json["verdict"] = "PASS" if result.quality_complete else "FAIL"
                        _gp_json["passed"] = result.quality_complete
                        # Round 96: and WHICH PHASE produced it. The framework
                        # knows — it is the flag it was invoked with — and the
                        # agent's copy carries whatever its predecessor left in
                        # `.sessi-work/gate{N}_result.json`. Measured on
                        # taskq-final: the Phase 6 run rewrote FR-01's result
                        # (enforcer_sha 0e9ce2e9 -> f4af8962, evidence_digest
                        # and enforcer_surface with it) and left `"phase": 3`.
                        #
                        # One reader depends on this field. Round 45 站3 skips
                        # the receipt-vs-result digest comparison when the two
                        # phases differ, because the slot is one-per-FR and a
                        # later phase rewrites it legitimately. A stale label
                        # inverts that: the Phase-3 receipt (which can never be
                        # satisfied again) is the one compared, and the Phase
                        # 6/7/8 receipts — the live verdict — are all skipped.
                        # 22 self-accusations on one run, and nothing checking
                        # the verdict the next phase starts from.
                        _gp_json["phase"] = args.phase
                        # Round 42 站2: the spec-coverage percentage is already
                        # in this file (it is the `traceability` dimension's 4b
                        # component). The names it is a ratio of go in beside
                        # it, from the one count `_record_undelivered_tests`
                        # took — not a second scan, which would be a second
                        # denominator. Always present, empty included, so a
                        # reader can tell "nothing missing" from "this record
                        # predates the field" (Round 39 站2's rule).
                        _gp_json["spec_undelivered"] = getattr(
                            args, "_spec_undelivered", [])
                        _gp_json["spec_declared"] = getattr(
                            args, "_spec_declared", 0)
                        # Round 87 站2: and what that denominator was counted
                        # from. See `_denominator_provenance` — R73/R74's
                        # parser fix moved taskq-redo's declarations 97 -> 130
                        # and its verdict from PASS to BLOCKED, and no
                        # committed artifact records which parser produced
                        # either number.
                        _gp_json["denominator_provenance"] = getattr(
                            args, "_spec_denominator", {})
                        # Round 42 站4: the composite's denominator, and the
                        # ruler the architecture score was measured with. Both
                        # were computed inside finalize_gate where the weights,
                        # the disabled set and crg_metrics.json all are, and
                        # stashed on the context — recomputing either here
                        # would be a second derivation of the same quantity.
                        _ms = getattr(ctx, "measurement_scope", None)
                        if _ms:
                            _gp_json["measurement_scope"] = _ms
                        _ac = getattr(ctx, "architecture_calibration", None)
                        if _ac and any(v is not None for v in _ac.values()):
                            _gp_json.setdefault("breakdown", {}).setdefault(
                                "architecture", {})["calibration"] = _ac
                        # Round 30 added this loop because the persist step
                        # re-read the agent's file and lost the framework's
                        # corrected per-dimension score. Round 67 站1 fixed
                        # that cause upstream — but the loop STAYS, and the
                        # reason is worth stating because Round 67 planned to
                        # delete it and its own check said no: there are
                        # corrections that live only on `DimResult` and were
                        # never written back into `raw`. The spec cap is one
                        # (`harness_bridge.py`: `score = min(score,
                        # _spec_cap)` runs while building the DimResult, and
                        # the breakdown dict beside it keeps the uncapped
                        # number). Removing this would silently un-cap every
                        # committed test_coverage score.
                        #
                        # So the two layers carry different things: the merge
                        # above carries everything written into the breakdown,
                        # this carries what was only ever written onto the
                        # dimension objects. The right end state is for those
                        # corrections to reach `raw` too, at which point this
                        # loop really is a no-op — recorded in
                        # docs/PROPOSAL_ADJUDICATIONS.md rather than attempted
                        # here, because each one has to be traced individually.
                        _gp_breakdown = _gp_json.setdefault("breakdown", {})
                        for _dim_result in result.dimensions:
                            _gp_breakdown.setdefault(_dim_result.name, {})["score"] = _dim_result.score
                        _payload = json.dumps(_gp_json, indent=2, ensure_ascii=False)
                        _gp_dst.write_text(_payload, encoding="utf-8")
                        # Fix H-E (2026-07-15): also write the per-FR canonical
                        # history at .methodology/gate_results/gate{N}/{fr_id}.json
                        # so per-FR audit/debug can inspect a specific FR's gate
                        # verdict without overwriting the previous FR's history.
                        # Best-effort: a write failure here must NOT cascade into
                        # the latest-alias write above (which has its own try/except).
                        if fr_id:
                            try:
                                # Trust direction: the JSON's internal fr_id is
                                # authoritative; the CLI arg is a route hint. If
                                # they disagree we refuse to write the per-FR
                                # file under the wrong name (the symptom that
                                # produced the P7 FR-09 false-positive block:
                                # a sub-agent called finalize-gate directly with
                                # different --fr-id values, each one overwriting
                                # a different sibling FR's history file). The
                                # canonical summary above is still written so the
                                # gate's aggregate state can update.
                                _gf_force = bool(getattr(args, "force", False))
                                _gf_json_fr_id = _gp_json.get("fr_id")
                                _gf_per_fr_name = fr_id
                                if _gf_json_fr_id and _gf_json_fr_id != fr_id:
                                    if _gf_force:
                                        print(
                                            f"  [WARN] fr_id mismatch: cli={fr_id} json={_gf_json_fr_id} "
                                            f"(forced; writing to {fr_id}.json)"
                                        )
                                    else:
                                        _gf_per_fr_name = _gf_json_fr_id
                                        print(
                                            f"  [BLOCKED] fr_id mismatch: cli={fr_id} json={_gf_json_fr_id}; "
                                            f"renaming per-FR file to {_gf_json_fr_id}.json (canonical summary still written)",
                                            file=sys.stderr,
                                        )
                                _gp_per_fr = gate1_evidence.per_fr_result_path(
                                    project_path, args.gate, _gf_per_fr_name,
                                )
                                # Idempotency guard: if the per-FR file already
                                # represents a completed PASS, refuse to
                                # overwrite unless --force. Without this guard
                                # a sub-agent that re-runs finalize-gate against
                                # a sibling FR (or the same FR with a stale
                                # `.sessi-work/gate{N}_result.json`) will
                                # silently clobber a passing record. The guard
                                # only fires on (quality_complete AND verdict
                                # PASS) so genuine re-runs after a real failure
                                # (where the file's quality_complete is false)
                                # still proceed normally.
                                if (
                                    not _gf_force
                                    and _gp_per_fr.exists()
                                ):
                                    try:
                                        _gf_existing = json.loads(
                                            _gp_per_fr.read_text(encoding="utf-8")
                                        )
                                    except (OSError, json.JSONDecodeError):
                                        _gf_existing = {}
                                    # Same phase only: a later phase's PASS is the FR's record (Round
                                    # 119 站1 — refusing it froze every slot at P3 on three projects).
                                    if (
                                        _gf_existing.get("quality_complete") is True
                                        and _gf_existing.get("verdict") == "PASS"
                                        and _gf_existing.get("phase") == args.phase
                                    ):
                                        print(
                                            f"  [BLOCKED] per-FR result already complete: "
                                            f"{_gp_per_fr.relative_to(project_path)}. "
                                            f"To re-run, re-invoke finalize-gate with --force.",
                                            file=sys.stderr,
                                        )
                                    else:
                                        _gp_per_fr.parent.mkdir(parents=True, exist_ok=True)
                                        _gp_per_fr.write_text(_payload, encoding="utf-8")
                                        print(
                                            f"  per-fr          : {_gp_per_fr.relative_to(project_path)}"
                                        )
                                else:
                                    _gp_per_fr.parent.mkdir(parents=True, exist_ok=True)
                                    _gp_per_fr.write_text(_payload, encoding="utf-8")
                                    print(
                                        f"  per-fr          : {_gp_per_fr.relative_to(project_path)}"
                                    )
                            except OSError as _gp_pf_err:
                                print(
                                    f"  [WARN] Could not persist per-FR gate result: {_gp_pf_err}"
                                )
                    except json.JSONDecodeError:
                        # Malformed source — fall back to verbatim copy
                        _gp_dst.write_text(_gp_src.read_text(encoding="utf-8"), encoding="utf-8")
                    print(f"  persisted       : {_gp_dst.relative_to(project_path)} (committable)")
                except OSError as _gp_err:
                    print(f"  [WARN] Could not persist gate result to .methodology/: {_gp_err}")
                break

        # ── Bug #118: keep .methodology/quality_manifest.json gate_results in sync ──
        # Without this, the next phase's entry_gate sees gate_results.gate{N}=null
        # and blocks the advance. Pre-fix required a manual edit; auto-patch the
        # gate that just finalized.
        _mfst = project_path / ".methodology" / "quality_manifest.json"
        if _mfst.exists():
            try:
                _mfst_json = load_quality_manifest(project_path)
                _mfst_gr = _mfst_json.setdefault("gate_results", {})
                _gr_key = f"gate{args.gate}"
                if args.gate == 1 and fr_id:
                    # Gate 1: per-FR dict under gate1.{fr_id}
                    _g1 = _mfst_gr.setdefault("gate1", {})
                    if not isinstance(_g1, dict):
                        _g1 = {}
                        _mfst_gr["gate1"] = _g1
                    _prev = _g1.get(fr_id) or {}
                    _g1[fr_id] = {
                        "score": round(result.score, 2),
                        "quality_complete": result.quality_complete,
                        "rounds_used": (int(_prev.get("rounds_used", 0)) if isinstance(_prev, dict) else 0) + 1,
                        "open_critical": result.open_critical,
                        "open_high": result.open_high,
                    }
                else:
                    # Gate 2+: composite block at gate_results.gate{N}
                    _prev = _mfst_gr.get(_gr_key) or {}
                    if not isinstance(_prev, dict):
                        _prev = {}
                    _mfst_gr[_gr_key] = {
                        **_prev,
                        "score": round(result.score, 2),
                        "quality_complete": result.quality_complete,
                        "rounds_used": (int(_prev.get("rounds_used", 0)) if isinstance(_prev, dict) else 0) + 1,
                        "open_critical": result.open_critical,
                        "open_high": result.open_high,
                        "phase": args.phase,
                        "gate": args.gate,
                        "fr_scope": fr_id or "all",
                        "overall_score": round(result.score, 2),
                    }
                atomic_write_json(_mfst, _mfst_json)
                print(f"  manifest        : quality_manifest.json {_gr_key} patched "
                      f"(score={round(result.score, 2)}, qc={result.quality_complete})")
            except (OSError, StateCorruptError) as _mf_err:
                print(f"  [WARN] Could not patch quality_manifest.json gate_results: {_mf_err}")

        # ── Gate 4 deliverables, rendered BEFORE the strict post-flight ──
        # postflight_artifact_links() requires the current phase's artifacts,
        # and QUALITY_REPORT.md is one; its sole author used to run after
        # post-flight, so a first Gate 4 could never pass (exit 5).
        if args.gate == 4:
            # Bug fix P6-2026-07-07: cwd-relative `from scripts.X` failed
            # whenever finalize-gate was run from the project root (scripts/
            # lives under the harness submodule, not the consumer project).
            # Each generator is loaded by absolute file path so the call works
            # regardless of cwd / PYTHONPATH.
            #
            # A1-2026-07-07: helper hoisted to module-scope `load_harness_script`
            # (see top of file) so `_run_phase_auditor` and `cmd_audit_phase`
            # share the same code path; this inline definition is removed.
            _deliverable_rc = _generate_gate4_deliverables(project_path, args.phase)
            if _deliverable_rc is not None:
                return _reject_gate_pass(project_path, args.gate, fr_id, _deliverable_rc)

        # ── Structural post-flight for phase-exit gates (gate ≥ 2) ──────────
        # Checks ASPICE artifact cross-references and drift against artifacts
        # finalize-gate called directly also needs these blocking checks so the
        # FSM cannot advance past a gate with structural violations.
        # NOTE: _update_state_checkpoint intentionally placed AFTER this block —
        # if postflight fails we return early without marking the gate as passed.
        if args.gate >= 2:
            print(f"\n[POST-FLIGHT] Structural checks (Gate {args.gate})...")
            try:
                from core.phase_hooks import PhaseHooks
                _ph = PhaseHooks(project, phase=args.phase, enable_kill_switch=False,
                                 drift_threshold=get_value(project, "drift_threshold"))
                _art = _ph.postflight_artifact_links()
                _drft = _ph.postflight_drift_check()
                _pf_ok = _art.get("passed", True) and _drft.get("passed", True)
                if not _pf_ok:
                    # Structural postflight (artifact links / drift) detects substantive
                    # gaps — a broken phase artifact chain or spec↔code drift over the
                    # threshold. These need real work, not an auto-fix: the auto_fix
                    # strategies only emit stubs/comments that never clear these checks
                    # (verified end-to-end), so block honestly.
                    print(f"\n[BLOCKED] Post-flight structural check failed after Gate {args.gate}.")
                    print("  Fix the issues listed above, then re-run:")
                    print(f"  python harness_cli.py finalize-gate --gate {args.gate} "
                          f"--phase {args.phase} --project {project}")
                    return _reject_gate_pass(project_path, args.gate, fr_id, 5)
                print("[POST-FLIGHT] Structural checks PASS")
            except ImportError:
                print("[WARN] PhaseHooks unavailable — postflight structural checks skipped")
            except Exception as _pf_exc:
                # Blocking only for Gate 4 (final gate); earlier gates warn only.
                if args.gate >= 4:
                    print(f"[BLOCKED] Post-flight error: {_pf_exc}")
                    print(f"  Fix: investigate the exception above, then re-run:\n"
                          f"    python harness_cli.py finalize-gate --gate {args.gate} "
                          f"--phase {args.phase} --project {project}")
                    return _reject_gate_pass(project_path, args.gate, fr_id, 5)
                print(f"[WARN] Post-flight hooks error (non-blocking): {_pf_exc}")

        # ── Advisory: rounds_used=0 suggests A/B evaluation was skipped ──
        _rounds = getattr(result, "rounds_used", None)
        if _rounds is None:
            _rounds = 0
        if _rounds == 0 and args.gate == 1:
            print(
                f"  [WARN] rounds_used=0 for {fr_id or 'this gate'}: "
                "Gate 1 with zero review rounds suggests A/B evaluation was skipped. "
                "Ensure Agent A and Agent B both ran."
            )

        # ── D2: Score uniformity CRITICAL check ──────────────────────────
        # stddev=0 (all scores identical) is impossible under genuine
        # per-FR evaluation — it means scores were batch-copied.
        # This is a harder block than the existing advisory check in
        # harness_bridge.py (which only LOGs low variance).
        #
        # Saturation exemption: when ALL dimension scores are at (or near)
        # the ceiling (mean ≥ 99.5), stddev == 0 is a legitimate outcome.
        # Example: a 25-line minimal module where ruff, mypy, and pytest-cov
        # all genuinely score 100.  Blocking this case is a false positive.
        # The suspicious pattern is mid-range uniformity (e.g. all 78.5),
        # not ceiling uniformity.
        # Exclude not-yet-applicable dims (score=None — e.g. CRG architecture
        # override or a benchmark-less perf dim at Gate 2+) before the variance
        # math.  Mirrors harness_bridge None handling (skip None dims); without
        # it, statistics.pstdev/sum raise TypeError on None, crashing
        # finalize-gate AFTER the manifest patch — a split-write that leaves
        # gate_results recorded but the gate un-finalized.
        _d_scores = [d.score for d in result.dimensions if d.score is not None]
        if len(_d_scores) >= 3:
            import statistics as _stats
            _d_stdev = _stats.pstdev(_d_scores)
            _d_mean = sum(_d_scores) / len(_d_scores)
            _saturated = _d_mean >= 99.5  # all tools at maximum — not suspicious
            if _d_stdev == 0.0 and not _saturated:
                print(
                    f"\n[BLOCKED] CRITICAL: All {len(_d_scores)} dimension scores "
                    f"are identical ({_d_scores[0]:.1f}).\n"
                    f"  Genuine per-dimension evaluation produces natural variance.\n"
                    f"  Re-run run-gate with actual tool execution per dimension."
                )
                return _reject_gate_pass(project_path, args.gate, fr_id, 1)
            # Advisory: low-but-nonzero variance (skip when saturated)
            if _d_stdev < 0.5 and not _saturated:
                print(
                    f"  [WARN] Per-dimension scores cluster tightly "
                    f"(stddev={_d_stdev:.3f}) — verify evidence trail."
                )

        # ── D2: Gate repeat detection ─────────────────────────────────────
        # Check if this gate+FR has been finalized before (within this phase).
        # Repeated identical finalizations suggest batch-rerun without fixes.
        _dup_flag = project_path / ".sessi-work" / "sentinels" / f"finalized_{args.gate}_{(fr_id or 'phase').replace('-','').lower()}.flag"
        if _dup_flag.exists():
            print(
                f"\n[WARN] Gate {args.gate} was previously finalized for this phase/FR.\n"
                f"  Re-running without changes wastes CI resources.\n"
                f"  If this is intentional (e.g., after fixing issues), ignore this warning."
            )
        _dup_flag.parent.mkdir(parents=True, exist_ok=True)
        _dup_flag.write_text(f"{datetime.now(timezone.utc).isoformat()}\n", encoding="utf-8")

        # ── S1: Phase Truth for last gate of phase ────────────────────────
        # Ensures PhaseTruthVerifier runs even when finalize-gate is called
        _last_gate = EXIT_GATE_MAP.get(args.phase)
        if _last_gate is not None and args.gate == _last_gate and args.phase >= 3:
            print(f"\n[PHASE-TRUTH] Phase {args.phase} final gate — running HR-11 check...")
            try:
                from core.quality_gate.phase_truth_verifier import PhaseTruthVerifier
                verifier = PhaseTruthVerifier(project, args.phase)
                truth_result = verifier.verify()
                if not truth_result["passed"]:
                    print(
                        f"\n[BLOCKED] Phase {args.phase} truth = "
                        f"{truth_result['total_score']:.0f}% < 90% (HR-11)"
                    )
                    print("  Fix gaps then re-run finalize-gate.")
                    return _reject_gate_pass(project_path, args.gate, fr_id, 11)
                print(f"  [HR-11] Phase Truth = {truth_result['total_score']:.0f}% ≥ 90% ✓")
            except ImportError:
                print("  [BLOCKED] PhaseTruthVerifier unavailable — cannot verify Phase Truth")
                print("  Fix: check the harness/ submodule is present and importable, then re-run finalize-gate.")
                return _reject_gate_pass(project_path, args.gate, fr_id, 11)
            except Exception as _pte:
                print(f"  [WARN] Phase Truth check error: {_pte}")

        _update_state_checkpoint(
            Path(args.project).resolve(), args.gate, fr_id,
            gate_score=result.score, phase=args.phase,
        )
        claude_md.update_claude_md(Path(args.project).resolve())  # gate pass → refresh CLAUDE.md

        # P1: Record successful finalization timestamp HERE (after all checks pass),
        # not inside check_commit_intervals.  Failed attempts must not leave a trace
        # so that retries don't accumulate phantom entries.
        gate1_evidence.record_gate_timestamp(Path(args.project).resolve(), args.phase, args.gate, fr_id)

        # ── Finalize receipt — the last thing this function writes ────────
        # advance-phase and doctor read this to prove finalize-gate ran AND
        # passed. It carries the digest of the gate result the verdict was
        # taken on, so producing one by hand means producing a
        # gate{N}_result.json that survives S3/S4 first. Written after
        # record_gate_timestamp and _update_state_checkpoint so that "receipt
        # exists" implies "the registries exist" by construction — the
        # implication Round 32's station 0 measured to be false.
        _fsf = gate1_evidence.write_finalize_receipt(
            project_path,
            gate=args.gate,
            phase=args.phase,
            fr_id=fr_id,
            score=result.score,
            # Round 45 站3: write_finalize_receipt redirects this to the FR's
            # own gate_results/gate{N}/{fr}.json when there is one — the alias
            # below is overwritten by the next FR's finalize.
            result_path=project_path / ".methodology" / f"gate{args.gate}_result.json",
        )
        print(f"  receipt         : {_fsf.relative_to(project_path)}")

        # Round 32 站6 (F8): last_block.md was write-only. On the measured
        # project a P4 Gate 1 BLOCK report sat beside a state.json saying the
        # phase had passed, with nothing to say which was current. Clear it
        # when the gate it describes subsequently passes; leave reports for
        # other gates alone.
        _clear_last_block_for(project_path, args.gate, args.phase, fr_id)

        # ── Auto-generate machine STAGE_PASS.md ──────────────────────
        _shared._generate_stage_pass(project_path, args.gate, args.phase)

        # ── CRG cross-phase baseline: snapshot metrics for the next exit gate ──
        _project_path = Path(args.project).resolve()
        if args.gate in EXIT_GATE_MAP.values():
            from core.quality_gate.crg_baseline import snapshot_baseline
            snapshot_baseline(_project_path, args.phase)

        git = _shared._make_git(args, Path(args.project).resolve())
        git.ensure_gitignore()
        # Round 12 站2b: heal a stale attestation BEFORE the gate commit
        # fires the prepare-commit-msg hook — replaces the prompt-side
        # TRACE-PRECHECK ritual (37 ritual commits on integration-test).
        _shared.ensure_fresh_attestation(Path(args.project).resolve())
        # Bug fix (P8 E2E 2026-07-04): write last_milestone_command for gate 4
        # to state.json BEFORE commit_and_push_gate so the audit field lands in
        # the pushed commit. Previously this block was inside the else AFTER
        # push, leaving state.json dirty in the working tree forever. The
        # original raw `write_text` also lacked the file_lock used elsewhere
        # (file_lock + atomic_write_json pattern from _update_state_checkpoint).
        # See plan: ~/.claude/plans/abundant-stargazing-hejlsberg.md
        _prev_g4_milestone_command = None
        _wrote_g4_milestone_state = False
        if args.gate == 4:
            _state_path = project_path / ".methodology" / "state.json"
            if _state_path.exists():
                try:
                    with file_lock(state_lock_path(project_path)):
                        _sd = load_state(project_path)
                        _prev_g4_milestone_command = _sd.get("last_milestone_command")
                        _sd["last_milestone_command"] = (
                            f"finalize-gate --gate 4 --phase {args.phase}"
                        )
                        atomic_write_json(_state_path, _sd)
                        _wrote_g4_milestone_state = True
                except Exception as _sme:
                    print(f"  [WARN] Could not write last_milestone_command to state.json: {_sme}")
        if args.gate == 1:
            _commit_ok = git.commit_fr_gate1(fr_id or "unknown", result.score, args.phase)
        else:
            _commit_ok = git.commit_and_push_gate(args.gate, args.phase, result.score)
            if _commit_ok:
                # Post-push self-check: warn loudly on dirty residue. Push itself
                # succeeded — the dirt is post-commit residue. Don't fail-fast.
                _dirty = _shared._post_push_self_check(Path(args.project).resolve())
                if _dirty:
                    print(
                        f"  [WARN] post-push dirty tree ({len(_dirty)} path(s)):\n"
                        + "\n".join(f"    • {p}" for p in _dirty[:10])
                        + (f"\n    ... and {len(_dirty) - 10} more" if len(_dirty) > 10 else "")
                    )

        if not _commit_ok:
            _mark_gate_commit_failed(project_path, args.gate, fr_id)
            # B3 (弱點強化): revert the optimistic gate-4 audit write — same
            # field-level pattern as push-milestone/push-checkpoint (dd9129b).
            # ci_state_helper trusts last_milestone_command alone, so a failed
            # gate-4 push must not read as a completed finalize.
            if _wrote_g4_milestone_state:
                try:
                    with file_lock(state_lock_path(project_path)):
                        _sd = load_state(project_path)
                        if _prev_g4_milestone_command is None:
                            _sd.pop("last_milestone_command", None)
                        else:
                            _sd["last_milestone_command"] = _prev_g4_milestone_command
                        atomic_write_json(
                            project_path / ".methodology" / "state.json", _sd
                        )
                except Exception as _revert_err:  # pylint: disable=broad-exception-caught
                    print(f"  [WARN] Could not revert gate-4 milestone field: {_revert_err}")
            print(
                f"\n[BLOCKED] Gate {args.gate} evaluation passed but the git commit "
                "did not land (see '[git WARN] git commit failed' above — often a "
                "prepare-commit-msg hook rejection, e.g. stale trace attestation).\n"
                "  quality_manifest.json rolled back to quality_complete=false.\n"
                "  Fix the reported error, then re-run:\n"
                f"  python harness_cli.py finalize-gate --gate {args.gate} "
                f"--phase {args.phase} --project {project}"
            )
            return 6
        return 0

    except FileNotFoundError as e:
        print(f"\n[ERROR] {e}")
        print(
            f"  Run `python harness_cli.py run-gate --gate {args.gate} "
            f"--phase {args.phase} --project {args.project}` first,\n"
            "  then evaluate the dimensions and write the result file."
        )
        return 2

    except GateBlockedError as e:
        project_path = Path(args.project).resolve()
        print(_format_block_diagnostic(
            e, args.gate, args.phase, fr_id, 3, project_path,
        ))
        # Direction C: distil the block into cross-run failure memory so the
        # next run recalls it (best-effort — must never break the gate flow).
        try:
            from core.lessons import record_gate_block
            record_gate_block(project_path, gate_num=args.gate, phase=args.phase,
                              fr_id=fr_id, result=e.result,
                              details=getattr(e, "details", None))
        except Exception as _lessons_exc:  # noqa: BLE001
            print(f"[WARN] finalize-gate: could not record cross-run failure "
                  f"memory for this block: {_lessons_exc}", file=sys.stderr)
        return 1

def _update_state_checkpoint(
    project: Path, gate_num: int, fr_id: str | None,
    gate_score: float | None = None, phase: int | None = None,
) -> None:
    """Write last_gate / last_fr to .methodology/state.json after a gate passes.

    Cross-process locked (SG-12): two parallel finalize-gate calls cannot
    race on the read-modify-write of state.json.
    """
    from datetime import datetime, timezone
    state_path = project / ".methodology" / "state.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    with file_lock(state_lock_path(project)):
        # lenient=True: unreadable state.json overwrites with a fresh object
        # (any fields other than last_gate/last_fr/last_update are lost) —
        # recorded on the degradation ledger, same trade-off this site
        # already made by hand before core/state_io.py existed.
        existing = load_state(project, lenient=True)
        # Track Gate 1 score for inter-FR variance check (D2 extension)
        if gate_num == 1 and fr_id and gate_score is not None and phase is not None:
            gate1_evidence.record_gate1_score(project, phase, fr_id, gate_score)
        _current_phase = int(existing.get("current_phase", phase or 0))
        _exit_gate = EXIT_GATE_MAP.get(_current_phase)
        # A Gate 1 catching an FR's record up after this phase's exit gate
        # passed does not un-finalize that gate unless what it measured has
        # changed since. taskq-retry P4, twice: Gate 3 PASS (1473f3b, 28c506d),
        # then a resume re-ran FR-02's GATE1-DELTA — its record predated a fix
        # Gate 3 had already measured — and last_gate=1 sent the hunt and a
        # full Gate 3 round back over an unchanged 03-development.
        _keep_exit = (
            gate_num == 1 and _exit_gate is not None
            and existing.get("last_gate") == _exit_gate
            and gate1_evidence.exit_gate_still_covers(project, _exit_gate, _current_phase)
        )
        if not _keep_exit:
            existing["last_gate"] = gate_num
            existing["last_fr"] = fr_id
        existing["last_update"] = datetime.now(timezone.utc).isoformat()
        # Record phase_truth_passed when the phase exit gate completes
        if gate_num == EXIT_GATE_MAP.get(_current_phase):
            existing["phase_truth_passed"] = True
        atomic_write_json(state_path, existing)

_GATE4_DELIVERABLES: tuple[tuple[str, str, str], ...] = (
    ("generate_quality_report.py", "generate_quality_report", "QUALITY_REPORT.md"),
    ("generate_release_notes.py", "generate_release_notes", "RELEASE_NOTES.md"),
)


def _generate_gate4_deliverables(project: Path, phase: int) -> int | None:
    """Render Gate 4's deliverables; return an exit code if the gate must fail.

    Round 24 站2a. Both generators used to be wrapped in
    `except Exception: print("[WARN] ... skipped")`, so Gate 4 passed with a
    deliverable missing. In the run-all-by-workflow P1-P8 validation run the
    agent filled that gap itself: it copied gate4_result.json to a temp
    workdir, rewrote `mutation_testing: {score: null}` to `0`, re-ran the
    script, and committed a QUALITY_REPORT.md containing a fabricated
    "Mutation Testing | 0/100 | ✗ FAIL". A required artifact that silently
    does not exist is an invitation to hand-make one.

    A generator crash is a harness defect, so it exits EX_HARNESS_BUG — Round
    13 站2a routing keeps it out of a CODE-FIX round against the project.

    Returns None when the gate may proceed.

    Loaded by absolute file path (scripts/ lives under the harness submodule,
    not the consumer project) — bug fix P6-2026-07-07, hoisted to
    load_harness_script by A1-2026-07-07.
    """
    for script, fn_name, artifact in _GATE4_DELIVERABLES:
        # Round 132 站6: the generator writes a commit list, which Phase 6 then
        # replaces with reviewed notes. A later Gate 4 (Phase 8's re-check) must
        # not put the list back over them — taskq-cool's "Known limitations"
        # would have gone. The report has no other author and is re-rendered.
        if artifact == "RELEASE_NOTES.md" and (project / artifact).is_file() and (
                project / ".methodology/agent_b_approvals" / f"{artifact}.json").is_file():
            continue
        try:
            mod = load_harness_script(script)
            getattr(mod, fn_name)(str(project))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            record_degradation(
                project, "finalize-gate",
                f"{artifact} generation failed", f"{type(exc).__name__}: {exc}", owner="project"
            )
            print(
                f"\n[BLOCKED] finalize-gate: Gate 4 deliverable {artifact} could not be "
                f"generated.\n"
                f"  Detected: {type(exc).__name__}: {exc}\n"
                f"  This is a harness defect (scripts/{script}), NOT a project quality "
                f"failure — do not open a code-fix round against the project.\n"
                f"  Do NOT hand-write {artifact} to fill the gap: finalize-gate is its sole "
                f"author, and a hand-made copy is not backed by the gate result.\n"
                f"  Fix the generator, then re-run:\n"
                f"    python3 harness_cli.py finalize-gate --gate 4 --phase {phase} "
                f"--project {project}\n"
                f"  File it with: python3 harness_cli.py crash-triage --open-cr "
                f"--project {project}"
            )
            return EX_HARNESS_BUG

    # Round 24 站2b: the report must agree with the gate result it renders.
    violations = verify_quality_report(project)
    if violations:
        print(
            "\n[BLOCKED] finalize-gate: QUALITY_REPORT.md disagrees with the gate result "
            "it claims to render.\n"
            + "".join(f"  • {v}\n" for v in violations)
            + "  finalize-gate is this file's sole author. Do not hand-edit it — re-run "
            "finalize-gate so it re-renders from the gate result.\n"
            f"    python3 harness_cli.py finalize-gate --gate 4 --phase {phase} "
            f"--project {project}"
        )
        return 1
    return None


def _clear_last_block_json_for(
    project: Path, gate: int, phase: int, fr_id: "str | None",
) -> None:
    """Delete last_block.json if it records the gate that just passed.

    The data twin `write_block_json` writes beside last_block.md. It was added
    without this half: taskq-retry's P8 FR-08 passed at 12:15:59, its .md was
    cleared, and the .json kept describing the block. `write-deferred-fixes`
    reads the .json as the open items of a gate that ran out of rounds, so a
    reason a later finalize had already cleared would come back as debt.
    """
    path = project / ".methodology" / "last_block.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    if not isinstance(doc, dict):
        return
    if (doc.get("gate"), doc.get("phase"), doc.get("fr_id")) != (gate, phase, fr_id):
        return
    try:
        path.unlink()
    except OSError as exc:
        print(f"  [WARN] could not clear last_block.json: {exc}", file=sys.stderr)


def _clear_last_block_for(
    project: Path, gate: int, phase: int, fr_id: "str | None",
) -> None:
    """Delete last_block.md if it describes the gate that just passed.

    Round 32 站6. The file was written on every block and never removed, so a
    resolved BLOCK report outlived the block. Matched on the header line
    `_format_block_diagnostic` writes, and on the `fr_id:` line, so a report
    for a different gate/phase/FR is untouched — a stale report for a gate
    that has NOT since passed is still the current truth about that gate.
    """
    _clear_last_block_json_for(project, gate, phase, fr_id)
    path = project / ".methodology" / "last_block.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return
    if not text.startswith(f"# Gate {gate} BLOCKED — Phase {phase}\n"):
        return
    if f"fr_id: {fr_id or 'n/a'} " not in text:
        return
    try:
        path.unlink()
        print("  cleared         : .methodology/last_block.md (this gate now passes)")
    except OSError as exc:
        print(f"  [WARN] could not clear last_block.md: {exc}", file=sys.stderr)


def _format_block_diagnostic(
    exc: "GateBlockedError",
    gate_num: int,
    phase: int,
    fr_id: str | None,
    max_rounds: int,
    project: Path,
) -> str:
    """Format a structured diagnostic for a gate BLOCKED event; also writes last_block.md.

    Round 24 站1: the reason list comes from core.quality_gate.block_reason,
    not from a local dimension filter. Nine of harness_bridge's ten
    GateBlockedError sites attach a `details` dict naming the real cause
    (`tool_score_fabrication` and friends); the old local filter modelled only
    "a dimension is below threshold" and dropped `exc.details` entirely, so
    those nine rendered as an empty failure list whose only advice was to run
    the gate again.
    """
    reasons = derive_block_reasons(gate_num, exc.result, getattr(exc, "details", None))
    passing = [d for d in exc.result.dimensions if d.score is not None and d.score >= d.threshold]

    lines = [
        "",
        "─" * 60,
        f"GATE {gate_num} BLOCKED"
        + (f"  fr={fr_id}" if fr_id else "")
        + f"  phase={phase}  after {max_rounds} SSI round(s)",
        f"  composite score : {exc.result.score:.1f}",
        f"  open critical   : {exc.result.open_critical}",
        f"  open high       : {exc.result.open_high}",
        "",
        f"Blocking reasons ({len(reasons)}):",
    ]
    for idx, reason in enumerate(reasons, 1):
        lines.append(f"  [{idx}] {reason.kind}: {reason.headline}")
        for item in reason.items:
            lines.append(f"        • {item}")
        lines.append(f"        → {reason.remediation}")

    if passing:
        lines.append("")
        lines.append(
            f"Passing ({len(passing)}): "
            + ", ".join(f"{d.name}={d.score:.1f}" if d.score is not None else f"{d.name}=None" for d in passing)
        )

    fr_flag = f" --fr-id {fr_id}" if fr_id else ""
    lines.extend([
        "",
        "Fix the failing dimensions above, then resume:",
        f"  python harness_cli.py run-gate --gate {gate_num} --phase {phase}"
        f"{fr_flag} --project {project}",
        "─" * 60,
    ])

    # Write .methodology/last_block.md
    report_lines = [
        f"# Gate {gate_num} BLOCKED — Phase {phase}",
        "",
        f"Generated: {utc_now_iso()}",
        f"fr_id: {fr_id or 'n/a'} | rounds: {exc.result.rounds_used} | "
        f"open_critical: {exc.result.open_critical} | open_high: {exc.result.open_high}",
        "",
        f"## Blocking Reasons ({len(reasons)})",
        "",
    ]
    for idx, reason in enumerate(reasons, 1):
        report_lines += [
            f"### {idx}. {reason.kind}",
            f"- {reason.headline}",
        ]
        report_lines += [f"  - {item}" for item in reason.items]
        report_lines += [
            f"- fix: {reason.remediation}",
            "",
        ]
    report_lines += [
        "## Resume Commands",
        "",
        "```bash",
        f"python harness_cli.py run-gate --gate {gate_num} --phase {phase}"
        + (f" --fr-id {fr_id}" if fr_id else "")
        + f" --project {project}",
        "```",
    ]
    try:
        report_path = project / ".methodology" / "last_block.md"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text("\n".join(report_lines), encoding="utf-8")
        write_block_json(project, gate_num=gate_num, phase=phase, fr_id=fr_id, result=exc.result, reasons=reasons)
        lines.append(f"  Full report → {report_path}")
    except Exception as _write_exc:  # pylint: disable=broad-exception-caught
        print(f"[WARN] finalize-gate: could not write last_block.md: {_write_exc}", file=sys.stderr)

    return "\n".join(lines)


def register(sub) -> None:
    """Wire this family's parsers onto the main subparser action."""
    # run-gate (Phase 1: prepare + print evaluation prompt)
    rg = sub.add_parser("run-gate", help="Prepare gate evaluation; print prompt for Claude")
    rg.add_argument("--gate",    type=int, required=True, choices=[1, 2, 3, 4])
    rg.add_argument("--phase",   type=int, required=True, help="Current phase number")
    rg.add_argument("--project", default=".", help="Project root (default: .)")
    rg.add_argument("--fr-id",   default=None, help="FR ID (Gate 1 only)", dest="fr_id")
    rg.add_argument("--skip-preflight", action="store_true", help="Skip preflight validation before gate (Item 9)")
    rg.add_argument("--delta", action="store_true", help="Delta-check mode (P5/P7/P8): skip re-evaluation if FR code unchanged")
    rg.add_argument("--auto-amend-sab", action="store_true", dest="auto_amend_sab",
                    help="Auto-register newly-discovered modules to SAB.json on unregistered drift "
                         "(default: BLOCK; phantom drift is NEVER auto-amended).")
    rg.set_defaults(func=cmd_run_gate)

    # finalize-gate (Phase 2: read result.json, check thresholds, git)
    fg = sub.add_parser(
        "finalize-gate",
        help="Finalize gate after Claude evaluation; checks thresholds and commits",
    )
    fg.add_argument("--gate",    type=int, required=True, choices=[1, 2, 3, 4])
    fg.add_argument("--phase",   type=int, required=True, help="Current phase number")
    fg.add_argument("--project", default=".", help="Project root (default: .)")
    fg.add_argument("--fr-id",   default=None, help="FR ID (Gate 1 only)", dest="fr_id")
    fg.add_argument("--no-git",  action="store_true", dest="no_git",
                    help="Disable git commit/push after gate pass")
    fg.add_argument("--force",   action="store_true", dest="force",
                    help="Allow overwriting an already-complete per-FR result "
                         "and ignore fr_id inconsistencies (operator escape hatch)")
    fg.set_defaults(func=cmd_finalize_gate)

    # run-env-check (project-aware environment readiness — inline LLM evaluation)
    rec = sub.add_parser(
        "run-env-check",
        help="Print project-aware environment evaluation prompt (reads SAD.md + SRS.md)",
    )
    rec.add_argument("--phase",   type=int, required=True, help="Current phase number")
    rec.add_argument("--project", default=".", help="Project root (default: .)")
    rec.add_argument("--fr-id",   default=None, help="FR ID (optional, for FR-scoped checks)")
    rec.add_argument("--force-reclassify", action="store_true",
                     help="Re-run the classification sub-agent even when "
                          ".methodology/env_contract.json is current. Use when the "
                          "environment's requirements changed without the SAD/SRS/"
                          "docker-compose text changing.")
    rec.set_defaults(func=cmd_run_env_check)

    # finalize-env-check (verify env_check_result.json)
    fec = sub.add_parser(
        "finalize-env-check",
        help="Verify env_check_result.json and report environment readiness",
    )
    fec.add_argument("--phase",   type=int, required=True, help="Current phase number")
    fec.add_argument("--project", default=".", help="Project root (default: .)")
    fec.add_argument("--fr-id",   default=None, help="FR ID (optional)")
    fec.set_defaults(func=cmd_finalize_env_check)

    # gate4-tag (create annotated git tag from gate4_result.json)
    g4t = sub.add_parser(
        "gate4-tag",
        help="Create annotated git tag for Gate 4 pass using composite score from gate4_result.json",
    )
    g4t.add_argument("--project", default=".", help="Project root (default: .)")
    g4t.set_defaults(func=cmd_gate4_tag)

    mts = sub.add_parser(
        "mutation-test-score",
        help="Run mutmut in a workdir and publish the score to .mutmut-cache "
             "(Bug #105: framework-owned path for the mutation_testing dimension).",
    )
    mts.add_argument("--project", default=".", help="Project root (default: .)")
    mts.set_defaults(func=cmd_mutation_test_score)
