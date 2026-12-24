// Phase 4 — Testing (faithful to .methodology/phase4_plan.md v2.12.0)
//
// GENERATED FILE — do not hand-edit. Source of truth:
// scripts/workflowgen/phase_specs.py::generate_phase4() (+ js_blocks.py for
// the blocks shared across phase workflow files). Regenerate with:
//   python3 scripts/workflowgen/generate_workflows.py --write --phase 4
//
// Structure: FR-loop型 + adversarial bug hunt + Gate 3 (17 dims) exit.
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


export const meta = {
  name: 'phase4-testing',
  description: 'Phase 4 Testing — TEST_PLAN + per-FR GATE1-DELTA + adversarial bug hunt + Gate 3 (17 dims) exit (phase4_plan.md v2.12.0)',
  phases: [
    { title: 'Entry & Preflight' },
    { title: 'Test Plan' },
    { title: 'Env Check' },
    { title: 'Load FRs' },
    { title: 'Per-FR Delta' },
    { title: 'Declared Tests' },
    { title: 'Coverage' },
    { title: 'Bug Hunt' },
    { title: 'Artifacts Commit' },
    { title: 'Gate 3' },
    { title: 'Preview Next-Phase' },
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

// Bug hunt should use a DIFFERENT model from the developer (minimise same-source bias).
const HUNT_MODEL = (args && typeof args === 'object' && typeof args.huntModel === 'string') ? args.huntModel : 'claude-opus-4-8'
log('HUNT_MODEL = ' + HUNT_MODEL)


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
const GATE_VERIFY_SCHEMA = {
  type: 'object',
  properties: {
    verify_rc: { type: 'integer', description: 'exit code of `verify-gate` — 0 means all three of the gate\'s checks passed AND the PASS verdict was recorded with the digest of the tree it was measured on' },
    detail: { type: 'string' },
  },
  required: ['verify_rc'],
}
const PHASE_SCHEMA = {
  type: 'object',
  properties: { current_phase: { type: 'integer', description: 'current_phase value read from state.json' } },
  required: ['current_phase'],
}
const HUNT_FINDING_PROPS = {
  module: { type: 'string' }, lens: { type: 'string' },
  severity: { type: 'string', enum: ['critical', 'high', 'medium', 'low'] },
  title: { type: 'string' }, description: { type: 'string' }, file: { type: 'string' },
  line_start: { type: 'integer' }, line_end: { type: 'integer' }, code_snippet: { type: 'string' },
  reasoning: { type: 'string' }, suggested_fix: { type: 'string' },
  confidence: { type: 'string', enum: ['high', 'medium', 'low'] },
}
const HUNT_FINDING_REQUIRED = ['module', 'severity', 'title', 'file', 'line_start', 'reasoning', 'confidence']
const HUNT_RESULT_SCHEMA = {
  type: 'object',
  properties: { findings: { type: 'array', items: { type: 'object', properties: HUNT_FINDING_PROPS, required: HUNT_FINDING_REQUIRED } } },
  required: ['findings'],
}
const THREAT_HUNT_SCHEMA = {
  type: 'object',
  properties: Object.assign({
    attack_vector: { type: 'string' }, attempted_exploit: { type: 'string' },
    mitigation_effective: { type: 'boolean' }, evidence: { type: 'string', description: 'file:line the verdict rests on' },
  }, HUNT_FINDING_PROPS),
  required: ['attack_vector', 'attempted_exploit', 'mitigation_effective', 'evidence'].concat(HUNT_FINDING_REQUIRED),
}
const VERIFY_SCHEMA = {
  type: 'object',
  properties: {
    is_real: { type: 'boolean' }, refutation_attempt: { type: 'string' },
    evidence: { type: 'string' }, severity: { type: 'string', enum: ['critical', 'high', 'medium', 'low'] },
  },
  required: ['is_real', 'refutation_attempt', 'evidence', 'severity'],
}
const HUNT_RECORD_SCHEMA = {
  type: 'object',
  properties: {
    rc: { type: 'integer', description: 'exit code on the RC= line' },
    findings: { type: 'integer', description: 'findings= from the RECORDED or PART line' },
    confirmed: { type: 'integer', description: 'confirmed= from the RECORDED or PART line' },
    first: { type: 'string', description: 'first= from the PART line' },
    last: { type: 'string', description: 'last= from the PART line' },
  },
  required: ['rc', 'findings', 'confirmed'],
}
const HUNT_PENDING_SCHEMA = {
  type: 'object',
  properties: {
    rc: { type: 'integer', description: 'exit code on the RC= line' },
    test_dir: { type: 'string', description: 'test_dir from the JSON line' },
    pending: { type: 'array', description: 'pending from the JSON line, every object verbatim', items: { type: 'object', properties: { id: { type: 'string' }, status: { type: 'string' } }, required: ['id', 'status'] } },
  },
  required: ['rc', 'test_dir', 'pending'],
}
const HUNT_PAIRS_SCHEMA = {
  type: 'object',
  properties: {
    rc: { type: 'integer', description: 'exit code on the RC= line' },
    pairs: { type: 'array', description: 'pairs from the JSON line, every object verbatim', items: { type: 'object', properties: { i: { type: 'integer' }, path: { type: 'string' }, lens: { type: 'string' }, key: { type: 'string' }, done: { type: 'boolean' }, findings: { type: 'integer' }, confirmed: { type: 'integer' } }, required: ['i', 'path', 'lens', 'key', 'done', 'findings', 'confirmed'] } },
  },
  required: ['rc', 'pairs'],
}
const ADJUDICATE_SCHEMA = {
  type: 'object',
  properties: {
    upheld: { type: 'boolean', description: 'true ONLY if the refutation proves the confirmed finding is not a defect in the code as written' },
    evidence: { type: 'string', description: 'file:line the verdict rests on' },
  },
  required: ['upheld', 'evidence'],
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

function firstLineHasAnchor(text, expectPrefix) {
  // An empty anchor means the CALLER decided one applies but supplied nothing.
  // file_loader treats "" as "no anchor configured" and skips its check; here
  // that would turn a caller bug into "accept anything", so it is a failure.
  if (!expectPrefix) return false
  const nl = text.indexOf('\n')
  const firstLine = nl === -1 ? text : text.slice(0, nl)
  return firstLine.startsWith(expectPrefix)
}

// ---- relay frame (Round 86 站2): read-file's receipt, checked here ----
const RELAY_MAX_BYTES = 24576
function parseRelayFrame(text) {
  const nl = text.indexOf('\n')
  if (nl === -1) return null
  const m = text.slice(0, nl).match(/^<<<HARNESS-RELAY v1 mode=(content|index) sha256=([0-9a-f]{64}) bytes=(\d+) lines=(\d+)>>>$/)
  if (!m) return null
  const end = '<<<HARNESS-RELAY-END sha256=' + m[2] + '>>>'
  const body = text.slice(nl + 1).replace(/\s+$/, '')
  if (!body.endsWith(end)) return null
  // A relay claiming whole content for a file read-file refuses to send
  // whole contradicts the framework's own rule. Reject, do not believe.
  if (m[1] === 'content' && Number(m[3]) > RELAY_MAX_BYTES) return null
  return { mode: m[1], sha: m[2], bytes: Number(m[3]), lines: Number(m[4]),
    payload: body.slice(0, body.length - end.length).replace(/\n$/, '') }
}
// An index payload names the file and its first line; that second field
// is what keeps the anchor check alive for files too large to send.
function isFileIndex(s) {
  return typeof s === 'string' && /^FILE: .*\nFIRST-LINE: /.test(s)
}
function relayAnchorTarget(frame) {
  if (frame.mode === 'content') return frame.payload
  const m = frame.payload.match(/^FIRST-LINE: (.*)$/m)
  return m ? m[1] : ''
}

// ---- loadFileViaPython: deterministic Bash + harness_cli.py read-file (v33) ----
// Drops the v29 MCP read path (failed at large-context stages) in favour of a
// single-step Bash tool-call running the deterministic `harness_cli.py
// read-file` + `cat` relay, which does not depend on an MCP server in a
// headless run. read-file's prefix check is a first-line startswith() (file_
// loader Bug v8 guard), so all expectPrefix values passed in must lead with "#".
const RELAYED_SHA = {}
async function loadFileViaPython(relPath, expectPrefix, phaseName, opts) {
  opts = opts || {}
  const maxAttempts = opts.maxAttempts || 3
  const filePath = REPO + '/' + relPath
  const expectPrefixArg = expectPrefix ? ' --expect-prefix ' + JSON.stringify(expectPrefix) : ''
  const safeName = relPath.replace(/[\/.]/g, '_')
  const contentOut = WRITE_SCOPE_TMP + '/load_' + safeName + '.txt'
  const jsonOut = WRITE_SCOPE_TMP + '/load_' + safeName + '.json'
  // rm -f first: contentOut is a fixed path, and read-file does not write
  // it when the read fails — the agent would then cat a PREVIOUS run's
  // leftover, which carries a valid anchor and now a valid frame too.
  const pythonCmd = TMP_MK + 'rm -f ' + contentOut + ' ' + jsonOut + ' && ' + PY
    + ' ' + REPO + '/harness_cli.py read-file --file ' + JSON.stringify(filePath)
    + expectPrefixArg + ' --relay --relay-max-bytes ' + RELAY_MAX_BYTES
    + ' --content-out ' + contentOut + ' --json-out ' + jsonOut + ' --quiet'

  const prompt = 'You are a SHELL WRAPPER AGENT. Your ONLY job is to run ONE shell command and emit ONE file content verbatim.\n\n'
    + 'STEPS (DO NOT DEVIATE):\n'
    + '1. Use the Bash tool to run EXACTLY this command (no modifications):\n'
    + '   ' + pythonCmd + '\n\n'
    + '2. Use the Bash tool to run `cat ' + contentOut + '` — read the content file from disk.\n\n'
    + '3. Your final assistant message = the EXACT output of `cat ' + contentOut + '` (verbatim bytes).\n\n'
    + 'CRITICAL OUTPUT RULES (violations = failure):\n'
    + '- DO NOT generate or paraphrase content based on your memory/inference.\n'
    + '- ALWAYS read the actual file from disk. NEVER hallucinate file content.\n'
    + '- DO NOT echo the JSON file. Only echo the content file.\n'
    + '- DO NOT write any preamble or acknowledgment.\n'
    + '- DO NOT add commentary, summary, or explanation.\n'
    + '- Your final message = the verbatim cat output only.\n'
    + '- If the command fails, return EXACTLY: ERROR_LOAD_FAILED: ' + filePath

  let lastFailReason = 'unknown'
  for (let attempt = 1; attempt <= maxAttempts; attempt++) {
    let res
    try {
      res = await dispatch(prompt, {
        label: 'loadpy-' + relPath.replace(/[\/.]/g, '-') + '-a' + attempt,
        phase: phaseName,
        agentType: 'general-purpose',
      })
    } catch (e) {
      lastFailReason = 'agent_threw: ' + (e && e.message ? e.message : String(e)).slice(0, 80)
      log('  [' + relPath + '] attempt ' + attempt + '/' + maxAttempts + ' agent() threw: ' + (e && e.message ? e.message : String(e)).slice(0, 200))
      continue
    }
    const rawText = (typeof res === 'string' ? res : String(res ?? '')).trim()
    // sub-agent runtime sometimes emits a literal <think>...</think> preamble
    // merged into the same line as the real content (no newline in between),
    // which pushes the anchor off the start of the first line even though the
    // agent DID read the correct file. Strip it before validating. A <think>
    // block on its own line is NOT stripped and NOT accepted: that is an
    // unfaithful relay, which is what firstLineHasAnchor is here to catch.
    const text = rawText.replace(/^\s*<think>[\s\S]*?<\/think>\s*/, '')
    if (text.startsWith('ERROR_LOAD_FAILED')) {
      lastFailReason = 'ERROR_LOAD_FAILED'
      log('  [' + relPath + '] attempt ' + attempt + '/' + maxAttempts + ' ERROR_LOAD_FAILED')
      continue
    }
    if (text.length < 50) {
      lastFailReason = 'too_short(len=' + text.length + '): ' + text.slice(0, 60)
      log('  [' + relPath + '] attempt ' + attempt + '/' + maxAttempts + ' too short (len=' + text.length + ')')
      continue
    }
    const frame = parseRelayFrame(text)
    if (!frame) {
      lastFailReason = 'relay_frame_broken: got=' + text.slice(0, 60)
      log('  [' + relPath + '] attempt ' + attempt + '/' + maxAttempts + ' relay frame broken (truncated in transit, or not what read-file wrote)')
      continue
    }
    const anchorAt = relayAnchorTarget(frame)
    if (expectPrefix && !firstLineHasAnchor(anchorAt, expectPrefix)) {
      lastFailReason = 'prefix_mismatch: got=' + anchorAt.slice(0, 40)
      log('  [' + relPath + '] attempt ' + attempt + '/' + maxAttempts + ' content-prefix-mismatch (expected first line to start with "' + expectPrefix + '", got: ' + anchorAt.slice(0, 80) + ')')
      continue
    }
    log('  [' + relPath + '] relay ' + frame.mode + ': ' + frame.bytes + ' bytes / ' + frame.lines + ' lines')
    RELAYED_SHA[relPath] = frame.sha
    return frame.payload
  }
  return 'ERROR: LOADER_FAILED_AFTER_' + maxAttempts + '_ATTEMPTS: ' + relPath + ' (last: ' + lastFailReason + ')'
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Entry & Preflight
// ══════════════════════════════════════════════════════════════════════════

phase('Entry & Preflight')
log('ENTRY-CHECK Gate2 + run-phase 4 (reliability/config/attestation fixes) + handoff + CI')
const preflightReport = await dispatch(
  'YOU ARE THE PHASE-4 PREFLIGHT ORCHESTRATOR. Run bash in order; report.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps:\n'
  + '1. ENTRY-CHECK: run EXACTLY this bash command to verify Gate 2 status (do NOT rely on reading the file yourself — use the command output):\n`' + PY + ' -c "import json; m=json.load(open(\'' + REPO + '/.methodology/quality_manifest.json\')); g2=(m.get(\'gate_results\',{}) or {}).get(\'gate2\',{}) or {}; print(\'GATE_VERIFIED\' if isinstance(g2,dict) and g2.get(\'quality_complete\') is True else \'GATE_MISSING\')"`\nIf GATE_MISSING → FAIL (return to Phase 3).\n'
  + '2. PREFLIGHT: `' + PY + ' ' + REPO + '/harness_cli.py run-phase --phase 4 --project ' + REPO + '`. FAIL → fix, re-run (max 3). Also fix if reported: reliability lint (subprocess timeout / mkstemp / TOCTOU / sleep-in-async), config liveness (env keys absent from .env.example; a default in code that is not the one SPEC.md states — change the code, never SPEC.md), attestation missing/mismatch (build-trace-attestation --write + commit; re-run until "Attestation: clean"), property_spec (an FR declares a Properties invariant in TEST_SPEC.md but no test executes it — write a hypothesis @given (Python) / fast-check (JS/TS) test exercising the declared invariant for that FR, then re-run).\n'
  + '3. HANDOFF: `' + PY + ' ' + REPO + '/harness_cli.py validate-handoff --from-phase 3 --project ' + REPO + '`. Must exit 0.\n'
  + '4. PREFLIGHT-CI: confirm `' + REPO + '/.github/workflows/harness_quality_gate.yml` (CI workflow) + `' + REPO + '/.git/hooks/prepare-commit-msg` (git hook) both exist; confirm state.json current_phase=4. If stale: `init-project --phase 4 --project ' + REPO + ' --overwrite`.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if ALL 4 steps succeeded; reason = one-line summary (on FAIL: which step + verbatim error tail).\n\n'
  + 'SCOPE RULES:\n- DO NOT generate TEST_PLAN / run TDD / run-gate / bug hunt.\n- DO NOT run advance-phase/push-milestone.\n- DO NOT modify harness/.\n- ONLY preflight commands + fixes.',
  { label: 'preflight', phase: 'Entry & Preflight', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(preflightReport && preflightReport.pass === true)) {
  return halt('preflight', { error: 'Phase 4 preflight did not PASS', reason: preflightReport ? String(preflightReport.reason ?? '').slice(-600) : 'agent returned null (skipped or terminal API error)' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Test Plan
// ══════════════════════════════════════════════════════════════════════════

phase('Test Plan')
log('Generate 04-testing/TEST_PLAN.md from SRS FR acceptance criteria')
const testPlanReport = await dispatch(
  'YOU ARE THE P4 TEST PLAN AUTHOR. Generate TEST_PLAN.md (runs once before per-FR testing).\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps (create 04-testing/ if missing):\n'
  + '1. Read 01-requirements/SRS.md FR acceptance criteria + .methodology/quality_manifest.json FR list + TEST_INVENTORY.yaml (if present).\n'
  + '2. Write ' + REPO + '/04-testing/TEST_PLAN.md. For each FR: test case ID, description, input, expected output, priority. Include positive, negative, boundary, and edge-case categories. Cover ALL FRs + NFRs. A case already in TEST_INVENTORY.yaml keeps that tc_id and names its test_function; any other case takes an ID the inventory does not use.\n'
  + '3. Verify TEST_PLAN.md covers every FR from the manifest.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if TEST_PLAN.md was written and covers every FR; reason = one-line summary.\n\n'
  + 'SCOPE RULES:\n- DO NOT run TDD/run-gate/bug-hunt/advance.\n- DO NOT modify harness/.\n- ONLY author TEST_PLAN.md.',
  { label: 'test-plan', phase: 'Test Plan', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(testPlanReport && testPlanReport.pass === true)) {
  return halt('test-plan', { error: 'Phase 4 TEST_PLAN did not PASS', reason: testPlanReport ? String(testPlanReport.reason ?? '').slice(-500) : 'agent returned null' })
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
const envCheckLog = '' + WRITE_SCOPE_TMP + '/envcheck_phase4.log'
const envCheckChain = PY + ' ' + REPO + '/harness_cli.py run-env-check --phase 4 --project ' + REPO + ' && ' + PY + ' ' + REPO + '/harness_cli.py finalize-env-check --phase 4 --project ' + REPO + '; echo "RC=$?"'
const envReport = await dispatch(
  'YOU ARE THE PHASE-4 ENV-CHECK ORCHESTRATOR (Bash-timeout-aware, background poll).\n'
  + 'REPO: ' + REPO + '\n'
  + 'PYTHON: ' + PY + '\n'
  + 'LOG PATH: ' + WRITE_SCOPE_TMP + '/envcheck_phase4.log\n\n'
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
  return halt('env-check', { error: 'Phase 4 env-check did not PASS', rc: envReport ? envReport.rc : null, ready: envReport ? envReport.ready : null, note: envReport ? ('run-env-check/finalize-env-check rc=' + envReport.rc + ' ready=' + envReport.ready + ' — read ' + _envCheckResult) : 'agent returned null (skipped or terminal API error)' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Load FRs
// ══════════════════════════════════════════════════════════════════════════

phase('Load FRs')
log('load-context --phase 4 → fr_ids')
// v15: retry loop — agent() wrapped (Bug #2); v4: schema transport, no prose parsing
// v2.13.1: hardened against agent hallucination (Bug #122).
let ctx = null
const ctxFile = REPO + '/.sessi-work/phase4_ctx.json'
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

  const ctxRegenCmd = `${PY} ${REPO}/harness_cli.py load-context --phase 4 --project ${REPO} --json > ${ctxFile} && ${PY} -c "import json,os; json.load(open('${ctxFile}')); print('REGEN_OK_'+str(os.path.getsize('${ctxFile}')))"`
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
const frTitle = {}
if (Array.isArray(ctx.fr_details)) for (const f of ctx.fr_details) frTitle[f.id || f.fr_id] = f.title || f.name || ''
log('  fr_ids = ' + JSON.stringify(frIds))


// ══════════════════════════════════════════════════════════════════════════
// Phase: Per-FR Delta
// ══════════════════════════════════════════════════════════════════════════

phase('Per-FR Delta')
const gate1Pass = []
const gate1Fail = []
let p4MidPushed = false
const p4MidThreshold = Math.ceil(frIds.length / 2)  // PUSH ⑤ trigger: ≥50% FRs Gate 1 PASS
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
  + 'Direction C (past lessons): BEFORE classifying, Bash `cat ' + REPO + '/.sessi-work/phase4_ctx.json` and READ the `lessons` field (compact markdown, "" if none). DO NOT repeat those past failure modes in your pass/fail classification or any follow-up P4 work.\n\n'
  + 'For EACH FR in order, substituting <FR> with the FR id:\n'
  + '1. GATE1-DELTA is long-running for any FR whose code actually changed (every internal fix round spawns a fixer AND re-dispatches a full GATE1, so even this "probe" runs for the budget the cap in step b encodes). Run it BACKGROUNDED, ONE FR AT A TIME — they share one project tree and one lock, so N at once is slower than N in sequence:\n'
  + '   a. `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py run-fr-step --phase 4 --fr-id <FR> --step GATE1-DELTA --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate1delta_<FR>.log 2>&1 & echo $!` — note the PID.\n'
  + '   b. Poll with BACKOFF intervals, in seconds: 5, 10, 20, 30, 60, then `fr_step_poll_interval_s` for every further iteration — `sleep <interval> && kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Cap `fr_step_poll_cap` polls; both from the ctx JSON read for Direction C (absent ⇒ re-run load-context). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), classify <FR> as fail_fr_ids and move on (the full loop retries it).\n'
  + '      (Round 22 站4: the first interval used to be a flat 30s. An unchanged FR hits the in-CLI short-circuit almost instantly, and this probe walks the FRs one at a time, so a fixed first sleep cost 30s x N — ten minutes on a 20-FR project spent waiting on commands that had already returned.)\n'
  + '   c. DONE → proceed to step 2 (the log itself is not needed — the authoritative verdict is the manifest read below).\n'
  + '2. Authoritative verdict (manifest qc AND a phase-4 gate-1 timestamp for <FR>): `' + PY + ' -c "import json; g=(json.load(open(\'' + REPO + '/.methodology/quality_manifest.json\')).get(\'gate_results\',{}) or {}).get(\'gate1\',{}).get(\'<FR>\',{}) or {}; ts=any(e.get(\'phase\')==4 and e.get(\'gate\')==1 and e.get(\'fr_id\')==\'<FR>\' for e in (json.loads(l) for l in open(\'' + REPO + '/.methodology/gate_timestamps.jsonl\') if l.strip())); print(bool(g.get(\'quality_complete\')) and ts)"`\n'
  + '   stdout `True` → pass_fr_ids; anything else (False/None/timeout/error/missing file) → fail_fr_ids.\n\n'
  + 'HARD RULES:\n- DO NOT fix code, edit files, or run TDD steps.\n- DO NOT retry a failing FR — classify it and move on (the full loop handles it).\n- DO NOT run run-gate / bug-hunt / advance-phase / push-milestone.\n- DO NOT modify harness/.\n\n'
  + 'Report via the StructuredOutput tool: pass_fr_ids + fail_fr_ids (every FR in exactly one list).',
  { label: 'delta-fastpath', phase: 'Per-FR Delta', agentType: 'general-purpose', schema: DELTA_FAST_SCHEMA },
)
if (fastProbe && Array.isArray(fastProbe.pass_fr_ids)) {
  const fastPassed = fastProbe.pass_fr_ids.filter((f) => frIds.includes(f))
  for (const fr of fastPassed) {
    gate1Pass.push(fr)
    log('  ' + fr + ' GATE1-DELTA fast-path PASS [manifest qc + p4 timestamp] — full DELTA skipped')
  }
  deltaTodo = frIds.filter((f) => !fastPassed.includes(f))
} else {
  log('  delta-fastpath unavailable — falling back to full per-FR loop')
}
for (const frId of deltaTodo) {
  log('  === ' + frId + ' — GATE1-DELTA ===')
  const frReport = await dispatch(
    'YOU ARE THE TEST VERIFIER for ' + frId + ' (' + (frTitle[frId] || '') + '). Re-evaluate Gate 1 for THIS ONE FR.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '1. GATE1-DELTA — long-running when code changed (every internal fix round spawns a fixer AND re-dispatches a full GATE1, so the wall time is the budget the cap in step b encodes). Run it BACKGROUNDED, do NOT invoke it as a plain synchronous command:\n'
    + '   a. `' + TMP_MK + 'nohup bash -c \'' + PY + ' ' + REPO + '/harness_cli.py run-fr-step --phase 4 --fr-id ' + frId + ' --step GATE1-DELTA --project ' + REPO + '; echo "RC=$?"\' > ' + WRITE_SCOPE_TMP + '/gate1delta_' + frId + '.log 2>&1 & echo $!` — note the PID.\n'
    + '   b. Poll with BACKOFF intervals, in seconds: 5, 10, 20, 30, 60, then `fr_step_poll_interval_s` for every further iteration — `sleep <interval> && kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Cap `fr_step_poll_cap` polls — both from ' + REPO + '/.sessi-work/phase4_ctx.json (absent ⇒ re-run load-context). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report rc -1 (TIMEOUT, not a gate verdict).\n'
    + '   c. DONE → `tail -200 ' + WRITE_SCOPE_TMP + '/gate1delta_' + frId + '.log`. The LAST line matching `RC=<integer>` is run-fr-step\'s own exit code — report that integer verbatim. It is NOT the Bash tool\'s rc; do not compute or infer it.\n'
    + '   - RC=0 → done.\n'
    + '   - RC=23 (dispatch structurally broken) / RC=70 (harness-methodology crashed) / RC=25 (INFRA precondition block) / RC=36 (repeated-failure refusal — an identical failure already seen N times on this tree) / RC=55 (account usage limit; any step may exit 55): STOP — none is a code-quality problem and no retry clears any. Report the rc and stop.\n'
    + '   - Any other nonzero RC → full TDD auto-triggered: TDD-RED → TDD-GREEN → TDD-IMPROVE → GATE1 (each for ' + frId + '). Max 3 rounds. Still failing → report the final rc.\n'
    + '   If ' + frId + '’s code is unchanged since last Gate 1 PASS, this passes immediately.\n\n'
    + 'Report via the StructuredOutput tool: { rc: <the integer from step 1c\'s last RC= line>, final_line: "' + frId + ' GATE1: PASS" or "' + frId + ' GATE1: FAIL — <reason>" }.\n\n'
    + 'SCOPE RULES:\n- DO NOT touch any FR OTHER than ' + frId + '.\n- DO NOT run run-gate / bug-hunt / advance-phase / push-milestone.\n- DO NOT edit .methodology/quality_manifest.json or .sessi-work/gate1_result.json to fake/reset scores — fix the underlying code/tests instead.\n- DO NOT modify harness/.\n- ONLY GATE1-DELTA (+ full TDD if needed) for ' + frId + '.',
    { label: 'delta-' + frId, phase: 'Per-FR Delta', agentType: 'general-purpose', schema: FR_STEP_SCHEMA },
  )
  // L1 (ported from phase3): distinguish a session/rate-limit block (null/empty
  // agent return) from a real Gate 1 FAIL — a rate-limit mid-DELTA must not be
  // misreported as a code-quality failure. DELTA auto-skip makes resume safe.
  if (frReport === null || frReport === undefined || typeof frReport !== 'object') {
    log('  ' + frId + ' agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: frId, fr_id: frId, gate1Pass, message: 'Agent hit session/rate limit during ' + frId + ' GATE1-DELTA. Resume after quota reset — completed FRs skip via DELTA auto-satisfy.' }
  }
  // L1.5-L1.7: the per-FR terminal aborts, read from run-fr-step's own exit code
  // (launch line's `; echo "RC=$?"`, carried by FR_STEP_SCHEMA). Prose is not
  // load-bearing — see render_terminal_abort_detectors' docstring (Round 70 站3).
  // Round 102 站3 added 36 and made 25/36 parkable via `park_rcs`.
  const frRc = (frReport && typeof frReport.rc === 'number') ? frReport.rc : null
  if (frRc === 55) {
    log('  ' + frId + ' agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: frId, fr_id: frId, gate1Pass, message: '' + frId + ' GATE1-DELTA: account usage limit (exit 55). Resume after quota reset.' }
  }
  // 23 — dispatch structurally broken; every retry fails identically.
  if (frRc === 23) {
    log('  ' + frId + ' exited 23 — dispatch is structurally broken (claude.ai connectors disabled), aborting remaining FRs')
    return { dispatch_structurally_broken: true, phase: 4, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: dispatch is structurally broken (env: ANTHROPIC_API_KEY overrides claude.ai login). Human must unset ANTHROPIC_API_KEY/ANTHROPIC_AUTH_TOKEN/ANTHROPIC_BASE_URL/ANTHROPIC_DEFAULT_HAIKU_MODEL in the shell that launches this process, then re-run via Workflow({scriptPath, resumeFromRunId}).' }
  }
  // 70 — harness crashed. Not a project defect; no re-run clears it.
  if (frRc === 70) {
    log('  ' + frId + ' exited 70 — harness-methodology crashed, aborting remaining FRs')
    return { harness_bug_detected: true, phase: 4, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: harness-methodology itself crashed (exit 70 — see the crash bundle path in the log). This is not a project quality issue; a human must diagnose and fix the harness bug before this FR can proceed.' }
  }
  // 25 — INFRA precondition block: project state, repairable, but not by a fix
  // agent aimed at code. Separate from 70 since 站2, because the remedy is.
  if (frRc === 25) {
    log('  ' + frId + ' exited 25 — INFRA precondition block, aborting remaining FRs')
    return { infra_abort: true, phase: 4, fr_id: frId, condition_class: 'UNREGISTERED', gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: an INFRA precondition failed (exit 25 — modules missing from SAB.json, or a tool that never ran). Repair project state with `harness_cli.py amend-sab`, then re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}). amend-sab changes no prompt, so without one the cache can replay this halt.' }
  }
  // 45 — PHANTOM precondition block: SAB.json declares a module the codebase
  // does not implement. Same halt shape but different owner (project,
  // per fault_owner.py mapping) and a different remediation channel
  // (the resolve-phantom CLI form, not plain append).
  if (frRc === 45) {
    log('  ' + frId + ' exited 45 — PHANTOM precondition block (SAB declares a module that does not exist on disk), aborting remaining FRs')
    return { phantom_abort: true, phase: 4, fr_id: frId, condition_class: 'PHANTOM', gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: a PHANTOM precondition failed (exit 45 — SAB.json declares a module the codebase does not implement). For each phantom, either implement the module or run `harness_cli.py amend-sab --resolve-phantom <declared> --to <target>|--drop --reason ">=20 chars"`, then re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}). amend-sab changes no prompt, so without one the cache can replay this halt.' }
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
    return { repeated_failure: true, phase: 4, fr_id: frId, gate1Pass, gate1Fail: [...gate1Fail, frId], message: frId + ' GATE1-DELTA: exit 36 — run-fr-step refuses to re-dispatch an identical failure already seen on this exact tree. Read .methodology/degradations.jsonl for the signature; any change to the tree re-opens the step. This is not a code-quality verdict on this FR\'s implementation.' }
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
    return { session_limit_blocked: true, phase: 4, step: frId, fr_id: frId, gate1Pass, message: 'Agent hit session/rate limit verifying ' + frId + ' Gate 1. Resume after quota reset — the manifest read is idempotent.' }
  }
  const passed = String((verdict && verdict.reason) || '').trim().startsWith('GATE1_VERIFIED_PASS')
  // rc -1 is the wrapper saying it killed the step, not a verdict — after
  // the manifest read (see render_fr_step_timeout_exit, Round 85 站2).
  if (!passed && frRc === -1) {
    log('  ' + frId + ' — GATE1-DELTA killed at the poll cap; no manifest verdict')
    return { fr_step_timeout: true, halt_step: 'fr-step-timeout', phase: 4, fr_id: frId, gate1Pass, gate1Fail, message: frId + ' GATE1-DELTA: killed at the poll cap with run-fr-step still running, so no gate verdict was reached — this is NOT a code-quality failure and no fix agent should be sent at it. Re-run with a NEW run_tag: Workflow({scriptPath, args: {repo, run_tag}}); a recurrence means the step is hung past the budget computed from fr_step timeout and max_fix_rounds.' }
  }
  if (passed) {
    gate1Pass.push(frId); log('  ' + frId + ' Gate 1 PASS [harness-verified]')
  } else { gate1Fail.push(frId); log('  ' + frId + ' Gate 1 FAIL [harness manifest qc != true; sub-agent self-report ignored]') }

  // PUSH ⑤ p4-mid — fire once when ≥50% FRs have Gate 1 PASS (but not yet all done).
  if (!p4MidPushed && gate1Pass.length >= p4MidThreshold && gate1Pass.length < frIds.length) {
    p4MidPushed = true
    log('  ≥50% FRs Gate 1 PASS (' + gate1Pass.length + '/' + frIds.length + ') — pushing p4-mid milestone')
    await dispatch(
      'YOU ARE THE P4 MID-MILESTONE PUSHER (≥50% FRs Gate 1 PASS).\n'
      + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + '0. GUARD: `git -C ' + REPO + ' log --oneline --grep="P4-mid)" -1`. If exists, report "MILESTONE: PASS (already pushed)" and stop.\n'
      + '1. Command: `' + PY + ' ' + REPO + '/harness_cli.py push-milestone --type p4-mid --project ' + REPO
      + ' --fr-done ' + gate1Pass.length + ' --fr-total ' + frIds.length + ' --fr-ids ' + gate1Pass.join(',') + '`\n'
      + 'Writes HANDOVER.md + commits + pushes. If a hook blocks, its output names what is wrong: fix that (NOT --no-verify), retry.\n\n'
      + 'Report: "MILESTONE: PASS|FAIL — <details>".\n\n'
      + 'SCOPE RULES:\n- DO NOT run run-gate / bug-hunt / advance-phase.\n- ONLY push-milestone p4-mid.',
      { label: 'milestone-p4-mid', phase: 'Per-FR Delta', agentType: 'general-purpose' },
    )
  }
}
if (gate1Fail.length) {
  return halt('gate1', { error: 'Phase 4: Gate 1 FAILED for FR(s): ' + gate1Fail.join(', ') + ' (escalate)', owner: 'project', gate1Pass, gate1Fail })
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


// ══════════════════════════════════════════════════════════════════════════
// Phase: Declared Tests
// ══════════════════════════════════════════════════════════════════════════

phase('Declared Tests')
log('Declared tests no FR owns (NFR sections, the deferred table): write them before Gate 3')
const declaredCmd = PY + ' ' + REPO + '/harness_cli.py undelivered-tests --project ' + REPO + ' --non-fr'
const declaredRc = async (kind, round) => {
  const r = await dispatch('Run EXACTLY this via the Bash tool:\n`' + declaredCmd + (kind ? ' --kind ' + kind : '') + '; echo RC=$?`\nReport via the StructuredOutput tool: rc = the exact number on the final RC= line.',
    { label: 'declared-check-' + (kind || 'all') + '-r' + round, phase: 'Declared Tests', agentType: 'general-purpose', schema: RC_SCHEMA })
  return r ? r.rc : null
}
const testsOnly = 'SCOPE RULES:\n- ONLY test files; DO NOT edit source or any phase deliverable, DO NOT rename a declared test, DO NOT run run-gate / advance-phase.'
let unwritten = await declaredRc('unwritten', 1)
if (unwritten === null) {
  log('  declared-tests agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'declared-tests', message: 'declared-check gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
for (let round = 1; round <= 2 && unwritten !== 0; round++) {
  await dispatch(
    'YOU ARE THE P4 TEST AUTHOR for the tests TEST_SPEC.md declares outside every FR\'s rows.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + '1. `' + declaredCmd + ' --kind unwritten` lists each one and its section.\n'
    + '2. Write each, EXACTLY that name, from its row in 02-architecture/TEST_SPEC.md (Inputs, precondition, sub-assertions), in an NFR test file. Assert what the row says about the product; no `assert True`, no skip.\n'
    + '3. A suite-level criterion READS the harness evidence (.methodology/gate_evidence/, the coverage report); it never runs pytest over its own directory or `make verify-system`.\n'
    + '4. Run them. One that states its row and fails is a product defect: leave it failing, never loosen what the row states. Commit only the test files: `git -C ' + REPO + ' add <files> && git -C ' + REPO + ' commit -m "test(P4): declared tests no FR owns"`.\n\n'
    + testsOnly,
    { label: 'declared-write-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })
  unwritten = await declaredRc('unwritten', round + 1)
  if (unwritten === null) {
    log('  declared-tests agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: 'declared-tests', message: 'declared-check gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
  }
}
let undelivered = unwritten === 0 ? await declaredRc('', 1) : unwritten
if (undelivered === null) {
  log('  declared-tests agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'declared-tests', message: 'declared-check gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
for (let round = 1; round <= 2 && unwritten === 0 && undelivered !== 0; round++) {
  await dispatch(
    'YOU ARE THE P4 DECLARED-TEST REVIEWER. REPO: ' + REPO + '\nPYTHON: ' + PY + '\n'
    + '`' + declaredCmd + '` lists declared tests with no passing result. Fix a test only where it departs from its TEST_SPEC.md row: a skip/xfail, an assertion the row does not state, a setup/fixture error in the test file, a wrong name or place. A test that states its row stays, even failing (the product is fixed next); never loosen what the row states. Commit `test(P4): align declared tests with their rows`.\n'
    + testsOnly,
    { label: 'declared-review-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })
  await dispatch(
    'YOU ARE THE P4 DECLARED-TEST RESOLVER. REPO: ' + REPO + '\nPYTHON: ' + PY + '\n'
    + '`' + declaredCmd + ' --kind failing` lists declared tests that run and fail: the product misses its TEST_SPEC.md row. Per test: minimal fix to what the row judges (source, an artifact, or an undeclared test when the row judges test code) until it passes; full suite green; commit `fix(<scope>): satisfy <test>`. Passing only by changing a declared test: leave it failing.\n'
    + 'SCOPE RULES:\n- NEVER edit TEST_SPEC/SRS/SAD or any test TEST_SPEC.md declares (FR rows included); no skip/xfail/no-cover. DO NOT modify harness/ (HR-17), DO NOT run run-gate / advance-phase.',
    { label: 'declared-fix-r' + round, phase: 'Declared Tests', agentType: 'general-purpose' })
  undelivered = await declaredRc('', round + 1)
  if (undelivered === null) {
    log('  declared-tests agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: 'declared-tests', message: 'declared-check gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
  }
}
if (undelivered !== 0) {
  return halt('declared-tests', { error: 'declared tests outside every FR\'s rows still ' + (unwritten === 0 ? 'failing after 2 resolving rounds (one that passes only by changing another declared test is a TEST_SPEC contradiction)' : 'unwritten after 2 writing rounds') + ' — `harness_cli.py undelivered-tests --non-fr` lists them', owner: 'project' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Coverage
// ══════════════════════════════════════════════════════════════════════════

phase('Coverage')
log('Generate TEST_RESULTS.md + COVERAGE_REPORT.md (cross-artifact validated at Gate 3)')
const coverageReport = await dispatch(
  'YOU ARE THE P4 COVERAGE AUTHOR. Generate the test-results + coverage deliverables.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps:\n'
  + '1. TEST_RESULTS: write ' + REPO + '/04-testing/TEST_RESULTS.md — summarise test execution: cases run, pass/fail, deferred issues. Include the VERBATIM pytest summary line of the run you are describing (the `N passed, M skipped … in T s` line pytest prints); `cross_artifact.check_test_count_reconciliation` compares its counts against the framework own run_suite measurement and reports a mismatch as CRITICAL, so this document cannot record a run over a tree the project does not deliver. Scope the run to the `test_target` step 2 reads, NOT to the repository root — the root also holds the vendored harness copy, and a run from there collects thousands of the framework own tests. Measured: one project recorded `4 failed, 7563 passed, 3 skipped` for a 349-test tree, and that number then travelled into BASELINE.md and VERIFICATION_REPORT.md unchallenged.\n'
  + '2. COVERAGE: read TESTS=`test_target` and SRC=`cov_target` (project-relative) from ' + REPO + '/.sessi-work/phase4_ctx.json — load-context writes them from the resolver Gate 3 re-measures with. Do NOT substitute your own: the layout differs between projects, and .coveragerc may scope SRC. Run `' + PY + ' -m pytest ' + REPO + '/<TESTS> --cov=<SRC> --cov-report=term-missing -q | tee ' + REPO + '/04-testing/coverage_raw.txt` then `' + PY + ' -m coverage report --format=total`. Write ' + REPO + '/04-testing/COVERAGE_REPORT.md with overall coverage % (≥80% for Gate 3), per-module breakdown, uncovered lines.\n'
  + '   WARNING: cross_artifact.py validates these numbers against live pytest --cov at Gate 3 — fabricated numbers are caught. Use REAL numbers.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if both docs were written from real pytest output; reason = one-line summary.\n\n'
  + 'SCOPE RULES:\n- DO NOT run run-gate / bug-hunt / advance.\n- DO NOT modify harness/.\n- DO NOT fabricate coverage numbers.\n- ONLY generate the 2 docs from real pytest output.',
  { label: 'coverage', phase: 'Coverage', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (!(coverageReport && coverageReport.pass === true)) {
  return halt('coverage-docs', { error: 'Phase 4 coverage docs did not PASS', reason: coverageReport ? String(coverageReport.reason ?? '').slice(-500) : 'agent returned null' })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Bug Hunt
// ══════════════════════════════════════════════════════════════════════════

phase('Bug Hunt')
const huntGateDone = await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + `${PY} -c "import json; lg=json.load(open('${REPO}/.methodology/state.json')).get('last_gate'); print(json.dumps({'qc': isinstance(lg,int) and lg >= 3, 'last_gate': lg}))"` + '; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: pass = true ONLY if the line starts with `{"qc": true`; reason = that line.',
  { label: 'hunt-gate-done', phase: 'Bug Hunt', agentType: 'general-purpose', schema: VERDICT_SCHEMA })
if (huntGateDone && huntGateDone.pass === true) log('Bug hunt skipped: Gate 3 is finalized (last_gate >= 3), the only gate it feeds')
else {
log('Adversarial bug hunt (hunt_bugs.md): targets → scout → hunters → refute+confirm → record → resolve')
// A workflow agent() child has no Agent tool, so one agent told to "spawn hunters" hunted and
// verified alone (measured: 0 sub-agents in a real P4). The fan-out lives here instead.
const HUNT_LENSES = {"correctness": "Business logic errors, boundary conditions, null/empty handling, off-by-one, type mismatches, incorrect assumptions about input data.", "concurrency": "Race conditions, thread safety, async/await issues, shared mutable state, lock ordering, ordering of side effects, lifecycle of long-lived objects across awaits.", "resilience": "Error handling gaps, missing timeouts, broken fallbacks, resource leaks (files/sockets/connections/child procs), partial-failure handling, error swallowing, NFR compliance for degraded modes.", "general": "Any concrete, reachable bug — wrong return type, broken validation, dead branch, leaked resource, missing rollback, incorrect status code, log/PII leak, input size limit (DoS), wrong default. Skip stylistic nits and hypotheticals."}
const htRc = await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-targets --project ' + REPO + '; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
  { label: 'hunt-targets', phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA },
)
if (htRc === null || htRc === undefined || typeof htRc !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-targets gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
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
const huntCur = await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-current --project ' + REPO + '; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
  { label: 'hunt-current', phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA },
)
if (huntCur === null || huntCur === undefined || typeof huntCur !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-current gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
if (!(huntCur && (huntCur.rc === 0 || huntCur.rc === 1))) return halt('bug-hunt', { error: 'bug-hunt-current was not relayed', owner: 'infra', got: huntCur })
if (huntCur.rc === 0) log('  recorded hunt is current — not re-hunted')
if (huntCur.rc === 1) {
const huntPairs = []
for (const m of huntTargets.high_risk) for (const k of ['correctness', 'concurrency', 'resilience']) huntPairs.push({ kind: 'lens', lens: k, name: m.name, path: m.path, note: (m.reasons || []).join('; ') })
for (const m of huntTargets.standard) huntPairs.push({ kind: 'lens', lens: 'general', name: m.name, path: m.path, note: m.survivors ? m.survivors + ' mutation survivor(s) — prioritise their functions' : '' })
for (const t of (huntTargets.threat_model || [])) if (t.path) huntPairs.push({ kind: 'threat', lens: 'threat-model', name: t.threat_id, path: t.path, threat: t })
log('  ' + huntPairs.length + ' hunters (' + huntTargets.high_risk.length + ' high-risk x3, ' + huntTargets.standard.length + ' standard x1, ' + (huntTargets.threat_model || []).filter((t) => t.path).length + ' threats)')
// Each pair is checkpointed as soon as it is judged, so a run that dies keeps what it finished.
const huntListed = await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-pairs --project ' + REPO + ' --json; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; pairs copied verbatim from the JSON line before it.',
  { label: 'hunt-pairs', phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_PAIRS_SCHEMA })
if (huntListed === null || huntListed === undefined || typeof huntListed !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-pairs gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
const huntDone = (huntListed && huntListed.rc === 0 && Array.isArray(huntListed.pairs) && huntListed.pairs.length === huntPairs.length
  && huntListed.pairs.every((q, i) => q && q.i === i && q.path === huntPairs[i].path && q.lens === huntPairs[i].lens && typeof q.key === 'string')) ? huntListed.pairs : null
if (!huntDone) return halt('bug-hunt', { error: 'bug-hunt-pairs was not relayed intact', owner: 'infra' })
const huntTodo = huntPairs.map((_, i) => i).filter((i) => huntDone[i].done !== true)
log('  ' + (huntPairs.length - huntTodo.length) + '/' + huntPairs.length + ' pair(s) checkpointed; hunting ' + huntTodo.length)
const huntScout = huntTodo.length === 0 ? 'nothing left to hunt' : await dispatch(
  'YOU ARE THE CRG SCOUT for an adversarial bug hunt (hunt_bugs.md Phase 1). REPO: ' + REPO + '\n'
  + 'Targets: ' + REPO + '/.methodology/bug_hunt_targets.json (read it). For each target call CRG get_review_context (include_source, max_depth=2); for high_risk also tests_for / callers_of on key functions; then list_flows. Mark mutation-survivor functions and each threat owner module PRIORITY.\n'
  + 'Output markdown, at most 5000 words: per module key functions @line, callers, test coverage, suspicious patterns, PRIORITY marks; top flows. READ ONLY.',
  { label: 'hunt-scout', phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL },
)
if (huntScout === null || huntScout === undefined || huntScout === '' || typeof huntScout !== 'string') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-scout gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
if (huntTodo.length && (typeof huntScout !== 'string' || huntScout.length < 50)) return halt('bug-hunt', { error: 'CRG scout returned nothing', owner: 'infra' })
// hunt_bugs.md's rubric: raters without it called wrong results returned to callers medium.
const HUNT_RUBRIC = "SEVERITY RUBRIC (decide by it, not by feel):\n- **critical**:資料遺失/錯誤結果回傳給呼叫者、功能整體不可達(死碼路徑)、\n  吞掉 CancelledError/SystemExit 級別的控制流破壞\n- **high**:可達的 hang/leak/race(生產事故級)、安全邊界缺失\n- **medium**:特定條件下的錯誤行為、可恢復的資源問題\n- **low**:防禦性缺失、文案/警告一致性\n"
const huntPrompt = (p) => (p.kind === 'threat'
  ? 'YOU ARE A THREAT-MODEL HUNTER (hunt_bugs.md). Declared threat ' + p.threat.threat_id + ' (' + p.threat.category + '): ' + p.threat.description + '\nDeclared mitigation: ' + p.threat.mitigation + '\nOwner file: ' + REPO + '/' + p.path + '\n'
    + 'Try to carry out the attack against the code as written. Decide whether the declared mitigation actually blocks it (not merely whether defensive-looking code exists). Report one row: attack_vector, attempted_exploit, mitigation_effective, evidence (file:line), plus the finding fields (severity by the rubric if the mitigation fails, else low).\n'
  : 'YOU ARE A BUG HUNTER, LENS=' + p.lens + ' (hunt_bugs.md Phase 2). LENS FOCUS: ' + HUNT_LENSES[p.lens] + '\nTARGET: ' + REPO + '/' + p.path + (p.note ? '\nNOTE: ' + p.note : '') + '\n'
    + 'Read the target fully; use CRG callers_of/callees_of/tests_for. Report only bugs reachable on the current code path with a concrete failure scenario; no style nits, no hypotheticals, nothing static preflight already blocks. An empty findings list is a valid result.\n')
  + HUNT_RUBRIC + 'Each finding: module, lens, severity (by the rubric), title, description, file (relative to REPO, as in TARGET), line_start, line_end, code_snippet (<=8 verbatim lines), reasoning (cite the proving line + trigger), suggested_fix, confidence. READ ONLY — edit nothing.\n\nSCOUT CONTEXT:\n' + huntScout
const huntHunt = async (p, i, sfx) => await dispatch(huntPrompt(p), { label: 'hunt-' + i + '-' + p.lens + sfx, phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL, schema: p.kind === 'threat' ? THREAT_HUNT_SCHEMA : HUNT_RESULT_SCHEMA })
const huntVerify = async (f, i, j, role, sfx) => await dispatch(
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
  const r = await dispatch(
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
if (huntHeard === null || huntHeard === undefined || typeof huntHeard !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: '' + huntSilentN + ' bug-hunt agent(s) gave no reply after a retry (session/rate limit or terminal API error). Judged pairs are checkpointed; relaunch after the quota resets.' }
}
if (huntUnsaved.length) return halt('bug-hunt', { error: huntUnsaved.length + ' judged pair(s) were not checkpointed as dispatched — ' + huntUnsaved.slice(0, 5).map((i) => huntPairs[i].lens + ':' + huntPairs[i].path).join(', '), owner: 'infra' })
const huntNew = huntRows.flat()
const huntPrior = huntDone.filter((q) => q.done === true)
const huntTotal = huntNew.length + huntPrior.reduce((n, q) => n + q.findings, 0)
const huntConfirmed = huntNew.filter((r) => r.confirmed).length + huntPrior.reduce((n, q) => n + q.confirmed, 0)
log('  hunt: ' + huntTotal + ' finding(s), ' + huntConfirmed + ' confirmed by adversarial verify')
const huntRec = await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py record-bug-hunt --project ' + REPO + ' --assemble-pairs --lenses threat-model,correctness,concurrency,resilience,general; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; findings and confirmed from its RECORDED line (0 and 0 if there is none).',
  { label: 'hunt-record-assemble', phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_RECORD_SCHEMA },
)
if (huntRec === null || huntRec === undefined || typeof huntRec !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-record-assemble gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
if (!(huntRec && huntRec.rc === 0 && huntRec.findings === huntTotal && huntRec.confirmed === huntConfirmed)) {
  return halt('bug-hunt', { error: 'record-bug-hunt did not assemble the hunt as dispatched (expected ' + huntTotal + ' findings / ' + huntConfirmed + ' confirmed)', owner: 'infra', got: huntRec })
}
}
// Round 115 站2: when the resolver is done is Gate 3's own rule (`bug-hunt-pending`), not the
// resolver's `pass`; a refutation of a confirmed finding is judged by two fresh verifiers, not
// accepted from the party that wrote the code (a confirmed CRITICAL was once refuted in prose).
const huntPendingNow = async (tag) => await dispatch(
  'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py bug-hunt-pending --project ' + REPO + ' --json; echo RC=$?`\n'
  + 'Report via the StructuredOutput tool: rc from the RC= line; test_dir and pending copied verbatim from the JSON line before it.',
  { label: 'hunt-pending-' + tag, phase: 'Bug Hunt', agentType: 'general-purpose', schema: HUNT_PENDING_SCHEMA })
const huntPendingOk = (r) => !!(r && Array.isArray(r.pending) && typeof r.test_dir === 'string' && r.rc === (r.pending.length ? 1 : 0))
const huntAdjudicate = async (p, r, n, k) => await dispatch(
  'Two independent verifiers CONFIRMED this bug finding; the resolver, who wrote the code, now says it is NOT a defect. Decide whether that refutation holds against the code as written (hunt_bugs.md Phase 3). upheld=true ONLY if it proves the finding is not a defect — a guard the finding missed, an unreachable path — citing file:line. A refutation that concedes a requirement is unmet, calls the behaviour intended because a test asserts it, or defers the fix is NOT upheld: a test asserting a behaviour is not evidence the behaviour is right; only the requirement (SPEC.md / SRS.md) and the code decide.\n'
  + 'REPO: ' + REPO + '\nFINDING AND REFUTATION:\n' + JSON.stringify(p) + '\nREAD ONLY.',
  { label: 'hunt-adj-' + r + '-' + n + '-' + k, phase: 'Bug Hunt', agentType: 'Explore', model: HUNT_MODEL, schema: ADJUDICATE_SCHEMA })
// What still blocks is read from the report on disk (bug-hunt-pending), on a fresh hunt and on a
// reused one alike — right after recording it is exactly the confirmed critical/high, all open.
let huntPending = await huntPendingNow('0')
if (huntPending === null || huntPending === undefined || typeof huntPending !== 'object') {
  log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-pending gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
}
if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
if (huntPending.pending.length === 0) {
  log('  no confirmed critical/high finding pending')
} else {
  const huntTestDir = huntPending.test_dir
  let huntAsk = huntPending.pending.map((p) => ({ id: p.id }))
  for (let r = 1; r <= 2 && huntAsk.length; r++) {
    await dispatch(
      'YOU ARE THE BUG-HUNT RESOLVER (Step 4b, before Gate 3), ROUND ' + r + '. REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + 'Gate 3 adversarial_review BLOCKS on these confirmed critical/high findings in .methodology/bug_hunt_report.json:\n' + JSON.stringify(huntAsk) + '\n'
      + 'For EACH set resolution.status:\n- resolved: write a repro test under ' + huntTestDir + '/ that RED-fails on the bug, apply the minimal source fix, confirm GREEN, and commit BOTH in ONE commit `fix(<module>): <title>`; record fix_commit (that SHA) and repro_test (its path). Gate 3 checks that this commit changes the finding\'s file and the repro.\n'
      + '- refuted: only if the finding is not a defect in the code as written; record refute_evidence citing the guard with exact file:line. Two independent verifiers judge it: one that concedes a requirement is unmet, rests on a test asserting the behaviour, or defers the fix is rejected. A finding listed with a rejected adjudication must be resolved, or refuted with new evidence.\n'
      + 'Edit only those findings\' resolution fields in the report; never change confirmed, severity or the verify evidence.\n\n'
      + 'SCOPE RULES:\n- DO NOT run run-gate (Gate 3) / advance-phase / push-milestone / adjudicate-bug-hunt.\n- DO NOT modify harness/ (HR-17).\n- ONLY the fixes, repro tests and resolution fields for the findings named above.',
      { label: 'hunt-resolve-r' + r, phase: 'Bug Hunt', agentType: 'general-purpose', model: HUNT_MODEL },
    )
    huntPending = await huntPendingNow(r + 'a')
    if (huntPending === null || huntPending === undefined || typeof huntPending !== 'object') {
      log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
      return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-pending gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
    }
    if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
    const huntToJudge = huntPending.pending.filter((p) => p.needs_adjudication === true)
    for (let n = 0; n < huntToJudge.length; n++) {
      const p = huntToJudge[n]
      const vs = await __fanout(() => parallel(['a', 'b'].map((k) => () => huntAdjudicate(p, r, n, k))))
      const huntAdjHeard = vs[0] && vs[1] ? vs : null
      if (huntAdjHeard === null || huntAdjHeard === undefined || typeof huntAdjHeard !== 'object') {
        log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
        return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'an adjudicator for ' + p.id + ' gave no reply (session/rate limit or terminal API error); relaunch after the quota resets.' }
      }
      const upheld = vs.every((v) => v.upheld === true && huntCited({ evidence: v.evidence, refutation_attempt: '' }))
      const entry = { id: p.id, verdict: upheld ? 'upheld' : 'rejected', evidence: vs.map((v) => String(v.evidence)) }
      const rec = await dispatch(
        'Write the JSON between the markers to ' + REPO + '/.sessi-work/bug_hunt/adj-' + r + '-' + n + '.json with the Write tool, byte for byte. Then run via Bash: `' + PY + ' ' + REPO + '/harness_cli.py adjudicate-bug-hunt --project ' + REPO + ' --from ' + REPO + '/.sessi-work/bug_hunt/adj-' + r + '-' + n + '.json; echo RC=$?`\n'
        + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.\n<<<JSON\n' + JSON.stringify(entry) + '\nJSON>>>',
        { label: 'hunt-adj-record-' + r + '-' + n, phase: 'Bug Hunt', agentType: 'general-purpose', schema: RC_SCHEMA })
      if (rec === null || rec === undefined || typeof rec !== 'object') {
        log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
        return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-adj-record gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
      }
      if (!(rec && rec.rc === 0)) return halt('bug-hunt', { error: 'adjudicate-bug-hunt did not record the verdict on ' + p.id, owner: 'infra', rc: rec ? rec.rc : null })
    }
    if (huntToJudge.length) {
      huntPending = await huntPendingNow(r + 'b')
      if (huntPending === null || huntPending === undefined || typeof huntPending !== 'object') {
        log('  bug-hunt agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
        return { session_limit_blocked: true, phase: 4, step: 'bug-hunt', message: 'hunt-pending gave no reply (session/rate limit or API error); relaunch after the quota resets.' }
      }
      if (!huntPendingOk(huntPending)) return halt('bug-hunt', { error: 'bug-hunt-pending was not relayed intact', owner: 'infra', got: huntPending })
    }
    huntAsk = huntPending.pending
  }
  if (huntAsk.length) {
    return halt('bug-hunt', { error: huntAsk.length + ' confirmed critical/high bug-hunt finding(s) still block Gate 3 after two resolver rounds: ' + huntAsk.map((p) => p.id + ' (' + p.status + ')').join(', '), owner: 'project' })
  }
}
// After the resolver, so it states each finding's final status.
await dispatch(
  'Write a concise markdown bug report in Traditional Chinese at ' + REPO + '/03-development/.audit/bug-report-hunt.md from ' + REPO + '/.methodology/bug_hunt_report.json (read it): summary table (module x severity), confirmed bugs by severity (location, problem, evidence, fix, and the resolution status recorded in the report), refuted findings (one line each), fix priority, method. Cite file:line; at most 2000 words. Edit nothing else.',
  { label: 'hunt-report-md', phase: 'Bug Hunt', agentType: 'general-purpose' },
)
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Artifacts Commit
// ══════════════════════════════════════════════════════════════════════════

phase('Artifacts Commit')
log('Committing phase-4 artifacts (explicit paths) so a verify-handoff FAIL exit leaves a clean tree')
await dispatch(
  'Run ONE bash command and report its stdout/stderr:\n'
  + '`git -C ' + REPO + ' add 04-testing .methodology/bug_hunt_report.json .methodology/bug_hunt_targets.json .methodology/decision_logs && git -C ' + REPO + ' commit -m "chore(p4): test-plan + coverage + bug-hunt artifacts" || true`\n\n'
  + 'Report: the verbatim stdout/stderr of that command. "nothing to commit" is a valid outcome.\n\n'
  + 'SCOPE RULES:\n- DO NOT run any code, tests, gates, or phase transitions.\n- DO NOT stage any path other than the 4 listed above.\n- ONLY the git command above.',
  { label: 'artifacts-commit', phase: 'Artifacts Commit', agentType: 'general-purpose' },
)


// ══════════════════════════════════════════════════════════════════════════
// Phase: Gate 3
// ══════════════════════════════════════════════════════════════════════════

phase('Gate 3')
log('Gate 3 exit (composite ≥80, 17 dims: 13 self-scored + mutation_testing/architecture/traceability/adversarial_review framework-owned)')
let gate3Pass = false, gate3Report = '', gate3Blocked = false
// Gate 3 pre-flight GUARD: only state.json.last_gate >= 3 proves this gate was
// truly finalized (SSI dims passed AND Phase Truth passed) — see harness_cli.py finalize-gate.
{
  const _precheckCmd = `${PY} -c "import json; lg=json.load(open('${REPO}/.methodology/state.json')).get('last_gate'); print(json.dumps({'qc': isinstance(lg,int) and lg >= 3, 'last_gate': lg}))"`
  try {
    const _preVerdict = await dispatch(
      'Run EXACTLY this command via the Bash tool:\n`' + _precheckCmd + '; echo RC=$?`\n'
      + 'Then report via the StructuredOutput tool: pass = true ONLY if the output line starts with `{"qc": true`; reason = the verbatim JSON line (excluding the RC= line).',
      { label: 'gate3-precheck', phase: 'Gate 3', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
    )
    if (_preVerdict && _preVerdict.pass === true) {
      gate3Pass = true
      log('  Gate 3 PRE-FLIGHT PASS — state.json last_gate >= 3 (gate truly finalized); skipping round loop')
    } else {
      log('  Gate 3 pre-flight: not yet finalized — proceeding to round loop')
    }
  } catch (e) {
    log('  Gate 3 pre-flight threw: ' + String(e.message ?? e).slice(0, 120) + ' — proceeding to round loop')
  }
}
if (!gate3Pass) for (let round = 1; round <= 3; round++) {
  log('  Gate 3 round ' + round + '/3')
  gate3Report = await dispatch(
    'YOU ARE THE GATE-3 ORCHESTRATOR (Phase 4 exit). ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '1. G3a: `' + PY + ' ' + REPO + '/harness_cli.py run-gate --gate 3 --phase 4 --project ' + REPO + '` (CRG recon runs inside automatically). Read the printed evaluation prompt.\n'
    + '2. G3b: Evaluate ALL Gate 3 dimensions inline per ' + REPO + '/harness/harness/ssi/prompts/evaluate_dimension.md. Write ' + REPO + '/.sessi-work/gate3_result.json.\n   17 dims per gate3_p4_exit.yaml: linting(90) type_safety(85) test_coverage(80) security(80) secrets_scanning(100) license_compliance(100) mutation_testing(70) integration_coverage(60) architecture(80) readability(80) error_handling(80) documentation(75) test_assertion_quality(60) performance(75) execute_verification_target(100) traceability(100) adversarial_review(100).\n   (A project\'s feature flags can remove dims; the `dimensions:` list run-gate just printed is the authoritative one.)\n   FRAMEWORK-OWNED (do NOT self-score — finalize-gate computes these and overwrites what you write): mutation_testing (mutmut), architecture (code-review-graph), traceability (harness-trace), adversarial_review (bug-hunt-report).\n   For any failing dim: fix ROOT CAUSE in code (ruff/pyright/tests/bandit/readability_v2/ast-error-handling/pytest-benchmark), re-run the tool, update score. (readability tool is `python3 -m harness.toolchains.readability_v2` — NOT `radon mi` — per phase3/4/6_plan.md v2.12.0.) A low architecture score has no waiver route (Round 38): fix the structure, or — only for a genuine CRG false positive — calibrate `crg_excludes` / `crg_cohesion_healthy` in .methodology/harness_config.json, which is committed and therefore applies to CI too.\n   mutation_testing re-run MUST be BACKGROUNDED (mutmut can take up to 3600s; a synchronous call is silently truncated at ~10min, which is exactly how a fabricated score happens):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py mutation-test-score --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/mutation_g3_r' + round + '.log 2>&1 & echo $!` — note the PID.\n   b. Poll every 15s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap 240 polls / ~60min). Past cap → `kill <PID>`, record TIMEOUT for mutation_testing — never hand-write a score.\n   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/mutation_g3_r' + round + '.log`; this already wrote ' + REPO + '/.methodology/mutation_score.json — read it back, never author it.\n'
    + '3. G3c — run BACKGROUNDED (same class of risk as GATE2\'s G2c — a single opaque Bash call with no visible output until it returns is exactly the shape the 180s stall watchdog kills):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py finalize-gate --gate 3 --phase 4 --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate3_finalize_r' + round + '.log 2>&1 & echo $!` — note the printed PID.\n   b. Poll: every 15s run `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Repeat until DONE (cap 40 polls / ~10min). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report "GATE3: TIMEOUT".\n   c. Once DONE: `cat ' + WRITE_SCOPE_TMP + '/gate3_finalize_r' + round + '.log` for the full output — identical to what a synchronous run would have printed.\n\n'
    + '4. D4 — run BACKGROUNDED (this check can exceed the Bash tool\'s ~10-min synchronous default; a truncated call must not be read as passing/excluded):\n   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold 80.0 > ' + WRITE_SCOPE_TMP + '/d4_g3_r' + round + '.log 2>&1 & echo $!` — note the PID.\n   b. Poll every 15s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap 80 polls / ~20min). Past cap → `kill <PID>`, report D4 as TIMEOUT — never invent a test\'s delivered/excluded status.\n   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/d4_g3_r' + round + '.log`. FAIL → add missing tests, re-run this backgrounded step.\n'
    + '5. CRG-ARCH: `' + PY + ' ' + REPO + '/harness_cli.py crg-arch-check --project ' + REPO + '`. CI enforces this as an absolute floor on every push, independent of the Gate 3 composite score. FAIL → the crg-arch-check output lists the low-cohesion communities / oversized functions; fix the underlying architecture issue, re-run.\n'
    + 'finalize-gate (G3c) writes HANDOVER.md + pushes on PASS. Report final line: "GATE3: PASS" (composite ≥80 AND all dims ≥ threshold AND D4 ≥80% AND CRG architecture ≥80) or "GATE3: FAIL — <failing dims>".\n\n'
    + 'SCOPE RULES:\n- DO NOT run advance-phase.\n- DO NOT edit gate3_result.json, mutation_score.json, or any evidence file to fake/reconstruct a score — fix the code, or record TIMEOUT if a backgrounded call genuinely times out.\n- DO NOT cite a framework exclusion/deferral rule you cannot point to in harness source — an uncited shortfall is real.\n- DO NOT modify harness/ (HR-17).\n- ONLY run-gate/eval/finalize/spec-coverage/crg-arch-check + code fixes.',
    { label: 'gate3-r' + round, phase: 'Gate 3', agentType: 'general-purpose' },
  )
  if (gate3Report === null || gate3Report === undefined || gate3Report === '' || typeof gate3Report !== 'string') {
    gate3Blocked = true
    log('  Gate 3 agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    break
  }
  const g3v = await dispatch(
    'Run this ONE command via the Bash tool:\n'
    + '`pip install -q code-review-graph==2.3.6 igraph==1.0.0 >/dev/null 2>&1; ' + PY + ' ' + REPO + '/harness_cli.py verify-gate --project ' + REPO + ' --gate 3 --phase 4 --spec-threshold 80.0; echo "RC=$?"`\n'
    + 'It runs all three of Gate 3\'s checks — state.json last_gate >= 3, spec-coverage, and the CRG architecture floor — and appends the verdict, with a digest of the tree it measured, to .methodology/gate_verify.jsonl. advance-phase re-derives that digest and refuses a phase whose exit gate has no matching PASS, so a verdict you did not actually produce cannot carry the phase.\n'
    + 'Then report via the StructuredOutput tool: verify_rc = the exact numeric exit code echoed on the final RC= line; detail = the command\'s last [verify-gate] line.',
    { label: 'gate3-verify-r' + round, phase: 'Gate 3', agentType: 'general-purpose', schema: GATE_VERIFY_SCHEMA },
  )
  gate3Pass = !!(g3v && g3v.verify_rc === 0)
  if (gate3Pass) { log('  Gate 3 PASS [harness-verified: verify-gate rc=0, verdict recorded in gate_verify.jsonl]'); break }
  log('  Gate 3 not yet PASS [' + (g3v ? String(g3v.detail ?? '') : 'verify agent null') + '] — retry round ' + (round + 1))
}
if (gate3Blocked) {
  return { session_limit_blocked: true, gate: 3, message: 'Agent hit session/rate limit during Gate 3 evaluation. Resume after quota reset — GUARD checks will skip completed FRs.' }
}
if (!gate3Pass) {
  log('  Gate 3 exhausted 3 rounds — writing deferred_fixes.md (write-deferred-fixes)')
  const gate3Deferred = await dispatch(
    'Run EXACTLY this via the Bash tool:\n`' + PY + ' ' + REPO + '/harness_cli.py write-deferred-fixes --project ' + REPO + ' --gate 3 --phase 4 --d4-threshold 80.0; echo RC=$?`\n'
    + 'Report via the StructuredOutput tool: rc = the exact number on the final RC= line.',
    { label: 'deferred-fixes-g3', phase: 'Gate 3', agentType: 'general-purpose', schema: RC_SCHEMA },
  )
  if (!(gate3Deferred && gate3Deferred.rc === 0)) log('  WARNING: write-deferred-fixes did not exit 0 — .methodology/deferred_fixes.md may be missing')
  return halt('gate3', { error: 'Gate 3 did not PASS in 3 rounds (HR-08); deferred_fixes.md written to .methodology/ (advance-phase exit 17 until resolved)', owner: 'project', raw: String(gate3Report ?? '').slice(-600) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Preview Next-Phase
// ══════════════════════════════════════════════════════════════════════════

phase('Preview Next-Phase')
log('preview-next-phase --phase 4 (predict Phase 5 entry-blocking findings before Push)')
const MAX_PREVIEW_FIX_ROUNDS = 3
let previewClean = false, previewReport = null, previewReason = ''
for (let round = 1; round <= MAX_PREVIEW_FIX_ROUNDS; round++) {
  previewReport = await dispatch(
    'YOU ARE THE PHASE-4 PRE-PUSH OBLIGATION CHECKER. Round ' + round + '/' + MAX_PREVIEW_FIX_ROUNDS + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Run EXACTLY: `' + PY + ' ' + REPO + '/harness_cli.py preview-next-phase --phase 4 --project ' + REPO + '`\n'
    + 'READ-ONLY — no state/HANDOVER/commit writes.\n\n'
    + 'Report via the StructuredOutput tool: pass = true ONLY if the output says "clean — no blocking obligations predicted"; reason = the verbatim output (or its obligation lines if long).',
    { label: 'preview-next-phase-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
  if (previewReport === null || previewReport === undefined) {
    return halt('preview-next-phase-unmeasured', { error: 'preview-next-phase was never read, so Phase 5 entry is unknown, not blocked', reason: 'agent returned null (skipped or terminal API error)' })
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
      'YOU ARE THE PHASE-4 PRE-PUSH OBLIGATION FIXER. Round ' + round + '.\n'
      + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + 'The following obligations were predicted to block Phase 5 entry:\n\n'
      + previewReason + '\n\n'
      + 'Each names a file/rule_id — open it, close the gap surgically. Never fabricate a case to force a citation.\n\n'
      + 'SCOPE:\n- ONLY what is named.\n- NOT harness/ (HR-17) — a framework bug: STOP, report, don\'t route around it.\n- NOT phase-transition/push/advance-phase.',
      { label: 'preview-fix-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose' },
    )
    if (fixReport === null || fixReport === undefined || fixReport === '' || typeof fixReport !== 'string') {
      log('  preview-next-phase-fix agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
      return { session_limit_blocked: true, phase: 4, step: 'preview-next-phase-fix', message: 'Agent hit session/rate limit during the pre-push obligation fixer. Resume after quota reset — state.json is untouched.' }
    }
  }
}
if (!previewClean) {
  return halt('preview-next-phase', { error: 'Phase 5 entry obligations still present after ' + MAX_PREVIEW_FIX_ROUNDS + ' round(s) — escalate to human', raw: previewReason.slice(-1200) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Advance
// ══════════════════════════════════════════════════════════════════════════

phase('Advance')
log('p4-pre-gate3 milestone + advance-phase --completed 4 (TDD-PRECHECK enforced)')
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
  { const cr = await reviewChangedDeliverables(4, { phase: 'Advance' }); if (cr && cr.halt_step) return cr }
  // Manifest integrity: enforced by advance-phase itself since Round 22 站2
  // (cli/phase_cmds.py::_advance_prechecks, exit 27 with the restore command
  // in its [BLOCKED] message). It runs first, before any other precheck, and
  // on every round because advance-phase is idempotent — same guarantee the
  // per-round dispatch here used to buy, minus the dispatch, and now covering
  // the human/CI callers this loop never could.
  advanceReport = await dispatch(
    'YOU ARE THE PHASE-4 EXIT ORCHESTRATOR. Advance to Phase 5. ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '0. GUARD — already advanced? `PHASE=$(jq -r .current_phase ' + REPO + '/.methodology/state.json 2>/dev/null); echo "current_phase=$PHASE"; [ "$PHASE" -ge 5 ]`. If Phase 5 is confirmed, report "ADVANCE: PASS (already advanced)" and stop.\n'
    + '1. RE-VERIFY GATE 3 (do this FIRST): `' + PY + ' ' + REPO + '/harness_cli.py verify-gate --project ' + REPO + ' --gate 3 --phase 4 --spec-threshold 80.0`\n   The earlier Gate 3 PASS was measured on the tree as it stood THEN; every step since has written the delivered tree, and advance-phase compares that verdict\'s digest against the tree it is about to record. This is what makes the verdict describe the tree being advanced. Non-zero exit: its [BLOCKED] line names which check regressed — fix it and re-run this step.\n'
    + '2. PUSH ⑥ p4-pre-gate3 (skip if `jq -r --arg t p4-pre-gate3 \'.last_milestone_head[$t] // empty\' ' + REPO + '/.methodology/state.json` prints a sha): `' + PY + ' ' + REPO + '/harness_cli.py push-milestone --type p4-pre-gate3 --project ' + REPO + ' --fr-ids ' + gate1Pass.join(',') + '`.\n'
    + '3. advance-phase: `' + PY + ' ' + REPO + '/harness_cli.py advance-phase --completed 4 --project ' + REPO + '`\n'
    + '   advance-phase independently re-verifies EVERYTHING before it will advance — its own output tells you exactly what is missing. If it prints "[BLOCKED] ...", that message IS the fix instruction: read it verbatim and do exactly what it says, then re-run this same advance-phase command. Do NOT guess what might be wrong — trust only what advance-phase itself reports. It is safe to re-run repeatedly within this round.\n'
    + '4. Read ' + REPO + '/.methodology/state.json; confirm current_phase = 5 (advance-phase atomically writes state.json when complete).\n\n'
    + (advanceReport ? '=== PREVIOUS ROUND REPORT ===\n' + String(advanceReport).slice(-1500) + '\n=== END ===\n' : '')
    + 'Report final line: "ADVANCE: PASS|FAIL|ESCALATE — <details>". ESCALATE = not fixable within your SCOPE RULES (harness/ defect, human decision): name it and its file; no further round runs. If still FAIL after exhausting this round\'s turn, report the LAST [BLOCKED] message verbatim so the next round starts from where this one left off. PHASE_5_PLAN: ' + REPO + '/.methodology/phase5_plan.md\n\n'
    + 'SCOPE RULES:\n- DO NOT re-do P4 testing.\n- DO NOT use --no-verify.\n- DO NOT modify harness/ (HR-17).\n- ONLY verify-gate + push-milestone p4-pre-gate3 + advance-phase + verify HANDOVER.md + the specific fixes advance-phase\'s own output asked for.\n- Any diagnostic/debug script MUST be written under .sessi-work/tmp/ (never repo root or source dirs) and self-cleaned before you exit.',
    { label: 'advance-r' + round, phase: 'Advance', agentType: 'general-purpose' },
  )
  if (advanceReport === null || advanceReport === undefined || advanceReport === '' || typeof advanceReport !== 'string') {
    log('  advance agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: 'advance', message: 'Agent hit session/rate limit during Advance. Resume after quota reset — the GUARD step skips if already advanced.' }
  }
  // AUTHORITATIVE Advance verdict: advance-phase atomically writes
  // state.json current_phase=5 on success. Read it via a schema proxy —
  // the orchestrator's prose "ADVANCE: PASS" is narrative only.
  const advVerifyCmd = PY + ' -c "import json; print(json.dumps({\'current_phase\': int(json.load(open(\'' + REPO + '/.methodology/state.json\')).get(\'current_phase\') or 0)}))"'
  const advV = await dispatch(
    'Run EXACTLY this command via the Bash tool (stdout is a single JSON line):\n`' + advVerifyCmd + '`\n'
    + 'Then report via the StructuredOutput tool: current_phase = the exact integer from that JSON.',
    { label: 'advance-verify-r' + round, phase: 'Advance', agentType: 'general-purpose', schema: PHASE_SCHEMA },
  )
  if (advV === null || advV === undefined || typeof advV !== 'object') {
    log('  advance-verify agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: 'advance-verify', message: 'Agent hit session/rate limit while reading the Advance verdict. Resume after quota reset — state.json says whether the phase advanced.' }
  }
  advancePass = !!(advV && advV.current_phase >= 5)
  if (advancePass) {
    log('  Advance PASS [harness-verified: state.json current_phase=' + advV.current_phase + ']')
    // [Phase close cleanup] advance-phase only commits its own target paths
    // (state.json, HANDOVER.md, CLAUDE.md, phase plan). Post-advance edits
    // (pragma annotations, style fixes, test additions, deleted scaffolding)
    // remain uncommitted, leaving a dirty tree for the next phase. Commit
    // everything advance-phase didn't include. This agent is SCOPED to git
    // housekeeping only — no code, no phase transitions.
    await dispatch(
      'Run ONE bash command and report its stdout/stderr:\n'
      + '`git -C ' + REPO + ' add -A && git -C ' + REPO + ' commit -m "chore: phase 4 clean-up" || true`\n\n'
      + 'Report: the verbatim stdout/stderr of that command.\n\n'
      + 'SCOPE RULES:\n- DO NOT run any code, tests, or phase transitions.\n- ONLY the git commit above.',
      { label: 'cleanup-r' + round, phase: 'Advance', agentType: 'general-purpose' },
    )
    break
  }
  if (([...String(advanceReport).matchAll(/^[\s*]*ADVANCE:\s*(PASS|FAIL|ESCALATE)/gm)].pop() || [])[1] === 'ESCALATE') {
    return halt('advance', { error: 'Advance is blocked by something outside this step\'s scope', raw: String(advanceReport).slice(-1500) })
  }
  log('  Advance not yet PASS [state.json current_phase=' + (advV ? advV.current_phase : '?') + '] — retry round ' + (round + 1))
}

if (!advancePass) {
  return halt('advance', { error: 'Advance did not PASS in ' + ADVANCE_MAX_ROUNDS + ' rounds — check HANDOVER.md + state.json + the last [BLOCKED] message below. If Phase 5 is confirmed, resume workflow to verify.', raw: String(advanceReport ?? '').slice(-600) })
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
    + 'git -C ' + REPO + ' merge-base --is-ancestor main origin/main ); echo "RC=$?"`\n'
    + 'Do not fix or push anything. Report via the StructuredOutput tool: rc = the RC= line integer.',
    { label: 'sync-verify-' + sAttempt, phase: 'Sync', agentType: 'general-purpose', schema: RC_SCHEMA },
  )
  if (syncV === null || syncV === undefined || typeof syncV !== 'object') {
    log('  sync-verify agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 4, step: 'sync-verify', message: 'Agent hit session/rate limit during Sync. state.json has already advanced; after quota reset run `git push origin main` if main is ahead of origin/main.' }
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


log('Phase 4 workflow complete. Open .methodology/phase5_plan.md to continue.')
return {
  phase_complete: true,
  phase: 4,
  fr_count: frIds.length,
  gate1_pass: gate1Pass,
  gate3_status: gate3Pass ? 'PASS' : 'unknown',
  advance_status: 'PASS',
  artifacts: ['04-testing/TEST_PLAN.md', '04-testing/TEST_RESULTS.md', '04-testing/COVERAGE_REPORT.md', '.methodology/bug_hunt_report.json', '.methodology/gate3_result.json', 'HANDOVER.md'],
  notes: 'Phase 4 complete per phase4_plan.md v2.12.0. All FRs Gate 1 PASS + bug hunt done + Gate 3 PASS. Phase 5 (Verification) ready.',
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
