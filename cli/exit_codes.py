"""Exit code registry (Round 13 站0) — single source of truth for every
integer harness_cli.py's cmd_* handlers `return` or `sys.exit()`.

Before this module, the codes were documented only in harness_cli.py's
top-of-file docstring, which had drifted out of sync with the actual
`return N` sites in cli/*.py (12/14/17/18/19/20/22/24 were all in use but
undocumented). tests/test_exit_code_registry.py enforces both directions:
every code actually returned by cli/*.py must appear in REGISTRY, and
harness_cli.py's docstring "Exit codes" section must match REGISTRY.

KNOWN INCONSISTENCIES (documented, not fixed this round — renumbering is a
larger compatibility-risk change than a documentation pass; anything that
already scripts against a specific exit code today keeps working):
  12 means BOTH "phase_truth_passed missing in state.json" (phase_cmds.py's
     advance-phase FR-truth check) AND "SAB architecture violation"
     (advance-phase's pre-advance SAB check) — two unrelated precondition
     blocks share one code.
  17 means BOTH "finalize-gate not called for a required gate" AND
     "unresolved deferred fixes in deferred_fixes.md" — same situation.
  18 means BOTH "linting failure (Gate 1's tool)" AND "submodule safety violation".
  19 means BOTH "sync-harness SubmoduleSyncError" (a different subcommand
     entirely) AND "type-safety failure" (advance-phase, Gate 1's tool).
All four are internally consistent in ONE respect: every site prints a
`[BLOCKED]`/`[FATAL]` message identifying the specific precondition before
returning, so the exit code alone is never the only signal — but a script
branching purely on the integer cannot distinguish the sub-cases.
"""

from __future__ import annotations

EX_OK = 0
EX_FAIL = 1
EX_GAP_ANALYSIS_CRITICAL = 2
EX_GATE4_PREREQ_BLOCK = 5
EX_FINALIZE_COMMIT_NOT_LANDED = 6
EX_MISSING_DELIVERABLES = 8
# Round 78 站2: was EX_COVERAGE_100_REQUIRED. Plan E and Plan F each added a
# `return 9` for a failure that is not a coverage shortfall — a non-allowlist
# `# pragma: no cover`, and a SAB module declared but absent from the tree —
# and the name kept describing only the first of the three. The code is not
# split: `core/fault_owner.py` gives all three the same owner (PROJECT) and
# the remediation channel is the same (the project changes its own tree),
# which is the condition Round 25 set for sharing a number. What was wrong
# was every sentence about it.
EX_ADVANCE_SOURCE_GATE = 9
EX_PAUSE_AWAIT_EVAL = 10
EX_PHASE_TRUTH_LOW = 11
EX_ADVANCE_PRECONDITION_BLOCK = 12
EX_AGENT_B_APPROVALS_INCOMPLETE = 13
EX_GATE1_LIVE_COVERAGE_FAIL = 14
EX_NEXT_PHASE_PLAN_MISSING = 15
EX_RETIRED_CONSTITUTION_GATE = 16  # tombstone (減法 T3) — do not reuse this number
EX_ADVANCE_GATE_NOT_FINALIZED = 17
EX_ADVANCE_QUALITY_CHECK_FAIL = 18
EX_SYNC_OR_TYPE_CHECK_FAIL = 19
EX_SECRETS_SCAN_FAIL = 20
EX_SCOPE_VIOLATION = 21
EX_GHOST_DETECTED = 22
EX_DISPATCH_STRUCTURALLY_BROKEN = 23
EX_SUBSTRATE_PREFLIGHT_FAIL = 24
EX_FR_STEP_INFRA_ABORT = 25
EX_STATE_CORRUPT = 26
EX_ADVANCE_MANIFEST_CORRUPT = 27
EX_ADVANCE_PUSH_FAILED = 28
EX_ADVANCE_SRS_VOCABULARY_ILLEGAL = 29
EX_ADVANCE_DELIVERABLE_ANCHOR_BROKEN = 30
EX_CI_RED = 31
EX_CI_VERDICT_UNAVAILABLE = 32
EX_GATE_VERIFY_FAILED = 33
EX_ADVANCE_GATE_VERDICT_MISSING = 34
EX_STEP_PRECONDITION_BLOCKED = 35
EX_STEP_REPEATED_FAILURE = 36
EX_ADVANCE_ENTRY_OBLIGATIONS = 37
EX_ADVANCE_UNCOMMITTED_DELIVERABLES = 38
EX_RETIRED_FEATURE_FLAG = 39
# Round 89. Distinct from 70: that one is an uncaught exception at the crash
# boundary and no re-run clears it. This one is the framework failing to
# persist a record it is the sole author of, and re-running advance-phase is
# exactly the remedy — same owner, different remediation channel, which is
# Round 25's condition for a number of its own rather than sharing 70.
EX_PHASE_RECORD_NOT_WRITTEN = 40
# Round 99 站4. Not folded into 12: that code's owner is the project and its
# channel is "change what you wrote". Here the framework wrote the file and
# stamped it unfinished, so the block has to say whose output is being
# handed back — Round 48's rule that an abort names an owner. The
# remediation channel is also its own: read a transcription against the
# SSOTs it came from, which is not what any other precondition asks for.
EX_ADVANCE_SCAFFOLDED_MANIFEST_UNFINISHED = 41
# Round 100 站1. Not folded into 25: that code's direction is code→SAB
# (UNREGISTERED) and its channel is `amend_sab` (no flag set). PHANTOM is the
# reverse direction (SAB→code) and its channel is
# `amend-sab --resolve-phantom <declared> --to <target>|--drop
# --reason ">=20 chars"`, which is the human-in-the-loop discipline Round 26
# added (`core/quality_gate/sab_amender.py:resolve_phantom` requires the
# reason) — distinct remediation channel ⇒ own code per the Round 25 rule.
EX_FR_STEP_PHANTOM_ABORT = 45
# Round 101 站3. Same family as 41 and separated for the same reason: the
# framework wrote the placement into a file it renders, so the block has to
# say whose output is being handed back. Distinct from 12, whose SAB branch
# reports what the DELIVERED TREE contradicts — this one reports what
# .methodology/SAB.json says that SAD.md §5 never did, and the remediation
# channel is `generate_sab.py`, not an edit to the code.
EX_ADVANCE_SAB_PLACEMENT_UNDECLARED = 46
# Round 101 站4. Distinct from 41: that one is "the scaffold is unreviewed",
# a statement about the file's own banner. This one is a comparison between
# two things the framework wrote — env_contract.json's declared toolchain and
# the delivered manifest — and it fires whether or not the manifest was
# scaffolded, including when there is no manifest at all.
EX_ADVANCE_MANIFEST_MISSING_DECLARED_TOOL = 47
# Round 105 站1b. Phase 2 exit only. Distinct from 12 and 46, which compare
# the SAB against the delivered tree: this one compares the SAB's declared
# architecture constraints against the CONFIG the tool that decides them
# reads, and it fires at the boundary that closes the phase which produced
# the declaration. finalize_gate has raised the same fact since Round 54, but
# Phase 2 has no gate, so the first time anyone heard it was Phase 3.
EX_ADVANCE_CONSTRAINT_UNCONFIGURED = 48
# Round 106 站A. The framework writes example values into the project's own
# deliverables (cli/project_cmds.py copies templates/TEST_INVENTORY.yaml into
# every project root; render_canonical_sab_template fills the SAB block), and
# Round 105 only checked that the TEMPLATE marks them. Marking is advice:
# taskq-forever shipped all four SAB module paths with the marker line still
# above them. This is the delivered end, and only for the two questions that
# are decidable there — an identifier that says it is an example, and a
# template module path whose root package the project does not deliver.
EX_ADVANCE_TEMPLATE_EXAMPLE_DELIVERED = 49
# Round 113 站4. Phase 1 deliverables cite SPEC.md by line, and nothing read
# what the numbers pointed at: taskq-sol's citations were shifted by one (all
# ten SPEC_TRACKING ranges start on the blank line above their heading), Agent B
# called that non-blocking, and approved. Decidable without reading prose: the
# cited line must exist and be neither blank nor a table separator.
EX_ADVANCE_SPEC_CITATION_OFF_CONTENT = 50
# The phase's milestone is recorded only when its push landed on a build CI
# called green (or there is no CI to ask); without the record the tree being
# advanced has a red or unknown build.
EX_ADVANCE_MILESTONE_NOT_GREEN = 51
# Round 114 站5. A declared test no FR owns (NFR sections, the deferred table)
# is due when Phase 4 ends; spec coverage's percentage let all of them slide.
EX_ADVANCE_DECLARED_TESTS_UNDELIVERED = 52
# Round 114 站6. A deliverable Agent B reviewed in a phase that has already
# closed changed afterwards, and that change has had no review.
EX_ADVANCE_REVIEWED_DELIVERABLE_CHANGED = 53
# Round 116 站2. A file sits in the root the framework's suite does not run
# (`ProjectLayout.stray_files`) — measured on taskq-final: seven, never run.
EX_ADVANCE_STRAY_TEST_FILES = 54
# A dispatch met the account's usage limit ("You've hit your session limit ·
# resets 4:20pm"). Not 36: that refusal is keyed on the tree, and this lifts on
# the account's clock — taskq-open FR-04 was refused at 16:21 after a 4:20pm
# reset. Not 1/2: nothing was judged, so it must not read as a Gate 1 FAIL.
EX_FR_STEP_ACCOUNT_LIMIT = 55
EX_HARNESS_BUG = 70
EX_KEYBOARD_INTERRUPT = 130

# code -> one-line semantic description (rendered into harness_cli.py's
# docstring by tests/test_exit_code_registry.py's diff check, and into
# docs/ERROR_HANDLING.md's exit-code table).
REGISTRY: dict[int, str] = {
    EX_OK: "All phases complete / command succeeded",
    EX_FAIL: "Hard failure (investigate error)",
    EX_GAP_ANALYSIS_CRITICAL: "run-gap-analysis: critical gaps detected (distinct from hard error)",
    EX_GATE4_PREREQ_BLOCK: "Gate 4 prerequisites block (A2/A3/A5 schema, B2 score files)",
    EX_FINALIZE_COMMIT_NOT_LANDED: "finalize-gate: gate passed but git commit did not land (manifest rolled back) — fix and re-run",
    EX_MISSING_DELIVERABLES: "Missing deliverables block — required artifacts not found on disk or not git-tracked",
    EX_ADVANCE_SOURCE_GATE: "advance-phase: the delivered source failed one of three gates, and the [BLOCKED] first line says which — 'TDD test/coverage failure' (a red suite, or coverage below 100% on TDD-governed source), 'Non-allowlist `# pragma: no cover` found' (Plan E), or 'Phantom modules declared in SAB but missing from disk' (Plan F). Same owner and same remediation channel in all three: change the project's own tree",
    EX_PAUSE_AWAIT_EVAL: "PAUSE — Claude must evaluate gate; run finalize-gate then re-run pipeline",
    EX_PHASE_TRUTH_LOW: "Phase Truth < 90% (HR-11); fix and re-run with --phase-from N",
    EX_ADVANCE_PRECONDITION_BLOCK: "advance-phase precondition block — phase_truth_passed missing OR SAB architecture violation (see printed message)",
    EX_AGENT_B_APPROVALS_INCOMPLETE: "advance-phase: Agent B approvals incomplete for this phase",
    EX_GATE1_LIVE_COVERAGE_FAIL: "advance-phase: live pytest --cov could not run, or coverage below the manifest's recorded threshold",
    EX_NEXT_PHASE_PLAN_MISSING: "advance-phase: next phase's plan file not found — run generate-next-plan first",
    EX_RETIRED_CONSTITUTION_GATE: "RETIRED (減法 T3) — constitution keyword scoring is on-demand only; kept as a tombstone, do not reuse this number",
    EX_ADVANCE_GATE_NOT_FINALIZED: "advance-phase precondition block — finalize-gate not called for a required gate OR unresolved deferred_fixes.md items (see printed message)",
    EX_ADVANCE_QUALITY_CHECK_FAIL: "advance-phase precondition block — linting failure (Gate 1's tool) OR submodule safety violation (see printed message)",
    EX_SYNC_OR_TYPE_CHECK_FAIL: "sync-harness: SubmoduleSyncError, OR advance-phase: type-safety failure (Gate 1's tool) (see printed message)",
    EX_SECRETS_SCAN_FAIL: "advance-phase: gitleaks secrets scan failed or timed out",
    EX_SCOPE_VIOLATION: "WRITE_SCOPE violation: a file is in a place the pipeline will not keep it. Either an untracked diagnostic script at the repo root (move to .sessi-work/tmp or delete), or a delivered test reading evidence from a directory advance-phase clears at every transition (move the evidence under .methodology/). Fix and re-run advance-phase",
    EX_GHOST_DETECTED: "GHOST_DETECTED — agent claimed work but made no substantive code change (see .sessi-work/ghost_detected/)",
    EX_DISPATCH_STRUCTURALLY_BROKEN: "Sub-agent dispatch is structurally broken (e.g. claude.ai connectors disabled) — not a retryable failure",
    EX_SUBSTRATE_PREFLIGHT_FAIL: "run-phase: spawn-substrate preflight probe FAILED — sub-agents cannot run pytest/git in this environment",
    EX_FR_STEP_INFRA_ABORT: "run-fr-step: an INFRA_FAIL precondition-block signature was found in the sub-agent's GATE1 output — aborted before dispatching a fix agent at a problem no code change can resolve; repair project state and re-run — a module whose name states no declared layer is placed with `amend-sab --declare <module> --layer <layer> --reason ...` (the log prints the exact command). NOTE: this code is the UNREGISTERED direction only (code→SAB). The PHANTOM direction (SAB→code) is exit 45, not this one — see EX_FR_STEP_PHANTOM_ABORT below",
    EX_STATE_CORRUPT: "[FATAL] .methodology/state.json or quality_manifest.json exists but is not readable/parseable JSON — project data corruption, NOT a harness-methodology bug (see core/state_io.py's StateCorruptError)",
    EX_ADVANCE_MANIFEST_CORRUPT: "advance-phase: quality_manifest.json parses but its structure is corrupt (truncated fr_ids / cleared traceability / wiped gate1) — refusing to commit it; restore from HEAD and re-run",
    EX_ADVANCE_PUSH_FAILED: "advance-phase --push: the handover commit landed locally but `git push` failed — NOT rolled back; fix connectivity/remote and re-run the push command printed in the [BLOCKED] message",
    EX_ADVANCE_SRS_VOCABULARY_ILLEGAL: "advance-phase (P1 exit): SRS.md's machine-readable NFR block uses a `type:` outside ALL_NFR_TYPES or a `dimension:` that names no scored dimension — fix the value in SRS.md; it is refused here rather than in Phase 2, where it would already be locked into an approved deliverable",
    EX_ADVANCE_DELIVERABLE_ANCHOR_BROKEN: "advance-phase: a deliverable's first line no longer starts with the H1 anchor its path declares in DELIVERABLE_ANCHORS — the Phase 1/2 orchestrator reloads it with that anchor and would abort after 3 attempts; fix the H1 in the named file",
    EX_CI_RED: "verify-ci: GitHub Actions reports at least one failing run for the pushed commit — the push landed, the build did not; fix the named job(s) and re-push before advancing",
    EX_CI_VERDICT_UNAVAILABLE: "verify-ci: the CI verdict could not be obtained (no gh, no network, no origin remote, or no run has appeared yet) — INFRA, not a pass; re-run once CI has reported",
    EX_GATE_VERIFY_FAILED: "verify-gate: at least one of the gate's three checks (last_gate, spec-coverage, crg-arch) failed — the verdict is recorded as FAIL in .methodology/gate_verify.jsonl; fix the named check and re-run",
    EX_ADVANCE_GATE_VERDICT_MISSING: "advance-phase: the exit gate has no PASS verdict recorded for the tree being advanced — run verify-gate against this tree; a verdict measured on a different tree is not a verdict for this one",
    EX_STEP_PRECONDITION_BLOCKED: "run-fr-step: the step correctly did nothing because its precondition was not met (a refactor step cannot run on a red baseline) — this is not an agent-logic error and re-dispatching it changes nothing; repair the named baseline failure, or revert the step that produced it, then re-run",
    EX_STEP_REPEATED_FAILURE: "run-fr-step: this (FR, step) pair has already failed with an identical signature as many times as the in-process retry allows — refusing to spend another dispatch on a failure that has not changed; read .methodology/degradations.jsonl for the signature and fix the underlying cause",
    EX_ADVANCE_ENTRY_OBLIGATIONS: "advance-phase: the preflight simulated at the phase being entered reports findings that would block entry there — the [BLOCKED] table names each one by check, rule and file:line. state.json was NOT advanced: a project whose current_phase names a phase its own entry preflight rejects is a state with no truth value. Resolve the listed findings and re-run",
    EX_ADVANCE_UNCOMMITTED_DELIVERABLES: "advance-phase: delivered files differ from HEAD, so the commit about to record this phase does not contain the tree the phase's checks were measured on — the [BLOCKED] list names each file. Harness bookkeeping and the files this command rewrites itself are excluded. Commit the listed work (or gitignore it, if it is generated at runtime) and re-run",
    EX_RETIRED_FEATURE_FLAG: "run-gate: .methodology/harness_config.json still switches a dimension off (features.<key>: false). No dimension can be excluded from a gate any more — a dimension is measured, or the gate blocks and the run routes to repair. Remove the named key; if the tool genuinely cannot run here, that is an INFRA block with a repair route, not a scoring exemption",
    EX_PHASE_RECORD_NOT_WRITTEN: "advance-phase: the phase advanced and the handover commit was made, but state.json carries no phase_completed[N] record — the fact naming the commit, the enforcer and the tree it was judged on is the framework's to write and it is not there. A project reached its terminal phase missing one such entry this way. Re-run advance-phase for that phase",
    EX_ADVANCE_SCAFFOLDED_MANIFEST_UNFINISHED: "advance-phase: requirements.txt (or requirements-dev.txt) was scaffolded by this framework from the project's own SSOTs, stamped 'REVIEW AND PIN VERSIONS BEFORE COMMIT', and still ships dependencies with no version. Read the extracted list against SAD.md/SPEC.md/SRS.md — a runtime the SSOT declares that the scaffold could not name is missing from it, not merely unpinned — pin every line, then re-run",
    EX_FR_STEP_PHANTOM_ABORT: "run-fr-step: a PHANTOM-module signature was found in the sub-agent's GATE1 output — SAB.json declares a module the codebase does not implement. Resolve each phantom by either (a) implementing the module and re-running, or (b) `python3 harness_cli.py amend-sab --project <REPO> --resolve-phantom <declared> --to <target>|--drop --reason \">=20 chars\"`, then re-run. This is NOT the UNREGISTERED direction (exit 25) — the two have distinct remediation channels; see EX_FR_STEP_INFRA_ABORT for the code→SAB direction",
    EX_ADVANCE_SAB_PLACEMENT_UNDECLARED: "advance-phase: .methodology/SAB.json places modules in layers that SAD.md §5 neither declares nor implies from your own layer names — this framework wrote them there, and drift detection charges import violations against whichever layer it chose. Declare the layer in SAD.md §5's SAB block (or drop the module from the baseline), regenerate SAB.json with scripts/generate_sab.py --overwrite, then re-run",
    EX_ADVANCE_MANIFEST_MISSING_DECLARED_TOOL: "advance-phase: .methodology/env_contract.json names tools this project needs that no delivered manifest installs — the environment the gate measured in cannot be rebuilt from what the project ships. Add each named distribution to requirements.txt (or requirements-dev.txt / pyproject.toml), then re-run",
    EX_ADVANCE_CONSTRAINT_UNCONFIGURED: "advance-phase --completed 2: the SAB declares an architecture constraint that a tool this framework runs decides, and this project has not configured that tool to decide it — most often a constraint about layering or a forbidden import with no matching [importlinter:contract:…] section. Write the config the block names (or drop the declaration from SAD.md §5's SAB block), then re-run. Phase 3 onward raises the same fact inside finalize-gate",
    EX_ADVANCE_TEMPLATE_EXAMPLE_DELIVERED: "advance-phase: a value this framework wrote into the deliverable as an EXAMPLE is still there — one of templates/TEST_INVENTORY.yaml's `*_example_*` test names, or a module path from the SAB template whose root package this project does not deliver. Replace each one named in the block with this project's own name; every later check reads them as if they were yours",
    EX_ADVANCE_MILESTONE_NOT_GREEN: "advance-phase: this phase's push-milestone has no record of landing on a green build — the push failed, or CI reported red or no verdict. Run the push-milestone the block names; its [BLOCKED] output names the failing CI job",
    EX_ADVANCE_DECLARED_TESTS_UNDELIVERED: "advance-phase --completed 4: a test TEST_SPEC.md declares outside every FR's rows (an NFR section, the Deferred to Downstream Phases table) has no passing result — write it; `harness_cli.py undelivered-tests --non-fr` lists them",
    EX_ADVANCE_STRAY_TEST_FILES: "advance-phase: a test or source file sits in the root the framework does not measure (root tests/ or src/ beside a populated 03-development one, or the reverse) — the suite never runs it; move it into the measured root (`git mv`), the [BLOCKED] message lists them",
    EX_FR_STEP_ACCOUNT_LIMIT: "run-fr-step: a dispatch met the account's usage limit (the CLI's \"You've hit your ... limit\" notice). Nothing in the project was judged — resume the run after the reset the notice names; no code or tree change is needed or wanted",
    EX_ADVANCE_REVIEWED_DELIVERABLE_CHANGED: "advance-phase: a deliverable Agent B reviewed in an earlier, closed phase has changed since that review, and the change has not been reviewed — the phase's Advance step sends it to a change review (`harness_cli.py stale-approvals --before N` lists them; review-change-context + write-approval --bind-context record it)",
    EX_ADVANCE_SPEC_CITATION_OFF_CONTENT: "advance-phase: a Phase 1 deliverable cites SPEC.md by a line number that lands on a blank line, a table separator, or past the end of the file — the citation means a neighbouring line. Open SPEC.md at each named number and correct the citation to the line that carries the content",
    EX_HARNESS_BUG: "[HARNESS-BUG] — a defect in harness-methodology's own code: an uncaught exception at the crash boundary (core/errors.py), or the same banner surfacing through a sub-agent's GATE1 output (run-fr-step); not a project quality failure, and no re-run will clear it",
    EX_KEYBOARD_INTERRUPT: "Interrupted — Ctrl-C, or SIGTERM from `kill <PID>` "
                           "(Round 66: the run unwinds and reaps what it started)",
}
