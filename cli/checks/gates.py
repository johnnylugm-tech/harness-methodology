"""check commands: the gate's own verdict, and the two checks it calls.

Split out of cli/check_cmds.py in R49-B. `cmd_verify_gate` calls
`cmd_crg_arch_check` and `cmd_spec_coverage_check` directly, so the three
travel together — a family boundary drawn between a caller and its callee is
a boundary that will be crossed on every change.

`cmd_verify_ci` joins them because it answers the same shape of question about
a different judge: Round 37 put CI's verdict inside the framework's field of
view, and this is the command that reads it.
"""

from __future__ import annotations

import argparse
import json
import subprocess  # nosec B404
import sys
from pathlib import Path

from core.quality_gate.spec_coverage import _run_spec_coverage_check
from core.state_io import load_state

def cmd_undelivered_tests(args: argparse.Namespace) -> int:
    """List the declared tests with no passing result; exit 1 when any remain.

    Round 114 站5. `--non-fr` narrows to the rows no FR declares — the ones
    Phase 4 writes and `advance-phase --completed 4` asks for. `--json`
    prints the rows for a caller that parses them.

    Round 118 站6. `--kind` splits the rows by who can deliver them:
    `unwritten` (absent, never collected) is a test to write; `failing` (it
    ran and did not pass) is a product that misses its row. The P4 step sent
    both to a writer that may not edit source, so a failing row never
    converged — taskq-retry halted on six real product defects.
    """
    import json as _json

    from core.quality_gate.spec_coverage import UNWRITTEN_OUTCOMES, undelivered_declared_tests

    rows = undelivered_declared_tests(Path(args.project), non_fr=args.non_fr)
    if getattr(args, "kind", None):
        rows = [r for r in rows
                if (r.get("why", "absent") in UNWRITTEN_OUTCOMES) == (args.kind == "unwritten")]
    if args.json:
        print(_json.dumps(rows, ensure_ascii=False))
    else:
        scope = "outside every FR's rows " if args.non_fr else ""
        print(f"[undelivered-tests] {len(rows)} declared test(s) {scope}with no passing result")
        for row in rows:
            print(f"  - {row['test_fn']}  [{row.get('why', 'absent')}]  (section: {row.get('fr_id')})")
    return 1 if rows else 0


def cmd_spec_coverage_check(args: argparse.Namespace) -> int:
    """Spec Coverage Check — compare TEST_SPEC.md items against actual test files.

    Validates that every named test case declared in the P2 TEST_SPEC.md artifact
    has been implemented as a real test function in tests/.
    """
    project = Path(args.project).resolve()
    threshold = getattr(args, "threshold", 80.0)
    fr_id = getattr(args, "fr_id", None)
    code, _ = _run_spec_coverage_check(
        project, threshold, fr_id=fr_id, verbose=True,
        gate1_passed_only=getattr(args, "gate1_passed_only", False))
    if getattr(args, "suite_must_pass", False):
        # Coverage of the declared names is a ratio, and a suite that cannot be
        # collected degrades it to presence-only: with two red tests, and with an
        # import error in one file, the shipped CI job was green (taskq-retry copy).
        from core.quality_gate.phase_truth_verifier import PhaseTruthVerifier

        passed, _score, details = PhaseTruthVerifier(str(project), 4).check_pytest()
        print(f"[spec-coverage] product test suite: {'PASS' if passed else 'FAIL'} — {details}")
        if not passed:
            from core.quality_gate.test_suite_run import run_suite

            for line in run_suite(project).red_messages:  # the memoised run above
                print(f"  [red] {line}")
            return code or 1
    return code


def cmd_gate_covers(args: argparse.Namespace) -> int:
    """Exit 0 when the source and tests are still what the gate's PASS measured.

    With --released, exit 2 when they are but no release tag holds that PASS: a
    run that stopped between the PASS and its tag still owes the tag.
    """
    from core.quality_gate.gate1_evidence import moved_since_gate_pass

    if args.released and args.gate != 4:
        print(f"[gate-covers] --released asks for a release tag; Gate {args.gate} makes none, only Gate 4 does",
              file=sys.stderr)
        return 1
    project = Path(args.project).resolve()
    sha, moved = moved_since_gate_pass(project, args.gate)
    if sha and not moved:
        if args.released and not subprocess.run(  # nosec B603 B607
                ["git", "-C", str(project), "tag", "--list", "harness-v4-*", "--contains", sha],
                capture_output=True, text=True).stdout.strip():
            print(f"[gate-covers] Gate {args.gate} PASS at {sha[:9]} has no release tag")
            return 2
        print(f"[gate-covers] Gate {args.gate} PASS at {sha[:9]} covers the current source and tests")
        return 0
    print("[gate-covers] " + (f"{len(moved)} source/test file(s) changed since Gate {args.gate} "
                               f"PASS at {sha[:9]}: {', '.join(moved[:10])}" if sha else
                               f"no standing Gate {args.gate} PASS"))
    return 1


def cmd_verify_gate(args: argparse.Namespace) -> int:
    """Run a gate's three verification checks and write the verdict down.

    Round 38 站4. The workflow used to ask an agent for three exit codes
    (`last_gate_ok`, `d4_rc`, `crg_rc`), AND them together, and keep nothing.
    A full-text search of taskq-renew's `.methodology/` for `crg_rc` after a
    complete P1-P8 run returns zero hits — so when its P6 recorded a baseline
    of 77.8 against a floor of 80 while gate4-verify passed on round one,
    nothing survived that could say which of the two was wrong.

    The three checks are unchanged; what changes is who runs them and what is
    left behind. The workflow now transcribes one number instead of three, and
    that number has a ledger entry behind it carrying the tree it was measured
    on — which `advance-phase` then re-derives before letting the phase through.
    """
    project = Path(args.project).resolve()
    gate = int(args.gate)
    phase = int(args.phase)

    _lg = load_state(project, lenient=True).get("last_gate")
    last_gate_ok = isinstance(_lg, int) and _lg >= gate
    print(f"[verify-gate] last_gate={_lg!r} (need >= {gate}): "
          f"{'OK' if last_gate_ok else 'NOT YET'}")

    spec_rc = cmd_spec_coverage_check(argparse.Namespace(
        project=str(project), threshold=args.spec_threshold, fr_id=None))
    print(f"[verify-gate] spec-coverage-check rc={spec_rc}")

    crg_rc = cmd_crg_arch_check(argparse.Namespace(
        project=str(project), threshold=None, baseline=None,
        drift_threshold=args.drift_threshold))
    print(f"[verify-gate] crg-arch-check rc={crg_rc}")

    checks = {"last_gate_ok": last_gate_ok,
              "spec_coverage_rc": spec_rc, "crg_rc": crg_rc}
    ok = last_gate_ok and spec_rc == 0 and crg_rc == 0

    from cli.exit_codes import EX_GATE_VERIFY_FAILED, EX_OK
    from core.quality_gate.gate_verify import FAIL, PASS, record_verdict
    record = record_verdict(project, gate=gate, phase=phase, checks=checks,
                            verdict=PASS if ok else FAIL)
    print(f"[verify-gate] recorded {record['verdict']} for gate {gate} "
          f"on tree {record['delivered_tree_sha256'][:12]} "
          f"→ .methodology/gate_verify.jsonl")
    if ok:
        return EX_OK
    print(f"[BLOCKED] Gate {gate} verification failed: {checks}")
    print("  Fix the failing check above, then re-run this command. "
          "advance-phase will not accept a phase whose exit gate has no "
          "matching PASS for the current tree.")
    return EX_GATE_VERIFY_FAILED


def cmd_install_project_deps(args: argparse.Namespace) -> int:
    """Install what the project declares, so CI measures the suite it ships."""
    from harness.env_repair import install_project_dependencies
    from harness.toolchains import get_project_language

    project = Path(args.project).resolve()
    language = get_project_language(project)
    if language != "python":
        print(f"[install-project-deps] not applicable: project language is {language}")
        return 0
    outcome = install_project_dependencies(project, language=language, scaffold_missing=False)
    if not outcome.ok:
        print(f"[install-project-deps] FAILED: {outcome.blocked_reason}")
        return 1
    if outcome.installed:
        print(f"[install-project-deps] installed from {outcome.manifest}")
    else:
        print("[install-project-deps] nothing to install: the project declares no manifest")
    return 0


def cmd_install_isolated_tools(args: argparse.Namespace) -> int:
    """Build the venvs of tools that cannot share the project's interpreter.

    Run by CI before anything that needs semgrep, and by bootstrap/env-repair
    locally. Idempotent: an environment already built from the pinned spec is
    left alone. Each one is then probed through the same scoped environment the
    gate will use, so "installed" means "runs", not "pip exited 0".
    """
    from core.utils import isolated_tools
    from harness.toolchains import bootstrap
    from harness.toolchains.registry import TOOL_SPECS
    from harness.tool_checks import run_spec_check

    project = Path(args.project).resolve()
    failed = False
    for package in bootstrap.isolated_packages():
        spec_str = bootstrap.pinned_spec(package)
        try:
            bin_path = isolated_tools.ensure(package, spec_str)
        except isolated_tools.IsolatedInstallError as exc:
            print(f"[install-isolated-tools] FAILED {spec_str}: {exc}")
            failed = True
            continue
        probes = [TOOL_SPECS[t] for t in bootstrap.tools_for_step("isolated")
                  if bootstrap.isolated_package_for_tool(t) == package]
        broken = [s.tool_id for s in probes
                  if not run_spec_check(s, cwd=str(project))]
        if broken:
            print(f"[install-isolated-tools] FAILED {spec_str}: installed at {bin_path} "
                  f"but {', '.join(broken)} does not run")
            failed = True
            continue
        print(f"[install-isolated-tools] {spec_str} ready at {bin_path}")
    return 1 if failed else 0


def cmd_infra_commit_check(args: argparse.Namespace) -> int:
    """Exit 0 when the paths on stdin are only the framework's infrastructure.

    Round 115 站3. The git hooks hand over what the commit (or push) changes
    — they own the git plumbing, including the commit's own index — and this
    answers from `is_infrastructure_change`, the one definition. A subject
    line is not consulted. The hooks act only on the printed `INFRA`, so a CLI
    that did not run — or ran something else — never reads as a yes.
    """
    from core.quality_gate.submodule_pin import is_infrastructure_change

    if is_infrastructure_change(sys.stdin.read().splitlines()):
        print("INFRA")
        return 0
    print("NOT-INFRA")
    return 1


def cmd_verify_ci(args: argparse.Namespace) -> int:
    """Read back what the push produced, and refuse to call red green.

    Round 37. taskq-renew pushed 52 times, 48 of them onto a red build, and
    nothing in the framework ever asked GitHub what happened — the pipeline
    kept declaring PASS through Phase 9. `push succeeded` and `the build is
    green` are two propositions; this enforces the second.

    An unobtainable verdict exits EX_CI_VERDICT_UNAVAILABLE, never 0: no gh,
    no network, or a run that has not appeared yet is INFRA, not a pass.
    """
    from core.ci_verdict import await_ci_verdict, render_block_message
    from cli.exit_codes import EX_CI_RED, EX_CI_VERDICT_UNAVAILABLE, EX_OK

    from cli._shared import head_sha

    project = Path(args.project).resolve()
    sha = getattr(args, "sha", None) or head_sha(project)
    verdict = await_ci_verdict(
        project, sha,
        wait_seconds=int(getattr(args, "wait", 0) or 0),
        runner=getattr(args, "runner", None),
    )

    if verdict.status == "green":
        print(f"[verify-ci] OK: {verdict.detail}")
        return EX_OK
    if verdict.status == "red":
        for line in render_block_message(verdict, sha):
            print(line)
        return EX_CI_RED
    print(f"[verify-ci] INFRA_BLOCKED: {verdict.detail}")
    print("  A verdict that could not be obtained is not a green verdict.")
    return EX_CI_VERDICT_UNAVAILABLE


def cmd_crg_arch_check(args: argparse.Namespace) -> int:
    """Non-interactive CRG architecture gate for CI (deterministic, no LLM).

    Builds/refreshes the graph and computes the architecture score via
    crg_independent — the same gate-blocking score used at finalize_gate, but
    runnable in CI because it needs no interactive session. Hard-fails (exit 1)
    when the score drops below --threshold, or (with --baseline) when structural
    drift vs that baseline reaches --drift-threshold. This closes the audit gap
    where CRG never ran in CI (architecture scoring was local-only).
    """
    project = Path(args.project).resolve()
    # Round 60 站2: the `crg_architecture` flag used to turn this absolute
    # floor into an unconditional pass. The flag is retired — CI's
    # architecture floor applies to every project, and a CRG that cannot
    # analyse the tree is an INFRA block with a repair route (Round 44 站3's
    # graph-coverage refusal), not a score nobody took.
    work_dir = project / ".sessi-work"
    try:
        from harness.crg_independent import graph_coverage_gap, run_independent_crg
        metrics = run_independent_crg(str(project), str(work_dir))
    except Exception as exc:  # CrgIndependentError / import → CRG is mandatory, block
        print(f"[crg-arch-check] BLOCKED: CRG architecture score unavailable: {exc}")
        return 1

    unparsed = graph_coverage_gap(metrics)
    if unparsed:  # finalize-gate refuses the same graph (Round 44 站3)
        print(f"[crg-arch-check] BLOCKED: the graph does not cover {len(unparsed)} delivered file(s), "
              f"so no score covers this tree: {', '.join(unparsed[:10])}")
        return 1

    arch = metrics.get("architecture_score")
    if arch is None:
        arch = (metrics.get("community_cohesion") or {}).get("score") or 0.0
    # Round 38: the floor comes from the gate config that scores against it,
    # resolved through the project's phase. `--threshold` is an explicit
    # override for ad-hoc probing only — no caller passes it, so there is one
    # number and one place it lives.
    threshold = getattr(args, "threshold", None)
    if threshold is None:
        from core.quality_gate.crg_baseline import floor_for_phase
        _pv = load_state(project, lenient=True).get("current_phase")
        _phase = _pv if isinstance(_pv, int) else None
        threshold = floor_for_phase(_phase)
        _src = f"phase {_phase}" if _phase is not None else "phase unreadable"
        print(f"[crg-arch-check] floor {threshold:.0f} from gate config ({_src})")
    print(f"[crg-arch-check] architecture_score={arch:.1f} (threshold {threshold:.0f})")
    if arch < threshold:
        print(f"[crg-arch-check] FAIL: architecture {arch:.1f} < {threshold:.0f}")
        return 1

    baseline = getattr(args, "baseline", None)
    if baseline is None:
        _default = project / ".methodology" / "crg_baseline_p4.json"
        baseline = str(_default) if _default.is_file() else None
    if baseline:
        bp = Path(baseline)
        if bp.is_file():
            try:
                from harness.ssi.scripts.crg_analysis import structural_drift
                _bl = json.loads(bp.read_text(encoding="utf-8"))
                _measured = structural_drift(_bl, metrics)
                drift = _measured["drift"]
                dthr = getattr(args, "drift_threshold", 0.4)
                if drift is None:
                    print(f"[crg-arch-check] drift vs {bp.name}: not measurable — "
                          f"the two share no component "
                          f"(absent: {', '.join(_measured['absent'])})")
                else:
                    # Round 111 站F3: the weight is printed beside the number
                    # because a FAIL at 0.22 means something different when 40%
                    # of the weight was measurable than when all of it was.
                    print(f"[crg-arch-check] drift vs {bp.name}: {drift:.2f} "
                          f"(threshold {dthr:.2f}, measured over "
                          f"{_measured['weight_covered']:.1f} of "
                          f"{_measured['weight_total']:.1f} weight)")
                    if drift >= dthr:
                        print(f"[crg-arch-check] FAIL: architecture regression drift {drift:.2f} >= {dthr:.2f}")
                        return 1
            except Exception as exc:
                print(f"[crg-arch-check] WARN: drift check skipped — {exc}")
        else:
            print(f"[crg-arch-check] INFO: baseline {bp} not found — drift check skipped")
    print("[crg-arch-check] OK")
    return 0


def cmd_check_constraint_config(args: argparse.Namespace) -> int:
    """Is every declared architecture constraint's checker configured?

    The question `advance-phase --completed 2` asks before it will close Phase
    2 (Round 105 站1b, exit 48), asked through the same function so the P2 SAB
    step can verify the `.importlinter` it writes before Peer Review instead of
    the advance step being the first to find it missing.
    """
    from cli.advance_prechecks import _precheck_declared_constraints_are_configured

    rc = _precheck_declared_constraints_are_configured(2, Path(args.project).resolve())
    if rc:
        # The writing rules live beside the check, not in the workflow prompt
        # (run-all.js sits at its byte ratchet), and they are this parser's:
        # core/quality_gate/import_contracts.read_import_contracts.
        print("  How a contract matches a typed constraint "
              "(one [importlinter:contract:<id>] per constraint):\n"
              "    name = <contract_name>; type = <contract_type>\n"
              "    layers: `layers =` one module per line, top layer first\n"
              "    independence: `modules =`; forbidden: `source_modules =` + "
              "`forbidden_modules =`\n"
              "    [importlinter]: `root_package =`, plus "
              "`include_external_packages = True` if a forbidden module is third-party\n"
              "    no `containers`, `pkg.*` wildcards or `|`/`:` layer grammar — "
              "they cannot be decided and never match")
        return rc
    print("[check-constraint-config] OK")
    return 0


def cmd_write_deferred_fixes(args: argparse.Namespace) -> int:
    """Write .methodology/deferred_fixes.md for a gate that exhausted its rounds.

    Every open `- [ ]` item comes from a record the framework wrote itself:
    finalize-gate's block reasons for THIS gate (last_block.json) and
    verify-gate's last checks for it (gate_verify.jsonl). A check that passed
    is listed without a checkbox, because advance-phase treats every open item
    as debt; one that was never measured stays open (no measurement is not a pass).
    """
    from datetime import date

    project = Path(args.project).resolve()
    meth = project / ".methodology"
    gate = args.gate
    block = None
    try:
        doc = json.loads((meth / "last_block.json").read_text(encoding="utf-8"))
        if (isinstance(doc, dict) and doc.get("gate") == gate and doc.get("phase") == args.phase
                and not doc.get("fr_id")):
            block = doc
    except (OSError, json.JSONDecodeError):
        pass
    from core.quality_gate.gate_verify import read_verdicts

    # The ledger's one reader: a corrupt line makes the whole ledger unusable,
    # as it does for advance-phase, and the open item says so.
    rows, ledger_err = read_verdicts(project)
    mine = [r for r in rows if r.get("gate") == gate]
    checks: dict = (mine[-1].get("checks") or {}) if mine else {}

    opened: list[str] = []
    if block and block.get("reasons"):
        for r in block["reasons"]:
            items = "; ".join(str(i) for i in r.get("items") or [])
            opened.append(f"- [ ] **{r.get('kind')}** — {r.get('headline')}"
                          + (f" ({items})" if items else "") + f". Fix: {r.get('remediation')}")
    else:
        opened.append(f"- [ ] **gate{gate}-unrecorded** — Gate {gate} did not PASS and there are no recorded block "
                      f"reasons for it (.methodology/last_block.json is missing or names another gate or phase); "
                      f"see .methodology/gate_verify.jsonl")
    info: list[str] = []
    for name, key, need in (("D4 spec-coverage", "spec_coverage_rc", f">= {args.d4_threshold}%"),
                            ("CRG architecture", "crg_rc", "architecture score >= 80")):
        rc = checks.get(key)
        if rc is None:
            opened.append(f"- [ ] **{name}** — not measured by verify-gate for Gate {gate} (required: {need})"
                          + (f"; {ledger_err}" if ledger_err else ""))
        elif rc != 0:
            opened.append(f"- [ ] **{name}** — verify-gate rc={rc} (required: {need})")
        else:
            info.append(f"- {name}: verify-gate rc=0 — passing ({need}), nothing to fix")

    score = block.get("score") if block else None
    lines = [f"# Gate {gate} — deferred fixes", "",
             f"Date: {date.today().isoformat()} | Gate {gate} did not PASS in its rounds"
             + (f" | last composite score: {score}" if score is not None else ""), "",
             "## Open items", "", *opened, ""]
    if info:
        lines += ["## Informational (passing, no checkbox)", "", *info, ""]
    lines += [f"Next step: Resolve every item → re-run Phase {args.phase} Gate {gate} → advance-phase", ""]
    meth.mkdir(parents=True, exist_ok=True)
    (meth / "deferred_fixes.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"[write-deferred-fixes] {len(opened)} open item(s) → .methodology/deferred_fixes.md")
    return 0


def register(sub) -> None:
    """Wire the gate/CI subcommands onto the main subparser action.

    R49-B 站3: a command's flags now live beside its body, so adding one
    touches this file and nothing else. Moved verbatim out of
    cli/check_cmds.py's 295-line register().
    """
    # spec-coverage-check (D4 unified — TEST_SPEC.md → tests/, single source of truth)
    scc = sub.add_parser(
        "spec-coverage-check",
        help="D4 unified: compare TEST_SPEC.md items against actual test implementations",
    )
    scc.add_argument("--project", default=".", help="Project root (default: .)")
    scc.add_argument("--threshold", type=float, default=80.0,
                     help="Minimum spec coverage percentage (default: 80.0)")
    scc.add_argument("--fr-id", default=None, dest="fr_id",
                     help="Check only a specific FR (e.g. FR-03)")
    scc.add_argument("--suite-must-pass", action="store_true", dest="suite_must_pass",
                     help="Also exit 1 when the product's own test suite is not green")
    scc.add_argument("--gate1-passed-only", action="store_true", dest="gate1_passed_only",
                     help="While some FR has no Gate 1 PASS, score only the FRs that do "
                          "(Phase 3 pushes while FRs are still being built)")
    scc.set_defaults(func=cmd_spec_coverage_check)

    gc = sub.add_parser("gate-covers",
                        help="Exit 0 when no source or test file changed since the gate's PASS commit")
    gc.add_argument("--project", default=".")
    gc.add_argument("--gate", type=int, required=True, choices=[2, 3, 4])
    gc.add_argument("--released", action="store_true", help="Gate 4 only: exit 2 when no release tag holds the PASS")
    gc.set_defaults(func=cmd_gate_covers)

    # undelivered-tests (Round 114 站5 — the Phase 4 step and its deadline)
    udt = sub.add_parser(
        "undelivered-tests",
        help="List the TEST_SPEC.md declared tests with no passing result (exit 1 if any)",
    )
    udt.add_argument("--project", default=".", help="Project root (default: .)")
    udt.add_argument("--non-fr", action="store_true", dest="non_fr",
                     help="Only rows no FR declares (NFR sections, the deferred table)")
    udt.add_argument("--json", action="store_true", help="Print the rows as JSON")
    udt.add_argument("--kind", choices=("unwritten", "failing"), default=None,
                     help="unwritten: absent or never collected; failing: ran and did not pass")
    udt.set_defaults(func=cmd_undelivered_tests)

    # crg-arch-check (CI: non-interactive deterministic CRG architecture gate)
    cac = sub.add_parser(
        "crg-arch-check",
        help="Non-interactive CRG architecture gate (CI): independent score + drift regression",
    )
    cac.add_argument("--project", default=".", help="Project root (default: .)")
    cac.add_argument("--threshold", type=float, default=None,
                     help="Override the architecture floor. Omit it — the "
                          "default is resolved from the project's phase via "
                          "harness/gate_configs/, the only place the number "
                          "lives (Round 38).")
    cac.add_argument("--baseline", default=None,
                     help="Prior crg_baseline_pN.json for drift regression check")
    cac.add_argument("--drift-threshold", type=float, default=0.4,
                     help="Maximum structural drift vs baseline (default: 0.4)")
    cac.set_defaults(func=cmd_crg_arch_check)

    # check-constraint-config (advance-phase 2's exit-48 question, asked early)
    ccc = sub.add_parser(
        "check-constraint-config",
        help="P2: every SAB architecture constraint a framework-run tool decides "
             "has that tool configured (exit 48 otherwise, as advance-phase)",
    )
    ccc.add_argument("--project", default=".", help="Project root (default: .)")
    ccc.set_defaults(func=cmd_check_constraint_config)

    ipd = sub.add_parser(
        "install-project-deps",
        help="Install the dependencies the project's own manifest declares (CI); "
             "never scaffolds one",
    )
    ipd.add_argument("--project", default=".", help="Project root (default: .)")
    ipd.set_defaults(func=cmd_install_project_deps)

    # install-isolated-tools (tools whose dependencies contradict the project's)
    iit = sub.add_parser(
        "install-isolated-tools",
        help="Build the isolated venvs (semgrep) the gate runs those tools from; "
             "never touches the project's interpreter",
    )
    iit.add_argument("--project", default=".", help="Project root (default: .)")
    iit.set_defaults(func=cmd_install_isolated_tools)

    ici = sub.add_parser(
        "infra-commit-check",
        help="Exit 0 if the changed paths on stdin are only the harness gitlink / CI workflow",
    )
    ici.set_defaults(func=cmd_infra_commit_check)

    # verify-ci (Round 37: read back what the push produced)
    vci = sub.add_parser(
        "verify-ci",
        help="Read GitHub Actions' verdict for a pushed commit; red blocks, unobtainable is INFRA",
    )
    vci.add_argument("--project", default=".", help="Project root (default: .)")
    vci.add_argument("--sha", default=None,
                     help="Commit to ask about (default: HEAD)")
    vci.add_argument("--wait", type=int, default=0,
                     help="Seconds to wait for CI to report (default: 0 — ask once)")
    vci.set_defaults(func=cmd_verify_ci)

    # verify-gate (Round 38: run the gate's three checks and write the verdict down)
    vg = sub.add_parser(
        "verify-gate",
        help="Run a gate's verification checks and append the verdict (with the "
             "tree digest it was measured on) to .methodology/gate_verify.jsonl",
    )
    vg.add_argument("--project", default=".", help="Project root (default: .)")
    vg.add_argument("--gate", type=int, required=True, help="Gate number (2/3/4)")
    vg.add_argument("--phase", type=int, required=True, help="Phase being exited")
    vg.add_argument("--spec-threshold", type=float, required=True,
                    dest="spec_threshold",
                    help="Minimum spec-coverage percentage for this gate")
    vg.add_argument("--drift-threshold", type=float, default=0.4,
                    dest="drift_threshold",
                    help="Maximum CRG structural drift vs the P4 baseline")
    vg.set_defaults(func=cmd_verify_gate)

    wdf = sub.add_parser(
        "write-deferred-fixes",
        help="Write .methodology/deferred_fixes.md from the gate's recorded block reasons and verify checks",
    )
    wdf.add_argument("--project", default=".", help="Project root (default: .)")
    wdf.add_argument("--gate", type=int, required=True, help="Gate number (2/3/4)")
    wdf.add_argument("--phase", type=int, required=True, help="Phase being exited")
    wdf.add_argument("--d4-threshold", type=float, required=True, dest="d4_threshold",
                     help="Spec-coverage threshold for this gate (named in the D4 item)")
    wdf.set_defaults(func=cmd_write_deferred_fixes)
