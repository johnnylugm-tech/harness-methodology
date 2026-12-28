// sim_runner.test.mjs — executes all 9 generated workflow files (the 8 phases
// and run-all.js) under the simulation testbed (Round 12 站1; run-all joined in
// Round 27 站6). First run of this testbed caught two
// LIVE migration regressions the Round-11 equivalence pins (meta.phases /
// agent labels / CLI-command sets) could not see:
//   - phase4: p4MidPushed/p4MidThreshold declarations dropped by station-3a
//     (ReferenceError the moment ≥50% FRs pass Gate 1);
//   - phase6: MAX_OUTER_ATTEMPTS declaration missing after station-4's A/B
//     unification injected the shared persistApproval (ReferenceError at the
//     first approval write — after peer review already passed).
// Both are pinned by dedicated regression tests below.

import { test } from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'

import { runWorkflow, makeHappyResponder, nullResponder, throwingResponder, relayFrame, relayIndex, simHuntPairs } from './sim_runner.mjs'

const REPO = join(dirname(fileURLToPath(import.meta.url)), '..', '..', '..')
const WF = (name) => join(REPO, '.claude', 'workflows', name)

const PHASE_FILES = [
  'phase1-requirements.js',
  'phase2-architecture.js',
  'phase3-implementation.js',
  'phase4-testing.js',
  'phase5-verification.js',
  'phase6-quality.js',
  'phase7-risk.js',
  'phase8-config.js',
]

// Round 27 站6: run-all.js joins the scenarios that sweep every workflow. It was
// absent for its whole existence, which is backwards — it is the one file an
// unattended run actually executes, and the eight above are its inputs. The
// 2026-07-30 incident (a transient transport error 83 dispatches / 3h into a
// run, taking the whole thing down) happened inside a file no scenario here had
// ever loaded; the fix commit's own words were "Confirmed sim_runner.test.mjs
// never exercised run-all.js at all".
//
// Kept separate from PHASE_FILES rather than appended to it: the dispatch-count
// spec below compares run-all's total against the sum of the EIGHT, and folding
// run-all into that list would have it compared against itself.
const ALL_WORKFLOW_FILES = [...PHASE_FILES, 'run-all.js']

// run-all reads state.json's cursor before it does anything else, so a sweep
// that wants it to actually execute phases has to answer that read.
const sweepOverrides = (name) =>
  name === 'run-all.js' ? [cursorAt(1), ...happyOverrides()] : happyOverrides()

// ---- happy-path scenario pack ---------------------------------------------
// Text-verdict protocol tokens measured from the generated files (grep
// /[A-Z_]+:\s*PASS/): each override answers the exact string its call site
// regex-tests. Schema calls are answered by makeHappyResponder's synthesizer;
// the string overrides below are skipped for schema calls by the runner's
// foot-gun guard.
const LONG_REASON = 'Substantive peer-review justification for the simulated '
  + 'deliverable, well over one hundred characters long so the length gate '
  + 'passes cleanly.'
const PEER_JSON = JSON.stringify({
  verdicts: ['QUALITY_REPORT.md', 'RELEASE_NOTES.md', 'FINAL_SIGN_OFF.md', 'quality_manifest']
    .map((d) => ({ deliverable: d, review_status: 'APPROVE', reason: LONG_REASON, citations: [d + ':1'], gaps: [] })),
})
const B_JSON = JSON.stringify({
  review_status: 'APPROVE',
  reason: 'Substantive justification exceeding forty characters for the simulated review.',
  citations: ['SRS.md:1'],
  docs_embedded: ['SRS.md'],
  gaps: [],
})
const SBR_JSON = JSON.stringify({
  status: 'ok', review_status: 'APPROVE', gaps: [],
  escalation_action: 'approve', escalation_reason: '', b2_verification: 'pass',
})

function happyOverrides() {
  return [
    { match: /^preflight/, respond: 'PREFLIGHT: PASS' },
    { match: /^sync/, respond: 'SYNC: PASS' },
    // 'ADR-CONSTITUTION: PASS' also satisfies the unanchored
    // /CONSTITUTION:\s*PASS/ used by phase1 — one string, both call sites.
    { match: /^constitution/, respond: 'ADR-CONSTITUTION: PASS' },
    { match: /^advance/, respond: 'ADVANCE: PASS' },
    { match: /^push|^milestone|final-push/, respond: 'PUSH: PASS — MILESTONE: PASS' },
    { match: /fwdref|forward/, respond: 'FWDREF: PASS' },
    { match: /aci/, respond: '[check-artifact-consistency] OK — ACI: PASS' },
    { match: /sab/, respond: 'SAB: PASS' },
    { match: /^peer-review/, respond: 'Peer review complete.\n' + PEER_JSON },
    { match: /^sbr-/, respond: 'Validation done.\n' + SBR_JSON },
    { match: /^b-\d+-r/, respond: 'B review done.\n' + B_JSON },
    // persistApproval/writeApprovalJson are schema calls on all three callers
    // (phase1/phase2/phase6) now — a plain-string respond is silently
    // skipped by the schema-call guard above (line ~110 in sim_runner.mjs),
    // which used to fall through to the generic VERDICT_SCHEMA synthesizer's
    // `{ pass: true, reason: 'GATE1_VERIFIED_PASS' }`. That was invisible
    // while the workflow trusted `res.pass` (also true), but the fix for
    // the wf_53d055ce-d0b-class bug (2026-08-01) checks `res.reason` for
    // the literal `[write-approval] OK` string instead, so the mock must
    // actually carry it there.
    { match: /^persist|^write-approval/, respond: { pass: true, reason: '[write-approval] OK — wrote approval JSON (137 bytes)' } },
  ]
}

/** origin/main does not contain main: what a rejected push leaves behind. */
const NOT_ON_ORIGIN = { match: /^sync-verify/, respond: { rc: 1 } }

/** meta.phases titles declared at the top of a generated file. */
async function declaredPhases(file) {
  const src = await readFile(file, 'utf8')
  const metaBlock = src.slice(0, src.indexOf('\n}\n') + 3)
  return [...metaBlock.matchAll(/title:\s*'([^']+)'/g)].map((m) => m[1])
}

// ---- 1. happy path: every declared phase is reached, no error return ------
for (const name of ALL_WORKFLOW_FILES) {
  test(`happy path — ${name} runs to completion through every declared phase`, async () => {
    const file = WF(name)
    const { result, events } = await runWorkflow(file, makeHappyResponder(sweepOverrides(name)))
    assert.ok(result && typeof result === 'object', 'workflow must return an object')
    assert.equal(result.error, undefined,
      `no error on the happy path (got: ${JSON.stringify(result).slice(0, 200)})`)
    assert.equal(result.session_limit_blocked, undefined)
    assert.equal(result.__fell_through, undefined,
      'workflow must end via its own return statement, not fall off the end')
    const declared = await declaredPhases(file)
    assert.ok(declared.length >= 5, `meta.phases parse sanity (${declared.length})`)
    for (const title of declared) {
      assert.ok(events.phases.includes(title),
        `declared phase "${title}" was never reached (reached: ${events.phases.join(' → ')})`)
    }
    assert.equal(events.phases[0], declared[0], 'first phase reached = first declared')
  })
}

// ---- 2. null agent (session-limit / terminal API error shape) --------------
// The runtime returns null from agent() on session limits. Every file must
// degrade to a structured return — never a throw, never a fall-through.
for (const name of ALL_WORKFLOW_FILES) {
  test(`null-agent — ${name} degrades to a structured error return`, async () => {
    const { result } = await runWorkflow(WF(name), nullResponder)
    assert.ok(result && typeof result === 'object')
    assert.ok(result.error || result.session_limit_blocked,
      `expected error/session_limit_blocked shape, got: ${JSON.stringify(result).slice(0, 200)}`)
  })
}

// ---- 2b. run-all.js top-level boundary — a thrown agent() must degrade to a
// structured error, never an unhandled rejection. loadFileViaPython's retry
// loop already caught this class of failure in one call site (the 2026-07-30
// incident: 83 dispatches / 3h in, a transient "Connection closed mid-response"
// crashed the whole unattended run). run-all.js's OWN phase-driver loop
// (_render_driver() in spec_runall.py) had no equivalent boundary — any
// uncaught throw from ANY call site inside a phase, known or future, still
// crashed the entire script. When this test was written it was the ONLY thing
// here that loaded run-all.js; Round 27 站6 added the file to the happy-path and
// null-agent sweeps as well, so this case is now the specific one, not the only
// one.
test('run-all: phase-cursor agent() throwing degrades to a structured error, not a rejected promise', async () => {
  const overrides = [
    { match: /^phase-cursor$/, respond: () => { throw new Error('API Error: Connection closed mid-response.') } },
  ]
  const { result } = await runWorkflow(WF('run-all.js'), makeHappyResponder(overrides))
  assert.ok(result && typeof result === 'object', 'must resolve, not reject')
  assert.ok(result.error, `expected a structured error return, got: ${JSON.stringify(result).slice(0, 200)}`)
})

test('run-all: an uncaught throw from inside a phase degrades to a structured error, not a crash', async () => {
  // Targets phase1's one-shot ENTRY-CHECK/PREFLIGHT dispatch (label 'preflight')
  // rather than the A/B loop's 'a-1-r1' — that loop already has its own
  // try/catch (runSubTask, js_blocks.py) and absorbs a single-round throw by
  // retrying, so it never reaches the boundary this test is pinning. The
  // one-shot preflight call has no such protection.
  const overrides = [
    { match: /^phase-cursor$/, respond: { current_phase: 1 } },
    { match: /^preflight/, respond: () => { throw new Error('API Error: Connection closed mid-response.') } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('run-all.js'), makeHappyResponder(overrides))
  assert.ok(result && typeof result === 'object', 'must resolve, not reject')
  assert.ok(result.error, `expected a structured error return, got: ${JSON.stringify(result).slice(0, 200)}`)
})

// ---- 3. hallucinated schema verdict (GATE1 verify) --------------------------
// Round 12 站2a: the verdict is derived from the echoed deterministic stdout
// ONLY. A hallucinated schema pass:false can no longer veto a PASS manifest
// (wf_53d055ce-d0b incident shape — v2.13.3's prose claimed this but its code
// still ANDed the boolean; the sim pinned that contradiction and 站2a fixed
// it). Covers phase3 (TDD loop) and phase5 (render_per_fr_delta family, the
// P4/P5/P7/P8 shared renderer).
for (const name of ['phase3-implementation.js', 'phase5-verification.js']) {
  test(`${name} GATE1 verify: hallucinated pass:false is ignored — deterministic PASS stdout wins`, async () => {
    const overrides = [
      { match: /^gate1-verify-/, respond: { pass: false, reason: 'GATE1_VERIFIED_PASS' } },
      ...happyOverrides(),
    ]
    const { result } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.equal(result.error, undefined,
      `FR must pass on the deterministic stdout (got: ${JSON.stringify(result).slice(0, 200)})`)
  })
}

// Inverse guard: a hallucinated pass:true cannot rescue a FAIL stdout.
test('phase3 GATE1 verify: hallucinated pass:true cannot rescue a deterministic FAIL stdout', async () => {
  const overrides = [
    { match: /^gate1-verify-/, respond: { pass: true, reason: 'GATE1_VERIFIED_FAIL score=71.4' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.ok(result.error, 'FR must fail on the deterministic FAIL stdout')
  assert.match(result.error, /Gate 1/i)
})

// ---- 3b. [HARNESS-BUG] banner (Round 13 站0 crash boundary) ----------------
// A sub-agent whose GATE1 log contains harness_cli.py's new [HARNESS-BUG]
// banner (core/errors.py — an uncaught exception in harness code, NOT a
// project quality problem) must abort the FR loop with harness_bug_detected,
// not fall through to the deterministic-verdict read as an ordinary FAIL.
test('phase3 TDD loop: [HARNESS-BUG] banner in the GATE1 log aborts the FR loop (not a code-quality FAIL)', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 70, final_line: 'FR-01 GATE1: FAIL — harness-methodology itself crashed\n[HARNESS-BUG] ValueError: foo\n  This is a bug in harness-methodology itself\n  Crash bundle: .methodology/crash/x.json' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.harness_bug_detected, true, JSON.stringify(result).slice(0, 200))
  assert.match(result.message, /harness-methodology itself crashed/)
})

// The reverse, which is the half that had no test and let the FR-04 false
// positive ship: prose that CONTAINS the banner while the command succeeded
// must not abort. That is exactly the proof-by-absence summary R66 found in a
// passing run ("No [FATAL] / [HARNESS-BUG] / [BLOCKED] AAP-INFRA in any log"),
// and the shape four regex revisions kept trying to exclude by wording.
test('phase3 TDD loop: prose quoting the banner does not abort when rc says it succeeded', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 0, final_line: 'FR-01 GATE1: PASS — no [FATAL] / [HARNESS-BUG] / [BLOCKED] in any log\n[HARNESS-BUG] ValueError: foo\n  This is a bug in harness-methodology itself' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.notEqual(result.harness_bug_detected, true,
    'the command exited 0 — quoting the banner in a summary is not a crash')
  assert.notEqual(result.dispatch_structurally_broken, true)
  assert.notEqual(result.infra_abort, true)
})

// ---- 3b'. the SAME crash, reported by an agent that followed its prompt ----
// Round 70 站3. The fixture above is an agent that pasted the banner verbatim
// — which spec_phase3.py's own R66 clause forbids ("in final prose do NOT
// write [HARNESS-BUG] ... verbatim"), and whose GATE1 failure case tells the
// agent to report a sentence that contains neither bracketed tag nor banner
// line. So the detector fired only for an agent that disobeyed, and the four
// regex revisions between 2026-08-19 and 2026-08-23 were all tuned against
// that one disobedient shape.
//
// run-fr-step exits 70 on a harness crash (cli/exit_codes.EX_HARNESS_BUG, and
// since 站2 also for a banner it finds in its own sub-agent's output). The
// launch line captures it and the agent carries the integer; the prompt's
// prose is no longer load-bearing.
test('phase3 TDD loop: a harness crash reported by an obedient agent (rc only) still aborts', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 70, final_line: 'FR-01 GATE1: FAIL — harness-methodology itself crashed, escalate to human (see crash bundle path)' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.harness_bug_detected, true, JSON.stringify(result).slice(0, 200))
})

test('phase3 TDD loop: a structurally-broken dispatch is rc 23, not a phrase', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 23, final_line: 'FR-01 GATE1: FAIL — escalate to human' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.dispatch_structurally_broken, true, JSON.stringify(result).slice(0, 200))
})

// Round 102 站3 — rc 25 no longer aborts phase 3: the FR is PARKED (not
// failed), the loop continues, and parked FRs are re-attempted after the
// remaining FRs run — an intervening FR may have repaired the state
// (taskq-done FR-01: its blockers were delivered by FR-02's own run, and
// nothing ever re-checked FR-01). The re-attempt label is `gate1-retry-*`.
test('phase3 TDD loop: rc 25 parks the FR; a repaired state lets it pass on re-attempt', async () => {
  const overrides = [
    // The main chain keeps hitting the precondition; the re-attempt finds it
    // repaired (happy responder) and passes.
    { match: /^tdd-/, respond: { rc: 25, final_line: 'FR-01 GATE1: FAIL — infra-class fatal, amend project state' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.infra_abort, undefined,
    'rc 25 is parked in phase 3, not an abort — got ' + JSON.stringify(result).slice(0, 200))
  assert.notEqual(result.harness_bug_detected, true, 'INFRA is project state, not a harness defect')
  assert.ok(Array.isArray(result.gate1_pass) && result.gate1_pass.includes('FR-01'),
    'the parked FR must pass when the re-attempt finds the state repaired — got '
    + JSON.stringify(result).slice(0, 200))
  assert.equal(result.phase_complete, true, JSON.stringify(result).slice(0, 200))
})

test('phase3 TDD loop: rc 25 with the state still broken halts as gate1-parked, not a quality fail', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 25, final_line: 'FR-01 GATE1: FAIL — infra-class fatal, amend project state' } },
    // The re-attempt hits the same wall: the state was NOT repaired.
    { match: /^gate1-retry-/, respond: { rc: 25, final_line: 'FR-01 GATE1: FAIL — infra-class fatal, amend project state' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.match(String(result.halt_step || ''), /gate1-parked/,
    'a still-parked FR must halt the phase with the gate1-parked shape — got '
    + JSON.stringify(result).slice(0, 300))
  assert.notEqual(result.harness_bug_detected, true)
  assert.match(String(result.error || ''), /still state-blocked/,
    'the halt must say the FRs are still state-blocked, not code-failed')
  assert.match(String(result.error || ''), /run-fr-step --phase 3 --fr-id/,
    'the halt must carry a resume command a human can actually run — '
    + 'harness_cli.py registers no resume-fr-step (Round 111 站F2)')
})

test('phase3 TDD loop: an ordinary Gate 1 failure (rc 1) is not an abort', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 1, final_line: 'FR-01 GATE1: FAIL — coverage 71%' } },
    { match: /^gate1-verify-/, respond: { pass: false, reason: 'GATE1_VERIFIED_FAIL score=71.4' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.notEqual(result.harness_bug_detected, true)
  assert.notEqual(result.dispatch_structurally_broken, true)
  assert.ok(result.error, 'it must still fail the gate, just not as a terminal abort')
  // Round 85 站3: that halt now states its own owner. `verify_gate1_qc.py`
  // reads the project's manifest and nothing else, and the two ways to reach
  // this halt without a manifest verdict exit before it (the two tests below).
  assert.equal(result.owner, 'project', JSON.stringify(result).slice(0, 200))
})

// Round 85 站2. FR_STEP_SCHEMA has described rc as "-1 if it never finished"
// since Round 70 站3 and nothing read it: the wrapper kills its background
// run-fr-step at the poll cap, run-fr-step never writes a gate1 entry,
// verify_gate1_qc.py prints GATE1_VERIFIED_FAIL, and a run that reached no
// verdict was filed as a Gate 1 quality failure — with 站3's attribution, as
// the PROJECT's. Round 85 站1 read that chain as "run-all.js misjudges rc=-1
// as FAIL" and raised the cap; `passed` never consults rc at all.
test('phase3 TDD loop: a poll-cap kill (rc -1) is not a gate verdict', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: -1, final_line: 'FR-01 GATE1: PASS — wrapper killed at the poll cap' } },
    { match: /^gate1-verify-/, respond: { pass: false, reason: 'GATE1_VERIFIED_FAIL score=None' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.fr_step_timeout, true, JSON.stringify(result).slice(0, 300))
  assert.equal(result.halt_step, 'fr-step-timeout')
  assert.ok(!(result.gate1Fail || []).includes('FR-01'),
    'a step that produced no verdict must not be recorded as a Gate 1 failure')
  assert.equal(result.owner, undefined,
    'why the step hung is not something this halt can know — unknown is the answer')
})

// The reason this check sits AFTER the manifest read rather than beside its
// three siblings in render_terminal_abort_detectors: the kill can land just
// after run-fr-step wrote quality_complete=True, and then the FR really did
// pass. The manifest stays the authority; -1 only decides what a NON-pass means.
test('phase3 TDD loop: rc -1 with a PASS already in the manifest still passes', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: -1, final_line: 'FR-01 GATE1: PASS — wrapper killed at the poll cap' } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.notEqual(result.fr_step_timeout, true,
    'the manifest said PASS — a late kill did not undo it')
})

// Round 85 站2. The verifier dispatch had no session guard: a quota cap
// returns null, String(null || '') does not start with GATE1_VERIFIED_PASS,
// and the rate limit was recorded as a Gate 1 quality failure.
test('phase3 TDD loop: a rate-limited verifier is a session block, not a Gate 1 FAIL', async () => {
  const overrides = [
    { match: /^tdd-/, respond: { rc: 0, final_line: 'FR-01 GATE1: PASS' } },
    { match: /^gate1-verify-/, respond: null },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
  assert.ok(!(result.gate1Fail || []).includes('FR-01'))
})

// ---- 3c. Sync verdict FAIL branch (Round 28) -------------------------------
// render_sync_verified()'s regex early-return was zero-covered: every happy
// pack answers 'SYNC: PASS' (line 62 above), so no test ever exercised the
// FAIL path — for any of the 6 phases that already used it, and now P8
// (Round 28 migrated P8 off the unconditional render_sync(), which had no
// verdict check at all — the one phase-exit push in the pipeline with no
// safety net). phase7 is the simplest consumer (Sync is its last phase box).
test('phase7 Sync: a FAIL verdict early-returns an error (post-advance push did not PASS)', async () => {
  const overrides = [
    NOT_ON_ORIGIN, { match: /^sync-\d+$/, respond: 'SYNC: FAIL — simulated push rejection' },
    ...happyOverrides(),
  ]
  const { result, events } = await runWorkflow(WF('phase7-risk.js'), makeHappyResponder(overrides))
  assert.ok(result.error, 'a Sync FAIL must produce a structured error, not a silent pass-through')
  assert.match(result.error, /post-advance push did not PASS/)
  // Round 43 站3: the step now retries WITH repair authority before giving up.
  // A content blocker needs a second attempt after the fix; an unbounded loop
  // would spin on a blocker no agent can clear.
  const attempts = events.agents.filter((a) => /^sync-\d+$/.test(a.label)).length
  assert.equal(attempts, 3, 'Sync must exhaust its bounded retry, not stop at one')
})

// Round 43 站3: [HARNESS-BUG] is not a project blocker. Retrying it buys the
// same crash, and "fixing" the project aims CODE-FIX at a defect that is not
// there (Round 13 站2's routing rule).
test('phase7 Sync: [HARNESS-BUG] stops the loop instead of retrying', async () => {
  const overrides = [
    NOT_ON_ORIGIN, { match: /^sync-\d+$/, respond: 'SYNC: FAIL — harness-methodology itself crashed\n[HARNESS-BUG] ValueError: foo\n  This is a bug in harness-methodology itself\n  Crash bundle: .methodology/crash/x.json' },
    ...happyOverrides(),
  ]
  const { result, events } = await runWorkflow(WF('phase7-risk.js'), makeHappyResponder(overrides))
  assert.equal(result.harness_bug_detected, true, JSON.stringify(result).slice(0, 200))
  assert.equal(result.step, 'sync')
  const attempts = events.agents.filter((a) => /^sync-\d+$/.test(a.label)).length
  assert.equal(attempts, 1, 'a harness crash must stop the loop on the first sighting')
})

// ---- 4. garbage B response no longer crashes the A/B machine ---------------
// parseAgentJson THROWS on JSON-less text; runSubTask's fallback
// `sbrResult.b2 || parseAgentJson(bResult, ...)` had no catch, so when BOTH
// the B agent and the structured_b_review validator returned prose without
// JSON, the throw escaped and killed the run. This test used to pin that as
// current behaviour, with the note that the graceful-degrade fix was a Round
// 12 station-2 / audit-doc item rather than a sim change.
//
// Round 28's top-level boundary is that fix, arriving from the layer where it
// belongs: the failure is not specific to the A/B machine — any throw anywhere
// in a standalone phase file ended the run the same way. The diagnosis (the
// throw is real and is not caught locally) still holds; what changed is that
// PARSE_FAIL now leaves through a structured return the operator can read.
test('phase1 A/B machine: JSON-less B + JSON-less validator degrade to a structured error', async () => {
  // first-match-wins: these two shadow the happy pack's b-/sbr- entries.
  const overrides = [
    { match: /^b-\d+-r/, respond: 'I looked at the document and it seems fine to me.' },
    { match: /^sbr-/, respond: 'The validator could not produce output today.' },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(overrides))
  assert.ok(result.error, `expected a structured error, got: ${JSON.stringify(result).slice(0, 200)}`)
  assert.match(result.error, /PARSE_FAIL/,
    'the boundary must carry the original failure through, not replace it with a generic message')
  assert.equal(result.crashed, true, 'a throw is reported as a crash, not as an ordinary verdict')
})

// ---- 5. schema response missing required fields ----------------------------
test('phase8 preflight: schema reply missing `pass` degrades to a structured error return', async () => {
  const overrides = [{ match: /^preflight/, respond: {} }]
  const { result } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder(overrides))
  assert.ok(result.error)
  assert.match(result.error, /preflight/i)
})

// ---- 5b. loadFileViaPython: agent() throws mid-retry (transport error) -----
// Bug: js_blocks.py's render_load_file_via_python() called agent() with no
// try/catch, so a thrown error (API disconnect, rate limit) escaped the
// retry loop and crashed the whole workflow instead of retrying — even
// though the loop already has maxAttempts machinery for exactly this class
// of bad outcome. Every sibling retry loop in this codebase (persistApproval,
// abLoop, runSubTask, gate loops) already wraps agent()/dispatch() in
// try/catch (the "Bug #2" convention); loadFileViaPython was the outlier.
// Targets P2 Peer Review's SAD.md reload (run-all.js: peerReload defaults to
// all three P2 deliverables when peerModified is unset), the exact call site
// that crashed in production (label loadpy-02-architecture-SAD-md-a1).
test('phase2 loadFileViaPython: agent() throwing on attempt 1 retries instead of crashing the workflow', async () => {
  let loadpyCalls = 0
  const overrides = [
    { match: /^loadpy-/, respond: (call) => {
        loadpyCalls++
        if (loadpyCalls === 1) throw new Error('API Error: Connection closed mid-response.')
        const m = call.prompt.match(/--expect-prefix\s+"([^"]+)"/)
        const heading = m ? m[1].replace(/^#\s*/, '') : 'Simulated Document'
        return relayFrame('content',
          `# ${heading}\n\n` + 'simulated document body for the workflow logic testbed. '.repeat(4))
      } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase2-architecture.js'), makeHappyResponder(overrides))
  assert.equal(result.error, undefined, `expected the throw to be retried, got: ${JSON.stringify(result).slice(0, 200)}`)
  assert.ok(loadpyCalls >= 2, 'the throwing first attempt must be retried, not fatal')
})

// ---- 6. regression pins for the two testbed-caught migration bugs ----------
test('phase4 regression pin: p4Mid declarations exist — mid-milestone branch executes without ReferenceError', async () => {
  // 3 FRs, fast-path passes none -> the full loop passes them one by one;
  // after FR-02 gate1Pass.length=2 ≥ ceil(3/2)=2 AND < 3, so the
  // p4MidPushed branch fires mid-loop (the branch only exists in the full
  // loop — the fast-path loop deliberately has no mid-milestone check).
  const frs = ['FR-01', 'FR-02', 'FR-03']
  const overrides = [
    { match: /^delta-fastpath$/, respond: { pass_fr_ids: [], fail_fr_ids: frs } },
    // CTX_SCHEMA only — ctx-check's VERDICT call falls through to the
    // synthesizer.
    { match: /^load-ctx/, respond: { fr_ids: frs, fr_count: frs.length } },
    ...happyOverrides(),
  ]
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), makeHappyResponder(overrides))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.ok(events.agents.some((a) => a.label === 'milestone-p4-mid'),
    'the ≥50% mid-milestone branch must actually dispatch (proves the declarations exist)')
})

test('phase6 regression pin: persistApproval executes without ReferenceError (MAX_OUTER_ATTEMPTS declared)', async () => {
  const { result, events } = await runWorkflow(WF('phase6-quality.js'), makeHappyResponder(happyOverrides()))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.ok(events.agents.some((a) => a.label.startsWith('write-approval')),
    'approval writes must have been dispatched (the persistApproval body ran)')
})

// ---- 6. Gate 2/3/4 PASS semantics (Round 18 站4) ---------------------------
// render_gate_loop's verdict was zero-covered here: the precheck's
// VERDICT_SCHEMA call falls through to the happy synthesizer's {pass:true},
// so every prior test skipped the round loop entirely and never exercised
// what makes a phase-exit gate PASS. That blind spot is exactly where
// 9b5f7cf shipped a precheck keyed on manifest.quality_complete — a flag
// written from the SSI dimension score BEFORE finalize-gate's Phase Truth
// check runs, and never reverted — which 64d8ea9 had to replace two commits
// later with state.json.last_gate. --check, the golden fixtures, and the
// 52-test workflowgen suite were all green for both versions: they compare
// generator output to generator output and cannot see a wrong premise.
const EXIT_GATES = [
  ['phase3-implementation.js', 2],
  ['phase4-testing.js', 3],
  ['phase6-quality.js', 4],
]

for (const [name, gate] of EXIT_GATES) {
  const precheck = new RegExp(`^gate${gate}-precheck$`)
  const verify = new RegExp(`^gate${gate}-verify-r`)
  const roundAgent = new RegExp(`^gate${gate}-r\\d`)

  test(`${name} Gate ${gate}: pre-flight PASS skips the round loop`, async () => {
    const overrides = [
      { match: precheck, respond: { pass: true, reason: 'last_gate >= N' } },
      ...happyOverrides(),
    ]
    const { events } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.equal(events.agents.filter((a) => roundAgent.test(a.label)).length, 0,
      `the round loop re-dispatched despite a finalized gate — the repeated `
      + `round-1 respawn 9b5f7cf exists to prevent`)
  })

  test(`${name} Gate ${gate}: pre-flight FAIL enters the round loop`, async () => {
    const overrides = [
      { match: precheck, respond: { pass: false, reason: 'not finalized' } },
      { match: verify, respond: { verify_rc: 0, detail: 'sim' } },
      ...happyOverrides(),
    ]
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.ok(events.agents.some((a) => roundAgent.test(a.label)),
      'an unfinalized gate must still run its orchestrator round')
    assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
    assert.ok(events.logs.some((l) => l.includes(`Gate ${gate} PASS`)),
      'verify-gate rc=0 is the PASS condition (Round 38: one command, one number,\n'
      + 'and a verdict on disk carrying the tree it was measured on)')
  })

  test(`${name} Gate ${gate}: a non-zero verify_rc cannot PASS (the 9b5f7cf premise)`, async () => {
    const overrides = [
      { match: precheck, respond: { pass: false, reason: 'not finalized' } },
      // Phase Truth still blocking: the SSI dims may well have scored, which
      // is precisely the state manifest.quality_complete reported as done.
      { match: verify, respond: { verify_rc: 12, detail: 'phase truth 69%' } },
      ...happyOverrides(),
    ]
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.ok(!events.logs.some((l) => l.includes(`Gate ${gate} PASS`)),
      `Gate ${gate} reported PASS while state.json.last_gate says it was never `
      + `finalized — advance-phase would then hit the same block downstream`)
    assert.ok(result.error, 'a gate that never passes must return a structured error')
  })

  test(`${name} Gate ${gate}: a nonzero D4 exit code cannot PASS`, async () => {
    const overrides = [
      { match: precheck, respond: { pass: false, reason: 'not finalized' } },
      { match: verify, respond: { last_gate_ok: true, d4_rc: 1, crg_rc: 0, detail: 'spec-coverage below threshold' } },
      ...happyOverrides(),
    ]
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.ok(!events.logs.some((l) => l.includes(`Gate ${gate} PASS`)),
      'spec-coverage-check failing must veto the gate even when last_gate is set')
    assert.ok(result.error)
  })

  test(`${name} Gate ${gate}: a nonzero CRG exit code cannot PASS`, async () => {
    // Same shape as the D4 test above — CI's standalone "CRG Architecture
    // Gate (P3+)" job enforces architecture score >= threshold as an
    // absolute floor on every push; the local gate must veto on it too, not
    // just fold it into the (dilutable) composite score.
    const overrides = [
      { match: precheck, respond: { pass: false, reason: 'not finalized' } },
      { match: verify, respond: { last_gate_ok: true, d4_rc: 0, crg_rc: 1, detail: 'architecture score below threshold' } },
      ...happyOverrides(),
    ]
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(overrides))
    assert.ok(!events.logs.some((l) => l.includes(`Gate ${gate} PASS`)),
      'crg-arch-check failing must veto the gate even when last_gate and D4 are set')
    assert.ok(result.error)
  })
}

// ---- 7. P2 peer-review approval is reported (Round 18 站4) -----------------
// 83ed438: the APPROVE branch broke out of the round loop without ever
// assigning peerReviewPassed, so the post-loop "Peer Review PASS (APPROVE)"
// line never printed even on a real approval. Gating was unaffected (callers
// branch on peerB2.review_status), which is why nothing caught it — the only
// symptom was a run log that misreported its own outcome.
test('phase2 peer review: an approved review actually logs PASS', async () => {
  const { result, events } = await runWorkflow(
    WF('phase2-architecture.js'), makeHappyResponder(happyOverrides()))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.ok(events.logs.some((l) => l.includes('Peer Review PASS')),
    'escalation_action=approve must set peerReviewPassed — otherwise the run '
    + 'log claims no approval happened while the workflow proceeds as if it did')
})

// ---- 8. dispatch cost is decoupled from FR count (Round 22 站1) ------------
// ORCH-POST used to render INSIDE both FR loops, so an N-FR phase spent N
// sub-agent dispatches on a step whose second command (`amend-sab`) takes no
// --fr-id and is idempotent by construction. Measured before the fix, on the
// same testbed: P4 21 dispatches at 5 FRs vs 36 at 20; P5/P7/P8 18 vs 33 —
// i.e. every extra FR cost exactly one extra dispatch. The per-FR INFORMATION
// is unchanged (spec-coverage-check still runs once per FR, in a bash loop
// inside the single agent); only the dispatch count moved.
const FR_LOOP_PHASES = [
  'phase4-testing.js',
  'phase5-verification.js',
  'phase7-risk.js',
  'phase8-config.js',
]

function frIds(n) {
  return Array.from({ length: n }, (_, i) => `FR-${String(i + 1).padStart(2, '0')}`)
}

/** All FRs fast-path PASS — the branch an established project actually takes. */
function fastPassOverrides(n) {
  const ids = frIds(n)
  return [
    { match: /^load-ctx/, respond: { fr_ids: ids, fr_count: n } },
    { match: /^delta-fastpath$/, respond: { pass_fr_ids: ids, fail_fr_ids: [] } },
    ...happyOverrides(),
  ]
}

for (const name of FR_LOOP_PHASES) {
  test(`${name}: ORCH-POST dispatches once per phase, not once per FR`, async () => {
    for (const n of [5, 20]) {
      const { result, events } = await runWorkflow(WF(name), makeHappyResponder(fastPassOverrides(n)))
      assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
      const orch = events.agents.filter((a) => a.label === 'orch-post')
      assert.equal(orch.length, 1,
        `${n} FRs must still cost exactly ONE orch-post dispatch (got ${orch.length})`)
    }
  })

  test(`${name}: total dispatch count does not grow with the FR count`, async () => {
    const counts = []
    for (const n of [5, 20]) {
      const { result, events } = await runWorkflow(WF(name), makeHappyResponder(fastPassOverrides(n)))
      assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
      counts.push(events.agents.length)
    }
    assert.equal(counts[0], counts[1],
      `5 FRs and 20 FRs must cost the same number of dispatches on the fast path `
      + `(got ${counts[0]} vs ${counts[1]}) — a difference means something is back inside the FR loop`)
  })
}

// ---- 9. manifest integrity lives in advance-phase now (Round 22 站2) -------
// The check used to run in three places per workflow: an entry-point phase()
// box (redundant — the run-phase in the box immediately before it executes
// PREFLIGHT_CHECKS[0], which IS preflight_manifest_integrity), and once per
// round inside the Advance / Tag & Advance loops. The loop calls moved into
// advance-phase itself (cli/phase_cmds.py::_advance_prechecks, exit 27),
// which also covers the callers a workflow loop never could: a human running
// advance-phase by hand, a resumed session, CI. Two call sites remain because
// advance-phase does not cover them — phase3's Gate-2 round loop and phase8's
// Final Push (push-milestone, not advance-phase). Round 115 站4 moved the
// second into push-milestone itself, for the reason Round 22 gave: P5 and P7
// push milestones too, and their loops never had it.
test('manifest-integrity dispatches survive only where advance-phase cannot cover them', async () => {
  const expected = {
    'phase3-implementation.js': false, // Gate 2 precheck PASSes -> round loop skipped
    'phase4-testing.js': false,
    'phase5-verification.js': false,
    'phase6-quality.js': false,
    'phase7-risk.js': false,
    'phase8-config.js': false, // push-milestone checks it itself (Round 115 站4)
  }
  for (const [name, wantIntegrity] of Object.entries(expected)) {
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(happyOverrides()))
    assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
    const integrity = events.agents.filter((a) => /integrity/.test(a.label))
    assert.equal(integrity.length > 0, wantIntegrity,
      `${name} integrity dispatches: ${JSON.stringify(integrity.map((a) => a.label))}`)
    assert.ok(!events.agents.some((a) => a.label === 'manifest-integrity'),
      `${name} still runs the entry-point integrity check, which run-phase just performed`)
    assert.ok(!events.agents.some((a) => /^advance-integrity-r/.test(a.label)),
      `${name} still spends a dispatch on what advance-phase now enforces itself`)
  }
})

// Round 115 站4: P8 used a hand-rolled Final Push whose step 0 stopped at "already
// pushed" and whose PASS read only the milestone, so a landed push plus a failed
// advance-phase was reported as a complete pipeline at current_phase 8.
test('phase8: a landed p8 push whose advance failed is followed by another advance round, not a PASS', async () => {
  const cursor = (n) => ({ current_phase: n })
  const { result, events } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder([
    { match: /^advance-verify-r1$/, respond: cursor(8) },
    { match: /^advance-verify-r2$/, respond: cursor(9) },
    ...happyOverrides(),
  ]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  const ls = events.agents.map((a) => a.label)
  assert.ok(ls.includes('milestone-p8'))
  assert.ok(ls.includes('advance-r2'), 'the second round re-runs advance-phase')
  assert.ok(ls.indexOf('milestone-p8') < ls.indexOf('advance-r1'))
})

test('phase8: an advance that never reaches Phase 9 halts instead of reporting the pipeline complete', async () => {
  const { result } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder([
    { match: /^advance-verify-r\d$/, respond: { current_phase: 8 } },
    ...happyOverrides(),
  ]))
  assert.equal(result.halt_step, 'advance')
})

test('phase3 Gate 2 round loop still re-checks integrity every round', async () => {
  // A fix attempt in an earlier round can reintroduce corruption before
  // finalize-gate commits, and run-gate does not check for it.
  const overrides = [
    { match: /^gate2-precheck$/, respond: { pass: false, reason: 'not finalized' } },
    ...happyOverrides(),
  ]
  const { events } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder(overrides))
  assert.ok(events.agents.some((a) => /^g2-integrity-r/.test(a.label)),
    'entering the Gate 2 round loop must still dispatch its per-round integrity check')
})

// ---- 10. ctx load is one dispatch on the happy path (Round 22 站3) ---------
// A ctx-check probe used to precede the read purely to prove the ctx file was
// parseable — running `json.load(ctxFile)`, which is exactly what the read
// itself runs and fails on. On phase3 it was worse than redundant: Fix D's
// `attempt === 1 ||` short-circuited ahead of the verdict, so the probe ran,
// answered, and was discarded outright.
test('Load FRs costs one dispatch when the ctx file reads cleanly', async () => {
  for (const name of FR_LOOP_PHASES) {
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder(fastPassOverrides(2)))
    assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
    const loadFrs = events.agents.filter((a) => a.phase === 'Load FRs')
    assert.deepEqual(loadFrs.map((a) => a.label), ['load-ctx-a1'],
      `${name} Load FRs dispatches: ${JSON.stringify(loadFrs.map((a) => a.label))}`)
  }
})

test('phase3 Load FRs keeps Fix D: attempt 1 always regenerates first', async () => {
  // .sessi-work/ is gitignored, so a `git reset --hard` back to a phase-3
  // entry commit leaves a prior run's phase3_ctx.json — and its `lessons`
  // field — in place. Attempt 1 must overwrite it before reading.
  const { events } = await runWorkflow(
    WF('phase3-implementation.js'), makeHappyResponder(fastPassOverrides(2)))
  // phase3's gate1-precheck also reports phase 'Load FRs'; filter to the ctx
  // dispatches, which are what this test is about.
  const ctxCalls = events.agents
    .filter((a) => a.phase === 'Load FRs' && /^(ctx-|load-ctx-)/.test(a.label))
    .map((a) => a.label)
  assert.deepEqual(ctxCalls, ['ctx-regen-1', 'load-ctx-a1'], JSON.stringify(ctxCalls))
})

test('a failed ctx read still routes to regeneration', async () => {
  // The removed probe was the only thing that used to trigger regen. If a
  // read failure no longer reached that path, a missing ctx file would burn
  // all three attempts on the same unreadable file.
  let reads = 0
  const overrides = [
    { match: /^load-ctx-a/, respond: () => { reads += 1; return reads === 1 ? {} : { fr_ids: ['FR-01'], fr_count: 1 } } },
    ...happyOverrides(),
  ]
  const { result, events } = await runWorkflow(WF('phase7-risk.js'), makeHappyResponder(overrides))
  const loadFrs = events.agents.filter((a) => a.phase === 'Load FRs').map((a) => a.label)
  assert.deepEqual(loadFrs, ['load-ctx-a1', 'ctx-regen-1', 'load-ctx-a2'], JSON.stringify(loadFrs))
  assert.equal(result.error, undefined, 'the second attempt must recover after regeneration')
})

// ---- 11. run-all inlines the eight phase files verbatim (Round 23 站2) -----
// run-all.js is generated by calling the SAME generate_phaseN() functions and
// re-hosting each result inside `async function runPhaseN()`. That makes the
// two paths textually identical by construction; these tests make it
// observable — for every phase, the sequence of agent dispatches run-all
// produces under its `P<N> · ` boxes must match what the standalone file
// produces on its own.
//
// HONEST BOUNDARY: this proves the DISPATCH sequence is the same, which is as
// far as a logic testbed can see. It does not prove the final artifacts are
// byte-identical — that depends on the same prompts producing the same work
// from a real LLM, which only a live E2E run can show.
const RUNALL = WF('run-all.js')

/** Pin the state.json cursor read so the run starts at a known phase. */
const cursorAt = (n) => ({ match: /^phase-cursor$/, respond: { current_phase: n } })

let _runAllFrom1 = null
async function runAllFrom1() {
  if (!_runAllFrom1) {
    _runAllFrom1 = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(1), ...happyOverrides()]))
  }
  return _runAllFrom1
}

const phaseLabels = (events, n) => events.agents
  .filter((a) => a.phase.startsWith(`P${n} · `))
  .map((a) => a.label)

test('run-all runs to completion through all eight phases', async () => {
  const { result, events } = await runAllFrom1()
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  assert.equal(result.session_limit_blocked, undefined)
  assert.equal(result.__fell_through, undefined)
  assert.deepEqual(result.phases_run, [1, 2, 3, 4, 5, 6, 7, 8])
  const declared = await declaredPhases(RUNALL)
  for (const title of declared) {
    assert.ok(events.phases.includes(title), `declared phase "${title}" was never reached`)
  }
  assert.equal(events.phases[0], declared[0], 'the cursor box must come first')
})

for (let n = 1; n <= 8; n += 1) {
  test(`run-all's P${n} section dispatches exactly what phase${n} dispatches standalone`, async () => {
    const solo = await runWorkflow(WF(PHASE_FILES[n - 1]), makeHappyResponder(happyOverrides()))
    assert.equal(solo.result.error, undefined, JSON.stringify(solo.result).slice(0, 200))
    const { events } = await runAllFrom1()
    // `resolve-repo` is one dispatch that legitimately differs: run-all
    // resolves REPO once at top level instead of once per phase. It does not
    // appear here because the sim supplies args.repo, so neither path spawns
    // it — the saving is real but conditional, and invisible to this testbed.
    //
    // The Sync dispatch is the other, and it IS visible: six phases fold it
    // into `advance-phase --push` (Round 23 站3) and only ask git whether it
    // arrived (Round 125). SYNC_FOLDED names them, and the assertion below is
    // exact in both directions — those six labels and NOTHING else, anywhere.
    const expected = solo.events.agents
      .map((a) => a.label)
      .filter((label) => !(SYNC_FOLDED.includes(n) && /^sync-\d+$/.test(label)))
      .map((label) => (SYNC_FOLDED.includes(n) && label === 'sync-verify-1' ? 'sync-verify-0' : label))
    assert.deepEqual(phaseLabels(events, n), expected,
      `run-all's P${n} dispatch sequence drifted from phase${n}'s`)
  })
}

// ---- 12. the C-level subtraction, stated as a spec (Round 23 站3) ---------
// advance-phase --push publishes the handover commit the command itself made,
// so the six phases that ended with the SHARED Sync block (one `git push`,
// nothing else) only check that it arrived. phase3 keeps its bespoke Sync (retry, then
// a MANUAL_REQUIRED handover note) and phase8 keeps its own (it also verifies
// the release tag reached origin) — folding either would drop behaviour.
const SYNC_FOLDED = [1, 2, 4, 5, 6, 7]

test('run-all drops exactly the six foldable Sync dispatches, and nothing else', async () => {
  const { events } = await runAllFrom1()
  const solo = []
  for (const name of PHASE_FILES) {
    solo.push(await runWorkflow(WF(name), makeHappyResponder(happyOverrides())))
  }
  const soloTotal = solo.reduce((n, r) => n + r.events.agents.length, 0)
  const runAllTotal = events.agents.length
  // -6 sync dispatches (their git check stays), +1 phase-cursor read.
  assert.equal(runAllTotal, soloTotal - SYNC_FOLDED.length + 1,
    `expected ${soloTotal} - ${SYNC_FOLDED.length} + 1 dispatches, got ${runAllTotal}`)

  for (let n = 1; n <= 8; n += 1) {
    const syncCalls = phaseLabels(events, n).filter((l) => /^sync-\d+$/.test(l)).length
    assert.equal(syncCalls, SYNC_FOLDED.includes(n) ? 0 : 1,
      `P${n} sync dispatch count is wrong for the fold policy`)
  }
})

test('every folded phase asks advance-phase to publish its own commit', async () => {
  const src = await readFile(RUNALL, 'utf8')
  for (const n of SYNC_FOLDED) {
    assert.ok(src.includes(`advance-phase --completed ${n} --project ' + REPO + ' --push`),
      `P${n} folds away its Sync box but never passes --push — its handover commit would never reach origin`)
  }
  for (const n of [3, 8]) {
    assert.ok(!src.includes(`advance-phase --completed ${n} --project ' + REPO + ' --push`),
      `P${n} keeps its own Sync box, so --push would push twice`)
  }
})

test('run-all starts at the state.json cursor, not always at Phase 1', async () => {
  const { result, events } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(7), ...happyOverrides()]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  assert.deepEqual(result.phases_run, [7, 8])
  for (const n of [1, 2, 3, 4, 5, 6]) {
    assert.equal(phaseLabels(events, n).length, 0, `Phase ${n} must not re-run when the cursor says 7`)
  }
  assert.ok(phaseLabels(events, 7).length > 0)
})

test('run-all fails closed when the cursor cannot be read', async () => {
  // Defaulting to Phase 1 here would re-run the whole requirements phase on an
  // established project — strictly worse than stopping and reporting.
  const { result, events } = await runWorkflow(
    RUNALL, makeHappyResponder([{ match: /^phase-cursor$/, respond: {} }, ...happyOverrides()]),
  )
  assert.match(String(result.error ?? ''), /current_phase/)
  // Round 48 站2: the cursor read, then ONE dispatch to write the halt down,
  // and nothing else. Before that second dispatch existed this asserted a bare
  // length of 1; the run still stopped in the same place, it just left no
  // record that it had.
  assert.deepEqual(
    events.agents.map((a) => a.label), ['phase-cursor', 'record-block'],
    'nothing beyond the cursor read and its halt record may run',
  )
})

// ---- Round 48 站2: a halt is written down, once ----------------------------
// The 125 terminal halt sites across the eight phase files all funnel through
// the four driver branches below, so one recording point covers every one of
// them — but only when the driver actually reaches it. Without this scenario
// the recordBlock calls could be dropped and every other test would stay green,
// which is the exact blind spot Round 27 站6 opened this file for run-all to fix.
test('round48: a phase that halts records where it stopped, exactly once', async () => {
  // Only the cursor and the push's outcome are pinned: the run reaches
  // Phase 8's post-advance push and stops there, which is the driver's
  // `outcome.error` branch — the one 93 of the 125 halt sites arrive through.
  const { result, events } = await runWorkflow(
    RUNALL, makeHappyResponder([cursorAt(8), NOT_ON_ORIGIN]),
  )
  assert.match(String(result.error ?? ''), /Phase 8/)
  const recorded = events.agents.filter((a) => a.label === 'record-block')
  assert.equal(recorded.length, 1, 'one dispatch, once per aborted run — not once per retry')
  assert.match(recorded[0].prompt, /harness_cli\.py record-block --project/)
  assert.match(recorded[0].prompt, /--phase 8 /, 'the record must name the phase it stopped in')
})

// ---- Round 86 站2: the relay's receipt ------------------------------------
// The loader hands a file to a sub-agent that cats it and re-emits it as its
// final message. Bash stdout above ~30KB becomes a 2KB preview plus a
// persisted-file path, so above that the agent never saw the content — and
// `length >= 50` plus a first-line anchor both pass on a truncated prefix.
// Every corpus SRS.md is over that cliff; omnibot-new's SPEC.md is 341,375.

test('round86: a relay truncated in transit is refused, not accepted as the file', async () => {
  const overrides = [
    { match: /^loadpy-SPEC-md/, respond: (call) => {
        const full = relayFrame('content', '# Canonical spec\n\n' + 'body line\n'.repeat(40))
        return full.slice(0, Math.floor(full.length * 0.6))   // the END marker is gone
      } },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(overrides))
  assert.match(String(result.error ?? ''), /SPEC\.md load FAILED/)
  assert.match(String(result.loaded_preview ?? ''), /^ERROR: LOADER_FAILED/)
})

test('round86: a relay claiming whole content for an over-ceiling file is refused', async () => {
  // Not a truncation: a well-formed frame whose own header contradicts the
  // rule read-file follows. Believing it is how a 341KB "content" payload
  // would be accepted from an agent that never opened the file.
  //
  // The body is deliberately >200 chars. The first version of this test used
  // a four-word payload, and removing the check under test left it green —
  // phase1's own `canonicalSpecContent.length < 200` guard was catching it,
  // so the test was passing for a reason that had nothing to do with it.
  const overrides = [
    { match: /^loadpy-SPEC-md/, respond: () =>
        relayFrame('content', '# Canonical spec\n\n' + 'body line of the spec. '.repeat(20),
          { bytes: 341375, lines: 7464 }) },
    ...happyOverrides(),
  ]
  const { result } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(overrides))
  assert.match(String(result.error ?? ''), /SPEC\.md load FAILED/)
})

test('round86: an index relays fine, and its FIRST-LINE still has to satisfy the anchor', async () => {
  const good = [
    { match: /^loadpy-SPEC-md/, respond: () => relayIndex('/p/SPEC.md', '# OmniBot 需求規格書') },
    ...happyOverrides(),
  ]
  const ok = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(good))
  assert.equal(ok.result.error, undefined,
    `an index payload must load: ${JSON.stringify(ok.result).slice(0, 200)}`)

  // Same frame, a FIRST-LINE that does not start with '# ' — the playbook 8.2
  // hallucination guard has to survive the mode it was not written for.
  const bad = [
    { match: /^loadpy-SPEC-md/, respond: () => relayIndex('/p/SPEC.md', 'Acknowledged. OmniBot') },
    ...happyOverrides(),
  ]
  const no = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(bad))
  assert.match(String(no.result.error ?? ''), /SPEC\.md load FAILED/)
})

test('round86: an index reaches Agent B as itself, not as a summary of itself', async () => {
  // makeDocSummary reports `headings: N` over the payload it is given. Run on
  // an index, whose headings are its DATA rather than its structure, it
  // reports 0 — a false reading of the one file too large to send whole.
  const overrides = [
    { match: /^loadpy-01-requirements-SRS-md/, respond: () =>
        relayIndex('/p/01-requirements/SRS.md', '# Software Requirements Specification') },
    ...happyOverrides(),
  ]
  const { events } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(overrides))
  const downstream = events.agents.filter(
    (a) => /^b-(spec-track|trace|test-inv)/.test(a.label) && a.prompt.includes('01-requirements/SRS.md'))
  assert.ok(downstream.length > 0, 'expected a downstream B review carrying the SRS doc')
  for (const a of downstream) {
    assert.ok(a.prompt.includes('FIRST-LINE: # Software Requirements Specification'),
      `${a.label} lost the index`)
    assert.ok(!/"headings":\s*\[\s*\]/.test(a.prompt), `${a.label} summarised the index into an empty heading list`)
  }
})

// ---- Round 48 站4: harness-repair, the workflow whose subject is harness ----
// It is the only workflow that can edit the framework, so what matters is not
// that it succeeds but that each refusal actually stops it. Four scenarios,
// one per exit the design promises.
const REPAIR = WF('harness-repair.js')
const REPAIR_ARGS = { repo: '/sim/project', ticket: '/sim/project/.methodology/t.json' }

test('round48: harness-repair refuses to start without a ticket', async () => {
  const { result, events } = await runWorkflow(
    REPAIR, makeHappyResponder([]), { args: { repo: '/sim/project' } },
  )
  assert.match(String(result.error ?? ''), /args\.ticket/)
  assert.equal(events.agents.length, 0, 'not one dispatch may be spent without a ticket')
})

test('round48: harness-repair stops when the failure does not reproduce', async () => {
  const { result, events } = await runWorkflow(
    REPAIR,
    makeHappyResponder([{ match: /^repair-repro$/, respond: { rc: 1 } }]),
    { args: REPAIR_ARGS },
  )
  assert.match(String(result.error ?? ''), /did not reproduce/)
  const labels = events.agents.map((a) => a.label)
  assert.ok(!labels.some((l) => l.startsWith('repair-fix')),
            'nothing may be edited before the failure is shown to be real')
})

test('round48: a rejected diagnosis stops the run before any edit', async () => {
  const { result, events } = await runWorkflow(
    REPAIR,
    makeHappyResponder([
      { match: /^repair-review$/, respond: { pass: false, reason: 'the named line is never reached' } },
    ]),
    { args: REPAIR_ARGS },
  )
  assert.match(String(result.error ?? ''), /adversarial review/)
  const labels = events.agents.map((a) => a.label)
  assert.ok(!labels.some((l) => l.startsWith('repair-fix')),
            'a diagnosis that failed review must not reach the fixer')
})

test('round48: a land that keeps being refused never reports success', async () => {
  const { result, events } = await runWorkflow(
    REPAIR,
    makeHappyResponder([{ match: /^repair-land-r/, respond: { rc: 1 } }]),
    { args: REPAIR_ARGS },
  )
  assert.equal(result.repaired, undefined, 'a refused land is not a repair')
  assert.match(String(result.error ?? ''), /did not land/)
  assert.equal(events.agents.filter((a) => a.label.startsWith('repair-land-r')).length, 3,
               'three rounds, then stop — not a fourth spent on a refusal it has failed to clear')
})

test('round48: a clean repair reports the submodule bump the project must make', async () => {
  const { result } = await runWorkflow(REPAIR, makeHappyResponder([]), { args: REPAIR_ARGS })
  assert.equal(result.repaired, true, JSON.stringify(result).slice(0, 300))
  assert.ok(String(result.next.join(' ')).includes('harness pull'))
})

test('round48: a run that completes records no block at all', async () => {
  const { events } = await runAllFrom1()
  assert.equal(
    events.agents.filter((a) => a.label === 'record-block').length, 0,
    'a successful run has no halt to record — an unconditional call would make '
    + 'the ledger a log of runs rather than a log of blocks',
  )
})

test('run-all does nothing when the project is past Phase 8', async () => {
  const { result } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(9), ...happyOverrides()]))
  assert.equal(result.error, undefined)
  assert.deepEqual(result.phases_run, [])
})

// recordBlock's dispatch is schema'd and its result is used — matching every
// other verified dispatch in run-all.js — rather than fired and discarded
// with an instruction to not retry or escalate on the one path whose job is
// reporting why the pipeline failed.
test('round48: recordBlock is schema-verified, not fire-and-forget', async () => {
  const { events } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(8), NOT_ON_ORIGIN]))
  const recorded = events.agents.filter((a) => a.label === 'record-block')
  assert.equal(recorded.length, 1)
  assert.ok(!recorded[0].prompt.includes('Do nothing else'))
  assert.ok(!recorded[0].prompt.includes('rather than retrying'))
  assert.match(recorded[0].prompt, /repair_workflow/)
})

// ---- 13. Round 64 站0: the bookkeeping preamble actually rides along -------
// The wrapper buffers a record per dispatch and hands the buffer to the NEXT
// dispatch as a preamble — the only way to write anything from a sandbox with
// no filesystem, no shell and no clock. Inside the sim there is no shell
// either, so the preamble's PRESENCE in the next prompt is the observable.
// Without this, the wrapper can be silently emptied and every other workflow
// test still passes — which is what happened in 6e7942e.
test('round26: dispatch records ride along on the next prompt', async () => {
  const { events } = await runWorkflow(WF('phase1-requirements.js'),
                                       makeHappyResponder(happyOverrides()))
  assert.ok(events.agents.length >= 2, 'need at least two dispatches to observe a flush')
  assert.ok(
    !events.agents[0].prompt.includes('[BOOKKEEPING'),
    'the FIRST dispatch has nothing to flush — an empty buffer must add nothing',
  )
  const carriers = events.agents.filter((a) => a.prompt.includes('[BOOKKEEPING'))
  assert.ok(
    carriers.length > 0,
    'no dispatch carried the buffered records — the workflow substrate is invisible '
    + 'to sessions_spawn.log again (Round 26 站5)',
  )
  assert.match(carriers[0].prompt, /harness_cli\.py log-dispatch --project/)
  assert.match(carriers[0].prompt, /--batch/)
})

// ---- 13c. Round 64 站0: a blocked reply ends the retry loop -----------------
// Phase 2's preflight, constitution and push-checkpoint sites each dispatch
// inside a retry loop, and their session-limit guards sit AFTER the loop's
// closing brace — unlike phase6/phase8/the gate loop, whose guards return or
// break from inside. Two consequences, both observable here: the run keeps
// dispatching into a wall it has already hit, and the verdict is read from
// the LAST attempt, so real FAILs followed by one empty reply are reported as
// a quota block (relaunchable, project not at fault) instead of a quality
// failure.
test('round64: a blocked preflight reply does not burn the remaining attempts', async () => {
  const { result, events } = await runWorkflow(
    WF('phase2-architecture.js'),
    makeHappyResponder([{ match: /^preflight-/, respond: null }, ...happyOverrides()]),
  )
  assert.equal(result.session_limit_blocked, true)
  const attempts = events.agents.filter((a) => a.label.startsWith('preflight-'))
  assert.equal(attempts.length, 1,
               `a blocked first attempt dispatched ${attempts.length} times before aborting`)
})

// The push-checkpoint loop retries five times, so it is the most expensive
// of the three: a quota cap hit on the first attempt costs four more
// dispatches against a wall the run has already reported as final.
test('round64: a blocked push-checkpoint reply aborts on the first attempt', async () => {
  const { result, events } = await runWorkflow(
    WF('phase2-architecture.js'),
    makeHappyResponder([{ match: /^push-/, respond: null }, ...happyOverrides()]),
  )
  assert.equal(result.session_limit_blocked, true)
  assert.equal(result.step, 'push-checkpoint')
  const attempts = events.agents.filter((a) => a.label.startsWith('push-'))
  assert.equal(attempts.length, 1,
               `a blocked first attempt dispatched ${attempts.length} times before aborting`)
})

test('round26: every workflow routes its dispatches through the wrapper', async () => {
  for (const f of ['phase1-requirements.js', 'phase3-implementation.js', 'run-all.js']) {
    const src = await readFile(WF(f), 'utf8')
    const raw = (src.match(/await agent\(/g) || []).length
    assert.equal(raw, 1, `${f}: expected only the wrapper's own agent() call, found ${raw}`)
    assert.equal((src.match(/async function dispatch\(/g) || []).length, 1,
                 `${f}: the wrapper must be declared exactly once`)
  }
})

// ---- 14. Round 28: the workflow runtime handles NOTHING ---------------------
// Measured against the runtime, not assumed: its entire error behaviour is
// "terminate the run". It does not retry, isolate, degrade, or resume across
// sessions; a throw the script does not catch produces no result at all
// (docs/WORKFLOW_PLAYBOOK.md §4/§6.3). Every bit of fault tolerance therefore
// has to be IN the generated JS, which makes these three assertions the spec
// for what "the workflow survived" means.

// 14a. A terminal abort flag must actually stop the pipeline.
// runPhase3 detects two conditions no downstream phase can recover from and
// returns a flag for each. run-all's phase loop read neither: both objects
// carry no `error` key, so the loop pushed the phase onto phases_run and went
// on to Phase 4. A run in which harness itself crashed on FR-01 reported
// `phases_run: [3,4,5,6,7,8]` and no error — the sixth appearance of "the
// detector was built, the consumer never read it".
// Round 70 站3: the replies are `{rc}` objects now, not prose. The prose form
// these carried until this round was an agent that had DISOBEYED its own
// prompt (spec_phase3.py's R66 clause forbids writing the tags verbatim, and
// its GATE1 failure case asks for a sentence containing none of them) — the
// only shape the four regex revisions were ever tested against.
// Round 102 站3: phase 3 no longer RETURNS infra_abort for rc 25 — it parks
// the FR and re-attempts it after the loop, so an rc 25 that survives the
// re-attempt stops the run through the `gate1-parked` halt (owner project,
// error branch) instead. The delta phases (4/5/7/8) keep return-semantics:
// their rc 36 stops the run through the new `repeated_failure` driver branch.
const TERMINAL_FLAG_CASES = [
  {
    flag: 'harness_bug_detected',
    cursor: 3, label: /^tdd-/,
    reply: { rc: 70, final_line: 'FR-01 GATE1: FAIL — harness-methodology itself crashed, escalate to human (see crash bundle path)' },
    why: 'harness-methodology itself crashed — no later phase can be trusted',
  },
  {
    flag: 'dispatch_structurally_broken',
    cursor: 3, label: /^tdd-/,
    reply: { rc: 23, final_line: 'FR-01 GATE1: FAIL — escalate to human, the dispatch environment is unusable' },
    why: 'no sub-agent can be dispatched at all — every later phase would fail identically',
  },
  {
    flag: 'gate1-parked',
    cursor: 3, label: [/^tdd-/, /^gate1-retry-/],
    reply: { rc: 25, final_line: 'FR-01 GATE1: FAIL — infra-class fatal, amend project state' },
    why: 'an INFRA precondition survived the parked-FR re-attempt — the fix is amend-sab, not a code-fix agent',
  },
  {
    flag: 'repeated_failure',
    cursor: 4, label: /^delta-/,
    reply: { rc: 36, final_line: 'FR-01 GATE1: FAIL — repeated-failure refusal (exit 36)' },
    why: 'run-fr-step refuses an identical failure already seen on this tree — a state lock, not a code verdict',
  },
]

for (const { flag, cursor, label, reply, why } of TERMINAL_FLAG_CASES) {
  test(`round28: run-all stops when Phase ${cursor} returns ${flag}`, async () => {
    const labels = Array.isArray(label) ? label : [label]
    const overrides = labels.map((l) => ({ match: l, respond: reply }))
    const { result, events } = await runWorkflow(RUNALL, makeHappyResponder(
      [cursorAt(cursor), ...overrides, ...happyOverrides()]))
    // "Later" means after the phase that aborted: P4's own pre-loop boxes ran
    // before its FR loop hit the terminal rc, so only P(cursor+1)-P8 count.
    const laterPhaseRe = new RegExp(`^P[${cursor + 1}-8] · `)
    const laterBoxes = events.phases.filter((p) => laterPhaseRe.test(p))
    assert.deepEqual(laterBoxes, [],
      `${flag}: ${why}, yet run-all entered ${laterBoxes.length} later-phase box(es) `
      + `(${laterBoxes.slice(0, 3).join(', ')})`)
    assert.deepEqual(result.phases_run, [],
      `${flag}: the phase aborted, so it must not be recorded as run — got `
      + JSON.stringify(result.phases_run))
    assert.ok(result.error || result[flag],
      `${flag}: run-all returned a success shape after a terminal abort — `
      + JSON.stringify(result).slice(0, 200))
  })
}

// 14c. The two unfixable conditions are detected in EVERY per-FR loop.
// [HARNESS-BUG] (harness crashed) and [FATAL] structurally-broken dispatch (no
// sub-agent can be spawned) were written for Phase 3's TDD loop and stayed
// there for their whole existence. P4, P5, P7 and P8 run their own per-FR
// Gate 1 loops and had neither: harness crashing during any of those four read
// as an ordinary GATE1 FAIL, which routes to CODE-FIX — a fix agent dispatched
// at a defect that is not in the project's code.
const DELTA_PHASE_FILES = {
  4: 'phase4-testing.js',
  5: 'phase5-verification.js',
  7: 'phase7-risk.js',
  8: 'phase8-config.js',
}

// Round 102 站3: the delta hosts have no park/revisit loop, so their terminal
// set differs from phase 3's — rc 25 still RETURNS infra_abort there (in
// phase 3 it parks), and rc 36 returns repeated_failure. The `gate1-parked`
// run-all case above is phase-3-only and deliberately not in this list.
const DELTA_TERMINAL_CASES = [
  { flag: 'harness_bug_detected', reply: { rc: 70, final_line: 'FR-01 GATE1: FAIL — harness-methodology itself crashed, escalate to human (see crash bundle path)' } },
  { flag: 'dispatch_structurally_broken', reply: { rc: 23, final_line: 'FR-01 GATE1: FAIL — escalate to human, the dispatch environment is unusable' } },
  { flag: 'infra_abort', reply: { rc: 25, final_line: 'FR-01 GATE1: FAIL — infra-class fatal, amend project state' } },
  { flag: 'repeated_failure', reply: { rc: 36, final_line: 'FR-01 GATE1: FAIL — repeated-failure refusal (exit 36)' } },
]

for (const [n, file] of Object.entries(DELTA_PHASE_FILES)) {
  for (const { flag, reply } of DELTA_TERMINAL_CASES) {
    test(`round28: ${file} per-FR loop aborts on ${flag}`, async () => {
      const { result } = await runWorkflow(WF(file), makeHappyResponder(
        [{ match: /^delta-FR-/, respond: { ...reply, final_line: reply.final_line.replace('GATE1', 'GATE1-DELTA') } }, ...happyOverrides()]))
      assert.equal(result[flag], true,
        `${file}: ${flag} not raised — the failure would be routed to CODE-FIX as a `
        + `code-quality FAIL. Got: ${JSON.stringify(result).slice(0, 200)}`)
      assert.equal(result.phase, Number(n), 'the abort must name the phase it happened in')
      assert.match(result.message, /GATE1-DELTA/,
        'the message must name the step that actually ran, not P3\'s GATE1')
    })
  }
}

// 14b. No dispatch may kill the run.
// A rejecting `agent()` is not exotic: it is what a transient transport error
// looks like. run-all wraps each phase call in try/catch (Round 23), so it
// survives all 85 of its labels; the eight standalone files it was generated
// from have no boundary at all, so 84 of their 217 labels take the whole run
// down with no result. The boundary belongs to every file, not just the one
// that happened to get it.
for (const name of ALL_WORKFLOW_FILES) {
  test(`round28: ${name} — no dispatch failure escapes as an unhandled throw`, async () => {
    const base = () => makeHappyResponder(sweepOverrides(name))
    const { events } = await runWorkflow(WF(name), base())
    const labels = [...new Set(events.agents.map((a) => a.label))]
    assert.ok(labels.length > 0, `${name}: no dispatches observed — scenario pack is broken`)
    const escaped = []
    for (const label of labels) {
      try {
        await runWorkflow(WF(name), throwingResponder(label, base()))
      } catch {
        escaped.push(label)
      }
    }
    assert.deepEqual(escaped, [],
      `${name}: ${escaped.length}/${labels.length} dispatch label(s) kill the run with no `
      + `structured result — the operator gets no phase, no reason, no resume point. `
      + `First few: ${escaped.slice(0, 5).join(', ')}`)
  })
}

// ---- Round 50 站3: the halt carries its step to the recording -------------
// Round 48 站2's recording point hardcoded `phase-error` for every one of the
// 55 top-level halts across the eight phase files, so the one row a real
// P1-P8 run produced named a phase and nothing else. `halt()` attaches the
// step at the site that knows it and the driver reads it back.
test('round50: the recorded step is the one the halt site named', async () => {
  const { result, events } = await runWorkflow(
    RUNALL, makeHappyResponder([cursorAt(8), NOT_ON_ORIGIN]),
  )
  assert.equal(result.halt_step, 'post-advance-push',
    'the driver returns the step the phase halted at, not a generic name')
  const recorded = events.agents.filter((a) => a.label === 'record-block')
  assert.equal(recorded.length, 1)
  assert.match(recorded[0].prompt, /--step 'post-advance-push'/,
    'the ledger row must name the step, not `phase-error` for all 55 sites')
  assert.doesNotMatch(recorded[0].prompt, /--step 'phase-error'/)
})

// ---- 15. Round 79 站2: the cache-buster key, and where it may come from ----
// `4c24cf37` tagged every prompt with a project fingerprint so a relaunch
// after `amend-sab` would miss the runtime's (prompt, opts) cache. It could
// not work: the fingerprint was fetched by dispatch(), the very call being
// cached, so the second launch got its own stale value back. Zero tests were
// added with it, and all 116 here stayed green on a mechanism that was inert
// in the delivered tree.
//
// `args.run_tag` is the replacement, and these are its behaviour — asserted by
// running the shipped file twice and comparing prompts, not by reading the
// generated source for a string (Round 78 站6: a check that reads how the code
// is SPELLED cannot see a change in what it MEANS).

const _promptsWith = async (file, extraArgs) => {
  const { events } = await runWorkflow(
    WF(file), makeHappyResponder([cursorAt(1), ...happyOverrides()]),
    { args: { repo: '/sim/project', ...extraArgs } },
  )
  return events.agents.map((a) => a.prompt)
}

test('round79: a different run_tag changes every prompt', async () => {
  const a = await _promptsWith('phase1-requirements.js', { run_tag: 'attempt-1' })
  const b = await _promptsWith('phase1-requirements.js', { run_tag: 'attempt-2' })
  assert.ok(a.length > 1 && a.length === b.length, `${a.length} vs ${b.length}`)
  for (let i = 0; i < a.length; i += 1) {
    assert.notEqual(a[i], b[i],
      `dispatch ${i} carries the same prompt under two different run_tags — `
      + 'the runtime would serve the cached reply, which is the whole defect')
  }
})

test('round79: the same run_tag leaves every prompt untouched', async () => {
  // The other half, and the reason the tag is operator-supplied rather than
  // derived from the tree: a genuine resume must still hit the cache. A key
  // that changed on its own (a clock, a git HEAD the run itself moves) would
  // miss on every resume and re-execute the completed prefix live.
  const a = await _promptsWith('phase1-requirements.js', { run_tag: 'same' })
  const b = await _promptsWith('phase1-requirements.js', { run_tag: 'same' })
  assert.deepEqual(a, b)
})

test('round79: no run_tag means no tag at all', async () => {
  // Byte-identical to a tree without this mechanism. Opt-in, so it cannot
  // regress a launch that does not ask for it.
  const plain = await _promptsWith('phase1-requirements.js', {})
  const tagged = await _promptsWith('phase1-requirements.js', { run_tag: 'x' })
  for (const p of plain) {
    assert.doesNotMatch(p, /^\[run /, 'an absent run_tag must render nothing')
  }
  assert.match(tagged[0], /^\[run x\] /,
    'the tag is at line 1, before the bookkeeping preamble and outside it')
  // A blank string is an absent tag, not a tag of length zero.
  for (const p of await _promptsWith('phase1-requirements.js', { run_tag: '   ' })) {
    assert.doesNotMatch(p, /^\[run /)
  }
})

test('round79: the tag rides on run-all too, and costs no extra dispatch', async () => {
  // The mechanism it replaces spent one agent round-trip per run to fetch its
  // key; docs/OBSERVABILITY.md's "Zero extra dispatches" is true again.
  const { events } = await runWorkflow(
    RUNALL, makeHappyResponder([cursorAt(1), ...happyOverrides()]),
    { args: { repo: '/sim/project', run_tag: 'r1' } },
  )
  const { events: plain } = await runWorkflow(
    RUNALL, makeHappyResponder([cursorAt(1), ...happyOverrides()]),
    { args: { repo: '/sim/project' } },
  )
  assert.equal(events.agents.length, plain.agents.length,
    'tagging must not add or remove a dispatch')
  assert.ok(events.agents.every((a) => a.prompt.startsWith('[run r1] ')),
    'every dispatch in run-all carries the tag, including the first')
})

// ---- 16. Round 79 站4: the launch form the documentation actually gives ----
// CLAUDE.md's operator line is `Workflow({ scriptPath: '…/run-all.js' })` — no
// args at all — and docs/WORKFLOW_PLAYBOOK.md §7 makes the walk-up resolver a
// first-class path ("沒有 args.repo 時改派一個 agent 用 walk-up"). sim_runner.mjs
// defaults `opts.args ?? { repo: '/sim/project' }`, so before this section
// every scenario in this file supplied args.repo and NOTHING here had ever
// executed that path.
//
// That is how 4c24cf37 shipped green: getEnvFingerprint() read REPO from
// inside `let REPO = await resolveRepo()`'s own initializer, resolveRepo()
// dispatches only when args.repo is absent, and the TDZ ReferenceError was
// swallowed by the helper's own catch — so on the documented launch the
// fingerprint was a constant and its dispatch never happened. 116 tests, 301
// counting the Python side, all green on a mechanism inert in the delivered
// tree.
//
// The statement below is the cheapest true one: apart from the extra dispatch
// that resolves the repo, the two launch forms must do the same thing. Anything
// that fires under one and not the other — a swallowed exception, a binding
// read before its initializer, a branch on args — turns this red.

const RESOLVER = { match: /^resolve-repo$/, respond: 'REPO=/sim/project' }
// harness-repair refuses to start without args.ticket (round48 test above), so
// its "no args.repo" form still carries the ticket.
const REPAIR_ARGS_NO_REPO = { ticket: REPAIR_ARGS.ticket }

for (const name of [...PHASE_FILES, 'run-all.js', 'harness-repair.js']) {
  test(`round79: ${name} runs the same way without args.repo`, async () => {
    const overrides = name === 'run-all.js'
      ? [cursorAt(1), ...happyOverrides()]
      : (name === 'harness-repair.js' ? [] : happyOverrides())
    const noArgs = await runWorkflow(WF(name), makeHappyResponder([RESOLVER, ...overrides]),
                                     { args: name === 'harness-repair.js' ? REPAIR_ARGS_NO_REPO : {} })
    const withRepo = await runWorkflow(WF(name), makeHappyResponder([RESOLVER, ...overrides]),
                                       { args: name === 'harness-repair.js' ? REPAIR_ARGS : { repo: '/sim/project' } })

    const a = noArgs.events.agents.map((x) => x.label)
    const b = withRepo.events.agents.map((x) => x.label)
    assert.equal(a[0], 'resolve-repo',
      `${name} did not dispatch the walk-up resolver on the documented launch `
      + `form — it started with ${a[0]}`)
    assert.notEqual(b[0], 'resolve-repo',
      'the control must NOT resolve, or the comparison below proves nothing')
    assert.deepEqual(a.slice(1), b,
      `${name} behaves differently with and without args.repo. Apart from the `
      + 'resolver itself the two launches must be the same run; a difference '
      + 'here means something reads a binding, or a branch, that only one of '
      + 'them has')
  })
}

// ---- Round 86 站3: the DOC says which of the two things it is -------------

test('round86: Agent A is handed the canonical spec it is told to transcribe', async () => {
  // srsAPrompt step 2 has said "It is DOC 1 below, already loaded for you"
  // since f662bf99, and there was no DOC 1 in A's prompt — canonicalSpecContent
  // reached Agent B's srsBDocs and nothing else. The agent asked to transcribe
  // 100% of the canonical spec was the one never shown it.
  const { events } = await runWorkflow(
    WF('phase1-requirements.js'), makeHappyResponder(happyOverrides()))
  const a = events.agents.filter((x) => /^a-srs-r1$/.test(x.label))
  assert.equal(a.length, 1, 'expected exactly one first-round SRS authoring dispatch')
  assert.ok(a[0].prompt.includes('DOC 1: canonical spec (SPEC.md)'),
    'Agent A must carry the canonical spec its own step 2 promises it')
})

test('round86: a DOC that is an index says so in its label', async () => {
  const overrides = [
    { match: /^loadpy-SPEC-md/, respond: () => relayIndex('/p/SPEC.md', '# OmniBot spec') },
    ...happyOverrides(),
  ]
  const { events } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(overrides))
  const carriers = events.agents.filter((x) => x.prompt.includes('DOC 1: canonical spec (SPEC.md)'))
  assert.ok(carriers.length >= 2, 'both Agent A and Agent B carry DOC 1')
  for (const c of carriers) {
    assert.ok(c.prompt.includes('INDEX ONLY, not the file'),
      `${c.label} presents an index under a label that claims it is the whole file`)
  }
})

// ---- Round 113 站1/站2: an approval binds what B read; stale ones are re-reviewed ----
// taskq-sol's SAD approval reviewed 565 lines; SAB Generation then wrote the
// 190-line SAB block into SAD §5. advance-phase now refuses such an approval,
// so the workflow must re-review exactly what `stale-approvals` names before it
// advances — and must do it B-first: the file is stale, not wrong, and an A
// round would ask an author to rewrite a deliverable that may need nothing.

function staleOnce(ids) {
  let served = false
  return { match: /^stale-approvals-/, respond: () => {
    if (served) return { stale: [] }
    served = true
    return { stale: ids }
  } }
}

test('round113: a stale SAD is re-reviewed B-first, before advance', async () => {
  const { result, events } = await runWorkflow(
    WF('phase2-architecture.js'), makeHappyResponder([staleOnce(['SAD.md']), ...happyOverrides()]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  const labels = events.agents.map((a) => a.label)
  assert.ok(!labels.includes('a-sad-final-r1'),
    'a re-review must not ask Agent A to re-author a merely stale file')
  const b = labels.indexOf('b-sad-final-r1')
  assert.ok(b >= 0, `Agent B never re-reviewed SAD (labels: ${labels.slice(-12).join(', ')})`)
  assert.ok(b < labels.indexOf('advance'), 'the re-review must precede advance-phase')
  assert.ok(!labels.includes('b-adr-final-r1'), 'only what stale-approvals named is re-reviewed')
})

test('round113: nothing stale costs one stale-approvals dispatch and no re-review', async () => {
  const { events } = await runWorkflow(WF('phase2-architecture.js'), makeHappyResponder(happyOverrides()))
  const labels = events.agents.map((a) => a.label)
  assert.equal(labels.filter((l) => /^stale-approvals-/.test(l)).length, 1)
  assert.ok(!labels.some((l) => /-final-r\d/.test(l)))
  assert.ok(!labels.includes('advance-r2'))
})

test('round113: an advance whose own fix staled a deliverable re-reviews it and retries once', async () => {
  let advances = 0, staleCalls = 0
  const overrides = [
    { match: /^stale-approvals-/, respond: () => ({ stale: ++staleCalls === 2 ? ['TEST_SPEC.md'] : [] }) },
    { match: /^advance-verify/, respond: () => ({ current_phase: advances >= 2 ? 3 : 2 }) },
    { match: /^advance/, respond: () => (++advances === 1 ? 'ADVANCE: FAIL — fixed TEST_SPEC row' : 'ADVANCE: PASS') },
    ...happyOverrides(),
  ]
  const { result, events } = await runWorkflow(WF('phase2-architecture.js'), makeHappyResponder(overrides))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  const labels = events.agents.map((a) => a.label)
  const reReview = labels.indexOf('b-testspec-final-r1') >= 0
    ? labels.indexOf('b-testspec-final-r1') : labels.findIndex((l) => /^b-.*final-r1$/.test(l))
  assert.ok(reReview > labels.indexOf('advance'), 'the re-review follows the failed advance')
  assert.ok(labels.indexOf('advance-r2') > reReview, 'and advance is retried after it')
})

test('round113: an approval carries the relayed sha and B gaps', async () => {
  const { events } = await runWorkflow(WF('phase2-architecture.js'), makeHappyResponder(happyOverrides()))
  const persist = events.agents.find((a) => /^persist-SAD\.md-try1$/.test(a.label))
  assert.ok(persist, 'SAD approval was never persisted')
  assert.ok(persist.prompt.includes('"reviewed_sha256":"' + 'a'.repeat(64) + '"'),
    'the approval must bind the sha the relay frame reported for the bytes B read')
  assert.ok(persist.prompt.includes('"gaps":['), "B's gaps must reach the record")
})

test('round113: phase1 re-reviews a stale SRS B-first, before advance', async () => {
  const { result, events } = await runWorkflow(
    WF('phase1-requirements.js'), makeHappyResponder([staleOnce(['SRS.md']), ...happyOverrides()]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  const labels = events.agents.map((a) => a.label)
  assert.ok(!labels.some((l) => /^a-.*-final-r1$/.test(l)), 'no A round in a re-review')
  const b = labels.findIndex((l) => /^b-.*-final-r1$/.test(l))
  assert.ok(b >= 0 && b < labels.indexOf('advance'), `labels: ${labels.slice(-12).join(', ')}`)
})

test('round113: phase6 re-runs Peer Review when a release document went stale', async () => {
  const { result, events } = await runWorkflow(
    WF('phase6-quality.js'), makeHappyResponder([staleOnce(['QUALITY_REPORT.md']), ...sweepOverrides('phase6-quality.js')]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
  const labels = events.agents.map((a) => a.label)
  const rerun = labels.findIndex((l) => /^peer-review-r1-x2$/.test(l))
  assert.ok(rerun >= 0, `peer review was not re-run (labels: ${labels.slice(-12).join(', ')})`)
  assert.ok(rerun < labels.findIndex((l) => /^tag-advance-r1$/.test(l)), 'before Tag & Advance asks advance-phase')
})

// ── Gate 4 A3: the workflow dispatches the Devil's Advocate challengers ──────
// A workflow agent() child has no Agent tool (measured: taskq-open
// wf_f7549267-536, spawnDepth 1). The orchestrator used to be told to spawn
// its own challengers; one round wrote all five critiques itself and the
// length-only validator accepted them. The script now fans them out.
const DA_DIMS = ['architecture', 'readability', 'error_handling', 'documentation', 'performance']
const daText = (d) => `${d}: challenger critique citing src/x.py:12 — `.padEnd(140, 'x')
function daResponder({ daFor = (dim) => ({ dim, challenge: daText(dim) }), verifyRc = () => 0 } = {}) {
  return makeHappyResponder([
    { match: /^phase-cursor/, respond: { current_phase: 6 } },
    { match: /^gate4-precheck$/, respond: { pass: false, reason: 'not finalized' } },
    { match: /^gate4-da-/, respond: (call) => daFor(call.label.match(/^gate4-da-([a-z_]+)-r/)[1], call) },
    { match: /^gate4-verify-r/, respond: (call) => ({ verify_rc: verifyRc(call), detail: 'sim' }) },
  ])
}
const labelsOf = (events) => events.agents.map((a) => a.label)

for (const name of ['phase6-quality.js', 'run-all.js']) {
  test(`${name} Gate 4: five challengers precede the orchestrator, text injected verbatim`, async () => {
    const { events } = await runWorkflow(WF(name), daResponder())
    const ls = labelsOf(events)
    const orch = ls.indexOf('gate4-r1')
    assert.ok(orch >= 0, `gate4-r1 never dispatched (labels: ${ls.slice(0, 12).join(', ')})`)
    for (const d of DA_DIMS) {
      const i = ls.indexOf(`gate4-da-${d}-r1`)
      assert.ok(i >= 0 && i < orch, `${d} challenger must finish before gate4-r1`)
      assert.ok(events.agents[orch].prompt.includes(daText(d)), `${d} challenge reaches the orchestrator verbatim`)
    }
    assert.ok(!events.agents[orch].prompt.includes('Agent tool'))
  })
}

test('phase6 Gate 4: a challenger that fails twice halts as infra, before any orchestrator or deferred fix', async () => {
  const { result, events } = await runWorkflow(WF('phase6-quality.js'),
    daResponder({ daFor: (dim) => (dim === 'readability' ? { dim, challenge: 'too short' } : { dim, challenge: daText(dim) }) }))
  const ls = labelsOf(events)
  assert.equal(result.halt_step, 'gate4-da')
  assert.equal(result.owner, 'infra')
  assert.match(result.error, /readability/)
  assert.ok(ls.includes('gate4-da-readability-r1-retry'))
  assert.ok(!ls.includes('gate4-r1'))
  assert.ok(!ls.some((l) => /deferred/.test(l)))
})

test('phase6 Gate 4: a short challenge recovered by its retry proceeds; only it is retried', async () => {
  const { events } = await runWorkflow(WF('phase6-quality.js'), daResponder({
    daFor: (dim, call) => (dim === 'performance' && !/retry/.test(call.label)
      ? { dim, challenge: 'too short' } : { dim, challenge: daText(dim) }),
  }))
  const ls = labelsOf(events)
  assert.ok(ls.includes('gate4-da-performance-r1-retry'))
  assert.ok(!ls.includes('gate4-da-architecture-r1-retry'))
  assert.ok(ls.includes('gate4-r1'))
})

test('phase6 Gate 4: a challenge filed under the wrong dim does not count', async () => {
  const { result } = await runWorkflow(WF('phase6-quality.js'), daResponder({
    daFor: (dim) => ({ dim: dim === 'architecture' ? 'readability' : dim, challenge: daText(dim) }),
  }))
  assert.equal(result.halt_step, 'gate4-da')
  assert.match(result.error, /architecture/)
})

test('phase6 Gate 4: round 2 is challenged afresh, under distinct labels and prompts', async () => {
  let n = 0
  const { events } = await runWorkflow(WF('phase6-quality.js'), daResponder({ verifyRc: () => (n++ === 0 ? 33 : 0) }))
  const ls = labelsOf(events)
  const r1 = ls.indexOf('gate4-da-architecture-r1'), r2 = ls.indexOf('gate4-da-architecture-r2')
  assert.ok(r2 >= 0 && r2 < ls.indexOf('gate4-r2'))
  assert.notEqual(events.agents[r1].prompt, events.agents[r2].prompt)
})

// ── P4 bug hunt: hunt_bugs.md is run by the workflow ─────────────────────────
// A workflow agent() child has no Agent tool; the one agent told to spawn
// hunters/verifiers ran 0 of them (measured on a real P4). The script now
// dispatches scout, hunters (per (module, lens) and per threat) and the two
// verifiers per finding, and records the report in parts.
const huntFinding = (o = {}) => Object.assign({ module: 'auth', severity: 'high', title: 'bypass', file: 'src/auth.py', line_start: 12, reasoning: 'src/auth.py:12', confidence: 'high' }, o)

function huntResponder(over = []) {
  return makeHappyResponder([
    { match: /^phase-cursor/, respond: { current_phase: 4 } },
    ...over,
  ])
}
const huntLabels = (ev) => ev.agents.map((a) => a.label)
const huntBlocks = (a) => [...a.prompt.matchAll(/<<<JSON\n([\s\S]*?)\nJSON>>>/g)].map((m) => m[1])
const huntRecord = (ev) => ({ findings: ev.agents.filter((x) => /^hunt-pair-record-\d+$/.test(x.label))
  .flatMap((a) => huntBlocks(a).flatMap((b) => JSON.parse(b).findings)) })

for (const name of ['phase4-testing.js', 'run-all.js']) {
  test(`${name}: every (module, lens) pair and every threat gets its own hunter, after the scout`, async () => {
    const { events } = await runWorkflow(WF(name), huntResponder())
    const ls = huntLabels(events)
    const hunters = ls.filter((l) => /^hunt-\d+-[a-z-]+$/.test(l))
    assert.deepEqual(hunters.map((l) => l.replace(/^hunt-\d+-/, '')).sort(),
      ['concurrency', 'correctness', 'general', 'resilience', 'threat-model'])
    assert.ok(ls.indexOf('hunt-scout') < ls.indexOf(hunters[0]))
    assert.ok(!events.agents.some((a) => /you have the Agent tool/.test(a.prompt)))
    assert.ok(!ls.includes('hunt-resolve-r1'), 'nothing confirmed, nothing to resolve')
  })
}

test('confirmation rule: 1/2 is_real with a line citation confirms; the resolver is dispatched for a confirmed high', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
    { match: /-refute$/, respond: { is_real: false, refutation_attempt: 'none', evidence: 'none', severity: 'high' } },
    { match: /-confirm$/, respond: { is_real: true, refutation_attempt: 'tried', evidence: 'reached at src/auth.py:12', severity: 'high' } },
  ]))
  const f = huntRecord(events).findings.find((x) => x.lens === 'correctness')
  assert.equal(f.confirmed, true)
  assert.equal(f.resolution.status, 'open')
  assert.equal(f.verify_evidence, 'reached at src/auth.py:12')
  assert.ok(huntLabels(events).includes('hunt-resolve-r1'))
})

// The raters get hunt_bugs.md's rubric, the verifiers do not see the hunter's rating, and the
// recorded severity is the middle of the three (taskq-retry: wrong results rated medium passed).
for (const [own, refute, confirm, want] of [['medium', 'critical', 'critical', 'critical'], ['high', 'low', 'low', 'low'],
  ['medium', 'medium', 'critical', 'medium']]) {
  test(`severity: hunter ${own}, verifiers ${refute}/${confirm} -> ${want}`, async () => {
    const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
      { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding({ severity: own })] } },
      { match: /-refute$/, respond: { is_real: true, refutation_attempt: 'none', evidence: 'src/auth.py:12', severity: refute } },
      { match: /-confirm$/, respond: { is_real: true, refutation_attempt: 'none', evidence: 'src/auth.py:12', severity: confirm } },
    ]))
    assert.equal(huntRecord(events).findings.find((x) => x.lens === 'correctness').severity, want)
    const v = events.agents.find((a) => /^hunt-\d+-0-confirm$/.test(a.label))
    assert.match(v.prompt, /SEVERITY RUBRIC/)
    assert.ok(!JSON.parse(v.prompt.split('FINDING:\n')[1].split('\nREAD ONLY')[0]).severity, 'an anchored verifier only echoes the hunter')
    assert.match(events.agents.find((a) => /^hunt-\d+-correctness$/.test(a.label)).prompt, /SEVERITY RUBRIC/)
  })
}

test('the markdown report is written after the resolver', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
    { match: /-(refute|confirm)$/, respond: { is_real: true, refutation_attempt: 'none', evidence: 'src/auth.py:12', severity: 'high' } },
  ]))
  const ls = huntLabels(events)
  assert.ok(ls.includes('hunt-resolve-r1') && ls.lastIndexOf('hunt-resolve-r1') < ls.indexOf('hunt-report-md'), ls.join())
})

test('confirmation rule: 1/2 is_real WITHOUT a citation is refuted with the refuter\'s words', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
    { match: /-refute$/, respond: { is_real: false, refutation_attempt: 'guarded by the caller', evidence: 'x', severity: 'high' } },
    { match: /-confirm$/, respond: { is_real: true, refutation_attempt: 'tried', evidence: 'seems real', severity: 'high' } },
  ]))
  const f = huntRecord(events).findings.find((x) => x.lens === 'correctness')
  assert.equal(f.confirmed, false)
  assert.deepEqual(f.resolution, { status: 'refuted', refute_evidence: 'guarded by the caller' })
  assert.ok(!huntLabels(events).includes('hunt-resolve-r1'))
})

test('a threat whose mitigation fails goes through adversarial verify; an effective one does not', async () => {
  const threat = (eff) => ({ match: /^hunt-\d+-threat-model$/, respond: Object.assign(huntFinding({ module: 'T-01' }), { attack_vector: 'v', attempted_exploit: 'e', mitigation_effective: eff, evidence: 'src/auth.py:3' }) })
  const ok = await runWorkflow(WF('phase4-testing.js'), huntResponder([threat(true)]))
  const oi = huntLabels(ok.events).find((x) => /threat-model$/.test(x)).split('-')[1]
  assert.ok(!huntLabels(ok.events).includes(`hunt-${oi}-0-refute`))
  assert.equal(huntRecord(ok.events).findings.find((f) => f.lens === 'threat-model').resolution.status, 'refuted')
  const bad = await runWorkflow(WF('phase4-testing.js'), huntResponder([threat(false)]))
  const ti = huntLabels(bad.events).find((x) => /threat-model$/.test(x)).split('-')[1]
  assert.ok(huntLabels(bad.events).includes(`hunt-${ti}-0-refute`) && huntLabels(bad.events).includes(`hunt-${ti}-0-confirm`))
})

// agent() returns null only when the runtime gave up on the call (a usage limit, a terminal API
// error, a skip) — measured: 60 such nulls on taskq-retry's weekly limit were recorded as an infra
// halt. A no-reply is a session-limit block, the shape every other run-all step returns for null.
test('a hunter that fails once is retried; failing twice is a session-limit block before anything is recorded', async () => {
  const once = await runWorkflow(WF('phase4-testing.js'), huntResponder([{ match: /^hunt-\d+-general$/, respond: null }]))
  assert.ok(huntLabels(once.events).some((l) => /^hunt-\d+-general-retry$/.test(l)))
  const twice = await runWorkflow(WF('phase4-testing.js'), huntResponder([{ match: /^hunt-\d+-general(-retry)?$/, respond: null }]))
  assert.equal(twice.result.session_limit_blocked, true)
  assert.equal(twice.result.step, 'bug-hunt')
  assert.match(twice.result.message, /no reply/)
  assert.ok(!huntLabels(twice.events).includes('hunt-record-assemble'))
  const gi = huntLabels(twice.events).find((l) => /^hunt-\d+-general$/.test(l)).split('-')[1]
  assert.ok(!huntLabels(twice.events).some((l) => l.startsWith(`hunt-pair-record-${gi}`)), 'the silent pair is not checkpointed')
  assert.ok(huntLabels(twice.events).some((l) => /^hunt-pair-record-\d+$/.test(l)), 'the pairs that finished are kept')
})

// Round 118 review F6: the same rule for every Bash relay in the hunt. A null from the targets,
// currency, pairs, scout, assemble or pending relay was an `infra` halt; the runtime gave up, so it
// is the session-limit block. (hunt-gate-done keeps 6dfa5ede's rule: no reply still hunts.)
for (const label of ['hunt-targets', 'hunt-current', 'hunt-pairs', 'hunt-scout', 'hunt-record-assemble', 'hunt-pending-0']) {
  test(`a null ${label} relay is a session-limit block, not an infra halt`, async () => {
    const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([{ match: new RegExp('^' + label + '$'), respond: null }]))
    assert.ok(huntLabels(events).includes(label), `${label} was never dispatched`)
    assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
    assert.equal(result.step, 'bug-hunt')
    assert.equal(result.owner, undefined)
  })
}

// Round 115 站1: a verifier that returned nothing gave no verdict. `.filter(Boolean)`
// dropped it, and a finding nobody judged was recorded as refuted ("no verifier
// confirmed") — a non-blocking state reached by absence of evidence.
test('a verifier that returns nothing once is re-dispatched, and its verdict is the one used', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
    { match: /-refute$/, respond: null },
    { match: /-refute-retry$/, respond: { is_real: true, refutation_attempt: 'none', evidence: 'src/auth.py:12', severity: 'high' } },
    { match: /-confirm$/, respond: { is_real: true, refutation_attempt: 'tried', evidence: 'src/auth.py:12', severity: 'high' } },
  ]))
  assert.ok(huntLabels(events).some((l) => /^hunt-\d+-0-refute-retry$/.test(l)))
  assert.ok(!huntLabels(events).some((l) => /-confirm-retry$/.test(l)), 'only the silent verifier is re-dispatched')
  const f = huntRecord(events).findings.find((x) => x.lens === 'correctness')
  assert.equal(f.confirmed, true)
})

test('a finding no verifier judged is a session-limit block; it is never recorded as refuted', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
    { match: /-(refute|confirm)(-retry)?$/, respond: null },
  ]))
  assert.equal(result.session_limit_blocked, true)
  assert.equal(result.step, 'bug-hunt')
  assert.ok(!huntLabels(events).includes('hunt-record-assemble'))
  const ci = huntLabels(events).find((l) => /^hunt-\d+-correctness$/.test(l)).split('-')[1]
  assert.ok(!huntLabels(events).some((l) => l.startsWith(`hunt-pair-record-${ci}`)), 'an unjudged pair is never checkpointed')
  assert.ok(!huntLabels(events).some((l) => /^hunt-\d+-correctness-retry$/.test(l)), 'an unjudged finding is not a silent hunter')
})

// Round 115 站2: the resolver is done when Gate 3's own rule says so (bug-hunt-pending),
// and a refutation of a confirmed finding is judged by two fresh verifiers.
const huntConfirmedHigh = [
  { match: /^hunt-\d+-correctness$/, respond: { findings: [huntFinding()] } },
  { match: /-(refute|confirm)$/, respond: { is_real: true, refutation_attempt: 'none', evidence: 'src/auth.py:12', severity: 'high' } },
]
const pendingRow = (o = {}) => Object.assign({ id: 'auth#1', severity: 'high', status: 'open', needs_adjudication: false }, o)
const pendingReply = (rows) => ({ rc: rows.length ? 1 : 0, test_dir: '03-development/tests', pending: rows })

test('the resolver is not asked whether it is done: a finding still pending after two rounds halts as project', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    ...huntConfirmedHigh,
    { match: /^hunt-pending-0$/, respond: pendingReply([pendingRow()]) },
    { match: /^hunt-pending-/, respond: pendingReply([pendingRow()]) },
  ]))
  const ls = huntLabels(events)
  assert.ok(ls.includes('hunt-resolve-r1') && ls.includes('hunt-resolve-r2'))
  assert.equal(result.halt_step, 'bug-hunt')
  assert.equal(result.owner, 'project')
  assert.match(result.error, /auth#1 \(open\)/)
  assert.ok(events.agents.find((a) => a.label === 'hunt-resolve-r1').prompt.includes('03-development/tests/'))
})

test('a refutation two adjudicators uphold with cited lines is recorded as upheld and the hunt proceeds', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    ...huntConfirmedHigh,
    { match: /^hunt-pending-1a$/, respond: pendingReply([pendingRow({ status: 'refuted', needs_adjudication: true, refute_evidence: 'guard at src/x.py:3' })]) },
    { match: /^hunt-adj-1-0-[ab]$/, respond: { upheld: true, evidence: 'src/x.py:3 rejects it first' } },
  ]))
  assert.notEqual(result.halt_step, 'bug-hunt')
  const rec = events.agents.find((a) => a.label === 'hunt-adj-record-1-0')
  assert.ok(rec && rec.prompt.includes('"verdict":"upheld"') && rec.prompt.includes('adjudicate-bug-hunt'))
  assert.ok(!huntLabels(events).includes('hunt-resolve-r2'))
})

// Round 118 review F6: inside the resolver loop too — the pending re-reads and the adjudication record.
for (const label of ['hunt-pending-1a', 'hunt-adj-record-1-0', 'hunt-pending-1b']) {
  test(`a null ${label} relay in the resolver loop is a session-limit block`, async () => {
    const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
      ...huntConfirmedHigh,
      { match: new RegExp('^' + label + '$'), respond: null },
      { match: /^hunt-pending-1a$/, respond: pendingReply([pendingRow({ status: 'refuted', needs_adjudication: true, refute_evidence: 'guard at src/x.py:3' })]) },
      { match: /^hunt-adj-1-0-[ab]$/, respond: { upheld: true, evidence: 'src/x.py:3 rejects it first' } },
    ]))
    assert.ok(huntLabels(events).includes(label), `${label} was never dispatched`)
    assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
    assert.equal(result.step, 'bug-hunt')
  })
}

test('a refutation one adjudicator rejects is recorded as rejected and goes back to the resolver', async () => {
  const refuted = pendingRow({ status: 'refuted', needs_adjudication: true, refute_evidence: 'test_fr05 locks it in' })
  const judged = pendingRow({ status: 'refuted', needs_adjudication: false, adjudication: { verdict: 'rejected' } })
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    ...huntConfirmedHigh,
    { match: /^hunt-pending-1a$/, respond: pendingReply([refuted]) },
    { match: /^hunt-pending-/, respond: pendingReply([judged]) },
    { match: /^hunt-adj-\d+-\d+-a$/, respond: { upheld: true, evidence: 'src/x.py:3' } },
    { match: /^hunt-adj-\d+-\d+-b$/, respond: { upheld: false, evidence: 'AC-5.3 is unmet at src/mw.py:280' } },
  ]))
  assert.ok(events.agents.find((a) => a.label === 'hunt-adj-record-1-0').prompt.includes('"verdict":"rejected"'))
  assert.ok(events.agents.find((a) => a.label === 'hunt-resolve-r2').prompt.includes('rejected'))
  assert.ok(!huntLabels(events).includes('hunt-adj-2-0-a'), 'a standing verdict on the same words is not re-judged')
  assert.equal(result.halt_step, 'bug-hunt')
  assert.equal(result.owner, 'project')
})

test('a pair checkpoint that echoes something other than what was written is retried, then halts before assembling', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-pair-record-0(-retry)?$/, respond: { rc: 0, findings: 99, confirmed: 0 } },
  ]))
  assert.ok(huntLabels(events).includes('hunt-pair-record-0-retry'))
  assert.equal(result.halt_step, 'bug-hunt')
  assert.match(result.error, /1 judged pair\(s\) were not checkpointed/)
  assert.ok(!huntLabels(events).includes('hunt-record-assemble'))
})

test('a large pair is checkpointed in chunks of at most ~12 KB, assembled in order, all of it', async () => {
  const many = Array.from({ length: 40 }, (_, n) => huntFinding({ severity: 'low', title: 't' + n, reasoning: 'r'.repeat(900) }))
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-\d+-correctness$/, respond: { findings: many } },
  ]))
  const ci = huntLabels(events).find((l) => /^hunt-\d+-correctness$/.test(l)).split('-')[1]
  const save = events.agents.find((a) => a.label === `hunt-pair-record-${ci}`)
  assert.ok(huntBlocks(save).length >= 3, `expected several chunks, got ${huntBlocks(save).length}`)
  assert.match(save.prompt, new RegExp(`--chunks ${huntBlocks(save).length};`))
  for (const b of huntBlocks(save)) assert.ok(b.length <= 12000 + 2000)
  assert.equal(huntRecord(events).findings.filter((f) => f.lens === 'correctness').length, 40)
  assert.ok(huntLabels(events).includes('hunt-record-assemble'))
  assert.notEqual(result.halt_step, 'bug-hunt', JSON.stringify(result).slice(0, 200))
})

// A recorded hunt that still describes the code is not re-run, and a hunt in progress
// keeps every pair it finished (measured on taskq-retry: a complete 53-finding hunt was
// thrown away and all 88 hunters re-ran, twice, dying on the usage window each time).
for (const name of ['phase4-testing.js', 'run-all.js']) {
  test(`${name}: a current hunt dispatches no hunter, and what still blocks comes from the report on disk`, async () => {
    const { events } = await runWorkflow(WF(name), huntResponder([
      { match: /^hunt-current$/, respond: { rc: 0 } },
      { match: /^hunt-pending-0$/, respond: pendingReply([pendingRow()]) },
    ]))
    const ls = huntLabels(events)
    assert.ok(ls.includes('hunt-current'))
    assert.ok(!ls.some((l) => l === 'hunt-scout' || l === 'hunt-pairs' || /^hunt-\d+-/.test(l) || l === 'hunt-record-assemble'))
    assert.ok(ls.includes('hunt-resolve-r1'), 'a pending finding of the reused hunt still goes to the resolver')
    const r1 = events.agents.find((a) => a.label === 'hunt-resolve-r1')
    assert.match(r1.prompt, /"id":"auth#1"/)
  })

  test(`${name}: checkpointed pairs are not hunted again; their counts join the assemble check`, async () => {
    const done = (pairs) => pairs.map((q) => (q.i === 0 ? { ...q, done: true, findings: 2, confirmed: 1 } : q))
    const { result, events } = await runWorkflow(WF(name), huntResponder([
      { match: /^hunt-pairs$/, respond: () => ({ rc: 0, pairs: done(simHuntPairs()) }) },
      { match: /^hunt-record-assemble$/, respond: (_c, ev) => ({ rc: 0, findings: (ev.huntRecorded || []).length + 2,
        confirmed: (ev.huntRecorded || []).filter((f) => f.confirmed).length + 1 }) },
    ]))
    const ls = huntLabels(events)
    assert.ok(!ls.some((l) => /^hunt-0-/.test(l)), 'pair 0 is checkpointed — not re-hunted')
    assert.ok(ls.some((l) => /^hunt-1-/.test(l)) && ls.includes('hunt-scout'))
    assert.ok(!ls.includes('hunt-pair-record-0'))
    assert.ok(ls.includes('hunt-record-assemble'))
    assert.notEqual(result.halt_step, 'bug-hunt', JSON.stringify(result).slice(0, 300))
  })
}

test('every pair checkpointed: no scout, no hunter, straight to assemble', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-pairs$/, respond: () => ({ rc: 0, pairs: simHuntPairs().map((q) => ({ ...q, done: true })) }) },
  ]))
  const ls = huntLabels(events)
  assert.ok(!ls.includes('hunt-scout') && !ls.some((l) => /^hunt-\d+-/.test(l)))
  assert.ok(ls.includes('hunt-record-assemble'))
})

test('a pair list that does not match the manifest halts as infra before any hunter', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-pairs$/, respond: () => ({ rc: 0, pairs: simHuntPairs().slice(1) }) },
  ]))
  assert.equal(result.halt_step, 'bug-hunt')
  assert.equal(result.owner, 'infra')
  assert.ok(!huntLabels(events).some((l) => l === 'hunt-scout' || /^hunt-\d+-/.test(l)))
})

test('assemble reporting a different total than was dispatched halts', async () => {
  const { result } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^hunt-record-assemble$/, respond: { rc: 0, findings: 0, confirmed: 0 } },
  ]))
  assert.equal(result.halt_step, 'bug-hunt')
  assert.match(result.error, /assemble/)
})

test('a targets manifest that does not survive the relay halts as infra, before any hunter', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    { match: /^loadpy-.*bug_hunt_targets/, respond: relayFrame('content', '{"high_risk": [trunc') },
  ]))
  assert.equal(result.halt_step, 'bug-hunt')
  assert.equal(result.owner, 'infra')
  assert.ok(!huntLabels(events).includes('hunt-scout'))
})

// ---- Round 114 站1: standalone-mutmut is generated, and only relays ----
// It used to pass flags mutation-test-score rejects (every run exited 2) and
// to compute its own kill rate. Now the agent transcribes one exit code and
// the score is the one the framework wrote to .methodology/mutation_score.json.
const MUTMUT = WF('standalone-mutmut.js')
const mutmutLoad = (score) => ({
  match: /^loadpy-/,
  respond: (call) => call.label.includes('mutation_score')
    ? relayFrame('content', JSON.stringify({ score, killed: 285, survived: 10, paths_to_mutate: 'src/pkg/service' }))
    : relayFrame('content', JSON.stringify({ survivor_count: 10, survivors: [{ file: 'a.py' }] })),
})

test('round114: standalone-mutmut reports the score the framework recorded', async () => {
  const { result, events } = await runWorkflow(
    MUTMUT,
    makeHappyResponder([{ match: /^mutation-run$/, respond: { rc: 0 } }, mutmutLoad(96.6)]),
    { args: { repo: '/sim/project' } },
  )
  assert.equal(result.status, 'PASS', JSON.stringify(result).slice(0, 200))
  assert.equal(result.score, 96.6)
  const run = events.agents.find((a) => a.label === 'mutation-run')
  assert.match(run.prompt, /mutation-test-score --project /)
  assert.doesNotMatch(run.prompt, /--paths-to-mutate|--timeout/)
})

test('round114: standalone-mutmut does not read a score when the command failed', async () => {
  const { result, events } = await runWorkflow(
    MUTMUT,
    makeHappyResponder([{ match: /^mutation-run$/, respond: { rc: 2 } }, mutmutLoad(96.6)]),
    { args: { repo: '/sim/project' } },
  )
  assert.match(String(result.error ?? ''), /did not produce a score/)
  assert.ok(!events.agents.some((a) => a.label.startsWith('loadpy-')),
            'a failed run must not be reported with an older run\'s score')
})

test('round114: standalone-mutmut fails a score under the gate threshold', async () => {
  const { result } = await runWorkflow(
    MUTMUT,
    makeHappyResponder([{ match: /^mutation-run$/, respond: { rc: 0 } }, mutmutLoad(41.0)]),
    { args: { repo: '/sim/project' } },
  )
  assert.match(String(result.error ?? ''), /below the gate threshold/)
  assert.equal(result.threshold, 70)
})

// ---- Round 114 站5: P4 writes the declared tests no FR owns ----
// `undelivered-tests --non-fr` decides (rc 0 = none left); the writer runs only
// while some remain, at most twice, and a run that still has some halts.
// Round 118 站7: two stages. `--kind unwritten` is asked until every row is
// written (writer, at most twice); then the rows with no passing result
// (`declared-check-all`) get at most two rounds of a reviewer that aligns the
// tests with their rows and a resolver that fixes the product. Each sequence
// below is that check's rc per ask.
const p4WithDeclared = (unwrittenRcs, allRcs = [0]) => {
  let u = 0, f = 0
  return makeHappyResponder([
    { match: /^declared-check-unwritten-r\d$/, respond: () => ({ rc: unwrittenRcs[Math.min(u++, unwrittenRcs.length - 1)] }) },
    { match: /^declared-check-all-r\d$/, respond: () => ({ rc: allRcs[Math.min(f++, allRcs.length - 1)] }) },
    ...happyOverrides(),
  ])
}
const declaredLabels = (events, prefix) => events.agents.map((a) => a.label).filter((l) => l.startsWith(prefix))

// Round 118 review F6: declaredRc is null only when agent() gave no reply. That was read as
// "unwritten after 2 writing rounds", owner project; it is the session-limit block.
for (const label of ['declared-check-unwritten-r1', 'declared-check-all-r1']) {
  test(`a null ${label} relay is a session-limit block, not undelivered declared tests`, async () => {
    const { result, events } = await runWorkflow(WF('phase4-testing.js'), makeHappyResponder([
      { match: new RegExp('^' + label + '$'), respond: null },
      { match: /^declared-check-/, respond: { rc: 0 } },
      ...happyOverrides(),
    ]))
    assert.ok(declaredLabels(events, label).length === 1, `${label} was never dispatched`)
    assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
    assert.equal(result.step, 'declared-tests')
    assert.equal(declaredLabels(events, 'declared-write-').length, 0, 'no writer after a silent check')
  })
}

test('round114: nothing undelivered -> no writer is dispatched', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([0]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  for (const p of ['declared-write-', 'declared-review-', 'declared-fix-']) assert.equal(declaredLabels(events, p).length, 0, p)
})

test('round114: undelivered tests are written once, then the check passes', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([1, 0]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  const labels = events.agents.map((a) => a.label)
  assert.equal(declaredLabels(events, 'declared-write-').length, 1)
  assert.equal(declaredLabels(events, 'declared-fix-').length, 0, 'nothing failing -> no resolver')
  assert.ok(labels.indexOf('declared-write-r1') < labels.indexOf('coverage'),
            'the tests must exist before Coverage and Gate 3 measure the suite')
})

test('round114: tests still unwritten after two writing rounds halt the phase', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([1, 1, 1]))
  assert.equal(result.halt_step, 'declared-tests')
  assert.equal(result.owner, 'project')
  assert.ok(/unwritten after 2 writing rounds/.test(result.error))
  assert.equal(declaredLabels(events, 'declared-write-').length, 2)
  assert.equal(declaredLabels(events, 'declared-fix-').length, 0, 'no resolving stage before every row is written')
  assert.ok(!events.agents.some((a) => a.label === 'coverage'))
})

test('round118-7: a failing declared test goes to the reviewer, then the resolver, before Coverage', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([0], [1, 0]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.equal(declaredLabels(events, 'declared-write-').length, 0, 'a written test needs no writer')
  const labels = events.agents.map((a) => a.label)
  assert.ok(labels.indexOf('declared-review-r1') < labels.indexOf('declared-fix-r1'))
  assert.ok(labels.indexOf('declared-fix-r1') < labels.indexOf('coverage'))
  const rev = events.agents.find((a) => a.label === 'declared-review-r1')
  assert.ok(rev.prompt.includes('ONLY test files; DO NOT edit source'), 'the reviewer edits tests only')
  assert.ok(!rev.prompt.includes('--kind'), 'the reviewer sees every undelivered row, skipped and errored ones too')
  assert.ok(/never loosen what the row states/.test(rev.prompt))
  const fix = events.agents.find((a) => a.label === 'declared-fix-r1')
  assert.ok(fix.prompt.includes('--kind failing'), 'the resolver is handed the failing rows')
  assert.ok(/NEVER edit TEST_SPEC/.test(fix.prompt) && /any test TEST_SPEC\.md declares \(FR rows included\)/.test(fix.prompt),
            'the resolver may not move any criterion, FR rows included')
  assert.ok(!/asserting the opposite/.test(fix.prompt), 'no authority over an existing declared test')
})

test('round118-6: the writer keeps its test-only scope and is never told to fix source', async () => {
  const { events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([1, 0]))
  const w = events.agents.find((a) => a.label === 'declared-write-r1')
  assert.ok(w.prompt.includes('--kind unwritten'))
  assert.ok(w.prompt.includes('ONLY test files; DO NOT edit source'))
  assert.ok(/states its row and fails is a product defect: leave it failing/.test(w.prompt),
            'a faithful failing test is left for the resolver, not loosened')
})

test('round118-7: a row written and then failing gets one writer, one reviewer, one resolver', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([1, 0], [1, 0]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  for (const p of ['declared-write-', 'declared-review-', 'declared-fix-']) assert.equal(declaredLabels(events, p).length, 1, p)
})

test('round118-6: tests still failing after two resolving rounds halt the phase', async () => {
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), p4WithDeclared([0], [1, 1, 1]))
  assert.equal(result.halt_step, 'declared-tests')
  assert.equal(result.owner, 'project')
  assert.ok(/failing after 2 resolving rounds/.test(result.error))
  assert.equal(declaredLabels(events, 'declared-review-').length, 2)
  assert.equal(declaredLabels(events, 'declared-fix-').length, 2)
  assert.ok(!events.agents.some((a) => a.label === 'coverage'))
})

// A stateful tree: the writer writes `writePerRound` tests a round; a failing
// one is test-side (the reviewer aligns it) or product-side (it needs
// `fixesNeeded` resolver rounds). Both checks are computed from that state.
const declaredTree = ({ need, writePerRound, fail }) => {
  const written = [], reviewed = new Set(), fixes = {}
  const unwritten = () => need.filter((t) => !written.includes(t)).length
  const failingNow = () => written.filter((t) => fail[t] && (fail[t].side === 'test'
    ? !reviewed.has(t) : (fixes[t] ?? 0) < fail[t].fixesNeeded)).length
  return makeHappyResponder([
    { match: /^declared-check-unwritten-r\d$/, respond: () => ({ rc: unwritten() ? 1 : 0 }) },
    { match: /^declared-check-all-r\d$/, respond: () => ({ rc: unwritten() || failingNow() ? 1 : 0 }) },
    { match: /^declared-write-r\d$/, respond: () => { need.filter((t) => !written.includes(t)).slice(0, writePerRound).forEach((t) => written.push(t)); return 'wrote' } },
    { match: /^declared-review-r\d$/, respond: () => { written.forEach((t) => { if (fail[t]?.side === 'test') reviewed.add(t) }); return 'aligned' } },
    { match: /^declared-fix-r\d$/, respond: () => { written.forEach((t) => { if (fail[t]?.side === 'product') fixes[t] = (fixes[t] ?? 0) + 1 }); return 'fixed' } },
    ...happyOverrides(),
  ])
}

test('round118-6: a newly written test that fails gets two resolver rounds', async () => {
  const tree = declaredTree({ need: ['a'], writePerRound: 1, fail: { a: { side: 'product', fixesNeeded: 2 } } })
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), tree)
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.deepEqual(declaredLabels(events, 'declared-write-'), ['declared-write-r1'])
  assert.deepEqual(declaredLabels(events, 'declared-fix-'), ['declared-fix-r1', 'declared-fix-r2'])
})

test('round118-7: a test first written in writing round 2 still gets two resolver rounds', async () => {
  const tree = declaredTree({ need: ['a', 'b'], writePerRound: 1, fail: { b: { side: 'product', fixesNeeded: 2 } } })
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), tree)
  assert.equal(result.halt_step, undefined, JSON.stringify(result).slice(0, 300))
  assert.deepEqual(declaredLabels(events, 'declared-write-'), ['declared-write-r1', 'declared-write-r2'])
  assert.deepEqual(declaredLabels(events, 'declared-fix-'), ['declared-fix-r1', 'declared-fix-r2'])
})

test('round118-7: a defect in the written test itself reaches an agent allowed to edit tests', async () => {
  const tree = declaredTree({ need: ['a'], writePerRound: 1, fail: { a: { side: 'test' } } })
  const { result, events } = await runWorkflow(WF('phase4-testing.js'), tree)
  assert.equal(result.halt_step, undefined, JSON.stringify(result).slice(0, 300))
  assert.deepEqual(declaredLabels(events, 'declared-review-'), ['declared-review-r1'])
})

// ---- Round 114 站7: the P1 matrix is rendered by the framework, not authored ----
test('round114: P1 dispatches no traceability author or reviewer and approves three deliverables', async () => {
  const { result, events } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder(happyOverrides()))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  assert.ok(!events.agents.some((a) => /traceability/i.test(a.label)),
            'no agent may author or review TRACEABILITY_MATRIX.md — it is rendered')
  const approvals = [...new Set(events.agents
    .map((a) => (a.prompt.match(/write-approval --project \S+ --fr-id "([^"]+)"/) || [])[1])
    .filter(Boolean))].sort()
  assert.deepEqual(approvals, ['SPEC_TRACKING.md', 'SRS.md', 'TEST_INVENTORY.yaml'])
})

// ---- Round 114 站6: a closed phase's reviewed deliverable that changed is reviewed again ----
// `stale-approvals --before N` names it; Agent B reviews the change over the
// context Python built; APPROVE is bound by `write-approval --bind-context`.
const p3WithChange = (review, bindRc = 0) => makeHappyResponder([
  { match: /^changed-docs-3-1$/, respond: { stale: ['SAD.md'] } },
  { match: /^change-review-3-1-SAD\.md$/, respond: review },
  { match: /^change-bind-3-1-SAD\.md$/, respond: { rc: bindRc } },
  ...happyOverrides(),
])

test('round114: an approved change is bound before the phase advances', async () => {
  const { result, events } = await runWorkflow(WF('phase3-implementation.js'), p3WithChange(
    { review_status: 'APPROVE', reason: 'the declared __main__ entry is consistent with SPEC and SRS', citations: ['02-architecture/SAD.md:3'] }))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 200))
  const labels = events.agents.map((a) => a.label)
  assert.ok(labels.indexOf('change-bind-3-1-SAD.md') < labels.indexOf('advance-r1'))
  const bind = events.agents.find((a) => a.label === 'change-bind-3-1-SAD.md')
  assert.match(bind.prompt, /write-approval --project \S+ --fr-id "SAD\.md" --bind-context/)
  assert.doesNotMatch(bind.prompt, /reviewed_sha256/, 'the binding comes from Python, never from the agent')
})

test('round114: a rejected change stops the run before advance-phase', async () => {
  const { result, events } = await runWorkflow(WF('phase3-implementation.js'), p3WithChange(
    { review_status: 'REJECT', reason: 'drops taskq.api.deps from high_risk_modules with no recorded reason', citations: [], gaps: [{ severity: 'high' }] }))
  assert.equal(result.halt_step, 'change-review')
  assert.equal(result.owner, 'project')
  assert.ok(!events.agents.some((a) => a.label === 'advance-r1'))
})

test('round114: a change review that could not be bound stops the run', async () => {
  const { result } = await runWorkflow(WF('phase3-implementation.js'), p3WithChange(
    { review_status: 'APPROVE', reason: 'consistent with the rest of the architecture document', citations: ['x:1'] }, 1))
  assert.equal(result.halt_step, 'change-review')
})

test('a checkpoint agent that never replies is a session-limit block; one that replies rc!=0 stays infra', async () => {
  const silent = await runWorkflow(WF('phase4-testing.js'), huntResponder([{ match: /^hunt-pair-record-/, respond: null }]))
  assert.equal(silent.result.session_limit_blocked, true)
  assert.equal(silent.result.step, 'bug-hunt')
  const failed = await runWorkflow(WF('phase4-testing.js'), huntResponder([{ match: /^hunt-pair-record-/, respond: { rc: 1, findings: 0, confirmed: 0 } }]))
  assert.equal(failed.result.halt_step, 'bug-hunt')
  assert.equal(failed.result.owner, 'infra')
  assert.match(failed.result.error, /not checkpointed/)
})

test('an adjudicator that never replies is a session-limit block', async () => {
  const { result } = await runWorkflow(WF('phase4-testing.js'), huntResponder([
    ...huntConfirmedHigh,
    { match: /^hunt-pending-1a$/, respond: pendingReply([pendingRow({ status: 'refuted', needs_adjudication: true, refute_evidence: 'guard at src/x.py:3' })]) },
    { match: /^hunt-adj-1-0-[ab]$/, respond: null },
  ]))
  assert.equal(result.session_limit_blocked, true)
  assert.equal(result.step, 'bug-hunt')
})

// The hunt feeds exactly one consumer, Gate 3's adversarial_review. Measured on taskq-retry: Gate 3
// had PASSED (last_gate 3) when a usage limit stopped Advance; the next launch re-entered the hunt
// because a Gate 3 round's own commit had touched a hunted file.
for (const name of ['phase4-testing.js', 'run-all.js']) {
  test(`${name}: once Gate 3 is finalized the hunt and its resolver are not dispatched`, async () => {
    const { events } = await runWorkflow(WF(name), huntResponder([{ match: /^hunt-gate-done$/, respond: { pass: true, reason: '{"qc": true, "last_gate": 3}' } }]))
    const ls = huntLabels(events)
    assert.deepEqual(ls.filter((l) => /^hunt/.test(l)), ['hunt-gate-done'])
    const done = events.agents.find((a) => a.label === 'hunt-gate-done')
    assert.match(done.prompt, /last_gate/)
    assert.ok(ls.indexOf('hunt-gate-done') < ls.indexOf('gate3-precheck'))
  })

  test(`${name}: a Gate 3 that is not finalized, or a check that never replied, still hunts`, async () => {
    for (const respond of [{ pass: false, reason: '{"qc": false, "last_gate": 2}' }, null]) {
      const { events } = await runWorkflow(WF(name), huntResponder([{ match: /^hunt-gate-done$/, respond }]))
      assert.ok(huntLabels(events).includes('hunt-scout'), JSON.stringify(respond))
    }
  })
}

// The runtime caches agent() on (prompt, opts). The dispatch wrapper's bookkeeping preamble
// carried the records buffered since the previous dispatch — inside pipeline()/parallel() that
// depends on which agents finished first. Measured on taskq-retry: a resume served 79 of 185
// cached results and re-ran the rest, because hunt-pair-record-1's preamble listed one record
// in the first run and several on resume (cached calls return instantly).
async function promptsUnderOrder(name, over, slowFirst) {
  const base = huntResponder(over)
  const rank = (l) => { const m = /^(?:hunt-(?:pair-record-)?(\d+)|gate4-da-([a-z_]+)-r)/.exec(l); return m ? (m[1] !== undefined ? +m[1] : m[2].length) : null }
  const { events } = await runWorkflow(WF(name), (call, ev) => {
    const r = rank(call.label)
    const ms = r === null ? 0 : 1 + (slowFirst ? 30 - r : r)
    return new Promise((res) => setTimeout(() => res(base(call, ev)), ms))
  })
  return new Map(events.agents.map((a) => [a.label, a.prompt]))
}
for (const [name, over] of [
  ['phase4-testing.js', [{ match: /^hunt-\d+-(correctness|general)$/, respond: { findings: [huntFinding({ severity: 'medium' })] } }]],
  ['phase6-quality.js', [{ match: /^phase-cursor/, respond: { current_phase: 6 } }, { match: /^gate4-precheck$/, respond: { pass: false, reason: 'not finalized' } }]],
]) {
  test(`${name}: every prompt is the same whichever concurrent agent finishes first`, async () => {
    const a = await promptsUnderOrder(name, over, false)
    const b = await promptsUnderOrder(name, over, true)
    assert.deepEqual([...a.keys()].sort(), [...b.keys()].sort())
    const differ = [...a.keys()].filter((k) => a.get(k) !== b.get(k))
    assert.deepEqual(differ, [], 'prompt text depends on completion order')
    const batches = [...a.values()].map((p) => (p.match(/--batch ("(?:[^"\\]|\\.)*")/) || [])[1]).filter(Boolean)
    const roles = batches.flatMap((b) => JSON.parse(JSON.parse(b)).map((r) => r.role))
    assert.equal(roles.length, new Set(roles).size, 'no record is flushed twice')
    assert.ok(roles.length >= a.size - 1, `records were dropped: ${roles.length} of ${a.size}`)
    assert.ok(batches.every((b) => JSON.parse(JSON.parse(b)).length <= 40), 'one flush carries at most 40 records')
  })
}

test('round120: a halt hands its step\'s last report to record-block', async () => {
  const o = [cursorAt(4), { match: /advance-verify/, respond: () => ({ current_phase: 4 }) },
    { match: /^advance-r/, respond: "`C5` can't match X-MARK\nADVANCE: FAIL — X" }, ...happyOverrides()]
  const { events } = await runWorkflow(RUNALL, makeHappyResponder(o))
  const rec = events.agents.filter((a) => a.label === 'record-block')
  assert.equal(rec.length, 1)
  assert.match(rec[0].prompt, /--detail '[^'`]*X-MARK[^'`]*'/)
})

test('round120: an escalated advance stops after one round and its reason reaches the ledger command', async () => {
  for (const [n, lab] of [[3, 'advance-r'], [4, 'advance-r'], [5, 'advance-r'], [6, 'tag-advance-r'], [7, 'advance-r'], [8, 'advance-r']]) {
    const o = [cursorAt(n),
      { match: /advance-verify/, respond: () => ({ current_phase: n }) },
      { match: /^(tag-)?advance-r/, respond: "C5 `TC-\\d+` can't match our ids.\nADVANCE: ESCALATE — harness/scripts/phase_auditor.py" },
      ...happyOverrides()]
    const { result, events } = await runWorkflow(RUNALL, makeHappyResponder(o))
    const rounds = events.agents.filter((a) => a.label.startsWith(lab))
    assert.equal(rounds.length, 1, `P${n}: ${rounds.length} rounds; ${JSON.stringify(result).slice(0, 300)}`)
    const rec = events.agents.filter((a) => a.label === 'record-block')
    assert.equal(rec.length, 1)
    assert.match(rec[0].prompt, /--detail '[^'`]*phase_auditor\.py'/)
  }
})
test('round120: a failed advance hands its report to the next round', async () => {
  const o = [cursorAt(4), { match: /advance-verify/, respond: () => ({ current_phase: 4 }) },
    { match: /^advance-r/, respond: 'found X-MARK\nADVANCE: FAIL — X' }, ...happyOverrides()]
  const { events } = await runWorkflow(RUNALL, makeHappyResponder(o))
  const r = events.agents.filter((a) => /^advance-r/.test(a.label))
  assert.equal(r.length, 5)
  assert.ok(!r[0].prompt.includes('X-MARK')); assert.ok(r[1].prompt.includes('X-MARK'))
})
test('round120: ESCALATE never overrides a state.json that did advance', async () => {
  const o = [cursorAt(8), { match: /advance-verify/, respond: () => ({ current_phase: 9 }) },
    { match: /^advance-r/, respond: 'ADVANCE: ESCALATE — x' }, ...happyOverrides()]
  const { result } = await runWorkflow(RUNALL, makeHappyResponder(o))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
})

// Of 23 real advance reports, 8 put text after the verdict line, so neither "anywhere in the
// report" nor "the last line" is where the verdict is.
for (const [what, report, rounds] of [
  ['named in prose before a FAIL', 'A lint error (not ADVANCE: ESCALATE).\nADVANCE: FAIL — E501', 5],
  ['quoted from the previous round before a FAIL', 'Last round said:\nADVANCE: ESCALATE — x\nFixed it since.\nADVANCE: FAIL — E501', 5],
  ['named in prose after a FAIL', 'ADVANCE: FAIL — E501\nI did not use ADVANCE: ESCALATE: ruff is in scope.', 5],
  ['the rule quoted from the prompt', 'Report final line: "ADVANCE: PASS|FAIL|ESCALATE — <details>".\nADVANCE: FAIL — E501', 5],
  ['the verdict, then the block it quotes', 'ADVANCE: ESCALATE — harness/x.py:\n```\n[BLOCKED] C5\n```\n(needs a pin)', 1],
  ['the verdict in bold', 'x\n**ADVANCE: ESCALATE** — harness/x.py\n\n', 1],
]) {
  test(`round122: ESCALATE is the report's verdict line — ${what}`, async () => {
    const o = [cursorAt(4), { match: /advance-verify/, respond: () => ({ current_phase: 4 }) },
      { match: /^advance-r/, respond: report }, ...happyOverrides()]
    const { events } = await runWorkflow(RUNALL, makeHappyResponder(o))
    assert.equal(events.agents.filter((a) => /^advance-r/.test(a.label)).length, rounds)
  })
}

// P1 and P2 took the agent's word for it; state.json is what advance-phase writes.
for (const [n, file] of [[1, 'phase1-requirements.js'], [2, 'phase2-architecture.js']]) {
  for (const [what, report, landed, ok] of [
    ['a FAIL that quotes PASS', 'I cannot report "ADVANCE: PASS".\nADVANCE: FAIL — Phase Truth 82%', n, false],
    ['a PASS that state.json denies', 'ADVANCE: PASS', n, false],
    ['a landed advance reported in other words', 'Advanced; HANDOVER.md is current.', n + 1, true],
  ]) {
    test(`round123: ${file} — ${what}`, async () => {
      const { result } = await runWorkflow(WF(file), makeHappyResponder([
        { match: /^advance-verify/, respond: { current_phase: landed } },
        { match: /^advance(-r\d)?$/, respond: report }, ...happyOverrides()]))
      if (ok) assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
      else assert.equal(result.halt_step, 'advance-phase', JSON.stringify(result).slice(0, 300))
    })
  }
}
test('round123: run-all does not start Phase 2 on a Phase 1 that did not advance', async () => {
  const { events } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(1),
    { match: /^advance-verify/, respond: { current_phase: 1 } },
    { match: /^advance$/, respond: 'I cannot report "ADVANCE: PASS".\nADVANCE: FAIL — x' }, ...happyOverrides()]))
  assert.equal(events.agents.filter((a) => /^record-block/.test(a.label)).length, 1)
  assert.ok(!events.agents.some((a) => /^P2 /.test(String(a.phase))), JSON.stringify([...new Set(events.agents.map((a) => a.phase))]))
})

// Every remaining verdict that was a search for "<WORD>: PASS" in an agent's prose. The first
// report is the shape a real preflight took: a step line says PASS, the verdict says FAIL.
const structured = (label, text) => ({ match: label, respond: (c) => (c.schema
  ? { pass: false, reason: text, verify_rc: 1, detail: text } : text) })
for (const [file, label, word, step] of [
  ['phase1-requirements.js', /^preflight/, 'PREFLIGHT', 'preflight'],
  ['phase1-requirements.js', /^constitution/, 'CONSTITUTION', 'constitution'],
  ['phase1-requirements.js', /^forward-ref-check/, 'FWDREF', 'forward-ref-check'],
  ['phase1-requirements.js', /^push-/, 'PUSH', 'push-checkpoint'],
  ['phase2-architecture.js', /^preflight/, 'PREFLIGHT', 'preflight'],
  ['phase2-architecture.js', /^constitution-adr/, 'ADR-CONSTITUTION', 'adr-constitution'],
  ['phase2-architecture.js', /^sab-generation/, 'SAB', 'sab-generation'],
  ['phase2-architecture.js', /^constitution-\d/, 'CONSTITUTION', 'constitution'],
  ['phase2-architecture.js', /^push-/, 'PUSH', 'push-checkpoint'],
]) {
  test(`round124: ${file} — a ${word} report whose step passed and whose verdict did not`, async () => {
    const { result } = await runWorkflow(WF(file), makeHappyResponder([
      structured(label, `- Step 2 ${word}: PASS\n- Step 3: FAIL\n${word}: FAIL — x`), ...happyOverrides()]))
    assert.equal(result.halt_step, step, JSON.stringify(result).slice(0, 300))
  })
}
for (const file of ['phase1-requirements.js', 'phase2-architecture.js', 'phase4-testing.js', 'phase5-verification.js',
  'phase6-quality.js', 'phase7-risk.js', 'phase8-config.js']) {
  test(`round124: ${file} — SYNC: PASS while origin lacks the commit`, async () => {
    const { result } = await runWorkflow(WF(file), makeHappyResponder([
      NOT_ON_ORIGIN,
      { match: /^sync-\d/, respond: 'SYNC: PASS' }, ...sweepOverrides(file)]))
    assert.equal(result.halt_step, 'post-advance-push', JSON.stringify(result).slice(0, 300))
  })
}
test('round124: a push that landed counts, however the agent words it', async () => {
  const { result } = await runWorkflow(WF('phase4-testing.js'), makeHappyResponder([
    { match: /^sync-verify/, respond: { rc: 0 } },
    { match: /^sync-\d/, respond: 'Everything up-to-date' }, ...sweepOverrides('phase4-testing.js')]))
  assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
})
test('round124: no workflow decides on "<WORD>: PASS" found in prose', async () => {
  for (const name of [...ALL_WORKFLOW_FILES, 'run-all.js']) {
    const src = await readFile(WF(name), 'utf8')
    assert.deepEqual(src.match(/\/[A-Z-]+:\\s\*PASS\/\.test\([^)]*\)/g) || [], [], name)
  }
})
test('round124: the Sync check itself, run against real repositories', async () => {
  const { events } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder(sweepOverrides('phase8-config.js')))
  const prompt = events.agents.find((a) => /^sync-verify/.test(a.label)).prompt
  const command = prompt.match(/`(.+)`/s)[1]
  const dir = await mkdtemp(join(tmpdir(), 'sync-verify-'))
  try {
    const sh = (c) => execFileSync('bash', ['-c', c], { cwd: dir, encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'] })
    const g = 'git -C work -c user.name=t -c user.email=t@example.com '
    sh(`git init -q --bare origin.git && git init -q -b main work && git -C work config core.hooksPath /dev/null && ${g} commit -q --allow-empty -m a && git -C work remote add origin ../origin.git && git -C work push -q origin main`)
    const repo = command.match(/git -C (\S+) fetch/)[1]
    const rc = () => +sh(command.replaceAll('git -C ' + repo + ' ', 'git -C work ')).match(/RC=(\d+)/)[1]
    assert.equal(rc(), 0, 'pushed')
    sh(`${g} commit -q --allow-empty -m b`)
    assert.notEqual(rc(), 0, 'a commit origin does not have')
    sh('git -C work push -q origin main && git -C work tag harness-v4-x-score99')
    assert.notEqual(rc(), 0, 'a release tag origin does not have')
    sh('git -C work push -q origin --tags')
    assert.equal(rc(), 0, 'both published')
    sh(`${g} tag -f harness-v4-x-score99 main~1`)
    assert.notEqual(rc(), 0, 'a release tag that names another commit on origin')
    sh('git -C work push -q -f origin --tags && mv origin.git gone.git')
    assert.notEqual(rc(), 0, 'origin cannot be asked, though it had the commit when last seen')
  } finally {
    await rm(dir, { recursive: true, force: true })
  }
})

// run-all pushes P1, P2 and P4-P7 through advance-phase --push. state.json has moved on by the
// time that push fails, so the advance verdict cannot see it.
for (const n of SYNC_FOLDED) {
  const over = (push) => {
    let pushed = false
    return [cursorAt(n),
      { match: /^sync-verify/, respond: (c) => ({ rc: !String(c.phase).startsWith(`P${n} `) || pushed ? 0 : 1 }) },
      { match: /^sync-\d+$/, respond: () => { pushed = push; return 'report' } }, ...happyOverrides()]
  }
  test(`round125: run-all halts in P${n} when its handover commit never reaches origin`, async () => {
    const { result, events } = await runWorkflow(RUNALL, makeHappyResponder(over(false)))
    assert.equal(result.halt_step, 'post-advance-push', JSON.stringify(result).slice(0, 300))
    assert.equal(result.phase, n)
    assert.equal(phaseLabels(events, n).filter((l) => /^sync-\d+$/.test(l)).length, 3)
  })
  test(`round125: run-all publishes P${n}'s stranded commit and goes on`, async () => {
    const { result, events } = await runWorkflow(RUNALL, makeHappyResponder(over(true)))
    assert.equal(result.error, undefined, JSON.stringify(result).slice(0, 300))
    assert.equal(phaseLabels(events, n).filter((l) => /^sync-\d+$/.test(l)).length, 1)
  })
}

// A null reply is a quota cap, not a failed push or a refused advance.
for (const file of PHASE_FILES) {
  for (const [match, first] of [[/^sync-verify/, 'sync-verify-1'], [/^advance-verify/, 'advance-verify-r1']]) {
    test(`round126: ${file} halts for the quota when ${first} is blocked`, async () => {
      const { result, events } = await runWorkflow(WF(file), makeHappyResponder([{ match, respond: null }, ...sweepOverrides(file)]))
      assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
      assert.equal(result.phase, PHASE_FILES.indexOf(file) + 1)
      assert.deepEqual(events.agents.map((a) => a.label).filter((l) => match.test(l)), [first])
    })
  }
}
for (const n of SYNC_FOLDED) {
  test(`round126: run-all halts for the quota when P${n}'s push check is blocked`, async () => {
    const { result, events } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(n), { match: /^sync-verify/, respond: null }, ...happyOverrides()]))
    assert.equal(result.session_limit_blocked, true, JSON.stringify(result).slice(0, 300))
    assert.equal(result.phase, n)
    assert.deepEqual(phaseLabels(events, n).filter((l) => /^sync-/.test(l)), ['sync-verify-0'])
  })
}

// A usage limit answers nothing from some dispatch on. Whichever one it is, the
// halt must say so, not name whatever the missing answer was read as.
// Twice: the happy pack reports every gate as already finalized, which skips the gate rounds.
const GATE_OPEN = [{ match: /^gate\d-precheck$/, respond: { pass: false, reason: '{"qc": false}' } },
  { match: /^gate[234]-verify/, respond: { verify_rc: 0, detail: 'RC=0' } }]
for (const file of ALL_WORKFLOW_FILES) for (const [name, extra] of [['gates finalized', []], ['gates open', GATE_OPEN]]) {
  test(`round127: ${file} (${name}) halts for the quota from every dispatch it can run out at`, async () => {
    const happy = () => makeHappyResponder([...extra, ...sweepOverrides(file)])
    const base = await runWorkflow(WF(file), happy())
    assert.equal(base.result.error, undefined, JSON.stringify(base.result).slice(0, 300))
    const wrong = []
    for (let k = 0; k < base.events.agents.length; k++) {
      const answer = happy()
      let seen = 0
      const { result, events } = await runWorkflow(WF(file), (c, ev) => (seen++ >= k ? null : answer(c, ev)))
      if (result.session_limit_blocked !== true) wrong.push(`${events.agents[k].label} => ${result.halt_step || String(result.error).slice(0, 60)}`)
    }
    assert.deepEqual(wrong, [])
  })
}
test('round127: a quota halt keeps the halt it replaced', async () => {
  const { result } = await runWorkflow(WF('phase4-testing.js'), makeHappyResponder([{ match: /^env-check$/, respond: null }, ...happyOverrides()]))
  assert.equal(result.halt_step, 'env-check')
  assert.match(result.message, /env-check/)
  assert.ok(result.detail.error, JSON.stringify(result))
})
// Counterexamples: the project failed, and an agent that only records it (or an earlier one) went unanswered.
test('round127: a gate that failed stays a gate failure when only its recorder is blocked', async () => {
  const { result } = await runWorkflow(WF('phase4-testing.js'), makeHappyResponder([
    { match: /^gate3-precheck$/, respond: { pass: false, reason: '{"qc": false}' } },
    { match: /^gate3-verify/, respond: { verify_rc: 1, detail: 'below threshold' } },
    { match: /^deferred-fixes-g3$/, respond: null }, ...happyOverrides()]))
  assert.equal(result.session_limit_blocked, undefined)
  assert.equal(result.halt_step, 'gate3')
})
test('round127: run-all keeps a real halt when record-block is blocked', async () => {
  const { result } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(4),
    { match: /^env-check$/, respond: { ok: false, rc: 1, pass: false, reason: 'no venv', detail: 'no venv' } },
    { match: /^preflight$/, respond: { pass: false, reason: 'ruff failed' } },
    { match: /^record-block$/, respond: null }, ...happyOverrides()]))
  assert.equal(result.session_limit_blocked, undefined)
  assert.equal(result.halt_step, 'preflight')
})
// Publishing a milestone or a note about the failure comes after the verdict too.
const TWO_FRS = [{ match: /^load-ctx/, respond: { fr_ids: ['FR-01', 'FR-02'], fr_count: 2 } },
  { match: /^delta-fastpath$/, respond: { pass_fr_ids: [], fail_fr_ids: ['FR-01', 'FR-02'] } }]
for (const [file, label] of [['phase3-implementation.js', 'milestone-p3-mid'], ['phase4-testing.js', 'milestone-p4-mid']]) {
  test(`round129: a failed FR stays a Gate 1 failure when ${label} is blocked`, async () => {
    const { result, events } = await runWorkflow(WF(file), makeHappyResponder([...TWO_FRS,
      { match: /^gate1-verify-.*FR-01/, respond: { pass: false, reason: 'GATE1_VERIFIED_FAIL score=71.4' } },
      { match: new RegExp('^' + label + '$'), respond: null }, ...happyOverrides()]))
    assert.ok(events.agents.some((a) => a.label === label), events.agents.map((a) => a.label).join(' '))
    assert.equal(result.session_limit_blocked, undefined, JSON.stringify(result).slice(0, 300))
    assert.equal(result.halt_step, 'gate1')
    assert.deepEqual(result.gate1Fail, ['FR-01'])
  })
}
test('round129: a refused push stays one when the agent noting it in HANDOVER.md is blocked', async () => {
  const { result, events } = await runWorkflow(RUNALL, makeHappyResponder([cursorAt(3), NOT_ON_ORIGIN,
    { match: /^sync-handover-note$/, respond: null }, ...happyOverrides()]))
  assert.ok(events.agents.some((a) => a.label === 'sync-handover-note'))
  assert.equal(result.session_limit_blocked, undefined, JSON.stringify(result).slice(0, 300))
})
test('round127: an agent that answers after a silent one is believed', async () => {
  let n = 0
  const { result } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder([
    { match: /^preflight-a/, respond: () => (n++ === 0 ? null : { pass: false, reason: 'SPEC.md missing' }) }, ...happyOverrides()]))
  assert.equal(result.session_limit_blocked, undefined)
  assert.equal(result.halt_step, 'preflight')
})

// ── Round 132 ────────────────────────────────────────────────────────────────
const at8 = { match: /^phase-cursor/, respond: { current_phase: 8 } }
for (const name of ['phase8-config.js', 'run-all.js']) {
  test(`round132: ${name} re-runs Gate 4 when code moved after its PASS, then re-tags`, async () => {
    const { events } = await runWorkflow(WF(name), makeHappyResponder([at8, { match: /^gate4-covers$/, respond: { rc: 1 } }, ...happyOverrides()]))
    const ls = labelsOf(events)
    const at = (l) => { const i = ls.indexOf(l); assert.ok(i >= 0, `${l} not dispatched: ${ls.join(' ')}`); return i }
    assert.ok(at('gate4-covers') < at('gate4-r1') && at('gate4-r1') < at('gate4-notes') && at('gate4-notes') < at('gate4-retag'))
    assert.ok(!ls.includes('gate4-precheck'), 'last_gate >= 4 is the stale verdict, not an answer')
    assert.ok(at('gate4-retag') < ls.findIndex((l) => /^advance/.test(l)))
  })
  test(`round132: ${name} runs no Gate 4 in Phase 8 when nothing moved`, async () => {
    const { events } = await runWorkflow(WF(name), makeHappyResponder([at8, ...happyOverrides()]))
    assert.ok(!labelsOf(events).some((l) => /^gate4-(r|da|notes)/.test(l)))
  })
}

test('round132: a PASS that was never tagged is tagged, not measured again', async () => {
  const { events } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder([at8, { match: /^gate4-covers$/, respond: { rc: 2 } }, ...happyOverrides()]))
  const ls = labelsOf(events)
  assert.ok(ls.includes('gate4-notes') && ls.includes('gate4-retag') && !ls.some((l) => /^gate4-r\d/.test(l)))
})

test('round132: release notes that were not updated stop the re-tag', async () => {
  const { result, events } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder([at8, { match: /^gate4-covers$/, respond: { rc: 1 } },
    { match: /^gate4-notes$/, respond: { pass: false, reason: 'sim' } }, ...happyOverrides()]))
  assert.equal(result.halt_step, 'gate4-notes')
  assert.ok(!labelsOf(events).includes('gate4-retag'))
})

test('round132: a Phase 8 Gate 4 that fails stops the release', async () => {
  const { result, events } = await runWorkflow(WF('phase8-config.js'), makeHappyResponder([at8,
    { match: /^gate4-covers$/, respond: { rc: 1 } },
    { match: /^gate4-verify-r/, respond: { verify_rc: 1, detail: 'sim' } }, ...happyOverrides()]))
  assert.equal(result.halt_step, 'gate4')
  assert.ok(!labelsOf(events).some((l) => /^(gate4-retag|advance)/.test(l)))
})

for (const name of ['phase1-requirements.js', 'run-all.js']) {
  test(`round132: ${name} stops on the user's questions before anything is derived from the SRS`, async () => {
    const { result, events } = await runWorkflow(WF(name), makeHappyResponder([
      { match: /^phase-cursor/, respond: { current_phase: 1 } },
      { match: /^open-questions$/, respond: { pass: false, reason: 'FR-01-deferred: which characters?' } }, ...happyOverrides()]))
    assert.equal(result.halt_step, 'open-questions')
    if (name === 'run-all.js') {
      assert.match(events.agents.find((a) => a.label === 'record-block').prompt, /--owner '?project/)
    } else assert.equal(result.owner, 'project')
    assert.match(result.error, /which characters\?/)
    assert.deepEqual(labelsOf(events).filter((l) => /^a-/.test(l)), ['a-srs-r1'])
  })
}

test('round132: a medium gap is for the author to close and for the reviewer to check first', async () => {
  const gap = { severity: 'medium', issue: 'AC-1.7 has no citation', evidence_type: 'real_invention' }
  const { events } = await runWorkflow(WF('phase1-requirements.js'), makeHappyResponder([
    { match: /^sbr-1-r1$/, respond: JSON.stringify({ ...JSON.parse(SBR_JSON), gaps: [gap, { severity: 'low', issue: 'nit-xyz' }], escalation_action: 'retry' }) },
    ...happyOverrides()]))
  const prompt = (l) => events.agents.find((a) => a.label === l).prompt
  assert.match(prompt('a-srs-r2'), /Close EVERY high and medium gap/)
  assert.ok(prompt('b-srs-r2').includes('AC-1.7 has no citation') && !prompt('b-srs-r2').includes('nit-xyz'))
  assert.ok(!prompt('b-srs-r1').includes('GAPS THE PREVIOUS ROUND'))
})

test('round132: a p3-mid milestone that did not land is said, and does not stop the FRs', async () => {
  const { result, events } = await runWorkflow(WF('phase3-implementation.js'), makeHappyResponder([
    { match: /^load-ctx/, respond: { fr_ids: ['FR-01', 'FR-02', 'FR-03'], fr_count: 3 } },
    { match: /^milestone-p3-mid/, respond: { pass: false, reason: 'CI red: 41.1%' } }, ...happyOverrides()]))
  assert.ok(labelsOf(events).includes('milestone-p3-mid'))
  assert.match(events.logs.join(' '), /p3-mid NOT on a green build.*41\.1%/)
  assert.notEqual(result.halt_step, 'milestone')
})
