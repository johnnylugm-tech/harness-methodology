"""Gate 1 evidence persistence + anti-fabrication interval checks.

Moved verbatim from harness_cli.py (絞殺者續章 S3). Three co-equal Gate 1
evidence channels (sentinel flags, finalized marks, gate_timestamps.jsonl)
plus the batch-commit fraud detector and the per-FR score tracker feeding
the inter-FR variance check.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import re
import sys
import warnings
from typing import Optional

from core.atomic_io import atomic_write_json
from core.quality_gate.spec_coverage import _git_test_patterns

__all__ = [
    "fr_gate1_commit_sha",
    "fr_code_changed_since_last_gate1",
    "gate1_verdict_carries",
    "validate_fr_coverage_immediate",
    "fr_coverage_from_last_run",
    "fr_coverage_record",
    "FrCoverage",
    "GATE_TIMESTAMPS_FILE",
    "GATE1_SCORES_FILE",
    "per_fr_result_path",
    "record_gate_timestamp",
    "gate1_evidence_exists",
    "check_commit_intervals",
    "record_gate1_score",
    "gate1_phase_summary",
    "RECEIPT_SCHEMA",
    "format_finalize_receipt",
    "read_finalize_receipt_text",
    "write_finalize_receipt",
    "verify_finalize_evidence",
    "_sentinel_path",
    "_finalize_sentinel_path",
    "SENTINEL_FLAG_TEMPLATE",
    "SENTINEL_FINALIZED_TEMPLATE",
]

# Sentinel filename SSOT (Round 3 Station I): every consumer of the on-disk
# sentinel format — the two path builders below, the evidence probe, and the
# prose generate_full_plan.py renders into phase plans — formats these
# templates instead of hand-writing the pattern. bea1bb1 fixed exactly that
# hand-written-copy drift by hand; tests/test_sentinel_template_ssot.py makes
# the next one fail at birth.
SENTINEL_FLAG_TEMPLATE = "g{gate}_p{phase}_{key}.flag"
SENTINEL_FINALIZED_TEMPLATE = "g{gate}_p{phase}_{key}.finalized"


def _sentinel_path(project: Path, gate: int, fr_id: str | None, phase: int | None = None) -> Path:
    """Return the sentinel file path that run-gate writes and finalize-gate verifies.

    v2.13 sentinel scope fix: include phase in the path so that Gate 1 written
    by Phase 1 (spec coverage) does NOT satisfy Gate 1 required by Phase 3
    (code coverage). Without phase, the same `g1_fr01.flag` path is reused
    across phases and stale Phase 1 sentinels leak into Phase 3 pre-checks.

    Path format:
      FR-specific:  g{gate}_p{phase}_{fr}.flag    e.g. g1_p3_fr01.flag
      Phase-level:  g{gate}_p{phase}_phase.flag  e.g. g2_p3_phase.flag (fr_id=None)

    Moved from cli/_shared.py (harness bug: GATE1 idempotency phase-scoping
    fix) so core/quality_gate/gate1_evidence.py can reuse it without a
    core -> cli circular import.
    """
    key = (fr_id or "phase").replace("-", "").lower()
    d = project / ".sessi-work" / "sentinels"
    if phase is None:
        warnings.warn(
            f"_sentinel_path(gate={gate}, fr_id={fr_id!r}) called without phase= "
            "(Bug #121 regression risk): cross-phase sentinel collision possible. "
            "Pass phase= explicitly.",
            DeprecationWarning,
            stacklevel=2,
        )
        return d / f"g{gate}_{key}.flag"
    return d / SENTINEL_FLAG_TEMPLATE.format(gate=gate, phase=phase, key=key)


def _finalize_sentinel_path(project: Path, gate: int, fr_id: str | None, phase: int | None = None) -> Path:
    """Return the sentinel that finalize-gate writes. advance-phase verifies it.

    See _sentinel_path for the v2.13 phase-scoping rationale. Moved from
    cli/_shared.py alongside _sentinel_path (see its docstring).
    """
    key = (fr_id or "phase").replace("-", "").lower()
    d = project / ".sessi-work" / "sentinels"

    if phase is not None:
        return d / SENTINEL_FINALIZED_TEMPLATE.format(gate=gate, phase=phase, key=key)

    # Legacy fallback (no phase provided): prefer the new-style .finalized;
    # fall back to legacy .flag with hyphen-stripped fr id (Bug #120 compat).
    std_path = d / f"g{gate}_{key}.finalized"
    if fr_id:
        legacy_path = d / f"g{gate}_{fr_id}.flag"
        if not std_path.exists() and legacy_path.exists():
            return legacy_path

    return std_path

# Non-dotfile (consistent with other .methodology/ files like state.json, sessions_spawn.log).
# Replaces the old ".gate_timestamps.jsonl" hidden file name used before 2026-05-18.
GATE_TIMESTAMPS_FILE = "gate_timestamps.jsonl"

GATE1_SCORES_FILE = ".gate1_scores.json"


def per_fr_result_path(project: Path, gate: int, fr_id: str) -> Path:
    """Where finalize-gate keeps ONE FR's gate result, permanently.

    `.methodology/gate{N}_result.json` is a rolling alias — every FR's finalize
    overwrites it, so after a phase it holds whichever FR went last. This is the
    per-FR copy, and it is the artifact a receipt for that FR has to be able to
    point at.

    Round 45 站3: the path was written out by hand in three places
    (cli/_shared.py's two resolvers and cli/gate_cmds.py's writer). It is stated
    here once and read from here, which is the shape this whole round is about.
    """
    return project / ".methodology" / "gate_results" / f"gate{gate}" / f"{fr_id}.json"


EVIDENCE_SOURCE_FINALIZE = "finalize"
EVIDENCE_SOURCE_SKIP = "skip"


# ── the finalize receipt (Round 32 站1) ─────────────────────────────────
#
# What a finalize sentinel has to prove is "finalize-gate ran and passed for
# this gate/phase/FR". Until this round its entire content was
# `datetime.now(timezone.utc).isoformat()` — a string with no connection to the
# thing it attested, and one any shell can produce. Measured on a live P4:
# eight of them appeared in the same second, without microseconds, one minute
# after Gate 1 had BLOCKED, and advance-phase read them as eight passes.
#
# A receipt costs what the verification cost. `result_sha256` is the digest of
# the gate result the verdict was taken on, so forging a receipt means forging
# a gate{N}_result.json that survives S3/S4 — which is the thing the gate
# already exists to prevent. The other fields let a later reader say WHICH run
# this was without re-deriving it.
#
# Schema 2 (Round 45 站3): `result_sha256` is the digest of THIS FR's own
# `gate_results/gate{N}/{fr}.json`, not of the rolling `gate{N}_result.json`
# alias the next FR's finalize overwrites. Under schema 1 that digest became
# unresolvable the moment another FR finalized — by construction, for every FR
# of a phase but the last — so a schema-1 receipt's digest is not evidence of
# anything and is not compared. Existence of the per-FR file is checked for
# both: that file has been written since 2026-07-15 (Fix H-E), so a receipt of
# either vintage had one.
#
# Schema 3 (Round 119 站1): written by a finalize whose per-FR writer rewrites
# the slot in every phase. Before it, the writer refused any overwrite of a
# PASS, so every slot stayed at its Phase 3 result and each later receipt
# digested that file (taskq-retry: five receipts, one sha). Only a schema-3
# receipt over an older phase's result is evidence that its own was never
# written; a schema-2 one over it is the old writer, as recorded.
RECEIPT_SCHEMA = 3
# Schema 1 receipts stay readable. A hard cut here would refuse every receipt
# on every existing project — the opposite of Round 39/40's rule that a record
# predating a mechanism is not a violation.
RECEIPT_SCHEMAS_ACCEPTED = frozenset({1, 2, 3})


def format_finalize_receipt(
    *,
    gate: int,
    phase: int | None,
    fr_id: str | None,
    score: float | None,
    result_path: "Path | None",
    enforcer_sha: str | None = None,
) -> str:
    """Render the receipt text finalize-gate writes into the sentinel.

    Formatter and parser live side by side on purpose (same shape as Round 31's
    mutmut_report): the two halves of a format drift apart the moment they stop
    being read together.
    """
    from datetime import datetime, timezone

    if enforcer_sha is None:
        from core.harness_provenance import enforcer_sha as _enforcer_sha
        enforcer_sha = _enforcer_sha()

    digest = None
    if result_path is not None and Path(result_path).is_file():
        from core.quality_gate.evidence_digest import digest_of_file
        digest = digest_of_file(
            Path(result_path), source=f"gate{gate}_result.json (finalize receipt)"
        )

    payload = {
        "schema": RECEIPT_SCHEMA,
        "gate": gate,
        "phase": phase,
        "fr_id": fr_id,
        "score": score,
        "result_sha256": (digest or {}).get("sha256"),
        "enforcer_sha": enforcer_sha,
        "ts": datetime.now(timezone.utc).isoformat(),
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def read_finalize_receipt_text(text: str) -> "dict | None":
    """Parse receipt text, or None when the text carries no receipt.

    None means "this text is not a receipt", never "the receipt says nothing is
    wrong" (Round 31's parse-failure rule). The bare-timestamp form every
    sentinel used before this round lands here, which is what makes the hard
    cut a hard cut.
    """
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("schema") not in RECEIPT_SCHEMAS_ACCEPTED:
        return None
    if "gate" not in data or "result_sha256" not in data:
        return None
    return data


def write_finalize_receipt(
    project: Path,
    *,
    gate: int,
    phase: int | None,
    fr_id: str | None,
    score: float | None,
    result_path: "Path | None",
) -> Path:
    """Write the receipt to its sentinel path and return that path.

    Round 45 站3: for a per-FR gate the receipt digests THIS FR's own result,
    not the rolling `gate{N}_result.json` alias the caller usually hands in —
    that alias is overwritten by the next FR's finalize, so a receipt pointing
    at it stops resolving before anyone has done anything wrong. The choice is
    made here rather than at each call site so a schema-2 receipt cannot be
    written against the wrong artifact.
    """
    if fr_id:
        _per_fr = per_fr_result_path(project, gate, fr_id)
        if _per_fr.is_file():
            result_path = _per_fr

    path = _finalize_sentinel_path(project, gate, fr_id, phase=phase)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        format_finalize_receipt(
            gate=gate, phase=phase, fr_id=fr_id, score=score,
            result_path=result_path,
        ),
        encoding="utf-8",
    )
    return path


def verify_finalize_evidence(
    project: Path, gate: int, phase: int | None, fr_id: str | None,
) -> list:
    """Cross-check the three artifacts finalize-gate writes. Empty list = OK.

    Round 32 站2. The three channels exist so that forging a pass is expensive,
    but every reader combined them with OR — advance-phase asked `.exists()`,
    doctor asked `has_sentinel or fr_key in ts_frs` — so satisfying the
    cheapest one was enough, and the cheapest one had no content contract at
    all. Measured on a live P4: eight receipts, zero rows in
    gate_timestamps.jsonl, zero entries in .gate1_scores.json, phase recorded
    complete.

    AND is not the answer either: `GATE1-DELTA already done -> skip` writes a
    `source="skip"` timestamp row and deliberately writes no receipt
    (cli/fr_cmds.py:249). So the rule is one-directional, and it is exact
    because finalize-gate writes all three itself, receipt last (站1):

        receipt present  =>  a `finalize` timestamp row for the same
                             gate/phase/FR exists, AND (gate 1 only) a
                             .gate1_scores.json entry exists whose score
                             matches the receipt's.
        timestamp only   =>  legal (the DELTA skip, or a run-fr-step row
                             whose sub-agent never called finalize-gate).

    "Receipt present, registries empty" has no producer once the receipt is
    written last. That combination is the forgery's fingerprint.

    Old-format sentinels (the bare timestamp every project carries today) are
    rejected outright rather than grandfathered: a legacy channel that still
    clears the check is the same hole with a longer name.
    """
    path = _finalize_sentinel_path(project, gate, fr_id, phase=phase)
    if not path.exists():
        return []  # Absence is the caller's business, not this function's.

    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"{path.name}: unreadable ({exc})"]

    receipt = read_finalize_receipt_text(raw)
    if receipt is None:
        return [
            f"{path.name} is not a finalize receipt — it contains "
            f"{raw.strip()[:40]!r}. Sentinels written before Round 32 carry a "
            f"bare timestamp, which proves nothing about the gate result. "
            f"Re-run `finalize-gate --gate {gate}"
            + (f" --phase {phase}" if phase is not None else "")
            + (f" --fr-id {fr_id}" if fr_id else "")
            + "` to produce one."
        ]

    problems: list = []
    if not receipt.get("result_sha256"):
        problems.append(
            f"{path.name}: the receipt names no gate result — it cannot "
            f"attest a verdict it does not identify"
        )
    elif fr_id:
        problems.extend(_per_fr_result_problems(project, gate, fr_id, receipt))

    if phase is not None:
        rows = _finalize_timestamp_rows(project, gate, phase, fr_id)
        if not rows:
            problems.append(
                f"{path.name}: no `finalize` row for gate {gate} phase {phase}"
                + (f" {fr_id}" if fr_id else "")
                + f" in {GATE_TIMESTAMPS_FILE}. finalize-gate writes that row "
                f"before it writes this receipt, so a receipt without one was "
                f"not written by finalize-gate."
            )
        if gate == 1 and fr_id:
            scores = _read_gate1_scores(project)
            # Round 45 站2: the phase KEY is the discriminator. Until this
            # round `record_gate1_score` pruned everything older than
            # `phase - 1` while sentinels accumulated forever, so a project two
            # phases past a sentinel was accused of fabricating it — thirty
            # such accusations on taskq-advance, all false. The prune is gone,
            # but no removal restores what earlier runs already dropped.
            #
            # A register that holds OTHER phases but not this one is a register
            # the prune has already been through: it cannot speak about this
            # phase, and silence is the honest answer (Round 32/35:
            # could-not-measure is not a finding; Round 39/40: a record
            # predating a mechanism is not a violation).
            #
            # A phase whose key IS present was written by the finalize runs of
            # that phase's other FRs, so this FR's absence is a genuine
            # contradiction and keeps its ERROR. The first FR of a phase is the
            # one case this cannot see; the `finalize` row check above covers
            # it, since finalize-gate writes that row in the same function.
            #
            # An entirely absent or unreadable register keeps Round 32 站2's
            # ERROR untouched — the three artifacts have one author, and a
            # receipt standing alone is what that station exists to refuse.
            phase_scores = scores.get(str(phase))
            recorded = (phase_scores or {}).get(fr_id)
            if scores and phase_scores is None:
                pass  # cannot corroborate — not an accusation
            elif recorded is None:
                problems.append(
                    f"{path.name}: no {fr_id} entry for phase {phase} in "
                    f"{GATE1_SCORES_FILE}, which does hold "
                    f"{', '.join(sorted(phase_scores or {})) or 'no FRs'} for "
                    f"that phase — the same run writes both"
                )
            elif receipt.get("score") is not None and abs(
                float(recorded) - float(receipt["score"])
            ) > 0.05:
                problems.append(
                    f"{path.name}: receipt score {receipt['score']} does not "
                    f"match the {recorded} recorded in {GATE1_SCORES_FILE}"
                )
    return problems


def _per_fr_result_problems(
    project: Path, gate: int, fr_id: str, receipt: dict,
) -> list:
    """Dereference the receipt's `result_sha256` against this FR's own result.

    Round 45 站3. taskq-advance's last commit, `30638d9 feat(FR-09): Gate1
    PASS — score=100.0 [phase=7]`, deleted five sibling FRs' Gate 1 results in
    539 lines of removal. `fr_progress.json`, `.gate1_scores.json` and
    CLAUDE.md's FR Registry all still say those five scored 100.0. Nothing
    noticed, because `doctor` corroborates the manifest against the receipt and
    `gate_timestamps.jsonl`, and both of those survived.

    No new register is needed: Round 32 站1 put `result_sha256` in the receipt
    exactly so a verdict names the artifact it was taken on. The pointer was
    never dereferenced.

    Existence is asked of every receipt: `gate_results/gate{N}/{fr}.json` has
    been written since 2026-07-15, so a receipt of either vintage had one, and
    its absence is unambiguous.

    The digest is compared only for schema-2 receipts. A schema-1 receipt
    digested the rolling `gate{N}_result.json` alias, which the next FR's
    finalize overwrites — so for every FR of a phase but the last, that digest
    was already unresolvable before anyone touched anything. Comparing it would
    manufacture one accusation per FR: the same false-positive machine station
    2 has just finished dismantling.
    """
    from core.quality_gate.evidence_digest import digest_of_file

    per_fr = per_fr_result_path(project, gate, fr_id)
    if not per_fr.is_file():
        return [
            f"{fr_id} (phase {receipt.get('phase')}): the finalize receipt "
            f"names a gate {gate} result no longer on disk — "
            f"{per_fr.relative_to(project)} is missing"
            f"{_deleted_by(project, per_fr)}. The score registers still carry "
            f"this FR; re-run finalize-gate for it, or restore the file."
        ]

    if int(receipt.get("schema") or 1) < 2:
        return []

    # The path carries no phase: `gate_results/gate{N}/{fr}.json` is one slot
    # per FR, rewritten by every phase that re-runs that FR's gate. Measured on
    # taskq-advance after its P8 run — FR-03, FR-05, FR-06, FR-08 and FR-10 now
    # hold phase-8 results while their phase-7 receipts still exist. That is a
    # legitimate later run, not a rewrite of this verdict's evidence, and
    # comparing across it would fire for every FR at every phase boundary
    # forever: the same false-accusation machine station 2 removed, rebuilt one
    # station later. Existence has been checked; content cannot be.
    try:
        _on_disk_phase = json.loads(
            per_fr.read_text(encoding="utf-8")
        ).get("phase")
    except (OSError, ValueError):
        _on_disk_phase = None
    _receipt_phase = receipt.get("phase")
    if (int(receipt.get("schema") or 1) >= 3
            and isinstance(_on_disk_phase, int) and isinstance(_receipt_phase, int)
            and _on_disk_phase < _receipt_phase):
        return [
            f"{fr_id} (phase {_receipt_phase}): {per_fr.relative_to(project)} "
            f"still holds the phase {_on_disk_phase} result — the result this "
            f"receipt was taken on was never written. Re-run finalize-gate for "
            f"this FR in phase {_receipt_phase}."
        ]
    if _on_disk_phase is not None and _on_disk_phase != _receipt_phase:
        return []

    expected = receipt.get("result_sha256")
    if digest_of_file(per_fr, source=str(per_fr)).get("sha256") == expected:
        return []
    return [
        f"{fr_id}: {per_fr.relative_to(project)} is not the result this "
        f"receipt was taken on — its sha256 does not match the receipt's "
        f"{str(expected)[:12]}. The evidence behind this verdict was "
        f"rewritten after it was made."
    ]


def _deleted_by(project: Path, path: Path) -> str:
    """`" (deleted by <sha> <subject>)"`, or `""` when git cannot say.

    Names the commit rather than leaving the reader to go looking — Round 24
    站1's rule that a refusal states its cause, applied to an absence.
    """
    import subprocess
    try:
        proc = subprocess.run(
            ["git", "-C", str(project), "log", "--diff-filter=D", "-1",
             "--format=%h %s", "--", str(path.relative_to(project))],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError, ValueError):
        return ""
    line = proc.stdout.strip().splitlines()[0] if proc.stdout.strip() else ""
    # `%h %s` starts with an abbreviated sha. Anything else is not git speaking
    # — the message must not repeat whatever a caller's stubbed subprocess
    # happened to return.
    head = line.split(" ", 1)[0] if line else ""
    if proc.returncode != 0 or not re.fullmatch(r"[0-9a-f]{7,40}", head):
        return ""
    return f" (deleted by {line})"


def gate1_phase_summary(project: Path, phase: int, fr_ids: "list | None" = None) -> dict:
    """Which FRs have a recorded Gate 1 verdict for *phase*, and which do not.

    Round 32 站6. A milestone commit reading "all N FR(s) Gate1 re-eval PASS"
    was generated from a count of the FRs in the manifest, not from a count of
    the verdicts on record. Measured on a live P4: eight claimed, zero
    recorded in .gate1_scores.json, zero `finalize` rows in
    gate_timestamps.jsonl for (phase=4, gate=1), and the FR-01 gate BLOCKED
    fourteen minutes after the second of two byte-identical milestones.

    `fr_ids` defaults to the project's manifest, so the caller does not
    re-derive the roster the answer is measured against.

    Returns ``{"phase", "expected", "recorded", "missing"}``.
    """
    from core.state_io import load_quality_manifest

    if fr_ids is None:
        fr_ids = list(load_quality_manifest(project, lenient=True).get("fr_ids", []))
    expected = [str(f) for f in fr_ids]

    scores = (_read_gate1_scores(project).get(str(phase)) or {})
    recorded = []
    for fr_id in expected:
        if scores.get(fr_id) is None:
            continue
        if not _finalize_timestamp_rows(project, 1, phase, fr_id):
            continue
        recorded.append(fr_id)
    return {
        "phase": phase,
        "expected": expected,
        "recorded": recorded,
        "missing": [f for f in expected if f not in recorded],
    }


def _read_gate1_scores(project: Path) -> dict:
    """`.gate1_scores.json` as a dict; {} when absent or unreadable."""
    path = project / ".methodology" / GATE1_SCORES_FILE
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _finalize_timestamp_rows(
    project: Path, gate: int, phase: int, fr_id: str | None,
) -> list:
    """`finalize`-sourced rows matching this gate/phase/FR.

    Rows written before Round 20 站4 carry no `source` and are accepted, the
    same allowance core/doctor.py already makes for them.
    """
    path = project / ".methodology" / GATE_TIMESTAMPS_FILE
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    want_fr = (fr_id or "phase")
    rows = []
    for line in lines:
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("gate") != gate or entry.get("phase") != phase:
            continue
        if str(entry.get("fr_id") or "phase") != want_fr:
            continue
        if entry.get("source") == EVIDENCE_SOURCE_SKIP:
            continue
        rows.append(entry)
    return rows


def record_gate_timestamp(
    project: Path,
    phase: int,
    gate_num: int,
    fr_id: str | None,
    source: str = EVIDENCE_SOURCE_FINALIZE,
) -> None:
    """Append gate commit timestamp to .methodology/gate_timestamps.jsonl (P1 persistence).

    Round 45 站2 removed a trim to the last 200 rows. This file is one of the
    two channels `verify_finalize_evidence` corroborates a finalize receipt
    against, and receipts are never pruned — so the trim guaranteed that a long
    enough project would be accused of forging its own early phases. Measured
    on taskq-advance: 131 bytes per row, so the 200-row cap bounded the file at
    26 KB and an unpruned 30-FR nine-phase run at roughly 70 KB. There was no
    growth to bound.

    `source` records WHY the row exists, and the distinction matters because
    core/doctor.py treats this file as evidence:

      "finalize"  a gate was actually evaluated and finalized just now.
      "skip"      cli/fr_cmds.py's GATE1-DELTA `already done → skip` branch,
                  which writes a row WITHOUT running an evaluation, so that
                  _check_gate1_live_coverage does not exit-14 when every FR
                  legitimately skips.

    A skip row is not independent evidence: the branch that writes it only runs
    when _fr_step_already_done already found a sentinel or commit — so it is a
    SHADOW of the sentinel channel, not a second opinion about it. doctor used
    to accept `has_sentinel or fr_key in ts_frs`, whose `or` reads like two
    corroborating sources; taskq's Phase 4 wrote five such rows within 3.1
    seconds with no dispatch behind them (Round 20 站4). Nothing was forged —
    the skip precondition guarantees real evidence exists elsewhere — but a
    reader, or the next person to change that check, could not tell the two
    apart. Now they can.
    """
    import time as _time
    ts_dir = project / ".methodology"
    ts_dir.mkdir(parents=True, exist_ok=True)
    ts_file = ts_dir / GATE_TIMESTAMPS_FILE

    # One-time migration: rename old hidden-file to the new visible name
    _old = ts_dir / ".gate_timestamps.jsonl"
    if _old.exists() and not ts_file.exists():
        try:
            _old.rename(ts_file)
        except OSError:
            pass

    # Round 24 站3: `ts` stays an epoch float — core/doctor.py and
    # _check_gate1_live_coverage do arithmetic on it, and swapping the format
    # would break every existing project's file. `iso` is ADDED alongside so a
    # human (or a cross-artifact audit) can line these rows up against
    # state.json / sessions_spawn.log without knowing the writer's timezone.
    from core.utils.timefmt import utc_now_iso

    entry = {
        "phase": phase, "gate": gate_num, "fr_id": fr_id or "phase",
        "ts": _time.time(), "iso": utc_now_iso(), "source": source,
    }
    try:
        with open(str(ts_file), "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except OSError:
        pass  # Non-blocking


def gate1_evidence_exists(project: Path, fr_id: str, phase: int = 3) -> bool:
    """Multi-source Gate 1 evidence check (O2, 2026-07-07).

    Accepts any of three co-equal Gate 1 evidence channels — eliminates the
    single-source-of-evidence design defect where a clean restart wiping
    `.sessi-work/sentinels/` would block P3→P4 handoff even though Gate 1
    was genuinely complete (fr_progress.json + gate_timestamps.jsonl both
    persist this fact).

    Try in order:
      1. `.sessi-work/sentinels/g1_p{phase}_{fr}.flag`  — run-gate's mark
      2. `.sessi-work/sentinels/g1_p{phase}_{fr}.finalized` — finalize-gate's mark
         (finalize-gate implies run-gate ran, so this is sufficient)
      3. `.methodology/gate_timestamps.jsonl` row matching phase/gate/fr_id
         (P1-persistent; survives clean restart)

    `fr_id` normalization (`replace("-", "").lower()`) matches `_sentinel_path`
    and `_finalize_sentinel_path` in harness_cli.py.
    """
    fr_key = fr_id.replace("-", "").lower()
    sentinels_dir = project / ".sessi-work" / "sentinels"
    if (sentinels_dir / SENTINEL_FLAG_TEMPLATE.format(gate=1, phase=phase, key=fr_key)).exists():
        return True
    if (sentinels_dir / SENTINEL_FINALIZED_TEMPLATE.format(gate=1, phase=phase, key=fr_key)).exists():
        return True
    ts_file = project / ".methodology" / GATE_TIMESTAMPS_FILE
    if ts_file.exists():
        try:
            for line in ts_file.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                _e = json.loads(line)
                if (
                    _e.get("phase") == phase
                    and _e.get("gate") == 1
                    and str(_e.get("fr_id", "")).replace("-", "").lower() == fr_key
                ):
                    return True
        except (json.JSONDecodeError, OSError):
            pass
    return False


def check_commit_intervals(
    project: str, phase: int, gate_num: int, fr_id: str | None = None
) -> tuple[bool, str]:
    """Check if current gate attempt would exceed the batch-commit threshold (P1).

    Pure read — does NOT write timestamps.  The caller (cmd_finalize_gate) must call
    record_gate_timestamp() only on successful finalization, so failed attempts don't
    accumulate in the file and trigger false positives on retry.

    Blocks if ≥2 prior successful finalizations exist within a 2-second window for the
    same (phase, gate, fr_id) bucket (3 total = statistically implausible for genuine
    per-FR work). fr_id is optional: when None the check is phase-level only (legacy
    behaviour for callers that don't track per-FR); when provided, distinct FRs do
    not collide into the same bucket, so 5 FRs completing in the same 2s window is
    no longer flagged as fraud.
    Returns (ok, diagnostic).
    """
    import time as _time
    project_path = Path(project)
    ts_dir = project_path / ".methodology"
    ts_file = ts_dir / GATE_TIMESTAMPS_FILE

    # One-time migration: honour renamed dotfile for legacy projects
    _old = ts_dir / ".gate_timestamps.jsonl"
    if _old.exists() and not ts_file.exists():
        try:
            _old.rename(ts_file)
        except OSError:
            pass

    now = _time.time()
    recent: list[dict] = []

    if ts_file.exists():
        try:
            for line in ts_file.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if (entry.get("phase") == phase
                        and entry.get("gate") == gate_num
                        and now - entry.get("ts", 0) <= 2.0):
                    # Per-FR bucket isolation: when the caller provides an fr_id,
                    # only count entries with the SAME fr_id as "same bucket".
                    # Distinct FRs finalizing within 2s (the natural per-FR
                    # sequential finalize-gate pattern) must NOT collide here —
                    # doing so was producing false-positive fraud blocks during
                    # Phase 3 Gate 1 finalization runs.
                    if fr_id is not None and entry.get("fr_id") != fr_id:
                        continue
                    recent.append(entry)
        except OSError:
            pass

    if len(recent) >= 2:  # 2 prior successful + 1 current attempt = 3 total in window
        return False, (
            f"{len(recent) + 1} gate commits within 2 seconds — "
            "scores must be evaluated per-FR with genuine evidence, not batch-copied"
        )
    return True, ""


def record_gate1_score(project: Path, phase: int, fr_id: str, score: float) -> None:
    """Track Gate 1 composite score per FR for inter-FR variance check.

    Round 45 站2 removed a prune of every phase older than ``phase - 1``, whose
    stated reason was to bound file growth. Measured: the whole file unpruned
    is 1,706 bytes at 10 FRs across 8 phases and 5,519 at 30 across 9. There
    was nothing to bound, and the window had a cost — `.sessi-work/sentinels/`
    is never pruned, `verify_finalize_evidence` requires the two to agree, and
    `doctor` runs that check for every sentinel it finds. On a copy of
    taskq-advance at Phase 7 that produced **thirty ERROR-level accusations of
    fabrication** against a project that had passed every gate: one per FR per
    phase whose scores the window had already dropped.

    Removing the prune fixes it going forward. It cannot restore what earlier
    runs already discarded, which is why `verify_finalize_evidence` also learned
    to tell "this register never knew about that phase" from "this register
    knows the phase and contradicts you".
    """
    scores_file = project / ".methodology" / GATE1_SCORES_FILE
    scores: dict = {}
    if scores_file.exists():
        try:
            scores = json.loads(scores_file.read_text(encoding="utf-8"))
        except Exception as exc:  # pylint: disable=broad-exception-caught
            from core.degradation_ledger import record_degradation
            record_degradation(
                project, "gate1_evidence.record_gate1_score",
                f"{GATE1_SCORES_FILE} unreadable — inter-FR variance history for "
                "all other phases/FRs is discarded, starting fresh",
                why=str(exc), owner="harness"
            )
    scores.setdefault(str(phase), {})[fr_id] = score
    try:
        atomic_write_json(scores_file, scores)
    except Exception as exc:  # pylint: disable=broad-exception-caught
        from core.degradation_ledger import record_degradation
        record_degradation(
            project, "gate1_evidence.record_gate1_score",
            f"{GATE1_SCORES_FILE} write failed — this Gate 1 score for "
            f"{fr_id} (phase {phase}) will not be available to future variance checks",
            why=str(exc), owner="harness"
        )


# --- Gate-1 change detection + live coverage (moved from harness_cli, S4e) ---

def receipt_timestamp(path: Path) -> str | None:
    """When the finalize receipt at *path* was written, as an ISO string.

    Round 32 站1 made the sentinel a JSON receipt (`ts` among its fields);
    `fr_gate1_commit_sha` kept passing the whole file to `git log --since`,
    where git's approxidate read the JSON as the receipt's DATE alone —
    measured on taskq-retry: `ts` 10:24:04Z, bound 00:27:58 local. A
    pre-receipt sentinel holds the bare timestamp, which is returned as is.
    """
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw.startswith("{"):
        return raw or None
    try:
        doc = json.loads(raw)
    except ValueError:
        return None
    ts = doc.get("ts") if isinstance(doc, dict) else None
    return ts if isinstance(ts, str) and ts else None


def exit_gate_still_covers(project: Path, gate: int, phase: int) -> bool:
    """Is the tree the exit gate measured still the tree on disk, src and tests?

    The gate's own commit is the first one after its finalize receipt whose
    subject says `Gate{N} PASS` (harness/git_strategy.py writes it, receipt
    first). That commit carries the round's own fixes — taskq-retry's
    1473f3b holds an executor.py change Gate 3 measured — so the comparison
    is from it, not from the receipt's time. True only when neither a later
    commit nor the working tree touches the source or test root. Anything
    unreadable or missing answers False, and the caller then does what it
    did before this existed.
    """
    import subprocess as _sp

    since = receipt_timestamp(_finalize_sentinel_path(project, gate, None, phase=phase))
    if since is None:
        return False

    def _git(*cmd: str) -> "str | None":
        try:
            r = _sp.run(["git", *cmd], capture_output=True, text=True,
                        cwd=str(project), timeout=30)
        except (OSError, _sp.SubprocessError):
            return None
        return r.stdout if r.returncode == 0 else None

    log = _git("log", "--since", since, "--reverse", "--format=%H%x00%s")
    if log is None:
        return False
    gate_sha = next((line.split("\0", 1)[0] for line in log.splitlines()
                     if f"Gate{gate} PASS" in line.partition("\0")[2]), None)
    if gate_sha is None:
        return False
    return _roots_moved(project, gate_sha) == []


def _roots_moved(project: Path, sha: str, until: "str | None" = None) -> "list[str] | None":
    """Source and test files that differ between *sha* and *until*, or, without
    it, HEAD plus the working tree. None when git cannot answer."""
    import subprocess as _sp

    from core.utils.project_layout import ProjectLayout

    layout = ProjectLayout(project)
    roots = [layout.get_relative_str(layout.active_src_dir),
             layout.get_relative_str(layout.active_test_dir)]
    asked = [(["diff", "--name-only", sha, until or "HEAD", "--", *roots], 0)]
    if until is None:
        asked.append((["status", "--porcelain", "--", *roots], 3))
    moved: set[str] = set()
    for cmd, prefix in asked:
        try:
            r = _sp.run(["git", *cmd], capture_output=True, text=True,
                        cwd=str(project), timeout=30)
        except (OSError, _sp.SubprocessError):
            return None
        if r.returncode != 0:
            return None
        moved |= {line[prefix:] for line in r.stdout.splitlines()}
    return sorted(moved)


def moved_since_gate_pass(project: Path, gate: int) -> "tuple[str | None, list[str]]":
    """(*gate*'s latest PASS commit, source and test files changed since it).

    Round 132 站6. P7 and P8 re-run Gate 1 per FR and commit what that fixes;
    nothing then asked whether Gate 4 — the release verdict — had measured the
    tree being released. 9 of 13 corpus projects with a Gate 4 PASS changed
    source or tests after it, under a checklist reading "Gate 4 PASS". Read
    from the gate's own commit, so a fresh clone answers the same. The commit
    is None when there is no such record, when the manifest does not hold the
    PASS (finalize-gate rolls it back if the push fails, and the commit stays),
    or when git cannot answer.
    """
    import subprocess as _sp

    from core.state_io import load_quality_manifest

    record = (load_quality_manifest(project, lenient=True).get("gate_results") or {}).get(f"gate{gate}")
    if not (isinstance(record, dict) and record.get("quality_complete") is True):
        return None, []
    # The subject, not the message: a later commit may quote this one in its body.
    mark = f"): Gate{gate} PASS score="
    try:
        log = _sp.run(["git", "log", "-F", f"--grep={mark}", "--format=%H%x00%s"],
                      capture_output=True, text=True, cwd=str(project), timeout=30).stdout
    except (OSError, _sp.SubprocessError):
        return None, []
    sha = next((h for h, _, subject in (ln.partition("\0") for ln in log.splitlines())
                if mark in subject), None)
    moved = _roots_moved(project, sha) if sha else None
    return (None, []) if moved is None else (sha, moved)


def exit_gate_covers_since_entry(project: Path, phase: int, verdict_sha: str) -> bool:
    """Was everything that moved after *verdict_sha* moved in *phase* and
    measured by the full-project gate that closed over it?

    Round 132 站6. The carry rule below asks at advance time, and by then the
    phase's own exit gate may have fixed code: an FR that rightly carried at the
    per-FR step then had neither a receipt nor a carried verdict. An FR that was
    re-evaluated keeps its receipt through the same fix, so this gives the
    carried one the same standing — no more: the verdict must still have held
    when the phase began, and that gate's PASS must cover the tree.
    """
    from core.state_io import load_state

    gate = {4: 3, 8: 4}.get(phase)
    closed = load_state(project, lenient=True).get("phase_completed") or {}
    entry = (closed.get(str(phase - 1)) or {}).get("sha")
    if gate is None or not entry or _roots_moved(project, verdict_sha, entry) != []:
        return False
    sha, moved = moved_since_gate_pass(project, gate)
    return sha is not None and not moved


def gate1_verdict_carries(fr_id: str, project: Path, *, advancing: "int | None" = None) -> "str | None":
    """The commit of *fr_id*'s latest Gate 1 PASS when that verdict still holds.

    Round 119 站3. It holds when nothing it was taken on has moved: the
    manifest still marks the FR complete, no commit since and no working-tree
    edit touches the source or test root (the rule `exit_gate_still_covers`
    applies to an exit gate), and the harness that judged it is the one
    enforcing now. One rule for every consumer: run-fr-step's GATE1-DELTA
    skips on it and advance-phase exempts the FR's missing receipt on it —
    they used to disagree, so P5/P7/P8 re-ran every FR that advance would have
    let through (taskq-retry: 30 re-evaluations of an unchanged tree).
    *advancing* is the phase advance-phase is closing: see
    `exit_gate_covers_since_entry`.
    """
    import subprocess as _sp

    from core.harness_provenance import enforcer_sha
    from core.state_io import load_quality_manifest

    qc = (load_quality_manifest(project, lenient=True).get("gate_results", {})
          .get("gate1", {}).get(fr_id, {}).get("quality_complete"))
    if qc is not True:
        return None
    try:
        r = _sp.run(["git", "log", "--grep", f"feat({fr_id}): Gate1 PASS", "-F", "-1", "--format=%H"],
                    capture_output=True, text=True, cwd=str(project), timeout=30)
    except (OSError, _sp.SubprocessError):
        return None
    sha = r.stdout.strip() if r.returncode == 0 else ""
    if not sha or (_roots_moved(project, sha) != [] and not (
            advancing and exit_gate_covers_since_entry(project, advancing, sha))):
        return None
    try:
        judged_by = json.loads(per_fr_result_path(project, 1, fr_id)
                               .read_text(encoding="utf-8")).get("enforcer_sha")
    except (OSError, ValueError, AttributeError):
        return None
    now = enforcer_sha()
    if not judged_by or now in ("", "unknown") or judged_by != now:
        return None
    return sha


def fr_gate1_commit_sha(fr_id: str, project: Path, phase: int | None = None) -> str | None:
    """Return the SHA of the most recent Gate 1 PASS commit for the given FR.

    phase-scoped lookup (when phase is given): bounds the git-log search to
    commits at/after the phase-scoped finalize-gate sentinel's own timestamp
    (_finalize_sentinel_path is only ever written right after a genuine
    bridge.finalize_gate() PASS for that exact phase — see gate_cmds.py
    cmd_finalize_gate). This closes a real gap: without --since, --grep
    matches ANY commit reachable from HEAD regardless of phase, and the
    unscoped "Gate1 PASS" fallback below can bind to a DIFFERENT FR's batch
    commit. If the sentinel doesn't exist, there is provably no Gate 1 PASS
    for this FR in this phase yet, so no SHA lookup / fallback is attempted.
    """
    import subprocess as _sp
    pattern = f"feat({fr_id}): Gate1 PASS"

    if phase is not None:
        sentinel = _finalize_sentinel_path(project, 1, fr_id, phase=phase)
        if not sentinel.exists():
            return None
        since = receipt_timestamp(sentinel)
        if since is None:
            return None
        r = _sp.run(
            ["git", "log", "--oneline", "--grep", pattern, "--since", since, "-1", "--format=%H"],
            capture_output=True, text=True, cwd=str(project),
        )
        sha = r.stdout.strip()
        return sha if sha else None

    r = _sp.run(
        ["git", "log", "--oneline", "--grep", pattern, "-1", "--format=%H"],
        capture_output=True, text=True, cwd=str(project),
    )
    sha = r.stdout.strip()
    if sha:
        return sha
    # Fallback: P3 batch commit e.g. "feat(P3-mid): 8/8 FR(s) Gate1 PASS"
    # Only reached for legacy (no phase) callers — phase-scoped callers above
    # return None instead of falling back to a possibly-different FR's commit.
    r2 = _sp.run(
        ["git", "log", "--oneline", "--grep", "Gate1 PASS", "-1", "--format=%H"],
        capture_output=True, text=True, cwd=str(project),
    )
    sha2 = r2.stdout.strip()
    return sha2 if sha2 else None


def fr_code_changed_since_last_gate1(fr_id: str, project: Path, phase: int | None = None) -> bool:
    """Check whether FR source/test files have changed since last Gate 1 PASS.

    Returns True if code has changed (re-evaluation needed), False otherwise.
    Uses AST parsing to accurately determine if changed lines overlap with FR functions.
    """
    import subprocess as _sp
    import ast
    sha = fr_gate1_commit_sha(fr_id, project, phase=phase)
    if sha is None:
        return True  # No prior Gate 1 PASS (this phase) → treat as changed

    # 1. Check test files directly
    fr_files: list[str] = []
    num_match = re.match(r"FR-(\d+)", fr_id)
    num_str = num_match.group(1).zfill(2) if num_match else ""
    if num_str:
        for p in _git_test_patterns(project, num_str, str(int(num_str))):
            fr_files.append(p)
            
    r_test = _sp.run(
        ["git", "diff", "--name-only", sha, "HEAD", "--"] + fr_files,
        capture_output=True, text=True, cwd=str(project),
    )
    if r_test.stdout.strip():
        return True

    # 2. Check source files via AST diff overlap
    from core.utils.project_layout import ProjectLayout
    _layout = ProjectLayout(project)
    r_src = _sp.run(
        ["git", "diff", "--name-only", sha, "HEAD", "--",
         _layout.get_relative_str(_layout.active_src_dir)],
        capture_output=True, text=True, cwd=str(project),
    )
    changed_src = [f for f in r_src.stdout.splitlines() if f.endswith(".py")]
    
    for py_file in changed_src:
        curr_path = project / py_file

        if not curr_path.exists():
            continue

        try:
            content = curr_path.read_text(encoding="utf-8")
            if f"[{fr_id}]" not in content:
                continue

            tree = ast.parse(content)
            fr_ranges = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    doc = ast.get_docstring(node)
                    if doc and f"[{fr_id}]" in doc:
                        fr_ranges.append((node.lineno, getattr(node, "end_lineno", node.lineno)))

            if not fr_ranges:
                # string is in file but not in a docstring, default to changed
                return True

            # Single -U0 diff for both removed-tag check and hunk line parsing
            r_u0 = _sp.run(
                ["git", "diff", "-U0", sha, "HEAD", "--", py_file],
                capture_output=True, text=True, cwd=str(project),
            )
            # Fallback: tag was removed in the diff
            if f"[{fr_id}]" in r_u0.stdout:
                return True
            for line in r_u0.stdout.splitlines():
                if line.startswith("@@ "):
                    # @@ -old,n +new,n @@
                    try:
                        parts = line.split(" ")[2].split(",")
                        start_line = int(parts[0].lstrip("+"))
                        count = int(parts[1]) if len(parts) > 1 else 1
                        end_line = start_line + count - 1

                        for (fr_start, fr_end) in fr_ranges:
                            # Overlap check
                            if start_line <= fr_end and end_line >= fr_start:
                                return True
                    except Exception as hunk_exc:
                        print(f"[WARN] git diff hunk-header parse failed for {fr_id} "
                              f"(line {line!r}), skipping this hunk: {hunk_exc}", file=sys.stderr)
        except Exception as exc:
            # On parse error, fail safe
            print(f"[WARN] git diff hunk parse failed for {fr_id}: {exc}")
            return True

    return False

def validate_fr_coverage_immediate(
    project: Path, fr_id: "str | None" = None
) -> Optional[float]:
    """Line coverage %, measured right now.

    Returns:
        ``None``      — not measurable (no src/tests, pytest missing, timeout).
        ``float``     — coverage percentage (0.0 - 100.0), or 0.0 if tests
                        failed and coverage could not be read.

    Scope:
      * ``fr_id`` provided: coverage is restricted to the FR's
        ``fr_module_traceability`` modules. Bringing an empty-stub module that
        other FRs will activate would otherwise score 0% on FR-01's gate — the
        per-FR scope reflects what this FR actually owns.
      * ``fr_id`` absent: whole-project coverage. The remaining-after-other-FRs
        fraction is the entire system under test, so the whole-project
        number is the only honest signal that one piece isn't black.

    Round 57 站1 removed a `phase == 3` condition from that first branch. Only
    a per-FR gate passes `fr_id`, Gate 1 is that gate, and Gate 1's own config
    declares `scope: single_fr` at every phase it runs — so the phase was
    never the question. Keeping it here made this the second of three
    disagreeing answers (`gate_thresholds.is_per_fr_gate` is now the one).

    Why the original whole-project docstring was wrong under P3 TDD:
    taskq-cc's P3 run (Round 56) showed FR-01 hitting 95% on its own
    modules but being reported as a low-coverage FAIL because the SAB
    declared 10 phantom modules that other FRs will activate later. The
    gate treated their absence as an FR-01 defect — the per-FR scope
    is the correct answer for the per-FR rule (HR-08-style: a phase
    doesn't carry scope beyond its own deliverables).

    Round 25: the pytest invocation moved to
    ``core.quality_gate.test_suite_run.run_suite`` — this function used to
    hand-roll its own argv with NO test target at all, relying on pytest's
    rootdir discovery. That is the exact shape Round 22 removed from
    ``_advance_prechecks`` (a bare call also collects ``harness/tests/*``,
    since harness/ is vendored inside the project tree); the sibling here was
    missed then. It is also one of four call sites that each ran the suite
    separately inside a single advance-phase — see the module docstring of
    test_suite_run for the measurements.
    """
    from core.quality_gate.test_suite_run import run_suite, run_suite_for_fr

    result = run_suite_for_fr(project) if fr_id is not None else run_suite(project)
    if not result.ran:
        return None
    if result.coverage is None:
        # No coverage number: preserve the pre-Round-25 contract — a green suite
        # with an unreadable report is 0.0, a red one is "not measured".
        return 0.0 if result.passed else None

    # Per-FR scope whenever the caller named an FR: only a per-FR gate does.
    if fr_id is not None:
        _scope = _fr_module_paths(project, fr_id)
        if _scope is None:
            # manifest / SAB unreadable — fall through to whole-project.
            return result.coverage
        if _scope.is_phantom:
            # Plan F (Round 50+): FR declared a scope but its source file
            # is missing on disk. Reporting the whole-project number here
            # would silently OK a phantom deliverable, so refuse to measure
            # instead — ``None`` propagates to `_gate1_per_fr_coverage_verdict`
            # as a BLOCK. Pre-Plan-F this branch silently fell through.
            return None
        if _scope.is_no_scope:
            # FR has no `fr_module_traceability` entry — legitimate fall-through
            # to whole-project coverage (preserves pre-Plan-F behaviour).
            return result.coverage
        return _coverage_for_paths(project, list(_scope.paths), fallback=result.coverage)
    return result.coverage


def fr_coverage_from_last_run(project: "Path | str", fr_id: str) -> Optional[float]:
    """One FR's coverage, recomputed from the `.coverage` already on disk.

    Returns ``None`` when the per-FR scope cannot be computed at all — the SAB
    is missing, the FR declares no modules, or none of its modules were
    measured. That is "could not measure", which the caller must keep apart
    from "measured and failed" (Round 32 站4); this function does not invent a
    number and does not silently answer with the whole-project one.

    Round 56 站6. `validate_fr_coverage_immediate(fr_id=…)` also scopes per FR,
    but it goes through `run_suite` first — fine for its caller, wrong for a
    gate that has to ask about every FR in turn. This entry point executes
    nothing: the suite has already run, `.coverage` is on disk, and the
    per-FR answer is arithmetic over it.

    `project` is `Path`-typed, but callers (GateContext.project_root is
    documented `str`) sometimes pass the bare string. Coerce here so the
    helper does not raise `TypeError: unsupported operand type(s) for /:`
    in the middle of a finalise run (the production crash on FR-07 GATE1
    was exactly this — the per-FR fix landed but the gate had no path-coerce
    guard, so the first cross-validation of the new visitor raised the bug
    and the orchestrator tore the run down).
    """
    record = fr_coverage_record(project, fr_id)
    return None if record is None else record.percent


@dataclass(frozen=True)
class ModuleScope:
    """Three-state FR-scope resolution result. Plan F (Round 50+).

    Before Plan F, `_fr_module_paths` returned ``Optional[list[str]]`` — a
    single ``None`` collapsed "no scope declared" with "scope declared but
    file missing on disk". `validate_fr_coverage_immediate` then silently
    fell through to whole-project coverage in both cases — a phantom FR
    scope would pass Gate 1 with a number that had nothing to do with its
    declared deliverable.

    ModuleScope separates the three cases:
      * ``is_no_scope=True`` — FR declared no ``fr_module_traceability``
        entry. Legitimate; the gate falls through to whole-project coverage
        (pre-Plan-F behaviour preserved).
      * ``is_phantom=True`` — FR declared a module but the file is missing
        on disk (and no package fallback resolved). The gate must BLOCK,
        because reporting any coverage number would silently OK a phantom
        deliverable.
      * ``has_paths=True`` — declared scope resolved to concrete files on
        disk; pass to coverage measurement.

    Both fields are tuples (immutable) so callers cannot mutate the
    resolver's result. Empty ``paths`` + non-empty ``declared`` is the
    only phantom shape; everything else is concrete or no-scope.
    """
    paths: tuple[str, ...]
    declared: tuple[str, ...]

    @property
    def is_no_scope(self) -> bool:
        return not self.declared and not self.paths

    @property
    def is_phantom(self) -> bool:
        return bool(self.declared) and not self.paths

    @property
    def has_paths(self) -> bool:
        return bool(self.paths)


@dataclass(frozen=True)
class FrCoverage:
    """One FR's coverage with both sides of the ratio and the files behind it.

    Round 57 站3. `_coverage_for_paths` computed `executed / coverable` and
    returned only the quotient, so S4 could put a per-FR percentage into
    `score` while `tool_output` still pointed at the whole-project pytest-cov
    audit — a verdict citing a file that contradicts it. Round 42 站4's rule:
    the denominator travels with the number.

    `percent` is None when nothing in scope was measured. That is "could not
    measure" and is not the same value as 0.0, which is a measurement over a
    non-empty denominator (Round 32 站4) — `measured` is the predicate both
    readers use so they cannot drift apart.
    """
    percent: Optional[float]
    executed: int
    coverable: int
    files: "list[str]"

    @property
    def measured(self) -> bool:
        return self.coverable > 0


def fr_coverage_record(project: "Path | str", fr_id: str) -> "Optional[FrCoverage]":
    """`fr_coverage_from_last_run` with its denominator and its file list.

    ``None`` when the FR's scope cannot be computed at all — no manifest,
    no declared modules, or declared modules missing from disk. The
    Plan-F (Round 50+) three-state ``ModuleScope`` collapses to ``None``
    here because the public contract still commits to "could not measure"
    for both "no scope declared" (legitimate) and "scope declared but
    missing" (phantom) — the latter is the gate's problem, not this
    record's. The caller (``fr_coverage_from_last_run``) reports ``None``
    as a measurement gap; the caller of ``validate_fr_coverage_immediate``
    distinguishes Phantom from NoScope and BLOCKs on phantom.
    """
    project = Path(project)
    scope = _fr_module_paths(project, fr_id)
    if scope is None or scope.is_no_scope or scope.is_phantom:
        return None
    return _coverage_record_for_paths(project, list(scope.paths))


def _fr_module_paths(project: "Path | str", fr_id: str) -> "ModuleScope | None":
    """The project-relative source paths this FR owns, as a ModuleScope.

    Round 57 站2: one call to `core.quality_gate.cov_utils`. That module has
    answered "which files does this FR own" since before Round 18 — two
    production consumers (`cli/gate_cmds.py`'s Gate 1 tool overrides and
    `cli/fr_prompts/fix.py`'s COVERAGE-FIX prompt) already read it — and
    Round 56 站6 wrote a second answer here that did the dotted-name→path
    conversion and nothing else. Measured across all seven corpus projects
    and every FR, the two resolved to identical file sets, so this is a
    latent divergence rather than a live one; the shape it would have taken
    is an SAB entry like `pkg.executor` whose real code lives in
    `pkg/executor/runner.py`, where the SSOT resolver returns the package and
    the copy returned a path with no file behind it.

    Entries may be coverage-style globs (`pkg/executor/**/*.py`) — the
    package fallback emits those, and `_coverage_for_paths` expands them.

    Plan F (Round 50+) — return type changed from ``Optional[list[str]]``
    to ``Optional[ModuleScope]`` so the three states (no scope, phantom,
    concrete) are distinguishable at the caller. The phantom branch is the
    shape that previously slipped through as a silent fall-through to
    whole-project coverage; without this distinction a phantom FR would
    report a Gate-1 number unrelated to its declared deliverable.

    Returns ``None`` only when the project state itself is unreadable
    (manifest missing or corrupt): "could not measure". When the manifest
    is readable but the FR has declared scope, the result is a ModuleScope
    whose ``is_phantom`` / ``is_no_scope`` / ``has_paths`` flags tell the
    caller what to do.

    `test_file` is deliberately empty. `resolve_fr_scoped_src_files`'s
    Priority 2 infers scope from a test file's imports, which is right for a
    caller that is about to run that one test file and wrong here — this
    function answers about the FR's declared ownership, and inferring a
    wider scope from imports would quietly answer a different question.

    `project` is `Path`-typed but callers may pass bare strings (notably
    `GateContext.project_root`), so it is coerced: the pre-coercion version
    raised `TypeError: unsupported operand type(s) for /: 'str' and 'str'`
    out of a live FR-07 GATE1 and the orchestrator tore the run down.
    """
    project = Path(project)
    from core.quality_gate.cov_utils import resolve_fr_scoped_src_files
    from core.state_io import load_quality_manifest
    from core.utils.project_layout import ProjectLayout

    try:
        manifest = load_quality_manifest(project, lenient=True)
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict):
        return None

    # Plan F: read `fr_module_traceability` so we can tell "FR has no scope"
    # (ModuleScope.is_no_scope) from "FR scope declared but file missing on
    # disk" (ModuleScope.is_phantom). Both shapes previously collapsed to
    # the same `None` return — see the ModuleScope dataclass for the
    # pre/post-Plan-F failure-mode description.
    fr_trace = manifest.get("fr_module_traceability", {}).get(fr_id)
    declared: tuple[str, ...]
    if isinstance(fr_trace, str):
        declared = (fr_trace,)
    elif isinstance(fr_trace, list):
        declared = tuple(t for t in fr_trace if isinstance(t, str))
    else:
        declared = ()

    layout = ProjectLayout(project)
    try:
        src_dir = str(layout.active_src_dir.relative_to(layout.root))
    except ValueError:
        # active_src_dir outside the project root — the resolver joins
        # `project / src_dir`, so anything but a relative segment would
        # silently point elsewhere. Refuse rather than guess.
        return None
    paths = resolve_fr_scoped_src_files(str(project), fr_id, "", src_dir, manifest)
    return ModuleScope(
        paths=tuple(paths),
        declared=declared,
    )


def _coverage_for_paths(
    project: Path, paths: "list[str]", fallback: float
) -> float:
    """`_coverage_record_for_paths`'s percentage, or `fallback` if unmeasured.

    Kept for the caller that already holds a whole-project number to fall back
    to (`validate_fr_coverage_immediate`). Everything else should take the
    record, so the number and its denominator stay together.
    """
    record = _coverage_record_for_paths(project, paths)
    return fallback if record.percent is None else record.percent


def _coverage_record_for_paths(project: Path, paths: "list[str]") -> FrCoverage:
    """Recompute coverage from .coverage restricted to `paths`.

    Reads the on-disk `.coverage` data file using the coverage package
    directly. Modules in `paths` contribute to both numerator and
    denominator; modules outside `paths` do not contribute at all.
    `percent` is None when the data file is missing, the coverage package
    cannot read it, or nothing in scope was measured — all three are "could
    not measure", and the caller decides what to do about that.

    `paths` are project-relative and may be coverage-style globs
    (`pkg/executor/**/*.py`), which `resolve_fr_scoped_src_files` emits when
    an SAB entry names a package rather than a module. They are expanded with
    `Path.glob`, whose `**` means "zero or more directories" — the same thing
    it means to coverage's `--include`, and NOT the same thing `fnmatch`
    would do with it (fnmatch would require at least one intervening
    directory and so miss `executor/runner.py`).
    """
    _unmeasured = FrCoverage(percent=None, executed=0, coverable=0, files=[])
    try:
        import coverage  # noqa: WPS433 — runtime import keeps the hot path cheap
    except ImportError:
        return _unmeasured
    cov = coverage.Coverage(data_file=str(project / ".coverage"), data_suffix=None)
    try:
        cov.load()
    except Exception:
        return _unmeasured
    try:
        data = cov.get_data()
        measured = sorted(data.measured_files())
    except Exception:
        return _unmeasured
    # Resolve each entry to full filesystem paths. Coverage reports absolute
    # paths; `resolve_fr_scoped_src_files` returns project-relative ones, some
    # of them globs.
    from core.utils.project_layout import ProjectLayout
    layout = ProjectLayout(project)
    _scope_files: set[str] = set()
    for rel in paths:
        if any(ch in rel for ch in "*?["):
            _scope_files.update(str(p.resolve()) for p in layout.root.glob(rel))
            continue
        _scope_files.add(str((layout.root / rel).resolve()))
        # Also accept src-rooted paths (no `active_src_dir` prefix), which is
        # the shape a caller holding raw SAB module paths would produce.
        _scope_files.add(str((layout.active_src_dir / rel).resolve()))
    _total_executed = 0
    _total_coverable = 0
    _in_scope: list[str] = []
    for f in measured:
        fp = Path(f).resolve()
        if str(fp) not in _scope_files:
            continue
        try:
            analysis = cov._analyze(f)
        except Exception:
            logging.getLogger(__name__).debug("coverage analyze failed for %s", f)
            continue
        executed = len(analysis.executed)
        missing = len(analysis.missing)
        _total_executed += executed
        _total_coverable += executed + missing
        try:
            _in_scope.append(str(fp.relative_to(layout.root)))
        except ValueError:
            _in_scope.append(str(fp))
    if _total_coverable == 0:
        # Nothing in scope was measured. Not 0% — nobody looked.
        return _unmeasured
    return FrCoverage(
        percent=round(100.0 * _total_executed / _total_coverable, 2),
        executed=_total_executed,
        coverable=_total_coverable,
        files=sorted(_in_scope),
    )
