"""Phase 6 (Quality Assurance) workflow assembly — Round 15 station3
extraction from the former monolithic phase_specs.py. See
scripts/workflowgen/spec_shared.py for the cross-phase _render_meta.
"""
from __future__ import annotations

from . import js_blocks as B
from . import spec_shared as S
from .spec_shared import _render_meta

_HEADER_6 = f"""\
// Phase 6 — Quality Assurance (faithful to .methodology/phase6_plan.md v2.12.0)
//
// GENERATED FILE — do not hand-edit. Source of truth:
// scripts/workflowgen/phase_specs.py::generate_phase6() (+ js_blocks.py for
// the blocks shared across phase workflow files). Regenerate with:
//   python3 scripts/workflowgen/generate_workflows.py --write --phase 6
//
// Structure: NO FR loop. Gate 4 ({S.gate_dim_count(4)} dims, tool-scored + artifact-backed DA
// challenge for Tier 3 dims) PLUS Agent B peer review of the QA deliverables
// (both required to exit). Then release notes + final sign-off + git tag + advance.
//
// Playbook lessons: NO import/fs/process, Bash CLI, SCOPE RULES,
// PY = .venv/bin/python, scriptPath launch.
// v4 (2026-07-02): gate verdicts use FLAT schema: (playbook §5.2 rev) — regex
// over LLM prose was the root cause of the #126/#134/#135/#136/ENV_CHECK_RC
// bug class. Heavy orchestrators keep prose narrative; verdicts come from
// schema proxy agents reading harness artifacts (manifest qc, state.json).
// EXCEPTION kept as prose+parser: Peer Review's complex nested verdicts JSON
// (the original v2 schema failure case — heavy-cognition agent + big schema).
"""

_META_PHASES_6 = [
    "Entry & Preflight", "Gate 4", "Release Docs",
    "Peer Review", "Preview Next-Phase", "Tag & Advance", "Sync",
]

# See spec_shared.D4_THRESHOLDS — spec-coverage-check's floor is not a gate
# dimension, so the gate config has nothing to read; it is stated once there
# because this phase's Tag & Advance re-verify needs the same number.
_D4_THRESHOLD_P6 = S.D4_THRESHOLDS[6]

_GATE4_STEPS = [
    "1. G4a: `' + PY + ' ' + REPO + '/harness_cli.py run-gate --gate 4 --phase 6 --project ' + REPO + '` (CRG recon runs inside). Read the printed prompt.",
    (
        "2. A3 DA CHALLENGE (artifact-backed — finalize-gate validates this BEFORE scoring): the workflow has already dispatched one independent CHALLENGER agent per Tier 3 dim; their critiques are in DA CHALLENGES above. For EACH dim copy its `challenge` VERBATIM (do not edit, shorten or replace it) and write your own defence as `response`. Write into .sessi-work/gate4_result.json:\\n"
        "   \"devil_advocate\": {\"architecture\":true,\"readability\":true,\"error_handling\":true,\"documentation\":true,\"performance\":true},\\n"
        "   \"devil_advocate_evidence\": {\"<dim>\": {\"challenger_model\":\"claude\",\"challenge\":\"<≥120 chars actual critique>\",\"response\":\"<≥120 chars defence>\"}, ...}.\\n"
        "   A bare boolean is NOT accepted. A DA challenge documents a design; it does NOT lift a threshold — no dimension is waivable (Round 38). If architecture scores low, fix the structure, or calibrate `crg_excludes` / `crg_cohesion_healthy` in .methodology/harness_config.json (committed, so CI applies it too)."
    ),
    (
        "3. G4b: Evaluate ALL Gate 4 dimensions inline per ' + REPO + '/harness/harness/ssi/prompts/evaluate_dimension.md → .sessi-work/gate4_result.json.\\n"
        f"{S.render_dimension_table(4)}"
        "   Fix failing dims at ROOT CAUSE in code.\\n"
        "   CITATION REQUIRED: any tool_evidence sentence that names a specific NFR/FR as the CAUSE of a skip or failure (e.g. \"N skipped for feature-flagged NFR-08\") must be verified per-skip against the actual docstring/name tag of that test before being written — do NOT attribute a whole skip count to one NFR without checking each skipped test individually; a wrong blanket attribution is a fabrication, not a summary.\\n"
        "   mutation_testing re-run MUST be BACKGROUNDED (mutmut can take up to 3600s; a synchronous call is silently truncated at ~10min, which is exactly how a fabricated score happens):\\n"
        "   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py mutation-test-score --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/mutation_g4_r' + round + '.log 2>&1 & echo $!` — note the PID.\\n"
        f"   b. Poll every {S.POLL_INTERVAL_S}s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap {S.mutation_poll_cap()} polls / ~60min). Past cap → `kill <PID>`, record TIMEOUT for mutation_testing — never hand-write a score.\\n"
        "   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/mutation_g4_r' + round + '.log`; this already wrote ' + REPO + '/.methodology/mutation_score.json — read it back, never author it."
    ),
    (
        "4. D4 — run BACKGROUNDED (can exceed the Bash tool\\'s ~10-min synchronous default; a truncated call must not be read as passing/excluded). Runs BEFORE G4c so any fix lands in the G4c commit (Round 26: a D4 fix landing AFTER finalize-gate committed was left uncommitted):\\n"
        f"   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold {_D4_THRESHOLD_P6} > ' + WRITE_SCOPE_TMP + '/d4_g4_r' + round + '.log 2>&1 & echo $!` — note the PID.\\n"
        f"   b. Poll every {S.POLL_INTERVAL_S}s: `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE` (cap {S.d4_poll_cap()} polls / ~20min). Past cap → `kill <PID>`, report D4 as TIMEOUT — never invent a test\\'s delivered/excluded status.\\n"
        "   c. DONE → `cat ' + WRITE_SCOPE_TMP + '/d4_g4_r' + round + '.log`. FAIL → add tests, re-run this backgrounded step."
    ),
    "5. CRG-ARCH: `' + PY + ' ' + REPO + '/harness_cli.py crg-arch-check --project ' + REPO + '`. CI enforces this as an absolute floor on every push, independent of the Gate 4 composite score. FAIL → the crg-arch-check output lists the low-cohesion communities / oversized functions; fix the underlying architecture issue, re-run. Also runs BEFORE G4c so any fix lands in the G4c commit.",
    (
        "6. G4c — run BACKGROUNDED (writes QUALITY_REPORT.md + HANDOVER.md + pushes on PASS; also the commit point for any code/test fixes from steps 3-5 above — same class of risk as GATE2\\'s G2c, a single opaque Bash call with no visible output until it returns is exactly the shape the 180s stall watchdog kills):\\n"
        "   a. Launch: `' + TMP_MK + 'nohup ' + PY + ' ' + REPO + '/harness_cli.py finalize-gate --gate 4 --phase 6 --project ' + REPO + ' > ' + WRITE_SCOPE_TMP + '/gate4_finalize_r' + round + '.log 2>&1 & echo $!` — note the printed PID.\\n"
        "   b. Poll: every 15s run `kill -0 <PID> 2>/dev/null && echo RUNNING || echo DONE`. Repeat until DONE (cap 40 polls / ~10min). Still RUNNING past the cap → `kill <PID>` (reaps the whole tree), report \"GATE4: TIMEOUT\".\\n"
        "   c. Once DONE: `cat ' + WRITE_SCOPE_TMP + '/gate4_finalize_r' + round + '.log` for the full output — identical to what a synchronous run would have printed.\\n"
    ),
]

_GATE4_SCOPE_RULES = (
    "- DO NOT generate RELEASE_NOTES/FINAL_SIGN_OFF (next phase) or run advance-phase / git tag.\\n"
    "- DO NOT edit gate4_result.json, mutation_score.json, or any evidence file to "
    "fake/reconstruct a score — fix code (a DA `response` is the only hand-authored "
    "part; a DA `challenge` is copied verbatim from DA CHALLENGES), or record TIMEOUT if a backgrounded call genuinely times out.\\n"
    "- DO NOT cite a framework exclusion/deferral rule you cannot point to in "
    "harness source — an uncited shortfall is real.\\n"
    "- DO NOT hand-write or rewrite 06-quality/QUALITY_REPORT.md — finalize-gate is its sole author and now renders DA-waiver dimensions correctly (raw score + PASS (DA-waiver)); a hand-edited copy only creates an uncommitted second source.\\n"
    "- DO NOT run scripts/build_traceability.py directly against the project root, and DO NOT hand-author TRACEABILITY_MATRIX.overlay.yaml overrides — the canonical matrix is 01-requirements/TRACEABILITY_MATRIX.md, auto-refreshed by advance-phase; a root-level copy or a hand-written overlay only creates an untracked duplicate with no effect on this gate.\\n"
    "- DO NOT modify harness/ (HR-17).\\n"
    "- ONLY run-gate/DA-defence/eval/finalize/spec-coverage/crg-arch-check + code fixes."
)


_DA_DIMS = ("architecture", "readability", "error_handling", "documentation", "performance")

# A3. A workflow agent() child has no Agent tool, so the orchestrator cannot
# dispatch its own challengers; the script fans them out and hands over the text.
_GATE4_DA_PRELUDE = (
    "  const DA_DIMS = " + repr(list(_DA_DIMS)).replace('"', "'") + "\n"
    "  const daPrompt = (dim) => 'YOU ARE THE GATE-4 DEVIL\\'S ADVOCATE for \"' + dim + '\", ROUND ' + round + '. REPO: ' + REPO + '\\n'\n"
    "    + 'Read the source and ' + REPO + '/.methodology/gate_evidence/ for this dim; write the strongest critique of its design and of how it is measured (>=120 chars, cite file:line you read). StructuredOutput: dim = \"' + dim + '\", challenge = the critique. READ ONLY — edit nothing, run no git/gate commands, never touch harness/.'\n"
    "  const daOk = (dim, r) => !!(r && r.dim === dim && String(r.challenge || '').trim().length >= 120)\n"
    "  const daAsk = async (dim, sfx) => await agent(daPrompt(dim), { label: 'gate4-da-' + dim + '-r' + round + sfx, phase: 'Gate 4', agentType: 'general-purpose', schema: DA_CHALLENGE_SCHEMA })\n"
    "  const daRaw = await __fanout(() => parallel(DA_DIMS.map((dim) => () => daAsk(dim, ''))))\n"
    "  for (let i = 0; i < DA_DIMS.length; i++) if (!daOk(DA_DIMS[i], daRaw[i])) daRaw[i] = await daAsk(DA_DIMS[i], '-retry')\n"
    "  const daMissing = DA_DIMS.filter((dim, i) => !daOk(dim, daRaw[i]))\n"
    "  if (daMissing.length) return halt('gate4-da', { error: 'Gate 4 round ' + round + ': no valid DA challenge for ' + daMissing.join(', ') + ' after a retry — challenger dispatch failure, not a quality result; relaunch', owner: 'infra' })\n"
    "  const daChallenges = DA_DIMS.map((dim, i) => ({ dim: dim, challenge: String(daRaw[i].challenge).trim() }))\n"
)
_GATE4_DA_CONTEXT = "    + 'DA CHALLENGES (one independent challenger agent per dim, dispatched by the workflow):\\n' + JSON.stringify(daChallenges) + '\\n\\n'\n"


def _render_phase6_entry_preflight() -> str:
    return (
        B.render_phase_header("Entry & Preflight")
        + "log('ENTRY-CHECK Gate3 + P5 artifacts + D4-precheck 90% + run-phase 6 + handoff + CI')\n"
        + "const preflightReport = await agent(\n"
        + "  'YOU ARE THE PHASE-6 PREFLIGHT ORCHESTRATOR. Run bash in order; report.\\n'\n"
        + "  + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "  + 'Steps:\\n'\n"
        + "  + '1. ENTRY-CHECK: run EXACTLY this bash command to verify Gate 3 status (do NOT rely on reading the file yourself — use the command output):\\n`' + PY + ' -c \"import json; m=json.load(open(\\'' + REPO + '/.methodology/quality_manifest.json\\')); g3=(m.get(\\'gate_results\\',{}) or {}).get(\\'gate3\\',{}) or {}; print(\\'GATE_VERIFIED\\' if isinstance(g3,dict) and g3.get(\\'quality_complete\\') is True else \\'GATE_MISSING\\')\"`\\nIf GATE_MISSING → FAIL (return to Phase 4).\\n'\n"
        + f"  + '2. D4-PRECHECK: `' + PY + ' ' + REPO + '/harness_cli.py spec-coverage-check --project ' + REPO + ' --threshold {_D4_THRESHOLD_P6}`. Gate 4 blocks at {_D4_THRESHOLD_P6:g}% — if below, ADD missing test implementations NOW. Do NOT proceed until this passes.\\n'\n"
        + "  + '3. CRG-PRECHECK: `' + PY + ' ' + REPO + '/harness_cli.py crg-arch-check --project ' + REPO + '`. CI enforces this as an absolute floor independent of the Gate 4 composite — if it FAILs, FIX the underlying architecture issue NOW (the command prints the floor it applied). Do NOT proceed until this passes.\\n'\n"
        + "  + '4. PREFLIGHT: `' + PY + ' ' + REPO + '/harness_cli.py run-phase --phase 6 --project ' + REPO + '`. FAIL → fix, re-run (max 3). Also fix if reported: reliability lint (subprocess timeout / mkstemp / TOCTOU / sleep-in-async), config liveness (env keys absent from .env.example; a default in code that is not the one SPEC.md states — change the code, never SPEC.md), attestation missing/mismatch (build-trace-attestation --write + commit; re-run until \"Attestation: clean\").\\n'\n"
        + "  + '5. HANDOFF: `' + PY + ' ' + REPO + '/harness_cli.py validate-handoff --from-phase 5 --project ' + REPO + '`. Must exit 0.\\n'\n"
        + "  + '6. PREFLIGHT-CI: confirm `' + REPO + '/.github/workflows/harness_quality_gate.yml` (CI workflow) + `' + REPO + '/.git/hooks/prepare-commit-msg` (git hook) both exist; confirm state.json current_phase=6. If stale: `init-project --phase 6 --project ' + REPO + ' --overwrite`.\\n'\n"
        + "  + '7. PHASE-CONTEXT (load-context): `mkdir -p ' + REPO + '/.sessi-work && ' + PY + ' ' + REPO + '/harness_cli.py load-context --phase 6 --project ' + REPO + ' --json > ' + REPO + '/.sessi-work/phase6_ctx.json`.\\n\\n'\n"
        + "  + '8. READ THE LESSONS BLOCK (advisory, not a gate): Bash `cat ' + REPO + '/.sessi-work/phase6_ctx.json` and READ the `lessons` field (compact markdown, \"\" if none). DO NOT repeat those past failure modes in this preflight or any follow-up P6 work. (Direction C — past lessons injection)\\n\\n'\n"
        + "  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if ALL 7 must-succeed steps succeeded; step 8 is read-only advisory. reason = one-line summary (on FAIL: which step + verbatim error tail).\\n\\n'\n"
        + "  + 'SCOPE RULES:\\n- DO NOT run run-gate / generate release docs / peer review.\\n- DO NOT run advance-phase / git tag.\\n- DO NOT modify harness/.\\n- ONLY preflight commands + load-context + spec-coverage/crg-arch-check fixes.',\n"
        + "  { label: 'preflight', phase: 'Entry & Preflight', agentType: 'general-purpose', schema: VERDICT_SCHEMA },\n"
        + ")\n"
        + "if (!(preflightReport && preflightReport.pass === true)) {\n"
        + "  return halt('preflight', { error: 'Phase 6 preflight did not PASS', reason: preflightReport ? String(preflightReport.reason ?? '').slice(-600) : 'agent returned null (skipped or terminal API error)' })\n"
        + "}\n"
    )


def _render_phase6_release_docs() -> str:
    return (
        B.render_phase_header("Release Docs")
        + "log('Generate RELEASE_NOTES.md + FINAL_SIGN_OFF.md (reference Gate 4 score + provenance)')\n"
        + "const releaseReport = await agent(\n"
        + "  'YOU ARE THE P6 RELEASE AUTHOR. Generate the release deliverables (after Gate 4 PASS).\\n'\n"
        + "  + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "  + 'Steps:\\n'\n"
        + "  + '1. G4e RELEASE_NOTES: write ' + REPO + '/RELEASE_NOTES.md (project root). Summarise changes since the prior release. Include: version, date, FR list, Gate 4 composite score (read from .methodology/quality_manifest.json — persistent SoT, per phase6_plan.md v2.12.0), known limitations. Reference 06-quality/QUALITY_REPORT.md (auto-generated by G4c).\\n'\n"
        + "  + '2. G4f FINAL_SIGN_OFF: write ' + REPO + '/FINAL_SIGN_OFF.md (project root). Include: project name, completion date, Gate 4 composite score, sign-off statement. MUST reference 05-verification/VERIFICATION_REPORT.md (verification provenance) and 05-verification/BASELINE.md (P5 system baseline).\\n\\n'\n"
        + "  + 'CITATION REQUIRED: any commit you cite by hash/label (e.g. \"Gate 3 release\") must be verified against the actual `git log --format=%H %h %s` subject line for that hash BEFORE writing it — do NOT infer or assume which Gate a commit belongs to from its position in history. Any claim about mutation-testing scores or coverage MUST point to a real artifact you actually read (e.g. a specific gate_results/*.json field, or `.mutmut-cache`) — if no such artifact exists, say so explicitly (e.g. \"not run\") instead of writing an unverifiable claim.\\n\\n'\n"
        + "  + 'Verdict: report via the StructuredOutput tool — pass=true ONLY if both docs were written with the required references; reason = one-line summary.\\n\\n'\n"
        + "  + 'SCOPE RULES:\\n- DO NOT run advance-phase / git tag / peer review dispatch.\\n- DO NOT modify harness/.\\n- DO NOT re-run Gate 4.\\n- ONLY generate RELEASE_NOTES.md + FINAL_SIGN_OFF.md.',\n"
        + "  { label: 'release-docs', phase: 'Release Docs', agentType: 'general-purpose', schema: VERDICT_SCHEMA },\n"
        + ")\n"
        + "if (!(releaseReport && releaseReport.pass === true)) {\n"
        + "  return halt('release-docs', { error: 'Phase 6 release docs did not PASS', reason: releaseReport ? String(releaseReport.reason ?? '').slice(-500) : 'agent returned null' })\n"
        + "}\n"
    )


def _render_phase6_peer_review() -> str:
    return (
        B.render_phase_header("Peer Review")
        + "log('Agent B reviews 4 deliverables; workflow writes 4 approval JSON via persistApproval (Class C)')\n"
        + "\n"
        + "// v22-era 4 deliverables advanced-phase expects (harness_cli.py:_PHASE_DELIVERABLES[6]).\n"
        + "const peerDeliverables = ['QUALITY_REPORT.md', 'RELEASE_NOTES.md', 'FINAL_SIGN_OFF.md', 'quality_manifest']\n"
        + "\n"

        + "let peerVerdict = null, __peerRuns = 0\n"
        + "async function p6PeerReview() {\n"
        + "peerVerdict = null\n"
        + "const __run = ++__peerRuns\n"
        + "for (let attempt = 1; attempt <= MAX_OUTER_ATTEMPTS_PEER; attempt++) {\n"
        + "  const peerReport = await agent(\n"
        + "    'YOU ARE AGENT B (TECH_LEAD reviewer) for the Phase 6 Gate 4 deliverables (HR-01).\\n'\n"
        + "    + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "    + 'Steps:\\n'\n"
        + "    + '1. Review 06-quality/QUALITY_REPORT.md, RELEASE_NOTES.md, FINAL_SIGN_OFF.md (read them via Bash cat for exact content).\\n'\n"
        + "    + '2. Cross-check .methodology/quality_manifest.json Gate 4 scoring logic. Reference 05-verification/VERIFICATION_REPORT.md and 05-verification/BASELINE.md for historical traceability.\\n'\n"
        + "    + '3. If any deliverable warrants REJECT or has medium/high gaps: fix the deliverable (or escalate), then re-review.\\n\\n'\n"
        + "    + 'Output ONLY a single JSON object (no other text, no markdown fences) in your final message:\\n'\n"
        + B.render_citation_contract_line()
        + "    + '{\"verdicts\": [\\n'\n"
        + "    + '  {\"deliverable\":\"QUALITY_REPORT.md\",\"review_status\":\"APPROVE\",\"reason\":\"<concise>\",\"citations\":[\"file:line\"],\"docs_embedded\":[\"QUALITY_REPORT.md\",\"RELEASE_NOTES.md\",\"FINAL_SIGN_OFF.md\",\"VERIFICATION_REPORT.md\"],\"gaps\":[]},\\n'\n"
        + "    + '  {\"deliverable\":\"RELEASE_NOTES.md\",\"review_status\":\"APPROVE\",\"reason\":\"<concise>\",\"citations\":[\"file:line\"],\"docs_embedded\":[\"QUALITY_REPORT.md\",\"RELEASE_NOTES.md\",\"FINAL_SIGN_OFF.md\",\"VERIFICATION_REPORT.md\"],\"gaps\":[]},\\n'\n"
        + "    + '  {\"deliverable\":\"FINAL_SIGN_OFF.md\",\"review_status\":\"APPROVE\",\"reason\":\"<concise>\",\"citations\":[\"file:line\"],\"docs_embedded\":[\"QUALITY_REPORT.md\",\"RELEASE_NOTES.md\",\"FINAL_SIGN_OFF.md\",\"VERIFICATION_REPORT.md\"],\"gaps\":[]},\\n'\n"
        + "    + '  {\"deliverable\":\"quality_manifest\",\"review_status\":\"APPROVE\",\"reason\":\"<concise>\",\"citations\":[\"file:line\"],\"docs_embedded\":[\"QUALITY_REPORT.md\",\"RELEASE_NOTES.md\",\"FINAL_SIGN_OFF.md\",\"VERIFICATION_REPORT.md\"],\"gaps\":[]}\\n'\n"
        + "    + ']}\\n'\n"
        + "    + 'CRITICAL: \"docs_embedded\" must list ALL 4 required embedded docs (QUALITY_REPORT.md, RELEASE_NOTES.md, FINAL_SIGN_OFF.md, VERIFICATION_REPORT.md) — NOT just the deliverable being reviewed. The harness _verify_agent_b_approvals_core checks every verdict includes every required doc (Bug v26 basename-match contract).\\n'\n"
        + "    + 'Each \"reason\" must be ≥100 chars of substantive justification (not \"APPROVE\" or one-word). Each \"gaps\" array is empty when review_status is APPROVE. Each \"citations\" must include ≥1 file:line you actually cat-ed.\\n'\n"
        + "    + '\"review_status\" MUST be exactly \"APPROVE\" or \"REJECT\" (case-sensitive) — no other spelling or synonym (e.g. \"APPROVED\", \"Approve\", \"PASS\") is accepted.\\n\\n'\n"
        + "    + 'SCOPE RULES:\\n- DO NOT run advance-phase / git tag / run-gate.\\n- DO NOT modify harness/ (HR-17).\\n- DO NOT write any files (workflow writes approval JSON; you only review content).',\n"
        + "    { label: 'peer-review-r' + attempt + (__run > 1 ? '-x' + __run : ''), phase: 'Peer Review', agentType: 'general-purpose' },\n"
        + "  )\n"
        + "  // parseAgentJson lives at top of file (same pattern as phase1+phase2)\n"
        + "  try {\n"
        + "    const parsed = parseAgentJson(peerReport, 'PeerB-r' + attempt)\n"
        + "    if (!parsed || !Array.isArray(parsed.verdicts) || parsed.verdicts.length !== peerDeliverables.length) {\n"
        + "      throw new Error('verdicts[] missing or wrong length (expected ' + peerDeliverables.length + ')')\n"
        + "    }\n"
        + "    // Sanity: each verdict must be for one of our 4 deliverables\n"
        + "    for (const v of parsed.verdicts) {\n"
        + "      if (!peerDeliverables.includes(v.deliverable)) {\n"
        + "        throw new Error('unknown deliverable in verdict: ' + v.deliverable)\n"
        + "      }\n"
        + "      if (!v.reason || String(v.reason).trim().length < 100) {\n"
        + "        throw new Error('verdict for ' + v.deliverable + ' has reason < 100 chars')\n"
        + "      }\n"
        + "      if (!Array.isArray(v.citations) || v.citations.length < 1) {\n"
        + "        throw new Error('verdict for ' + v.deliverable + ' has empty citations[] — agent_b_approvals.py hard-blocks this at advance-phase')\n"
        + "      }\n"
        + "      // review_status must be exactly one of the harness's canonical enum\n"
        + "      // (schemas/b_review.schema.json) — an off-contract value (e.g. LLM\n"
        + "      // writes \"APPROVED\" instead of \"APPROVE\") must retry via the outer\n"
        + "      // attempt loop, not silently reach allApproved and mis-escalate as if\n"
        + "      // it were a real REJECT with no diagnostic pointing at the typo.\n"
        + "      if (!['APPROVE', 'REJECT', 'CANCELLED'].includes(v.review_status)) {\n"
        + "        throw new Error('verdict for ' + v.deliverable + ' has invalid review_status: ' + JSON.stringify(v.review_status) + ' (must be APPROVE/REJECT/CANCELLED per schemas/b_review.schema.json)')\n"
        + "      }\n"
        + "    }\n"
        + "    peerVerdict = parsed\n"
        + "    log('  peer review verdict parsed (round ' + attempt + '/' + MAX_OUTER_ATTEMPTS_PEER + ')')\n"
        + "    break\n"
        + "  } catch (e) {\n"
        + "    log('  Peer B parse failed: ' + String(e.message ?? e).slice(0, 120) + ' — retrying')\n"
        + "    if (attempt === MAX_OUTER_ATTEMPTS_PEER) {\n"
        + "      return halt('peer-review', { error: 'Peer B parse failed after ' + MAX_OUTER_ATTEMPTS_PEER + ' rounds', detail: String(e.message ?? e).slice(0, 400) })\n"
        + "    }\n"
        + "  }\n"
        + "}\n"
        + "if (!peerVerdict) {\n"
        + "  return halt('peer-review', { error: 'Peer B did not produce valid verdict' })\n"
        + "}\n"
        + "\n"
        + "// T1-B: check whether ALL verdicts are APPROVE (no REJECT, no medium/high gaps).\n"
        + "// Previously the workflow wrote all 4 approvals unconditionally regardless of\n"
        + "// review_status — a REJECT verdict would be committed to disk with no escalation.\n"
        + "const allApproved = peerVerdict.verdicts.every(function (v) {\n"
        + "  if (v.review_status !== 'APPROVE') return false\n"
        + "  return !(v.gaps || []).some(function (g) { return g.severity === 'medium' || g.severity === 'high' })\n"
        + "})\n"
        + "if (!allApproved) {\n"
        + "  return halt('peer-review', { error: 'HR-08: Phase 6 Peer Review had REJECT or unresolved medium/high gaps — escalate to human (previously this was silently ignored; T1-B adds the check)', peerVerdict: peerVerdict })\n"
        + "}\n"
        + "\n"
        + "// Workflow writes 4 approval JSON files via persistApproval (Class C).\n"
        + "// This avoids the v33b-class double-encode bug where a sub-agent emitting a\n"
        + "// JSON string-of-string was accepted by `size >= 10 bytes` verify but later\n"
        + "// failed at advance-phase _verify_agent_b_approvals_core (data.get on str).\n"
        + "for (const v of peerVerdict.verdicts) {\n"
        + "  await persistApproval(v.deliverable, v)\n"
        + "}\n"
        + "return null\n"
        + "}\n"
        + "{ const __pr = await p6PeerReview(); if (__pr) return __pr }\n"
    )


def _render_phase6_tag_advance() -> str:
    return (
        B.render_phase_header("Tag & Advance")
        + "log('git tag (Gate 4 score) + advance-phase --completed 6')\n"
        + "// Round loop (2026-07-02 audit finding, ported from phase3): advance-phase\n"
        + "// enforces more independent checks than any single prompt can safely\n"
        + "// enumerate, and a static checklist goes stale the moment harness adds or\n"
        + "// changes one. advance-phase is idempotent (preflight runs before any\n"
        + "// FSM/state write), so the robust fix is an outer retry loop where the\n"
        + "// agent reads advance-phase's own [BLOCKED] output each round instead of\n"
        + "// guessing in advance. The git-tag step is safe to repeat because\n"
        + "// gate4-tag is itself idempotent (Round 95: it exits 0 without\n"
        + "// re-creating a tag whose name is already taken), not because a step\n"
        + "// here remembers to skip it.\n"
        + "let advancePass = false, advanceReport = ''\n"
        + "const ADVANCE_MAX_ROUNDS = 5\n"
        + "for (let round = 1; round <= ADVANCE_MAX_ROUNDS; round++) {\n"
        + "  log('  Tag & Advance round ' + round + '/' + ADVANCE_MAX_ROUNDS)\n"

        + "  { const cr = await reviewChangedDeliverables(6, { phase: 'Tag & Advance' }); if (cr && cr.halt_step) return cr }\n"
        + "  { const st = await reReviewStaleApprovals(6, 'Tag & Advance', () => p6PeerReview()); if (st && st.halt_step) return st }\n"
        + "  // Manifest integrity: enforced by advance-phase itself since Round 22 站2\n"
        + "  // (cli/phase_cmds.py::_advance_prechecks, exit 27 with the restore command\n"
        + "  // in its [BLOCKED] message). It runs first, before any other precheck, and\n"
        + "  // on every round because advance-phase is idempotent — same guarantee the\n"
        + "  // per-round dispatch here used to buy, minus the dispatch, and now covering\n"
        + "  // the human/CI callers this loop never could.\n"
        + "  advanceReport = await agent(\n"
        + "    'YOU ARE THE PHASE-6 EXIT ORCHESTRATOR. Tag the Gate 4 release + advance to Phase 7. ROUND ' + round + '.\\n'\n"
        + "    + 'REPO: ' + REPO + '\\nPYTHON: ' + PY + '\\n\\n'\n"
        + "    + 'Steps:\\n'\n"
        # Round 95: rendered from the shared source, not typed. Round 93 fixed
        # this line's `OR a tag exists` clause in P6's hand-rolled copy; a copy
        # that can be fixed is a copy that can drift again, and the tag check
        # it left behind is unnecessary now that gate4-tag is idempotent.
        + B.render_advance_guard_step(7)
        # Round 69 站1: this phase is the reason the rule exists — Release Docs
        # writes two root deliverables AFTER the Gate 4 verdict is recorded.
        # Rendered, not typed, so it stays equal to what render_advance_loop
        # gives P3 and P4.
        + f"    + '1. {B.render_exit_gate_reverify_step(6)}\\n'\n"
        + "    + '2. GIT-TAG: `' + PY + ' ' + REPO + '/harness_cli.py gate4-tag --project ' + REPO + '` then `git -C ' + REPO + ' push origin --tags`. gate4-tag reads composite_score from gate4_result.json (the same score finalize-gate computed and persisted), formats the tag, and creates it — it exits 0 without re-creating when that tag already exists, so run BOTH commands every round: the push is the only place the release tag reaches origin (advance-phase pushes HEAD, not tags). Do NOT hand-build the tag command — gate4-tag is the single source of truth for tag naming and score extraction.\\n'\n"
        + "    + '3. advance-phase: `' + PY + ' ' + REPO + '/harness_cli.py advance-phase --completed 6 --project ' + REPO + '`\\n'\n"
        + "    + '   advance-phase independently re-verifies EVERYTHING before it will advance — its own output tells you exactly what is missing. If it prints \"[BLOCKED] ...\", that message IS the fix instruction: read it verbatim and do exactly what it says, then re-run this same advance-phase command. Do NOT guess what might be wrong — trust only what advance-phase itself reports. It is safe to re-run repeatedly within this round.\\n'\n"
        + "    + '4. Read ' + REPO + '/.methodology/state.json; confirm current_phase = 7 (advance-phase atomically writes state.json when complete).\\n\\n'\n"
        + B.render_advance_prior_round()
        + f"    + '{B.ADVANCE_FINAL_LINE}'\n"
        + "    + 'If still FAIL after exhausting this round\\'s turn, report the LAST [BLOCKED] message verbatim so the next round starts from where this one left off. PHASE_7_PLAN: ' + REPO + '/.methodology/phase7_plan.md\\n\\n'\n"
        + "    + 'SCOPE RULES:\\n- DO NOT re-run run-gate / finalize-gate or re-author release docs (step 1 re-records the verdict; it does not re-score the gate).\\n- DO NOT use --no-verify.\\n- DO NOT modify harness/ (HR-17).\\n- ONLY verify-gate + git tag + advance-phase + verify HANDOVER.md + the specific fixes advance-phase\\'s own output asked for.\\n- Any diagnostic/debug script MUST be written under .sessi-work/tmp/ (never repo root or source dirs) and self-cleaned before you exit.',\n"
        + "    { label: 'tag-advance-r' + round, phase: 'Tag & Advance', agentType: 'general-purpose' },\n"
        + "  )\n"
        + S.render_session_block_guard(
            'advanceReport', 'tag-advance', 6,
            message=B.advance_session_block_message('Tag & Advance'),
        )
        + B.render_advance_verdict(7, 'round', 'Tag & Advance')
        + "  if (advancePass) { log('  Tag & Advance PASS [harness-verified: state.json current_phase=' + advV.current_phase + ']'); break }\n"
        + B.render_advance_escalation('tag-and-advance')
        + "  log('  Tag & Advance not yet PASS [state.json current_phase=' + (advV ? advV.current_phase : '?') + '] — retry round ' + (round + 1))\n"
        + "}\n"
        + "\n"
        + "if (!advancePass) {\n"
        + "  return halt('tag-and-advance', { error: 'Tag & Advance did not PASS in ' + ADVANCE_MAX_ROUNDS + ' rounds — check HANDOVER.md + state.json + the last [BLOCKED] message below. If Phase 7 is confirmed, resume workflow to verify.', raw: String(advanceReport ?? '').slice(-600) })\n"
        + "}\n"
    )


def render_run_gate4() -> str:
    """The Gate 4 loop as `runGate4(box)`: null on PASS, else the halt to return.

    Round 132 站6: Phase 6 runs it as its exit gate, Phase 8 again when code
    moved after that PASS (`box.fresh`, since `last_gate >= 4` would skip it).
    `--phase 6` in its commands names the phase Gate 4 closes, not the caller.
    """
    block = B.render_gate_loop(
        gate_num=4, phase=6,
        log_msg=f"Gate 4 full-project eval ({S.render_gate_dims_summary(4)})",
        prompt_steps=_GATE4_STEPS,
        pass_line_desc=S.render_gate_pass_line(
            4, d4_threshold=_D4_THRESHOLD_P6,
            extra=" AND DA artifacts present"),
        scope_rules=_GATE4_SCOPE_RULES,
        d4_threshold=_D4_THRESHOLD_P6,
        on_fail_error_msg="Gate 4 did not PASS in 3 rounds (HR-08; write deferred_fixes.md + escalate to human)",
        include_manifest_integrity=False,
        deferred_fixes_step=B.render_deferred_fixes_step(
            gate_num=4, phase=6, d4_threshold=_D4_THRESHOLD_P6,
        ),
        wrap_try_catch=True,
        orchestrator_desc="Phase 6 — full project quality",
        pre_gate_note="Pre-Gate: confirm all FRs merged to main + no open critical/high from Gate 3.",
        include_finalize_note=False,
        round_prelude=_GATE4_DA_PRELUDE,
        prompt_context=_GATE4_DA_CONTEXT,
    )
    head = "let gate4Pass = false"
    precheck = "Gate 4 pre-flight GUARD"
    if block.count("phase('Gate 4')") != 1 or head not in block or precheck not in block:
        raise AssertionError("render_gate_loop's shape moved — fix render_run_gate4")
    block = block.replace("phase('Gate 4')", "phase(box.phase)").replace("phase: 'Gate 4'", "phase: box.phase")
    guard = block.index("{\n  const _precheckCmd")
    block = block[:guard] + "if (!box.fresh) " + block[guard:]
    return "async function runGate4(box) {\n" + block + "return null\n}\n"


def generate_phase6() -> str:
    parts = [
        _HEADER_6,
        "",
        _render_meta(
            name="phase6-quality",
            description=(
                f"Phase 6 Quality — Gate 4 ({S.gate_dim_count(4)} dims + DA challenge) + Agent B peer review "
                "+ release notes/sign-off + git tag (phase6_plan.md v2.12.0)"
            ),
            phases=_META_PHASES_6,
        ),
        "",
        B.RESOLVE_REPO_BLOCK + B.REPO_LOG_LINE,
        # Round 12 站1: MAX_OUTER_ATTEMPTS declaration — the station-4 A/B
        # unification injected the shared persistApproval body (which reads
        # this file-level constant, declared in phase1/phase2's own specs)
        # into phase6 WITHOUT the declaration; phase6's pre-migration
        # writeApprovalJson used a local `const MAX = 3` instead. First sim
        # testbed run caught the ReferenceError at the first approval write
        # (after peer review already passed — the most expensive spot).
        "const MAX_OUTER_ATTEMPTS = 3\n"
        + B.render_persist_approval(
            synthesize_reason=False, use_schema_verdict=True,
            label_prefix="write-approval", phase_label="Peer Review",
        ) + B.render_stale_rereview()
        + "const MAX_OUTER_ATTEMPTS_PEER = 3  // peer-review dispatch retry at orchestrator level\n"
        + B.BUDGET_GUARD_BLOCK,
        B.WRITE_SCOPE_BLOCK,
        "",
        B.render_schemas(["VERDICT_SCHEMA", "RC_SCHEMA", "GATE_VERIFY_SCHEMA", "PHASE_SCHEMA", "DA_CHALLENGE_SCHEMA"]),
        B.render_change_review(),  # Round 114 站6
        B.render_json_utils(),
        _render_phase6_entry_preflight(),
        render_run_gate4(),
        "{ const g = await runGate4({ phase: 'Gate 4' }); if (g) return g }\n",
        _render_phase6_release_docs(),
        _render_phase6_peer_review(),
        B.render_preview_next_phase(6),
        _render_phase6_tag_advance(),
        B.render_sync_verified(6),
        (
            "\nlog('Phase 6 workflow complete. Open .methodology/phase7_plan.md to continue.')\n"
            "return {\n"
            + S.render_phase_complete_marker()
            +
            "  phase: 6,\n"
            "  gate4_status: 'PASS',\n"
            "  // Pre-existing latent bug fixed 2026-07-02: this line referenced `peerReport`,\n"
            "  // a for-block const out of scope here — the final return would have thrown\n"
            "  // ReferenceError after everything passed. peerVerdict is the in-scope truth.\n"
            "  peer_review_status: (peerVerdict && Array.isArray(peerVerdict.verdicts) && peerVerdict.verdicts.every(v => v.review_status === 'APPROVE')) ? 'APPROVE' : 'unknown',\n"
            "  advance_status: 'PASS',\n"
            "  artifacts: ['06-quality/QUALITY_REPORT.md', 'RELEASE_NOTES.md', 'FINAL_SIGN_OFF.md', '.methodology/agent_b_approvals/', '.sessi-work/gate4_result.json', '.methodology/quality_manifest.json', 'HANDOVER.md'],\n"
            "  notes: 'Phase 6 complete per phase6_plan.md v2.12.0. Gate 4 PASS + Agent B peer review APPROVE. Phase 7 (Risk Management) ready.',\n"
            "}\n"
        ),
    ]
    return "\n".join(p for p in parts if p is not None)
