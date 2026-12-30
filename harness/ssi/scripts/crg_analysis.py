#!/usr/bin/env python3
"""
CRG Analysis: Convert raw reconnaissance data into structured, deterministic
metrics with explicit thresholds.

This is the "deep integration" layer. Without it, LLM reads CRG tool outputs
and makes subjective calls. With it, formulas + thresholds produce concrete
decisions that downstream scripts (score.py, improvement_plan.md,
evaluate_dimension.md) can act on without LLM judgment.

Input:  .sessi-work/crg_reconnaissance.json   (written by crg_reconnaissance.md)
Output: .sessi-work/crg_metrics.json          (consumed by score.py and prompts)

Primary metrics:
  - risk_score                  (from reconnaissance; 0.0-1.0)
  - eval_depth                  (deep | standard | fast — drives token budget)
  - community_cohesion_score    (0-100, feeds architecture sub-score)
  - flow_coverage_score         (0-100, feeds error_handling sub-score)
  - dead_code_ratio             (%, escalates severity if > threshold)
  - hub_risk_map                (fan_in → severity; feeds seed_issues)

Explicit thresholds (documented, reviewable, changeable):

  RISK_DEEP_THRESHOLD          0.7    risk_score ≥ this → deep analysis mandatory
  RISK_FAST_THRESHOLD          0.3    risk_score < this → fast scan allowed
  DEAD_CODE_ESCALATE_RATIO     0.05   dead/total > 5% → escalate low → medium
  HUB_CRITICAL_FAN_IN          15     fan_in ≥ this = critical severity
  HUB_HIGH_FAN_IN              8      fan_in ≥ this = high severity
  FLOW_GOOD_HANDLER_PCT        80     ≥ this% flows with handlers = healthy

The recon/severity thresholds are ENV-overridable via CRG_* env vars for
experimentation and are registered in docs/CONFIGURATION.md. The three that
decide the architecture gate — COHESION_HEALTHY, COMMUNITY_OVERSIZED,
COMMUNITY_MIN_SIZE — are not (Round 40 站3); per-project calibration of the
first goes through `crg_cohesion_healthy` in harness_config.json.
"""

from typing import Optional
import os
import sys
import json
from pathlib import Path

# Local imports
sys.path.insert(0, str(Path(__file__).parent))
try:
    import issue_tracker
except ImportError:
    issue_tracker = None


# ---------- Thresholds (ENV-overridable for experiments) ----------
def _tf(name: str, default: float) -> float:
    return float(os.environ.get(name, default))


def _ti(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


RISK_DEEP_THRESHOLD = _tf("CRG_RISK_DEEP", 0.7)
RISK_FAST_THRESHOLD = _tf("CRG_RISK_FAST", 0.3)
DEAD_CODE_ESCALATE_RATIO = _tf("CRG_DEAD_CODE_RATIO", 0.05)
HUB_CRITICAL_FAN_IN = _ti("CRG_HUB_CRIT_FANIN", 15)
HUB_HIGH_FAN_IN = _ti("CRG_HUB_HIGH_FANIN", 8)
FLOW_GOOD_HANDLER_PCT = _ti("CRG_FLOW_GOOD_PCT", 80)

# ---------- Thresholds that decide a gate (NOT env-overridable) ----------
# Round 40 站3. These three are the only constants in this module that reach a
# verdict: `compute_community_cohesion_score` is the formula
# `harness/crg_independent.py` reuses to produce the framework-owned
# architecture_score, which `crg-arch-check` blocks CI on from phase 3.
#
# They used to be _tf/_ti like their neighbours above, which made
# `CRG_COMMUNITY_OVERSIZED=1000` in a shell profile enough to turn a 97-member
# god community into a healthy one — in CI as easily as locally — while
# docs/CONFIGURATION.md said, in a section headed "Deliberately NOT
# configurable (anti-backdoor)", that `_community_oversized` was not
# calibratable. One of those two statements had to go, and the code was the
# one that was wrong.
#
# The sanctioned route survives and is better in every way that matters:
# `crg_cohesion_healthy` in .methodology/harness_config.json reaches the
# formula as the `cohesion_healthy` parameter. It is committed, so it applies
# to CI and to a local run alike, and it is reviewable, so a calibration is a
# decision someone made rather than a variable someone exported.
COHESION_HEALTHY = 0.3
COMMUNITY_OVERSIZED = 50
COMMUNITY_MIN_SIZE = 5

#: What `community_cohesion.score` measures. Round 113 站L: the share of
#: product communities within the size cap. Cohesion is still computed and
#: reported (`low_cohesion`), and no longer scored — see
#: compute_community_cohesion_score. Carried in every result so a drift
#: comparison can refuse two numbers taken with different rulers.
ARCHITECTURE_FORMULA = "per-file nodes<=50 (Round 138)"
#: The ruler of `compute_community_cohesion_score`, which since Round 138 only
#: supplies `low_cohesion` to the gate. The `metrics` CLI still reports it.
COMMUNITY_FORMULA = "size<=50; cohesion reported, not scored (Round 113)"


# ---------- Severity map for get_suggested_questions output ----------
# Maps CRG's suggested-question categories to (dimension, severity).
# Deep integration: CRG's own priorities become registry issues automatically.
SUGGESTED_Q_SEVERITY_MAP = {
    "bridge_needs_tests": ("test_coverage", "high"),
    "untested_hubs": ("test_coverage", "high"),
    "untested_hotspots": ("test_coverage", "medium"),
    "cross_community_coupling": ("architecture", "medium"),
    "thin_communities": ("architecture", "medium"),
    "god_modules": ("architecture", "high"),
    "dead_code": ("architecture", "low"),
    "surprising_connections": ("architecture", "medium"),
}


# =============== Metric Computations ===============


def compute_eval_depth(risk_score):
    """Risk-based eval depth gate. Drives token budget per dimension."""
    if risk_score is None:
        return "standard"
    if risk_score >= RISK_DEEP_THRESHOLD:
        return "deep"  # full LLM reasoning, read hubs + bridges
    if risk_score < RISK_FAST_THRESHOLD:
        return "fast"  # tool-only, skip LLM for Tier 3
    return "standard"


def compute_community_cohesion_score(
    communities: list,
    cohesion_healthy: Optional[float] = None,
    extra_excludes: Optional[list] = None,
    project_root: Optional[str] = None,
) -> dict:
    """
    Aggregate community cohesion into a 0-100 architecture sub-score.

    Test-only communities (name starts with 'tests' / 'test' / 'test_') are
    excluded from scoring: test files have no structural dependency edges
    with each other, so they always form an oversized zero-cohesion blob
    under directory-based grouping. Penalising that is misleading — it
    reflects the test harness layout, not architectural quality.

    Formula (Round 113 站L — see ARCHITECTURE_FORMULA and the block below):
      healthy = count(size <= COMMUNITY_OVERSIZED)
      score   = 100 * healthy / total_communities (excluding test-only)
    Communities below the cohesion floor are listed in `low_cohesion` and
    are not scored.

    Each unhealthy community is classified for diagnostic output.

    Optional per-project calibration (plumbed by the caller — this module
    must stay importable standalone under the CRG interpreter, so it never
    reads core.harness_config itself):
      cohesion_healthy — overrides COHESION_HEALTHY (builtin 0.3). Round 40
        站3 removed the env layer that used to sit between them: this param,
        fed from the committed harness_config.json, is now the only way to
        move the number, because it is the only one CI and a local run
        necessarily agree on.
      extra_excludes — fnmatch globs over repo-relative file paths; a
        community whose files are majority-matched (>50 %) is excluded
        from scoring, same rule as the tests/.methodology path detection.
      project_root — absolute repo root used to relativize community file
        paths (CRG emits absolute paths) before glob matching.
    """
    if not communities:
        return {"score": 100, "healthy": 0, "total": 0, "unhealthy": []}

    _thr = COHESION_HEALTHY if cohesion_healthy is None else float(cohesion_healthy)
    _excl_globs = [g for g in (extra_excludes or []) if isinstance(g, str)]
    _root = str(project_root).rstrip("/") if project_root else None

    def _rel(f: str) -> str:
        # CRG emits absolute member paths (…/src/taskq/cli.py::func);
        # relativize to the repo root so globs like ".claude/*" can match.
        if _root and f.startswith(_root + "/"):
            return f[len(_root) + 1:]
        return f.lstrip("/")

    # Round 57 站5: the `::symbol` suffix is stripped before glob matching.
    # `_dominant_file` has always split it off and this did not, so a glob
    # anchored at the end of the path could never match: `*.mjs` against
    # `scripts/js_src/a.mjs::run` is False. Measured on this repo's own
    # config, that made a live-looking calibration entry a no-op — and
    # nothing reported it, which is the finding rather than the glob.
    def _matching_globs(f: str) -> list:
        import fnmatch
        rel = _rel(f).split("::", 1)[0]
        return [g for g in _excl_globs if fnmatch.fnmatch(rel, g)]

    def _matches_exclude(f: str) -> bool:
        return bool(_matching_globs(f))

    # Exclude non-product communities from architecture scoring.
    # Three detection strategies (any is sufficient):
    #   Name-based: community name starts with "tests", "test", or "test_" —
    #     catches the primary test blob which is always named this way.
    #   Path-based: >50 % of the community's files are in a tests/ directory
    #     or under .methodology/ — catches integration-test communities whose
    #     name doesn't start with "test" (e.g. "integration-returns") and
    #     methodology helper files that are not product code.
    #   Config-based: >50 % of the community's files match a crg_excludes
    #     glob from .methodology/harness_config.json (plumbed by the caller)
    #     — project tooling (workflow scripts, root driver scripts) is not
    #     product code. Note the `files` list is a capped sample (dump caps
    #     at 30 entries), so very large communities are majority-judged on
    #     that sample — same limitation as the path-based rule.
    def _is_non_product(c: dict) -> bool:
        name = c.get("name", "")
        if (name.split("-")[0] in ("tests", "test") or name.startswith("test_")):
            return True
        files: list[str] = c.get("files", [])
        if files:
            non_product = sum(
                1 for f in files
                if "/tests/" in f or "/test_" in f or "/.methodology/" in f
            )
            if non_product > len(files) / 2:
                return True
            if _excl_globs:
                excluded = sum(1 for f in files if _matches_exclude(f))
                if excluded > len(files) / 2:
                    return True
        return False

    def _dominant_file(files: "list[str]", rel) -> "Optional[str]":
        """The single file this community is mostly made of, if there is one.

        Round 42 站5. taskq-renew's two unhealthy communities,
        `storage-load-sub1` (size 12, cohesion 0.00) and `storage-load-sub2`
        (size 11, cohesion 0.00), are Leiden splitting the INTERNALS of one
        file — `storage/task_store.py`, 12,575 bytes, larger than taskq-plus's
        4,608-byte version of the same module, with both projects shipping
        five files in `storage/`. Nothing is fragmented on disk.

        That matters because of what the gate then tells the agent to do. Of
        the four remedies `harness_bridge` prints — add cross-module imports,
        merge small communities, split communities over 50, calibrate — the
        first three assume a community is a set of modules. None of them can
        act on one file's internal clusters, which leaves calibration as the
        only lever, and Round 38 removed the waiver that used to be the other
        one. Naming the file is what makes the remedy addressable.

        Majority, not plurality: >50 % of the sampled member paths. The `files`
        list is capped at 30 entries by the dump, so this is a sample-based
        judgement — the same limitation `_is_non_product` above carries and
        for the same reason.
        """
        if not files:
            return None
        counts: dict = {}
        for f in files:
            path = rel(f).split("::", 1)[0]
            counts[path] = counts.get(path, 0) + 1
        path, n = max(counts.items(), key=lambda kv: kv[1])
        return path if n > len(files) / 2 else None

    # Round 57 站5: what each exclude DID, not only what it was asked to do.
    # `_extra_excludes` below has always recorded the input; a glob that
    # matched nothing looked identical to one that removed a whole community,
    # so two entries written against another repo's directory layout sat in
    # this project's own config for a round with nothing to say so. Counted
    # over every community, independently of the name/path rules, so the
    # answer does not depend on which rule fired first.
    _files_matched: dict = {g: 0 for g in _excl_globs}
    _communities_matched: dict = {g: 0 for g in _excl_globs}
    for c in communities:
        _files = c.get("files", []) or []
        if not _files:
            continue
        _per_glob: dict = {g: 0 for g in _excl_globs}
        for f in _files:
            for g in _matching_globs(f):
                _per_glob[g] += 1
        for g, n in _per_glob.items():
            _files_matched[g] += n
            if n > len(_files) / 2:
                _communities_matched[g] += 1

    _scored_communities = [c for c in communities if not _is_non_product(c)]
    _excluded = len(communities) - len(_scored_communities)

    # Round 113 站L: only the size cap is scored. Measured on 19 corpus graph
    # databases (read-only recompute, equal to CRG's stored cohesion on every
    # community): CRG counts an edge whose far end is in no community as
    # external, and every library call is such an edge — taskq-plus scored 2
    # of 13 product communities healthy on library-call density, which is why
    # templates/SAD.md taught agents to call a hub from every function body
    # and why 11 of 11 corpus projects lowered `crg_cohesion_healthy` (Round
    # 97). Excluding those edges leaves Leiden communities, low in cross-edges
    # by construction: median 1.00 in all 19, no discrimination. Over the
    # designed directories instead, a leaf package such as `models/` scores 0
    # by its role. None of the three measures architecture; a community over
    # the size cap does (a god cluster), so that is the score. Cohesion is
    # still computed and reported in `low_cohesion`, unscored.
    unhealthy = []
    low_cohesion = []
    healthy = 0
    for c in _scored_communities:
        cohesion = c.get("cohesion", 1.0)
        size = c.get("size", 0)
        _entry = {"name": c.get("name", "unknown"), "cohesion": cohesion, "size": size}
        _dominant = _dominant_file(c.get("files", []), _rel)
        if _dominant:
            _entry["dominant_file"] = _dominant
        if cohesion < _thr and size >= COMMUNITY_MIN_SIZE:
            low_cohesion.append(dict(_entry))
        if size > COMMUNITY_OVERSIZED:
            unhealthy.append({**_entry, "issues": [f"oversized({size})"]})
        else:
            healthy += 1

    total = len(_scored_communities)
    score = round(100.0 * healthy / total, 1) if total > 0 else 100
    return {
        "score": score,
        "healthy": healthy,
        "total": total,
        "total_all": len(communities),
        "excluded_test_communities": _excluded,
        "unhealthy": unhealthy,
        "low_cohesion": low_cohesion,
        "_formula": COMMUNITY_FORMULA,
        "_cohesion_threshold": _thr,
        "_community_oversized": COMMUNITY_OVERSIZED,
        "_community_min_size": COMMUNITY_MIN_SIZE,
        "_extra_excludes": list(_excl_globs),
        # The effect beside the input (Round 57 站5). `excludes_matched` is
        # per-glob: how many communities this glob ALONE would have excluded.
        # `excludes_files_matched` is the finer signal a zero in the first
        # cannot distinguish — a glob that matched files but never a majority
        # is calibrated too narrowly; one that matched no file at all is
        # pointed at a directory that does not exist.
        "excludes_matched": dict(_communities_matched),
        "excludes_files_matched": dict(_files_matched),
    }


def compute_file_size_score(
    node_counts: "dict[str, int]", language: str,
    extra_excludes: Optional[list] = None,
) -> dict:
    """Score architecture per product source file (Round 138).

    `node_counts` maps a repo-relative path to its number of graph nodes. A
    file over COMMUNITY_OVERSIZED is a god module. The score is 100 with none,
    and 80 - 10 per offender otherwise, so it is under the floor however large
    the project is and still rises as offenders are fixed. A file's node count
    depends on that file alone, unlike a Leiden community's size.
    """
    import fnmatch

    from core.utils.lang_patterns import is_test_file

    globs = [g for g in (extra_excludes or []) if isinstance(g, str)]
    # Round 139: asked of every file in the graph. It was asked of the communities,
    # which list at most 30 files each, so a live entry could read as a no-op.
    matched = {g: sum(fnmatch.fnmatch(f, g) for f in node_counts) for g in globs}
    for g, n in matched.items():
        if n == 0:
            print(
                f"[crg] crg_excludes: {g!r} matched no file in the graph — this "
                f"calibration entry is a no-op. Fix the path it was written "
                f"against, or delete it.",
                file=sys.stderr,
            )

    def _product(rel: str) -> bool:
        anchored = "/" + rel
        return not (
            is_test_file(rel, language)
            or any(d in anchored for d in ("/tests/", "/__tests__/", "/.methodology/"))
            or any(fnmatch.fnmatch(rel, g) for g in globs)
        )

    product = {f: n for f, n in node_counts.items() if _product(f)}
    over = sorted(
        ((n, f) for f, n in product.items() if n > COMMUNITY_OVERSIZED), reverse=True
    )
    return {
        "score": max(0, 80 - 10 * len(over)) if over else 100,
        "healthy": len(product) - len(over),
        "total": len(product),
        "unhealthy": [
            {"name": f, "size": n, "issues": [f"oversized({n})"]} for n, f in over
        ],
        "excludes_files_matched": matched,
        "_community_oversized": COMMUNITY_OVERSIZED,
        "_formula": ARCHITECTURE_FORMULA,
    }


def compute_flow_coverage_score(flows: list) -> dict:
    """
    Convert flow data to 0-100 error_handling sub-score.

    Each flow is expected to have `has_error_handler: bool`.
    Formula:
      score = 100 * flows_with_handler / total_flows
      Cap: scores above FLOW_GOOD_HANDLER_PCT reported as healthy.
    """
    if not flows:
        return {"score": 100, "with_handler": 0, "total": 0, "missing": []}

    with_handler = sum(1 for f in flows if f.get("has_error_handler"))
    total = len(flows)
    score = round(100.0 * with_handler / total, 1) if total > 0 else 100
    missing = [
        f.get("name", "unknown") for f in flows if not f.get("has_error_handler")
    ]

    return {
        "score": score,
        "with_handler": with_handler,
        "total": total,
        "missing": missing,
        "healthy": score >= FLOW_GOOD_HANDLER_PCT,
    }


def compute_dead_code_ratio(dead_code: list, total_nodes: int) -> dict:
    """
    Dead-code ratio + severity escalation decision.

    escalate_severity=True → reconnaissance should promote `low` dead_code
    findings to `medium` so they show up in the open-issue queue.
    """
    count = len(dead_code or [])
    ratio = (count / total_nodes) if total_nodes > 0 else 0.0
    escalate = ratio > DEAD_CODE_ESCALATE_RATIO
    return {
        "count": count,
        "total_nodes": total_nodes,
        "ratio": round(ratio, 4),
        "ratio_pct": round(ratio * 100, 2),
        "escalate_severity": escalate,
        "escalated_to": "medium" if escalate else "low",
    }


def compute_hub_risk_map(hubs: list, knowledge_gaps: list) -> dict:
    """
    Map each hub to a severity based on fan_in AND whether it is untested.

    untested hub is a knowledge-gap match; tested hub with high fan_in is
    still a risk (a fix can cascade) but lower severity than untested hub.
    """
    gap_names = {g.get("name") for g in (knowledge_gaps or []) if g.get("name")}

    mapped = []
    crit = high = medium = 0
    for h in hubs or []:
        name = h.get("name", "unknown")
        fan_in = h.get("fan_in", 0)
        untested = name in gap_names

        # Severity ladder: untested is one rung higher than tested
        if fan_in >= HUB_CRITICAL_FAN_IN:
            sev = "critical" if untested else "high"
        elif fan_in >= HUB_HIGH_FAN_IN:
            sev = "high" if untested else "medium"
        else:
            sev = "medium" if untested else "low"

        mapped.append(
            {
                "name": name,
                "file": h.get("file"),
                "fan_in": fan_in,
                "untested": untested,
                "severity": sev,
            }
        )

        if sev == "critical":
            crit += 1
        elif sev == "high":
            high += 1
        elif sev == "medium":
            medium += 1

    return {
        "hubs": mapped,
        "critical_count": crit,
        "high_count": high,
        "medium_count": medium,
    }


# =============== Top-Level Orchestration ===============


def _validate_recon(recon: dict) -> list:
    """
    Return a list of warning strings when key CRG fields are absent.

    These fields are populated by CRG MCP tools during reconnaissance.
    If they are missing it means CRG tools were unavailable — metrics
    will return safe defaults (no false negatives, no errors) but the
    caller should know the data is incomplete.
    """
    warnings = []
    expected = {
        "risk_score": "get_minimal_context",
        "high_risk_hubs": "get_hub_nodes",
        "low_cohesion_communities": "list_communities",
        "untested_hotspots": "get_knowledge_gaps",
        "dead_code": "refactor_tool(dead_code)",
        "flows": "list_flows / get_affected_flows",
        "suggested_questions": "get_suggested_questions",
    }
    for field, source_tool in expected.items():
        if recon.get(field) is None:
            warnings.append(
                f"  missing '{field}' (populated by {source_tool}) — "
                "CRG MCP tools may have been unavailable during reconnaissance"
            )
    return warnings


def compute_metrics(recon: dict, prev_metrics: Optional[dict] = None) -> dict:
    """
    Run all metric computations. Single call for full analysis.

    If prev_metrics (from a previous round) is provided, per-round
    structural_drift is computed against it. Otherwise drift = 0.0.

    Graceful degradation: if CRG MCP tools were unavailable during
    reconnaissance, key fields will be absent. All sub-computations
    handle missing/empty data with safe defaults:
      - risk_score=None  → eval_depth='standard' (not fast, not deep)
      - empty communities → cohesion_score=100 (no unhealthy signal)
      - empty flows       → flow_coverage=100
      - empty dead_code   → no escalation
      - empty hubs        → no hub-risk issues

    Warnings are emitted to stderr (and included in output) so the
    caller can tell the difference between "no issues found" and
    "data not available".
    """
    warnings = _validate_recon(recon)
    if warnings:
        print(
            "[crg_analysis] WARNING: reconnaissance data incomplete.\n"
            + "\n".join(warnings)
            + "\n  → safe defaults applied; metrics reflect NO CRG signal.",
            file=sys.stderr,
        )

    risk_score = recon.get("risk_score")
    stats = recon.get("graph_stats", {})
    total_nodes = stats.get("nodes", 0) or 0

    communities = (
        recon.get("low_cohesion_communities", [])
        + recon.get("communities", [])  # accept either key
    )
    # de-dup by name if both present
    seen = set()
    deduped = []
    for c in communities:
        n = c.get("name")
        if n and n in seen:
            continue
        if n:
            seen.add(n)
        deduped.append(c)

    cohesion_result = compute_community_cohesion_score(deduped)
    flow_result = compute_flow_coverage_score(recon.get("flows", []))
    dead_result = compute_dead_code_ratio(recon.get("dead_code", []), total_nodes)
    hub_result = compute_hub_risk_map(
        recon.get("high_risk_hubs", []),
        recon.get("untested_hotspots", []),
    )

    # Per-round structural drift: compare against previous round if available
    current_snapshot = {
        "community_cohesion": cohesion_result,
        "flow_coverage": flow_result,
        "dead_code": dead_result,
        "hub_risk_map": hub_result,
    }
    drift = (
        structural_drift(prev_metrics, current_snapshot)["drift"]
        if prev_metrics is not None
        else 0.0
    )

    return {
        "risk_score": risk_score,
        "eval_depth": compute_eval_depth(risk_score),
        "data_warnings": warnings,
        "thresholds": {
            "risk_deep": RISK_DEEP_THRESHOLD,
            "risk_fast": RISK_FAST_THRESHOLD,
            "cohesion_healthy": COHESION_HEALTHY,
            "community_oversized": COMMUNITY_OVERSIZED,
            "community_min_size": COMMUNITY_MIN_SIZE,
            "dead_code_escalate_ratio": DEAD_CODE_ESCALATE_RATIO,
            "hub_critical_fan_in": HUB_CRITICAL_FAN_IN,
            "hub_high_fan_in": HUB_HIGH_FAN_IN,
            "flow_good_handler_pct": FLOW_GOOD_HANDLER_PCT,
        },
        "community_cohesion": cohesion_result,
        "flow_coverage": flow_result,
        "dead_code": dead_result,
        "hub_risk_map": hub_result,
        "suggested_questions": recon.get("suggested_questions", []),
        "structural_drift": drift,
    }


# ============== Cross-Phase Structural Drift ==============


#: What structural drift is made of, and how much each part is worth.
#: Weights reflect the relative impact of each dimension on overall
#: architecture quality: cohesion > flow coverage > dead code > hub risk.
_DRIFT_WEIGHTS = {
    "community_cohesion": 0.4,
    "flow_coverage": 0.3,
    "dead_code": 0.2,
    "hub_risk_map": 0.1,
}


def _cohesion_delta(bl: dict, cur: dict) -> float:
    return abs(float(bl.get("score", 0)) - float(cur.get("score", 0))) / 100.0


def _ratio_delta(bl: dict, cur: dict) -> float:
    # dead_code.ratio is already 0.0–1.0 (count / total_nodes from
    # compute_dead_code_ratio), so no /100 normalisation is needed.
    return abs(float(bl.get("ratio", 0)) - float(cur.get("ratio", 0)))


def _hub_delta(bl: dict, cur: dict) -> float:
    def _share(d: dict) -> float:
        return int(d.get("critical_count", 0)) / max(int(d.get("total_hubs", 1)) or 1, 1)
    return abs(_share(bl) - _share(cur))


_DRIFT_DELTAS = {
    "community_cohesion": _cohesion_delta,
    "flow_coverage": _cohesion_delta,
    "dead_code": _ratio_delta,
    "hub_risk_map": _hub_delta,
}


def structural_drift(baseline: dict, current: dict) -> dict:
    """Weighted structural drift over the components both sides actually carry.

    Returns `{"drift", "weight_covered", "weight_total", "absent"}`. `drift` is
    0.0–1.0, renormalised over `weight_covered`, and is None when the two
    snapshots share no component at all — nothing was compared, and 0.0 would
    say the architecture did not move (Round 35).

      - 0.0 = no structural change
      - 0.3 = moderate drift (WARNING threshold)
      - 0.5 = significant drift (CRITICAL threshold)

    Round 111 站F3. The previous version returned the float alone and read a
    missing component as an unchanged one — `default=100` for the two score
    dicts, `.get("ratio", 0)` for dead code, `critical_count`/`total_hubs`
    defaults for hubs. That is correct for `compute_metrics`' own snapshot,
    which builds all four. It is wrong for the two GATE consumers, which read
    `.sessi-work/crg_metrics.json` from `harness/crg_independent.py` — a
    producer that emits `community_cohesion`, `large_functions_*` and
    `architecture_score` and nothing else. Scanned all 39 baseline/metrics
    files in the corpus: `flow_coverage`, `dead_code` and `hub_risk_map`
    appear zero times, so 60% of the weight was permanently zero and drift
    lived in [0, 0.4] against a 0.4 threshold — reachable only by cohesion
    falling from 100 to 0.

    Measured over the 13 corpus projects holding both a p4 and a p6 baseline:
    the largest movement, taskq-renew's cohesion 100.0 → 77.8, read as 0.0888
    and is 0.2220 here. No project crosses 0.4 either way.
    """
    absent: list[str] = []
    covered = 0.0
    weighted = 0.0
    for name, weight in _DRIFT_WEIGHTS.items():
        bl, cur = baseline.get(name), current.get(name)
        if not isinstance(bl, dict) or not isinstance(cur, dict):
            absent.append(name)
            continue
        if name == "community_cohesion" and bl.get("_formula") != cur.get("_formula"):
            # Round 113 站L: two scores taken with different rulers are not a
            # movement of the architecture. A baseline from before the formula
            # changed has no `_formula`.
            absent.append(f"{name} (scored by a different formula)")
            continue
        covered += weight
        weighted += weight * _DRIFT_DELTAS[name](bl, cur)

    total = sum(_DRIFT_WEIGHTS.values())
    return {
        "drift": round(min(weighted / covered, 1.0), 4) if covered else None,
        "weight_covered": round(covered, 4),
        "weight_total": total,
        "absent": absent,
    }


# =============== Issue Seeding ===============


def seed_issues_from_suggested_questions(
    registry: dict, metrics: dict, round_num: int = 0
) -> list:
    """
    Turn `get_suggested_questions` output into registry issues via
    SUGGESTED_Q_SEVERITY_MAP. Returns list of seeded issue_ids.
    """
    if issue_tracker is None:
        return []

    seeded = []
    for q in metrics.get("suggested_questions", []):
        # Each question should carry: {category, text, target?, file?}
        cat = q.get("category", "").lower().replace(" ", "_")
        dim_sev = SUGGESTED_Q_SEVERITY_MAP.get(cat)
        if not dim_sev:
            continue
        dim, sev = dim_sev
        finding = {
            "severity": sev,
            "message": q.get("text", f"CRG-suggested: {cat}"),
            "file": q.get("file"),
            "line": q.get("line"),
            "evidence": f"CRG get_suggested_questions: category={cat}",
        }
        iid = issue_tracker.add_finding(registry, finding, dim, round_num)
        seeded.append({"id": iid, "category": cat, "dim": dim, "severity": sev})
    return seeded


# =============== CLI ===============


def _help():
    print(f"""Usage: {sys.argv[0]} <command> [args]

Commands:
  metrics <recon.json> [out.json]
      Compute structured metrics from reconnaissance data.
      Default out: .sessi-work/crg_metrics.json

  depth_gate <recon.json>
      Print recommended eval depth: deep | standard | fast
      Exit 0 on success; prints ONLY the depth keyword for shell consumption.

  seed_issues <recon.json> <registry.json> <round>
      Auto-create registry issues from suggested_questions using severity map.
      Prints JSON list of seeded issue_ids.

  thresholds
      Print effective thresholds (after ENV overrides).
""")


def _load_recon(path: str) -> dict:
    return json.loads(Path(path).read_text())


def main():
    if len(sys.argv) < 2:
        _help()
        sys.exit(1)

    cmd = sys.argv[1]

    if cmd == "metrics":
        if len(sys.argv) < 3:
            _help()
            sys.exit(1)
        recon = _load_recon(sys.argv[2])
        out = sys.argv[3] if len(sys.argv) > 3 else ".sessi-work/crg_metrics.json"
        # Optional: previous round's metrics for per-round drift computation
        prev_path = sys.argv[4] if len(sys.argv) > 4 else None
        prev = _load_recon(prev_path) if prev_path else None
        metrics = compute_metrics(recon, prev_metrics=prev)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(json.dumps(metrics, indent=2, ensure_ascii=False))
        print(json.dumps(metrics, indent=2))

    elif cmd == "depth_gate":
        if len(sys.argv) < 3:
            _help()
            sys.exit(1)
        recon = _load_recon(sys.argv[2])
        print(compute_eval_depth(recon.get("risk_score")))

    elif cmd == "seed_issues":
        if len(sys.argv) < 5:
            _help()
            sys.exit(1)
        if issue_tracker is None:
            print("issue_tracker module unavailable", file=sys.stderr)
            sys.exit(1)
        recon_path = sys.argv[2]
        reg_path = sys.argv[3]
        round_num = int(sys.argv[4])
        recon = _load_recon(recon_path)
        prev_path = sys.argv[5] if len(sys.argv) > 5 else None
        prev = _load_recon(prev_path) if prev_path else None
        metrics = compute_metrics(recon, prev_metrics=prev)
        registry = issue_tracker.load(reg_path)
        seeded = seed_issues_from_suggested_questions(registry, metrics, round_num)
        issue_tracker.save(registry, reg_path)
        print(json.dumps(seeded, indent=2))

    elif cmd == "thresholds":
        print(
            json.dumps(
                {
                    "risk_deep": RISK_DEEP_THRESHOLD,
                    "risk_fast": RISK_FAST_THRESHOLD,
                    "cohesion_healthy": COHESION_HEALTHY,
                    "community_oversized": COMMUNITY_OVERSIZED,
                    "community_min_size": COMMUNITY_MIN_SIZE,
                    "dead_code_escalate_ratio": DEAD_CODE_ESCALATE_RATIO,
                    "hub_critical_fan_in": HUB_CRITICAL_FAN_IN,
                    "hub_high_fan_in": HUB_HIGH_FAN_IN,
                    "flow_good_handler_pct": FLOW_GOOD_HANDLER_PCT,
                },
                indent=2,
            )
        )

    else:
        _help()
        sys.exit(1)


if __name__ == "__main__":
    main()
