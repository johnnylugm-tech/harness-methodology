"""check commands: where to look next.

Split out of cli/check_cmds.py in R49-B. Two commands that produce a list of
places worth attention rather than a verdict — bug-hunt targets (Round 10's
threat-model-driven selection) and the gap analysis.

Neither blocks anything. Round 25 站3 took gap analysis out of preflight_all
for exactly that reason, and keeping the two together keeps the distinction
visible: a command in this file advises, and a command in gates.py decides.
"""

from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path

from core.state_io import load_quality_manifest
from core.utils.project_layout import ProjectLayout

def _target_resolver(project: Path):
    """One spelling per hunt target: every source names a file its own way
    (declared = dotted module, survivors = absolute path in whatever workdir
    mutmut ran in, CRG = either). Keyed by the raw spelling, the manifest
    listed one file twice and listed modules that are not files.

    Returns (target_path, owner_module_path, unresolved): both resolvers give a
    project-relative path to an existing file or None, and every spelling that
    could not be placed is appended to `unresolved` for the manifest to say so.
    """
    from detection.drift_detector import sab_module_to_path_variants

    unresolved: list[str] = []

    def owner_module_path(dotted: str) -> str | None:
        """dotted SAB/SEC module name -> on-disk relative path, same
        candidate expansion preflight_sab_check uses for SAB modules."""
        for rel_dir in ("03-development/src", "src"):
            for cand in sab_module_to_path_variants(dotted, rel_dir):
                candidate = project / cand
                if candidate.is_file():
                    return str(candidate.relative_to(project))
        return None

    def target_path(raw: str) -> str | None:
        cand = Path(raw)
        if not cand.is_absolute() and (project / raw).is_file():
            return str((project / raw).resolve().relative_to(project))
        if cand.is_absolute():
            try:
                rel = cand.resolve().relative_to(project)
                if (project / rel).is_file():
                    return str(rel)
            except ValueError:
                # Outside the project (a mutation workdir): the longest suffix
                # that names a file here is the same file. A bare filename is
                # not evidence of which file, so a suffix keeps a directory.
                parts = cand.parts[1:]
                for k in range(len(parts) - 1):
                    if (project / Path(*parts[k:])).is_file():
                        return str(Path(*parts[k:]))
        elif "/" not in raw and not raw.endswith(".py"):
            resolved = owner_module_path(raw)
            if resolved:
                return resolved
        unresolved.append(raw)
        return None

    return target_path, owner_module_path, unresolved


def cmd_bug_hunt_targets(args: argparse.Namespace) -> int:
    """v2.9 C4: aggregate hunt-targeting signals into bug_hunt_targets.json.

    Sources (each best-effort, provenance recorded):
      1. declared high-risk modules — quality_manifest.json "high_risk_modules"
      2. CRG hub risk — .sessi-work/crg_metrics.json hub_risk_map (critical/high)
      3. mutation survivors — .methodology/mutation_survivors.json (C5 artifact)
      4. integration_coverage — latest gate result breakdown
      5. threat_model — SAD.md §6 STRIDE-lite threats (Round 10): each
         threat's owner_module is a forced attack-vector seed, resolved to
         an on-disk path the same way preflight_sab_check resolves SAB
         module entries
      6. source inventory — remaining src files become standard (1-lens) targets

    Output feeds harness/ssi/prompts/hunt_bugs.md: high_risk modules get the
    3-lens deep scan, standard get 1 general lens; survivor entries tell
    hunters which functions have behavior no test asserts; threat_model
    entries tell hunters which declared attack vector to specifically probe.
    """
    from datetime import datetime, timezone

    from core.utils.lang_patterns import iter_source_files, project_language

    project = Path(args.project).resolve()
    language = project_language(project)
    sources: dict = {}

    # 1. Declared high-risk modules (machine-readable owner declaration)
    declared: list[dict] = []
    manifest = load_quality_manifest(project, lenient=True)
    for entry in manifest.get("high_risk_modules", []):
        if isinstance(entry, str):
            declared.append({"path": entry, "risk": ""})
        elif isinstance(entry, dict) and entry.get("path"):
            declared.append({"path": entry["path"],
                             "risk": entry.get("risk", "")})
    sources["declared"] = len(declared)

    # 2. CRG hub risk map (critical/high hubs)
    crg_hubs: list[dict] = []
    crg_path = project / ".sessi-work" / "crg_metrics.json"
    try:
        crg = json.loads(crg_path.read_text(encoding="utf-8"))
        for hub in (crg.get("hub_risk_map") or {}).get("hubs", []):
            if hub.get("severity") in ("critical", "high") and hub.get("file"):
                crg_hubs.append(hub)
    except (OSError, json.JSONDecodeError):
        pass
    sources["crg_hubs"] = len(crg_hubs)

    # 3. Mutation survivors (C5 artifact)
    survivors: list[dict] = []
    surv_path = project / ".methodology" / "mutation_survivors.json"
    try:
        survivors = json.loads(
            surv_path.read_text(encoding="utf-8")
        ).get("survivors", [])
    except (OSError, json.JSONDecodeError):
        pass
    sources["mutation_survivors"] = len(survivors)

    # 4. integration_coverage from the latest gate result
    integration: dict | None = None
    for gate_num in (4, 3, 2):
        gpath = project / ".methodology" / f"gate{gate_num}_result.json"
        try:
            gdata = json.loads(gpath.read_text(encoding="utf-8"))
            dim = (gdata.get("breakdown") or {}).get("integration_coverage")
            if isinstance(dim, dict) and dim.get("score") is not None:
                integration = {"gate": gate_num, "score": dim["score"]}
                break
        except (OSError, json.JSONDecodeError):
            continue
    sources["integration_coverage"] = integration is not None

    # 5. Threat model (SAD.md §6, Round 10) — each threat's owner_module is a
    # forced attack-vector seed, independent of CRG/mutation signals. An
    # honest applicability: none (or a missing/malformed block) contributes
    # zero threats, same as every other best-effort source above.
    from core.quality_gate.security_design import extract_security_block

    threats: list[dict] = []
    try:
        raw = extract_security_block(ProjectLayout(project).sad_path)
        sec = raw.get("security_design") if isinstance(raw, dict) else None
        if isinstance(sec, dict) and sec.get("applicability") == "full":
            threats = [t for t in sec.get("threats", []) if isinstance(t, dict)]
    except RuntimeError:
        pass
    sources["threat_model"] = len(threats)


    _target_path, _resolve_owner_module_path, unresolved = _target_resolver(project)

    # 6. Assemble: reasons accumulate per module path
    reasons: dict[str, list[str]] = {}
    for d in declared:
        note = f"declared{': ' + d['risk'] if d['risk'] else ''}"
        path = _target_path(d["path"])
        if path:
            reasons.setdefault(path, []).append(note)
    for hub in crg_hubs:
        path = _target_path(hub["file"])
        if path:
            reasons.setdefault(path, []).append(
                f"crg_hub:{hub['severity']} fan_in={hub.get('fan_in')}"
                + (" untested" if hub.get("untested") else "")
            )
    survivors_by_file: dict[str, int] = {}
    for s in survivors:
        path = _target_path(s["file"]) if s.get("file") else None
        if path:
            s["file"] = path
            survivors_by_file[path] = survivors_by_file.get(path, 0) + 1
    # Survivor density ≥3 in one file promotes it to high-risk; fewer stay
    # as annotations on the standard tier.
    for fpath, count in survivors_by_file.items():
        if count >= 3:
            reasons.setdefault(fpath, []).append(f"mutation_survivors:{count}")
    threat_paths: dict[str, str | None] = {}
    for t in threats:
        owner_module = t.get("owner_module")
        resolved = _resolve_owner_module_path(owner_module) if owner_module else None
        threat_paths[str(t.get("id"))] = resolved
        if resolved:
            reasons.setdefault(resolved, []).append(
                f"threat_model:{t.get('id')} {t.get('category')}"
            )
        elif owner_module:
            unresolved.append(owner_module)
    sources["unresolved"] = sorted(set(unresolved))

    inventory: list[str] = []
    for rel_dir in ("03-development/src", "src"):
        base = project / rel_dir
        if base.is_dir():
            inventory.extend(
                str(p.relative_to(project))
                for p in iter_source_files(base, language)
            )

    high_risk = [
        {"path": p, "name": Path(p).stem, "reasons": r}
        for p, r in sorted(reasons.items())
    ]
    high_paths = set(reasons)
    standard = [
        {"path": p, "name": Path(p).stem,
         **({"survivors": survivors_by_file[p]} if p in survivors_by_file else {})}
        for p in inventory if p not in high_paths
    ]

    git_sha = ""
    try:
        git_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=project,
            capture_output=True, text=True, timeout=10,
        ).stdout.strip()
    except (subprocess.SubprocessError, OSError):
        pass

    threat_model_out = [
        {"threat_id": t.get("id"), "category": t.get("category"),
         "description": t.get("description"), "owner_module": t.get("owner_module"),
         "path": threat_paths.get(str(t.get("id"))),
         "boundary": t.get("boundary"), "mitigation": t.get("mitigation"),
         "verified_by": t.get("verified_by")}
        for t in threats
    ]

    targets = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": git_sha,
        "language": language,
        "high_risk": high_risk,
        "standard": standard,
        "mutation_survivors": survivors,
        "integration_coverage": integration,
        "threat_model": threat_model_out,
        "sources": sources,
    }
    out_path = project / ".methodology" / "bug_hunt_targets.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(targets, indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")

    print(f"[bug-hunt-targets] {len(high_risk)} high-risk (3-lens), "
          f"{len(standard)} standard (1-lens) → {out_path.relative_to(project)}")
    for hr in high_risk:
        print(f"  HIGH {hr['path']}  ({'; '.join(hr['reasons'])})")
    if unresolved:
        print(f"  UNRESOLVED (no file on disk, not targeted): {', '.join(sorted(set(unresolved)))}")
    if not high_risk:
        print("  NOTE: no high-risk signals found — declare high_risk_modules in "
              ".methodology/quality_manifest.json, or run CRG recon / mutation "
              "precheck first for richer targeting.")
    return 0


_HUNT_PARTS_DIR = Path(".sessi-work") / "bug_hunt"


def _read_hunt_part(project: Path, part: int) -> "tuple[list | None, str]":
    path = project / _HUNT_PARTS_DIR / f"part-{part}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"cannot read {path.relative_to(project)}: {exc}"
    from core.quality_gate.bug_hunt_verifier import _REQUIRED_FINDING_FIELDS

    findings = doc.get("findings") if isinstance(doc, dict) else None
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return None, f"{path.relative_to(project)}: 'findings' must be a list of objects"
    for f in findings:
        missing = [k for k in _REQUIRED_FINDING_FIELDS if k not in f]
        if missing:
            return None, f"{path.relative_to(project)}: {f.get('id', '?')} is missing {missing}"
    return findings, ""


_PAIRS_DIR = _HUNT_PARTS_DIR / "pairs"
_TARGETS_RELPATH = Path(".methodology") / "bug_hunt_targets.json"
# Hunt-relevant manifest keys. `generated_at`, `git_sha` and `sources` change on
# every regeneration without changing what is hunted.
_TARGET_KEYS = ("high_risk", "standard", "threat_model")


def _sha256(payload: bytes) -> str:
    import hashlib

    return hashlib.sha256(payload).hexdigest()


def _file_sha(project: Path, rel: str) -> str:
    try:
        return _sha256((project / rel).read_bytes())
    except OSError as exc:
        return f"<unreadable: {exc.__class__.__name__}>"


def _load_manifest(project: Path) -> "dict | None":
    try:
        doc = json.loads((project / _TARGETS_RELPATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return doc if isinstance(doc, dict) else None


def _targets_digest(manifest: dict) -> str:
    view = {k: manifest.get(k) or [] for k in _TARGET_KEYS}
    return _sha256(json.dumps(view, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def _hunt_pairs(project: Path, manifest: dict) -> list[dict]:
    """The (target, lens) pairs the workflow hunts, in ITS dispatch order
    (spec_phase4 `huntPairs`): high-risk x 3 lenses, standard x general, then
    every threat that resolved to a file. The key binds a pair's checkpoint to
    the entry the hunter was prompted with and to the file's content."""
    out: list[dict] = []

    def add(path: str, lens: str, entry: dict) -> None:
        fsha = _file_sha(project, path)
        # 16 hex chars: an agent transcribes every key, and 64 bits is ample for one manifest.
        key = _sha256(json.dumps([lens, entry, fsha], sort_keys=True,
                                 ensure_ascii=False).encode("utf-8"))[:16]
        out.append({"i": len(out), "path": path, "lens": lens, "key": key})

    for m in manifest.get("high_risk") or []:
        for lens in ("correctness", "concurrency", "resilience"):
            add(str(m.get("path")), lens, m)
    for m in manifest.get("standard") or []:
        add(str(m.get("path")), "general", m)
    for t in manifest.get("threat_model") or []:
        if t.get("path"):
            add(str(t["path"]), "threat-model", t)
    return out


def _hunted_paths(manifest: dict) -> list[str]:
    paths = [str(m.get("path")) for k in ("high_risk", "standard") for m in manifest.get(k) or []]
    paths += [str(t["path"]) for t in manifest.get("threat_model") or [] if t.get("path")]
    return sorted(set(paths))


def _read_rows(path: Path, project: Path, required: tuple) -> "tuple[list | None, str]":
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return None, f"cannot read {path.relative_to(project)}: {exc}"
    findings = doc.get("findings") if isinstance(doc, dict) else None
    if not isinstance(findings, list) or not all(isinstance(f, dict) for f in findings):
        return None, f"{path.relative_to(project)}: 'findings' must be a list of objects"
    for f in findings:
        missing = [k for k in required if k not in f]
        if missing:
            return None, f"{path.relative_to(project)}: {f.get('id', f.get('module', '?'))} is missing {missing}"
    return findings, ""


def _pair_rows(project: Path, key: str) -> "list | None":
    from core.quality_gate.bug_hunt_verifier import _REQUIRED_FINDING_FIELDS

    rows, _err = _read_rows(project / _PAIRS_DIR / f"{key}.json", project,
                            tuple(k for k in _REQUIRED_FINDING_FIELDS if k != "id"))
    return rows


def _record_pair(project: Path, key: str, chunks: int) -> int:
    """Check a pair's chunk files and store them as that pair's checkpoint."""
    from core.quality_gate.bug_hunt_verifier import _REQUIRED_FINDING_FIELDS

    manifest = _load_manifest(project)
    if manifest is None or key not in {p["key"] for p in _hunt_pairs(project, manifest)}:
        print(f"[record-bug-hunt] BLOCKED: {key} is not a pair of the current manifest and code")
        return 1
    required = tuple(k for k in _REQUIRED_FINDING_FIELDS if k != "id")
    rows: list = []
    for c in range(1, chunks + 1):
        chunk, err = _read_rows(project / _PAIRS_DIR / f"{key}.part-{c}.json", project, required)
        if chunk is None:
            print(f"[record-bug-hunt] BLOCKED: {err}")
            return 1
        rows.extend(chunk)
    (project / _PAIRS_DIR / f"{key}.json").write_text(
        json.dumps({"key": key, "findings": rows}, ensure_ascii=False) + "\n", encoding="utf-8")
    confirmed = sum(1 for f in rows if f.get("confirmed") is True)
    print(f"[record-bug-hunt] PAIR {key} findings={len(rows)} confirmed={confirmed}")
    return 0


def _recorded_resolutions(project: Path) -> dict:
    """The recorded report's findings by (pair key, row), for a re-assembly.

    A pair whose key is unchanged is the same hunter's rows on the same code, so
    what the resolver and the adjudicators wrote about them still applies; the
    checkpoint holds only the hunt's own `open` / verifier refutation. A
    resolution whose status is outside the vocabulary is not carried.
    """
    from core.quality_gate.bug_hunt_verifier import _VALID_STATUSES, REPORT_RELPATH

    try:
        report = json.loads((project / REPORT_RELPATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    out = {}
    for f in report.get("findings") or [] if isinstance(report, dict) else []:
        res = f.get("resolution") if isinstance(f, dict) else None
        if (isinstance(res, dict) and str(res.get("status", "")).lower() in _VALID_STATUSES
                and isinstance(f.get("pair"), str) and isinstance(f.get("pair_row"), int)):
            out[(f["pair"], f["pair_row"])] = f
    return out


def _hunt_row_defects(findings: list, carried: "frozenset[int]") -> list[str]:
    """A hunt records what its verifiers concluded and nothing else: a confirmed
    finding `open`, any other `refuted`. Resolving is the resolver's, later; a
    resolution carried over from the recorded report is the resolver's too."""
    out = []
    for i, f in enumerate(findings):
        res = f.get("resolution") if isinstance(f, dict) else None
        status = str(res.get("status", "")).lower() if isinstance(res, dict) else ""
        want = "open" if f.get("confirmed") is True else "refuted"
        if i not in carried and status != want:
            out.append(f"{f.get('id', f'finding[{i}]')}: a hunt records this finding as {want!r}, not {status!r}")
    return out


def _write_report(project: Path, findings: list, lenses: str, *, carried: "frozenset[int]" = frozenset()) -> int:
    from datetime import datetime, timezone

    from core.quality_gate.bug_hunt_verifier import REPORT_RELPATH, verify_bug_hunt_report
    from core.utils.subprocess_group import run_isolated

    from core.quality_gate.bug_hunt_verifier import canonical_finding_file

    # One coordinate system for every reader: the project-root-relative path, when it names one file.
    findings = [{**f, "file": canonical_finding_file(project, str(f.get("file", ""))) or f.get("file")}
                for f in findings]
    git_sha = run_isolated(["git", "rev-parse", "HEAD"], timeout=10, cwd=str(project)).stdout.strip()
    manifest = _load_manifest(project)
    confirmed = sum(1 for f in findings if f.get("confirmed") is True)
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_sha": git_sha,
        "targets_manifest": str(_TARGETS_RELPATH),
        "lenses": [s for s in (lenses or "").split(",") if s],
        "raw_count": len(findings),
        "confirmed_count": confirmed,
        "refuted_count": len(findings) - confirmed,
        "findings": findings,
    }
    if manifest is not None:
        # What was hunted, for bug-hunt-current. No manifest → no key, and a
        # report without the key is never read as current.
        report["targets_digest"] = _targets_digest(manifest)
        report["hunted_files"] = {p: _file_sha(project, p) for p in _hunted_paths(manifest)}
    out = project / REPORT_RELPATH
    out.parent.mkdir(parents=True, exist_ok=True)
    previous = out.read_bytes() if out.exists() else None
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # A schema defect, or a hunt row that is not what a hunt records, is a hunt
    # not to record. An open, unadjudicated or weakly resolved finding is not:
    # it is Gate 3's pending work on a well-formed report.
    malformed = (verify_bug_hunt_report(str(project)).schema_defects
                 or _hunt_row_defects(findings, carried))
    if malformed:
        rejected = project / ".sessi-work" / "bug_hunt_report.rejected.json"
        rejected.parent.mkdir(parents=True, exist_ok=True)
        rejected.write_bytes(out.read_bytes())
        if previous is None:
            out.unlink()
        else:
            out.write_bytes(previous)
        for reason in malformed:
            print(f"[record-bug-hunt] INVALID: {reason}")
        print(f"[record-bug-hunt] NOT RECORDED — the previous report is unchanged; rejected copy: {rejected.relative_to(project)}")
        return 1
    print(f"[record-bug-hunt] RECORDED findings={len(findings)} confirmed={confirmed} "
          f"refuted={len(findings) - confirmed} → {REPORT_RELPATH}")
    return 0


def cmd_record_bug_hunt(args: argparse.Namespace) -> int:
    """Write .methodology/bug_hunt_report.json from a workflow-dispatched hunt.

    The workflow fans out hunters and verifiers and decides each finding's
    `confirmed` itself. It has no filesystem, so agents hand the findings over
    in files small enough for one tool call each. `--pair KEY --chunks N`
    checkpoints one (target, lens) pair as soon as its verifiers are done, so a
    run that dies keeps every pair it finished; `--assemble-pairs` writes the
    report from every pair's checkpoint, numbering findings per module in
    dispatch order. `--part I` / `--assemble N` is the earlier whole-hunt form.
    Every count is derived here, not taken from the caller.
    """
    project = Path(args.project).resolve()
    if getattr(args, "pair", None):
        return _record_pair(project, args.pair, getattr(args, "chunks", 1) or 1)
    if getattr(args, "assemble_pairs", False):
        manifest = _load_manifest(project)
        if manifest is None:
            print(f"[record-bug-hunt] BLOCKED: cannot read {_TARGETS_RELPATH}")
            return 1
        pairs = _hunt_pairs(project, manifest)
        rows_by_pair = [_pair_rows(project, p["key"]) for p in pairs]
        missing = [p for p, rows in zip(pairs, rows_by_pair) if rows is None]
        if missing:
            print(f"[record-bug-hunt] BLOCKED: {len(missing)} of {len(pairs)} pair(s) not recorded — "
                  + ", ".join(f"{p['lens']}:{p['path']}" for p in missing[:5]))
            return 1
        carried = _recorded_resolutions(project)
        kept: set = set()
        numbered: list[dict] = []
        seq: dict[str, int] = {}
        for p, rows in zip(pairs, rows_by_pair):
            for n, r in enumerate(rows or []):
                m = str(r.get("module"))
                seq[m] = seq.get(m, 0) + 1
                row = {**r, "id": f"{m}#{seq[m]}", "pair": p["key"], "pair_row": n}
                prev = carried.get((p["key"], n))
                if prev is not None and all(prev.get(k) == r.get(k) for k in ("title", "line_start")):
                    row["resolution"] = prev["resolution"]
                    kept.add(len(numbered))
                numbered.append(row)
        return _write_report(project, numbered, args.lenses, carried=frozenset(kept))
    if args.part is not None:
        findings, err = _read_hunt_part(project, args.part)
        if findings is None:
            print(f"[record-bug-hunt] BLOCKED: {err}")
            return 1
        ids = [str(f.get("id", "")) for f in findings]
        confirmed = sum(1 for f in findings if f.get("confirmed") is True)
        print(f"[record-bug-hunt] PART {args.part} findings={len(findings)} confirmed={confirmed} "
              f"first={ids[0] if ids else '-'} last={ids[-1] if ids else '-'}")
        return 0

    findings = []
    for part in range(1, args.assemble + 1):
        chunk, err = _read_hunt_part(project, part)
        if chunk is None:
            print(f"[record-bug-hunt] BLOCKED: {err}")
            return 1
        findings.extend(chunk)
    return _write_report(project, findings, args.lenses)


def cmd_bug_hunt_pairs(args: argparse.Namespace) -> int:
    """List the hunt's pairs in dispatch order and which are already done.

    A pair is done when its checkpoint exists for the key computed NOW — the
    same entry and the same file content. The last line is the JSON the
    workflow reads; it carries keys and counts only, never findings (those
    stay on disk until --assemble-pairs).
    """
    project = Path(args.project).resolve()
    manifest = _load_manifest(project)
    if manifest is None:
        print(f"[bug-hunt-pairs] BLOCKED: cannot read {_TARGETS_RELPATH}")
        return 1
    listed = []
    for p in _hunt_pairs(project, manifest):
        rows = _pair_rows(project, p["key"])
        listed.append({**p, "done": rows is not None,
                       "findings": len(rows or []),
                       "confirmed": sum(1 for f in rows or [] if f.get("confirmed") is True)})
    if not getattr(args, "json", False):
        print(f"[bug-hunt-pairs] {sum(p['done'] for p in listed)} of {len(listed)} pair(s) done")
    print(json.dumps({"pairs": listed}, ensure_ascii=False))
    return 0


def _hunt_currency(project: Path) -> "tuple[bool, str]":
    from core.quality_gate.bug_hunt_verifier import REPORT_RELPATH, verify_bug_hunt_report
    from core.utils.subprocess_group import run_isolated

    try:
        report = json.loads((project / REPORT_RELPATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False, "no readable bug_hunt_report.json"
    manifest = _load_manifest(project)
    if manifest is None:
        return False, f"cannot read {_TARGETS_RELPATH}"
    hunted = report.get("hunted_files")
    if not isinstance(hunted, dict) or not report.get("targets_digest"):
        return False, "the report predates the freshness key — no measurement of what it hunted"
    if report["targets_digest"] != _targets_digest(manifest):
        return False, "the target set changed since the hunt"
    malformed = verify_bug_hunt_report(str(project)).schema_defects
    if malformed:
        return False, "the report is malformed: " + malformed[0]
    # A resolver MUST commit its fix to the finding's file, so a file the
    # report's own fix commits changed is still the code that was hunted plus
    # those fixes; any other change is code nobody hunted.
    fixes = [str((f.get("resolution") or {}).get("fix_commit") or "")
             for f in report.get("findings") or [] if isinstance(f, dict)]
    fixes = [x for x in fixes if len(x) >= 7]
    base = str(report.get("git_sha", ""))
    for path, sha in sorted(hunted.items()):
        if _file_sha(project, path) == sha:
            continue
        if run_isolated(["git", "diff", "--quiet", "HEAD", "--", path],
                        timeout=10, cwd=str(project)).returncode != 0:
            return False, f"{path} has an uncommitted change since the hunt"
        log = run_isolated(["git", "log", "--format=%H", f"{base}..HEAD", "--", path],
                           timeout=10, cwd=str(project))
        commits = log.stdout.split()
        if log.returncode != 0 or not commits:
            return False, f"{path} changed since the hunt and git cannot say by what"
        foreign = [c for c in commits if not any(c.startswith(x) or x.startswith(c) for x in fixes)]
        if foreign:
            return False, f"{path} changed since the hunt by {foreign[0][:12]}, not a fix commit of this report"
    return True, "every hunted file is unchanged or changed only by this report's fix commits"


def cmd_bug_hunt_current(args: argparse.Namespace) -> int:
    """Exit 0 when the recorded hunt still describes the code on disk.

    The workflow asks this before hunting: a hunt costs ~88 agents on a
    mid-size project, and re-running one on unchanged code is the waste this
    exists to stop. A report with no freshness key is never current.
    """
    project = Path(args.project).resolve()
    current, reason = _hunt_currency(project)
    if getattr(args, "json", False):
        print(json.dumps({"current": current, "reason": reason}, ensure_ascii=False))
    else:
        print(f"[bug-hunt-current] {'CURRENT' if current else 'STALE'}: {reason}")
    return 0 if current else 1


def cmd_bug_hunt_pending(args: argparse.Namespace) -> int:
    """List the confirmed critical/high findings Gate 3 would still block on.

    Round 115 站2. The workflow's resolver loop asks this instead of the
    resolver's own `pass` (Round 24's lesson: a verdict the judged party
    reports is not a verdict). Exit 1 while anything is pending. The last
    line is the JSON the workflow reads; `test_dir` is named so the resolver
    is told where the framework's suite looks, not a guess at the layout.
    """
    from core.quality_gate.bug_hunt_verifier import pending_findings
    from core.utils.project_layout import ProjectLayout

    project = Path(args.project).resolve()
    pending = pending_findings(project)
    layout = ProjectLayout(project)
    if args.json:
        print(json.dumps({"test_dir": layout.get_relative_str(layout.active_test_dir),
                          "pending": pending}, ensure_ascii=False))
    else:
        for p in pending:
            print(f"  {p['id']}  [{p['severity']}] {p['status']}: {p['title']}")
        print(f"[bug-hunt-pending] {len(pending)} pending")
    return 1 if pending else 0


def cmd_adjudicate_bug_hunt(args: argparse.Namespace) -> int:
    """Record two independent verifiers' verdict on a resolver's refutation.

    Round 115 站2 (老闆裁定). The input file (written by the workflow's
    recording agent, like `record-bug-hunt --part`) names the finding, the
    verdict and both verifiers' evidence; the binding — which refutation the
    verdict is about — is computed here from the report as it now reads,
    never taken from the caller.
    """
    from core.quality_gate.bug_hunt_verifier import REPORT_RELPATH, refutation_sha

    project = Path(args.project).resolve()
    try:
        entry = json.loads(Path(args.source).read_text(encoding="utf-8"))
        report = json.loads((project / REPORT_RELPATH).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[adjudicate-bug-hunt] BLOCKED: {exc}")
        return 1
    verdict = entry.get("verdict") if isinstance(entry, dict) else None
    evidence = entry.get("evidence") if isinstance(entry, dict) else None
    if verdict not in ("upheld", "rejected") or not (
            isinstance(evidence, list) and len(evidence) == 2):
        print("[adjudicate-bug-hunt] BLOCKED: needs {id, verdict: upheld|rejected, evidence: [a, b]}")
        return 1
    target = next((f for f in report.get("findings") or []
                   if isinstance(f, dict) and f.get("id") == entry.get("id")), None)
    resolution = target.get("resolution") if isinstance(target, dict) else None
    if not (target and target.get("confirmed") and isinstance(resolution, dict)
            and resolution.get("status") == "refuted"):
        print(f"[adjudicate-bug-hunt] BLOCKED: {entry.get('id')!r} is not a confirmed finding "
              f"the resolver refuted")
        return 1
    resolution["adjudication"] = {
        "verdict": verdict,
        "evidence": [str(e) for e in evidence],
        "refutation_sha": refutation_sha(str(resolution.get("refute_evidence", ""))),
    }
    (project / REPORT_RELPATH).write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[adjudicate-bug-hunt] ADJUDICATED id={entry['id']} verdict={verdict}")
    return 0


def cmd_run_gap_analysis(args: argparse.Namespace) -> int:
    """Run M3 gap analysis: detect gaps between SPEC.md and codebase."""
    project = Path(args.project).resolve()
    spec = args.spec or "SPEC.md"

    print(f"\n{'='*60}\nrun-gap-analysis (M3)  project={project}\n{'='*60}")

    # Fail fast if the spec file is missing (explicit user invocation — not a pipeline skip)
    spec_path = project / spec
    if not spec_path.exists():
        print(f"[ERROR] Spec file not found: {spec_path}")
        return 1

    report = _run_gap_analysis(project, similarity=args.similarity, spec=spec)

    if report.get("skipped"):
        reason = report.get("reason") or report.get("error", "unknown")
        print(f"  Skipped: {reason}")
        return 0

    summary = report.get("summary", {})
    print(f"\n{'─'*60}")
    print("Gap Analysis Results")
    print(f"{'─'*60}")
    print(f"  Total gaps : {summary.get('total', 0)}")
    print(f"  Missing    : {summary.get('missing', 0)}")
    print(f"  Incomplete : {summary.get('incomplete', 0)}")
    print(f"  Orphaned   : {summary.get('orphaned', 0)}")
    print(f"  Critical   : {summary.get('critical', 0)}")
    print(f"  Major      : {summary.get('major', 0)}")
    print(f"  Minor      : {summary.get('minor', 0)}")

    critical = summary.get("critical", 0)
    if critical > 0:
        print(f"\n[WARN] {critical} critical gap(s) detected")
        return 2  # 2 = critical gaps (distinct from hard error = 1)
    return 0


def _run_gap_analysis(project: Path, similarity: float = 0.6, spec: str = "SPEC.md") -> dict:
    """Run M3 gap analysis. Returns gap report dict; warns on failure."""
    try:
        from gap_detector.parser import SpecParser
        from gap_detector.scanner import CodeScanner
        from gap_detector.detector import GapDetector

        spec_path = project / spec
        if not spec_path.exists():
            print(f"  [M3] {spec} not found — skipping gap analysis")
            return {"skipped": True, "reason": f"{spec} not found"}

        parsed_spec = SpecParser(str(spec_path)).parse()
        scanner = CodeScanner(str(project))
        code = scanner.scan()
        detector = GapDetector(parsed_spec, code, similarity_threshold=similarity)
        gaps = detector.detect()
        summary = detector.get_summary()

        report = {
            "summary": {
                "total": summary.total_gaps, "missing": summary.missing,
                "incomplete": summary.incomplete, "orphaned": summary.orphaned,
                "critical": summary.critical, "major": summary.major,
                "minor": summary.minor,
            },
            "gaps": [{"type": g.gap_type, "severity": g.severity,
                       "reason": g.reason, "action": g.recommended_action}
                      for g in gaps],
        }
        report_path = project / ".methodology" / "gap_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, indent=2))
        print(f"  [M3] Gap report → {report_path}  "
              f"(total={summary.total_gaps}, critical={summary.critical})")
        return report
    except ImportError:
        print("  [M3] gap_detector unavailable — skipping gap analysis")
        return {"skipped": True, "reason": "gap_detector unavailable"}
    except Exception as exc:  # pylint: disable=broad-exception-caught
        print(f"  [M3] Gap analysis error: {exc}")
        return {"skipped": True, "error": str(exc)}


def register(sub) -> None:
    """Wire the advisory subcommands onto the main subparser action.

    R49-B 站3: a command's flags now live beside its body, so adding one
    touches this file and nothing else. Moved verbatim out of
    cli/check_cmds.py's 295-line register().
    """
    # bug-hunt-targets (v2.9 C4 — Gate-3 adversarial-review targeting manifest)
    bht = sub.add_parser(
        "bug-hunt-targets",
        help="Aggregate hunt-targeting signals (declared/CRG/survivors/coverage) "
             "into .methodology/bug_hunt_targets.json",
    )
    bht.add_argument("--project", default=".", help="Project root (default: .)")
    bht.set_defaults(func=cmd_bug_hunt_targets)

    rbh = sub.add_parser(
        "record-bug-hunt",
        help="Write .methodology/bug_hunt_report.json from a workflow-dispatched hunt's findings",
    )
    rbh.add_argument("--project", default=".", help="Project root (default: .)")
    mode = rbh.add_mutually_exclusive_group(required=True)
    mode.add_argument("--part", type=int, default=None,
                      help="check .sessi-work/bug_hunt/part-I.json and echo what it holds")
    mode.add_argument("--assemble", type=int, default=None,
                      help="write the report from parts 1..N")
    mode.add_argument("--pair", default=None,
                      help="checkpoint one pair from .sessi-work/bug_hunt/pairs/KEY.part-1..N.json")
    mode.add_argument("--assemble-pairs", action="store_true",
                      help="write the report from every pair's checkpoint")
    rbh.add_argument("--chunks", type=int, default=1, help="chunk files for --pair (default: 1)")
    rbh.add_argument("--lenses", default="", help="comma-separated lenses applied (with --assemble*)")
    rbh.set_defaults(func=cmd_record_bug_hunt)

    bhc = sub.add_parser(
        "bug-hunt-current",
        help="Exit 0 if the recorded hunt still describes the code (unchanged, or changed only by its fix commits)",
    )
    bhc.add_argument("--project", default=".", help="Project root (default: .)")
    bhc.add_argument("--json", action="store_true", help="print one JSON line for the workflow")
    bhc.set_defaults(func=cmd_bug_hunt_current)

    bhs = sub.add_parser(
        "bug-hunt-pairs",
        help="List the hunt's (target, lens) pairs in dispatch order and which are checkpointed",
    )
    bhs.add_argument("--project", default=".", help="Project root (default: .)")
    bhs.add_argument("--json", action="store_true", help="print only the JSON line")
    bhs.set_defaults(func=cmd_bug_hunt_pairs)

    bhp = sub.add_parser(
        "bug-hunt-pending",
        help="List confirmed critical/high findings Gate 3 would still block on (exit 1 if any)",
    )
    bhp.add_argument("--project", default=".", help="Project root (default: .)")
    bhp.add_argument("--json", action="store_true", help="print one JSON line for the workflow")
    bhp.set_defaults(func=cmd_bug_hunt_pending)

    abh = sub.add_parser(
        "adjudicate-bug-hunt",
        help="Record two verifiers' verdict on a resolver's refutation of a confirmed finding",
    )
    abh.add_argument("--project", default=".", help="Project root (default: .)")
    abh.add_argument("--from", dest="source", required=True,
                     help="JSON file {id, verdict: upheld|rejected, evidence: [a, b]}")
    abh.set_defaults(func=cmd_adjudicate_bug_hunt)

    # run-gap-analysis (M3)
    ga = sub.add_parser(
        "run-gap-analysis",
        help="M3: Detect gaps between SPEC.md and codebase implementation",
    )
    ga.add_argument("--project",    default=".", help="Project root (default: .)")
    ga.add_argument("--spec",       default="SPEC.md", help="Path to SPEC.md")
    ga.add_argument("--similarity", type=float, default=0.6,
                    help="Similarity threshold for matching (default: 0.6)")
    ga.set_defaults(func=cmd_run_gap_analysis)
