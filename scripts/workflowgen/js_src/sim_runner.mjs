// sim_runner.mjs — dynamic-workflow simulation testbed (Round 12 站1).
//
// WHY THIS EXISTS: commit cef32c4 (v2.13.3) shipped after v2.13.2 crashed
// every P3 run with a ReferenceError on its very first per-FR verify —
// its own root-cause line: "the test harness has no coverage for the
// dynamic-workflow execution substrate". The 8 generated workflow files
// under .claude/workflows/ only ever executed inside a live E2E run on a
// target project; every edit shipped blind. This runner executes the real
// generated files in Node with the Claude-Code-Workflow globals mocked,
// so the CONTROL FLOW (phase ordering, gate loops, early-return shapes,
// retry bounds, use of runtime-unavailable APIs like spawnSync) is
// exercised on every test run.
//
// HONEST BOUNDARY (do not oversell): this simulates the workflow JS
// runtime's *API surface* (agent/phase/log/args/budget, top-level await,
// top-level return via async-function wrapping). It does NOT simulate the
// OS sandbox, permission walls, real subprocesses, or real LLM behaviour.
// Those are covered by the spawn-substrate preflight probe at run-phase
// entry (Round 12 站0b) and by live E2E runs. The two layers together —
// logic here, substrate there — replace "test in production".
//
// Mocked global surface (measured from the 8 generated files, Round 12):
//   agent(prompt, {label, phase, agentType, schema}) -> scripted response
//   phase(title), log(msg)                           -> event capture
//   args                                             -> opts.args (mutable)
//   budget                                           -> undefined (files
//     guard with `typeof budget !== 'undefined'`)
// No file uses parallel()/pipeline() today; add them here if a future
// generator emits them (the wrapper would otherwise throw ReferenceError,
// which is exactly the class of bug this runner exists to catch).

import { readFile } from 'node:fs/promises'

const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor

/**
 * Execute one generated workflow file under mocked runtime globals.
 *
 * @param {string} filePath absolute path to a .claude/workflows/*.js file
 * @param {(call: {label:string, phase:string, prompt:string, schema:object|undefined, index:number}, events:object) => any} respond
 *        scripted agent responder; return value is what `await agent(...)`
 *        yields inside the workflow (string, object, or null).
 * @param {{args?: object}} [opts]
 * @returns {{result:any, events:{phases:string[], agents:{label:string, phase:string}[], logs:string[]}}}
 *          result === the workflow's top-level return value, or
 *          {__fell_through:true, meta} when the file body ran to the end.
 */
export async function runWorkflow(filePath, respond, opts = {}) {
  const src = await readFile(filePath, 'utf8')
  // The real runtime evaluates the file body with top-level return/await;
  // reproduce that by stripping the single `export ` and wrapping in an
  // async function. Everything else is byte-identical to the shipped file.
  const body = src.replace(/^export const meta/m, 'const meta')
  if (body === src) {
    throw new Error(`no "export const meta" found in ${filePath} — not a workflow file?`)
  }
  const events = { phases: [], agents: [], logs: [] }
  const phaseFn = (title) => { events.phases.push(String(title)) }
  const logFn = (msg) => { events.logs.push(String(msg)) }
  let agentIndex = 0
  const agentFn = async (prompt, options = {}) => {
    const call = {
      label: String(options.label ?? ''),
      phase: String(options.phase ?? ''),
      prompt: String(prompt ?? ''),
      schema: options.schema,
      index: agentIndex++,
    }
    // Round 26: keep the prompt so a test can assert the dispatch wrapper's
    // bookkeeping preamble actually rides along (the flush has no other
    // observable effect inside the sim, which has no shell).
    events.agents.push({ label: call.label, phase: call.phase, prompt: call.prompt })
    return respond(call, events)
  }
  // Runtime semantics: a barrier; a thunk that throws resolves to null.
  const parallelFn = async (thunks) => Promise.all(thunks.map((t) => Promise.resolve().then(t).catch(() => null)))
  // pipeline(items, ...stages): each item runs its stages independently;
  // stage callbacks get (prevResult, originalItem, index); a throw drops it to null.
  const pipelineFn = async (items, ...stages) => Promise.all(items.map(async (item, i) => {
    let v = item
    try { for (const s of stages) v = await s(v, item, i) } catch { return null }
    return v
  }))
  const fn = new AsyncFunction(
    'agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'budget',
    `${body}\n;return { __fell_through: true, meta }`,
  )
  const result = await fn(
    agentFn, parallelFn, pipelineFn, phaseFn, logFn,
    opts.args ?? { repo: '/sim/project' },
    undefined,
  )
  return { result, events }
}

/**
 * Schema-driven happy-path responder with ordered regex overrides.
 *
 * Resolution order per agent call:
 *   1. first override whose `match` tests true against the call label
 *      (respond may be a value or a fn(call, events));
 *   2. schema present -> synthesize a passing object from its shape
 *      (known verdict/rc/ctx/delta shapes first, then a generic
 *      property-type walk);
 *   3. no schema -> a long generic success string (length > the
 *      session-limit guards' `length < 10` checks).
 *
 * @param {{match: RegExp, respond: any}[]} [overrides]
 */
/** Wrap a payload the way `read-file --relay` does (Round 86 站2).
 *
 * The sha is arbitrary here on purpose: `parseRelayFrame` checks that BEGIN
 * and END carry the SAME sha, not that either matches the bytes — it has no
 * crypto and no out-of-band channel, so it can detect a truncated relay and
 * not a fabricated one. A sim that hashed the payload would be asserting a
 * property the shipped code does not have.
 */
export function relayFrame(mode, payload, opts = {}) {
  const sha = opts.sha || 'a'.repeat(64)
  const endSha = opts.endSha || sha
  const bytes = opts.bytes !== undefined ? opts.bytes : Buffer.byteLength(payload, 'utf8')
  const lines = opts.lines !== undefined ? opts.lines : payload.split('\n').length
  return `<<<HARNESS-RELAY v1 mode=${mode} sha256=${sha} bytes=${bytes} lines=${lines}>>>\n`
    + payload.replace(/\n+$/, '') + '\n'
    + `<<<HARNESS-RELAY-END sha256=${endSha}>>>`
}

/** The index shape `_render_index` emits for a file over the ceiling. */
export function relayIndex(path, firstLine, rows = 'LINES         LVL  HEADING\n1-40            1  Intro\n') {
  return relayFrame('index',
    `FILE: ${path}   (341375 bytes, 7464 lines)\nFIRST-LINE: ${firstLine}\n`
    + `This file exceeds the 24576-byte relay ceiling, so this is its\n`
    + `heading index, not its content. Read any range with:\n  sed -n 'START,ENDp' ${path}\n`
    + rows,
    { bytes: 341375, lines: 7464 })
}

// Smallest manifest bug-hunt-targets writes: one target per tier, one threat.
export const SIM_HUNT_TARGETS = {
  high_risk: [{ name: 'auth', path: 'src/auth.py', reasons: ['threat_model:T-01 spoofing'] }],
  standard: [{ name: 'app', path: 'src/app.py' }],
  threat_model: [{ threat_id: 'T-01', category: 'spoofing', description: 'forged key', mitigation: 'hmac compare', path: 'src/auth.py' }],
  mutation_survivors: [],
}

// The pairs bug-hunt-pairs lists for SIM_HUNT_TARGETS, in the workflow's dispatch order, none done.
export const simHuntPairs = (t = SIM_HUNT_TARGETS) => [
  ...t.high_risk.flatMap((m) => ['correctness', 'concurrency', 'resilience'].map((lens) => ({ path: m.path, lens }))),
  ...t.standard.map((m) => ({ path: m.path, lens: 'general' })),
  ...(t.threat_model || []).filter((x) => x.path).map((x) => ({ path: x.path, lens: 'threat-model' })),
].map((p, i) => ({ i, ...p, key: 'simkey' + i, done: false, findings: 0, confirmed: 0 }))

export function makeHappyResponder(overrides = []) {
  return (call, events) => {
    // A resolver round is the simulated fix: Gate 3's pending list is empty after it.
    if (/^hunt-resolve-r/.test(call.label)) events.huntResolved = true
    for (const o of overrides) {
      if (o.match.test(call.label)) {
        const value = (typeof o.respond === 'function') ? o.respond(call, events) : o.respond
        // Foot-gun guard (hit on first p6 probe): a schema call answered
        // with a plain string fails the workflow's object checks — skip
        // string overrides for schema calls and fall through to the
        // schema synthesizer instead.
        if (call.schema && typeof value === 'string') break
        return value
      }
    }
    // A/B machine file loader (phase1/2/6): the workflow validates
    // length >= 50 plus an optional `--expect-prefix "X"` heading anchor
    // embedded in the prompt's read-file command. Synthesize matching
    // content instead of forcing every scenario pack to re-derive it.
    if (/^loadpy-/.test(call.label) && call.prompt.includes('bug_hunt_targets.json')) {
      return relayFrame('content', JSON.stringify(SIM_HUNT_TARGETS))
    }
    if (/^loadpy-/.test(call.label)) {
      const m = call.prompt.match(/--expect-prefix\s+"([^"]+)"/)
      const heading = m ? m[1].replace(/^#\s*/, '') : 'Simulated Document'
      const body = `# ${heading}\n\n` + 'simulated document body for the workflow logic testbed. '.repeat(4)
      return relayFrame('content', body)
    }
    const schema = call.schema
    if (schema && typeof schema === 'object' && schema.properties) {
      const req = Array.isArray(schema.required) ? schema.required : []
      const has = (k) => k in schema.properties
      // hunt-gate-done: a fresh sim has not finalized Gate 3, so the hunt runs.
      if (has('pass') && call.label === 'hunt-gate-done') return { pass: false, reason: '{"qc": false, "last_gate": 2}' }
      if (has('pass') && has('reason')) {
        // VERDICT_SCHEMA family. reason carries the deterministic marker
        // strings some call sites startsWith()/regex on; the happy default
        // covers the common `RC=0` / GATE1 helper cases.
        return { pass: true, reason: 'GATE1_VERIFIED_PASS' }
      }
      if (has('challenge') && has('dim')) {
        // DA_CHALLENGE_SCHEMA: the dim is the one named in the label.
        const m = call.label.match(/^gate4-da-([a-z_]+)-r/)
        return { dim: m ? m[1] : '', challenge: 'simulated challenger critique citing src/app.py:1 '.repeat(3) }
      }
      if (has('pending') && has('test_dir')) {
        // HUNT_PENDING_SCHEMA (Round 115 站2): what bug-hunt-pending reads from the recorded
        // report — confirmed critical/high still open, until a resolver round has run.
        const open = events.huntResolved ? [] : (events.huntRecorded || [])
          .filter((f) => f.confirmed && (f.severity === 'critical' || f.severity === 'high'))
          .map((f, k) => ({ id: f.id || String(f.module) + '#' + (k + 1), severity: f.severity, status: 'open', needs_adjudication: false }))
        return { rc: open.length ? 1 : 0, test_dir: '03-development/tests', pending: open }
      }
      if (has('pairs')) return { rc: 0, pairs: simHuntPairs() }
      if (has('rc') && has('findings') && has('confirmed')) {
        // HUNT_RECORD_SCHEMA: report back what record-bug-hunt would derive.
        // A part echoes its own findings; assemble echoes every part written so far.
        const blocks = [...call.prompt.matchAll(/<<<JSON\n([\s\S]*?)\nJSON>>>/g)]
        if (blocks.length) {
          const fs = blocks.flatMap((m) => JSON.parse(m[1]).findings)
          events.huntRecorded = (events.huntRecorded || []).concat(fs)
          return { rc: 0, findings: fs.length, confirmed: fs.filter((f) => f.confirmed).length,
                   first: fs.length ? fs[0].id : '-', last: fs.length ? fs[fs.length - 1].id : '-' }
        }
        const all = events.huntRecorded || []
        return { rc: 0, findings: all.length, confirmed: all.filter((f) => f.confirmed).length }
      }
      if (has('mitigation_effective')) {
        return { attack_vector: 'sim', attempted_exploit: 'sim', mitigation_effective: true, evidence: 'src/app.py:1',
                 module: 'sim', severity: 'low', title: 'sim', file: 'src/app.py', line_start: 1, reasoning: 'sim', confidence: 'low' }
      }
      if (has('is_real') && has('refutation_attempt')) {
        return { is_real: false, refutation_attempt: 'guard at src/app.py:1', evidence: 'src/app.py:1', severity_agrees: true }
      }
      if (has('findings')) return { findings: [] }
      // bug-hunt-current: no recorded hunt in a fresh sim, so it is stale and the hunt runs.
      if (has('rc') && call.label === 'hunt-current') return { rc: 1 }
      if (has('rc')) {
        // RC family (RC_SCHEMA + ENV_CHECK_SCHEMA). ENV_CHECK_SCHEMA
        // (Round 23) adds a `ready` field for the Bug #127 cross-check;
        // if the schema declares it, include `ready: true` so the
        // generic happy responder doesn't return a schema-invalid
        // `{rc: 0}` to the env-check orchestrator.
        return has('ready') ? { rc: 0, ready: true } : { rc: 0 }
      }
      if (has('fr_ids')) return { fr_ids: ['FR-01'], fr_count: 1 }
      if (has('pass_fr_ids')) {
        // Empty fast-path list -> the full per-FR loop runs, which is the
        // higher-coverage branch for a logic testbed.
        return { pass_fr_ids: [], fail_fr_ids: ['FR-01'] }
      }
      if (has('manifest_qc')) return { manifest_qc: true, d4_rc: 0, detail: 'sim ok' }
      if (has('current_phase')) {
        // PHASE_SCHEMA: every phase's advance-verify checks
        // current_phase >= N+1; 99 satisfies all of them.
        return { current_phase: 99 }
      }
      const out = {}
      for (const [key, spec] of Object.entries(schema.properties)) {
        const t = (spec && spec.type) || 'string'
        if (t === 'boolean') out[key] = true
        else if (t === 'integer' || t === 'number') out[key] = 0
        else if (t === 'array') out[key] = []
        else if (t === 'object') out[key] = {}
        else out[key] = 'SIM_OK'
      }
      for (const k of req) { if (!(k in out)) out[k] = 'SIM_OK' }
      return out
    }
    return 'SIMULATED-OK: step executed successfully in the workflow logic testbed. PASS.'
  }
}

/** Responder that returns null for every agent — the runtime's
 *  session-limit / terminal-API-error shape. */
export const nullResponder = () => null

/**
 * Responder that THROWS at one dispatch label and delegates everywhere else —
 * the runtime's transient-transport-error shape (Round 28).
 *
 * `nullResponder` covers the failure the workflows already model everywhere
 * (`agent()` RESOLVES with null/empty => session limit). This covers the one
 * they mostly do not: `agent()` REJECTS. The workflow runtime does not catch
 * that — a throw the script does not handle kills the whole run and produces
 * no result at all, so the operator sees a dead run with no phase, no reason
 * and no resume point. The 2026-07-30 incident (a transport error 83
 * dispatches / 3h into a run) was exactly this shape.
 *
 * @param {string|RegExp} label exact label, or a pattern to match against it
 * @param {(call:object, events:object)=>any} [base] responder for every other call
 */
export function throwingResponder(label, base = makeHappyResponder()) {
  const hits = (l) => (typeof label === 'string' ? l === label : label.test(l))
  return (call, events) => {
    if (hits(call.label)) {
      throw new Error('API Error: Connection error. (simulated transient transport failure)')
    }
    return base(call, events)
  }
}
