#!/usr/bin/env python3
"""Phase 8 deterministic doc generator.

Reads state.json, quality_manifest.json, and the latest git commit,
then renders templates/CONFIG_RECORDS.md + templates/RELEASE_CHECKLIST.md
into 08-config/ via string.Template. Replaces the LLM-agent-based doc
production that previously stalled 4 times in P8 (workflow stall count
before this change).

Why deterministic:
  - CONFIG_RECORDS.md and RELEASE_CHECKLIST.md are 100% derivable from
    project metadata that already exists in .methodology/. The LLM
    had nothing to invent — every value came from git/state/manifest.
  - Phase 8 reviewer still has work: read the script's output, flag
    any missing sections, append human-only context. But the heavy
    lifting (placeholder filling, atomic writes) is no longer at the
    mercy of model latency.

Usage:
    python phase8_doc_gen.py --project .
    python phase8_doc_gen.py --project . --output-dir /tmp/p8test
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from string import Template

_HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(_HERE.parent))  # repo root for core imports

from core.quality_gate import min_coverage_floor  # noqa: E402
from core.utils.project_layout import ProjectLayout  # noqa: E402


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _git(*args: str, cwd: Path) -> str:
    """Run a git command and return stdout. Empty string on failure."""
    try:
        r = subprocess.run(
            ["git", *args],
            capture_output=True, text=True,
            cwd=str(cwd), timeout=10,
        )
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _collect(project: Path, completing_phase: "int | None" = None) -> dict:
    """Aggregate all data needed to fill the templates."""
    state = _read_json(project / ".methodology" / "state.json")
    manifest = _read_json(project / ".methodology" / "quality_manifest.json")
    gate_results = manifest.get("gate_results", {}) if isinstance(manifest, dict) else {}
    gate1 = gate_results.get("gate1", {}) if isinstance(gate_results, dict) else {}

    frs = []
    for fr_id, info in sorted(gate1.items()):
        if isinstance(info, dict):
            frs.append({
                "id": fr_id,
                "score": info.get("score", "—"),
                "passed": info.get("passed", False),
            })

    return {
        "project_name": state.get("project", project.name),
        "version": _git("describe", "--tags", "--always", cwd=project) or "v0.0.0",
        "git_hash": _git("rev-parse", "--short", "HEAD", cwd=project) or "unknown",
        "release_date": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "current_phase": state.get("current_phase", 8),
        "phase_truth_passed": state.get("phase_truth_passed", False),
        "frs": frs,
        "fr_summary": ", ".join(f["id"] for f in frs) or "(none)",
        "min_coverage": _declared_min_coverage(project, manifest),
        **_release_facts(project, state, completing_phase),
    }


def _release_facts(project: Path, state: dict, completing_phase: "int | None" = None) -> dict:
    """What RELEASE_CHECKLIST.md states as measured (Round 115 站6).

    The template used to have no placeholder at all, so all eleven corpus
    checklists were five unchecked boxes. Each value here is read from the
    record that already holds it; an absent record is said, never defaulted.

    *completing_phase* is the phase advance-phase is recording as it renders:
    its `phase_completed` entry holds the handover commit's sha, so it cannot
    exist until the commit that carries this document does.
    """
    from core.quality_gate.bug_hunt_verifier import (
        DEFECT_SEVERITIES, defect_summary, pending_findings,
    )

    recorded = state.get("phase_completed")
    done: dict = recorded if isinstance(recorded, dict) else {}
    missing = [f"P{n}" for n in range(1, 8) if str(n) not in done and n != completing_phase]
    gate4 = _read_json(project / ".methodology" / "gate4_result.json")
    if gate4:
        gate4_verdict = (f"{gate4.get('verdict') or ('PASS' if gate4.get('passed') else 'FAIL')}"
                         f" (composite {gate4.get('composite_score', '—')})")
    else:
        gate4_verdict = "no Gate 4 result"
    summary = defect_summary(project)
    if summary is None:
        open_blocking = other_open = "not measured — no bug hunt report"
    else:
        rows = [f"{p['id']} ({'open' if p['status'] == 'open' else 'refuted, not upheld by adjudication'})"
                for p in pending_findings(project)]
        open_blocking = f"{len(rows)} unresolved" + (": " + ", ".join(rows) if rows else "")
        counts = {s: summary["confirmed"][s]["open"] for s in DEFECT_SEVERITIES[2:]}
        other_open = ", ".join(f"{n} {s}" for s, n in counts.items()) + " open"
    return {
        "phases_completed": "P1–P7 recorded" if not missing else "missing " + ", ".join(missing),
        "gate4_verdict": gate4_verdict,
        "open_blocking": open_blocking,
        "other_open": other_open,
    }


def _declared_min_coverage(project: Path, manifest: dict) -> "float | str":
    """The project's coverage target for the release document, or a phrase.

    Round 109 站6. This field lands in a SHIPPED document, and it used to
    print the framework's `DEFAULT_MIN_COVERAGE` for a project that had
    declared no target — a reader takes a number in a release doc for the
    project's own. `None` would render as the literal "None", which is worse
    than either, so the absence is written in words.
    """
    floor = min_coverage_floor(manifest)
    if floor is not None:
        return floor
    from core.degradation_ledger import record_degradation
    from core.fault_owner import Owner
    record_degradation(
        project, "phase8-doc-gen", "no declared coverage target to publish",
        why=("quality_manifest.json declares no "
             "`quality_targets.min_coverage`, so the release document has no "
             "project target to state. Declare it under quality_targets in "
             "the SAB block of SAD.md"),
        owner=Owner.PROJECT)
    return "(not declared)"


def _render_template(template_path: Path, context: dict) -> str:
    """Render a Template file with safe_substitute (missing keys → literal ${key}).

    Safe substitute prevents KeyError when templates reference fields the
    generator does not yet collect — useful during incremental rollout
    where a new template field appears before the generator learns it.
    """
    text = template_path.read_text(encoding="utf-8")
    # Convert {var} placeholders to ${var} for Template. Three boundaries:
    #   (?<!\\)   — not preceded by a backslash (skip escaped \{)
    #   (?<!\{)   — not preceded by another { (skip {{var}} double braces
    #                which Template leaves literal as long as we don't
    #                touch the inner one)
    #   (?!\})    — not followed by a } (skip the closing half of {{var}})
    converted = re.sub(
        r"(?<!\\)(?<!\{)\{([a-zA-Z_][a-zA-Z_0-9]*)\}(?!\})", r"${\1}", text
    )
    return Template(converted).safe_substitute(context)


#: Where Phase 8's own writing starts (the config-docs step appends it).
_HUMAN_CONTEXT = "\n## Human Context"
#: The lines of CONFIG_RECORDS.md §1, which only the framework writes.
_VERSION_LINE = re.compile(r"^- (Version|Git Commit|Release Date): .*$", re.MULTILINE)


def generate(project_root: Path, output_dir: Path | None = None,
             completing_phase: "int | None" = None) -> dict:
    """Render both templates and write to output_dir. Returns a summary
    dict with the paths written (useful for tests).

    Round 132 站6: Phase 8 renders again after a Gate 4 re-check, by when it may
    have written both documents. CONFIG_RECORDS.md then keeps its tables, which
    were filled in place, and gets its version lines anew (Round 135: they named
    the commit before the re-check). RELEASE_CHECKLIST.md gets the framework's
    part anew, PENDING-HUMAN boxes included, above the project's own section.
    """
    output_dir = output_dir or ProjectLayout(project_root).phase8_config_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    context = _collect(project_root, completing_phase)

    config_text = _render_template(
        _HERE.parent / "templates" / "CONFIG_RECORDS.md", context
    )
    release_text = _render_template(
        _HERE.parent / "templates" / "RELEASE_CHECKLIST.md", context
    )

    config_path, release_path = output_dir / "CONFIG_RECORDS.md", output_dir / "RELEASE_CHECKLIST.md"
    kept = config_path.read_text(encoding="utf-8") if config_path.is_file() else ""
    if _HUMAN_CONTEXT in kept:
        for new in _VERSION_LINE.finditer(config_text):
            if old := re.search(rf"(?m)^- {new[1]}: .*$", kept):
                kept = kept[:old.start()] + new[0] + kept[old.end():]
        config_text = kept
    config_path.write_text(config_text, encoding="utf-8")
    if release_path.is_file():
        _, mark, written = release_path.read_text(encoding="utf-8").partition(_HUMAN_CONTEXT)
        release_text += mark + written
    release_path.write_text(release_text, encoding="utf-8")
    return {
        "config_path": config_path,
        "release_path": release_path,
        "context": context,
    }


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    p.add_argument("--project", required=True, help="Project root")
    p.add_argument("--output-dir", help="Override output directory")
    args = p.parse_args()

    project = Path(args.project).resolve()
    if not (project / ".methodology").is_dir():
        print(f"[ERROR] {project}/.methodology/ not found", file=sys.stderr)
        return 1

    result = generate(project, Path(args.output_dir) if args.output_dir else None)
    print(f"  [P8] {result['config_path']}")
    print(f"  [P8] {result['release_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())