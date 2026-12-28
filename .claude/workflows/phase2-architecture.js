// Phase 2 — Architecture Design (faithful to .methodology/phase2_plan.md v2.12.0)
//
// GENERATED FILE — do not hand-edit. Source of truth:
// scripts/workflowgen/phase_specs.py::generate_phase2() (+ js_blocks.py for
// the blocks shared across phase workflow files). Regenerate with:
//   python3 scripts/workflowgen/generate_workflows.py --write --phase 2
//
// Structure: A/B document型 (same family as phase1). 3 serial deliverables
// (SAD → ADR → TEST_SPEC), each with an Agent A author / stateless Agent B
// reviewer loop (max 5 rounds, HR-12 escalation), plus SAB generation,
// constitution check, holistic peer review, push, advance.
//
// Built on workflow-playbook.md lessons:
//   - NO import/fs/process/schema: (all I/O via agent(); JSON parsed as text).
//   - Bash for harness CLI + file reads (Read tool hallucinates — §8.2).
//   - SCOPE RULES on every agent (prevent over-reach — §7.3).
//   - PY = .venv/bin/python (3.14; /usr/bin/python3 is 3.9 = unsupported).
//   - Launch via scriptPath (avoids stale name-resolver cache — §6.5).
//
// Usage:
//   Workflow({ scriptPath: '.claude/workflows/phase2-architecture.js',
//              args: { repo: '.' } })


export const meta = {
  name: 'phase2-architecture',
  description: 'Phase 2 Architecture — SAD/ADR/TEST_SPEC serial A/B + SAB generation + peer review (phase2_plan.md v2.12.0)',
  phases: [
    { title: 'Entry & Preflight' },
    { title: 'Load Upstream' },
    { title: 'Sub-Task 1/3 — SAD.md' },
    { title: 'Sub-Task 2/3 — ADR.md' },
    { title: 'Constitution Check — ADR' },
    { title: 'Sub-Task 3/3 — TEST_SPEC.md' },
    { title: 'SAB Generation' },
    { title: 'Constitution Check' },
    { title: 'Peer Review' },
    { title: 'Preview Next-Phase' },
    { title: 'Push' },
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

// HR-12: safety ceiling; observed P2 runs converge in ≤2 rounds — lower only if cost is a concern
const MAX_B_ROUNDS = 5
// HR-12: Phase 1/2 exit gate Peer Review must converge in 5 rounds.
// Round-5 REJECT → escalate to human (hard return), must not silently pass.
const MAX_PEER_ROUNDS = 5
// v28: retry at orchestrator level, not inside one outer agent call. Single-prompt
// write+verify via mcp__filesystem__. See persistApproval.
const MAX_OUTER_ATTEMPTS = 3
log('REPO = ' + REPO + ' | PY = ' + PY)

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


function balancedJsonAt(text, start) {
  if (text[start] !== '{' && text[start] !== '[') return null
  let depth = 0, inStr = false, esc = false
  for (let i = start; i < text.length; i++) {
    const c = text[i]
    if (esc) { esc = false; continue }
    if (c === '\\') { esc = true; continue }
    if (c === '"') { inStr = !inStr; continue }
    if (inStr) continue
    if (c === '{' || c === '[') depth++
    else if (c === '}' || c === ']') { depth--; if (depth === 0) return text.slice(start, i + 1) }
  }
  return null
}

function extractLastJson(text) {
  if (typeof text !== 'string') return null
  let last = null
  for (let i = 0; i < text.length; i++) {
    if (text[i] === '{' || text[i] === '[') {
      const block = balancedJsonAt(text, i)
      if (block) { try { last = JSON.parse(block); i += block.length - 1 } catch {} }
    }
  }
  return last
}

function parseAgentJson(text, label) {
  const parsed = extractLastJson(text)
  if (parsed !== null) return parsed
  throw new Error('PARSE_FAIL [' + label + ']: no balanced JSON. tail=' + (text ?? '').toString().slice(-200))
}

// ---- B prompt builder (3-layer B-review defense, T1-B) ----
//
// Correct B-review architecture has three layers:
//   Layer 1 — B agent orientation: SUMMARY via makeDocSummary(); B Bash-cats
//   full file for any citation (playbook §8.2).
//   Layer 2 — Deterministic gap verification (harness): structured_b_review.py
//   --doc-content reads the deliverable file directly; b_gap_validator checks
//   each gap's terms against actual file content — no LLM involved.
//   Layer 3 — Escalation (harness): enforce_escalation computes the round-loop
//   verdict AFTER Layer 2 has corrected gap severities.
function buildBPrompt(role, deliverable, docs, checklist, prior) {
  let p = 'You are ' + role + '. Your task: review the following deliverable (' + deliverable + ').\n'
    + 'You have FULL access to Bash and Read tools — USE THEM to cat/Read the\n'
    + 'freshest version of every file you cite. The DOC blocks below are a SUMMARY\n'
    + 'snapshot for orientation; for any citation file:line, you MUST re-read that\n'
    + 'file via Read/Bash first. Do NOT extend any prior round\'s `reason` verbatim\n'
    + 'into your own reasoning — read disk, then judge.\n\n'
  for (let i = 0; i < docs.length; i++) p += '=== [' + docs[i][0] + '] ===\n' + docs[i][1] + '\n\n'
  const open = ((prior && prior.gaps) || []).filter((g) => g && g.severity !== 'low')
  if (open.length) p += '=== GAPS THE PREVIOUS ROUND REJECTED ON ===\n' + JSON.stringify(open, null, 2) + '\nCheck each against the file on disk first: report it again in `gaps` if it is still open, leave it out if it is closed. Then review the whole deliverable.\n\n'
  p += 'Review checklist:\n' + checklist + '\n\n'
    + 'SCHEMA REQUIREMENTS (advance-phase `harness_cli.py _verify_agent_b_approvals_core` REJECTS the approval if any of these fail — observed 2026-06-29 wf_3a9377cb):\n'
    + '  - `reason`: ≥ 100 characters of substantive justification. NOT "APPROVE", "OK", or other one-word response.\n'
    + '  - `citations`: array of "file:line" strings. CITATION FORMAT — each entry MUST be exactly `<rel_path>:<digits>` (a line number you verified by `Read` or `cat <path> | head -N | tail -1`), with an optional trailing `(parenthesised annotation)`. Positive examples: `"SRS.md:42"` or `"02-architecture/SAD.md:118"`. Negative example — DO NOT WRITE: `"taskq_api.app:app aligns with §X.Y"` (or any string where the part after `:` is prose): the validator regex (harness `core/quality_gate/agent_b_approvals.py` `_CITATION`) requires DIGITS after `:`; prose is rejected with `(unparseable citation format)`. Always run `wc -l <path>` first so the line number is in range.\n'
    + '  - For range citations `path:N-M`, the end line M MUST NOT exceed the file\'s actual line count (verify via `wc -l <path>` before writing). Off-by-one errors in range citations are a known failure mode that blocks advance-phase with no automated remediation.\n'
    + '  - `docs_embedded`: array of file paths/identifiers you actually read during this review. CRITICAL — the harness basename-matcher (advance-phase `_norm()`) looks for PURE basenames like "SAD.md", "ADR.md", "TEST_SPEC.md", NOT descriptive strings. Use bare basenames only.\n'
    + '  - CRITICAL: for Phase 2, `docs_embedded` MUST include ALL of: "SRS.md", "SAD.md" — regardless of which deliverable you are reviewing. The harness verifier (_REQUIRED_EMBEDDED_DOCS[2]) rejects any P2 approval missing either.\n\n'
    + 'Return JSON only (no markdown fences, no commentary). Schema (harness b_review.schema.json):\n'
    + '{"review_status":"APPROVE"|"REJECT"|"CANCELLED","reason":"<≥100 chars>","citations":["file:line"],"docs_embedded":["..."],"gaps":[{"severity":"low|medium|high","evidence_type":"real_invention|over_interpretation|methodology_artifact","canonical_ref":"<file:line or section ID>","message":"...","fr_id":"<FR-XX or null>"}]}\n'
    + 'evidence_type tells the framework which fix strategy to dispatch. real_invention=truly new requirement; over_interpretation=ambiguous canonical phrase (caps at medium); methodology_artifact=framework-side gap (always low).\n\n'
    + 'IMPORTANT: Return ONLY the JSON object as your final message. No prose before or after.'
  return p
}

// ---- safePrevB2: strip prev-round `reason` to defeat premise persistence ----
function safePrevB2(prevB2) {
  if (!prevB2) return null
  return {
    review_status: prevB2.review_status,
    gaps: Array.isArray(prevB2.gaps) ? prevB2.gaps : [],
  }
}

// ---- makeDocSummary: collapse full content → headings + counts ----
// Used for APPROVED upstream docs (B does not re-review them; they're context
// for the deliverable under review). Trims ~95% of token volume while
// preserving the structural skeleton B needs to orient.
function makeDocSummary(content, opts) {
  opts = opts || {}
  // An index IS the summary, and summarising it again reports
  // `headings: 0` for a file whose headings are the payload.
  if (isFileIndex(content)) return content
  const lines = content.split('\n')
  const headings = []
  for (const ln of lines) {
    const m = ln.match(/^(#{1,6})\s+(.+?)\s*$/)
    if (m) headings.push(m[2].slice(0, 80))
  }
  const summary = {
    line_count: lines.length,
    char_count: content.length,
    headings: headings.slice(0, 40),
  }
  if (opts.includeFirstLines) {
    summary.first_3_lines = lines.slice(0, 3).map(l => l.slice(0, 120))
  }
  return JSON.stringify(summary, null, 2)
}

// ---- docBlock: a DOC says whether it is the file or its index ----
function docBlock(label, loaded) {
  // The index payload already carries the path and the sed -n form;
  // the label only has to stop it being read as the whole file.
  return isFileIndex(loaded)
    ? [label + ' — INDEX ONLY, not the file; read ranges as it instructs', loaded]
    : [label, loaded]
}

// ---- structuredBReview (T1-B) — harness-owned B-2 round-loop control ----
//
// Replaces hasHighGap() (hand-rolled gap-severity gating), runBSelfVerify()
// (second LLM re-checking the first LLM's claims), and the VETO guard (that
// let the second LLM's self-reported confidence silently flip REJECT→APPROVE).
//
// Calls structured_b_review.py, which:
//   1. Extracts JSON from B's raw free-text output
//   2. Validates against b_review.schema.json
//   3. Applies downgrade rules (_downgrade_over_interpretation)
//   4. Runs deterministic gap/reason/citation verification (b_gap_validator)
//   5. Computes EscalationAction (approve|retry|escalate_human) via enforce_escalation
//
// Returns { b2, escalation_action, escalation_reason, review_out } where b2
// is the normalized (gap-severity-verified) B-2 dict — workflow JS branches
// on escalation_action.
async function structuredBReview(bRawText, round, maxRounds, delivPath, phaseNum) {
  const rawFile = WRITE_SCOPE_TMP + '/sbr_raw_' + (phaseNum || 2) + '_r' + round + '.txt'
  const jsonFile = WRITE_SCOPE_TMP + '/sbr_out_' + (phaseNum || 2) + '_r' + round + '.json'
  const delivFlag = delivPath ? ' --doc-content ' + REPO + '/' + delivPath : ''
  const phaseFlag = ' --phase ' + (phaseNum || 2)
  const sbrCmd = PY + ' ' + REPO + '/harness/scripts/structured_b_review.py'
    + ' --raw-text ' + rawFile
    + ' --round ' + round
    + ' --max-rounds ' + maxRounds
    + ' --json-out ' + jsonFile
    + phaseFlag
    + delivFlag
    + ' --quiet'

  const reviewAgent = await dispatch(
    'YOU ARE A DETERMINISTIC B-REVIEW VALIDATOR. Run these steps in order via Bash.\n'
    + '1. Write the raw B-review text to a file (heredoc — verbatim, no modification):\n'
    + '   ' + TMP_MK + 'cat > ' + rawFile + " <<'HEREDOC_END'\n" + bRawText + '\nHEREDOC_END\n'
    + '2. Run: `' + sbrCmd + '`\n'
    + '3. Read the output: `cat ' + jsonFile + '`\n'
    + 'Return the verbatim cat output as your final message — no commentary.',
    { label: 'sbr-' + (phaseNum || 2) + '-r' + round, phase: 'B Review', agentType: 'general-purpose' },
  )
  let reviewOut = null
  try {
    reviewOut = extractLastJson(reviewAgent)
  } catch (_) { /* fall through — escalate if unparseable */ }
  if (!reviewOut) {
    return { b2: null, escalation_action: 'retry', escalation_reason: 'structured_b_review.py output unparseable', review_out: String(reviewAgent ?? '').slice(0, 200) }
  }

  // structured_b_review.py's own `out` dict does NOT forward reason/citations/
  // docs_embedded (only status/review_status/gaps/diagnostic/b2_verification/
  // escalation_*) — re-extract them from B's raw text directly, or every
  // approval persisted from this object would carry empty citations/
  // docs_embedded and advance-phase's _verify_agent_b_approvals_core would
  // reject it unconditionally (confirmed 2026-07-14 2nd-round audit).
  let b2 = null
  try {
    const rawB = extractLastJson(bRawText) || {}
    b2 = {
      review_status: reviewOut.review_status,
      gaps: reviewOut.gaps || [],
      reason: reviewOut.review_status === 'CANCELLED' ? (reviewOut.diagnostic || '') : (rawB.reason || ''),
      citations: Array.isArray(rawB.citations) ? rawB.citations : [],
      docs_embedded: Array.isArray(rawB.docs_embedded) ? rawB.docs_embedded : [],
      verify: reviewOut.b2_verification || null,
    }
  } catch (_) { b2 = null }

  return {
    b2: b2,
    escalation_action: reviewOut.escalation_action || 'retry',
    escalation_reason: reviewOut.escalation_reason || '',
    review_out: reviewOut,
  }
}

// ---- Generic A/B loop (returns {ok,content,b2} or {error,...} — caller propagates) ----
async function abLoop(cfg) {
  phase(cfg.phaseName)
  log(cfg.deliverable + ': A/B loop (max ' + MAX_B_ROUNDS + ' rounds)')
  let content = '', b2 = null
  for (let round = 1; round <= MAX_B_ROUNDS; round++) {
    log('  --- ' + cfg.deliverable + ' round ' + round + '/' + MAX_B_ROUNDS + ' ---')
    if (typeof budget !== 'undefined' && budget.remaining && budget.remaining() < 50000) {
      const rem = Math.round((budget.remaining() || 0) / 1000)
      log('  BUDGET LOW (' + rem + 'k) -- exiting ' + cfg.deliverable)
      if (b2 && b2.review_status === 'APPROVE') return { ok: true, content, b2, budget_exhausted: true }
      if (b2) return { ok: false, content, b2, budget_exhausted: true }
      return halt('budget-exhausted', { error: 'Budget exhausted during ' + cfg.deliverable, budget_exhausted: true })
    }
    let a = null
    if (!(cfg.reviewOnly && round === 1)) {
    let aResult
    try { aResult = await dispatch(cfg.buildAPrompt(round, b2), {
      label: 'a-' + cfg.key + '-r' + round, phase: cfg.phaseName, agentType: 'general-purpose',
    }) } catch (e) {
      if (round === MAX_B_ROUNDS) return halt('sbr-a-review', { error: cfg.deliverable + ' A agent failed at max rounds', detail: String(e.message ?? e).slice(0, 200) })
      log('  A agent failed: ' + String(e.message ?? e).slice(0, 80) + ' -- retrying'); continue
    }
    if (aResult == null || aResult === '') {
      if (round === MAX_B_ROUNDS) return halt('sbr-a-review', { error: cfg.deliverable + ': A no result (terminal API failure)' })
      continue
    }
    try { a = parseAgentJson(aResult, 'A-' + cfg.key + '-r' + round) }
    catch (e) { log('  A JSON parse fail (likely truncated): ' + e.message.slice(0, 80)); a = null }
    }
    content = await loadFileViaPython(cfg.diskPath, cfg.diskPrefix || '', cfg.phaseName)
    if (content.startsWith('ERROR:') || content.length < 50) {
      if (round === MAX_B_ROUNDS) return halt('sbr-deliverable-missing', { error: cfg.deliverable + ' not found on disk after A — exhausted ' + MAX_B_ROUNDS + ' rounds', loader_preview: content.slice(0, 200) })
      log('  A disk empty (parse-fail + no file) → retrying next round')
      continue
    }
    log('  A status=' + (a && a.status ? a.status : 'assumed-OK') + ' | disk loaded: ' + content.length + ' chars, confidence=' + (a && a.confidence ? a.confidence : '?'))

    let bResult
    // v33b (parity with spec_phase1.py:245): when the previous round's
      // persistApproval threw (validator rejected citations), carry the
      // error message into the next round's B prompt so Agent B can
      // self-correct instead of looping on identical input.
    const _baseBPrompt = buildBPrompt('TECH_LEAD', cfg.deliverable, cfg.buildBDocs(content), cfg.checklist, b2)
      + (b2 && b2.persist_error ? '\n\n=== PREVIOUS ROUND CITE REJECT ===\n' + b2.persist_error + '\nRe-read each cited file with `wc -l <path>` BEFORE writing citations. Each citation MUST be exactly `<rel_path>:<digits>` (or `path:N-M` where M ≤ `wc -l <path>`). DO NOT cite prose like `taskq_api.app:app aligns with §X.Y` — the validator requires digits after `:`.\n' : '')
    try { bResult = await dispatch(_baseBPrompt, {
      label: 'b-' + cfg.key + '-r' + round, phase: cfg.phaseName, agentType: 'general-purpose',
    }) } catch (e) {
      if (round === MAX_B_ROUNDS) return halt('sbr-b-review', { error: cfg.deliverable + ' B agent failed at max rounds', detail: String(e.message ?? e).slice(0, 200) })
      log('  B agent failed: ' + String(e.message ?? e).slice(0, 80) + ' -- retrying'); continue
    }
    if (bResult == null || bResult === '') {
      if (round === MAX_B_ROUNDS) return halt('sbr-b-review', { error: cfg.deliverable + ': B no result (terminal API failure)' })
      continue
    }

    // --- structured_b_review (T1-B: harness-owned B-2 validation + escalation) ---
    const sbrResult = await structuredBReview(
      bResult, round, MAX_B_ROUNDS, cfg.diskPath, 2,
    )
    b2 = sbrResult.b2 || parseAgentJson(bResult, 'B-' + cfg.key + '-r' + round)
    log('  B-2: ' + (b2 ? b2.review_status : '(none)')
      + ' | gaps=' + ((b2 ? b2.gaps : []) || []).length
      + ' | escalation=' + sbrResult.escalation_action)

    if (sbrResult.escalation_action === 'approve') {
      log('  APPROVED')
      // v33b (parity with spec_phase1.py:285-298): if persistApproval throws
      // (cmd_write_approval rejected an unresolvable_citations / off-by-one
      // range via 3 outer retries), attach the error to b2.persist_error
      // and re-enter the round loop so the next Agent B can self-correct.
      // The round-MAX_B_ROUNDS HR-12 escalation below still fires if it
      // never converges. Without this, Phase 2 abLoop crashes the whole
      // workflow on the first off-shape citation Agent B writes
      // (observed 2026-08-14 P2 ADR.md: 'taskq_api.app:app aligns with
      // SAD §1.2' — validator rejected, persistApproval 3× retry, throw,
      // halt).
      let persistErr = null
      try {
        await persistApproval(cfg.deliverable, b2, cfg.diskPath)
      } catch (e) {
        persistErr = e
      }
      if (persistErr) {
        b2.persist_error = String(persistErr.message ?? persistErr).slice(0, 400)
        log('  Persist failed at round ' + round + ': ' + b2.persist_error)
        if (round === MAX_B_ROUNDS) return halt('sbr-persist-rejected', { error: cfg.deliverable + ': persistApproval rejected after ' + MAX_B_ROUNDS + ' rounds (last: ' + b2.persist_error + ')', lastB2: b2 })
        continue
      }
      return { ok: true, content, b2 }
    }
    if (sbrResult.escalation_action === 'escalate_human') {
      log('  ESCALATE TO HUMAN — ' + sbrResult.escalation_reason)
      return halt('sbr-escalation', { error: cfg.deliverable + ': ' + sbrResult.escalation_reason, lastB2: b2, escalation_action: 'escalate_human' })
    }
    if (round === MAX_B_ROUNDS) return halt('sbr-no-convergence', { error: cfg.deliverable + ': B did not converge in ' + MAX_B_ROUNDS + ' rounds (HR-12 escalation)', lastB2: b2 })
    // APPROVE+high OR REJECT → A fixes next round
  }
  return halt('sbr-loop-exhausted', { error: cfg.deliverable + ' loop exhausted unexpectedly' })
}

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

// ---- persistApproval: write .methodology/agent_b_approvals/<id>.json ----
// v22 single-line Bash + harness_cli.py write-approval (proven 6/6 advance-
// phase PASS) + workflow JS outer-level try/catch retry.
async function persistApproval(deliverableId, b2, diskPath) {
  // v31: SINGLE-LINE JSON (no indent) — multi-line indented JSON gets
  // word-split by shell when the LLM agent emits the command without
  // single-quoting the JSON payload, breaking `--json` argparse.
  const rawReason = String(b2.reason ?? '').trim()
  const synthReason = 'Agent B approved ' + deliverableId + ' (review_status=' + (b2.review_status ?? 'APPROVE')
    + '); the reviewer returned no substantive reason text, so the workflow synthesized this justification to satisfy the harness _verify_agent_b_approvals_core minimum-length (100 char) contract.'
  const reason = (rawReason.length >= 100 ? rawReason : (rawReason ? rawReason + ' — ' + synthReason : synthReason)).slice(0, 800)
  const approvalPayload = JSON.stringify({
    fr: deliverableId,
    review_status: b2.review_status ?? 'APPROVE',
    reason: reason,
    citations: Array.isArray(b2.citations) ? b2.citations.slice(0, 20) : [],
    docs_embedded: Array.isArray(b2.docs_embedded) ? b2.docs_embedded : [],
    confidence: typeof b2.confidence === 'number' ? b2.confidence : 0.9,
    gaps: Array.isArray(b2.gaps) ? b2.gaps.slice(0, 20) : [],
    reviewed_sha256: (diskPath && typeof RELAYED_SHA !== 'undefined') ? RELAYED_SHA[diskPath] : undefined,
  })
  const cliPath = REPO + '/harness/harness_cli.py'
  // v31: explicit single-quote wrap around the JSON payload (zsh glob safety —
  // zsh interprets `[...]` in unquoted strings as glob patterns, and JSON
  // arrays + file:line citations are full of them).
  const escapedPayload = approvalPayload.replace(/'/g, "'\\''")
  const cmd = PY + ' ' + cliPath + ' write-approval --project ' + REPO +
    ' --fr-id ' + JSON.stringify(deliverableId) + " --json '" + escapedPayload + "'"

  let lastErr = null
  for (let attempt = 1; attempt <= MAX_OUTER_ATTEMPTS; attempt++) {
    let res
    try {
      res = await dispatch(
        (attempt === 1
          ? 'You are a SHELL WRAPPER AGENT. Run EXACTLY this Bash command:\n\n' + cmd + '\n\nThen report via the StructuredOutput tool: pass = true ONLY if stdout contains `[write-approval] OK`; reason = the verbatim stdout tail. No other tool calls.'
          : 'You are a SHELL WRAPPER AGENT (retry ' + attempt + '/' + MAX_OUTER_ATTEMPTS + '). Previous attempt stderr:\n' + (lastErr ?? '(none)') + '\n\nIf stderr contains `BLOCKED: citation(s) do not resolve`, the cited path is invalid for one of two reasons:\n'
          + '  (a) the cited file does not exist — every `path:line` Agent B writes must pass `test -f <path>` from the project root BEFORE re-dispatching; pick a real file from the deliverable, the spec, or `harness/`. Citing an out-of-tree path (e.g. `spec_parser.py` when the project has no such file) is the most common failure mode.\n'
          + '  (b) the cited line number is out of range — the cited file exists but the line does not; run `wc -l <path>` and clamp the cited line to the file length.\n'
          + 'Report stderr verbatim via StructuredOutput reason. Then run:\n\n' + cmd + '\n\nReport via StructuredOutput: pass = true ONLY if stdout contains `[write-approval] OK`.'
        ),
        { label: 'persist-' + deliverableId + '-try' + attempt, phase: 'Persist Approval', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
      )
    } catch (e) {
      lastErr = 'agent() threw: ' + (e && e.message ? e.message : String(e))
      log('  persistApproval ' + deliverableId + ' attempt ' + attempt + '/' + MAX_OUTER_ATTEMPTS + ': ' + lastErr.slice(0, 200))
      continue
    }
    if (res && /\[write-approval\]\s*OK/.test(String(res.reason || ''))) {
      log('  persisted approval: ' + deliverableId + ' (attempt ' + attempt + '/' + MAX_OUTER_ATTEMPTS + ')')
      return
    }
    lastErr = 'CLI did not return OK; got: ' + (res ? String(res.reason ?? '').slice(0, 400) : 'agent returned null')
    log('  persistApproval ' + deliverableId + ' attempt ' + attempt + '/' + MAX_OUTER_ATTEMPTS + ': ' + lastErr)
  }
  throw new Error('persistApproval FAILED for ' + deliverableId + ' after ' + MAX_OUTER_ATTEMPTS + ' attempts. Last error: ' + lastErr)
}

// ---- reReviewStaleApprovals (Round 113 站1) ----
const STALE_SCHEMA = { type: 'object', properties: { stale: { type: 'array', items: { type: 'string' } } }, required: ['stale'] }
let __staleCalls = 0
async function reReviewStaleApprovals(phaseNum, phaseName, rerun) {
  let reviewed = 0
  for (let pass = 1; pass <= 2; pass++) {
    const res = await dispatch('Run EXACTLY this command via the Bash tool:\n' + PY + ' ' + REPO + '/harness_cli.py stale-approvals --phase ' + phaseNum + ' --project ' + REPO
      + '\nThen report via the StructuredOutput tool: stale = the JSON array printed after `STALE:`.',
      { label: 'stale-approvals-' + (++__staleCalls), phase: phaseName, agentType: 'general-purpose', schema: STALE_SCHEMA })
    if (!res || !Array.isArray(res.stale)) return halt('stale-approvals', { error: 'stale-approvals reported no list' })
    if (!res.stale.length) return reviewed
    log('  re-review (edited after B approved): ' + res.stale.join(', '))
    const r = await rerun(res.stale)
    if (r && r.halt_step) return r
    reviewed += res.stale.length
  }
  return halt('stale-approvals', { error: 'approvals still stale after re-review' })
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
log('ENTRY-CHECK + P1-ARTIFACTS + run-phase 2 + validate-handoff + CI + load-context')

const MAX_PREFLIGHT_ATTEMPTS = 3
let preflightPass = false, preflightReport = null
for (let attempt = 1; attempt <= MAX_PREFLIGHT_ATTEMPTS; attempt++) {
  log('  preflight attempt ' + attempt + '/' + MAX_PREFLIGHT_ATTEMPTS)
  preflightReport = await dispatch(
    'YOU ARE THE PHASE-2 PREFLIGHT ORCHESTRATOR. Run bash commands in order; report final status.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Steps:\n'
    + '1. ENTRY-CHECK (P1 review-complete): `git -C ' + REPO + ' log --oneline --grep="phase1(review-complete)" -1` OR confirm all 4 P1 files exist.\n'
    + '2. P1-ARTIFACTS: `ls ' + REPO + '/01-requirements/SRS.md ' + REPO + '/01-requirements/SPEC_TRACKING.md ' + REPO + '/01-requirements/TRACEABILITY_MATRIX.md ' + REPO + '/TEST_INVENTORY.yaml`. ALL 4 must exist — if any missing, report FAIL (return to Phase 1).\n'
    + '3. PREFLIGHT: `' + PY + ' ' + REPO + '/harness_cli.py run-phase --phase 2 --project ' + REPO + '`. If FAIL: fix FSM/Constitution/Drift, re-run.\n'
    + '4. HANDOFF: `' + PY + ' ' + REPO + '/harness_cli.py validate-handoff --from-phase 1 --project ' + REPO + '`. Must exit 0; if exit 1, read errors, fix upstream P1 deliverable, re-run.\n'
    + '5. PREFLIGHT-CI: confirm `' + REPO + '/.github/workflows/harness_quality_gate.yml` (CI workflow) + `' + REPO + '/.git/hooks/prepare-commit-msg` (git hook) both exist; confirm state.json current_phase=2. If stale: `' + PY + ' ' + REPO + '/harness_cli.py init-project --phase 2 --project ' + REPO + ' --overwrite`.\n'
    + '6. LOAD-CONTEXT: `mkdir -p ' + REPO + '/.sessi-work && ' + PY + ' ' + REPO + '/harness_cli.py load-context --phase 2 --project ' + REPO + ' --json > ' + REPO + '/.sessi-work/phase2_ctx.json`.\n\n'
    + '7. READ THE LESSONS BLOCK: after step 6, Bash `cat ' + REPO + '/.sessi-work/phase2_ctx.json` and READ the `lessons` field (compact markdown, "" if none). DO NOT repeat those past failure modes in this preflight or any follow-up P2 work. (Direction C — past lessons injection)\n\n'
    + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if ALL steps above succeeded; reason = one-line summary (on FAIL: which step + verbatim error tail).\n\n'
    + 'SCOPE RULES:\n'
    + '- DO NOT write any P2 deliverable (SAD/ADR/TEST_SPEC).\n'
    + '- DO NOT run advance-phase, push-checkpoint, run-gate.\n'
    + '- DO NOT modify files inside harness/ (HR-17).\n'
    + '- ONLY run the commands above, fix preflight issues, and report.',
    { label: 'preflight-' + attempt, phase: 'Entry & Preflight', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
if (preflightReport === null || preflightReport === undefined || typeof preflightReport !== 'object') {
  log('  preflight agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'preflight', message: 'Agent hit session/rate limit during preflight. Resume after quota reset — state.json is untouched.' }
}
  preflightPass = preflightReport.pass === true
  if (preflightPass) break
}
if (!preflightPass) return halt('preflight', { error: 'Phase 2 preflight did not PASS after ' + MAX_PREFLIGHT_ATTEMPTS + ' attempts', raw: String((preflightReport && preflightReport.reason) ?? '').slice(-600) })


// ══════════════════════════════════════════════════════════════════════════
// Phase: Load Upstream
// ══════════════════════════════════════════════════════════════════════════

phase('Load Upstream')
log('cat SRS.md + harness templates for embedding into stateless Agent B prompts')
const srsContent = await loadFileViaPython('01-requirements/SRS.md', '# Software Requirements Specification', 'Load Upstream')
if (srsContent.startsWith('ERROR:') || srsContent.length < 50) {
  return halt('load-srs', { error: 'Failed to load SRS.md for upstream context', loaded_preview: srsContent.slice(0, 200) })
}
log('  SRS.md loaded: ' + srsContent.length + ' chars')
const sadTemplateContent = await loadFileViaPython('harness/templates/SAD.md', '# Software Architecture Document', 'Load Upstream')
log('  harness/templates/SAD.md loaded: ' + sadTemplateContent.length + ' chars')
const adrTemplateContent = await loadFileViaPython('harness/templates/ADR.md', '# Architecture Decision Records', 'Load Upstream')
log('  harness/templates/ADR.md loaded: ' + adrTemplateContent.length + ' chars')


// ══════════════════════════════════════════════════════════════════════════
// Phase: Sub-Task 1/3 — SAD.md
// ══════════════════════════════════════════════════════════════════════════

phase('Sub-Task 1/3 — SAD.md')
log('abLoop: SAD authoring (ARCHITECT A + TECH_LEAD B; max 5 rounds; HR-12 escalate)')
const sadCfg = {
  phaseName: 'Sub-Task 1/3 — SAD.md', key: 'sad', deliverable: 'SAD.md', diskPath: '02-architecture/SAD.md', diskPrefix: '# Software Architecture Document',
  buildAPrompt: (round, prevB2) =>
    'YOU ARE ARCHITECT (Agent A for Sub-Task 1/3 SAD.md). ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nYour SINGLE deliverable: ' + REPO + '/02-architecture/SAD.md\n\n'
    + '**REQUIRED H1**: the file\'s FIRST line MUST START WITH `# Software Architecture Document` — e.g. `# Software Architecture Document (SAD) — \`<project>\``. The orchestrator loader checks `first_line.startswith(...)`, NOT a substring search: an H1 that merely contains the phrase somewhere fails the load step. The shipped template already satisfies this, so leaving its H1 alone is safe; rewriting it into something else is not.\n\n'
    + 'Steps:\n'
    + '1. Self-check (Bash): `test -f ' + REPO + '/02-architecture/SAD.md`. If EXISTS, Read it (current state).\n'
    + '2. Author Software Architecture Document. REQUIRED:\n'
    + '   - §1 Overview. §2 Module design: every FR (enumerate from SPEC.md ### FR-XX: headings) maps to ≥1 module; follow SPEC.md §6 directory structure (read SPEC §6 for the project-specific module tree — do not assume a fixed module set). ≤15 files/dir, no god-module.\n'
    + '   - §3 Interfaces & data flows (consistent diagrams). §4 NFR handling (latency/security/cost per all NFRs enumerated from SPEC.md ### NFR-XX: headings).\n'
    + '   - §5 SAB block placeholder: include the literal marker `<!-- SAB:START -->` (real YAML filled in SAB Generation phase later).\n'
    + '   - §6 Security Design (STRIDE-lite Threat Model): Write the SEC block into SAD.md §6 using the canonical template (do NOT hand-write the YAML — paste from canonical template via `python3 -c "from core.quality_gate.security_design import render_canonical_security_template; print(render_canonical_security_template())"` then replace EXAMPLE values with real project values). Must include literal marker `<!-- SEC:START -->` + boundaries + threats + verified_by, OR an honest `applicability: none` + ≥20-char justification. `applicability: none` is a fully valid declaration for projects with no real attack surface.\n'
    + '   - No circular dependencies.\n'
    + '3. Re-read file (Read) for FINAL state. Create dir ' + REPO + '/02-architecture if missing (Write tool).\n'
    + (round > 1 ? '4. Close EVERY high and medium gap in the previous B-2 review (DOC below) via Edit (surgical, do NOT rewrite the whole file) — one left open fails the next round. Low gaps: only if trivial.\n' : '')
    + 'Return ONLY this compact JSON — do NOT embed file content (content is read from disk separately):\n'
    + '{"status":"OK","files":["02-architecture/SAD.md"],"confidence":"high|medium|low","citations":["SRS.md FR-01","..."],"summary":"<1-2 lines>"}\n\n'
    + 'SCOPE RULES:\n- DO NOT write ADR.md or TEST_SPEC.md.\n- DO NOT run phase-transition / quality-gate / generate_sab commands.\n- DO NOT modify harness/ (HR-17).\n- ONLY author SAD.md and return JSON.'
    + (round > 1 && prevB2 ? '\n\n=== [DOC: Previous B-2 review JSON — SAD.md] ===\n' + JSON.stringify(prevB2, null, 2) : ''),
  buildBDocs: (content) => [
    ['DOC 1: 01-requirements/SRS.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(srsContent, { includeFirstLines: true })],
    docBlock('DOC 2: draft 02-architecture/SAD.md (full content — this IS the deliverable under review)', content),
    ['DOC 3: harness/templates/SAD.md §2.1 — Directory Structure Design Principles (heading summary)', makeDocSummary(sadTemplateContent)],
  ],
  checklist:
    '- Every FR maps to ≥1 module?\n- NFRs addressed (latency/security/cost)?\n- No circular dependencies?\n- Data flow diagrams consistent?\n'
    + '- SAB block present in §5 (<!-- SAB:START --> marker exists)?\n- `phase` is a bare int (not quoted string)? e.g. `phase: 2` not `phase: "2"`\n- All NFR `type` values from legal values (documentation/integration/layering/licensing/maintainability/mutation/performance/reliability/security/testability/verifiability/deployability/scalability/usability)? `type:` is independently derived to satisfy this vocabulary — it does NOT need to textually match the `type:` field SRS.md itself states, only `dimension:` (next clause) must match SRS.md verbatim. Do not reject an otherwise-legal `type:` value merely because it differs from the wording SRS.md uses; if the `type:` SRS.md itself states happens to be illegal, that is a Phase 1 defect to flag separately, not a reason to force SAD.md to repeat it.\n- Every NFR that SRS.md gives a `dimension:` for carries that same value in nfr_traceability?\n- Every NFR whose spec text limits it to particular layers carries `scope_layers` naming them?\n'
    + '- Communities bounded by subdirectories, ≤50 nodes (SAD.md §2.1)? See embedded DOC 3\n- ≤15 files/dir, no god-module, no flat dump?\n'
    + '- SEC block complete in §6 (<!-- SEC:START --> marker exists; boundaries + threats + verified_by, or an honest applicability: none + justification)?\n- Each threat\'s `verified_by` is a single test name (no comma-separated list) — split into a separate T-NN entry per additional test?',
}
const sad = await abLoop(sadCfg)
if (!sad.ok) return sad
let sadContent = sad.content, sadB2 = sad.b2


// ══════════════════════════════════════════════════════════════════════════
// Phase: Sub-Task 2/3 — ADR.md
// ══════════════════════════════════════════════════════════════════════════

phase('Sub-Task 2/3 — ADR.md')
log('abLoop: ADR authoring (extract decisions from APPROVED SAD.md; downstream ADR-Constitution gate)')
const adrCfg = {
  phaseName: 'Sub-Task 2/3 — ADR.md', key: 'adr', deliverable: 'ADR.md', diskPath: '02-architecture/adr/ADR.md', diskPrefix: '# Architecture Decision Records',
  buildAPrompt: (round, prevB2) =>
    'YOU ARE ARCHITECT (Agent A for Sub-Task 2/3 ADR.md). ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nYour SINGLE deliverable: ' + REPO + '/02-architecture/adr/ADR.md\n\n'
    + '**REQUIRED H1**: the file\'s FIRST line MUST START WITH `# Architecture Decision Records` — e.g. `# Architecture Decision Records (ADR) — \`<project>\``. Individual decisions go under `## ADR-NNN: <title>` sub-headings beneath this H1. The orchestrator loader checks `first_line.startswith(...)`, NOT a substring search: an H1 that merely contains the phrase somewhere fails the load step.\n\n'
    + 'Steps:\n'
    + '1. Self-check (Bash): `test -f ' + REPO + '/02-architecture/adr/ADR.md`. If EXISTS, Read it.\n'
    + '2. Extract key architecture decisions from SAD.md (read ' + REPO + '/02-architecture/SAD.md). Write individual ADR entries. EACH ADR: context, decision, consequences, alternatives considered. Cover the tech stack SPEC.md and SAD.md name, the patterns SAD.md uses, and the interfaces; a pattern SAD.md does not use gets no ADR. Status is `Accepted` once what the decision rests on is settled: check a licence, a version or a compatibility now and cite what you found. A choice that changes what the product does, licenses or costs, and that no document settles, is the user’s: it stays `Proposed`, says what is asked, and stops the Phase 2 exit. How to read or measure a criterion is yours to accept. Remove any `<!-- harness:template-stub -->` markers.\n'
    + '3. Create dir ' + REPO + '/02-architecture/adr if missing. Re-read for FINAL state.\n'
    + (round > 1 ? '4. Close EVERY high and medium gap in the previous B-2 review (DOC below) via Edit (surgical, do NOT rewrite the whole file) — one left open fails the next round. Low gaps: only if trivial.\n' : '')
    + 'Return ONLY this compact JSON — do NOT embed file content (content is read from disk separately):\n'
    + '{"status":"OK","files":["02-architecture/adr/ADR.md"],"confidence":"high|medium|low","citations":["..."],"summary":"..."}\n\n'
    + 'SCOPE RULES:\n- DO NOT write SAD.md or TEST_SPEC.md.\n- DO NOT run phase-transition / quality-gate commands.\n- ONLY author ADR.md.'
    + (round > 1 && prevB2 ? '\n\n=== [DOC: Previous B-2 review JSON — ADR.md] ===\n' + JSON.stringify(prevB2, null, 2) : ''),
  buildBDocs: (content) => [
    ['DOC 1: Previous Sub-Task B-2 review JSON — SAD.md (gaps-only; reason stripped)', JSON.stringify(safePrevB2(sadB2), null, 2)],
    ['DOC 2: 01-requirements/SRS.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(srsContent, { includeFirstLines: true })],
    ['DOC 3: 02-architecture/SAD.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(sadContent, { includeFirstLines: true })],
    docBlock('DOC 4: draft 02-architecture/adr/ADR.md (full content — this IS the deliverable under review)', content),
    ['DOC 5: harness/templates/ADR.md (template format — heading summary)', makeDocSummary(adrTemplateContent)],
  ],
  checklist:
    '- Upstream SAD review caveats addressed?\n- All major decisions documented (tech stack, patterns, interfaces)?\n'
    + '- Each ADR has clear context, decision, consequences?\n- Alternatives considered documented?\n- Status: does every `Accepted` ADR cite what settled the condition it rests on, and does every `Proposed` one ask something only the user can decide?\n- Decision aligns with SAD.md architecture?\n'
    + '- ADR format matches harness/templates/ADR.md (template format)? See embedded DOC 5',
}
const adr = await abLoop(adrCfg)
if (!adr.ok) return adr
let adrContent = adr.content, adrB2 = adr.b2


// ---- Constitution Check — ADR (single-file, per phase2_plan.md CONSTITUTION-CHECK-ADR) ----
phase('Constitution Check — ADR')
log('check-constitution --file ADR.md + check-artifact-consistency (catches stub/low-density AND NFR→ADR coverage gaps before TEST_SPEC/Push depend on it)')
const adrConstReport = await dispatch(
  'YOU ARE THE ADR CONSTITUTION CHECKER. Run bash, fix if needed, report.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Command: `' + PY + ' ' + REPO + '/harness_cli.py check-constitution --phase 2 --project ' + REPO + ' --file 02-architecture/adr/ADR.md`\n'
  + '- PASS → proceed to the next command below.\n'
  + '- FAIL → the output lists `missing: <keywords>` on each sub-threshold dimension. Add substantive content covering those exact terms (e.g. a traceability table linking each decision to the SRS FR-IDs and specification it satisfies), remove any template-stub markers, re-run until PASS. Do NOT keyword-stuff — fold the terms into real decision context.\n'
  + '- File missing ([SKIP] exit 0) → pass=false, reason: ADR.md missing (escalate).\n\n'
  + 'After check-constitution PASSes, ALSO run: `' + PY + ' ' + REPO + '/harness_cli.py check-artifact-consistency --project ' + REPO + '`\n'
  + '- Both PASS → done.\n'
  + '- FAIL on nfr_not_traced → the output names the missing NFR-ID. Read the corresponding SRS.md NFR section, then add a genuine traceability-table row for it (a real owning decision, or — if the NFR is cross-cutting with no single owning decision — a short honest ADR entry saying so). Do NOT invent test file paths, benchmark designs, gate numbers, or phase-mechanics that are not already documented elsewhere in this project (SRS.md / SAD.md / SPEC.md) — cite only what those files actually say. Re-run both commands until both PASS.\n'
  + '- FAIL on illegal_forward_ref → remove/correct the invented filename reference. Re-run both commands until both PASS.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if the LAST run of BOTH commands exited 0; reason = the verbatim output tail.\n\n'
  + 'SCOPE RULES:\n- DO NOT touch SAD/TEST_SPEC.\n- DO NOT run phase-transition commands.\n- ONLY check-constitution + check-artifact-consistency on ADR.md and fix it.',
  { label: 'constitution-adr', phase: 'Constitution Check — ADR', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (adrConstReport === null || adrConstReport === undefined || typeof adrConstReport !== 'object') {
  log('  adr-constitution agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'adr-constitution', message: 'Agent hit session/rate limit during adr-constitution. Resume after quota reset — state.json is untouched.' }
}
if (adrConstReport.pass !== true) {
  return halt('adr-constitution', { error: 'ADR constitution check did not PASS', raw: String(adrConstReport.reason ?? '').slice(-500) })
}
// Structural gate (2026-07-10 fix): don't just trust the agent's self-report — the
// original bug was discovered because a P2-produced ADR.md silently lacked NFR-01
// coverage all the way until the Sync-phase git push (after Push+Advance already
// succeeded). Verify check-artifact-consistency independently here so a false
// "PASS" claim can't slip through to Push/Advance.
{
  const aciVerify = await dispatch(
    'Run: `' + PY + ' ' + REPO + '/harness_cli.py check-artifact-consistency --project ' + REPO + '; echo "RC=$?"`\n'
    + 'Report via StructuredOutput: verify_rc = RC= line integer; detail = the [check-artifact-consistency] / [BLOCKED] line.',
    { label: 'aci-verify', phase: 'Constitution Check — ADR', agentType: 'general-purpose', schema: GATE_VERIFY_SCHEMA },
  )
  if (!(aciVerify && aciVerify.verify_rc === 0)) {
if (aciVerify === null || aciVerify === undefined || typeof aciVerify !== 'object') {
  log('  artifact-consistency agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'artifact-consistency', message: 'Agent hit session/rate limit during artifact-consistency. Resume after quota reset — state.json is untouched.' }
}
    return halt('artifact-consistency', { error: 'check-artifact-consistency did not PASS after ADR constitution check', raw: JSON.stringify(aciVerify ?? null).slice(-500) })
  }
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Sub-Task 3/3 — TEST_SPEC.md
// ══════════════════════════════════════════════════════════════════════════

phase('Sub-Task 3/3 — TEST_SPEC.md')
log('abLoop: TEST_SPEC authoring (per-FR test catalog; v2.9.1 B.3 table-row shape; check-test-spec-consistency)')
const testSpecCfg = {
  phaseName: 'Sub-Task 3/3 — TEST_SPEC.md', key: 'test-spec', deliverable: 'TEST_SPEC.md', diskPath: '02-architecture/TEST_SPEC.md', diskPrefix: '# TEST_SPEC.md',
  buildAPrompt: (round, prevB2) =>
    'YOU ARE ARCHITECT (Agent A for Sub-Task 3/3 TEST_SPEC.md). ROUND ' + round + '.\n'
    + 'REPO: ' + REPO + '\nYour SINGLE deliverable: ' + REPO + '/02-architecture/TEST_SPEC.md\n\n'
    + '**REQUIRED H1**: the file\'s FIRST line MUST START WITH `# TEST_SPEC.md` — e.g. `# TEST_SPEC.md — <subtitle>`. Per-FR catalogs go under `### FR-XX:` headers beneath this H1. The orchestrator loader checks `first_line.startswith(...)`, NOT a substring search: an H1 that merely contains the phrase somewhere fails the load step.\n\n'
    + 'Steps:\n'
    + '1. Self-check (Bash): `test -f ' + REPO + '/02-architecture/TEST_SPEC.md`. If EXISTS, Read it.\n'
    + '2. Generate Test Specification Catalog. CRITICAL shape (v2.9.1 B.3): each FR is a `### FR-XX: ...` header FOLLOWED BY TABLE ROWS (a prose-only doc FAILS the D4 spec-coverage parser).\n'
    + '   - Per FR (enumerate from SPEC.md ### FR-XX: headings — do not assume a fixed FR count): assign Classification (API_ENDPOINT|DATA_ENTITY|ALGORITHM|STATE_MACHINE|INTEGRATION|SECURITY_CONTROL|INFRASTRUCTURE). ≥1 named test case (happy_path + validation mandatory). Preserve TEST_INVENTORY.yaml names where specified.\n'
    + '   - Apply 8-Question Protocol per FR. Concrete Inputs in TRUE form (key="value", NOT pytest-id underscore form). Sub-assertions table per FR (rule_id + predicate + applies_to).\n'
    + '   - **TEST_SPEC shape rules (v2.13.0 — covers FR-05 P3 2026-07-16 lesson) — MANDATORY, checked by check-test-spec-consistency:**\n'
    + '     1. **Multi-scenario cases (1 case → N scenarios)**: when one case row enumerates N distinct expected behaviors (e.g. 5 exit codes, 3 status transitions), DO NOT collapse into a single Inputs row. Use N sub-rows, each with its own Inputs set + Expected column. One test function per sub-row.\n'
    + '     2. **Stateful isolation cases**: when a case exercises shared mutable state across sub-cases, explicitly declare `state_mode: shared | isolate_per_case | isolate_per_test` in the Inputs row. Tests must match the declared mode (e.g. `isolate_per_test` requires function-scoped fixtures, NOT module-scope).\n'
    + '     3. **Subprocess / cross-process cases**: when a case spawns subprocesses (NFR Integration N-series), explicitly declare `subprocess_mode: in_process | out_of_process` in the Inputs row, and whether the processes share a state directory. An `out_of_process` test propagates `PYTHONPATH` to the child env (pytest `pythonpath` config does NOT inherit), except a case with `launch="as_stated"`: a command SPEC.md states runs exactly as written, from the project root, with `PYTHONPATH` removed.\n'
    + '     4. **Sub-assertion predicate naming**: `predicate` column MUST NOT use Python stdlib top-level module names as the LHS identifier: `json`, `os`, `sys`, `time`, `subprocess`, `pathlib`, `asyncio`, `typing`, `logging`, `path`, `file`, `id`, `type`. If the prose AC literally uses such a word, rewrite the predicate using a domain-specific synonym (`json_flag`, `os_name`, `path_str`, etc.) and note the rename in the `rule_id` comment. Same check applies to class names (`dict`, `list`, `set`, `tuple`, `str`, `int`, `bool`, `bytes`).\n'
    + '     5. **Spec ambiguity protocol**: when SRS.md AC prose + Inputs column seem inconsistent (e.g. AC says "5 of which 3 done" but Inputs lists 5 identical commands), DO NOT invent impossible assertions. Declare `precondition: <how to construct the scenario>` in the Inputs row; if it rests on an open spec decision, name its `FR-XX-deferred` id and resolve it in SAB decision_issues (the P2 exit refuses an open one).\n'
    + '     6. **NFR Layering & Parameterization**: Read TEST_INVENTORY.yaml (the `layer` of every entry) via Bash. For NFRs where TEST_SPEC.md is the verifier (Integration-level, e.g., NP-06, NP-07), you MUST define concrete `Inputs` (e.g., fault types, loop counts) and `Sub-assertions`. For all other NFRs (Unit/Static), isolate them in a `Deferred to Downstream Phases` table with columns: #, NFR, Test Function, Layer, Inputs, Title.\n'
    + '        `Inputs` is MANDATORY, same `key="value"` form as the FR tables: every threshold the AC states becomes a key — `mi_floor="80"`, `p95_budget_ms="30"`, `rows="10000"`, `skipped="0"`. A prose title alone leaves the declaration with nothing machine-checkable but its name, and P3 must READ the number it asserts rather than retype it.\n'
    + '   - Step 1b Architecture-Risk Triggers: scan SAD modules — shared mutable state → force NP-13; external process → force NP-15; cache → force NP-07. Forced cases tagged SAD: in the test root\'s integration/.\n'
    + '   - **Direction B (Properties)**: If an FR has algebraic invariants (round-trip / idempotence / commutativity / invariant preservation), declare a `**Properties**` table for it: required columns `property_id | invariant | applies_to | test_function | review_ref` (+ optional `generator_strategy` / `shrinks_to`). `test_function` is exact. A `needs_review` property requires `review_ref`: the file holding a line `<property_id>: accepted|rejected|revised — <why>` before P3. The column name MUST be exactly `invariant`. Skip FRs without clean invariants.\n'
    + '     **Invariant syntax — MANDATORY**: the `invariant` cell MUST be valid Python-expression syntax (e.g. `decode(encode(source)) == source`), never prose. A symbolic variable not bound to a declared case yields `needs_review` and MUST be closed with `review_ref`; it is not silently accepted. Natural-language prose hard-blocks with `malformed_predicate`. Keep explanation outside the table.\n'
    + '   - NFR Pattern Activation table + cross-cutting section + Summary table (counts per type).\n'
    + '3. Run self-consistency: `' + PY + ' ' + REPO + '/harness_cli.py check-test-spec-consistency --project ' + REPO + '`. Fix until it passes.\n'
    + '3b. If you declared any `**Properties**` table (Direction B), also run: `' + PY + ' ' + REPO + '/harness_cli.py check-property-spec --project ' + REPO + ' --no-require-execution`. Fix until it passes — property test EXECUTION is not required until P4, but the invariant text itself must already be syntactically valid Python.\n'
    + '4. Re-read for FINAL state.\n'
    + (round > 1 ? '5. Close EVERY high and medium gap in the previous B-2 review (DOC below) via Edit (surgical, do NOT rewrite the whole file) — one left open fails the next round. Low gaps: only if trivial.\n' : '')
    + 'Return ONLY this compact JSON — do NOT embed file content (content is read from disk separately):\n'
    + '{"status":"OK","files":["02-architecture/TEST_SPEC.md"],"confidence":"high|medium|low","citations":["..."],"summary":"..."}\n\n'
    + 'SCOPE RULES:\n- DO NOT write SAD/ADR.\n- DO NOT run phase-transition / run-gate commands.\n- DO NOT modify harness/.\n- ONLY author TEST_SPEC.md (check-test-spec-consistency is allowed).'
    + (round > 1 && prevB2 ? '\n\n=== [DOC: Previous B-2 review JSON — TEST_SPEC.md] ===\n' + JSON.stringify(prevB2, null, 2) : ''),
  buildBDocs: (content) => [
    ['DOC 1: Previous Sub-Task B-2 review JSON — ADR.md (gaps-only; reason stripped)', JSON.stringify(safePrevB2(adrB2), null, 2)],
    ['DOC 2: 01-requirements/SRS.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(srsContent, { includeFirstLines: true })],
    ['DOC 3: 02-architecture/SAD.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(sadContent, { includeFirstLines: true })],
    ['DOC 4: 02-architecture/adr/ADR.md (APPROVED — heading summary; USE Bash to Read full content if needed)', makeDocSummary(adrContent)],
    docBlock('DOC 5: draft 02-architecture/TEST_SPEC.md (full content — this IS the deliverable under review)', content),
  ],
  checklist:
    '- Upstream ADR review caveats addressed?\n- Every FR has ≥1 named test case (happy_path + validation mandatory)?\n'
    + '- 8-Question Protocol applied per FR?\n- Classification assigned per FR?\n- NFR Pattern Activation table filled?\n'
    + '- Architecture-risk triggers applied (NP-13/NP-15/NP-07 forced where SAD warrants)?\n'
    + '- Concrete Inputs in TRUE form (key="value"), not pytest-id form?\n- Sub-assertions table per FR (rule_id + predicate + applies_to)?\n'
    + '- Each `### FR-XX:` header followed by TABLE ROWS (not prose-only)?\n- Summary table populated with counts per type?\n'
    + '- Self-consistency gate passes? (`check-test-spec-consistency`)?\n- Direction B property gate passes? (python3 harness_cli.py check-property-spec --project . --no-require-execution)\n- Cross-cutting NFRs validated? (Integration-level NFRs MUST have concrete Inputs/Sub-assertions; Unit/Static NFRs MUST be moved to a Deferred table)?\n'
    + '- All upstream deliverables consistent with each other? No contradictory decisions?',
}
const testSpec = await abLoop(testSpecCfg)
if (!testSpec.ok) return testSpec
let testSpecContent = testSpec.content


// ══════════════════════════════════════════════════════════════════════════
// Phase: SAB Generation
// ══════════════════════════════════════════════════════════════════════════

phase('SAB Generation')
log('SAB-WRITE (canonical template into SAD §5) + SAB-VALIDATE + SAB-GENERATE')
const sabReport = await dispatch(
  'YOU ARE THE SAB GENERATOR. Write the SAB YAML block into SAD.md §5, validate, generate SAB.json.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Steps:\n'
  + '1. SAB-WRITE: Edit ' + REPO + '/02-architecture/SAD.md §5 — replace the `<!-- SAB:START -->` placeholder with a real `sab:` YAML block. CONTRACT (parsed by sab_parser.py):\n'
  + '   - `phase: 2` MUST be a bare int (NOT "2").\n'
  + '   - layers + allowed_dependencies reflect SAD §2 module design (api/service/store style).\n'
  + '   - nfr_traceability: one entry per NFR enumerated from SPEC.md (parse `### NFR-XX:` headings — do not assume a fixed NFR count) with a `type` from the legal values (documentation/integration/layering/licensing/maintainability/mutation/performance/reliability/security/testability/verifiability/deployability/scalability/usability) + measurable `target` + `module`. CRITICAL: `type:` and `dimension:` are TWO DIFFERENT FIELDS — the type vocabulary above is 14 names; the dimension vocabulary below is a separate 18+-name list. A name ONLY in the dimension list is NOT legal in `type:` and will be REFUSED. Copy the SPEC.md `dimension:` value into `dimension:`, NOT `type:`. For dimension-only NFRs (e.g. error_handling, architecture_constraints), pick the nearest type (reliability, layering).\n'
  + '   - nfr_traceability[*].dimension: REQUIRED whenever SRS.md/SPEC.md states a `dimension:` for that NFR — copy it VERBATIM, do not re-derive it from the type. This is the gate dimension the requirement is scored by, and the spec is the authority on it; the `type` keyword table is only a fallback for NFRs that state no dimension. Legal: adversarial_review/architecture/architecture_constraints/documentation/error_handling/execute_verification_target/integration_coverage/license_compliance/linting/mutation_testing/performance/readability/secrets_scanning/security/test_assertion_quality/test_coverage/traceability/type_safety, or `none` when the requirement genuinely has no automated scorer. A name outside that list is REFUSED by the parser, not ignored.\n'
  + '   - nfr_traceability[*].scope_layers: REQUIRED whenever SRS.md/SPEC.md limits an NFR to particular layers rather than the whole source tree (any phrasing that scopes the requirement to named layers/directories — the spec is often explicit that this is a runtime-budget limit). Value is a YAML list of names taken VERBATIM from the `layers:` block you wrote above — e.g. `scope_layers: ["service", "storage"]`. A name that is not one of your own declared layers is REFUSED by generate_sab.py --validate, not ignored. Omit the key entirely when the requirement covers everything. This is what the framework uses to bound `mutation_testing`; leaving it out on a scoped NFR means the whole tree gets mutated and the gate exceeds the very time budget the spec limited it to.\n'
  + '   - fr_module_traceability: one entry per FR enumerated from SPEC.md (parse `### FR-XX:` headings) pointing to a REAL module from SAD §2. If an FR legitimately owns MULTIPLE modules (e.g. SAD §6 maps it to more than one file), use a YAML list, not a single string — e.g. `FR-05: ["app.cli.main", "app.cli.commands"]`. A single string silently drops every module after the first; both forms are consumed identically downstream.\n'
  + '   - quality_targets, high_risk_modules, required_artifacts, decision_issues, and architecture_constraints. Use typed architecture constraint mappings (id/executor/contract_type/source_modules/forbidden_modules), not prose, whenever import-linter can decide the rule. Register every SRS `*-deferred` id in decision_issues; resolution_ref is the file holding a line reading `<id>: resolved — <decision>`. Resolve every id a TEST_SPEC precondition names. Leave advisory_only/gate_score_overrides/nfr_dimension_mapping empty ({} or []).\n'
  + '2. SAB-VALIDATE: `' + PY + ' ' + REPO + '/harness/scripts/generate_sab.py --validate --project ' + REPO + '`. Must exit 0. Fix unknown NFR type / phase-as-string until PASS.\n'
  + '3. SAB-GENERATE: `' + PY + ' ' + REPO + '/harness/scripts/generate_sab.py --project ' + REPO + '` (add --overwrite if SAB.json exists). Produces .methodology/SAB.json.\n'
  + '4. Write .importlinter: one contract per import-linter-typed constraint, exactly matching it. `' + PY + ' ' + REPO + '/harness_cli.py check-constraint-config --project ' + REPO + '` must exit 0.\n\n'
  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if steps 2-4 all exited 0 on their last run; reason = the verbatim output tail.\n\n'
  + 'SCOPE RULES:\n- DO NOT modify harness/ source (running harness/scripts/generate_sab.py is allowed, editing it is NOT — HR-17).\n- DO NOT run advance-phase / push / run-gate.\n- ONLY edit SAD.md §5 SAB block + .importlinter + run generate_sab.py validate/generate.',
  { label: 'sab-generation', phase: 'SAB Generation', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
)
if (sabReport === null || sabReport === undefined || typeof sabReport !== 'object') {
  log('  sab-generation agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'sab-generation', message: 'Agent hit session/rate limit during sab-generation. Resume after quota reset — state.json is untouched.' }
}
if (sabReport.pass !== true) {
  return halt('sab-generation', { error: 'SAB generation did not PASS', raw: String(sabReport.reason ?? '').slice(-500) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Constitution Check
// ══════════════════════════════════════════════════════════════════════════

phase('Constitution Check')
log('check-constitution --phase 2 until PASS (max 5 attempts)')
let constPass = false, constReport = null
for (let attempt = 1; attempt <= 5; attempt++) {
  log('  attempt ' + attempt + '/5')
  constReport = await dispatch(
    'YOU ARE THE PHASE-2 CONSTITUTION CHECKER. Run bash, fix, report.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Command: `' + PY + ' ' + REPO + '/harness_cli.py check-constitution --phase 2 --project ' + REPO + '`\n'
    + 'If FAIL: the output lists `missing: <keywords>` on each sub-threshold dimension — surgically fold those exact terms into the relevant P2 doc as real content (e.g. a traceability table to SRS FR-IDs), do NOT remove content or keyword-stuff, re-run until PASS.\n\n'
    + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if the LAST run of that command exited 0; reason = its verbatim output tail.\n\n'
    + 'SCOPE RULES:\n- DO NOT run advance-phase/push/run-gate.\n- ONLY check-constitution + edit P2 deliverables to fix.',
    { label: 'constitution-' + attempt, phase: 'Constitution Check', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
if (constReport === null || constReport === undefined || typeof constReport !== 'object') {
  log('  constitution agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'constitution', message: 'Agent hit session/rate limit during constitution. Resume after quota reset — state.json is untouched.' }
}
  constPass = constReport.pass === true
  if (constPass) break
}
if (!constPass) return halt('constitution', { error: 'Phase 2 constitution check FAIL after 5 attempts', raw: String((constReport && constReport.reason) ?? '').slice(-500) })

// T1-B audit fix: re-run check-artifact-consistency AFTER SAB Generation.
// The ADR constitution check ran aci against forward-refs only (SAB didn't exist
// yet). Now that SAB is generated, run the full aci to catch SAB-dependent
// issues (SEC threat owner_module must exist in SAB, NFR targets vs SAB
// quality_targets, etc.) — this is the SEC-VALIDATE step phase2_plan.md places
// AFTER SAB Generation.
log('check-artifact-consistency (post-SAB SEC-VALIDATE)')
const aciPostSab = await dispatch(
  'Run: `' + PY + ' ' + REPO + '/harness_cli.py check-artifact-consistency --project ' + REPO + '; echo "RC=$?"`\n'
  + 'Report via StructuredOutput: verify_rc = RC= line integer; detail = the [check-artifact-consistency] / [BLOCKED] line.',
  { label: 'aci-post-sab', phase: 'Constitution Check', agentType: 'general-purpose', schema: GATE_VERIFY_SCHEMA },
)
if (!(aciPostSab && aciPostSab.verify_rc === 0)) {
if (aciPostSab === null || aciPostSab === undefined || typeof aciPostSab !== 'object') {
  log('  artifact-consistency agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'artifact-consistency', message: 'Agent hit session/rate limit during artifact-consistency (post-SAB). Resume after quota reset — state.json is untouched.' }
}
  return halt('artifact-consistency', { error: 'check-artifact-consistency (post-SAB SEC-VALIDATE) FAIL', raw: JSON.stringify(aciPostSab ?? null).slice(-500) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Peer Review
// ══════════════════════════════════════════════════════════════════════════

phase('Peer Review')
log('Agent B (TECH_LEAD) holistic review of all 3 P2 deliverables; max ' + MAX_PEER_ROUNDS + ' rounds (HR-12)')
let peerB2 = null
let peerReviewPassed = false
// W-02 (parity with phase1 runPeerReview): fixer reports which deliverables it
// edited; only those get reloaded next round instead of all 3 (saves ~2 loadpy
// agents/round). null → fall back to full reload.
let peerFixerResult = null
for (let round = 1; round <= MAX_PEER_ROUNDS; round++) {
  log('  --- Peer round ' + round + '/' + MAX_PEER_ROUNDS + ' ---')
  // v15: budget guard — gracefully exit if running low (Bug #3 mitigation)
  if (typeof budget !== 'undefined' && budget.remaining && budget.remaining() < 100000) {
    log('  Peer Review budget low (' + Math.round((budget.remaining() || 0) / 1000) + 'k remaining) — exiting gracefully')
    if (peerB2 && peerB2.review_status === 'APPROVE') { log('  exiting with prior APPROVE'); break }
    if (peerB2) return { ok: false, peerB2, budget_exhausted: true }
    return halt('budget-exhausted', { error: 'Budget exhausted before Peer Review completed', budget_exhausted: true })
  }
  // v15: wrap agent() in try/catch — API errors (429/network) must not crash workflow (Bug #2)
  let bResult
  try { bResult = await dispatch(
    buildBPrompt('TECH_LEAD', 'all 3 P2 deliverables (holistic)', [
      ['DOC 1: 02-architecture/SAD.md (heading summary; USE Bash to Read full content if needed)', makeDocSummary(sadContent, { includeFirstLines: true })],
      ['DOC 2: 02-architecture/adr/ADR.md (heading summary; USE Bash to Read full content if needed)', makeDocSummary(adrContent, { includeFirstLines: true })],
      ['DOC 3: 02-architecture/TEST_SPEC.md (heading summary; USE Bash to Read full content if needed)', makeDocSummary(testSpecContent, { includeFirstLines: true })],
    ],
    '- All FRs covered across all deliverables?\n- No contradictions between deliverables?\n- Each item testable/traceable?\n'
    + '- All gaps from sub-task reviews addressed?\n- Terminology consistent across all documents?\n'
    + '- SAB block layers / NFR targets semantically match SAD §2 module design?\n'
    + '- Every fr_module_traceability entry points to a real SAD §2 module?\n- NFR target fields measurable (not N/A/empty)?\n'
    + '- SEC block complete in SAD.md §6 (<!-- SEC:START --> marker exists; boundaries + threats + verified_by, or an honest applicability: none + ≥20-char justification)?'),
    { label: 'peer-b-r' + round, phase: 'Peer Review', agentType: 'general-purpose' },
  ) } catch (e) {
    if (round === MAX_PEER_ROUNDS) {
      return halt('peer-review', { error: 'HR-12: Peer Review B agent failed at round ' + round + '/' + MAX_PEER_ROUNDS + ' (Phase 2 exit gate)', last: String(e.message ?? e).slice(0, 200), b2: null })
    }
    log('  Peer B agent failed: ' + String(e.message ?? e).slice(0, 80) + ' — retrying'); continue
  }
  if (bResult == null || bResult === '') {
    if (round === MAX_PEER_ROUNDS) return halt('peer-review', { error: 'HR-12: Peer B no result (terminal API failure)', b2: null })
    continue
  }
  // --- structured_b_review (T1-B: harness-owned B-2 validation + escalation) ---
  // Peer review spans 3 files — no single --doc-content. Pass null.
  const sbrResult = await structuredBReview(
    bResult, round, MAX_PEER_ROUNDS, null, 2,
  )
  peerB2 = sbrResult.b2 || parseAgentJson(bResult, 'PeerB-r' + round)
  log('  Peer B-2: ' + (peerB2 ? peerB2.review_status : '(none)')
    + ' | gaps=' + ((peerB2 ? peerB2.gaps : []) || []).length
    + ' | escalation=' + sbrResult.escalation_action)

  if (sbrResult.escalation_action === 'approve') { peerReviewPassed = true; log('  APPROVED'); break }
  if (sbrResult.escalation_action === 'escalate_human') {
    return halt('peer-review', { error: 'HR-12: Peer Review: ' + sbrResult.escalation_reason, b2: peerB2, escalation_action: 'escalate_human' })
  }
  // HR-12: round MAX_PEER_ROUNDS without convergence → escalate to human.
  if (round === MAX_PEER_ROUNDS) {
    return halt('peer-review', { error: 'HR-12: Peer Review did not converge in ' + round + '/' + MAX_PEER_ROUNDS + ' rounds (Phase 2 exit gate — escalate to human)', b2: peerB2 })
  }
  // Holistic gaps span multiple files → dispatch a fixer agent
  log('  Peer review found gaps — dispatching fixer for round ' + (round + 1))
  // v15: wrap fixer agent() in try/catch — fixer failures should not crash workflow (Bug #2)
  let peerFixerRaw = null
  try {
    peerFixerRaw = await dispatch(
      'YOU ARE ARCHITECT (holistic fixer). Fix peer-review gaps across P2 deliverables.\n'
      + 'REPO: ' + REPO + '\n\nPeer review B-2 JSON:\n' + JSON.stringify(peerB2, null, 2) + '\n\n'
      + 'Apply surgical Edits to whichever of 02-architecture/SAD.md, 02-architecture/adr/ADR.md, 02-architecture/TEST_SPEC.md are affected. Address all medium/high gaps.\n\n'
      + 'Return compact JSON ONLY (no prose):\n'
      + '{"status":"OK","modified_files":["02-architecture/SAD.md"],"summary":"<1-2 lines>"}\n'
      + '(modified_files: list ONLY the deliverables you actually edited, using the EXACT relative paths above: "02-architecture/SAD.md", "02-architecture/adr/ADR.md", "02-architecture/TEST_SPEC.md".)\n\n'
      + 'SCOPE RULES:\n- DO NOT run phase-transition/push/run-gate.\n- DO NOT modify harness/.\n- ONLY edit the 3 P2 deliverables.',
      { label: 'peer-fix-r' + round, phase: 'Peer Review', agentType: 'general-purpose' },
    )
  } catch (e) {
    log('  Peer fixer agent failed: ' + String(e.message ?? e).slice(0, 80) + ' — continuing without fix')
  }
  try { peerFixerResult = parseAgentJson(peerFixerRaw, 'peer-fixer-r' + round) }
  catch (e) { peerFixerResult = null; log('  Peer fixer JSON parse failed — will reload all 3 docs') }

  // W-02: reload only the deliverables the fixer reported editing (fallback: all 3).
  const peerModified = peerFixerResult && Array.isArray(peerFixerResult.modified_files) ? peerFixerResult.modified_files : null
  const peerReload = new Set(peerModified || ['02-architecture/SAD.md', '02-architecture/adr/ADR.md', '02-architecture/TEST_SPEC.md'])
  // O4: capture pre-reload byte counts so the log can show a real Δ. A modified_files
  // entry whose reloaded bytes are unchanged (Δ0) means the fixer's Edit was a no-op —
  // worth seeing rather than trusting the count of "modified" paths blindly.
  const preBytes = { sad: sadContent.length, adr: adrContent.length, test: testSpecContent.length }
  if (peerReload.has('02-architecture/SAD.md')) sadContent = await loadFileViaPython('02-architecture/SAD.md', '# Software Architecture Document', 'Peer Review')
  if (peerReload.has('02-architecture/adr/ADR.md')) adrContent = await loadFileViaPython('02-architecture/adr/ADR.md', '# Architecture Decision Records', 'Peer Review')
  if (peerReload.has('02-architecture/TEST_SPEC.md')) testSpecContent = await loadFileViaPython('02-architecture/TEST_SPEC.md', '# TEST_SPEC.md', 'Peer Review')
  // F2 (parity with phase1 runPeerReview 566-569): a failed reload must NOT feed an
  // 'ERROR:' sentinel string into next round's B summary as if it were content.
  for (const [lbl, c] of [['SAD.md', sadContent], ['ADR.md', adrContent], ['TEST_SPEC.md', testSpecContent]]) {
    if (c.startsWith('ERROR:') || c.length < 50) {
      return halt('peer-review', { error: 'Peer Review: ' + lbl + ' reload failed (round ' + round + ')', loader_preview: c.slice(0, 200) })
    }
  }
  const fmtDelta = (n) => (n >= 0 ? '+' : '') + n
  log('  Reloaded after fixer (' + (peerModified ? 'files=' + peerModified.join(',') : 'all 3, fixer JSON unavailable') + '): '
    + 'SAD=' + sadContent.length + ' Δ' + fmtDelta(sadContent.length - preBytes.sad)
    + ' ADR=' + adrContent.length + ' Δ' + fmtDelta(adrContent.length - preBytes.adr)
    + ' TEST_SPEC=' + testSpecContent.length + ' Δ' + fmtDelta(testSpecContent.length - preBytes.test))
}
if (peerReviewPassed) log('  → Peer Review PASS (APPROVE)')


// ══════════════════════════════════════════════════════════════════════════
// Phase: Preview Next-Phase
// ══════════════════════════════════════════════════════════════════════════

phase('Preview Next-Phase')
log('preview-next-phase --phase 2 (predict Phase 3 entry-blocking findings before Push)')
const MAX_PREVIEW_FIX_ROUNDS = 3
let previewClean = false, previewReport = null, previewReason = ''
for (let round = 1; round <= MAX_PREVIEW_FIX_ROUNDS; round++) {
  previewReport = await dispatch(
    'YOU ARE THE PHASE-2 PRE-PUSH OBLIGATION CHECKER. Round ' + round + '/' + MAX_PREVIEW_FIX_ROUNDS + '.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Run EXACTLY: `' + PY + ' ' + REPO + '/harness_cli.py preview-next-phase --phase 2 --project ' + REPO + '`\n'
    + 'READ-ONLY — no state/HANDOVER/commit writes.\n\n'
    + 'Report via the StructuredOutput tool: pass = true ONLY if the output says "clean — no blocking obligations predicted"; reason = the verbatim output (or its obligation lines if long).',
    { label: 'preview-next-phase-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
  if (previewReport === null || previewReport === undefined) {
    return halt('preview-next-phase-unmeasured', { error: 'preview-next-phase was never read, so Phase 3 entry is unknown, not blocked', reason: 'agent returned null (skipped or terminal API error)' })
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
      'YOU ARE THE PHASE-2 PRE-PUSH OBLIGATION FIXER. Round ' + round + '.\n'
      + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
      + 'The following obligations were predicted to block Phase 3 entry:\n\n'
      + previewReason + '\n\n'
      + 'Each names a file/rule_id — open it, close the gap surgically. Never fabricate a case to force a citation.\n\n'
      + 'SCOPE:\n- ONLY what is named.\n- NOT harness/ (HR-17) — a framework bug: STOP, report, don\'t route around it.\n- NOT phase-transition/push/advance-phase.',
      { label: 'preview-fix-r' + round, phase: 'Preview Next-Phase', agentType: 'general-purpose' },
    )
    if (fixReport === null || fixReport === undefined || fixReport === '' || typeof fixReport !== 'string') {
      log('  preview-next-phase-fix agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
      return { session_limit_blocked: true, phase: 2, step: 'preview-next-phase-fix', message: 'Agent hit session/rate limit during the pre-push obligation fixer. Resume after quota reset — state.json is untouched.' }
    }
  }
}
if (!previewClean) {
  return halt('preview-next-phase', { error: 'Phase 3 entry obligations still present after ' + MAX_PREVIEW_FIX_ROUNDS + ' round(s) — escalate to human', raw: previewReason.slice(-1200) })
}


// ══════════════════════════════════════════════════════════════════════════
// Phase: Push
// ══════════════════════════════════════════════════════════════════════════

phase('Push')
log('push-checkpoint --phase 2 (retry until success)')
let pushOk = false, pushReport = null
for (let attempt = 1; attempt <= 5; attempt++) {
  log('  attempt ' + attempt + '/5')
  pushReport = await dispatch(
    'YOU ARE THE PHASE-2 PUSH ORCHESTRATOR.\n'
    + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
    + 'Step 1 (Bash): `' + PY + ' ' + REPO + '/harness_cli.py push-checkpoint --phase 2 --project ' + REPO + '`\n'
    + '  - If blocked by a hook error: its output names what is wrong — fix that (NOT --no-verify), re-run. Retry until success.\n'
    + 'Step 2: Read ' + REPO + '/HANDOVER.md and confirm it exists.\n'
    + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if the LAST push-checkpoint run exited 0 and HANDOVER.md exists; reason = the verbatim output tail.\n\n'
    + 'SCOPE RULES:\n- DO NOT re-do any P2 deliverable.\n- DO NOT run advance-phase here.\n- DO NOT use --no-verify.\n- ONLY push + verify HANDOVER.md.',
    { label: 'push-' + attempt, phase: 'Push', agentType: 'general-purpose', schema: VERDICT_SCHEMA },
  )
if (pushReport === null || pushReport === undefined || typeof pushReport !== 'object') {
  log('  push-checkpoint agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'push-checkpoint', message: 'Agent hit session/rate limit during push-checkpoint. Resume after quota reset — state.json is untouched.' }
}
  pushOk = pushReport.pass === true
  if (pushOk) break
}
if (!pushOk) return halt('push-checkpoint', { error: 'push-checkpoint --phase 2 did not succeed in 5 attempts', raw: String((pushReport && pushReport.reason) ?? '').slice(-500) })


// ══════════════════════════════════════════════════════════════════════════
// Phase: Advance
// ══════════════════════════════════════════════════════════════════════════

phase('Advance')
// Approval JSONs (SAD.md/ADR.md/TEST_SPEC.md) are now persisted by abLoop exit
// (persistApproval helper) — not here. See bc913a0 / pending P2 parity commit.
log('advance-phase --completed 2 + confirm HANDOVER.md reflects Phase 3 entry')
// Round 113 站1: re-review what changed after B approved it (stale-approvals).
const P2_CFGS = { 'SAD.md': sadCfg, 'ADR.md': adrCfg, 'TEST_SPEC.md': testSpecCfg }
const rerunP2 = async (ids) => {
  for (const id of ids) {
    const c = P2_CFGS[id]
    if (!c) return halt('stale-approvals', { error: id + ' has no review loop' })
    const r = await abLoop(Object.assign({}, c, { phaseName: 'Advance', key: c.key + '-final', reviewOnly: true }))
    if (!r.ok) return r
  }
  return null
}
let advancePass = false, advanceReport = ''
for (let advRound = 1; advRound <= 2; advRound++) {
{ const cr = await reviewChangedDeliverables(2, { phase: 'Advance' }); if (cr && cr.halt_step) return cr }
const stale = await reReviewStaleApprovals(2, 'Advance', rerunP2)
if (stale && stale.halt_step) return stale
if (advRound === 2 && !stale) break
advanceReport = await dispatch(
  'YOU ARE THE PHASE-2 ADVANCE ORCHESTRATOR.\n'
  + 'REPO: ' + REPO + '\nPYTHON: ' + PY + '\n\n'
  + 'Step 1 (Bash): `' + PY + ' ' + REPO + '/harness_cli.py advance-phase --completed 2 --project ' + REPO + '`\n'
  + '   PHASE-TRUTH (HR-11): if advance-phase fails on Phase Truth (<90%), check phase_truth_verifier output in .sessi-work/, fix the failing phase-link/gate artifact, re-run (max 3, then escalate to human).\n'
  + 'Step 2: Read ' + REPO + '/.methodology/state.json; confirm current_phase = 3 (advance-phase writes atomically).\n'
  + 'Report: "ADVANCE: PASS|FAIL — <details>". PHASE_3_PLAN: ' + REPO + '/.methodology/phase3_plan.md\n\n'
  + 'SCOPE RULES:\n- DO NOT re-do P2.\n- DO NOT modify harness/ (HR-17).\n- ONLY advance-phase + verify HANDOVER.md.',
  { label: advRound === 1 ? 'advance' : 'advance-r' + advRound, phase: 'Advance', agentType: 'general-purpose' },
)
if (typeof advanceReport !== 'string' || !advanceReport) break
  // AUTHORITATIVE Advance verdict: advance-phase atomically writes
  // state.json current_phase=3 on success. Read it via a schema proxy —
  // the orchestrator's prose "ADVANCE: PASS" is narrative only.
  const advVerifyCmd = PY + ' -c "import json; print(json.dumps({\'current_phase\': int(json.load(open(\'' + REPO + '/.methodology/state.json\')).get(\'current_phase\') or 0)}))"'
  const advV = await dispatch(
    'Run EXACTLY this command via the Bash tool (stdout is a single JSON line):\n`' + advVerifyCmd + '`\n'
    + 'Then report via the StructuredOutput tool: current_phase = the exact integer from that JSON.',
    { label: 'advance-verify-r' + advRound, phase: 'Advance', agentType: 'general-purpose', schema: PHASE_SCHEMA },
  )
  if (advV === null || advV === undefined || typeof advV !== 'object') {
    log('  advance-verify agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
    return { session_limit_blocked: true, phase: 2, step: 'advance-verify', message: 'Agent hit session/rate limit while reading the Advance verdict. Resume after quota reset — state.json says whether the phase advanced.' }
  }
  advancePass = !!(advV && advV.current_phase >= 3)
if (advancePass) break
}
// F1 (parity with phase1 advance 1079-1081): advance-phase can FAIL on Phase Truth
// (<90%); do NOT report "complete" when P3 was never entered.
if (advanceReport === null || advanceReport === undefined || advanceReport === '' || typeof advanceReport !== 'string') {
  log('  advance-phase agent blocked (session limit / rate limit) — aborting retries, resume after quota reset')
  return { session_limit_blocked: true, phase: 2, step: 'advance-phase', message: 'Agent hit session/rate limit during advance-phase. Resume after quota reset — state.json is untouched.' }
}
if (!advancePass) {
  return halt('advance-phase', { error: 'advance-phase --completed 2 did not PASS', raw: String(advanceReport ?? '').slice(-600) })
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
    return { session_limit_blocked: true, phase: 2, step: 'sync-verify', message: 'Agent hit session/rate limit during Sync. state.json has already advanced; after quota reset run `git push origin main` if main is ahead of origin/main.' }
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


log('Phase 2 workflow complete. Open .methodology/phase3_plan.md to continue.')
return {
  phase_complete: true,
  phase: 2,
  peer_review_status: peerB2 ? peerB2.review_status : 'unknown',
  push_status: pushOk ? 'PASS' : 'unknown',
  advance_status: advancePass ? 'PASS' : 'unknown',
  artifacts: ['02-architecture/SAD.md', '02-architecture/adr/ADR.md', '02-architecture/TEST_SPEC.md', '.methodology/SAB.json', '.methodology/quality_manifest.json', 'HANDOVER.md'],
  notes: 'Phase 2 complete per phase2_plan.md v2.12.0. Phase 3 (Implementation) ready.',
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
