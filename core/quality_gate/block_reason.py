"""Round 24 站1 — the single source of truth for WHY a gate blocked.

`harness_bridge.finalize_gate` raises `GateBlockedError` from ten distinct
sites. Nine of them attach a `details` dict whose key names the real cause:
`tool_score_fabrication` (an agent-claimed score the harness could not
reproduce by running the tool itself), `tool_evidence_missing`,
`infra_fail`, `malformed_gate_result`, `crg_independent_failed`,
`architecture_regression`, `da_waiver`. The tenth (the generic
`not _gate_passes` path) carries no details and blocks on the *result*
itself — a failing dimension, a non-zero `open_critical`, or
`quality_complete=False`.

Before this module, both consumers of a block event —
`cli/gate_cmds.py::_format_block_diagnostic` (which writes the agent-facing
diagnostic and `.methodology/last_block.md`) and
`core/lessons.py::record_gate_block` (cross-run failure memory) — each
carried its own copy of one filter:

    [d for d in result.dimensions if d.score is not None and d.score < d.threshold]

so both modelled exactly one cause: "a dimension is below threshold".
`details` was never read by either. Observed live in the run-all-by-workflow
P1-P8 validation run, `.methodology/last_block.md`:

    fr_id: FR-05 | rounds: 0 | open_critical: 1 | open_high: 0
    ## Failing Dimensions          <- empty
    ## Resume Commands             <- "re-run run-gate", nothing else

Five seconds later the same FR scored 100.0. The harness's own
anti-fabrication detection is its most important check, and its verdict was
invisible to the agent it was meant to constrain; the only action the agent
was told to take was to run the gate again.

`derive_block_reasons` is now that model, shared by both consumers. Adding a
new `raise GateBlockedError(..., details={"new_key": ...})` without adding
`new_key` here fails `tests/test_block_reason_registry.py` — the registry
completeness meta-test scans harness_bridge.py for detail keys passed either
by keyword OR positionally (the `da_waiver` site passes its dict as the third
positional argument; an AST scan that only reads `keywords` misses it, which
is how the 7th key was nearly lost while writing this module).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Remediation for a dimension that scored below its threshold. Moved here
# verbatim from cli/gate_cmds.py — a dimension hint IS a block remediation,
# and core must not import from cli.
DIMENSION_HINTS: dict[str, str] = {
    "linting":            "Run `ruff check . --fix` (or flake8); resolve all remaining lint errors",
    "type_safety":        "Run `mypy .`; add missing annotations and fix all type errors",
    "test_coverage":      "Run `pytest --cov` to find uncovered lines; add unit tests for each gap",
    "security":           "Fix OWASP-category issues; validate all inputs; remove eval/exec patterns",
    "secrets_scanning":   "Remove hard-coded secrets; move to env vars / vault; run `gitleaks detect`",
    "license_compliance": "Run `scancode --license` on the source tree and remove or relicense each non-compliant file; this dimension reads source files, not installed dependencies",
    "mutation_testing":   "Run `mutmut run`; add assertions that kill every surviving mutant",
    "architecture":       (
        "Two distinct failure modes — check tool_evidence to identify which applies: "
        "(1) CRG community issues: a community over 50 nodes is a god cluster — split it into "
        "focused subdirectories. Cohesion is reported, not scored (Round 113): do not add calls "
        "between files to move it. There is no waiver: Round 38 removed it because a waiver was "
        "read only by finalize-gate, while crg-arch-check (CI, every push from phase 3) never saw "
        "it. For workflow tooling counted as product code, list it in crg_excludes in "
        ".methodology/harness_config.json, which is committed and therefore applies to CI as well; "
        "(2) Import boundary violations: verify imports comply with SAD.md layer boundaries and fix violations."
    ),
    "readability":        "Add [FR-XX] docstrings with Citations:; split functions >30 lines",
    "error_handling":     (
        "CRG flow_coverage score: percent of call-chain flows with at least one specific error handler. "
        "Use `get_affected_flows` CRG tool to identify which flows lack handlers. "
        "Fix: add try/except with specific exception types (not bare `except:`) to I/O, "
        "network, and external service calls. Bare `except:` does NOT improve CRG score."
    ),
    "documentation":      "All public APIs need [FR-XX] docstrings with Citations: + line numbers",
    "performance":        "Profile with cProfile; fix N+1 queries; add caching where needed",
    # Round 50 站4d. The six below were added by later rounds with a scorer, a
    # threshold and a weight each, and no remediation — so every block on them
    # fell through to _DEFAULT_DIMENSION_HINT, and `core/lessons.py` copied
    # that sentence into the lesson file as its `Fix:` line. Measured on a
    # full P1-P8 run: 42 lesson files, 42 identical Fix lines, none naming
    # anything about the failure it was written for. The cross-run memory
    # Direction C built recorded forty-two times that something should be
    # reviewed. tests/test_block_reason_registry.py now holds this table
    # against every dimension the gate configs declare.
    "integration_coverage": (
        "Line coverage of the source tree measured by the INTEGRATION suite alone "
        "(03-development/tests/integration), not the unit suite. A low score means "
        "the integration tests exercise a narrow slice: add tests that drive real "
        "collaborations end to end — API in, storage out — rather than more unit "
        "tests, which do not count toward this dimension."
    ),
    "test_assertion_quality": (
        "Percent of test functions whose assertions can actually fail. Two lists "
        "in the ast-assertions output name the rest, and they are different "
        "defects. `zero_assert`: the test has no substantive assertion (or only "
        "`assert True`) — give it a real one or delete it. `neutralised`: the "
        "test asserts, and every assertion sits inside a `try` whose handler "
        "catches AssertionError/Exception and does not re-raise (or turns it "
        "into `pytest.skip`), so the verdict is discarded — remove the handler, "
        "or narrow it to the exception the test is genuinely tolerant of and "
        "re-raise the rest."
    ),
    "execute_verification_target": (
        "The project's own verification entry point (`make verify-system` or the "
        "equivalent declared in the SRS) must exit 0. This is pass/fail, not a "
        "percentage: read its output, fix what it reports. A missing target is "
        "the same failure as a failing one — the project declared it."
    ),
    "traceability": (
        "Framework-computed from the trace attestation: every FR reaches code and "
        "a test that RAN. A shortfall names specific FRs — a requirement whose "
        "witness was skipped is not verified (Round 46 站1). What is missing is "
        "the link, not the view: TRACEABILITY_MATRIX.md is re-rendered from that "
        "scan by advance-phase and hand-editing it changes nothing. Add the code "
        "or the test, check the FR id appears in a test title (`test_frNN_*`), "
        "and put any link the scan cannot see in "
        "`TRACEABILITY_MATRIX.overlay.yaml`."
    ),
    "architecture_constraints": (
        "The SAB's declared layer boundaries versus the imports actually present. "
        "Run import-linter to see which contract broke; fix the import, or amend "
        "the SAB if the new dependency is intended — a constraint the code "
        "outgrew is amended in SAD.md first, never silently."
    ),
    "adversarial_review": (
        "Framework-owned (Gate 3): the bug-hunt findings the project has not "
        "resolved. Each finding names a file and a line; close them by fixing the "
        "defect and recording the fix_commit in bug_hunt_report.json. Re-running "
        "the gate without changing code re-rolls the same judgement."
    ),
}

_DEFAULT_DIMENSION_HINT = "Review dimension-specific issues in SSI output"


@dataclass(frozen=True)
class BlockReason:
    """One reason a gate blocked, with the action that resolves it.

    `items` carries the concrete offenders (dimension names, violation
    strings) so the agent sees WHAT, not just WHICH CATEGORY.
    """

    kind: str
    headline: str
    remediation: str
    items: list[str] = field(default_factory=list)


# ── details-key registry ────────────────────────────────────────────────
# key -> (headline, remediation). Every `details` key raised anywhere in
# harness_bridge.py must appear here; tests/test_block_reason_registry.py
# enforces it in both directions.
#
# The remediation for `tool_score_fabrication` is the reason this whole
# module exists: the fix is NOT to re-run the gate. Re-running re-rolls the
# same agent judgement against the same code. The claimed score has to be
# made true, or the claim withdrawn.
_DETAIL_REGISTRY: dict[str, tuple[str, str]] = {
    "tool_score_fabrication": (
        "Claimed dimension score could not be reproduced by running the tool",
        "Do NOT re-run the gate — the score, not the run, is what failed. For each "
        "dimension listed: run the tool yourself, read its real output, and either "
        "fix the code until the tool agrees with the claimed score, or write the "
        "score the tool actually produced into the gate result file.",
    ),
    "fr_tests_red": (
        "This FR's own tests are failing in the harness's whole-suite run",
        "These tests may well pass when you run their file on its own — that is "
        "the usual shape, and it is what made this take 22 rounds on the project "
        "it was measured on. The harness runs the whole test directory, so a "
        "test that depends on state another test left behind fails there and "
        "nowhere else. Reproduce it the way the harness did: "
        "`python3 -m pytest <test dir> -q` over the WHOLE suite, not the single "
        "file. Then fix the dependency — an autouse fixture that resets the "
        "shared resource (database table, module-level cache, singleton flag) "
        "between tests. Do NOT add coverage tests, and do NOT delete or skip "
        "the failing tests.",
    ),
    "tool_evidence_missing": (
        "Dimension claims a passing score with no tool evidence attached",
        "Add `tool_evidence` (inline tool output) or `evidence_file` (path to the "
        "captured run) to each dimension listed in the gate result file, then re-run "
        "finalize-gate. A score with no evidence is not a measurement.",
    ),
    "dimension_absent": (
        "A dimension the gate config declares is missing from the result entirely",
        "The gate scores what its config declares — a dimension with no entry at "
        "all is not an N/A and not a zero, it is a gap in the evaluation. Add the "
        "named dimension to the gate result file with a real score and its tool "
        "evidence, then re-run finalize-gate. If its tool cannot run in this "
        "environment, record that outcome (the framework files it as infra_fail) "
        "rather than omitting the dimension.",
    ),
    "arch_contract_broken": (
        "The delivered tree breaks an import-linter contract the project declares",
        "Gate 1 requires every contract kept; the code changed since. The entry "
        "ends with lint-imports' own output, which names the contract and the "
        "import. Fix the import. If the dependency is intended, amend SAD.md "
        "and the contract together — never only the contract.",
    ),
    "arch_contract_coverage": (
        "An import-linter contract exists and does not reach every delivered module",
        "The entry lists modules this project ships that appear in no "
        "contract's source modules. `lint-imports` reports those contracts "
        "kept regardless of what these modules import, so the boundary is "
        "claimed and not enforced — the composition root importing the "
        "database driver directly is the usual shape. Add the named modules "
        "to the sources of a contract that actually constrains them, then "
        "re-run the gate. Two ways of clearing this are the wrong fix and "
        "the entry says so because both were taken: deleting the contracts "
        "(a project with no contract is not blocked here, but it has stopped "
        "claiming a boundary rather than started keeping one), and naming "
        "the root package so that everything beneath it counts as covered "
        "for the life of the project — a contract has to be one this gate "
        "could see fail.",
    ),
    "required_artifact_missing": (
        "A file the SAB declares this project must ship is not at the declared path",
        "Each entry names one path from the SAB's `required_artifacts` and says "
        "which of two things is true of it. Absent: the file is nowhere in the "
        "tree — deliver it, or drop the entry if it turned out not to be "
        "required. Delivered elsewhere: the file exists at the path the message "
        "gives, usually under `03-development/src/` because that is the tree "
        "the coverage scope measures — move it to the declared path, or correct "
        "the declaration. Both are one edit and both make the SAB more true; "
        "what is not available is leaving a declaration that the tree "
        "contradicts, which is how a spec's mandatory config files become free "
        "points for the dimensions they feed.",
    ),
    "dimension_not_measured": (
        "A dimension carries a score that is not a measurement of the delivered code",
        "Each entry names a dimension and why its number does not describe this "
        "tree. Two shapes. (1) A suite that replaces a module the SAB declares "
        "high-risk: an autouse fixture patches it away, so every dimension "
        "measured by running that suite is measuring the substitute. Remove the "
        "autouse replacement so the real module is exercised, or — if the module "
        "genuinely is not high-risk — stop declaring it in the SAB, which is a "
        "change to a claim rather than a way around the check. Per-test "
        "monkeypatching inside a test that says what it is isolating is not "
        "caught by this and never was; `autouse=True` is, because it silently "
        "applies to the whole file. (2) A score the framework re-ran the tool "
        "for and could not reproduce: fix the run so the two agree, or write "
        "the framework's number. Do NOT lower the threshold and do NOT delete "
        "the dimension — this is not a quality failure, it is the gate saying "
        "it has no measurement to judge.",
    ),
    "infra_fail": (
        "Dimension scored zero because its tool could not run (infrastructure, not quality)",
        "This is an environment failure, not a code defect — do NOT send it into a "
        "code-fix round. Install/repair the tool named in each entry, verify it runs "
        "standalone, then re-run run-gate so the dimension gets a real measurement.",
    ),
    "malformed_gate_result": (
        "The gate result file is structurally invalid",
        "The gate result file is truncated or violates its schema — re-run run-gate "
        "to regenerate it. Do not hand-edit it into shape; a hand-repaired file hides "
        "whichever step produced the broken one.",
    ),
    "crg_graph_incomplete": (
        "The architecture graph covers fewer files than the project delivers",
        "The score would be a score of a subset. Make each named file parseable by "
        "code-review-graph, or take it out of the delivered set (delete it, or "
        ".gitignore it if it is generated). Do NOT lower the architecture score to "
        "work around it — the framework owes the measurement, not the project. "
        "Full coverage is the normal outcome of a correct build, measured at "
        "exact parity on every project this rule was validated against.",
    ),
    "crg_independent_failed": (
        "The harness's independent CRG measurement failed to run",
        "The framework could not compute its own architecture number, so the agent's "
        "claim cannot be checked. Fix the CRG invocation error shown, then re-run "
        "finalize-gate. Treat a persistent failure as a harness defect "
        "(crash-triage --open-cr), not a project defect.",
    ),
    "architecture_regression": (
        "Architecture score regressed against the previous gate's baseline",
        "The code got structurally worse since the last exit gate. Compare against "
        "`.methodology/crg_baseline_p*.json`, undo the coupling that caused the drop, "
        "then re-run finalize-gate. Raising a waiver does not clear a regression.",
    ),
    "verify_target": (
        "`make verify-system` does not verify the delivered system",
        "Edit the `verify-system` recipe in the project Makefile. It must "
        "invoke the delivered entry point — the program a user would run "
        "(`python -m <your_package> …`, your console script, your service) — "
        "and that step must be able to fail: no `|| true`, no leading `-`, no "
        "`--exit-zero`. A target that chains `test lint coverage` re-runs "
        "dimensions this gate already scored and executes none of the system. "
        "Do NOT lower any dimension score to express this, and do not re-run "
        "the gate before editing the recipe — the recipe, not the run, is "
        "what failed.",
    ),
    "arch_constraint_unconfigured": (
        "A declared architecture constraint has an executor nobody switched on",
        "Each entry names a constraint from the SAB's `architecture_constraints`, "
        "the tool this framework ALREADY RUNS that can decide it, and the "
        "configuration that would let it. These are not constraints the "
        "framework cannot check — they are constraints it is running the "
        "checker for while the checker has been told to ignore them. Two "
        "shapes: an import-linter contract of the named type is missing from "
        ".importlinter / setup.cfg, or bandit test ids are listed under "
        "`skips`. Write the contract, or remove the ids from `skips`, then "
        "re-run the gate. Do NOT delete the constraint from the SAB to clear "
        "this — a constraint nothing can decide is recorded and never blocked, "
        "so deleting a declaration only makes the record less true. Do not "
        "lower any dimension score to express it either: the configuration, "
        "not the code, is what failed.",
    ),
    "stubbed_boundary_never_run": (
        "A boundary the test suite replaces is never executed for real",
        "Each entry names a function an `autouse` fixture monkeypatches away "
        "before every test in its file, so no test can observe it — and "
        "`make verify-system`, the only command run outside the suite's own "
        "configuration, does not execute it either. Two ways to clear it, "
        "either is accepted: stop replacing it (make the fixture opt-in, or "
        "give the tests a real dependency), or extend the verify-system recipe "
        "so it exercises that function against a real dependency. Adding "
        "another mock does not clear it — verify-system does not load "
        "conftest.py.",
    ),
    # Round 38 removed the `da_waiver` entry along with the raise site that
    # produced it. A waiver is now refused at collection time
    # (cli/gate_cmds.py::_collect_da_waivers) and never reaches finalize_gate,
    # so an entry here would be a remediation with no cause — the dead-registry
    # shape Round 36 spent a round unwinding.
}


def _unknown_detail_reason(key: str, value: Any) -> BlockReason:
    """A details key with no registry entry still has to reach the agent.

    Deliberately not an exception: this runs on the BLOCKED path, and turning
    a gate block into a harness crash strictly reduces what the agent can act
    on. The registry gap is caught at test time by
    tests/test_block_reason_registry.py instead.
    """
    return BlockReason(
        kind=key,
        headline=f"Gate blocked by `{key}` (no remediation registered for this cause)",
        remediation=(
            "This is a harness defect: harness_bridge raised a block reason that "
            "core/quality_gate/block_reason.py does not know how to explain. The raw "
            "detail is printed above — act on it directly, and file the gap with "
            "`harness_cli.py crash-triage --open-cr`."
        ),
        items=_as_items(value),
    )


def _as_items(value: Any) -> list[str]:
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value]
    if isinstance(value, dict):
        return [f"{k}: {v}" for k, v in value.items()]
    if value is None:
        return []
    return [str(value)]


def derive_block_reasons(
    gate_num: int,
    result: Any,
    details: dict | None = None,
) -> list[BlockReason]:
    """Every reason this gate blocked, most specific first.

    `result` is duck-typed (a harness_bridge.GateResult) so core does not
    import the bridge. Order: `details` causes, then failing dimensions, then
    the result-level fallback (`open_critical` / `open_high` /
    `quality_complete`) — the last of which fires for the one raise site that
    carries no details at all and can block with every dimension passing.
    """
    reasons: list[BlockReason] = []

    for key, value in (details or {}).items():
        entry = _DETAIL_REGISTRY.get(key)
        if entry is None:
            reasons.append(_unknown_detail_reason(key, value))
            continue
        headline, remediation = entry
        reasons.append(BlockReason(
            kind=key, headline=headline, remediation=remediation, items=_as_items(value),
        ))

    failing = [
        d for d in (getattr(result, "dimensions", None) or [])
        if getattr(d, "score", None) is not None
        and d.score < getattr(d, "threshold", 0)
    ]
    for dim in failing:
        gap = dim.threshold - dim.score
        reasons.append(BlockReason(
            kind="dimension_below_threshold",
            headline=f"{dim.name} scored {dim.score:.1f}, needs {dim.threshold:.1f} (gap {gap:.1f})",
            remediation=DIMENSION_HINTS.get(dim.name, _DEFAULT_DIMENSION_HINT),
            items=[dim.name],
        ))

    if not reasons:
        reasons.extend(_result_level_reasons(gate_num, result))

    return reasons


def _result_level_reasons(gate_num: int, result: Any) -> list[BlockReason]:
    """Fallback for the detail-less raise site: what in the result blocked it.

    Without this, a gate that blocks on `open_critical > 0` with every
    dimension passing renders an empty failure list — the exact shape observed
    in run-all-by-workflow's last_block.md.
    """
    reasons: list[BlockReason] = []
    open_critical = int(getattr(result, "open_critical", 0) or 0)
    open_high = int(getattr(result, "open_high", 0) or 0)

    if open_critical:
        reasons.append(BlockReason(
            kind="open_critical_findings",
            headline=f"{open_critical} unresolved CRITICAL finding(s)",
            remediation=(
                "Every dimension passed its threshold — what blocks the gate is the "
                "open CRITICAL findings recorded in the gate result file "
                "(`.sessi-work/gate{n}_result.json`, `findings` / `issues`). Resolve each "
                "one and mark it resolved there, then re-run finalize-gate. There is "
                "nothing to fix in the dimension scores.".replace("{n}", str(gate_num))
            ),
            items=[f"open_critical={open_critical}"],
        ))
    if open_high:
        reasons.append(BlockReason(
            kind="open_high_findings",
            headline=f"{open_high} unresolved HIGH finding(s)",
            remediation=(
                "Resolve the open HIGH findings in the gate result file "
                "(`.sessi-work/gate{n}_result.json`) and mark them resolved, then re-run "
                "finalize-gate.".replace("{n}", str(gate_num))
            ),
            items=[f"open_high={open_high}"],
        ))

    if not reasons:
        score = getattr(result, "score", None)
        score_txt = f"{score:.1f}" if isinstance(score, (int, float)) else "unknown"
        reasons.append(BlockReason(
            kind="composite_below_gate",
            headline=f"Composite score {score_txt} is below this gate's score gate",
            remediation=(
                "No single dimension failed and there are no open findings — the "
                "weighted composite itself is short. Raise the lowest-weighted passing "
                "dimensions (see the passing list in the diagnostic) and re-run "
                "finalize-gate."
            ),
            items=[f"composite={score_txt}"],
        ))
    return reasons


def write_block_json(project: Any, *, gate_num: int, phase: int, fr_id: "str | None",
                     result: Any, reasons: "list[BlockReason]") -> None:
    """Persist a BLOCKED event's reasons as data, beside last_block.md.

    last_block.md is for reading; this is for `write-deferred-fixes`, which
    must not re-derive from prose which items are open (an agent recording
    them wrote two passing checks as open on taskq-retry's Gate 3).

    Only an exit gate's block is recorded here: the one reader asks for an
    exit gate's, and a per-FR Gate 1 block between that gate's rounds would
    otherwise overwrite it with a record nobody reads.
    """
    import json
    from pathlib import Path

    from core.utils.timefmt import utc_now_iso

    if fr_id:
        return
    doc = {
        "gate": gate_num, "phase": phase, "fr_id": fr_id, "generated": utc_now_iso(),
        "score": getattr(result, "score", None), "rounds": getattr(result, "rounds_used", None),
        "reasons": [{"kind": r.kind, "headline": r.headline, "items": list(r.items),
                     "remediation": r.remediation} for r in reasons],
    }
    out = Path(project) / ".methodology" / "last_block.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
