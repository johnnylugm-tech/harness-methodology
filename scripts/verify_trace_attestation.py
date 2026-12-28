#!/usr/bin/env python3
"""verify_trace_attestation.py — CI verifier for trace attestation (PR 3).

Re-derives the traceability matrix at the same git SHA and compares the
SHA-256 hash against the committed attestation. The committed attestation
is the "claim"; the re-derivation is the "proof".

Exit codes (must match harness_cli.cmd_verify_trace wrapper):
  0 — attestation matches re-derived matrix (clean)
  1 — SHA mismatch (code, tests or test RESULTS moved since the attestation;
      the message names what, and which tests are red)
  2 — attestation.json not found (first run; prompt user to run
      `build-trace-attestation --write`)
  3 — schema error or re-derive failure (framework-side issue)

Usage:
    python3 scripts/verify_trace_attestation.py --project .
    python3 scripts/verify_trace_attestation.py --project . --gate 3
"""  # noqa: D401 (imperative mood)
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPT_DIR.parent))

from scripts.build_trace_attestation import (  # noqa: E402
    ATTESTATION_SCHEMA,
    DEFAULT_TRACE_DIR,
    COMMITTED_NAME,
    build_attestation,
)


EXIT_CLEAN = 0
EXIT_MISMATCH = 1
EXIT_MISSING = 2
EXIT_SCHEMA = 3


def _what_moved(stored: object, current: object, path: str = "") -> str:
    """The first few leaves that differ, as ` at <path>: <was> -> <now>`.

    Round 132 站1. An FR is "tested" only while its test passes, so a red or
    unrun test moves this hash with no line of code changed. "Code changed"
    sent taskq-cool's operator to re-attest a tree whose suite had stopped at
    its first failure.
    """
    def leaves(a: object, b: object, at: str) -> "list[str]":
        if a == b:
            return []
        if isinstance(a, dict) and isinstance(b, dict):
            return [d for k in sorted(set(a) | set(b), key=str)
                    for d in leaves(a.get(k), b.get(k), f"{at}.{k}" if at else str(k))]
        return [f"{at}: {str(a)[:80]} -> {str(b)[:80]}"]

    moved = leaves(stored, current, path)
    if not moved:
        return ""
    more = f" (+{len(moved) - 4} more)" if len(moved) > 4 else ""
    return " at\n    " + "\n    ".join(moved[:4]) + more


def _red_tests(project: Path) -> str:
    """The failing tests of the run the matrix was derived from (memoised)."""
    from core.quality_gate.test_suite_run import run_suite

    red = run_suite(project).red_messages
    if not red:
        return ""
    return ("The test suite is red, and a requirement whose test fails counts as untested. "
            "Fix these first:\n" + "".join(f"  [red] {line}\n" for line in red[:5]))


def verify_attestation(
    project: Path,
    overlay_path: Optional[Path] = None,
    trace_dir: Path = DEFAULT_TRACE_DIR,
) -> tuple[int, str]:
    """Return (exit_code, message). See module docstring for exit codes."""
    canonical_path = project / trace_dir / COMMITTED_NAME
    if not canonical_path.exists():
        return EXIT_MISSING, (
            f"{canonical_path} not found. "
            f"Run: python harness_cli.py build-trace-attestation "
            f"--project {project} --write"
        )

    try:
        stored = json.loads(canonical_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e:
        return EXIT_SCHEMA, f"attestation.json is malformed: {e}"

    if stored.get("schema") != ATTESTATION_SCHEMA:
        return EXIT_SCHEMA, (
            f"attestation schema {stored.get('schema')!r} != "
            f"{ATTESTATION_SCHEMA!r}"
        )

    try:
        rederived = build_attestation(project, overlay_path=overlay_path, trace_dir=trace_dir)
    except Exception as e:
        return EXIT_SCHEMA, f"re-derive failed: {e}"

    if stored.get("content_sha256") != rederived["content_sha256"]:
        return EXIT_MISMATCH, (
            f"SHA mismatch — the matrix differs from the attested one"
            f"{_what_moved(stored.get('matrix'), rederived['matrix'])}.\n"
            f"  stored:  {stored.get('content_sha256')}\n"
            f"  current: {rederived['content_sha256']}\n"
            f"{_red_tests(project)}"
            f"Re-run: python harness_cli.py build-trace-attestation "
            f"--project {project} --write"
        )

    return EXIT_CLEAN, "trace attestation matches re-derived matrix"


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify git-anchored FR trace attestation (PR 3)."
    )
    parser.add_argument("--project", required=True)
    parser.add_argument("--overlay", default=None)
    parser.add_argument("--gate", type=int, default=None,
                        help="Gate number (informational; for CI log tagging)")
    parser.add_argument("--trace-dir", default=str(DEFAULT_TRACE_DIR))
    args = parser.parse_args(argv)

    project = Path(args.project).resolve()
    if not project.is_dir():
        print(f"ERROR: not a directory: {project}", file=sys.stderr)
        return 2
    overlay_path = Path(args.overlay).resolve() if args.overlay else None
    trace_dir = Path(args.trace_dir)

    code, msg = verify_attestation(project, overlay_path, trace_dir)
    if args.gate is not None:
        print(f"[gate {args.gate}] {msg}", file=sys.stderr)
    else:
        print(msg, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
