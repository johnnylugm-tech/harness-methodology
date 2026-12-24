"""Phase 4 (Testing) workflow assembly — Round 15 station3 extraction from
the former monolithic phase_specs.py. See scripts/workflowgen/spec_shared.py
for the cross-phase _render_meta.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from . import js_blocks as B
from . import spec_shared as S
from .spec_shared import _render_meta

_HEADER_4 = f"""\
// Phase 4 — Testing (faithful to .methodology/phase4_plan.md v2.12.0)
//
// GENERATED FILE — do not hand-edit. Source of truth:
// scripts/workflowgen/phase_specs.py::generate_phase4() (+ js_blocks.py for
// the blocks shared across phase workflow files). Regenerate with:
//   python3 scripts/workflowgen/generate_workflows.py --write --phase 4
//
// Structure: FR-loop型 + adversarial bug hunt + Gate 3 ({S.gate_dim_count(3)} dims) exit.
// CHECKPOINT-0 TEST_PLAN → per-FR GATE1-DELTA → TEST_RESULTS/COVERAGE →
// Step 4b bug hunt (adversarial_review is a Gate 3 dim, needs bug_hunt_report.json)
// → Gate 3 → p4-pre-gate3 milestone + advance.
//
// Playbook lessons: NO import/fs/process, Bash CLI, SCOPE RULES,
// PY = .venv/bin/python, scriptPath launch.
// v4 (2026-07-02): gate verdicts use FLAT schema: (playbook §5.2 rev) — regex
// over LLM prose was the root cause of the #126/#134/#135/#136/ENV_CHECK_RC
// bug class. Heavy orchestrators keep prose narrative; verdicts come from
// schema proxy agents reading harness artifacts (manifest qc, state.json, rc).
"""

_META_PHASES_4 = [
    "Entry & Preflight", "Test Plan", "Env Check",
    "Load FRs", "Per-FR Delta", "Declared Tests", "Coverage", "Bug Hunt", "Artifacts Commit",
    "Gate 3", "Preview Next-Phase", "Advance", "Sync",
]


def _render_test_plan() -> str:
    return (
        B.render_phase_header("Test Plan")
        + "log('Generate 04-testing/TEST_PLAN.md from SRS FR acceptance criteria')\n"
        + "const testPlanReport = await agent(\n"
        + "  'YOU ARE THE P4 TEST PLAN AUTHOR. Generate TEST_PLAN.md (runs once before per-FR testing).\\n'\n"
        + "  + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "  + 'Steps (create 04-testing/ if missing):\\n'\n"
        + "  + '1. Read 01-requirements/SRS.md FR acceptance criteria + .methodology/quality_manifest.json FR list + TEST_INVENTORY.yaml (if present).\\n'\n"
        + "  + '2. Write ' + REPO + '/04-testing/TEST_PLAN.md. For each FR: test case ID, description, input, expected output, priority. Include positive, negative, boundary, and edge-case categories. Cover ALL FRs + NFRs. A case already in TEST_INVENTORY.yaml keeps that tc_id and names its test_function; any other case takes an ID the inventory does not use.\\n'\n"
        + "  + '3. Verify TEST_PLAN.md covers every FR from the manifest.\\n\\n'\n"
        + "  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if TEST_PLAN.md was written and covers every FR; reason = one-line summary.\\n\\n'\n"
        + "  + 'SCOPE RULES:\\n- DO NOT run TDD/run-gate/bug-hunt/advance.\\n- DO NOT modify harness/.\\n- ONLY author TEST_PLAN.md.',\n"
        + "  { label: 'test-plan', phase: 'Test Plan', agentType: 'general-purpose', schema: VERDICT_SCHEMA },\n"
        + ")\n"
        + "if (!(testPlanReport && testPlanReport.pass === true)) {\n"
        + "  return halt('test-plan', { error: 'Phase 4 TEST_PLAN did not PASS', reason: testPlanReport ? String(testPlanReport.reason ?? '').slice(-500) : 'agent returned null' })\n"
        + "}\n"
    )


def _declared_no_reply(var: str, indent: str) -> str:
    """`declaredRc` is null only when agent() gave no reply: a session-limit block,
    not a row the project left undelivered (Round 118 review F6)."""
    return S.render_session_block_guard(
        var, "declared-tests", 4, indent=indent, when=f"{var} === null",
        message="declared-check gave no reply (session/rate limit or API error); relaunch after the quota resets.")


def _render_declared_tests() -> str:
    """Round 114 站5 — the tests TEST_SPEC declares outside every FR's rows.

    FR rows are written by the P3 per-FR loop and judged by Gate 1. NFR
    sections, the deferred table and smoke rows had no step and no deadline:
    all 89 undelivered declared tests in the corpus are such rows. This step
    writes them before Coverage and Gate 3 measure the suite; the deadline is
    `advance-phase --completed 4` (exit 52), which re-asks the same command.

    Round 118 站6. That deadline's remedy is "write it and make it pass"; the
    step only wrote. A declared test that exists and fails is a product
    defect, and a writer barred from source can only leave it red — measured
    on taskq-retry: 6 rows, all `failed`, halt after two rounds. Rows are now
    asked by kind: unwritten -> the writer (unchanged), failing -> a resolver
    that fixes what the row judges and may not touch the declared test.

    Round 118 站7. Splitting by outcome assumed the declared test is right; a
    writer's own skip or wrong assertion then reached nobody allowed to edit
    it, a test first written in round 2 got one resolver round, and the
    resolver could rewrite "an existing test asserting the opposite" — FR
    tests Gate 1 verified included. Two stages now: every row is written
    first, then each round a reviewer aligns the tests with their rows (test
    files only) and the resolver fixes the product (no declared test).
    """
    return (
        B.render_phase_header("Declared Tests")
        + "log('Declared tests no FR owns (NFR sections, the deferred table): write them before Gate 3')\n"
        + "const declaredCmd = PY + ' ' + REPO + '/harness_cli.py undelivered-tests --project ' + REPO + ' --non-fr'\n"
        + "const declaredRc = async (kind, round) => {\n"
        + "  const r = await agent('Run EXACTLY this via the Bash tool:\\n`' + declaredCmd + (kind ? ' --kind ' + kind : '') + '; echo RC=$?`\\nReport via the StructuredOutput tool: rc = the exact number on the final RC= line.',\n"
        + "    { label: 'declared-check-' + (kind || 'all') + '-r' + round, phase: 'Declared Tests', agentType: 'general-purpose', schema: RC_SCHEMA })\n"
        + "  return r ? r.rc : null\n"
        + "}\n"
        + "const testsOnly = 'SCOPE RULES:\\n- ONLY test files; DO NOT edit source or any phase deliverable, DO NOT rename a declared test, DO NOT run run-gate / advance-phase.'\n"
        + "let unwritten = await declaredRc('unwritten', 1)\n"
        + _declared_no_reply("unwritten", "")
        + "for (let round = 1; round <= 2 && unwritten !== 0; round++) {\n"
        + "  await agent(\n"
        + "    'YOU ARE THE P4 TEST AUTHOR for the tests TEST_SPEC.md declares outside every FR\\'s rows.\\n'\n"
        + "    + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "    + '1. `' + declaredCmd + ' --kind unwritten` lists each one and its section.\\n'\n"
        + "    + '2. Write each, EXACTLY that name, from its row in 02-architecture/TEST_SPEC.md (Inputs, precondition, sub-assertions), in an NFR test file. Assert what the row says about the product; no `assert True`, no skip.\\n'\n"
        + "    + '3. A suite-level criterion READS the harness evidence (.methodology/gate_evidence/, the coverage report); it never runs pytest over its own directory or `make verify-system`.\\n'\n"
        + "    + '4. Run them. One that states its row and fails is a product defect: leave it failing, never loosen what the row states. Commit only the test files: `git -C ' + REPO + ' add <files> && git -C ' + REPO + ' commit -m \"test(P4): declared tests no FR owns\"`.\\n\\n'\n"
        + "    + testsOnly,\n"
        + "    { label: 'declared-write-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })\n"
        + "  unwritten = await declaredRc('unwritten', round + 1)\n"
        + _declared_no_reply("unwritten", "  ")
        + "}\n"
        + "let undelivered = unwritten === 0 ? await declaredRc('', 1) : unwritten\n"
        + _declared_no_reply("undelivered", "")
        + "for (let round = 1; round <= 2 && unwritten === 0 && undelivered !== 0; round++) {\n"
        + "  await agent(\n"
        + "    'YOU ARE THE P4 DECLARED-TEST REVIEWER. REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n'\n"
        + "    + '`' + declaredCmd + '` lists declared tests with no passing result. Fix a test only where it departs from its TEST_SPEC.md row: a skip/xfail, an assertion the row does not state, a setup/fixture error in the test file, a wrong name or place. A test that states its row stays, even failing (the product is fixed next); never loosen what the row states. Commit `test(P4): align declared tests with their rows`.\\n'\n"
        + "    + testsOnly,\n"
        + "    { label: 'declared-review-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })\n"
        + "  await agent(\n"
        + "    'YOU ARE THE P4 DECLARED-TEST RESOLVER. REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n'\n"
        + "    + '`' + declaredCmd + ' --kind failing` lists declared tests that run and fail: the product misses its TEST_SPEC.md row. Per test: minimal fix to what the row judges (source, an artifact, or an undeclared test when the row judges test code) until it passes; full suite green; commit `fix(<scope>): satisfy <test>`. Passing only by changing a declared test: leave it failing.\\n'\n"
        + "    + 'SCOPE RULES:\\n- NEVER edit TEST_SPEC/SRS/SAD or any test TEST_SPEC.md declares (FR rows included); no skip/xfail/no-cover. DO NOT modify harness/ (HR-17), DO NOT run run-gate / advance-phase.',\n"
        + "    { label: 'declared-fix-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })\n"
        + "  undelivered = await declaredRc('', round + 1)\n"
        + _declared_no_reply("undelivered", "  ")
        + "}\n"
        + "if (undelivered !== 0) {\n"
        + "  return halt('declared-tests', { error: 'declared tests outside every FR\\'s rows still ' + (unwritten === 0 ? 'failing after 2 resolving rounds (one that passes only by changing another declared test is a TEST_SPEC contradiction)' : 'unwritten after 2 writing rounds') + ' — `harness_cli.py undelivered-tests --non-fr` lists them', owner: 'project' })\n"
        + "}\n"
    )


def _render_coverage() -> str:
    return (
        B.render_phase_header("Coverage")
        + "log('Generate TEST_RESULTS.md + COVERAGE_REPORT.md (cross-artifact validated at Gate 3)')\n"
        + "const coverageReport = await agent(\n"
        + "  'YOU ARE THE P4 COVERAGE AUTHOR. Generate the test-results + coverage deliverables.\\n'\n"
        + "  + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "  + 'Steps:\\n'\n"
        + "  + '1. TEST_RESULTS: write ' + REPO + '/04-testing/TEST_RESULTS.md — summarise test execution: cases run, pass/fail, deferred issues. Include the VERBATIM pytest summary line of the run you are describing (the `N passed, M skipped … in T s` line pytest prints); `cross_artifact.check_test_count_reconciliation` compares its counts against the framework own run_suite measurement and reports a mismatch as CRITICAL, so this document cannot record a run over a tree the project does not deliver. Scope the run to the `test_target` step 2 reads, NOT to the repository root — the root also holds the vendored harness copy, and a run from there collects thousands of the framework own tests. Measured: one project recorded `4 failed, 7563 passed, 3 skipped` for a 349-test tree, and that number then travelled into BASELINE.md and VERIFICATION_REPORT.md unchallenged.\\n'\n"
        + "  + '2. COVERAGE: read TESTS=`test_target` and SRC=`cov_target` (project-relative) from ' + REPO + '/.sessi-work/phase4_ctx.json — load-context writes them from the resolver Gate 3 re-measures with. Do NOT substitute your own: the layout differs between projects, and .coveragerc may scope SRC. Run `' + PY + ' -m pytest ' + REPO + '/<TESTS> --cov=<SRC> --cov-report=term-missing -q | tee ' + REPO + '/04-testing/coverage_raw.txt` then `' + PY + ' -m coverage report --format=total`. Write ' + REPO + '/04-testing/COVERAGE_REPORT.md with overall coverage % (≥80% for Gate 3), per-module breakdown, uncovered lines.\\n'\n"
        + "  + '   WARNING: cross_artifact.py validates these numbers against live pytest --cov at Gate 3 — fabricated numbers are caught. Use REAL numbers.\\n\\n'\n"
        + "  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if both docs were written from real pytest output; reason = one-line summary.\\n\\n'\n"
        + "  + 'SCOPE RULES:\\n- DO NOT run run-gate / bug-hunt / advance.\\n- DO NOT modify harness/.\\n- DO NOT fabricate coverage numbers.\\n- ONLY generate the 2 docs from real pytest output.',\n"
        + "  { label: 'coverage', phase: 'Coverage', agentType: 'general-purpose', schema: VERDICT_SCHEMA },\n"
        + ")\n"
        + "if (!(coverageReport && coverageReport.pass === true)) {\n"
        + "  return halt('coverage-docs', { error: 'Phase 4 coverage docs did not PASS', reason: coverageReport ? String(coverageReport.reason ?? '').slice(-500) : 'agent returned null' })\n"
        + "}\n"
    )


# hunt_bugs.md run by the workflow itself. A workflow agent() child has no
# Agent tool, so the scout, every hunter and both verifiers of each finding
# are dispatched here; JS applies the strict confirmation rule and hands the
# judged findings to `record-bug-hunt` one pair at a time, as each is judged, so a
# run that dies keeps what it finished; a recorded hunt that is still current is not re-run.
_BUG_HUNT_JS = r'''log('Adversarial bug hunt (hunt_bugs.md): targets → scout → hunters → refute+confirm → record → resolve')
// A workflow agent() child has no Agent tool, so one agent told to "spawn hunters" hunted and
// verified alone (measured: 0 sub-agents in a real P4). The fan-out lives here instead.
const HUNT_LENSES = {"correctness": "Business logic errors, boundary conditions, null/empty handling, off-by-one, type mismatches, incorrect assumptions about input data.", "concurrency": "Race conditions, thread safety, async/await issues, shared mutable state, lock ordering, ordering of side effects, lifecycle of long-lived objects across awaits.", "resilience": "Error handling gaps, missing timeouts, broken fallbacks, resource leaks (files/sockets/connections/child procs), partial-failure handling, error swallowing, NFR compliance for degraded modes.", "general": "Any concrete, reachable bug — wrong return type, broken validation, dead branch, leaked resource, missing rollback, incorrect status code, log/PII leak, input size limit (DoS), wrong default. Skip stylistic nits and hypotheticals."}
const htRc = await agent(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-targets --project ' + REPO + '; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
  { label: 'hunt-targets', phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA },
)
__NOREPLY:htRc:object:hunt-targets__
if (!(htRc && htRc.rc === 0)) return halt('bug-hunt', { error: 'bug-hunt-targets did not exit 0', owner: 'infra', rc: htRc ? htRc.rc : null })
const huntManifestText = await loadFileViaPython('.methodology/bug_hunt_targets.json', '', 'Bug Hunt')
let huntTargets = null
try { huntTargets = JSON.parse(huntManifestText) } catch (e) { huntTargets = null }
if (!huntTargets || !Array.isArray(huntTargets.high_risk) || !Array.isArray(huntTargets.standard)) {
  return halt('bug-hunt', { error: 'bug_hunt_targets.json was not relayed intact', owner: 'infra', detail: String(huntManifestText).slice(0, 200) })
}
const huntCited = (v) => /(:\d+|line\s*\d+|L\d+)/i.test(String(v.evidence) + ' ' + String(v.refutation_attempt))
// A recorded hunt that still describes the code is not re-run (it cost ~250M tokens on a 45-file
// project). Current = every hunted file unchanged or changed only by the report's own fix commits.
const huntCur = await agent(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-current --project ' + REPO + '; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
  { label: 'hunt-current', phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA },
)
__NOREPLY:huntCur:object:hunt-current__
if (!(huntCur && (huntCur.rc === 0 || huntCur.rc === 1))) return halt('bug-hunt', { error: 'bug-hunt-current was not relayed', owner: 'infra', got: huntCur })
if (huntCur.rc === 0) log('  recorded hunt is current — not re-hunted')
if (huntCur.rc === 1) {
const huntPairs = []
for (const m of huntTargets.high_risk) for (const k of ['correctness', 'concurrency', 'resilience']) huntPairs.push({ kind: 'lens', lens: k, name: m.name, path: m.path, note: (m.reasons || []).join('; ') })
for (const m of huntTargets.standard) huntPairs.push({ kind: 'lens', lens: 'general', name: m.name, path: m.path, note: m.survivors ? m.survivors + ' mutation survivor(s) — prioritise their functions' : '' })
for (const t of (huntTargets.threat_model || [])) if (t.path) huntPairs.push({ kind: 'threat', lens: 'threat-model', name: t.threat_id, path: t.path, threat: t })
log('  ' + huntPairs.length + ' hunters (' + huntTargets.high_risk.length + ' high-risk x3, ' + huntTargets.standard.length + ' standard x1, ' + (huntTargets.threat_model || []).filter((t) => t.path).length + ' threats)')
// Each pair is checkpointed as soon as it is judged, so a run that dies keeps what it finished.
const huntListed = await agent(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-pairs --project ' + REPO + ' --json; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; pairs copied verbatim from the JSON line before it.',
  { label: 'hunt-pairs', phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_PAIRS_SCHEMA })
__NOREPLY:huntListed:object:hunt-pairs__
const huntDone = (huntListed && huntListed.rc === 0 && Array.isArray(huntListed.pairs) && huntListed.pairs.length === huntPairs.length
  && huntListed.pairs.every((q, i) => q && q.i === i && q.path === huntPairs[i].path && q.lens === huntPairs[i].lens && typeof q.key === 'string')) ? huntListed.pairs : null
if (!huntDone) return halt('bug-hunt', { error: 'bug-hunt-pairs was not relayed intact', owner: 'infra' })
const huntTodo = huntPairs.map((_, i) => i).filter((i) => huntDone[i].done !== true)
log('  ' + (huntPairs.length - huntTodo.length) + '/' + huntPairs.length + ' pair(s) checkpointed; hunting ' + huntTodo.length)
const huntScout = huntTodo.length === 0 ? 'nothing left to hunt' : await agent(
  'YOU ARE THE CRG SCOUT for an adversarial bug hunt (hunt_bugs.md Phase 1). REPO: ' + REPO + '\n'
  + 'Targets: ' + REPO + '/.methodology/bug_hunt_targets.json (read it). For each target call CRG get_review_context (include_source, max_depth=2); for high_risk also tests_for / callers_of on key functions; then list_flows. Mark mutation-survivor functions and each threat owner module PRIORITY.\n'
  + 'Output markdown, at most 5000 words: per module key functions @line, callers, test coverage, suspicious patterns, PRIORITY marks; top flows. READ ONLY.',
  { label: 'hunt-scout', phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL },
)
__NOREPLY:huntScout:string:hunt-scout__
if (huntTodo.length && (typeof huntScout !== 'string' || huntScout.length < 50)) return halt('bug-hunt', { error: 'CRG scout returned nothing', owner: 'infra' })
// hunt_bugs.md's rubric: raters without it called wrong results returned to callers medium.
const HUNT_RUBRIC = __HUNT_RUBRIC__
const huntPrompt = (p) => (p.kind === 'threat'
  ? 'YOU ARE A THREAT-MODEL HUNTER (hunt_bugs.md). Declared threat ' + p.threat.threat_id + ' (' + p.threat.category + '): ' + p.threat.description + '\nDeclared mitigation: ' + p.threat.mitigation + '\nOwner file: ' + REPO + '/' + p.path + '\n'
    + 'Try to carry out the attack against the code as written. Decide whether the declared mitigation actually blocks it (not merely whether defensive-looking code exists). Report one row: attack_vector, attempted_exploit, mitigation_effective, evidence (file:line), plus the finding fields (severity by the rubric if the mitigation fails, else low).\n'
  : 'YOU ARE A BUG HUNTER, LENS=' + p.lens + ' (hunt_bugs.md Phase 2). LENS FOCUS: ' + HUNT_LENSES[p.lens] + '\nTARGET: ' + REPO + '/' + p.path + (p.note ? '\nNOTE: ' + p.note : '') + '\n'
    + 'Read the target fully; use CRG callers_of/callees_of/tests_for. Report only bugs reachable on the current code path with a concrete failure scenario; no style nits, no hypotheticals, nothing static preflight already blocks. An empty findings list is a valid result.\n')
  + HUNT_RUBRIC + 'Each finding: module, lens, severity (by the rubric), title, description, file (relative to REPO, as in TARGET), line_start, line_end, code_snippet (<=8 verbatim lines), reasoning (cite the proving line + trigger), suggested_fix, confidence. READ ONLY — edit nothing.\n\nSCOUT CONTEXT:\n' + huntScout
const huntHunt = async (p, i, sfx) => await agent(huntPrompt(p), { label: 'hunt-' + i + '-' + p.lens + sfx, phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL, schema: p.kind === 'threat' ? THREAT_HUNT_SCHEMA : HUNT_RESULT_SCHEMA })
const huntVerify = async (f, i, j, role, sfx) => await agent(
  (role === 'refute'
    ? 'Try to REFUTE this bug finding (hunt_bugs.md Phase 3). Default is_real=false unless undeniable. Is the cited code at the cited line? Does surrounding code already guard it? Is the scenario reachable? Cite line numbers.\n'
    : 'Independently CONFIRM this bug finding (hunt_bugs.md Phase 3). Default is_real=false unless provable: trace the data flow to the line, check tests_for (a passing test on this path suggests it is handled), and confirm only with a concrete trigger + expected vs actual, citing line numbers.\n')
  + HUNT_RUBRIC + 'REPO: ' + REPO + '\nFINDING:\n' + JSON.stringify(Object.assign({}, f, { severity: undefined })) + '\nREAD ONLY. Report ALL four fields: is_real, refutation_attempt, evidence (file:line), severity (your own, by the rubric).',
  { label: 'hunt-' + i + '-' + j + '-' + role + (sfx || ''), phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL, schema: VERIFY_SCHEMA })
// A verifier that returned nothing gave no verdict: it is re-dispatched once, and a finding
// still missing either verdict is UNJUDGED — never "refuted" (Round 115 站1: `.filter(Boolean)`
// recorded absence of evidence as a refutation, the one state Gate 3 does not block on).
// Middle of the hunter's and the confirming verifiers' ratings (the higher of two).
const huntSeverity = (own, real) => {
  const rank = ['low', 'medium', 'high', 'critical']
  const votes = [own].concat(real.map((v) => v.severity)).map((x) => rank.indexOf(x)).filter((x) => x >= 0).sort((a, b) => a - b)
  return votes.length ? rank[votes[Math.floor(votes.length / 2)]] : own
}
const huntJudge = async (res, p, i) => {
  if (!res) return null
  const raw = p.kind === 'threat' ? [res] : (res.findings || [])
  const out = []
  for (let j = 0; j < raw.length; j++) {
    const f = Object.assign({}, raw[j], { lens: p.lens, module: raw[j].module || p.name })
    if (p.kind === 'threat' && f.mitigation_effective === true) { out.push({ f: f, confirmed: false, refute: String(f.evidence || '') }); continue }
    const roles = ['refute', 'confirm']
    const vs = await __fanout(() => parallel(roles.map((role) => () => huntVerify(f, i, j, role, ''))))
    for (let k = 0; k < roles.length; k++) if (!vs[k]) vs[k] = await huntVerify(f, i, j, roles[k], '-retry')
    if (!vs[0] || !vs[1]) { out.push({ f: f, unjudged: true }); continue }
    const real = vs.filter((v) => v.is_real)
    const confirmed = real.length === 2 || (real.length === 1 && huntCited(real[0]))
    const refuter = vs.find((v) => !v.is_real)
    if (confirmed) f.severity = huntSeverity(f.severity, real)
    out.push({ f: f, confirmed: confirmed, evidence: real.length ? String(real[0].evidence) : '', refute: refuter ? String(refuter.refutation_attempt || refuter.evidence) : 'no verifier confirmed' })
  }
  return out
}
const huntRowOf = (r) => Object.assign({}, r.f, { confirmed: r.confirmed, verify_evidence: r.evidence || '',
  resolution: r.confirmed ? { status: 'open' } : { status: 'refuted', refute_evidence: r.refute } })
// One Write per <=12 KB chunk: a pair can carry several findings (13 KB measured).
const huntSave = async (i, rows, sfx) => {
  const saved = rows.map(huntRowOf)
  const chunks = []
  for (const f of saved) {
    const last = chunks[chunks.length - 1]
    if (!last || JSON.stringify(last).length + JSON.stringify(f).length > 12000) chunks.push([f])
    else last.push(f)
  }
  if (!chunks.length) chunks.push([])
  const key = huntDone[i].key
  const r = await agent(
    'Write each JSON block between the markers, byte for byte, to the file named on the line above it (Write tool). Then run via Bash: `' + PY + ' ' + REPO + '/harness_cli.py record-bug-hunt --project ' + REPO + ' --pair ' + key + ' --chunks ' + chunks.length + '; echo RC=$?`\n'
    + 'Report via the StructuredOutput tool: rc from the RC= line; findings and confirmed from its PAIR line.\n'
    + chunks.map((c, k) => REPO + '/.sessi-work/bug_hunt/pairs/' + key + '.part-' + (k + 1) + '.json\n<<<JSON\n' + JSON.stringify({ findings: c }) + '\nJSON>>>').join('\n'),
    { label: 'hunt-pair-record-' + i + sfx, phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_RECORD_SCHEMA })
  if (!r) return null
  return !!(r.rc === 0 && r.findings === saved.length && r.confirmed === saved.filter((f) => f.confirmed).length)
}
// An unjudged row is never checkpointed: the pair is hunted again next launch (Round 115 站1).
const huntUnsaved = [], huntSilent = []
const huntKeep = async (rows, i) => {
  if (rows && !rows.some((r) => r.unjudged) && (await huntSave(i, rows, '')) !== true) {
    const again = await huntSave(i, rows, '-retry')
    if (again === null) huntSilent.push(i)
    else if (!again) huntUnsaved.push(i)
  }
  return rows
}
const huntRows = await __fanout(() => pipeline(huntTodo, (i) => huntHunt(huntPairs[i], i, ''), (res, i) => huntJudge(res, huntPairs[i], i), huntKeep))
for (let k = 0; k < huntTodo.length; k++) {
  const i = huntTodo[k]
  if (huntRows[k] === null) huntRows[k] = await huntKeep(await huntJudge(await huntHunt(huntPairs[i], i, '-retry'), huntPairs[i], i), i)
}
// agent() returns null only when the runtime gave up on the call (usage limit, terminal API error):
// a no-reply is a session-limit block like everywhere else in run-all; a wrong reply stays infra.
const huntSilentN = huntRows.filter((r) => r === null).length + huntRows.flat().filter((r) => r && r.unjudged).length + huntSilent.length
const huntHeard = huntSilentN ? null : huntRows
__HUNT_HEARD_GUARD__if (huntUnsaved.length) return halt('bug-hunt', { error: huntUnsaved.length + ' judged pair(s) were not checkpointed as dispatched — ' + huntUnsaved.slice(0, 5).map((i) => huntPairs[i].lens + ':' + huntPairs[i].path).join(', '), owner: 'infra' })
const huntNew = huntRows.flat()
const huntPrior = huntDone.filter((q) => q.done === true)
const huntTotal = huntNew.length + huntPrior.reduce((n, q) => n + q.findings, 0)
const huntConfirmed = huntNew.filter((r) => r.confirmed).length + huntPrior.reduce((n, q) => n + q.confirmed, 0)
log('  hunt: ' + huntTotal + ' finding(s), ' + huntConfirmed + ' confirmed by adversarial verify')
const huntRec = await agent(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py record-bug-hunt --project ' + REPO + ' --assemble-pairs --lenses threat-model,correctness,concurrency,resilience,general; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; findings and confirmed from its RECORDED line (0 and 0 if there is none).',
  { label: 'hunt-record-assemble', phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_RECORD_SCHEMA },
)
__NOREPLY:huntRec:object:hunt-record-assemble__
if (!(huntRec && huntRec.rc === 0 && huntRec.findings === huntTotal && huntRec.confirmed === huntConfirmed)) {
  return halt('bug-hunt', { error: 'record-bug-hunt did not assemble the hunt as dispatched (expected ' + huntTotal + ' findings / ' + huntConfirmed + ' confirmed)', owner: 'infra', got: huntRec })
}
}
// Round 115 站2: when the resolver is done is Gate 3's own rule (`bug-hunt-pending`), not the
// resolver's `pass`; a refutation of a confirmed finding is judged by two fresh verifiers, not
// accepted from the party that wrote the code (a confirmed CRITICAL was once refuted in prose).
const huntPendingNow = async (tag) => await agent(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-pending --project ' + REPO + ' --json; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; test_dir and pending copied verbatim from the JSON line before it.',
  { label: 'hunt-pending-' + tag, phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_PENDING_SCHEMA })
const huntPendingOk = (r) => !!(r && Array.isArray(r.pending) && typeof r.test_dir === 'string' && r.rc === (r.pending.length ? 1 : 0))
const huntAdjudicate = async (p, r, n, k) => await agent(
  'Two independent verifiers CONFIRMED this bug finding; the resolver, who wrote the code, now says it is NOT a defect. Decide whether that refutation holds against the code as written (hunt_bugs.md Phase 3). upheld=true ONLY if it proves the finding is not a defect — a guard the finding missed, an unreachable path — citing file:line. A refutation that concedes a requirement is unmet, calls the behaviour intended because a test asserts it, or defers the fix is NOT upheld: a test asserting a behaviour is not evidence the behaviour is right; only the requirement (SPEC.md / SRS.md) and the code decide.\n'
  + 'REPO: ' + REPO + '\nFINDING AND REFUTATION:\n' + JSON.stringify(p) + '\nREAD ONLY.',
  { label: 'hunt-adj-' + r + '-' + n + '-' + k, phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL, schema: ADJUDICATE_SCHEMA })
// What still blocks is read from the report on disk (bug-hunt-pending), on a fresh hunt and on a
// reused one alike — right after recording it is exactly the confirmed critical/high, all open.
let huntPending = await huntPendingNow('0')
__NOREPLY:huntPending:object:hunt-pending__
if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
if (huntPending.pending.length === 0) {
  log('  no confirmed critical/high finding pending')
} else {
  const huntTestDir = huntPending.test_dir
  let huntAsk = huntPending.pending.map((p) => ({ id: p.id }))
  for (let r = 1; r <= 2 && huntAsk.length; r++) {
    await agent(
      'YOU ARE THE BUG-HUNT RESOLVER (Step 4b, before Gate 3), ROUND ' + r + '. REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + 'Gate 3 adversarial_review BLOCKS on these confirmed critical/high findings in .methodology/bug_hunt_report.json:\n' + JSON.stringify(huntAsk) + '\n'
      + 'For EACH set resolution.status:\n- resolved: write a repro test under ' + huntTestDir + '/ that RED-fails on the bug, apply the minimal source fix, confirm GREEN, and commit BOTH in ONE commit `fix(<module>): <title>`; record fix_commit (that SHA) and repro_test (its path). Gate 3 checks that this commit changes the finding\'s file and the repro.\n'
      + '- refuted: only if the finding is not a defect in the code as written; record refute_evidence citing the guard with exact file:line. Two independent verifiers judge it: one that concedes a requirement is unmet, rests on a test asserting the behaviour, or defers the fix is rejected. A finding listed with a rejected adjudication must be resolved, or refuted with new evidence.\n'
      + 'Edit only those findings\' resolution fields in the report; never change confirmed, severity or the verify evidence.\n\n'
      + 'SCOPE RULES:\n- DO NOT run run-gate (Gate 3) / advance-phase / push-milestone / adjudicate-bug-hunt.\n- DO NOT modify harness/ (HR-17).\n- ONLY the fixes, repro tests and resolution fields for the findings named above.',
      { label: 'hunt-resolve-r' + r, phase: 'Bug Hunt', agentType: 'general-purpose', model: HUNT_MODEL },
    )
    huntPending = await huntPendingNow(r + 'a')
    __NOREPLY:huntPending:object:hunt-pending__
    if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
    const huntToJudge = huntPending.pending.filter((p) => p.needs_adjudication === true)
    for (let n = 0; n < huntToJudge.length; n++) {
      const p = huntToJudge[n]
      const vs = await __fanout(() => parallel(['a', 'b'].map((k) => () => huntAdjudicate(p, r, n, k))))
      const huntAdjHeard = vs[0] && vs[1] ? vs : null
__HUNT_ADJ_GUARD__      const upheld = vs.every((v) => v.upheld === true && huntCited({ evidence: v.evidence, refutation_attempt: '' }))
      const entry = { id: p.id, verdict: upheld ? 'upheld' : 'rejected', evidence: vs.map((v) => String(v.evidence)) }
      const rec = await agent(
        'Write the JSON between the markers to ' + REPO + '/.sessi-work/bug_hunt/adj-' + r + '-' + n + '.json with the Write tool, byte for byte. Then run via Bash: `' + PY + ' ' + REPO + '/harness_cli.py adjudicate-bug-hunt --project ' + REPO + ' --from ' + REPO + '/.sessi-work/bug_hunt/adj-' + r + '-' + n + '.json; echo RC=$?`\n'
        + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.\n<<<JSON\n' + JSON.stringify(entry) + '\nJSON>>>',
        { label: 'hunt-adj-record-' + r + '-' + n, phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA })
      __NOREPLY:rec:object:hunt-adj-record__
      if (!(rec && rec.rc === 0)) return halt('bug-hunt', { error: 'adjudicate-bug-hunt did not record the verdict on ' + p.id, owner: 'infra', rc: rec ? rec.rc : null })
    }
    if (huntToJudge.length) {
      huntPending = await huntPendingNow(r + 'b')
      __NOREPLY:huntPending:object:hunt-pending__
      if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
    }
    huntAsk = huntPending.pending
  }
  if (huntAsk.length) {
    return halt('bug-hunt', { error: huntAsk.length + ' confirmed critical/high bug-hunt finding(s) still block Gate 3 after two resolver rounds: ' + huntAsk.map((p) => p.id + ' (' + p.status + ')').join(', '), owner: 'project' })
  }
}
// After the resolver, so it states each finding's final status.
await agent(
  'Write a concise markdown bug report in Traditional Chinese at ' + REPO + '/03-development/.audit/bug-report-hunt.md from ' + REPO + '/.methodology/bug_hunt_report.json (read it): summary table (module x severity), confirmed bugs by severity (location, problem, evidence, fix, and the resolution status recorded in the report), refuted findings (one line each), fix priority, method. Cite file:line; at most 2000 words. Edit nothing else.',
  { label: 'hunt-report-md', phase: 'Bug Hunt', agentType: 'general-purpose' },
)
'''


# The hunt feeds one consumer, Gate 3's adversarial_review. Once Gate 3 is finalized (the predicate
# its own pre-flight skips on), a re-hunt can only change code the gate will not re-score. Measured on
# taskq-retry: Gate 3 had passed when a usage limit stopped Advance, and the next launch re-entered
# the hunt because a Gate 3 round's own commit had touched a hunted file.
_BUG_HUNT_GUARD = (
    "const huntGateDone = await agent(\n"
    "  'Run EXACTLY this via the Bash tool:\\n`' + " + B.gate_finalized_cmd(3) + " + '; echo RC=$?`\\n'\n"
    "  + 'Report via the StructuredOutput tool: pass = true ONLY if the line starts with `{\"qc\": true`; reason = that line.',\n"
    "  { label: 'hunt-gate-done', phase: 'Bug Hunt', agentType: 'general-purpose', schema: VERDICT_SCHEMA })\n"
    "if (huntGateDone && huntGateDone.pass === true) log('Bug hunt skipped: Gate 3 is finalized (last_gate >= 3), the only gate it feeds')\n"
    "else {\n"
)


_NO_REPLY = "bug-hunt agent(s) gave no reply after a retry (session/rate limit or terminal API error). Judged pairs are checkpointed; relaunch after the quota resets."


# Every other relay in the hunt: agent() gives null only when the runtime gave up (Round 118
# review F6), so a null relay is the same session-limit block, never an infra halt.
_NO_RELAY = "{label} gave no reply (session/rate limit or API error); relaunch after the quota resets."
_NOREPLY_RE = re.compile(r"^( *)__NOREPLY:(\w+):(object|string):([\w-]+)__\n", re.M)


def _render_no_reply_guards(js: str) -> str:
    return _NOREPLY_RE.sub(lambda m: S.render_session_block_guard(
        m.group(2), "bug-hunt", 4, payload=m.group(3), indent=m.group(1),
        message=_NO_RELAY.format(label=m.group(4))), js)


def _hunt_rubric_js() -> str:
    """hunt_bugs.md's `### Severity rubric` list as a JS string literal — one source."""
    text = (Path(__file__).resolve().parents[2] / "harness/ssi/prompts/hunt_bugs.md").read_text(encoding="utf-8")
    rubric = text.split("### Severity rubric", 1)[1].split("\n## ", 1)[0].strip()
    if not rubric.startswith("- **critical**"):
        raise ValueError("hunt_bugs.md: the severity rubric is not where the hunt reads it")
    return json.dumps("SEVERITY RUBRIC (decide by it, not by feel):\n" + rubric + "\n", ensure_ascii=False)


def _render_bug_hunt() -> str:
    body = _BUG_HUNT_JS.replace("__HUNT_RUBRIC__", _hunt_rubric_js()).replace("__HUNT_HEARD_GUARD__", S.render_session_block_guard(
        "huntHeard", "bug-hunt", 4, payload="object", message="' + huntSilentN + ' " + _NO_REPLY,
    )).replace("__HUNT_ADJ_GUARD__", S.render_session_block_guard(
        "huntAdjHeard", "bug-hunt", 4, payload="object", indent="      ", message="an adjudicator for ' + p.id + ' gave no reply (session/rate limit or terminal API error); relaunch after the quota resets.",
    ))
    return B.render_phase_header("Bug Hunt") + _render_no_reply_guards(_BUG_HUNT_GUARD + body) + "}\n"


# The D4 spec-coverage floor for this phase. It is NOT a gate dimension —
# spec-coverage-check owns it — so it has no entry in the gate config the rest
# of this block reads from. Round 69 站1 moved the literal to
# spec_shared.D4_THRESHOLDS: render_advance_loop's exit-gate re-verify needs
# the same number, and this alias keeps the prose, the `--threshold` argument
# and the pass line reading from one place.
_D4_THRESHOLD_P4 = S.D4_THRESHOLDS[4]

_GATE3_STEPS = [
    "1. G3a: `' + PY + ' ' + REPO + '/harness_cli.py run-gate --gate 3 --phase 4 --project ' + REPO + '` (CRG recon runs inside automatically). Read the printed evaluation prompt.",
    (
        "2. G3b: Evaluate ALL Gate 3 dimensions inline per ' + REPO + '/harness/harness/ssi/prompts/evaluate_dimension.md. Write ' + REPO + '/.sessi-work/gate3_result.json.\\n"
        f"{S.render_dimension_table(3)}"
        "   For any failing dim: fix ROOT CAUSE in code (ruff/pyright/tests/bandit/readability_v2/ast-error-handling/pytest-benchmark), re-run the tool, update score. (readability tool is `python3 -m harness.toolchains.readability_v2` — NOT `radon mi` — per phase3/4/6_plan.md v2.12.0.) A low architecture score has no waiver route (Round 38): fix the structure, or — only for a genuine CRG false positive — calibrate `crg_excludes` / `crg_cohesion_healthy` in .methodology/harness_config.json, which is committed and therefore applies to CI too.\\n"
        "   mutation_testing re-run MUST be BACKGROUNDED (mutmut can take up to 3600s; a synchronous call is silently truncated at ~10min, which is exactly how a fabricated score happens):\\n"
        "   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py mutation-test-score --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/mutation_g3_r' + round + '.log 2>&1 & echo $!` — note the PID.\\n"
        f"   b. Poll every {S.POLL_INTERVAL_S}s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap {S.mutation_poll_cap()} polls / ~60min). Past cap → `kill <PID>`, record TIMEOUT for mutation_testing — never hand-write a score.\\n"
        "   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/mutation_g3_r' + round + '.log`; this already wrote ' + REPO + '/.methodology/mutation_score.json — read it back, never author it."
    ),
    (
        "3. G3c — run BACKGROUNDED (same class of risk as GATE2\\'s G2c — a single opaque Bash call with no visible output until it returns is exactly the shape the 180s stall watchdog kills):\\n"
        "   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py finalize-gate --gate 3 --phase 4 --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate3_finalize_r' + round + '.log 2>&1 & echo $!` — note the printed PID.\\n"
        "   b. Poll: every 15s run `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Repeat until DONE (cap 40 polls / ~10min). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report \"GATE3: TIMEOUT\".\\n"
        "   c. Once DONE: `cat ' + WRITE_SCOPE_TMP + '/gate3_finalize_r' + round + '.log` for the full output — identical to what a synchronous run would have printed.\\n"
    ),
    (
        "4. D4 — run BACKGROUNDED (this check can exceed the Bash tool\\'s ~10-min synchronous default; a truncated call must not be read as passing/excluded):\\n"
        f"   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold {_D4_THRESHOLD_P4} > ' + WRITE_SCOPE_TMP + '/d4_g3_r' + round + '.log 2>&1 & echo $!` — note the PID.\\n"
        f"   b. Poll every {S.POLL_INTERVAL_S}s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap {S.d4_poll_cap()} polls / ~20min). Past cap → `kill <PID>`, report D4 as TIMEOUT — never invent a test\\'s delivered/excluded status.\\n"
        "   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/d4_g3_r' + round + '.log`. FAIL → add missing tests, re-run this backgrounded step."
    ),
    "5. CRG-ARCH: `' + PY + ' ' + REPO + '/harness_cli.py crg-arch-check --project ' + REPO + '`. CI enforces this as an absolute floor on every push, independent of the Gate 3 composite score. FAIL → the crg-arch-check output lists the low-cohesion communities / oversized functions; fix the underlying architecture issue, re-run.",
]

_GATE3_SCOPE_RULES = (
    "- DO NOT run advance-phase.\\n"
    "- DO NOT edit gate3_result.json, mutation_score.json, or any evidence file to "
    "fake/reconstruct a score — fix the code, or record TIMEOUT if a backgrounded "
    "call genuinely times out.\\n"
    "- DO NOT cite a framework exclusion/deferral rule you cannot point to in "
    "harness source — an uncited shortfall is real.\\n"
    "- DO NOT modify harness/ (HR-17).\\n"
    "- ONLY run-gate/eval/finalize/spec-coverage/crg-arch-check + code fixes."
)

def generate_phase4() -> str:
    parts = [
        _HEADER_4,
        "",
        _render_meta(
            name="phase4-testing",
            description=(
                "Phase 4 Testing — TEST_PLAN + per-FR GATE1-DELTA + adversarial "
                f"bug hunt + Gate 3 ({S.gate_dim_count(3)} dims) exit (phase4_plan.md v2.12.0)"
            ),
            phases=_META_PHASES_4,
        ),
        "",
        B.RESOLVE_REPO_BLOCK + B.REPO_LOG_LINE + B.BUDGET_GUARD_BLOCK,
        B.HUNT_MODEL_BLOCK,
        "",
        B.WRITE_SCOPE_BLOCK,
        "",
        B.render_schemas(["VERDICT_SCHEMA", "RC_SCHEMA", "FR_STEP_SCHEMA", "ENV_CHECK_SCHEMA", "CTX_SCHEMA", "DELTA_FAST_SCHEMA", "GATE_VERIFY_SCHEMA", "PHASE_SCHEMA", "HUNT_RESULT_SCHEMA", "THREAT_HUNT_SCHEMA", "VERIFY_SCHEMA", "HUNT_RECORD_SCHEMA", "HUNT_PENDING_SCHEMA", "HUNT_PAIRS_SCHEMA", "ADJUDICATE_SCHEMA"]),
        B.render_change_review(),  # Round 114 站6
        B.render_load_file_via_python(),
        B.render_entry_preflight(
            phase=4, gate_num=2, gate_owner_phase=3, prev_phase=3,
            extra_note=(
                "- DO NOT generate TEST_PLAN / run TDD / run-gate / bug hunt.\\n"
                "- DO NOT run advance-phase/push-milestone.\\n"
            ),
        ),
        _render_test_plan(),
        B.render_env_check(phase=4),
        B.render_load_frs(phase=4, include_fr_titles=True),
        B.render_per_fr_delta(
            phase=4,
            forbidden_note="- DO NOT run run-gate / bug-hunt / advance-phase / push-milestone.\\n",
            verifier_role="TEST VERIFIER",
            use_fr_titles=True,
            # Round 12 站1: restored verbatim from the pre-migration file
            # (840d637^ lines 303-304) — the station-3a migration dropped
            # these declarations while keeping the mid_milestone_step that
            # reads them; first sim-testbed run caught the ReferenceError.
            pre_loop_state=(
                "let p4MidPushed = false\n"
                "const p4MidThreshold = Math.ceil(frIds.length / 2)  // PUSH ⑤ trigger: ≥50% FRs Gate 1 PASS\n"
            ),
            mid_milestone_step=(
                "\n"
                "  // PUSH ⑤ p4-mid — fire once when ≥50% FRs have Gate 1 PASS (but not yet all done).\n"
                "  if (!p4MidPushed && gate1Pass.length >= p4MidThreshold && gate1Pass.length < frIds.length) {\n"
                "    p4MidPushed = true\n"
                "    log('  ≥50% FRs Gate 1 PASS (' + gate1Pass.length + '/' + frIds.length + ') — pushing p4-mid milestone')\n"
                "    await agent(\n"
                "      'YOU ARE THE P4 MID-MILESTONE PUSHER (≥50% FRs Gate 1 PASS).\\n'\n"
                "      + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
                "      + '0. GUARD: `git -C ' + REPO + ' log --oneline --grep=\"P4-mid)\" -1`. If exists, report \"MILESTONE: PASS (already pushed)\" and stop.\\n'\n"
                "      + '1. Command: `' + PY + ' ' + REPO + '/harness_cli.py push-milestone --type p4-mid --project ' + REPO\n"
                "      + ' --fr-done ' + gate1Pass.length + ' --fr-total ' + frIds.length + ' --fr-ids ' + gate1Pass.join(',') + '`\\n'\n"
                "      + 'Writes HANDOVER.md + commits + pushes. If a hook blocks, its output names what is wrong: fix that (NOT --no-verify), retry.\\n\\n'\n"
                "      + 'Report: \"MILESTONE: PASS|FAIL — <details>\".\\n\\n'\n"
                "      + 'SCOPE RULES:\\n- DO NOT run run-gate / bug-hunt / advance-phase.\\n- ONLY push-milestone p4-mid.',\n"
                "      { label: 'milestone-p4-mid', phase: 'Per-FR Delta', agentType: 'general-purpose' },\n"
                "    )\n"
                "  }\n"
            ),
        ),
        _render_declared_tests(),
        _render_coverage(),
        _render_bug_hunt(),
        B.render_artifacts_commit(
            paths=["04-testing", ".methodology/bug_hunt_report.json", ".methodology/bug_hunt_targets.json", ".methodology/decision_logs"],
            commit_msg="chore(p4): test-plan + coverage + bug-hunt artifacts",
            phase=4,
        ),
        B.render_gate_loop(
            gate_num=3, phase=4,
            log_msg=f"Gate 3 exit ({S.render_gate_dims_summary(3)})",
            prompt_steps=_GATE3_STEPS,
            pass_line_desc=S.render_gate_pass_line(3, d4_threshold=_D4_THRESHOLD_P4),
            scope_rules=_GATE3_SCOPE_RULES,
            d4_threshold=_D4_THRESHOLD_P4,
            on_fail_error_msg="Gate 3 did not PASS in 3 rounds (HR-08); deferred_fixes.md written to .methodology/ (advance-phase exit 17 until resolved)",
            include_manifest_integrity=False,
            deferred_fixes_step=B.render_deferred_fixes_step(
                gate_num=3, phase=4, d4_threshold=_D4_THRESHOLD_P4,
            ),
        ),
        B.render_preview_next_phase(4),
        B.render_advance_loop(
            phase=4, next_phase=5,
            precheck_steps=[
                "PUSH ⑥ p4-pre-gate3 (skip if `jq -r --arg t p4-pre-gate3 \\'.last_milestone_head[$t] // empty\\' ' + REPO + '/.methodology/state.json` prints a sha): `' + PY + ' ' + REPO + '/harness_cli.py push-milestone --type p4-pre-gate3 --project ' + REPO + ' --fr-ids ' + gate1Pass.join(',') + '`.",
            ],
            scope_extra="- DO NOT re-do P4 testing.\\n",
            only_extra="push-milestone p4-pre-gate3 + ",
            log_msg="p4-pre-gate3 milestone + advance-phase --completed 4 (TDD-PRECHECK enforced)",
            on_pass_extra=(
                "    // [Phase close cleanup] advance-phase only commits its own target paths\n"
                "    // (state.json, HANDOVER.md, CLAUDE.md, phase plan). Post-advance edits\n"
                "    // (pragma annotations, style fixes, test additions, deleted scaffolding)\n"
                "    // remain uncommitted, leaving a dirty tree for the next phase. Commit\n"
                "    // everything advance-phase didn't include. This agent is SCOPED to git\n"
                "    // housekeeping only — no code, no phase transitions.\n"
                "    await agent(\n"
                "      'Run ONE bash command and report its stdout/stderr:\\n'\n"
                "      + '`git -C ' + REPO + ' add -A && git -C ' + REPO + ' commit -m \"chore: phase 4 clean-up\" || true`\\n\\n'\n"
                "      + 'Report: the verbatim stdout/stderr of that command.\\n\\n'\n"
                "      + 'SCOPE RULES:\\n- DO NOT run any code, tests, or phase transitions.\\n- ONLY the git commit above.',\n"
                "      { label: 'cleanup-r' + round, phase: 'Advance', agentType: 'general-purpose' },\n"
                "    )\n"
            ),
        ),
        B.render_sync_verified(4),
        (
            "\nlog('Phase 4 workflow complete. Open .methodology/phase5_plan.md to continue.')\n"
            "return {\n"
            + S.render_phase_complete_marker()
            +
            "  phase: 4,\n"
            "  fr_count: frIds.length,\n"
            "  gate1_pass: gate1Pass,\n"
            "  gate3_status: gate3Pass ? 'PASS' : 'unknown',\n"
            "  advance_status: 'PASS',\n"
            "  artifacts: ['04-testing/TEST_PLAN.md', '04-testing/TEST_RESULTS.md', '04-testing/COVERAGE_REPORT.md', '.methodology/bug_hunt_report.json', '.methodology/gate3_result.json', 'HANDOVER.md'],\n"
            "  notes: 'Phase 4 complete per phase4_plan.md v2.12.0. All FRs Gate 1 PASS + bug hunt done + Gate 3 PASS. Phase 5 (Verification) ready.',\n"
            "}\n"
        ),
    ]
    return "\n".join(p for p in parts if p is not None)
