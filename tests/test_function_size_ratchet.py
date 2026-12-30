"""Function length ratchet — the long ones are named, and may only shrink.

Round 80 站6. This repo guards file growth (tests/test_file_size_ratchet.py),
implementation-detail mocking (tests/test_patch_discipline.py), unlogged broad
excepts (tests/test_exception_swallow_ratchet.py), source-reading tests
(tests/test_source_reading_discipline.py) and unreaped subprocess spawns
(tests/test_subprocess_group.py). Nothing could see a function.

MEASURED at dff609e6, over the same five directories the file ratchet scans:

    harness/harness_bridge.py::HarnessBridge.finalize_gate     1150 lines
    cli/fr_cmds.py::cmd_run_fr_step                             940
    cli/phase_cmds.py::cmd_advance_phase                        845
    cli/phase_cmds.py::_advance_prechecks                       818
    cli/gate_cmds.py::_cmd_finalize_gate_impl                   606

and the churn sits exactly there. Meanwhile the file ratchet's ceilings were
raised 298 times and lowered 5 — `harness_bridge.py` alone 56 times — because
raising a ceiling is what you do when the thing that grew is a function and
nothing is asking about functions.

THE CHURN NUMBERS THIS PARAGRAPH USED TO CARRY WERE MEASURED WITH A BLIND RULER

Round 80 wrote "94 hunks landed in `cmd_advance_phase`, 81 in
`_run_harness_cross_validation`, 51 in `_advance_prechecks`" and stopped there,
because those were the three largest counts a hunk-header scan could produce.
It could not produce a fourth: without `.gitattributes`, git's default diff
driver matches a definition starting in column 0, so all 11442 hunk headers in
this repo's history named a top-level `def` or a `class` and **not one of them
named a method** — 626 methods in 175 classes, invisible. Round 81 站1 set
`*.py diff=python`; re-measured over the same five directories:

    155  harness/harness_bridge.py::finalize_gate      <- rank 1, previously 0
    102  scripts/generate_full_plan.py::generate_phase4_tasks
     94  cli/phase_cmds.py::cmd_advance_phase
     87  core/agent_spawner.py::AgentSpawner.spawn     <- previously 0
     ...
     52  cli/phase_cmds.py::_advance_prechecks

The entry at the top of the size list above is also the most-edited function in
the repository, and the old ruler scored it zero. The claim was not wrong; it
was three names short of its own strongest case. Eight of the corrected top 40
are methods that could not previously appear at all.

Neither ruler is exact — the corrected one attributes a hunk to the NEAREST
preceding definition, so `finalize_gate`'s 155 excludes the 11 in its nested
`_effective_threshold` / `_dim_passes`, and `cmd_run_fr_step`'s count is split
across its four nested defs. The decision this file encodes does not rest on
these numbers: the ceilings come from the AST size scan in `_functions_in`,
which has always seen methods, which is why `HarnessBridge.finalize_gate` is
first in `_CEILINGS` and why `test_the_scan_sees_methods_not_only_module_level_
functions` exists.

Of 2187 functions in scope, 24 are over 200 lines (1.1%). Those 24 are named
below with the length they had when this file was written; every other function
has a ceiling of 200 and no allowlist, the same shape
tests/test_patch_discipline.py uses ("a file not listed here has a ceiling of
0").

WHY THE CEILING MUST EQUAL THE LENGTH

Round 78 站3 rewrote a file-ratchet entry because two commits had moved the
integer and left the note, leaving a file sitting 101 lines below its own limit
— "headroom nobody reviewed", pre-authorising the growth the ratchet exists to
make visible. Here that convention is mechanical: a ceiling above the measured
length fails, so a function that shrinks has to have its number lowered in the
commit that shrank it. Same two-sided assert as
tests/test_subprocess_group.py's site count.

WHAT THIS IS NOT

It is not a decomposition plan. Round 80 deliberately does not break up the
five functions at the top of that list: extracting blocks changes the
function's own text, so the byte-equality rule that made the Round 49-B god
file splits safe does not apply, and the measured behavioural coverage of
`harness/harness_bridge.py` is 81% (1490 statements, 282 unreached) — not
enough to prove an extraction equivalent. Freezing the debt and leaving the
rewrite for a round that can prove it is the same judgement
tests/test_patch_discipline.py made about 400 private-seam patches.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = [pytest.mark.core]

REPO = Path(__file__).resolve().parents[1]

#: Same five directories tests/test_file_size_ratchet.py walks, so "production
#: code" means one thing in this repo rather than two.
_SCAN_DIRS = ("cli", "core", "harness", "scripts", "detection")

#: A function not named below may not exceed this. No allowlist: adding an
#: entry here is a decision that has to be argued in the commit that adds it,
#: which is the point.
_DEFAULT_CEILING = 200

#: qualified name -> ceiling, EQUAL to the length measured when the entry was
#: written. Only decreases. Each entry says why it is this size.
_CEILINGS: dict[str, int] = {
    "core/quality_gate/spec_coverage.py::_run_spec_coverage_check": 203,  # 2026-12-28: +3 — Round 132 站3: a P3 push is scored on the FRs whose Gate 1 passed. Previous: 200.
    # The five the churn concentrates in. Frozen, not split — see the module
    # docstring for why Round 80 did not attempt the decomposition.
    # 899 at Round 81 站8, from 1150: sixteen runs extracted to `_stage_*`
    # methods. Still the longest function here, and still first in this
    # dict — 275 of its lines were safely extractable and the rest binds
    # what follows it. Harvested in the same commit, because
    # test_no_ceiling_sits_above_the_function_it_covers does not allow
    # otherwise.
    # 963 at Round 83 站1, from 899: +64 for the `_unsourced` block beside the
    # `_unmeasured` one — six lines of raise and fifty of comment carrying the
    # measurement (taskq-cc-new and taskq-new, six committed gate results, the
    # same four dimensions carrying a score and no `score_source` in every one,
    # 0.28/0.31/0.33 of gates 2/3/4 published beside `weight_covered: 1.0`).
    # It sits here rather than in a `_stage_*` because it reads `_cfg_dims`,
    # `dims` and `_overall_score`, all three of which are bound in this method.
    "harness/harness_bridge.py::HarnessBridge.finalize_gate": 996,  # 2026-12-29: 1012 -> 996 harvested — Round 138: the community diagnostics became a list of oversized files. 2026-12-28: 1009 -> 1012 — Round 134 站3: the call that asks the import contract again at every exit gate. 2026-12-24: 1008 -> 1009 — Round 128: one line recording the files an exemption took out of a score. 2026-10-07: 1006 -> 1008 — Round 115 站8: two lines calling judge_performance_by_latency_targets (in core/quality_gate/latency_targets.py, not here) and folding its override flag in.  # 2026-10-07: 1005 -> 1006 — Round 115 站5: one call to _stage_record_dimension_verdicts, which writes the threshold and verdict this function decides into the persisted result (the body lives in gate_stages). # 2026-10-03: 1024 -> 1005 harvested — Round 113 站L retired the Round 97 cohesion-floor raise site: cohesion is no longer scored, so the floor moves nothing the gate reads. Previous: 1024.  # 2026-09-08: 1020 -> 1024 — Round 109 站5: the `_record_integrity(ctx)` call and the two lines saying why it sits ahead of `_stage_record_verdict` (that stage raises on a blocked gate, and the score has to be recorded on both outcomes). The reasoning is in the method's own docstring, not repeated here.  # 2026-09-07: 1003 -> 1020 — Round 102 站1: the required-artifacts stage is gated on gate_num >= 2 (per-FR gate-1 finalizes record, they do not block) — the scope decision comment + the conditional call site. Previous: 1003.  # 2026-09-05: 984 -> 1003 — Round 97 站3. The cohesion-floor raise site: the architecture calibration Round 42 站4 recorded is now compared against the framework's own reason for allowing it to move.  # 2026-09-05: 963 -> 984 — Round 96 站3. `_record_coverage_denominator`'s return value stops being discarded: the omit list goes into breakdown.test_coverage beside the percentage it qualifies, so the number ships with what it was taken over (Round 42 站4). 153 of taskq-final's 428 ledger rows came from this producer and nothing read one.
    # 770 at Round 81 站9, from 940: four runs extracted. The smallest
    # harvest of the four, because only 182 of its lines are extractable
    # under the rule — the rest threads state through the dispatch loop.
    "cli/fr_cmds.py::_run_fr_step": 891,  # 2026-12-07: renamed from cmd_run_fr_step, body unchanged — Round 119 站2: cmd_run_fr_step is now the per-project lock around it.  # 2026-12-07: 882 -> 891 — three dispatch sites stop on the account's usage limit (exit 55) instead of retrying or dispatching CODE-FIX into it.  # 2026-12-07: 870 -> 882 — a transport-failed GATE1 retries the evaluator (like S3) instead of dispatching CODE-FIX, and the blocked exit records that failure under its own class.  # 2026-10-08: 872 -> 870 harvested — Round 116 站3: its test file comes from ProjectLayout.fr_test_file.  # 2026-09-08: 856 -> 872 — Round 109 站6: the undeclared-floor branch in COVERAGE-FIX (a record_degradation naming `quality_targets.min_coverage`, four lines of comment, and one line added to the guarded comparison).  # 2026-09-07: 810 -> 856 — Round 102 站2: canonical budget-kill / blocked-human failure rows in the escalation recorders and both blocked exits, plus the fix-round pre-dispatch repeated_failure refusal. Previous: 810.
    "scripts/workflowgen/spec_phase3.py::_render_per_fr_tdd": 245,  # 2026-12-28: +1 — Round 132 站3: p3-mid reports its verdict through a schema. Previous: 244.  # 2026-12-07: 236 -> 244 — the P3 wrapper prompt names RC=55 and the parked re-attempt halts on it through render_session_block_guard.  # 2026-09-07: new — Round 102 站3: gate1Parked collector, parked-continue in the per-FR tail, and the post-loop re-attempt block with the gate1-parked halt (parked FRs re-run GATE1 only). Previous: 0.  # 2026-09-06: 798 -> 810 — fix(fr-step-no-progress): wire diff_sig and block_sig into the lateral variation detector so file content changes and block item reductions register as progress.  # 2026-09-05: 770 -> 798 — Round 96 站0. The SUITE_TEST_FAILURE branch: a red whole-suite run now routes to TEST-FIX with the failing nodeids and the command that reproduces them, instead of to COVERAGE-FIX. 28 lines in the dispatch chain beside the eight branches already there. Measured cost of not having it: FR-07 on taskq-final Phase 8, 22 rounds and 9.5 hours, 67 of that run's 620 dispatches.
    # 413 at Round 81 站7, from 845: seven runs extracted. Harvested in the
    # same commit because test_no_ceiling_sits_above_the_function_it_covers
    # does not allow otherwise.
    # 2026-10-07: 414 -> 422 — snapshot the rendered document/binding pair
    # before prechecks, then capture FSM state after entry-gate recovery.
    "cli/phase_cmds.py::cmd_advance_phase": 426,  # 2026-12-28: +4 — Round 132 站6/7: two precheck call sites. Previous: 422.
    # The tail of the advance: git commit, submodule bump, push, and the
    # rollback each of those needs. One run, because every prefix of it
    # binds something the rest reads — the same shape as
    # `_precheck_p3_security_and_quality`, and the same decision.
    # Round 82 站3 moved it to cli/advance_steps.py with the other six and
    # `_run_doctor_after_advance`. Same 257: the move was a move, and its
    # god-file fingerprint did not change.
    # 2026-09-02: 257 -> 331 — Round 89. The read-back: after writing
    # phase_completed[N], advance-phase loads state.json again and refuses to
    # report success if the entry it is the sole author of is not there (a
    # project reached its terminal phase missing one, and nothing objected).
    # 74 lines, of which roughly 45 are the comment carrying the four
    # explanations Round 89 ruled out and the reason the check sits at this
    # function's own indent rather than beside the two writes — both of those
    # are inside the HARNESS_NO_GIT else-branch, and a check placed there is
    # skipped by exactly the condition it exists to survive. It cannot move to
    # a helper without moving that placement out of the reader's sight.
    # 2026-09-02: 331 -> 392 — Round 90. The record-commit: after writing
    # phase_completed[N] this function now commits state.json, because the
    # write lands in the working tree and CI checks out a commit
    # (taskq-redo Gate 4: "phase_completed[8] is absent" on a project whose
    # working tree held 1..8). 61 lines, of which ~30 are the comment
    # carrying the seven-project measurement and the two HUMAN repair
    # commits that did this by hand. It stays inline for the same reason
    # the read-back above does: its position relative to the handover
    # commit and to --push is the whole of what makes it correct, and a
    # helper would move that ordering out of the reader's sight.
    # 2026-10-03 Round 113 站8: 392 → 393 (+1) — the handover commit now
    # stages .methodology/degradations.jsonl when present, one keyword
    # argument at the existing _advance_commit_targets call, beside the
    # gate_timestamps one it mirrors.
    # 2026-10-07: 400 -> 401 — registered document approval records join the
    # existing explicit commit target list, so clones receive new bindings.
    "cli/advance_steps.py::_advance_step_commit_and_push": 402,
    # 238 at Round 81 站6, from 818: nine runs extracted. The harvest is
    # forced rather than remembered — test_no_ceiling_sits_above_the_
    # function_it_covers fails until this number is lowered in the same
    # commit as the shrink, which is exactly what Round 78 站3 rewrote a
    # file-ratchet entry for.
    # Round 87 站5: 244 -> 252. Eight lines — a four-line comment saying why
    # the criteria review runs after the P3 quality block, the
    # `_precheck_p3_criteria_review` call, and its three-line return
    # propagation. The check itself is 65 lines in its own helper in
    # cli/advance_prechecks.py, not here; what this function gained is one
    # more call site, which is what it is for.
    # Round 105 站1b: 252 -> 263. Eleven lines — a seven-line comment saying
    # why the Phase 2 constraint check is Phase 2 ONLY (finalize_gate answers
    # the same question from Phase 3 on, and two layers over one source is
    # Round 20), the `_precheck_declared_constraints_are_configured` call, and
    # its three-line return propagation. The check itself is 59 lines in its
    # own helper in cli/advance_prechecks.py; what this function gained is one
    # more call site, which is what it is for.
    # Round 106 站A: 263 -> 271. Eight lines — a four-line comment saying
    # why the framework-example check runs ahead of the constraint one, the
    # `_precheck_framework_examples_were_replaced` call, and its three-line
    # return propagation. The check itself is 48 lines in its own helper in
    # cli/advance_prechecks.py; what this function gained is one more call
    # site, which is what it is for.
    # 2026-09-09: +4 — authoritative P2 transition-contract call; the
    # judgement itself lives in the new, bounded cli/p2_transition.py module.
    # 2026-10-03: +5 — Round 113 站4: the Phase 1 spec-citation check's
    # call site (comment, call, three-line return). The check is its own
    # helper in cli/advance_prechecks.py.
    # 2026-10-03: +4 — Round 113 站9: the later-boundary open-decision call
    # site (comment, call, return).
    # 2026-10-05: +3 — the exit-milestone precheck call and its return: a phase
    # does not close on a red build (push-milestone's exit 31 had no reader).
    "cli/phase_cmds.py::_advance_prechecks": 306,  # 2026-12-28: +4 — Round 132 站6/7: two precheck call sites. Previous: 302.  # 2026-10-08: 297 -> 302 — Round 116 站2: the call to _precheck_stray_files with its comment.  # 2026-10-06: 292 -> 297 — Round 114 站6: the call of `_precheck_reviewed_deliverables_unchanged` and its comment.  # 2026-10-06: 287 -> 292 — Round 114 站5: the call of `_precheck_declared_tests_delivered` (P4-exit deadline for declared non-FR tests) and its comment.
    # The one run with NO safe cut point under the extraction rule: every
    # prefix of it binds something the rest reads, so it comes out whole or
    # not at all. 276 lines in a helper beats 276 lines inside an 818-line
    # function, and naming it here is how the next round finds it.
    # Round 82 站2 moved it to cli/advance_prechecks.py with the other eight.
    # Re-keyed rather than re-measured: the number is the same 279 because the
    # move was a move — tests/test_god_file_split_safety.py's fingerprint for
    # it did not change, and this key changing while that digest does not is
    # what a relocation looks like from here.
    # 290 at Round 92 站0c, from 279: +11 for a `scanner_is_alive` canary
    # call and its [BLOCKED] branch, placed before the gitleaks subprocess.
    # Measured: two corpus projects' `.gitleaks.toml` loaded ZERO rules
    # (`[extend]` with no `useDefault = true`), so `gitleaks detect` always
    # reported "no leaks found" regardless of what was in the tree — the
    # canary proves the scanner can still see before that result is trusted.
    # 274 at Round 98 站3, from 290: the SAB consistency block (26 lines) left
    # for `_precheck_sab_consistency`, which is where it had to grow — it stops
    # filtering `_item.actual == "not found"`, a predicate only Check 1's
    # missing-file item ever satisfies, so Check 2's and Check 3's findings were
    # discarded 100% of the time under a headline reading "SAB architecture
    # violations". Harvested down in the same commit, because
    # test_no_ceiling_sits_above_the_function_it_covers does not allow otherwise.
    # 312 at Round 99 站2/站4, from 274: +38. Two changes at the P3 site.
    # 站4 (+27) wires `unfinished_scaffolded_manifest` — the framework writes
    # a project's requirements.txt when it has none, stamps it "REVIEW AND PIN
    # VERSIONS BEFORE COMMIT" and files a ledger row owned by `harness`, and
    # nothing read either statement: 8 of 17 corpus projects carry the row and
    # 5 of those ship every dependency unpinned. The decision itself lives in
    # harness/ssot_manifest.py beside the writer, so this is a call, two prints
    # and a return. 站2 (+11) stops this site rendering the spec-coverage block
    # as "0.0% < threshold": three of the four ways that check returns 1 are
    # structural and report 0.0 as a placeholder.
    # 337 at Round 101 站4, from 312: the manifest block gains a second
    # comparison. `env_contract.json`'s `cli_tools` and the delivered manifest
    # are both artifacts this framework writes and nothing read one against
    # the other — taskq-done's contract names `pytest_asyncio`, its tests are
    # `pytestmark = pytest.mark.asyncio`, and requirements.txt does not name
    # it. The check itself lives in harness/ssot_manifest.py beside the
    # scaffolder; what is here is a call, a print and a return.
        # 2026-09-07: 337 -> 330 (Round 104 站1). Harvested, not granted: removing the
    # `sys.version_info < (3, 11)` async-coverage hint — dead once the floor is 3.11,
    # because harness_cli.py refuses to start below it — left 7 lines of slack, and a
    # ceiling above the function pre-authorises growth nobody asked for.
    # 2026-10-06: 330 -> 316 (Round 114 站2). Harvested: the hard-coded
    # `ruff check .` / `mypy .` block (19 lines) became one call to
    # `_lint_and_type_verdict`, which asks Gate 1's tools the Gate 1 question.
"cli/advance_prechecks.py::_precheck_p3_security_and_quality": 316,
    # The extracted block, plus what it needed to become useful: three per-kind
    # remediation branches (a declared file not on disk, a delivered file in no
    # layer, an import the matrix forbids — three findings with three different
    # fixes) and the placement-provenance line that 57 of the corpus's 147
    # architecture violations carry. Its docstring is roughly half of it and
    # holds the measurement the whole station rests on.
    # 102 at Round 101, from 85: the docstring records why
    # `_precheck_sab_placements_are_declared` is called first (7 of taskq-done's
    # 11 CRITICAL findings below are consequences of two placements this
    # framework wrote), and the `unregistered` branch's remedy stops telling
    # the project to re-run amend-sab — which reads SAB.json and never SAD.md,
    # so following it produced the same refusal.
    "cli/advance_prechecks.py::_precheck_sab_consistency": 102,
    # 614 at Round 87 站2, from 606: +8 for the `denominator_provenance` patch
    # into the committed gate result. R73/R74's parser fix moved taskq-redo's
    # declarations 97 -> 130 on the same bytes, taking 65/97 = 67.01% (PASS at
    # 60) to 72/130 = 55.38% (BLOCKED), and no committed artifact recorded
    # which parser produced either number. Measured 614 — the two block-site
    # remediation pointers this round also added live in
    # `_finalize_gate_cross_checks`, not here.
    "cli/gate_cmds.py::_cmd_finalize_gate_impl": 636,  # 2026-12-07: 633 -> 636 — Round 119 站1: the per-FR writer refuses an overwrite only within the same phase (one condition line, two comment lines); refusing any PASS froze every slot at P3 on taskq-retry/-open/-final.  # 2026-10-05: 632 -> 633 — the Gate 4 deliverable call moved ahead of the post-flight that requires its output, carrying its P6-2026-07-07 / A1 comment with it; the six early returns after the manifest patch now roll it back (net +1). # 2026-09-05: 614 -> 632 — Round 96 站2. `_gp_json["phase"] = args.phase` and the comment saying why the field has a reader: Round 45 站3 decides whether to compare the receipt digest by it, so a label left at the agent's value inverts that check.
    # 485 at 2026-08-31, from 475: replaced the `agent_score < threshold`
    # early-continue with a comment explaining the removal and pointing at
    # the Round 35 站3 prior-art comment above it — see
    # tests/test_file_size_ratchet.py's harness_bridge.py entry for the
    # full incident (a fabricated self-reported FAIL silently overwrote a
    # genuinely passing, S4-confirmed dimension on a real Gate 2 run).
    # 493 at Round 83 站1, from 485: +8 for the skip-list branch recording
    # `SCORE_SOURCE_ARTIFACT_VERIFIED`. One line writes it; the other seven say
    # why it is not `framework` — mutmut and scancode are not re-run here, the
    # branch validates their committed artifact, and leaving it blank is what
    # put 0.15 of taskq-cc-new's Gate 4 weight inside `weight_covered: 1.0`.
    # 506 at Round 92 站0b, from 493: +13 for the `if tool == "gitleaks":`
    # canary hook, mirroring the `if tool == "mutmut":` block immediately
    # above it — same shape, different question (can the scanner still see,
    # not is there a framework-produced number). Blocks independently of
    # what the real scan below it reports.
    # 507 at Round 118 站2, from 506: +1 — the S4 `run_tool` call passes
    # `per_fr_pytest_args(ctx.gate_num, tool)` and no longer fits on one line;
    # the rationale sits at the module-level import, not in this body.
    "harness/harness_bridge.py::_run_harness_cross_validation": 507,
    # 202 at Round 118 站2, from 200 (the default): +2 — an `extra_args`
    # parameter and the `cmd.extend` that applies it. run_tool was exactly at
    # the default; the per-FR decision itself lives in test_suite_run.
    "harness/tool_runners.py::run_tool": 202,

    # 432 at Round 92 站1, from 417: +15 for step [2a/11], delivering
    # templates/.gitleaks.toml the same way [2/11] delivers the CI workflow —
    # except never overwritten: three corpus projects already hand-author
    # this file with their own allowlist entries.
    "cli/project_cmds.py::cmd_init_project": 426,  # 2026-12-28: +4 — Round 132 站2: the audit asks for closed phases; init-project names the tools that did not answer. Previous: 422.  # 2026-12-06: 436 -> 422 — step [2]'s body moved into `_write_ci_workflow` (shared with the `--ci-only` early return) and the dead `ci_only` hooks branch went. # 2026-10-06: 434 -> 436 — Round 114 站2: the shim it writes has one import per line (the framework-written file must pass the project's lint). # 2026-09-05: 432 -> 434 — Round 96 站1. Net +2: the `--gitleaks-only` early return (+14) minus the gitleaks write moving into `_write_gitleaks_config` (-12), so the repair path and the install path are one implementation.
    # 369 at Round 98 站4, from 322: +47 for SEC-R9 — every `verified_by` name
    # declared in SAD.md §6 must be a case in TEST_SPEC.md, from phase 3, the
    # same phase rule R1-R7 use. 12 lines are the check; the other 35 record
    # why it exists at all: `derive_test_cases.md` Step 1c states the rule
    # unconditionally and names "an Agent B REJECT" as its enforcer, and across
    # the corpus six projects wrote 100% of those rows and six wrote zero, with
    # nothing in between. It sits inside this function rather than beside it
    # because `verified_by_names` is bound here by R5's own validation, and a
    # second collection pass would be a second answer to the same question.
    "core/quality_gate/security_design.py::check_security_design": 369,
    "core/agent_spawner.py::AgentSpawner.spawn": 316,
    # 362 at Round 98 站1+站2, from 310: +52 for the specificity-ranked resolve
    # of each file's own layer and the record of the delivered source files
    # Check 3 had to abstain on. Almost all of it is comment carrying the
    # measurement — the bare top-level package the framework's own
    # `discover_modules_at` writes into every corpus SAB made 62%-91% of
    # delivered modules ambiguous with their own layer, so the check skipped
    # them and `score = 1 - drifted/checked` counted the skip in neither term.
    # 367 at Round 101 站2, from 362: five comment lines on the `unregistered`
    # emission recording why it is MEDIUM — the severity the only consumer
    # acts on, which for 21 corpus findings it had never been.
    "detection/drift_detector.py::DriftDetector.detect_sab_drift": 367,
    "core/quality_gate/constitution/profile.py::_build_defaults": 304,
    # 310 at Round 80 站11, from 302 at 站2 and 261 before that: the mutmut
    # version precondition, the zero-mutant refusal, and 站11's correction that
    # an UNKNOWN version is not an unsupported one. Comment-heavy on purpose —
    # each records what the branch used to return and why that was wrong.
    # 303 at Round 133: the exit-code table moved to `_MUTMUT_VERDICT_CODES` and
    # the resume rule to `mutation_resume`.
    "core/quality_gate/mutation_enforcer.py::_compute_mutation_score": 297,  # 2026-12-28: 303 -> 297 — Round 134 站6 removed the editable-install refusal.
    "core/auto_fix/__init__.py::AutoFixEngine.fix": 248,
    # 243 at Round 115 站4, from 241: the two-line call that refuses a
    # corrupted manifest before any write (the check itself is
    # `_manifest_is_corrupt`, moved out of the P8 workflow loop).
    "cli/push_cmds.py::cmd_push_milestone": 243,
    # Moved to harness/gate_crg.py by Round 81 站3, byte-identical — the number
    # is unchanged because the function is. Round 80 could not move it: its
    # closure pulled in `_atomic_write_gate_result`, and 站2 moved that first.
    "harness/gate_crg.py::_crg_enrich_gate_findings": 234,
    "cli/gate_cmds.py::_check_gate4_prerequisites": 232,
    "cli/phase_cmds.py::_verify_entry_gate": 230,
    "cli/project_cmds.py::cmd_audit_structure": 221,  # 2026-12-28: +5 — Round 132 站2: the audit asks for closed phases; init-project names the tools that did not answer. Previous: 216.
    # 221 at Round 111 站F3, from 215: the cross-phase drift block stopped
    # reading three absent components as unchanged ones. Six of the lines are
    # the dict `structural_drift` now returns (drift, weight_covered,
    # weight_total, absent) reaching `_cross_phase_drift` and the regression
    # banner; the rest is the `drift is None` branch — two snapshots sharing no
    # component is not a comparison that found no movement (Round 35).
    "harness/harness_bridge.py::HarnessBridge.prepare_gate": 221,
    "harness/gate_checks.py::_check_tool_evidence": 206,
    # 2026-10-03: +10 — Round 113 站L: the score keeps only the size cap and
    # lists low cohesion unscored; most of the growth is the comment carrying
    # the three measured definitions of cohesion and why none is scored.
    "harness/ssi/scripts/crg_analysis.py::compute_community_cohesion_score": 208,  # 2026-12-30: 216 -> 208 harvested — Round 139: the no-op exclude warning moved to compute_file_size_score. Previous: 216.
    "scripts/plangen/blocks.py::_gate_exit_checkpoint": 204,
    # 210 at Round 81 站4, from 202: check 14b (`_check_hook_wiring`) and the
    # comment recording why it sits beside check 14 rather than at the end —
    # `init-project` installs a CI workflow and git hooks, and until now this
    # function asked about only one of them. A raise, and named as one: this
    # function is a registry of sixteen extends and every round that adds a
    # check adds to it.
    # 219 at Round 83 站4, from 210: check 14a and the comment saying what it
    # asks that checks 14/14b do not — those ask what is INSTALLED, this asks
    # what the installed thing produced. `run_doctor` is a sequence of
    # `findings.extend(...)` lines by design: the list of what doctor asks is
    # meant to be readable top to bottom in one place.
    "core/doctor.py::run_doctor": 226,  # 2026-09-05: 219 -> 226 — Round 96 站1. Check 13b, the gitleaks-scope WARN, beside 13's CI-template drift: init-project ships two templates and only one had a reader that noticed a project never got it.
    "core/quality_gate/spec_tracking_checker.py::compute_trace_dimension": 170,
}


def _functions_in(path: Path) -> "list[tuple[str, int]]":
    """(dotted-within-file name, line count) for every def, methods included.

    Methods are the point: the longest function in the repo is one
    (`HarnessBridge.finalize_gate`), and a scan that only saw module level
    would have reported the repo's worst case as 940 lines rather than 1150.
    """
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except SyntaxError:  # pragma: no cover - ruff owns syntax
        return []

    out: list[tuple[str, int]] = []

    def walk(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                walk(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = child.end_lineno or child.lineno
                out.append((f"{prefix}{child.name}", end - child.lineno + 1))
                walk(child, f"{prefix}{child.name}.")

    walk(tree, "")
    return out


def _measured() -> "dict[str, int]":
    sizes: dict[str, int] = {}
    for directory in _SCAN_DIRS:
        root = REPO / directory
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            rel = path.relative_to(REPO).as_posix()
            for name, length in _functions_in(path):
                sizes[f"{rel}::{name}"] = length
    return sizes


def test_no_function_exceeds_its_ceiling():
    sizes = _measured()
    over = [
        f"{key}: {length} lines > ceiling "
        f"{_CEILINGS.get(key, _DEFAULT_CEILING)}"
        for key, length in sorted(sizes.items())
        if length > _CEILINGS.get(key, _DEFAULT_CEILING)
    ]
    assert not over, (
        "these functions are longer than they are allowed to be:\n  "
        + "\n  ".join(over)
        + f"\n\nA function not named in _CEILINGS has a ceiling of "
          f"{_DEFAULT_CEILING}. Split it, or — if the length is deliberate — "
          f"add it to _CEILINGS in THIS commit with the reason, the way "
          f"tests/test_file_size_ratchet.py's entries carry theirs."
    )


def test_no_ceiling_sits_above_the_function_it_covers():
    """A ceiling above the count is growth nobody reviewed, pre-authorised.

    Round 78 站3 rewrote a file-ratchet entry for exactly this: two commits
    moved the integer and left the note, and the file sat 101 lines below its
    own limit. Here it is mechanical rather than a convention — a function that
    shrinks has its number lowered in the commit that shrank it.
    """
    sizes = _measured()
    slack = [
        f"{key}: ceiling {ceiling}, actual {sizes[key]} "
        f"(harvest it — set the ceiling to {sizes[key]})"
        for key, ceiling in sorted(_CEILINGS.items())
        if key in sizes and ceiling > sizes[key]
    ]
    assert not slack, (
        "these ceilings are above the function they cover, which pre-"
        "authorises the growth this ratchet exists to make visible:\n  "
        + "\n  ".join(slack)
    )


def test_no_ceiling_names_a_function_that_is_gone():
    """A split or a rename leaves its entry behind; the entry then guards air."""
    sizes = _measured()
    stale = sorted(key for key in _CEILINGS if key not in sizes)
    assert not stale, (
        "these _CEILINGS entries name nothing that exists — a function that "
        "was split, renamed or moved leaves its ceiling behind, and the next "
        "reader inherits a number that guards air:\n  " + "\n  ".join(stale)
    )


def test_the_scan_sees_methods_not_only_module_level_functions():
    """The repo's longest function is a method; a scan that missed it would
    have reported the worst case as 940 lines instead of 1150."""
    sizes = _measured()
    key = "harness/harness_bridge.py::HarnessBridge.finalize_gate"
    assert key in sizes, (
        f"{key} is not in the scan — methods are being missed, and the "
        f"largest function in this repository is one"
    )
    assert sizes[key] > _DEFAULT_CEILING


def test_the_ratchet_can_see_a_function_that_is_too_long():
    """The detector's own witness, read off the AST rather than off text."""
    long_body = "def f():\n" + "".join(f"    x{i} = {i}\n" for i in range(250))
    parsed = _functions_in_source(long_body)
    assert parsed == [("f", 251)], parsed
    assert parsed[0][1] > _DEFAULT_CEILING


def _functions_in_source(source: str) -> "list[tuple[str, int]]":
    """`_functions_in` against a string, for the witness above."""
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as handle:
        handle.write(source)
        tmp = Path(handle.name)
    try:
        return _functions_in(tmp)
    finally:
        tmp.unlink(missing_ok=True)
