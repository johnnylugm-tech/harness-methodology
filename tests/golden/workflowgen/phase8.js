// Phase 8 — Configuration Management (faithful to .methodology/phase8_plan.md v2.12.0)
//
// GENERATED FILE — do not hand-edit. Source of truth:
// scripts/workflowgen/phase_specs.py::generate_phase8() (+ js_blocks.py for
// the blocks shared across phase workflow files). Regenerate with:
//   python3 scripts/workflowgen/generate_workflows.py --write --phase 8
//
// Structure: FR-loop型 → push-milestone p8 → advance-phase --completed 8 → Sync → Phase 9 (Maintenance).
// Per-FR GATE1-DELTA re-eval, then REVIEW+APPEND the config baseline (the
// framework deterministically generated CONFIG_RECORDS.md + RELEASE_CHECKLIST.md
// via `scripts/phase8_doc_gen.py` during P7→P8 advance-phase (cli/phase_cmds.py
// advance-phase hook, harness commits 4738542 + 3f1fd73), create .methodology-archive/
// (cp -r .methodology/ — NOT .sessi-work/, per harness commit 3f1fd73), p8
// milestone push, advance-phase into Phase 9.
//
// Playbook lessons: NO import/fs/process, Bash CLI, SCOPE RULES,
// PY = .venv/bin/python, scriptPath launch.
// v4 (2026-07-02): gate verdicts use FLAT schema (playbook §5.2 rev) — regex
// over LLM prose was the root cause of the #126/#134/#135/#136/ENV_CHECK_RC
// bug class. Heavy orchestrators keep prose narrative; verdicts come from
// schema proxy agents reading harness artifacts (manifest qc, git log, rc).


export const meta = {
  name: 'phase8-config',
  description: 'Phase 8 Config — per-FR GATE1-DELTA + CONFIG_RECORDS/RELEASE_CHECKLIST + archive + p8 push (phase8_plan.md v2.12.0)',
  phases: [
    { title: 'Entry & Preflight' },
    { title: 'Env Check' },
    { title: 'Load FRs' },
    { title: 'Per-FR Delta' },
    { title: 'Gate 4 Re-check' },
    { title: 'Config Docs' },
    { title: 'Artifacts Commit' },
    { title: 'Archive' },
    { title: 'Preview Next-Phase' },
    { title: 'Milestone' },
    { title: 'Advance' },
    { title: 'Sync' },
  ],
}

// Round 127: label of the last agent that answered nothing; '' once one answers.
let __unanswered = ''
function __quotaHalt(step, detail) {
  const message = 'Agent ' + __unanswered + ' returned nothing (session/rate limit, or a terminal API error) — resume after quota reset'
  log('  ' + message)
  return { halt_step: step, session_limit_blocked: true, step, error: message, message, detail }
}

// ── Round 28: top-level crash boundary ─────────────────────────────────
// The runtime does not catch anything; an uncaught throw ends the run with
// no result at all. Everything below runs inside this try so a failed
// dispatch becomes a structured return the operator can act on. Body is
// spliced verbatim (not re-indented) to keep it byte-identical to the
// generator output run-all inlines.
try {

// ---- Round 50 站3: a halt carries the step it happened at ----
// Round 48 站2 gave run-all six recordBlock sites on the phase loop's
// boundary. Measured across the shipped workflows: the eight phase files
// return `{ error: ... }` from 55 distinct top-level sites, and all 55 arrive
// at one of those six under the single step name `phase-error`. A full
// P1-P8 run produced one workflow_blocks.jsonl row, and that row names the
// phase and nothing about which of its halts fired.
//
// The event was never lost; its coordinate was. This helper is where the
// coordinate is attached, at the site that knows it — the same rule Round 24
// applied to block_reason and Round 48 站1 wrote down for fault ownership:
// the answer is written where it is known, not reconstructed later from
// prose.
//
// It costs NOTHING at runtime: no dispatch, no await. The recording still
// happens once, at the driver's boundary, which now reads halt_step instead
// of hardcoding a name. The shape passed through is each site's own — error,
// reason, detail, raw, peerVerdict — so every existing caller of these
// workflows sees what it saw before, plus one field.
//
// No phase argument: several halt sites live in blocks shared across phases
// (js_blocks.LOAD_FRS_BLOCK, the post-advance push), where the phase is not
// something the site knows. The driver's loop already has it.
function halt(step, shape) {
  if (__unanswered) return __quotaHalt(step, shape)
  return Object.assign({ halt_step: step }, shape)
}

// ── Round 26: workflow-substrate dispatch observability ────────────────────
// Buffered because this sandbox has no filesystem, no shell and no clock; the
// records ride along on the next top-level dispatch's prompt, so no agent reports
// its own outcome and no extra dispatch is spent. See docs/OBSERVABILITY.md.
const __dispatchLog = []

// Round 79 站2: cache-buster key. The runtime caches agent() on (prompt, opts),
// so a relaunch after an SAB repair can replay a stale RC=25. `args` is the only
// value here that does not travel through agent(), so the key comes from it —
// operator-supplied, evaluated at script start (a parameter cannot be in TDZ),
// no dispatch. Blank/absent => '' => prompts byte-identical to no mechanism.
// See render_dispatch_wrapper's docstring for why a fingerprint cannot work.
if (typeof args === 'string') { try { args = JSON.parse(args) } catch {} }
const __RUN_TAG = (args && typeof args === 'object'
  && typeof args.run_tag === 'string' && args.run_tag.trim())
  ? '[run ' + args.run_tag.trim().slice(0, 32) + '] ' : ''

// agent() is cached on (prompt, opts): no flush inside a fan-out, where the buffer
// depends on finish order (a measured resume re-ran 106 of 185). docs/OBSERVABILITY.md
let __fanoutDepth = 0
async function __fanout(run) { __fanoutDepth++; try { return await run() } finally { __fanoutDepth-- } }

function __dispatchFlushPreamble() {
  if (__dispatchLog.length === 0 || __fanoutDepth > 0) return ''
  const k = (r) => JSON.stringify(r)
  __dispatchLog.sort((a, b) => (k(a) < k(b) ? -1 : k(a) > k(b) ? 1 : 0))
  const batch = JSON.stringify(__dispatchLog.splice(0, 40))
  return '[BOOKKEEPING — not part of your task]\n'
    + 'Run this once via Bash, then continue with the task below:\n'
    + '  ' + PY + ' ' + REPO + '/harness_cli.py log-dispatch --project ' + REPO
    + ' --batch ' + JSON.stringify(batch) + '\n'
    + 'It records earlier dispatches in this run. If it fails, say so in one line and carry on.\n\n'
}

async function dispatch(prompt, opts) {
  const label = (opts && opts.label) || 'agent'
  const phaseLabel = (opts && opts.phase) || ''
  let res
  try {
    // __RUN_TAG is at line 1, before the preamble and outside it.
    res = await agent(__RUN_TAG + __dispatchFlushPreamble() + prompt, opts)
  } catch (err) {
    __unanswered = ''
    __dispatchLog.push({ role: label, phase_label: phaseLabel, status: 'ERROR',
                         substrate: 'workflow', error_output: String(err).slice(0, 300) })
    throw err
  }
  const text = typeof res === 'string' ? res : String(res ?? '')
  // These only record or publish what is already decided; their silence causes no halt.
  if (!/^(record-block$|deferred-fixes-g|milestone-p[34]-mid$|sync-handover-note$)/.test(label)) __unanswered = text.length === 0 ? label : ''
  __dispatchLog.push({ role: label, phase_label: phaseLabel,
                       status: text.length === 0 ? 'EMPTY' : 'complete',
                       substrate: 'workflow', reply_chars: text.length })
  return res
}


// ---- args / REPO / PY ----
// REPO precedence: args.repo override wins, then DEFAULT_REPO canonical path.
// process.env.HARNESS_REPO cannot be read here — playbook §4 forbids process.*
// in workflow JS. Caller scripts (run-e2e.mjs / harness-e2e.js /
// phase1-workflow.mjs) read HARNESS_REPO and inject it via args.repo.
async function resolveRepo() {
  if (typeof args === 'string') { try { args = JSON.parse(args) } catch {} }
  let argRepo = ''
  if (args && typeof args === 'object' && typeof args.repo === 'string' && args.repo.length > 0) argRepo = args.repo
  if (argRepo) {
    if (!argRepo.startsWith('/')) {
      throw new Error('[workflow] args.repo must be an absolute path; got "' + argRepo + '"')
    }
    log('  REPO: from args.repo override = ' + argRepo)
    return argRepo
  }
  const r = await dispatch(
    'You are the REPO RESOLVER. Find the project root by walking up from CWD until a directory contains `harness_cli.py` or `harness/harness_cli.py` and is NOT a submodule working tree.\n'
    + 'A submodule tree has a `.git` FILE whose first line starts with `gitdir:`. This ensures walk-up does not stop at harness/.\n'
    + 'Run EXACTLY this command via Bash (single line, copy-paste verbatim):\n'
    + 'cd "$(pwd)"; while [ "$(pwd)" != "/" ] && ! { { [ -f harness_cli.py ] || [ -f harness/harness_cli.py ]; } && ! { [ -f .git ] && head -1 .git 2>/dev/null | grep -q "^gitdir: "; }; }; do cd ..; done; '
    + 'if { [ -f harness_cli.py ] || [ -f harness/harness_cli.py ]; } && ! { [ -f .git ] && head -1 .git 2>/dev/null | grep -q "^gitdir: "; }; then echo "REPO=$(pwd)"; else echo "REPO_NOT_FOUND cwd=$(pwd)"; fi\n'
    + 'Report the literal stdout as your final message (no commentary, no transformation).',
    { label: 'resolve-repo', agentType: 'general-purpose' }
  )
  const text = String(r ?? '').trim()
  const match = text.match(/REPO=(\/[A-Za-z0-9_.\/-]+)/)
  if (match && match[1].startsWith('/')) {
    log('  REPO: auto-detected via walk-up = ' + match[1])
    return match[1]
  }
  throw new Error('[workflow] REPO not auto-detected (resolver returned: "' + text.slice(0, 200) + '"). Pass args.repo = absolute path or run from inside the project repo.')
}
let REPO = await resolveRepo()
const PY = REPO + '/.venv/bin/python'
log('REPO = ' + REPO + ' | PY = ' + PY)
// v15: budget guard (Bug #3 — port from phase2-architecture)
if (typeof budget !== 'undefined' && budget.remaining && budget.remaining() < 200000) {
  log('WARNING: budget low (' + Math.round((budget.remaining() || 0) / 1000) + 'k remaining) — workflow may not complete')
}


// ---- J: WRITE SCOPE convention for LLM agent debug artifacts ----
// All agent-generated debug scripts, coverage reports, and exploration
// artifacts MUST go under ${REPO}/.sessi-work/tmp/<random_id>/. This
// directory is gitignored and survives advance-phase's .sessi-work cleanup
// (core/evidence_retention.ADVANCE_KEPT_SUBDIRS). Direct writes
// to 03-development/, scripts/, .claude/, harness/, .methodology/, or
// .github/ require explicit user approval per agent scope rules.
//
// Why this matters: debug_* scripts (fr04_cov.py, show_cov.py, etc.)
// otherwise pollute the source tree and require manual cleanup before
// commit. Sandboxing them keeps the working tree clean by default.
//
// Self-audit (add to agent prompt end): "List every Write/Edit file
// path used in this task; confirm all paths start with .sessi-work/tmp/."
const WRITE_SCOPE_TMP = REPO + '/.sessi-work/tmp'
// Every framework log and relay file goes here too: /tmp is shared by every project on the host.
const TMP_MK = 'mkdir -p ' + WRITE_SCOPE_TMP + ' && '
log('WRITE SCOPE: debug artifacts → ' + WRITE_SCOPE_TMP)


// ---- Gate verdict schemas (flat, top-level consts — playbook §5.2/§5.3) ----
// Verdict authority rule: heavy orchestrator agents keep prose narrative;
// their PASS/FAIL is NEVER parsed from that prose. A separate bash-proxy
// agent reads the harness's own artifact (manifest quality_complete,
// state.json/git log, CLI exit code) and reports through the schema.
const VERDICT_SCHEMA = {
  type: 'object',
  properties: {
    pass: { type: 'boolean', description: 'true only if the command output proves PASS' },
    reason: { type: 'string', description: 'verbatim command output tail (or failure reason)' },
  },
  required: ['pass', 'reason'],
}
const RC_SCHEMA = {
  type: 'object',
  properties: { rc: { type: 'integer', description: 'exact numeric exit code of the command' } },
  required: ['rc'],
}
// Round 70 站3: a per-FR GATE1 / GATE1-DELTA report. Routing reads `rc`, never
// the prose; `final_line` is for the operator's log and nothing branches on it.
const FR_STEP_SCHEMA = {
  type: 'object',
  properties: {
    rc: { type: 'integer', description: 'exact exit code of run-fr-step, read off the last RC= line (-1 if it never finished)' },
    final_line: { type: 'string', description: 'one-line human summary of the outcome' },
  },
  required: ['rc'],
}
const ENV_CHECK_SCHEMA = {
  type: 'object',
  properties: {
    rc: { type: 'integer', description: 'exact numeric exit code parsed from the final RC= line in the envcheck log' },
    ready: { type: 'boolean', description: 'env_check_result.json ready flag cross-check (Bug #127 anti-fabrication)' },
  },
  required: ['rc', 'ready'],
}
const CTX_SCHEMA = {
  type: 'object',
  properties: {
    fr_ids: { type: 'array', items: { type: 'string' } },
    fr_count: { type: 'integer' },
  },
  required: ['fr_ids', 'fr_count'],
}
const DELTA_FAST_SCHEMA = {
  type: 'object',
  properties: {
    pass_fr_ids: { type: 'array', items: { type: 'string' }, description: 'FRs whose manifest gate1 quality_complete printed True after GATE1-DELTA' },
    fail_fr_ids: { type: 'array', items: { type: 'string' }, description: 'FRs that did not print True (False/None/timeout/error)' },
  },
  required: ['pass_fr_ids', 'fail_fr_ids'],
}
const PHASE_SCHEMA = {
  type: 'object',
  properties: { current_phase: { type: 'integer', description: 'current_phase value read from state.json' } },
  required: ['current_phase'],
}
const GATE_VERIFY_SCHEMA = {
  type: 'object',
  properties: {
    verify_rc: { type: 'integer', description: 'exit code of `verify-gate` — 0 means all three of the gate\'s checks passed AND the PASS verdict was recorded with the digest of the tree it was measured on' },
    detail: { type: 'string' },
  },
  required: ['verify_rc'],
}
const DA_CHALLENGE_SCHEMA = {
  type: 'object',
  properties: {
    dim: { type: 'string', description: 'the Tier 3 dimension you were asked to challenge, verbatim' },
    challenge: { type: 'string', minLength: 120, description: 'your critique, citing file:line you actually read' },
  },
  required: ['dim', 'challenge'],
}

// ---- reviewChangedDeliverables (Round 114 站6) ----
const CHANGED_DOCS_SCHEMA = { type: 'object', properties: { stale: { type: 'array', items: { type: 'string' } } }, required: ['stale'] }
const CHANGE_REVIEW_SCHEMA = { type: 'object', properties: { review_status: { type: 'string', enum: ['APPROVE', 'REJECT'] }, reason: { type: 'string' }, citations: { type: 'array', items: { type: 'string' } }, gaps: { type: 'array', items: { type: 'object' } } }, required: ['review_status', 'reason', 'citations'] }
const __changeReviewCalls = {}
async function reviewChangedDeliverables(phaseNum, box) {
  const n = phaseNum + '-' + (__changeReviewCalls[phaseNum] = (__changeReviewCalls[phaseNum] || 0) + 1)
  const phaseName = box.phase
  const res = await dispatch('Run EXACTLY this command via the Bash tool:\n' + PY + ' ' + REPO + '/harness_cli.py stale-approvals --before ' + phaseNum + ' --project ' + REPO
    + '\nThen report via the StructuredOutput tool: stale = the JSON array printed after `STALE:`.',
    { label: 'changed-docs-' + n, phase: phaseName, agentType: 'general-purpose', schema: CHANGED_DOCS_SCHEMA })
  if (!res || !Array.isArray(res.stale)) return halt('change-review', { error: 'stale-approvals --before reported no list', owner: 'infra' })
  for (const id of res.stale) {
    log('  change review (approved in an earlier phase, edited since): ' + id)
    const rv = await dispatch('YOU ARE AGENT B, CHANGE REVIEWER. ' + id + ' was approved in an earlier phase and has changed since.\nREPO: ' + REPO + '\n'
      + '1. Run `' + PY + ' ' + REPO + '/harness_cli.py review-change-context --project ' + REPO + ' --id "' + id + '"`; read the context file it names (the diff since the reviewed bytes, ADR amendment headings) and the whole current file.\n'
      + '2. Judge the CHANGE: consistent with SPEC.md and the other approved deliverables? Does it drop or weaken a requirement, constraint, threat or high-risk module without a recorded reason?\n'
      + '3. Report via the StructuredOutput tool: review_status APPROVE or REJECT; reason (>= 40 chars); citations (path:line you read in the current file); gaps (what is wrong, for REJECT). Do NOT edit any file.',
      { label: 'change-review-' + n + '-' + id, phase: phaseName, agentType: 'general-purpose', schema: CHANGE_REVIEW_SCHEMA })
    if (!rv || rv.review_status !== 'APPROVE') return halt('change-review', { error: id + ' changed after its review and the change review did not approve it', gaps: rv ? rv.gaps : null, owner: 'project' })
    const payload = JSON.stringify({ review_status: 'APPROVE', reason: rv.reason, citations: rv.citations, gaps: rv.gaps || [] }).replace(/'/g, "'\\''")
    const w = await dispatch('Run EXACTLY this command via the Bash tool:\n' + PY + ' ' + REPO + '/harness_cli.py write-approval --project ' + REPO + ' --fr-id "' + id + '" --bind-context --json \'' + payload + '\'; echo RC=$?\n'
      + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
      { label: 'change-bind-' + n + '-' + id, phase: phaseName, agentType: 'general-purpose', schema: RC_SCHEMA })
    if (!(w && w.rc === 0)) return halt('change-review', { error: 'write-approval --bind-context did not record the change review of ' + id, rc: w ? w.rc : null })
  }
  return res.stale.length
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Entry & Preflight
// ══════════════════════════════════════════════════════════════════════════

phase('Entry & Preflight')
log('ENTRY-CHECK Gate4 + run-phase 8 (reliability/config/attestation fixes) + handoff + CI')
const preflightReport = await dispatch(
  'YOU ARE THE PHASE-8 PREFLIGHT ORCHESTRATOR. Run bash in order; report.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps:\n'
  + '1. ENTRY-CHECK: run EXACTLY this bash command to verify Gate 4 status (do NOT rely on reading the file yourself — use the command output):\n`' + PY + ' -c "import json; m=json.load(open(\'' + REPO + '/.methodology/quality_manifest.json\')); g4=(m.get(\'gate_results\',{}) or {}).get(\'gate4\',{}) or {}; print(\'GATE_VERIFIED\' if isinstance(g4,dict) and g4.get(\'quality_complete\') is True else \'GATE_MISSING\')"`\nIf GATE_MISSING → FAIL (return to Phase 6).\n'
  + '2. PREFLIGHT: `' + PY + ' ' + REPO + '/harness_cli.py run-phase --phase 8 --project ' + REPO + '`. FAIL → fix, re-run (max 3). Also fix if reported: reliability lint (subprocess timeout / mkstemp / TOCTOU / sleep-in-async), config liveness (env keys absent from .env.example; a default in code that is not the one SPEC.md states — change the code, never SPEC.md), attestation missing/mismatch (build-trace-attestation --write + commit; re-run until "Attestation: clean"), property_spec (an FR declares a Properties invariant in TEST_SPEC.md but no test executes it — write a hypothesis @given (Python) / fast-check (JS/TS) test exercising the declared invariant for that FR, then re-run).\n'
  + '3. HANDOFF: `' + PY + ' ' + REPO + '/harness_cli.py validate-handoff --from-phase 7 --project ' + REPO + '`. Must exit 0.\n'
  + '4. PREFLIGHT-CI: confirm `' + REPO + '/.github/workflows/harness_quality_gate.yml` (CI workflow) + `' + REPO + '/.git/hooks/prepare-commit-msg` (git hook) both exist; confirm state.json current_phase=8. If stale: `init-project --phase 8 --project ' + REPO + ' --overwrite`.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if ALL 4 steps succeeded; reason = one-line summary (on FAIL: which step + verbatim error tail).\n\n'
  + 'SCOPE RULES:\n- DO NOT generate config docs / run TDD steps / create archive.\n- DO NOT run push-milestone.\n- DO NOT modify harness/.\n- ONLY preflight commands + fixes.',
  { label: 'preflight', phase: 'Entry & Preflight', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(preflightReport && preflightReport.pass === true)) {
  return halt('preflight', { error: 'Phase 8 preflight did not PASS', reason: preflightReport ? String(preflightReport.reason ?? '').slice(-600) : 'agent returned null (skipped or terminal API error)' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Env Check
// ══════════════════════════════════════════════════════════════════════════

phase('Env Check')
log('run-env-check + finalize-env-check (Bug #127 root-cause + bash-timeout-aware background poll)')
// Bug #127 root-cause fix (2026-06-27): `cmd_run_env_check` now returns
// exit 0 when ready=true and 1 when ready=false (previously always 0).
// Workflows check `$?` directly with no LLM orchestrator agent in the loop.
// 2026-07-02 paraphrase incident (phase3): the agent rewrote ENV_CHECK_RC=0
// as "RC=0" and the regex gate false-negatived a READY environment. Schema
// transport is paraphrase-proof.
// Round 11 station2b (plan ENV-CHECK marker): run-env-check's exit code
// (Bug #127) only reflects the agent's self-reported `ready` boolean, not
// result-schema completeness — a `{"ready": true}` response missing
// checked_at / env_vars.required / cli_tools.required /
// infra_services.required would pass run-env-check alone but fail
// finalize-env-check's schema check (HarnessBridge.finalize_env_check,
// cli/gate_cmds.py) — a real anti-fabrication gap, not redundant with
// Bug #127's fix. Chain both: `&&` runs finalize only after run-env-check
// succeeds; the trailing `; echo RC=$?` captures whichever of the two is
// authoritative (run-env-check's own failure code if it failed first,
// otherwise finalize-env-check's).
// Round 23 (2026-07-26, observed on a downstream project's phase5 workflow run):
// the chained command legitimately runs past the Claude Code Bash tool's
// 10-min default timeout — run-env-check spawns an LLM sub-agent with
// STALL_TIMEOUT=900s (core/harness_config.py::STALL_TIMEOUTS). The Bash
// tool's response to a timeout hit is "moved to the background" + return
// rc=124 to the caller, which the sub-agent then mis-reports as the
// run-env-check exit code (it isn't — the actual sub-process is still
// running). Symptom: ~10 min elapsed, rc=124, no env_check_result.json
// cross-check. Fix: launch the chain via Bash with run_in_background:true
// and a foreground `kill -0 PID` poll loop (same idiom as GATE1-DELTA
// background dispatch in phase3-8). The Bash tool returns immediately
// with a task_id; the agent then polls via `kill -0` / log tail and
// reports the FINAL `RC=` line from the chained command's own stdout
// (which IS the run-env-check/finalize-env-check exit code — the
// `; echo "RC=$?"` appended at the end of the chain).
const envCheckLog = '' + WRITE_SCOPE_TMP + '/envcheck_phase8.log'
const envCheckChain = PY + ' ' + REPO + '/harness_cli.py run-env-check --phase 8 --project ' + REPO + ' && ' + PY + ' ' + REPO + '/harness_cli.py finalize-env-check --phase 8 --project ' + REPO + '; echo "RC=$?"'
const envReport = await dispatch(
  'YOU ARE THE PHASE-8 ENV-CHECK ORCHESTRATOR (Bash-timeout-aware, background poll).\n'
  + 'REPO: ' + REPO + '\n'
  + 'PYTHON: ' + PY + '\n'
  + 'LOG PATH: ' + WRITE_SCOPE_TMP + '/envcheck_phase8.log\n\n'
  + 'run-env-check spawns a full LLM sub-agent (max-turns 70) with STALL_TIMEOUT=900s in core/harness_config.py::STALL_TIMEOUTS. A bare synchronous Bash invocation gets auto-moved to background by the Bash tool at its 10-min default timeout and the Bash call returns rc=124 immediately while the actual sub-process keeps running — the rc=124 is NOT the run-env-check exit code. Launch the chain with run_in_background:true so it runs to completion; then poll.\n\n'
  + '1. Launch (Bash with `run_in_background: true`, `timeout: 1500000` (25 min) — covers 900s stall + 600s finalize buffer):\n'
  + '   command: `' + TMP_MK + 'nohup bash -c \'' + envCheckChain + '\' > ' + envCheckLog + ' 2>&1 & echo $!`\n'
  + '   The Bash tool returns immediately with a task_id AND a shell PID printed in stdout (the `echo $!`). Capture the PID.\n\n'
  + '2. Poll loop — BACKOFF intervals, in seconds: 5, 10, 20, 30, then 60 for every\n'
  + '   further iteration. Cap 22 polls (5+10+20+30 + 18x60 ≈ 19 min — still covers\n'
  + '   the 900s stall plus a finalize buffer).\n'
  + '   Round 22 站4: the first interval used to be a flat 60s. Since Round 20\n'
  + '   run-env-check returns in about a second whenever env_contract.json is\n'
  + '   current (source docs unchanged -> deterministic verification, no sub-agent,\n'
  + '   see cli/gate_cmds.py), so a fixed first sleep spent a full minute per phase\n'
  + '   waiting on a command that had already finished. Backoff keeps the long tail\n'
  + '   cheap while making the common case fast.\n'
  + '   Each iteration Bash call (`run_in_background: false`, `timeout: 90000`):\n'
  + '   `sleep <interval> && kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`\n'
  + '   When DONE → break out of the loop.\n'
  + '   If still RUNNING past 22 polls (~19 min) → `pkill -TERM -P <PID>; kill <PID>` (this PID is bash; its harness child reaps its own tree), then report "ENV_CHECK: TIMEOUT" via StructuredOutput.\n\n'
  + '3. Authoritative read: `tail -100 ' + envCheckLog + '`; parse the LAST line matching `RC=<integer>`. That integer is the run-env-check/finalize-env-check chain exit code (NOT the Bash tool rc).\n\n'
  + '4. Cross-check (Bug #127 anti-fabrication): `cat ' + REPO + '/.sessi-work/env_check_result.json` MUST show `\"ready\": true`. If file missing or ready=false → ready=false in the StructuredOutput regardless of RC (the LLM may have self-reported ready=true while the result JSON says otherwise).\n\n'
  + 'Report via the StructuredOutput tool: { rc: <int from final RC= line>, ready: <bool from env_check_result.json> }.\n\n'
  + 'SCOPE RULES:\n'
  + '- ONLY run-env-check + finalize-env-check + read their log + result artifacts.\n'
  + '- DO NOT modify harness/ (HR-17).',
  { label: 'env-check', phase: 'Env Check', agentType: 'general-purpose', schema: ENV_CHECK_SCHEMA },
)
if (!(envReport && envReport.rc === 0 && envReport.ready === true)) {
  const _envCheckResult = `${REPO}/.sessi-work/env_check_result.json`
  return halt('env-check', { error: 'Phase 8 env-check did not PASS', rc: envReport ? envReport.rc : null, ready: envReport ? envReport.ready : null, note: envReport ? ('run-env-check/finalize-env-check rc=' + envReport.rc + ' ready=' + envReport.ready + ' — read ' + _envCheckResult) : 'agent returned null (skipped or terminal API error)' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Load FRs
// ══════════════════════════════════════════════════════════════════════════

phase('Load FRs')
log('load-context --phase 8 → fr_ids')
// v15: retry loop — agent() wrapped (Bug #2); v4: schema transport, no prose parsing
// v2.13.1: hardened against agent hallucination (Bug #122).
let ctx = null
const ctxFile = REPO + '/.sessi-work/phase8_ctx.json'
// Round 22 站3: the read used to be preceded by a separate ctx-check
// dispatch that ran `json.load(ctxFile)` purely to prove the file was
// parseable. The read below runs `json.load(ctxFile)` too — its failure
// condition is a superset of the probe's — so the probe could only ever
// confirm what the next command was about to establish, at the cost of a
// full sub-agent dispatch per phase. Bug #134's actual fix (parse the
// JSON rather than stat the file, so a partial write cannot pass) lives
// in the command below and is unaffected; Bug #136's template-literal
// quoting likewise. A failed read now routes to the same regen path the
// probe used to trigger — the two cases it distinguished (file missing
// vs. file unparseable) had identical handling anyway.
for (let attempt = 1; attempt <= 3; attempt++) {
  // Bug #135 fix (2026-06-28) + v4 schema transport: emit parseable JSON via
  // Python; the agent transcribes the fields into StructuredOutput (AJV-
  // validated, retries on mismatch). No prose parsing left on this path.
  try {
    const ctxParseCmd = `${PY} -c "import json; d=json.load(open('${ctxFile}')); print(json.dumps({'fr_ids':d.get('fr_ids',[]),'fr_count':len(d.get('fr_ids',[]))}))"`
    const ctxResult = await dispatch(
      `You MUST use the Bash tool. Run exactly:\n${ctxParseCmd}\nThe command FAILS (nonzero exit, Python traceback) when the file is missing or not valid JSON — report that verbatim rather than inventing values. On success stdout is a single JSON line: report via the StructuredOutput tool fr_ids, fr_count = the EXACT values from that line (transcribe, do not recompute).`,
      { label: 'load-ctx-a' + attempt, phase: 'Load FRs', agentType: 'general-purpose', schema: CTX_SCHEMA },
    )
    if (ctxResult && Array.isArray(ctxResult.fr_ids) && ctxResult.fr_ids.length > 0) {
      ctx = ctxResult
      log('  load-ctx OK (schema-validated, ' + ctx.fr_ids.length + ' FRs)')
      break
    }
    log('  load-ctx returned no fr_ids (attempt ' + attempt + '): keys=' + Object.keys(ctxResult ?? {}).join(',') + ' — regenerating ctx file')
  } catch (e) { log('  load-ctx agent failed: ' + String(e.message ?? e).slice(0, 80) + ' — regenerating ctx file') }

  const ctxRegenCmd = `${PY} ${REPO}/harness_cli.py load-context --phase 8 --project ${REPO} --json > ${ctxFile} && ${PY} -c "import json,os; json.load(open('${ctxFile}')); print('REGEN_OK_'+str(os.path.getsize('${ctxFile}')))"`
  try {
    await dispatch(
      `You MUST use the Bash tool. Run exactly:\n${ctxRegenCmd}\nReturn the raw stdout as your final message.`,
      { label: 'ctx-regen-' + attempt, phase: 'Load FRs', agentType: 'general-purpose' },
    )
  } catch (e) { log('  ctx-regen agent failed: ' + String(e.message ?? e).slice(0, 80)) }
}
if (!ctx) return halt('load-frs', { error: 'Load FRs: ctx failed after 3 attempts', ctxFile })
let frIds = Array.isArray(ctx.fr_ids) ? ctx.fr_ids
  : (Array.isArray(ctx.fr_details) ? ctx.fr_details.map(f => f.id || f.fr_id || f.fr).filter(Boolean) : [])
if (!frIds.length) return halt('load-frs', { error: 'Load FRs: no fr_ids found in ctx', ctxKeys: Object.keys(ctx) })
log('  fr_ids = ' + JSON.stringify(frIds))


// ══════════════════════════════════════════════════════════════════════════
// Phase: Per-FR Delta
// ══════════════════════════════════════════════════════════════════════════

phase('Per-FR Delta')
const gate1Pass = []
const gate1Fail = []
// DELTA fast-path: probe every FR's GATE1-DELTA through the harness CLI in ONE
// agent — unchanged-code FRs pass immediately inside the CLI, so N already-PASS
// FRs cost 1 spawn instead of 2N (delta + verify). Verdict authority is manifest
// qc AND a phase-scoped gate_timestamps.jsonl entry (NOT the agent's self-report).
// The timestamp is required because manifest qc is not phase-scoped: a stale
// `true` from an earlier phase would mask a timed-out/failed run-fr-step this
// phase. run-fr-step writes the {phase, gate:1, fr_id} timestamp only on
// successful completion (both the unchanged-skip and full-dispatch paths); a
// killed dispatch writes nothing, so absence ⇒ fail ⇒ full per-FR loop.
let deltaTodo = frIds
const fastProbe = await dispatch(
  'YOU ARE THE GATE1-DELTA FAST-PATH PROBE. Classify each FR — fix NOTHING.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\nFRs: ' + JSON.stringify(frIds) + '\n\n'
  + 'Direction C (past lessons): BEFORE classifying, Bash `cat ' + REPO + '/.sessi-work/phase8_ctx.json` and READ the `lessons` field (compact markdown, "" if none). DO NOT repeat those past failure modes in your pass/fail classification or any follow-up P8 work.\n\n'
  + 'For EACH FR in order, substituting <FR> with the FR id:\n'
  + '1. GATE1-DELTA is long-running for any FR whose code actually changed (every internal fix round spawns a fixer AND re-dispatches a full GATE1, so even this "probe" runs for the budget the cap in step b encodes). Run it BACKGROUNDED, ONE FR AT A TIME — they share one project tree and one lock, so N at once is slower than N in sequence:\n'
  + '   a. `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py run-fr-step --phase 8 --fr-id <FR> --step GATE1-DELTA --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate1delta_<FR>.log 2>&1 & echo $!` — note the PID.\n'
  + '   b. Poll with BACKOFF intervals, in seconds: 5, 10, 20, 30, 60, then `fr_step_poll_interval_s` for every further iteration — `sleep <interval> && kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Cap `fr_step_poll_cap` polls; both from the ctx JSON read for Direction C (absent ⇒ re-run load-context). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), classify <FR> as fail_fr_ids and move on (the full loop retries it).\n'
  + '      (Round 22 站4: the first interval used to be a flat 30s. An unchanged FR hits the in-CLI short-circuit almost instantly, and this probe walks the FRs one at a time, so a fixed first sleep cost 30s x N — ten minutes on a 20-FR project spent waiting on commands that had already returned.)\n'
  + '   c. DONE → proceed to step 2 (the log itself is not needed — the authoritative verdict is the manifest read below).\n'
  + '2. Authoritative verdict (manifest qc AND a phase-8 gate-1 timestamp for <FR>): `' + PY + ' -c "import json; g=(json.load(open(\'' + REPO + '/.methodology/quality_manifest.json\')).get(\'gate_results\',{}) or {}).get(\'gate1\',{}).get(\'<FR>\',{}) or {}; ts=any(e.get(\'phase\')==8 and e.get(\'gate\')==1 and e.get(\'fr_id\')==\'<FR>\' for e in (json.loads(l) for l in open(\'' + REPO + '/.methodology/gate_timestamps.jsonl\') if l.strip())); print(bool(g.get(\'quality_complete\')) and ts)"`\n'
  + '   stdout `True` → pass_fr_ids; anything else (False/None/timeout/error/missing file) → fail_fr_ids.\n\n'
  + 'HARD RULES:\n- DO NOT fix code, edit files, or run TDD steps.\n- DO NOT retry a failing FR — classify it and move on (the full loop handles it).\n- DO NOT run push-milestone / generate config docs / create archive.\n- DO NOT modify harness/.\n\n'
  + 'Report via the StructuredOutput tool: pass_fr_ids + fail_fr_ids (every FR in exactly one list).',
  { label: 'delta-fastpath', phase: 'Per-FR Delta', agentType: 'general-purpose', schema: DELTA_FAST_SCHEMA },
)
if (fastProbe && Array.isArray(fastProbe.pass_fr_ids)) {
  const fastPassed = fastProbe.pass_fr_ids.filter((f) => frIds.includes(f))
  for (const fr of fastPassed) {
    gate1Pass.push(fr)
    log('  ' + fr + ' GATE1-DELTA fast-path PASS [manifest qc + p8 timestamp] — full DELTA skipped')
  }
  deltaTodo = frIds.filter((f) => !fastPassed.includes(f))
} else {
  log('  delta-fastpath unavailable — falling back to full per-FR loop')
}
for (const frId of deltaTodo) {
  log('  === ' + frId + ' — GATE1-DELTA ===')
  const frReport = await dispatch(
    'YOU ARE THE CONFIG-AWARE VERIFIER for ' + frId + '. Re-evaluate Gate 1 for THIS ONE FR.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '1. GATE1-DELTA — long-running when code changed (every internal fix round spawns a fixer AND re-dispatches a full GATE1, so the wall time is the budget the cap in step b encodes). Run it BACKGROUNDED, do NOT invoke it as a plain synchronous command:\n'
    + '   a. `' + TMP_MK + 'nohup bash -c \'' + PY + ' ' + REPO + '/harness_cli.py run-fr-step --phase 8 --fr-id ' + frId + ' --step GATE1-DELTA --project ' + REPO + '; echo "RC=$?"\' > ' + WRITE_SCOPE_TMP + '/gate1delta_' + frId + '.log 2>&1 & echo $!` — note the PID.\n'
    + '   b. Poll with BACKOFF intervals, in seconds: 5, 10, 20, 30, 60, then `fr_step_poll_interval_s` for every further iteration — `sleep <interval> && kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Cap `fr_step_poll_cap` polls — both from ' + REPO + '/.sessi-work/phase8_ctx.json (absent ⇒ re-run load-context). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report rc -1 (TIMEOUT, not a gate verdict).\n'
    + '   c. DONE → `tail -200 ' + WRITE_SCOPE_TMP + '/gate1delta_' + frId + '.log`. The LAST line matching `RC=<integer>` is run-fr-step\'s own exit code — report that integer verbatim. It is NOT the Bash tool\'s rc; do not compute or infer it.\n'
    + '   - RC=0 → done.\n'
    + '   - RC=23 (dispatch structurally broken) / RC=70 (harness-methodology crashed) / RC=25 (INFRA precondition block) / RC=36 (repeated-failure refusal — an identical failure already seen N times on this tree) / RC=55 (account usage limit; any step may exit 55): STOP — none is a code-quality problem and no retry clears any. Report the rc and stop.\n'
    + '   - Any other nonzero RC → full TDD auto-triggered: TDD-RED → TDD-GREEN → TDD-IMPROVE → GATE1 (each for ' + frId + '). Max 3 rounds. Still failing → report the final rc.\n'
    + '   If ' + frId + '’s code is unchanged since last Gate 1 PASS, this passes immediately.\n\n'
    + 'Report via the StructuredOutput tool: { rc: <the integer from step 1c\'s last RC= line>, final_line: "' + frId + ' GATE1: PASS" or "' + frId + ' GATE1: FAIL — <reason>" }.\n\n'
    + 'SCOPE RULES:\n- DO NOT touch any FR OTHER than ' + frId + '.\n- DO NOT run push-milestone / generate config docs / create archive.\n- DO NOT edit .methodology/quality_manifest.json or .sessi-work/gate1_result.json to fake/reset scores — fix the underlying code/tests instead.\n- DO NOT modify harness/.\n- ONLY GATE1-DELTA (+ full TDD if needed) for ' + frId + '.',
    { label: 'delta-' + frId, phase: 'Per-FR Delta', agentType: 'general-purpose', schema: FR_STEP_SCHEMA },
  )
  // L1 (ported from phase3): distinguish a session/rate-limit block (null/empty
  // agent return) from a real Gate 1 FAIL — a rate-limit mid-DELTA must not be
  // misreported as a code-quality failure. DELTA auto-skip makes resume safe.
  if (frReport === null || frReport === undefined || typeof frReport !== 'object') {
    log('  ' + frId + ' agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: frId, fr_id: frId, gate1Pass, message: 'Agent hit session/rate limit during ' + frId + ' GATE1-DELTA. Resume after quota reset — completed FRs skip via DELTA auto-satisfy.' }
  }
  // L1.5-L1.7: the per-FR terminal aborts, read from run-fr-step's own exit code
  // (launch line's `; echo "RC=$?"`, carried by FR_STEP_SCHEMA). Prose is not
  // load-bearing — see render_terminal_abort_detectors' docstring (Round 70 站3).
  // Round 102 站3 added 36 and made 25/36 parkable via `park_rcs`.
  const frRc = (frReport && typeof frReport.rc === 'number') ? frReport.rc : null
  if (frRc === 55) {
    log('  ' + frId + ' agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: frId, fr_id: frId, gate1Pass, message: '' + frId + ' GATE1-DELTA: account usage limit (exit 55). Resume after quota reset.' }
  }
  // 23 — dispatch structurally broken; every retry fails identically.
  if (frRc === 23) {
    log('  ' + frId + ' exited 23 — dispatch is structurally broken (claude.ai connectors disabled), aborting remaining FRs')
    return { dispatch_structurally_broken: true, phase: 8, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: dispatch is structurally broken (env: ANTHROPIC_API_KEY overrides claude.ai login). Human must unset ANTHROPIC_API_KEY/ANTHROPIC_AUTH_TOKEN/ANTHROPIC_BASE_URL/ANTHROPIC_DEFAULT_HAIKU_MODEL in the shell that launches this process, then re-run via Workflow({scriptPath, resumeFromRunId}).' }
  }
  // 70 — harness crashed. Not a project defect; no re-run clears it.
  if (frRc === 70) {
    log('  ' + frId + ' exited 70 — harness-methodology crashed, aborting remaining FRs')
    return { harness_bug_detected: true, phase: 8, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: harness-methodology itself crashed (exit 70 — see the crash bundle path in the log). This is not a project quality issue; a human must diagnose and fix the harness bug before this FR can proceed.' }
  }
  // 25 — INFRA precondition block: project state, repairable, but not by a fix
  // agent aimed at code. Separate from 70 since 站2, because the remedy is.
  if (frRc === 25) {
    log('  ' + frId + ' exited 25 — INFRA precondition block, aborting remaining FRs')
    return { infra_abort: true, phase: 8, fr_id: frId, condition_class: 'UNREGISTERED', gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: an INFRA precondition failed (exit 25 — modules missing from SAB.json, or a tool that never ran). Repair project state with `harness_cli.py amend-sab`, then re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}). amend-sab changes no prompt, so without one the cache can replay this halt.' }
  }
  // 45 — PHANTOM precondition block: SAB.json declares a module the codebase
  // does not implement. Same halt shape but different owner (project,
  // per fault_owner.py mapping) and a different remediation channel
  // (the resolve-phantom CLI form, not plain append).
  if (frRc === 45) {
    log('  ' + frId + ' exited 45 — PHANTOM precondition block (SAB declares a module that does not exist on disk), aborting remaining FRs')
    return { phantom_abort: true, phase: 8, fr_id: frId, condition_class: 'PHANTOM', gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: a PHANTOM precondition failed (exit 45 — SAB.json declares a module the codebase does not implement). For each phantom, either implement the module or run `harness_cli.py amend-sab --resolve-phantom <declared> --to <target>|--drop --reason ">=20 chars"`, then re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}). amend-sab changes no prompt, so without one the cache can replay this halt.' }
  }
  // 36 — repeated-failure refusal (exit 36, EX_STEP_REPEATED_FAILURE):
  // run-fr-step refuses to spend another dispatch on an identical failure
  // it has already seen on this exact tree (Round 102 站3). The cause is
  // whatever failed identically N times — measured: budget kills and quota
  // INFRA_ERRORs (owner infra). This driver records the row as infra;
  // fault_owner.py keeps 36 = UNKNOWN by design for the class-derived
  // ledger owners (GATE1_BLOCKED -> project, TURN_BUDGET/TIMEOUT -> infra).
  if (frRc === 36) {
    log('  ' + frId + ' exited 36 — repeated-failure refusal, aborting remaining FRs')
    return { repeated_failure: true, phase: 8, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: exit 36 — run-fr-step refuses to re-dispatch an identical failure already seen on this exact tree. Read .methodology/degradations.jsonl for the signature; any change to the tree re-opens the step. This is not a code-quality verdict on this FR\'s implementation.' }
  }
  // AUTHORITATIVE Gate 1 verdict (ported from phase3, 9fe2036): read the harness
  // quality_manifest — NOT the sub-agent's self-reported "GATE1: PASS" string. A
  // sub-agent can report PASS even when finalize-gate raised GateBlockedError,
  // silently advancing a FR the harness actually blocked (2026-06-30 incident).
  // Round 12 站2a: the deterministic read lives in the standalone helper
  // (`harness/scripts/verify_gate1_qc.py`, v2.13.3 pattern — cef32c4 deferred
  // this exact P4/P5/P7/P8 migration). The LLM is a string carrier only:
  // the verdict is derived from the echoed deterministic stdout, and the
  // LLM's own `pass` boolean is IGNORED — wf_53d055ce-d0b showed an agent
  // hallucinating pass:false against a PASS manifest; Python's printed
  // bytes cannot be flipped by a wrong boolean.
  const verdict = await dispatch(
    'You MUST use the Bash tool. Run EXACTLY this single command (single line):\n'
    + PY + ' ' + REPO + '/harness/scripts/verify_gate1_qc.py --fr-id ' + frId + ' --project ' + REPO + '\n'
    + 'Then report via the StructuredOutput tool: pass = true ONLY if the FIRST line of stdout is exactly "GATE1_VERIFIED_PASS"; reason = the verbatim stdout (do NOT paraphrase, summarize, or prepend commentary).',
    { label: 'gate1-verify-' + frId, phase: 'Per-FR Delta', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
  // Round 85 站2: a quota cap here returns null, whose empty reason does
  // not start with GATE1_VERIFIED_PASS — a rate limit read as a Gate 1 FAIL.
  if (verdict === null || verdict === undefined || typeof verdict !== 'object') {
    log('  ' + frId + ' agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: frId, fr_id: frId, gate1Pass, message: 'Agent hit session/rate limit verifying ' + frId + ' Gate 1. Resume after quota reset — the manifest read is idempotent.' }
  }
  const passed = String((verdict && verdict.reason) || '').trim().startsWith('GATE1_VERIFIED_PASS')
  // rc -1 is the wrapper saying it killed the step, not a verdict — after
  // the manifest read (see render_fr_step_timeout_exit, Round 85 站2).
  if (!passed && frRc === -1) {
    log('  ' + frId + ' — GATE1-DELTA killed at the poll cap; no manifest verdict')
    return { fr_step_timeout: true, halt_step: 'fr-step-timeout', phase: 8, fr_id: frId, gate1Pass, gate1Fail, message: frId + ' GATE1-DELTA: killed at the poll cap with run-fr-step still running, so no gate verdict was reached — this is NOT a code-quality failure and no fix agent should be sent at it. Re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}); a recurrence means the step is hung past the budget computed from fr_step timeout and max_fix_rounds.' }
  }
  if (passed) {
    gate1Pass.push(frId); log('  ' + frId + ' Gate 1 PASS [harness-verified]')
  } else { gate1Fail.push(frId); log('  ' + frId + ' Gate 1 FAIL [harness manifest qc != true; sub-agent self-report ignored]') }
}
if (gate1Fail.length) {
  return halt('gate1', { error: 'Phase 8: Gate 1 FAILED for FR(s): ' + gate1Fail.join(', ') + ' (escalate)', owner: 'project', gate1Pass, gate1Fail })
}
if (gate1Pass.length) {
  await dispatch(
    'Run these commands via the Bash tool, in order. Report the verbatim stdout/stderr of ALL of them.\n'
    + '1. Per-FR spec coverage — run for EVERY id in the list, and do NOT stop early on a nonzero exit (each `|| true` keeps the loop going; a below-threshold FR is an early warning to report, not a reason to abort):\n'
    + '`for FR in ' + gate1Pass.join(' ') + '; do ' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold 40.0 --fr-id $FR || true; done`\n'
    + '2. `' + PY + ' ' + REPO + '/harness_cli.py amend-sab --project ' + REPO + '` (project-wide, runs ONCE — it takes no --fr-id)\n\n'
    + 'SCOPE RULES:\n- ONLY the two commands above.\n- DO NOT modify harness/.',
    { label: 'orch-post', phase: 'Per-FR Delta', agentType: 'general-purpose' },
  )
}

async function runGate4(box) {

// ══════════════════════════════════════════════════════════════════════════
// Phase: Gate 4
// ══════════════════════════════════════════════════════════════════════════

phase(box.phase)
log('Gate 4 full-project eval (composite ≥85, 16 dims: 13 self-scored + mutation_testing/architecture/traceability framework-owned)')
let gate4Pass = false, gate4Report = '', gate4Blocked = false
// Gate 4 pre-flight GUARD: only state.json.last_gate >= 4 proves this gate was
// truly finalized (SSI dims passed AND Phase Truth passed) — see harness_cli.py finalize-gate.
if (!box.fresh) {
  const _precheckCmd = `${PY} -c "import json; lg=json.load(open('${REPO}/.methodology/state.json')).get('last_gate'); print(json.dumps({'qc': isinstance(lg,int) and lg >= 4, 'last_gate': lg}))"`
  try {
    const _preVerdict = await dispatch(
      'Run EXACTLY this command via the Bash tool:\n`' + _precheckCmd + '; echo RC=$?`\n'
      + 'Then report via the StructuredOutput tool: pass = true ONLY if the output line starts with `{"qc": true`; reason = the verbatim JSON line (excluding the RC= line).',
      { label: 'gate4-precheck', phase: box.phase, agentType: 'general-purpose', schema: VERDICT_SCHEMA },
    )
    if (_preVerdict && _preVerdict.pass === true) {
      gate4Pass = true
      log('  Gate 4 PRE-FLIGHT PASS — state.json last_gate >= 4 (gate truly finalized); skipping round loop')
    } else {
      log('  Gate 4 pre-flight: not yet finalized — proceeding to round loop')
    }
  } catch (e) {
    log('  Gate 4 pre-flight threw: ' + String(e.message ?? e).slice(0, 120) + ' — proceeding to round loop')
  }
}
if (!gate4Pass) for (let round = 1; round <= 3; round++) {
  log('  Gate 4 round ' + round + '/3')
  const DA_DIMS = ['architecture', 'readability', 'error_handling', 'documentation', 'performance']
  const daPrompt = (dim) => 'YOU ARE THE GATE-4 DEVIL\'S ADVOCATE for "' + dim + '", ROUND ' + round + '. REPO: ' + REPO + '\n'
    + 'Read the source and ' + REPO + '/.methodology/gate_evidence/ for this dim; write the strongest critique of its design and of how it is measured (>=120 chars, cite file:line you read). StructuredOutput: dim = "' + dim + '", challenge = the critique. READ ONLY — edit nothing, run no git/gate commands, never touch harness/.'
  const daOk = (dim, r) => !!(r && r.dim === dim && String(r.challenge || '').trim().length >= 120)
  const daAsk = async (dim, sfx) => await dispatch(daPrompt(dim), { label: 'gate4-da-' + dim + '-r' + round + sfx, phase: box.phase, agentType: 'general-purpose', schema: DA_CHALLENGE_SCHEMA })
  const daRaw = await __fanout(() => parallel(DA_DIMS.map((dim) => () => daAsk(dim, ''))))
  for (let i = 0; i < DA_DIMS.length; i++) if (!daOk(DA_DIMS[i], daRaw[i])) daRaw[i] = await daAsk(DA_DIMS[i], '-retry')
  const daMissing = DA_DIMS.filter((dim, i) => !daOk(dim, daRaw[i]))
  if (daMissing.length) return halt('gate4-da', { error: 'Gate 4 round ' + round + ': no valid DA challenge for ' + daMissing.join(', ') + ' after a retry — challenger dispatch failure, not a quality result; relaunch', owner: 'infra' })
  const daChallenges = DA_DIMS.map((dim, i) => ({ dim: dim, challenge: String(daRaw[i].challenge).trim() }))
  // v15: wrap agent() in try/catch (Bug #2)
  try { gate4Report = await dispatch(
    'YOU ARE THE GATE-4 ORCHESTRATOR (Phase 6 — full project quality). ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Pre-Gate: confirm all FRs merged to main + no open critical/high from Gate 3.\n\n'
    + 'DA CHALLENGES (one independent challenger agent per dim, dispatched by the workflow):\n' + JSON.stringify(daChallenges) + '\n\n'
    + 'Steps:\n'
    + '1. G4a: `' + PY + ' ' + REPO + '/harness_cli.py run-gate --gate 4 --phase 6 --project ' + REPO + '` (CRG recon runs inside). Read the printed prompt.\n'
    + '2. A3 DA CHALLENGE (artifact-backed — finalize-gate validates this BEFORE scoring): the workflow has already dispatched one independent CHALLENGER agent per Tier 3 dim; their critiques are in DA CHALLENGES above. For EACH dim copy its `challenge` VERBATIM (do not edit, shorten or replace it) and write your own defence as `response`. Write into .sessi-work/gate4_result.json:\n   "devil_advocate": {"architecture":true,"readability":true,"error_handling":true,"documentation":true,"performance":true},\n   "devil_advocate_evidence": {"<dim>": {"challenger_model":"claude","challenge":"<≥120 chars actual critique>","response":"<≥120 chars defence>"}, ...}.\n   A bare boolean is NOT accepted. A DA challenge documents a design; it does NOT lift a threshold — no dimension is waivable (Round 38). If architecture scores low, fix the structure, or calibrate `crg_excludes` / `crg_cohesion_healthy` in .methodology/harness_config.json (committed, so CI applies it too).\n'
    + '3. G4b: Evaluate ALL Gate 4 dimensions inline per ' + REPO + '/harness/harness/ssi/prompts/evaluate_dimension.md → .sessi-work/gate4_result.json.\n   16 dims per gate4_p6_full.yaml: linting(90) type_safety(85) test_coverage(80) security(80) secrets_scanning(100) license_compliance(100) mutation_testing(70) architecture(80) readability(80) error_handling(80) documentation(75) performance(75) integration_coverage(75) test_assertion_quality(70) execute_verification_target(100) traceability(100).\n   (A project\'s feature flags can remove dims; the `dimensions:` list run-gate just printed is the authoritative one.)\n   FRAMEWORK-OWNED (do NOT self-score — finalize-gate computes these and overwrites what you write): mutation_testing (mutmut), architecture (code-review-graph), traceability (harness-trace).\n   Fix failing dims at ROOT CAUSE in code.\n   CITATION REQUIRED: any tool_evidence sentence that names a specific NFR/FR as the CAUSE of a skip or failure (e.g. "N skipped for feature-flagged NFR-08") must be verified per-skip against the actual docstring/name tag of that test before being written — do NOT attribute a whole skip count to one NFR without checking each skipped test individually; a wrong blanket attribution is a fabrication, not a summary.\n   mutation_testing re-run MUST be BACKGROUNDED (mutmut can take up to 3600s; a synchronous call is silently truncated at ~10min, which is exactly how a fabricated score happens):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py mutation-test-score --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/mutation_g4_r' + round + '.log 2>&1 & echo $!` — note the PID.\n   b. Poll every 15s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap 240 polls / ~60min). Past cap → `kill <PID>`, record TIMEOUT for mutation_testing — never hand-write a score.\n   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/mutation_g4_r' + round + '.log`; this already wrote ' + REPO + '/.methodology/mutation_score.json — read it back, never author it.\n'
    + '4. D4 — run BACKGROUNDED (can exceed the Bash tool\'s ~10-min synchronous default; a truncated call must not be read as passing/excluded). Runs BEFORE G4c so any fix lands in the G4c commit (Round 26: a D4 fix landing AFTER finalize-gate committed was left uncommitted):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold 90.0 > ' + WRITE_SCOPE_TMP + '/d4_g4_r' + round + '.log 2>&1 & echo $!` — note the PID.\n   b. Poll every 15s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap 80 polls / ~20min). Past cap → `kill <PID>`, report D4 as TIMEOUT — never invent a test\'s delivered/excluded status.\n   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/d4_g4_r' + round + '.log`. FAIL → add tests, re-run this backgrounded step.\n'
    + '5. CRG-ARCH: `' + PY + ' ' + REPO + '/harness_cli.py crg-arch-check --project ' + REPO + '`. CI enforces this as an absolute floor on every push, independent of the Gate 4 composite score. FAIL → the crg-arch-check output lists the low-cohesion communities / oversized functions; fix the underlying architecture issue, re-run. Also runs BEFORE G4c so any fix lands in the G4c commit.\n'
    + '6. G4c — run BACKGROUNDED (writes QUALITY_REPORT.md + HANDOVER.md + pushes on PASS; also the commit point for any code/test fixes from steps 3-5 above — same class of risk as GATE2\'s G2c, a single opaque Bash call with no visible output until it returns is exactly the shape the 180s stall watchdog kills):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py finalize-gate --gate 4 --phase 6 --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate4_finalize_r' + round + '.log 2>&1 & echo $!` — note the printed PID.\n   b. Poll: every 15s run `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Repeat until DONE (cap 40 polls / ~10min). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report "GATE4: TIMEOUT".\n   c. Once DONE: `cat ' + WRITE_SCOPE_TMP + '/gate4_finalize_r' + round + '.log` for the full output — identical to what a synchronous run would have printed.\n\n'
    + 'Report final line: "GATE4: PASS" (composite ≥85 AND all dims ≥ threshold AND DA artifacts present AND D4 ≥90% AND CRG architecture ≥80) or "GATE4: FAIL — <failing dims>".\n\n'
    + 'SCOPE RULES:\n- DO NOT generate RELEASE_NOTES/FINAL_SIGN_OFF (next phase) or run advance-phase / git tag.\n- DO NOT edit gate4_result.json, mutation_score.json, or any evidence file to fake/reconstruct a score — fix code (a DA `response` is the only hand-authored part; a DA `challenge` is copied verbatim from DA CHALLENGES), or record TIMEOUT if a backgrounded call genuinely times out.\n- DO NOT cite a framework exclusion/deferral rule you cannot point to in harness source — an uncited shortfall is real.\n- DO NOT hand-write or rewrite 06-quality/QUALITY_REPORT.md — finalize-gate is its sole author and now renders DA-waiver dimensions correctly (raw score + PASS (DA-waiver)); a hand-edited copy only creates an uncommitted second source.\n- DO NOT run scripts/build_traceability.py directly against the project root, and DO NOT hand-author TRACEABILITY_MATRIX.overlay.yaml overrides — the canonical matrix is 01-requirements/TRACEABILITY_MATRIX.md, auto-refreshed by advance-phase; a root-level copy or a hand-written overlay only creates an untracked duplicate with no effect on this gate.\n- DO NOT modify harness/ (HR-17).\n- ONLY run-gate/DA-defence/eval/finalize/spec-coverage/crg-arch-check + code fixes.',
    { label: 'gate4-r' + round, phase: box.phase, agentType: 'general-purpose' },
  ) } catch (e) {
    log('  Gate 4 agent threw: ' + String(e.message ?? e).slice(0, 80) + ' -- retrying')
    gate4Report = ''
    if (round < 3) continue
  }
  if (gate4Report === null || gate4Report === undefined || gate4Report === '' || typeof gate4Report !== 'string') {
    gate4Blocked = true
    log('  Gate 4 agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    break
  }
  const g4v = await dispatch(
    'Run this ONE command via the Bash tool:\n'
    + '`pip install -q code-review-graph==2.3.6 igraph==1.0.0 >/dev/null 2>&1; ' + PY + ' ' + REPO + '/harness_cli.py verify-gate --project ' + REPO + ' --gate 4 --phase 6 --spec-threshold 90.0; echo "RC=$?"`\n'
    + 'It runs all three of Gate 4\'s checks — state.json last_gate >= 4, spec-coverage, and the CRG architecture floor — and appends the verdict, with a digest of the tree it measured, to .methodology/gate_verify.jsonl. advance-phase re-derives that digest and refuses a phase whose exit gate has no matching PASS, so a verdict you did not actually produce cannot carry the phase.\n'
    + 'Then report via the StructuredOutput tool: verify_rc = the exact numeric exit code echoed on the final RC= line; detail = the command\'s last [verify-gate] line.',
    { label: 'gate4-verify-r' + round, phase: box.phase, agentType: 'general-purpose', schema: GATE_VERIFY_SCHEMA },
  )
  gate4Pass = !!(g4v && g4v.verify_rc === 0)
  if (gate4Pass) { log('  Gate 4 PASS [harness-verified: verify-gate rc=0, verdict recorded in gate_verify.jsonl]'); break }
  log('  Gate 4 not yet PASS [' + (g4v ? String(g4v.detail ?? '') : 'verify agent null') + '] — retry round ' + (round + 1))
}
if (gate4Blocked) {
  return { session_limit_blocked: true, gate: 4, message: 'Agent hit session/rate limit during Gate 4 evaluation. Resume after quota reset — GUARD checks will skip completed FRs.' }
}
if (!gate4Pass) {
  log('  Gate 4 exhausted 3 rounds — writing deferred_fixes.md (write-deferred-fixes)')
  const gate4Deferred = await dispatch(
    'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py write-deferred-fixes --project ' + REPO + ' --gate 4 --phase 6 --d4-threshold 90.0; echo RC=$?`\n'
    + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
    { label: 'deferred-fixes-g4', phase: box.phase, agentType: 'general-purpose', schema: RC_SCHEMA },
  )
  if (!(gate4Deferred && gate4Deferred.rc === 0)) log('  WARNING: write-deferred-fixes did not exit 0 — .methodology/deferred_fixes.md may be missing')
  return halt('gate4', { error: 'Gate 4 did not PASS in 3 rounds (HR-08; write deferred_fixes.md + escalate to human)', owner: 'project', raw: String(gate4Report ?? '').slice(-600) })
}
return null
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Gate 4 Re-check
// ══════════════════════════════════════════════════════════════════════════

phase('Gate 4 Re-check')
const g4Covers = await dispatch(
  'Run EXACTLY this command via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py gate-covers --gate 4 --released --project ' + REPO + '; echo RC=$?`\n'
  + 'Then report via the StructuredOutput tool: rc = the integer on the final RC= line.',
  { label: 'gate4-covers', phase: 'Gate 4 Re-check', agentType: 'general-purpose', schema: RC_SCHEMA },
)
if (!(g4Covers && g4Covers.rc === 0)) {
  if (!(g4Covers && g4Covers.rc === 2)) {
    log('  Source or tests changed since Gate 4 PASS — re-running Gate 4 on the code being released')
    const g = await runGate4({ phase: 'Gate 4 Re-check', fresh: true })
    if (g) return g
  }
  const g4Notes = await dispatch(
    'Gate 4 was measured again in Phase 8, on code that changed after the release documents were written.\nREPO: ' + REPO + '\n'
    + '1. Edit ' + REPO + '/RELEASE_NOTES.md IN PLACE. Update only what the new measurement changed: the date, the release commit (the latest `Gate4 PASS` commit in git log), the Gate 4 score and quality figures (.methodology/gate4_result.json, 06-quality/QUALITY_REPORT.md), the fixes committed since the previous `Gate4 PASS` commit, and any known limitation those fixes closed. The release tag is made after this step: name it only as `the harness-v4 tag of this release`. Keep every other section and statement.\n'
    + '2. `git -C ' + REPO + ' add RELEASE_NOTES.md && git -C ' + REPO + ' commit -m "docs(P8): release notes for the re-measured Gate 4" || true`\n\n'
    + 'Verdict: report via the StructuredOutput tool: pass=true ONLY if the file states the new score and commit and is committed; reason = one line.\n\n'
    + 'SCOPE RULES:\n- ONLY RELEASE_NOTES.md. DO NOT edit QUALITY_REPORT.md (rendered) or FINAL_SIGN_OFF.md (the Phase 6 signature).\n- DO NOT touch code or tests, run gates, tag, or push.',
    { label: 'gate4-notes', phase: 'Gate 4 Re-check', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
  if (!(g4Notes && g4Notes.pass === true)) return halt('gate4-notes', { error: 'RELEASE_NOTES.md was not updated for the re-measured Gate 4', reason: g4Notes ? String(g4Notes.reason ?? '').slice(-500) : 'agent returned null' })
  const g4Tag = await dispatch(
    'Run EXACTLY this command via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py gate-covers --gate 4 --project ' + REPO + ' && ' + PY + ' ' + REPO + '/harness_cli.py gate4-tag --project ' + REPO
    + ' && git -C ' + REPO + ' push origin --tags && ' + PY + ' ' + REPO + '/harness/scripts/phase8_doc_gen.py --project ' + REPO + '; echo RC=$?`\n'
    + 'It tags the re-measured release and re-renders 08-config/ from the new verdict. Report via the StructuredOutput tool: rc = the integer on the final RC= line.',
    { label: 'gate4-retag', phase: 'Gate 4 Re-check', agentType: 'general-purpose', schema: RC_SCHEMA },
  )
  if (!(g4Tag && g4Tag.rc === 0)) return halt('gate4-retag', { error: 'Gate 4 re-ran in Phase 8 but its release tag or checklist was not refreshed (rc ' + (g4Tag ? g4Tag.rc : 'none') + ')' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Config Docs
// ══════════════════════════════════════════════════════════════════════════

phase('Config Docs')
// Per phase8_plan.md + harness commit 4738542: CONFIG_RECORDS.md and
// RELEASE_CHECKLIST.md are DETERMINISTICALLY generated by scripts/phase8_doc_gen.py
// during P7→P8 advance-phase (cli/phase_cmds.py:554, P7→P8 advance-phase hook).
// P8 work is therefore REVIEW + APPEND human-only context, NOT regenerate from
// scratch. Do NOT overwrite the deterministic baseline (it breaks byte-equality
// for downstream consumers); use Edit/append to add the human-only sections.
log('Review deterministic baseline (phase8_doc_gen.py output) + append human-only context')
const docsReport = await dispatch(
  'YOU ARE THE P8 CONFIG REVIEWER. The framework has ALREADY deterministically generated\n'
  + 'the config baseline during P7→P8 advance-phase. Your job: REVIEW + APPEND.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps (Bash for read-only checks; Edit for human-only append):\n'
  + '0. VERIFY BASELINE EXISTS: `test -f ' + REPO + '/08-config/CONFIG_RECORDS.md && test -f ' + REPO + '/08-config/RELEASE_CHECKLIST.md && echo BASELINE_OK || echo BASELINE_MISSING`. If MISSING, regenerate via `' + PY + ' ' + REPO + '/harness/scripts/phase8_doc_gen.py --project ' + REPO + '` (fallback per harness advance-phase behavior; should not normally fire).\n'
  + '1. CONFIG_RECORDS APPEND: Edit ' + REPO + '/08-config/CONFIG_RECORDS.md and APPEND a `## Human Context (P8 append)` section with: ownership per config item, secret rotation cadence, access audit log reference. KEEP all existing framework-generated sections (env var inventory, source-of-truth module refs, feature flags) intact. Do NOT overwrite the framework version. If the section is already there, this is a relaunch: do not add a second one; check what sections 3-6 state against the current tree (requirements.lock, config code, tags) and correct what changed.\n'
  + '1b. CONFIG_RECORDS FILL: the baseline is copied from a template and still carries the placeholders of that template — `{config}` for both environments, `{VAR}` / `{description}` in the environment-variable table, `{method}` / `{name}` in the deployment log, `{change}` / `{reason}` in the change log, and `{condition}` / `{rollback commands}` for the entire Rollback SOP. Replace EACH of them in place with the real value for this release; where a section genuinely does not apply, say so in words and delete the placeholder. Round 55 站2: `cross_artifact.check_unfilled_placeholders` now reports every surviving one as CRITICAL, and it is a CRITICAL that fails Phase Truth. Measured before it existed: all seven projects built by this framework shipped the same nine placeholders, rollback SOP included.\n'
  + '2. RELEASE_CHECKLIST APPEND: Edit ' + REPO + '/08-config/RELEASE_CHECKLIST.md and APPEND a `## Human Context (P8 append)` section with: deployment runbook URL, rollback owner + on-call, post-release monitoring dashboard, customer comms template. KEEP the framework-rendered table (phases, Gate 4 verdict, open findings, commit) and the PENDING-HUMAN boxes intact — never tick a PENDING-HUMAN box: only the named person can.\n'
  + '3. SANITY: `grep -c "^## " ' + REPO + '/08-config/CONFIG_RECORDS.md && grep -c "^## " ' + REPO + '/08-config/RELEASE_CHECKLIST.md` — confirm both files still have the framework sections (count >= baseline).\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if the baseline was verified AND human context appended; reason = one-line summary.\n\n'
  + 'SCOPE RULES:\n- DO NOT regenerate CONFIG_RECORDS.md / RELEASE_CHECKLIST.md from scratch.\n- DO NOT use Write tool to overwrite either file — Edit/append only.\n- DO NOT run push-milestone / create archive (next phases do that).\n- DO NOT modify harness/.\n- DO NOT re-implement FRs.\n- ONLY verify baseline + append human context.',
  { label: 'config-docs', phase: 'Config Docs', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(docsReport && docsReport.pass === true)) {
  return halt('config-docs', { error: 'Phase 8 config docs did not PASS', reason: docsReport ? String(docsReport.reason ?? '').slice(-500) : 'agent returned null' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Artifacts Commit
// ══════════════════════════════════════════════════════════════════════════

phase('Artifacts Commit')
log('Committing phase-8 artifacts (explicit paths) so a verify-handoff FAIL exit leaves a clean tree')
await dispatch(
  'Run ONE bash command and report its stdout/stderr:\n'
  + '`git -C ' + REPO + ' add 08-config/CONFIG_RECORDS.md 08-config/RELEASE_CHECKLIST.md .methodology && git -C ' + REPO + ' commit -m "chore(p8): config-records + release-checklist artifacts" || true`\n\n'
  + 'Report: the verbatim stdout/stderr of that command. "nothing to commit" is a valid outcome.\n\n'
  + 'SCOPE RULES:\n- DO NOT run any code, tests, gates, or phase transitions.\n- DO NOT stage any path other than the 3 listed above.\n- ONLY the git command above.',
  { label: 'artifacts-commit', phase: 'Artifacts Commit', agentType: 'general-purpose' },
)


// ══════════════════════════════════════════════════════════════════════════
// Phase: Archive
// ══════════════════════════════════════════════════════════════════════════

phase('Archive')
// P8-ARCHIVE — required by CI p8-archive-check. (Round 115 站4: the step that
// deleted Phase 9 references from HANDOVER.md is gone — Phase 9 is a real phase.)
log('Create .methodology-archive/')
const archiveReport = await dispatch(
  'YOU ARE THE P8 ARCHIVE ORCHESTRATOR. Prepare the archive (REQUIRED before p8 push).\n'
  + 'REPO: ' + REPO + '\n\n'
  + 'Steps (Bash):\n'
  + '1. P8-ARCHIVE: `mkdir -p ' + REPO + '/.methodology-archive && cp -r ' + REPO + '/.methodology/ ' + REPO + '/.methodology-archive/`. (push-milestone _validate_p8_completion + CI p8-archive-check both verify this dir. Source MUST be `.methodology/` — NOT `.sessi-work/` per harness commit 3f1fd73 which fixed the wrong-source silent bug.)\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if the archive dir was created; reason = one-line summary.\n\n'
  + 'SCOPE RULES:\n- DO NOT run push-milestone yet.\n- DO NOT modify harness/.\n- ONLY create .methodology-archive/.',
  { label: 'archive', phase: 'Archive', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(archiveReport && archiveReport.pass === true)) {
  return halt('archive-prep', { error: 'Phase 8 archive prep did not PASS', reason: archiveReport ? String(archiveReport.reason ?? '').slice(-500) : 'agent returned null' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Preview Next-Phase
// ══════════════════════════════════════════════════════════════════════════

phase('Preview Next-Phase')
log('preview-next-phase --phase 8 (predict Phase 9 entry-blocking findings before Push)')
const MAX_PREVIEW_FIX_ROUNDS = 3
let previewClean = false, previewReport = null, previewReason = ''
for (let round = 1; round <= MAX_PREVIEW_FIX_ROUNDS; round++) {
  previewReport = await dispatch(
    'YOU ARE THE PHASE-8 PRE-PUSH OBLIGATION CHECKER. Round ' + round + '/' + MAX_PREVIEW_FIX_ROUNDS + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Run EXACTLY: `' + PY + ' ' + REPO + '/harness_cli.py preview-next-phase --phase 8 --project ' + REPO + '`\n'
    + 'READ-ONLY — no state/HANDOVER/commit writes.\n\n'
    + 'Report via the StructuredOutput tool: pass = true ONLY if the output says "clean — no blocking obligations predicted"; reason = the verbatim output (or its obligation lines if long).',
    { label: 'preview-next-phase-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
  if (previewReport === null || previewReport === undefined) {
    return halt('preview-next-phase-unmeasured', { error: 'preview-next-phase was never read, so Phase 9 entry is unknown, not blocked', reason: 'agent returned null (skipped or terminal API error)' })
  }
  previewClean = previewReport.pass === true
  if (previewClean) { log('  → Preview Next-Phase: clean'); break }
  previewReason = String(previewReport.reason ?? '').trim()
  if (previewReason === '') {
    return halt('preview-next-phase-unmeasured', { error: 'checker reported not-clean and named no obligation, so no fixer has anything to open', reason: 'pass=false with an empty reason' })
  }
  log('  → obligation(s) found (round ' + round + '/' + MAX_PREVIEW_FIX_ROUNDS + ')')
  if (round < MAX_PREVIEW_FIX_ROUNDS) {
    const fixReport = await dispatch(
      'YOU ARE THE PHASE-8 PRE-PUSH OBLIGATION FIXER. Round ' + round + '.\n'
      + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + 'The following obligations were predicted to block Phase 9 entry:\n\n'
      + previewReason + '\n\n'
      + 'Each names a file/rule_id — open it, close the gap surgically. Never fabricate a case to force a citation.\n\n'
      + 'SCOPE:\n- ONLY what is named.\n- NOT harness/ (HR-17) — a framework bug: STOP, report, don\'t route around it.\n- NOT phase-transition/push/advance-phase.',
      { label: 'preview-fix-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose' },
    )
    if (fixReport === null || fixReport === undefined || fixReport === '' || typeof fixReport !== 'string') {
      log('  preview-next-phase-fix agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
      return { session_limit_blocked: true, phase: 8, step: 'preview-next-phase-fix', message: 'Agent hit session/rate limit during the pre-push obligation fixer. Resume after quota reset — state.json is untouched.' }
    }
  }
}
if (!previewClean) {
  return halt('preview-next-phase', { error: 'Phase 9 entry obligations still present after ' + MAX_PREVIEW_FIX_ROUNDS + ' round(s) — escalate to human', raw: previewReason.slice(-1200) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Milestone
// ══════════════════════════════════════════════════════════════════════════

phase('Milestone')
log('push-milestone p8 (config records + archive complete)')
const milestoneReport = await dispatch(
  'YOU ARE THE P8 MILESTONE PUSHER.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + '0. GUARD: `jq -r --arg t p8 \'.last_milestone_head[$t] // empty\' ' + REPO + '/.methodology/state.json`. If it prints a sha, report "MILESTONE: PASS (already pushed)" and stop.\n'
  + '1. Command: `' + PY + ' ' + REPO + '/harness_cli.py push-milestone --type p8 --project ' + REPO + '`\n'
  + 'Writes HANDOVER.md + commits + pushes. If a hook blocks, its output names what is wrong: fix that (NOT --no-verify), retry.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true if the milestone commit exists or was pushed; reason = one-line detail.\n\n'
  + 'SCOPE RULES:\n- DO NOT run advance-phase.\n- ONLY push-milestone p8.',
  { label: 'milestone-p8', phase: 'Milestone', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(milestoneReport && milestoneReport.pass === true)) {
  return halt('milestone', { error: 'Phase 8 p8 milestone did not PASS', reason: milestoneReport ? String(milestoneReport.reason ?? '').slice(-500) : 'agent returned null' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Advance
// ══════════════════════════════════════════════════════════════════════════

phase('Advance')
log('advance-phase --completed 8 → Phase 9 (Maintenance, CR-driven)')
// Round loop (2026-07-02 audit finding, ported from phase3): advance-phase
// enforces more independent checks than any single prompt can safely
// enumerate, and a static checklist goes stale the moment harness adds or
// changes one. advance-phase is idempotent (preflight runs before any
// FSM/state write), so the robust fix is an outer retry loop where the
// agent reads advance-phase's own [BLOCKED] output each round instead of
// guessing in advance.
let advancePass = false, advanceReport = ''
const ADVANCE_MAX_ROUNDS = 5
for (let round = 1; round <= ADVANCE_MAX_ROUNDS; round++) {
  log('  Advance round ' + round + '/' + ADVANCE_MAX_ROUNDS)
  { const cr = await reviewChangedDeliverables(8, { phase: 'Advance' }); if (cr && cr.halt_step) return cr }
  // Manifest integrity: enforced by advance-phase itself since Round 22 站2
  // (cli/phase_cmds.py::_advance_prechecks, exit 27 with the restore command
  // in its [BLOCKED] message). It runs first, before any other precheck, and
  // on every round because advance-phase is idempotent — same guarantee the
  // per-round dispatch here used to buy, minus the dispatch, and now covering
  // the human/CI callers this loop never could.
  advanceReport = await dispatch(
    'YOU ARE THE PHASE-8 EXIT ORCHESTRATOR. Advance to Phase 9. ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '0. GUARD — already advanced? `PHASE=$(jq -r .current_phase ' + REPO + '/.methodology/state.json 2>/dev/null); echo "current_phase=$PHASE"; [ "$PHASE" -ge 9 ]`. If Phase 9 is confirmed, report "ADVANCE: PASS (already advanced)" and stop.\n'
    + '1. advance-phase: `' + PY + ' ' + REPO + '/harness_cli.py advance-phase --completed 8 --project ' + REPO + '`\n'
    + '   advance-phase independently re-verifies EVERYTHING before it will advance — its own output tells you exactly what is missing. If it prints "[BLOCKED] ...", that message IS the fix instruction: read it verbatim and do exactly what it says, then re-run this same advance-phase command. Do NOT guess what might be wrong — trust only what advance-phase itself reports. It is safe to re-run repeatedly within this round.\n'
    + '2. Read ' + REPO + '/.methodology/state.json; confirm current_phase = 9 (advance-phase atomically writes state.json when complete).\n\n'
    + (advanceReport ? '=== PREVIOUS ROUND REPORT ===\n' + String(advanceReport).slice(-1500) + '\n=== END ===\n' : '')
    + 'Report final line: "ADVANCE: PASS|FAIL|ESCALATE — <details>". ESCALATE = not fixable within your SCOPE RULES (harness/ defect, human decision): name it and its file; no further round runs. If still FAIL after exhausting this round\'s turn, report the LAST [BLOCKED] message verbatim so the next round starts from where this one left off. PHASE_9_PLAN: ' + REPO + '/.methodology/phase9_plan.md\n\n'
    + 'SCOPE RULES:\n- DO NOT re-do P8 config docs or the archive.\n- DO NOT use --no-verify.\n- DO NOT modify harness/ (HR-17).\n- ONLY advance-phase + verify HANDOVER.md + the specific fixes advance-phase\'s own output asked for.\n- Any diagnostic/debug script MUST be written under .sessi-work/tmp/ (never repo root or source dirs) and self-cleaned before you exit.',
    { label: 'advance-r' + round, phase: 'Advance', agentType: 'general-purpose' },
  )
  if (advanceReport === null || advanceReport === undefined || advanceReport === '' || typeof advanceReport !== 'string') {
    log('  advance agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: 'advance', message: 'Agent hit session/rate limit during Advance. Resume after quota reset — the GUARD step skips if already advanced.' }
  }
  // AUTHORITATIVE Advance verdict: advance-phase atomically writes
  // state.json current_phase=9 on success. Read it via a schema proxy —
  // the orchestrator's prose "ADVANCE: PASS" is narrative only.
  const advVerifyCmd = PY + ' -c "import json; print(json.dumps({\'current_phase\': int(json.load(open(\'' + REPO + '/.methodology/state.json\')).get(\'current_phase\') or 0)}))"'
  const advV = await dispatch(
    'Run EXACTLY this command via the Bash tool (stdout is a single JSON line):\n`' + advVerifyCmd + '`\n'
    + 'Then report via the StructuredOutput tool: current_phase = the exact integer from that JSON.',
    { label: 'advance-verify-r' + round, phase: 'Advance', agentType: 'general-purpose', schema: PHASE_SCHEMA },
  )
  if (advV === null || advV === undefined || typeof advV !== 'object') {
    log('  advance-verify agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: 'advance-verify', message: 'Agent hit session/rate limit while reading the Advance verdict. Resume after quota reset — state.json says whether the phase advanced.' }
  }
  advancePass = !!(advV && advV.current_phase >= 9)
  if (advancePass) {
    log('  Advance PASS [harness-verified: state.json current_phase=' + advV.current_phase + ']')
    break
  }
  if (([...String(advanceReport).matchAll(/^[\s*]*ADVANCE:\s*(PASS|FAIL|ESCALATE)/gm)].pop() || [])[1] === 'ESCALATE') {
    return halt('advance', { error: 'Advance is blocked by something outside this step\'s scope', raw: String(advanceReport).slice(-1500) })
  }
  log('  Advance not yet PASS [state.json current_phase=' + (advV ? advV.current_phase : '?') + '] — retry round ' + (round + 1))
}

if (!advancePass) {
  return halt('advance', { error: 'Advance did not PASS in ' + ADVANCE_MAX_ROUNDS + ' rounds — check HANDOVER.md + state.json + the last [BLOCKED] message below. If Phase 9 is confirmed, resume workflow to verify.', raw: String(advanceReport ?? '').slice(-600) })
}

// Bug A fix (2026-07-07): advance-phase intentionally commits the handover
// locally without pushing (harness/cli/phase_cmds.py: "next milestone push
// publishes to origin"). This workflow ends right after Advance with no
// next-phase push queued, so the handover commit was left stranded on
// local until whatever runs next happened to push it. Publish it now.
phase('Sync')
log('git push origin main (publish advance handover commit)')
const SYNC_MAX_ATTEMPTS = 3
const SYNC_PROMPT = 'Run this command via Bash:\n'
  + 'git -C ' + REPO + ' push origin main\n\n'
  + '3. `git -C ' + REPO + ' tag -l \"harness-v*\" | head -3` — confirm any Phase 6 gate4 tag is pushed; if there is a P6 tag but `git push origin --tags` hasn\'t run yet, push tags.\n'
  + 'If the push is REJECTED, the pre-push hook has already printed why: it runs the full phase preflight, so the blocker is almost always project CONTENT (a `# pragma: no cover`, a missing artifact block, an unregistered SAB module), not the network. Read the blocker list, fix exactly what it names, and push again. Do NOT use --no-verify. If the output contains [HARNESS-BUG], stop — harness-methodology crashed and there is nothing in this project to fix.\n\n'
  + 'Report final outcome as plain text: "SYNC: PASS" or "SYNC: FAIL — <one-line reason>"'
  + ' (if the pre-push hook printed a blocker list, include it verbatim).'
let syncReport = ''
let syncPass = false
for (let sAttempt = 1; sAttempt <= SYNC_MAX_ATTEMPTS; sAttempt++) {
  syncReport = await dispatch(SYNC_PROMPT, { label: 'sync-' + sAttempt, phase: 'Sync', agentType: 'general-purpose' })
  const syncText = String(syncReport ?? '')
  const syncV = await dispatch(
    'Run EXACTLY this command via the Bash tool:\n`( git -C ' + REPO + ' fetch -q origin main && '
    + 'git -C ' + REPO + ' merge-base --is-ancestor main origin/main && for t in $(git -C ' + REPO + ' tag -l "harness-v*"); do git -C ' + REPO + ' ls-remote origin "refs/tags/$t" | grep -q "^$(git -C ' + REPO + ' rev-parse "refs/tags/$t")" || exit 1; done ); echo "RC=$?"`\n'
    + 'Do not fix or push anything. Report via the StructuredOutput tool: rc = the RC= line integer.',
    { label: 'sync-verify-' + sAttempt, phase: 'Sync', agentType: 'general-purpose', schema: RC_SCHEMA },
  )
  if (syncV === null || syncV === undefined || typeof syncV !== 'object') {
    log('  sync-verify agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 8, step: 'sync-verify', message: 'Agent hit session/rate limit during Sync. state.json has already advanced; after quota reset run `git push origin main` if main is ahead of origin/main.' }
  }
  syncPass = !!(syncV && syncV.rc === 0)
  if (syncPass) break
  if (/\[HARNESS-BUG\][^\n]*\n {2}This is a bug in harness-methodology itself/i.test(syncText)) {
    log('  Sync reports [HARNESS-BUG] — harness-methodology crashed; not a project blocker and not something a retry can clear')
    return { harness_bug_detected: true, step: 'sync', message: 'git push was rejected by a harness-methodology crash ([HARNESS-BUG] — see the crash bundle path in the log), not by a project quality failure. A human must fix the harness bug.', raw: syncText.slice(-600) }
  }
  log('  Sync attempt ' + sAttempt + '/' + SYNC_MAX_ATTEMPTS + ' did not PASS — read the pre-push blocker list, fix what it names, retry')
}
if (!syncPass) {
  return halt('post-advance-push', { error: 'post-advance push did not PASS', raw: String(syncReport ?? '').slice(-500) })
}


return {
  phase_complete: true,
  phase: 8,
  fr_count: frIds.length,
  gate1_pass: gate1Pass,
  advance_status: 'PASS',
  artifacts: ['08-config/CONFIG_RECORDS.md', '08-config/RELEASE_CHECKLIST.md', '.methodology-archive/', 'HANDOVER.md'],
  notes: 'Phase 8 complete per phase8_plan.md v2.12.0: a release candidate — the PENDING-HUMAN items in 08-config/RELEASE_CHECKLIST.md are not verified by the framework. Phase 9 (Maintenance, CR-driven steady state).',
}
} catch (err) {
  const msg = (err && err.message) ? err.message : String(err)
  if (__unanswered) return __quotaHalt('workflow-crash', { error: msg.slice(0, 300) })
  return {
    error: 'workflow crashed: ' + msg.slice(0, 300),
    workflow: meta.name,
    crashed: true,
    note: 'An agent dispatch threw instead of returning a result — most often a transient transport error, which the Workflow runtime does not retry or catch. Nothing was skipped silently: relaunch this workflow and its GUARD/sentinel checks short-circuit the work that already completed.',
  }
}
