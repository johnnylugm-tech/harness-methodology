"""Round 12 站2c — dispatch-determinism registry for the 8 workflow files.

Every `agent()` dispatch in .claude/workflows/*.js is classified by WHAT
THE LLM CONTRIBUTES and by WHERE THE VERDICT COMES FROM. The registry is
the machine-checked SSOT; docs/WORKFLOW_ALIGNMENT_AUDIT.md renders the
human-readable section from the same data (same pattern as Round 11's
RUNTIME_ONLY registry).

Classes (`cls`):
  carrier  — the agent runs a FIXED command and transports its output;
             the LLM contributes no judgment. These cannot be "sunk"
             further: the dynamic-workflow runtime has no direct exec
             API (playbook §4 — no child_process/fs/process), so a Bash
             sub-agent is the only way for workflow JS to reach a
             deterministic tool. The carrier IS the sunk form.
  judgment — the LLM's output is the actual work product (writing docs,
             fixing code, scoring dimensions, reviewing).
  mixed    — fixed command skeleton + the agent reacts to tool output
             (fix-on-BLOCKED loops, retry orchestration).

Verdict sources (`verdict`), strongest to weakest:
  js-regex   — workflow JS regex/startsWith on a CANONICAL string printed
               by a deterministic tool (Python print → same bytes).
               Hallucination requires rewriting echoed stdout.
  schema     — AJV-validated StructuredOutput transcription of tool
               output. Hallucination = mistyping a field (Bug #122 class).
  text-token — workflow JS regex on the LLM's OWN prose (e.g.
               /<WORD>:\\s*PASS/). Weakest: the LLM can simply write the
               token. Every text-token row is a hardening candidate,
               listed in the audit doc.
  none       — fire-and-report; no gate on the response.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

from scripts.workflow_audit.extract import extract_js_agent_labels  # noqa: E402

# Round 23 站2: run-all.js inlines all eight bodies, so it carries the same
# dispatch labels plus its own state.json cursor read. Including it here
# keeps the registry complete — an unregistered label in run-all is the
# same blind spot as one in a phase file.
PHASE_FILES = sorted(
    [*(REPO / ".claude" / "workflows").glob("phase*.js"),
     REPO / ".claude" / "workflows" / "run-all.js",
     # Round 48 站4: harness-repair joins for the same reason run-all did in
     # Round 23 — an unregistered label here is the same blind spot, and this
     # is the one workflow whose agents can edit the framework itself.
     REPO / ".claude" / "workflows" / "harness-repair.js"]
)

# (label-literal regex, cls, verdict, note) — first match wins.
DISPATCH_REGISTRY: list[tuple[str, str, str, str]] = [
    # ── carriers: fixed command + canonical-string / schema transport ──
    (r"^resolve-repo$", "carrier", "js-regex",
     "fixed walk-up one-liner; JS regex-parses REPO=<abs path>"),
    (r"^phase-cursor$", "carrier", "schema",
     "python prints state.json current_phase as JSON; transcribed into "
     "PHASE_SCHEMA. run-all fails closed if it cannot be read — guessing "
     "Phase 1 would re-run requirements on an advanced project"),
    (r"^env-check$", "carrier", "schema",
     "run-env-check && finalize-env-check; RC= line transcribed to rc"),
    (r"^stale-approvals-$", "carrier", "schema",
     "Round 113 站1: harness_cli.py stale-approvals prints `STALE: <json>`, "
     "transcribed into STALE_SCHEMA. The ids come from the CLI comparing each "
     "approval's reviewed_sha256 with the file; the agent only copies them"),
    # ── Round 48 站4: harness-repair. Every verdict comes from a harness CLI
    #    exit code, never from the agent's prose — the ordinary rule, and it
    #    matters more here because the agent is editing the code that produces
    #    verdicts. The two `judgment` entries are the two steps whose OUTPUT is
    #    the work: the diagnosis, and the argument against it.
    (r"^repair-ticket$", "carrier", "schema",
     "cat of the ticket JSON; owner==harness and a non-empty repro string "
     "transcribed into VERDICT_SCHEMA"),
    (r"^repair-repro$", "carrier", "schema",
     "`repair-harness --check-repro` rc transcribed (RC_SCHEMA). rc=0 means "
     "the reported failure REPRODUCED; the framework decides that, not the agent"),
    (r"^repair-hypothesis$", "judgment", "none",
     "the root-cause analysis IS the work product; deliberately unschematised "
     "and gated by the adversarial reviewer below, not by a self-report"),
    (r"^repair-review$", "judgment", "schema",
     "adversarial challenge to the diagnosis; pass=false stops the run before "
     "anything is edited (VERDICT_SCHEMA)"),
    (r"^repair-fix-r$", "judgment", "none",
     "applies the reviewed diagnosis; the land step below is the gate, so this "
     "dispatch's own reply is never the verdict"),
    (r"^repair-land-r$", "carrier", "schema",
     "`repair-harness --land --push` rc transcribed (RC_SCHEMA) — that command "
     "runs the counter-proof, the policy checks and the six-check self-gate"),
    (r"^record-block$", "carrier", "none",
     "Round 48 站2: fixed `harness_cli.py record-block` invocation at each of "
     "run-all's terminal exits. Deliberately ungated — the halt it records has "
     "ALREADY been decided by the branch that called it, so a verdict on this "
     "dispatch's own reply could only override a fact with a report about it. "
     "The classification happens in core/fault_owner.py, not in the reply"),
    # Round 22 站3 removed ctx-check-: its `json.load(ctxFile)` probe proved
    # exactly what the load-ctx-a read below runs and fails on, and on phase3
    # its verdict was never even read (Fix D short-circuits ahead of it).
    (r"^ctx-regen-$", "carrier", "none",
     "load-context regen; the next load-ctx-a read is the gate"),
    (r"^load-ctx-a$", "carrier", "schema",
     "python prints fr_ids JSON; transcribed into CTX_SCHEMA"),
    (r"^gate1-verify-$", "carrier", "js-regex",
     "verify_gate1_qc.py canonical stdout; 站2a: verdict from echoed "
     "stdout ONLY (schema pass ignored — wf_53d055ce-d0b class closed)"),
    (r"^(gate2|gate3|gate4)-verify-r$", "carrier", "schema",
     "state.json last_gate_ok (>= this gate, proves finalize-gate's Phase "
     "Truth check passed — manifest quality_complete alone is set before "
     "that check runs and never reverts) + D4 rc transcribed "
     "(GATE_VERIFY_SCHEMA)"),
    (r"^advance-verify-r$", "carrier", "schema",
     "state.json current_phase printed as JSON, transcribed (PHASE_SCHEMA)"),
    (r"^aci-verify$", "carrier", "schema",
     "check-artifact-consistency rc transcription"),
    (r"^aci-post-sab$", "carrier", "text-token",
     "includes('OK') on echoed [check-artifact-consistency] OK line — "
     "canonical-ish but matched in the LLM's own reply text"),
    (r"^sbr-$", "carrier", "js-regex",
     "structured_b_review.py writes JSON; agent cats it; extractLastJson"),
    (r"^(persist-|write-approval-)$", "carrier", "js-regex",
     "write-approval CLI; /\\[write-approval\\]\\s*OK/ on echoed stdout"),
    (r"^loadpy-$", "carrier", "js-regex",
     "read-file CLI + cat; length/--expect-prefix anchors validated in JS"),
    (r"^legal-artifacts$", "carrier", "js-regex",
     "print-legal-artifacts CLI output echoed verbatim"),
    (r"^gate1-precheck$", "carrier", "schema",
     "already-passed FR list transcribed (FR_LIST_SCHEMA)"),
    (r"^(gate2|gate3|gate4)-precheck$", "carrier", "schema",
     "state.json last_gate >= this gate transcribed (VERDICT_SCHEMA); skips "
     "the round loop only when finalize-gate already fully finalized this "
     "gate (Phase Truth included), not merely SSI-scored"),
    (r"^preview-next-phase-r$", "carrier", "schema",
     "preview-next-phase CLI (read-only P(N+1) carry-over-obligation "
     "check) rc transcribed into VERDICT_SCHEMA; pass=true only on the "
     "literal 'clean — no blocking obligations predicted' line"),
    # ── judgment: the LLM output IS the work product ──
    (r"^a-$", "judgment", "none",
     "A agents author deliverable content (SRS/SAD/ADR/TEST_SPEC…)"),
    (r"^b-$", "judgment", "js-regex",
     "B review JSON extracted+validated via structured_b_review CLI"),
    (r"^(peer-b-r|peer-review-r)$", "judgment", "js-regex",
     "holistic peer review; balanced-JSON parse + field validation"),
    (r"^peer-fix-r$", "judgment", "none",
     "fixer applies peer-review gaps; next review round is the gate"),
    (r"^preview-fix-r$", "judgment", "none",
     "fixer applies preview-next-phase obligations; next round's "
     "preview-next-phase-r carrier is the gate, not this dispatch's prose"),
    (r"^tdd-$", "judgment", "js-regex",
     "drives run-fr-step TDD chain; gate1-verify carrier is the verdict"),
    (r"^delta-$", "judgment", "js-regex",
     "GATE1-DELTA orchestration (backgrounded); gate1-verify is the verdict"),
    (r"^delta-fastpath$", "judgment", "schema",
     "classification of FRs into pass/fail lists (DELTA_FAST_SCHEMA); "
     "misclassification self-corrects — fails fall into the full loop"),
    (r"^gate1-retry-$", "judgment", "js-regex",
     "GATE1 re-attempt of a Round 102 站3 parked FR (backgrounded, "
     "run-fr-step rc only — the FR's TDD steps already landed); "
     "gate1-retry-verify is the verdict"),
    (r"^gate1-retry-verify-$", "carrier", "js-regex",
     "verify_gate1_qc.py canonical stdout on the re-attempt; 站2a verdict "
     "from echoed stdout ONLY, same rule as gate1-verify"),
    (r"^hunt-targets$", "carrier", "schema",
     "bug-hunt-targets rc transcribed into RC_SCHEMA; the manifest itself "
     "then arrives through the loadFileViaPython relay, not through prose"),
    (r"^changed-docs-$", "carrier", "schema",
     "Round 114 站6: `stale-approvals --before N` ids transcribed into "
     "CHANGED_DOCS_SCHEMA; advance-phase re-asks it (exit 53)"),
    (r"^change-review-$", "judgment", "schema",
     "Round 114 站6: Agent B's change review over the context Python built "
     "(CHANGE_REVIEW_SCHEMA); a REJECT halts, an APPROVE is bound by Python"),
    (r"^change-bind-$", "carrier", "schema",
     "Round 114 站6: `write-approval --bind-context` rc into RC_SCHEMA — the "
     "binding is the sha review-change-context measured, not the agent's"),
    (r"^declared-check-$", "carrier", "schema",
     "Round 114 站5: `undelivered-tests --non-fr [--kind unwritten]` rc "
     "transcribed into RC_SCHEMA; advance-phase --completed 4 re-asks (exit 52)"),
    (r"^declared-fix-r$", "judgment", "none",
     "Round 118 站6: fixes the product a declared test runs and fails on; "
     "the next declared-check and the P4 exit judge whether it passes"),
    (r"^declared-review-r$", "judgment", "none",
     "Round 118 站7: aligns a declared test with its TEST_SPEC row (test files "
     "only); the next declared-check and the P4 exit judge whether it passes"),
    (r"^declared-write-r$", "judgment", "none",
     "Round 114 站5: writes the declared tests no FR owns; the next "
     "declared-check-r and the P4 exit judge whether they exist and pass"),
    (r"^hunt-scout$", "judgment", "none",
     "hunt_bugs.md Phase 1 CRG scan context shared by every hunter; read-only"),
    (r"^hunt-$", "judgment", "schema",
     "hunt_bugs.md hunters (HUNT_RESULT / THREAT_HUNT_SCHEMA) and the refute + "
     "confirm verifiers per finding (VERIFY_SCHEMA); the strict confirmation "
     "rule is applied in JS, never by an agent judging its own finding"),
    (r"^hunt-gate-done$", "carrier", "schema",
     "state.json last_gate >= 3 transcribed (VERDICT_SCHEMA), the gate3-precheck "
     "predicate; pass skips the hunt, which only feeds Gate 3; null still hunts"),
    (r"^open-questions$", "carrier", "schema",
     "open-questions rc and its verbatim list transcribed (VERDICT_SCHEMA); a "
     "null answer halts too — the list may not be skipped unseen"),
    (r"^gate4-covers$", "carrier", "schema",
     "gate-covers rc transcribed (RC_SCHEMA); anything but 0 re-runs Gate 4, "
     "and advance-phase asks the same question deterministically"),
    (r"^gate4-notes$", "mixed", "schema",
     "Phase 8 edits RELEASE_NOTES.md in place for the re-measured Gate 4 "
     "(VERDICT_SCHEMA); Advance's change review judges the edit"),
    (r"^gate4-retag$", "carrier", "schema",
     "gate-covers && gate4-tag && push --tags && phase8_doc_gen rc (RC_SCHEMA)"),
    (r"^hunt-current$", "carrier", "schema",
     "bug-hunt-current rc transcribed into RC_SCHEMA; rc 0 (every hunted file "
     "unchanged or changed only by the report's fix commits) skips the hunt"),
    (r"^hunt-pairs$", "carrier", "schema",
     "bug-hunt-pairs --json transcribed into HUNT_PAIRS_SCHEMA; JS checks one "
     "row per hunter in dispatch order (index, path, lens) before trusting done"),
    (r"^hunt-pair-record-$", "carrier", "schema",
     "writes one judged pair's <=12 KB chunks and transcribes record-bug-hunt "
     "--pair's echo (findings/confirmed), which JS compares with what it sent"),
    (r"^hunt-record-assemble$", "carrier", "schema",
     "record-bug-hunt --assemble rc + totals, compared with the dispatched hunt"),
    (r"^hunt-report-md$", "judgment", "none",
     "human-readable markdown from bug_hunt_report.json; nothing reads it"),
    (r"^hunt-resolve-r$", "judgment", "none",
     "fixes or refutes confirmed critical/high findings, at most two rounds; "
     "Round 115 站2: whether it is done is hunt-pending-'s, never its own word"),
    (r"^hunt-pending-$", "carrier", "schema",
     "bug-hunt-pending --json transcribed into HUNT_PENDING_SCHEMA; JS checks "
     "rc agrees with the list (Gate 3's own rule decides what still blocks)"),
    (r"^hunt-adj-$", "judgment", "schema",
     "two read-only adjudicators per refutation of a confirmed finding "
     "(ADJUDICATE_SCHEMA); upheld only if both uphold with a cited line"),
    (r"^hunt-adj-record-$", "carrier", "schema",
     "writes the JS-decided verdict and transcribes adjudicate-bug-hunt's rc; "
     "the binding to the refutation's text is computed by the CLI"),
    (r"^gate4-da-$", "judgment", "schema",
     "Gate 4 A3: one read-only Devil's Advocate challenger per Tier 3 dim, "
     "dispatched by the workflow (an orchestrator agent has no Agent tool). "
     "DA_CHALLENGE_SCHEMA + JS check (dim matches, >=120 chars); one retry, "
     "then an infra halt — finalize-gate validates the recorded evidence"),
    (r"^(gate2-r|gate3-r|gate4-r)$", "judgment", "text-token",
     "gate orchestrator scores dims inline + fixes; its prose is "
     "narrative only — the -verify-r carrier is authoritative"),
    (r"^(test-plan|coverage|config-docs|archive|release-docs|"
     r"risk-docs|verification-docs|"
     r"cleanup-r)$", "judgment", "text-token",
     "doc/artifact authoring steps; ACI/etc. verdicts come from "
     "follow-up carrier or CLI checks where they exist"),
    (r"^sab-generation$", "mixed", "schema",
     "SAB block + generate_sab.py + .importlinter; VERDICT_SCHEMA"),
    (r"^sync-verify-$", "carrier", "schema",
     "is main (and P8's release tag) on origin; rc transcription (RC_SCHEMA)"),
    (r"^deferred-fixes-g[234]$", "carrier", "schema",
     "exhausted-retries deferred-fix recorder, shared by gates 2/3/4 via "
     "js_blocks.render_deferred_fixes_step (gate-qualified label so "
     "run-all.js's three inlined copies aren't indistinguishable in a "
     "trace); relays write-deferred-fixes' rc (RC_SCHEMA) — the file is "
     "written by the CLI from last_block.json + gate_verify.jsonl, not by the agent"),
    # ── mixed: fixed command skeleton + fix-on-output loops ──
    (r"^(preflight|preflight-|preflight-a)$", "mixed", "schema",
     "runs fixed command menu, fixes what run-phase reports; VERDICT_SCHEMA"),
    (r"^(constitution-|constitution-adr)$", "mixed", "schema",
     "check-constitution + content fixes; VERDICT_SCHEMA"),
    (r"^forward-ref-check$", "mixed", "schema",
     "check-artifact-consistency forward_refs; VERDICT_SCHEMA"),
    (r"^(advance|advance-r)$", "mixed", "text-token",
     "advance-phase + fix-on-BLOCKED; advance-verify-r carrier is the "
     "authoritative gate — prose token is narrative"),
    (r"^push-$", "mixed", "schema",
     "push-checkpoint + fix-on-BLOCKED (VERDICT_SCHEMA); advance-phase's own "
     "milestone check (exit 51) is authoritative where present"),
    (r"^milestone-", "mixed", "text-token",
     "push-milestone variants; GUARD step makes re-runs idempotent"),
    (r"^(sync-|sync|sync-push|sync-handover-note)$", "mixed", "text-token",
     "git push origin main + fix-on-rejection; sync-verify- is the "
     "authoritative check, the prose carries the blocker list. Round 43 站3: the bare "
     "`sync` label became `sync-' + sAttempt` (the extractor sees the literal "
     "prefix `sync-`) when every Sync step gained a bounded retry WITH repair "
     "authority; `sync-retry` is gone with P3's second Sync implementation"),
    (r"^orch-post$", "mixed", "none",
     "spec-coverage-check (per FR, in-prompt bash loop) + one project-wide "
     "amend-sab; fire-and-report (40% advisory floor). Round 22 站1 collapsed "
     "this from one dispatch per FR to one per phase"),
    (r"^artifacts-commit$", "carrier", "none",
     "single fixed git add+commit command (|| true); 'nothing to commit' "
     "is a valid outcome, so no verdict gate by design"),
    (r"^tag-advance-r$", "mixed", "text-token",
     "phase6 tag + advance-phase + fix-on-BLOCKED; advance-verify-r "
     "carrier is the authoritative gate"),
]

_COMPILED = [(re.compile(pat), cls, verdict, note)
             for pat, cls, verdict, note in DISPATCH_REGISTRY]


def classify(label: str) -> tuple[str, str, str] | None:
    for rx, cls, verdict, note in _COMPILED:
        if rx.search(label):
            return cls, verdict, note
    return None


def _all_labels() -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for f in PHASE_FILES:
        for lb in extract_js_agent_labels(f.read_text(encoding="utf-8")):
            # dynamic doc-name labels in phase1's peer loop (e.g.
            # '01-requirements/SRS.md (APPROVED)') are loadpy cache keys
            # reused as labels — classify them with the loadpy carrier.
            key = "loadpy-" if lb.endswith("(APPROVED)") else lb
            out.setdefault(key, set()).add(f.name)
    return out


def test_every_dispatch_label_is_classified():
    unclassified = {lb: sorted(files) for lb, files in _all_labels().items()
                    if classify(lb) is None}
    assert not unclassified, (
        "agent() labels missing from DISPATCH_REGISTRY (new dispatch added "
        f"without classifying its determinism): {unclassified}"
    )


def test_no_orphan_registry_patterns():
    labels = list(_all_labels())
    orphans = [rx.pattern for rx, *_ in _COMPILED
               if not any(rx.search(lb) for lb in labels)]
    assert not orphans, (
        f"registry patterns matching no live label (stale entries): {orphans}"
    )


def test_carriers_do_not_gate_on_llm_prose():
    """A carrier's whole point is that the LLM contributes no judgment —
    its verdict must come from a canonical string or schema transcription,
    with the two documented grandfathered exceptions."""
    grandfathered = {r"^aci-post-sab$"}
    offenders = [rx.pattern for rx, cls, verdict, _ in _COMPILED
                 if cls == "carrier" and verdict == "text-token"
                 and rx.pattern not in grandfathered]
    assert not offenders, (
        f"carrier dispatches gating on LLM prose (harden or reclassify): {offenders}"
    )
