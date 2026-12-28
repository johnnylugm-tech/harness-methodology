"""Round 25 站1 — running this project's test suite has ONE implementation.

WHY THIS MODULE EXISTS
----------------------
A single `advance-phase --completed 3` used to run the whole test suite FIVE
times, in one process, seconds apart, with nothing changing in between:

    pytest --cov=…                       gate1_evidence (no test target at all)
    pytest <tests> --cov=…               FrameworkEnforcer, threshold 70/80
    pytest <tests>                       PhaseTruthVerifier.check_pytest
    pytest <tests> --cov=…               PhaseTruthVerifier.check_coverage
    pytest <tests> --cov=… --cov-fail-under=100   _advance_prechecks TDD block

The last one logically implies the first four (all green AND 100% ⇒ all green,
⇒ ≥70, ⇒ ≥80). Measured on the run-all-by-workflow P1-P8 evidence run: P3
prechecks 55.4s of which 53.7s was pytest; P1→P8 totalled 18 suite executions
and ~195s, while every non-test check in advance-phase summed to about 2s.

The duplication was a symptom. The defect was that four call sites each
hand-rolled the argv, so "the project's tests" had three different definitions
and "the project's source" two:

    gate1_evidence          test: (none — pytest rootdir)   cov: active_src_dir
    FrameworkEnforcer       test: hardcoded probe           cov: .coveragerc or "."
    PhaseTruthVerifier      test: active_test_dir           cov: .coveragerc or "."
    _advance_prechecks      test: active_test_dir           cov: active_src_dir

Round 22 already fixed exactly this for the fourth one — its root-cause note
(tests/test_advance_phase_pytest_scope.py) explains that a bare `pytest` from
the project root also collects harness/tests/* because harness/ is vendored
inside the tree. It did not fix the identical sibling in gate1_evidence, which
is still a bare call. The consequence reached a real project:
run-all-by-workflow commit 00e732e patched its own pyproject.toml mid-Phase-4
("Without pinning, pytest discovered the entire tree including harness/tests/*
which crashes during collection"), and the `[tool.mypy] exclude = ["^harness/"]`
in the same file is the same story for `mypy .`. The project was compensating
for a missing SSOT in the framework.

WHAT THIS MODULE GUARANTEES
---------------------------
One canonical execution per process, one canonical (test target, cov target),
one exact coverage number. Every threshold that existed before still exists and
still blocks — they now read the same measurement instead of each commissioning
their own. Measurement and judgement are separate concerns; this module only
measures.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess  # nosec B404
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from core.quality_gate.cov_utils import read_coveragerc_source
from core.quality_gate.source_tree_lock import run_against_source_tree
from core.utils.project_layout import ProjectLayout

__all__ = [
    "SuiteResult",
    "resolve_targets",
    "suite_timeout",
    "run_suite",
    "reset_suite_cache",
    "fr_test_outcomes",
    "select_fr_outcomes",
    "failing_nodeids",
    "fr_suite_verdict",
    "GREEN",
    "RED",
    "UNKNOWN",
    "DEFAULT_SUITE_TIMEOUT",
]

DEFAULT_SUITE_TIMEOUT = 300

# Files whose content can change what the suite reports without any source or
# test file changing. Part of the fingerprint so the in-process memo cannot
# serve a stale verdict across a config edit.
_CONFIG_FILENAMES = (
    "pyproject.toml",
    "setup.cfg",
    "pytest.ini",
    "tox.ini",
    ".coveragerc",
    "conftest.py",
)


@dataclass(frozen=True)
class SuiteResult:
    """One measurement of the project's test suite. Carries no verdict.

    `coverage` is the exact line percentage (e.g. 99.60317460317461), read from
    coverage's JSON report rather than the `TOTAL … n%` terminal line. The
    terminal line truncates, which is *equivalent* for the integer thresholds
    in use (floor(x) >= T ⟺ x >= T) but over-strict against a fractional
    quality_manifest `min_coverage`, and it reports 85.0% when the truth is
    85.9%. Exactness costs nothing here.

    `ran` is False when no measurement was possible or appropriate — a non-
    Python project, or a project with no source/test directory yet. Callers
    must decide what that means for them; this module does not.

    `skipped` is the pytest-reported skip count, parsed from the same run
    `passed` already comes from — pytest's own exit code is 0 whenever no
    test *fails*, even if some were skipped, so `passed` alone cannot answer
    "did every test actually run". `None` when no measurement was taken
    (`ran=False`); an `int` (0 or more) whenever a real pytest invocation
    happened, matching `coverage`'s None-vs-measured convention.

    `test_outcomes` maps `"<relative_test_file>::<test_function_name>"` to
    one of `"passed"`/`"skipped"`/`"failed"`/`"error"`, parsed from the same
    run's `--junitxml` output. This is the per-test granularity the
    traceability scanner needs to tell "a requirement is mentioned inside a
    test that actually passed" apart from "mentioned inside a test that was
    skipped/failed" — a whole-file presence check cannot make that
    distinction. `None` when no measurement was taken; an empty dict is a
    valid "measured, zero tests" result, distinct from "not measured".

    `red` is the failure + error count of the same `--junitxml` report, or
    `None` when there is no readable report. The terminal text cannot stand in
    for it: `addopts = -rN` or `--no-summary` removes every `FAILED` line.

    `red_messages` is one line per such failure or error, from that report:
    which test, and what it said.
    """

    passed: bool
    coverage: float | None
    test_target: str
    cov_target: str
    returncode: int
    output: str
    ran: bool
    reason: str = ""
    skipped: int | None = None
    test_outcomes: dict[str, str] | None = None
    red: int | None = None
    red_messages: tuple[str, ...] = ()


# project path -> (fingerprint, SuiteResult)
_CACHE: dict[str, tuple[str, SuiteResult]] = {}


def reset_suite_cache() -> None:
    """Drop the in-process memo. For tests and long-lived processes."""
    _CACHE.clear()


def resolve_targets(project: "str | Path") -> tuple[str, str]:
    """The one definition of (test target, coverage target) for this project.

    test target: `ProjectLayout.active_test_dir`, always explicit. A bare
    `pytest` with no path also collects harness/tests/* when harness/ is
    vendored inside the project (Round 22).

    cov target: an explicit `.coveragerc` `[run] source` wins — a project that
    scoped its own coverage meant it. Otherwise `ProjectLayout.active_src_dir`,
    NOT coverage's `"."` default: measured on the evidence project, `--cov=.`
    pulled `harness_cli.py` (the harness's own shim) and `conftest.py` into the
    denominator and reported 95.98% where the project's source is 100%.

    There is deliberately NO `"."` fallback on either target. A project with no
    source or test directory yet must come back as "nothing to measure" — the
    two callers that used to fall back to `"."` would run pytest over the whole
    project root, which is the collection bug Round 22 removed, reintroduced
    from the other side.
    """
    layout = ProjectLayout(Path(project))
    test_target = layout.get_relative_str(layout.active_test_dir)
    cov_target = layout.get_relative_str(layout.active_src_dir)
    if (Path(project) / ".coveragerc").is_file():
        declared = read_coveragerc_source(Path(project))
        if declared and declared != ".":
            cov_target = declared
    return test_target, cov_target


def suite_timeout(project: "str | Path") -> int:
    """Seconds to allow the suite. Floor 30.

    Precedence, unchanged from PhaseTruthVerifier._get_pytest_timeout (SG-5,
    Round 9 站3): harness_config ``values.phase_truth_pytest_timeout`` > legacy
    ``.methodology/enforcement.json::phase_truth.pytest_timeout_seconds`` >
    the configured default.

    Unifies four divergent settings: PhaseTruthVerifier's configurable value,
    gate1_evidence's hardcoded 120, FrameworkEnforcer's hardcoded 300, and the
    _advance_prechecks TDD block's *absence* of any timeout. That last one is
    the reason a single number is needed at all — an unbounded suite inside an
    unattended run is the stall class Round 24 站5 was written for. Projects
    whose suite legitimately runs longer than the default raise the configured
    value; they no longer get an unbounded run by accident.
    """
    from core.harness_config import get_value, value_is_configured

    root = Path(project)
    try:
        if value_is_configured(root, "phase_truth_pytest_timeout"):
            return max(30, int(get_value(root, "phase_truth_pytest_timeout")))
    except (TypeError, ValueError, KeyError):
        pass

    legacy = _legacy_timeout_seconds(root)
    if legacy is not None:
        return max(30, legacy)

    try:
        return max(30, int(get_value(root, "phase_truth_pytest_timeout")))
    except (TypeError, ValueError, KeyError):
        return DEFAULT_SUITE_TIMEOUT


def _legacy_timeout_seconds(project: Path) -> "int | None":
    """Legacy enforcement.json read + migration nudge, or None."""
    cfg_path = ProjectLayout(project).enforcement_config_path
    if not cfg_path.is_file():
        return None
    try:
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        value = cfg.get("phase_truth", {}).get("pytest_timeout_seconds")
    except (OSError, ValueError, AttributeError):
        return None
    if value is None:
        return None
    print("[test-suite] NOTE: reading legacy enforcement.json "
          "phase_truth.pytest_timeout_seconds — migrate to harness_config.json "
          "values.phase_truth_pytest_timeout (doctor flags this file)")
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _fingerprint(project: Path, test_target: str, cov_target: str) -> str:
    """sha256 over everything that can change what the suite reports.

    The memo below is per-process and every consumer runs within one
    advance-phase call, so this is a tripwire rather than a cache key: if
    anything under source, tests, or the test configuration changed between two
    consumers, the memo is discarded and the suite runs again. Same shape as
    core/quality_gate/env_contract.compute_source_fingerprint, including the
    \\x00 separator so "ab"+"c" cannot collide with "a"+"bc".
    """
    h = hashlib.sha256()
    for rel in (test_target, cov_target):
        base = project / rel
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.py")):
            h.update(str(path.relative_to(project)).encode("utf-8"))
            h.update(b"\x00")
            try:
                h.update(path.read_bytes())
            except OSError as exc:
                # Unreadable file: fold the error in so the fingerprint still
                # changes when the condition clears, instead of silently
                # matching a run that could read it.
                h.update(f"<unreadable:{exc}>".encode("utf-8"))
            h.update(b"\x00")
    for name in _CONFIG_FILENAMES:
        cfg = project / name
        h.update(name.encode("utf-8"))
        h.update(b"\x00")
        if cfg.is_file():
            try:
                h.update(cfg.read_bytes())
            except OSError as exc:
                h.update(f"<unreadable:{exc}>".encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


def _scrubbed_env() -> dict:
    """os.environ minus anything that looks like a credential.

    Adopted from PhaseTruthVerifier.check_pytest, which was the only one of the
    four call sites doing it. Unifying on the strictest existing behaviour
    cannot lower any bar: check_pytest already runs at P3/P4, so a suite that
    needs a secret in the environment was already blocked there.
    """
    env = os.environ.copy()
    for key in list(env):
        upper = key.upper()
        if any(token in upper for token in ("SECRET", "TOKEN", "KEY", "JWT")):
            env.pop(key, None)
    return env


#: Round 132 站1. A measurement has to see every test. A project's own
#: `addopts = -x` (or `--maxfail=N`) is prepended to this command line, so the
#: later option wins. taskq-cool at 6b51f101, one red perf test: 14 of 223
#: tests ran, coverage unreadable, and the trace attestation read the 209
#: tests that never ran as "code changed".
NO_FAIL_FAST_FLAG = "--maxfail=0"


def _measure(project: Path, test_target: str, cov_target: str,
             *, tolerate_collection_errors: bool = False) -> SuiteResult:
    timeout = suite_timeout(project)
    with tempfile.TemporaryDirectory(prefix="harness-cov-") as tmpdir:
        json_path = Path(tmpdir) / "coverage.json"
        junit_path = Path(tmpdir) / "junit.xml"
        cmd = [
            sys.executable, "-m", "pytest", test_target,
            *((COLLECTION_TOLERANT_FLAG,) if tolerate_collection_errors else ()),
            NO_FAIL_FAST_FLAG, "--tb=short", "-q",
            f"--cov={cov_target}",
            "--cov-report=term-missing",
            f"--cov-report=json:{json_path}",
            f"--junitxml={junit_path}",
        ]
        try:
            # Blocks until any in-flight `mutmut run` (mutation_enforcer.py)
            # has finished mutating/reverting paths_to_mutate — see
            # source_tree_lock.py. Without this, a suite run landing inside
            # a mutation window observes a genuinely mutated file and fails
            # for a reason that has nothing to do with the project's code.
            # Round 65 站1: the kill-the-whole-group half of this lives in
            # core.utils.subprocess_group, with the setsid that makes it
            # necessary. Inlining it here cost the two things `subprocess.run`
            # was doing for free — the `with Popen(...)` that closes the pipes
            # and reaps, and a handler wide enough to see KeyboardInterrupt.
            # Ctrl-C then unwound past the kill and released the lock below
            # while a pytest nobody was holding still wrote into the tree.
            proc = run_against_source_tree(
                cmd, project=project, timeout=timeout, env=_scrubbed_env(),
            )
        except subprocess.TimeoutExpired:
            return SuiteResult(
                passed=False, coverage=None, test_target=test_target,
                cov_target=cov_target, returncode=124, output="",
                ran=True, reason=f"test suite timed out after {timeout}s",
            )
        except FileNotFoundError as exc:
            return SuiteResult(
                passed=False, coverage=None, test_target=test_target,
                cov_target=cov_target, returncode=127, output="",
                ran=False, reason=f"pytest not runnable: {exc}",
            )
        output = proc.stdout + proc.stderr
        coverage = _read_coverage(json_path)
        test_outcomes = _parse_junit_outcomes(
            junit_path, project, collection_errors=tolerate_collection_errors)
        red = _junit_red_count(junit_path)
        red_messages = _junit_red_messages(junit_path)
    return SuiteResult(
        passed=proc.returncode == 0, coverage=coverage,
        test_target=test_target, cov_target=cov_target,
        returncode=proc.returncode, output=output, ran=True,
        skipped=_parse_skipped(output),
        test_outcomes=test_outcomes,
        red=red,
        red_messages=red_messages,
    )


def _resolve_classname(project: Path, classname: str) -> tuple[str, str]:
    """Split a JUnit `classname` into (relative_file_path, class_qualname).

    pytest reports `classname` as the dotted module path for a module-level
    test (e.g. `"a.b.test_x"` -> `a/b/test_x.py`), but as
    `"<dotted module path>.<ClassName>"` for a method inside a
    `class Test...:` block — a fixed "drop the .py, replace dots with
    slashes" reversal cannot tell those apart, and silently produces a
    bogus path (treating the class name as a subdirectory) for every
    class-based test, which is the majority style in real test suites.

    Resolved by checking the filesystem: try the full dotted path as a file
    first, then progressively drop trailing segments (treating each as a
    potential class name) until a real `.py` file under `project` is found.
    class_qualname is "" for a module-level test, or the dotted remainder
    (e.g. "TestFoo" or "Outer.Inner" for nested classes) for a method.
    Falls back to treating the whole classname as the module path (the
    pre-fix behavior) if no candidate exists on disk — e.g. the file was
    deleted between the test run and this parse.
    """
    parts = classname.split(".")
    for split_at in range(len(parts), 0, -1):
        candidate = "/".join(parts[:split_at]) + ".py"
        if (project / candidate).is_file():
            return candidate, ".".join(parts[split_at:])
    return classname.replace(".", "/") + ".py", ""


def _parse_junit_outcomes(junit_path: Path, project: Path,
                          *, collection_errors: bool = False) -> dict[str, str]:
    """Per-test outcome map from a `--junitxml` report:
    `"file::name"` (module-level) or `"file::ClassName.name"` (class
    method) -> `"passed"` / `"skipped"` / `"failed"` / `"error"`.

    `project` is the true project root (where run_suite's pytest subprocess
    actually ran, i.e. its `cwd`) — needed to resolve the module-vs-class
    boundary in `classname` against the real filesystem; see
    `_resolve_classname`. A `<testcase>` with no `<skipped>`/`<failure>`/
    `<error>` child is a pass (pytest's own convention: absence of a status
    child means the test ran clean).

    Returns {} on any parse failure (missing file, malformed XML) — callers
    must treat that the same as "no outcome data available", never as
    "zero tests ran".
    """
    import xml.etree.ElementTree as ET

    outcomes: dict[str, str] = {}
    if not junit_path.is_file():
        return outcomes
    try:
        root = ET.parse(junit_path).getroot()
    except ET.ParseError:
        return outcomes
    for testcase in root.iter("testcase"):
        classname = testcase.get("classname") or ""
        name = testcase.get("name")
        if (collection_errors and not classname and name
                and testcase.find("error") is not None):
            # A file that could not be collected: pytest names it by its dotted
            # module path and nothing else. Keyed as the bare file, the same
            # shape `failing_nodeids` gives it, so `select_fr_outcomes` hands it
            # to the FR that owns the file — kept RED, not unmeasured.
            rel = name.replace(".", "/") + ".py"
            if (project / rel).is_file():
                outcomes[rel] = "error"
            continue
        if not classname or not name:
            continue
        rel, class_qualname = _resolve_classname(project, classname)
        qualified_name = f"{class_qualname}.{name}" if class_qualname else name
        if testcase.find("skipped") is not None:
            status = "skipped"
        elif testcase.find("failure") is not None:
            status = "failed"
        elif testcase.find("error") is not None:
            status = "error"
        else:
            status = "passed"
        outcomes[f"{rel}::{qualified_name}"] = status
    return outcomes


def _junit_red_count(junit_path: Path) -> int | None:
    """failures + errors over every `<testsuite>`; None without a readable report."""
    import xml.etree.ElementTree as ET
    try:
        suites = list(ET.parse(junit_path).getroot().iter("testsuite"))
        return sum(int(s.get(k) or 0) for s in suites for k in ("failures", "errors")) if suites else None
    except (OSError, ET.ParseError, ValueError):
        return None


def _junit_red_messages(junit_path: Path) -> tuple[str, ...]:
    """`classname::name — message` per failure/error; () without a readable report."""
    import xml.etree.ElementTree as ET
    try:
        root = ET.parse(junit_path).getroot()
    except (OSError, ET.ParseError):
        return ()
    lines = []
    for case in root.iter("testcase"):
        for red in (*case.findall("failure"), *case.findall("error")):
            message = " ".join((red.get("message") or "").split())
            lines.append(f"{case.get('classname')}::{case.get('name')} — {message[:500]}")
    return tuple(lines)


def _parse_skipped(output: str) -> int:
    """Skip count from pytest's own summary line (e.g. `496 passed, 5 skipped`).

    No `skipped` segment in the summary legitimately means zero — pytest
    only prints the segment when the count is non-zero — so an absent match
    is `0`, not `None` (this function is only called when a real pytest run
    happened; `SuiteResult.skipped` stays `None` for the ran=False paths).
    """
    import re
    m = re.search(r"(\d+) skipped", output)
    return int(m.group(1)) if m else 0


def _read_coverage(json_path: Path) -> float | None:
    """totals.percent_covered from coverage's JSON report, or None."""
    if not json_path.is_file():
        return None
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        return float(data["totals"]["percent_covered"])
    except (OSError, ValueError, KeyError, TypeError):
        # A malformed or absent report is "not measured", never "0%" — a
        # fabricated zero would block on a reporting failure and send the
        # agent looking for missing tests that exist.
        return None


def run_suite(project: "str | Path", *, force: bool = False,
              tolerate_collection_errors: bool = False) -> SuiteResult:
    """Measure the project's test suite. Executes at most once per process.

    Repeat callers get the first measurement back, unless the source, tests, or
    test configuration changed since it was taken — then the suite runs again.
    Pass force=True to bypass the memo entirely.

    `tolerate_collection_errors` is for per-FR questions only — see
    `run_suite_for_fr`. Every whole-suite consumer keeps the default, where a
    test file that cannot be collected interrupts the run and the suite is red.
    """
    root = Path(project).resolve()
    key = str(root) + ("|tolerant" if tolerate_collection_errors else "")
    test_target, cov_target = resolve_targets(root)

    from core.utils.lang_patterns import project_language

    language = project_language(root)
    if language != "python":
        # Round 25: js/ts is deliberately out of scope (R25-DEFER-1). Returning
        # "not measured" keeps this module honest instead of running pytest
        # against a TypeScript tree, and leaves every js/ts caller on the path
        # it already had.
        return SuiteResult(
            passed=False, coverage=None, test_target=test_target,
            cov_target=cov_target, returncode=0, output="", ran=False,
            reason=f"language is {language}, not python — suite not measured here",
        )

    if not (root / cov_target).is_dir():
        return SuiteResult(
            passed=False, coverage=None, test_target=test_target,
            cov_target=cov_target, returncode=0, output="", ran=False,
            reason=f"coverage target {cov_target} is not a directory",
        )
    if not (root / test_target).is_dir():
        return SuiteResult(
            passed=False, coverage=None, test_target=test_target,
            cov_target=cov_target, returncode=0, output="", ran=False,
            reason=f"test target {test_target} is not a directory",
        )

    fingerprint = _fingerprint(root, test_target, cov_target)
    if not force:
        cached = _CACHE.get(key)
        if cached is not None and cached[0] == fingerprint:
            return cached[1]

    result = _measure(root, test_target, cov_target,
                      tolerate_collection_errors=tolerate_collection_errors)
    _CACHE[key] = (fingerprint, result)
    return result


# Round 118 站2 — one FR's canonical RED (an import of a module not written
# yet) used to interrupt the whole pytest session, so every OTHER FR asked in
# that state got no measurement at all: Gate 1's S4 scored None (`infra_fail`),
# `fr_suite_verdict` read RED, and COVERAGE-FIX chased a number nobody had
# taken. Per-FR questions now tolerate collection errors; whole-suite ones do
# not, because for them an uncollectable test file is exactly a red suite.
COLLECTION_TOLERANT_FLAG = "--continue-on-collection-errors"


def per_fr_pytest_args(gate_num: int, tool: str) -> "tuple[str, ...]":
    """Extra argv for S4's run of *tool* at *gate_num*.

    Only a per-FR gate tolerates collection errors, and only for the pytest
    coverage tool Gate 1 runs. A whole-suite gate's S4-B reads failures from
    the agent's evidence, which counts `N failed` and not `N error`, so
    tolerating there would hand it a score for a suite that cannot import.
    """
    from core.quality_gate.gate_thresholds import is_per_fr_gate

    if tool == "pytest-cov" and is_per_fr_gate(gate_num):
        return (COLLECTION_TOLERANT_FLAG,)
    return ()


def _interrupted_by_collection(result: SuiteResult) -> bool:
    nodeids = failing_nodeids(result.output) or []
    return (result.ran and result.returncode == 2 and not result.test_outcomes
            and any("::" not in n for n in nodeids))


def run_suite_for_fr(project: "str | Path") -> SuiteResult:
    """`run_suite` for a question about one FR.

    The strict run is taken first and is the answer whenever it measured
    something. Only when a collection error interrupted it is the suite run
    again with collection errors tolerated — and that run is used only if
    every uncollectable file was attributed to its owner, so no FR's RED can
    turn into UNKNOWN. A tree without collection errors still runs once.
    """
    strict = run_suite(project)
    if not _interrupted_by_collection(strict):
        return strict
    tolerant = run_suite(project, tolerate_collection_errors=True)
    files = [n for n in (failing_nodeids(tolerant.output) or []) if "::" not in n]
    if not tolerant.ran or not files or not all(
            (tolerant.test_outcomes or {}).get(f) == "error" for f in files):
        return strict
    return tolerant


# Round 41 站1 — the three answers to "did this FR's tests pass".
GREEN = "green"
RED = "red"
UNKNOWN = "unknown"


def select_fr_outcomes(outcomes: "dict[str, str]", fr_id: str) -> dict[str, str]:
    """The subset of *outcomes* belonging to *fr_id*, keyed ``"file::name"``.

    A test belongs to an FR when it lives in that FR's test file
    (``test_fr04.py`` / ``test_fr4.py``) or when its own name carries the FR
    number (``test_fr04_...``) — the two conventions the framework already
    enforces elsewhere: `spec_coverage._git_test_patterns` builds the same file
    names, and the project instructions require `test_frNN_xxx` test names.

    Round 77 站1 lifted this out of `fr_test_outcomes` so that the ONE answer
    to "is this nodeid this FR's?" has one implementation. The other caller is
    harness_bridge's S4-B, which until this round asked the question with a
    sixth hand-rolled copy of the convention (``f"test_fr{int(n):02d}" in
    path``) and got three of the corpus shapes wrong: ``test_fr7.py`` read as
    another FR's, ``test_fr100.py`` read as FR-10's, and
    ``src/test_fr08_util.py`` read as FR-08's own test.

    The number goes through `canonical_form.fr_num_str`, so ``FR-7``,
    ``fr07`` and ``FR_07`` all select the same tests; a spelling that
    function cannot parse selects nothing, which callers must read as
    "could not scope", never as "this FR has no failing tests".
    """
    from core.canonical_form import fr_num_str

    num = fr_num_str(fr_id)
    try:
        raw = str(int(num))
    except ValueError:
        raw = num
    filenames = {f"test_fr{num}.py", f"test_fr{raw}.py"}
    prefixes = (f"test_fr{num}", f"test_fr{raw}")
    selected: dict[str, str] = {}
    for key, outcome in (outcomes or {}).items():
        path, _, name = key.partition("::")
        if Path(path).name in filenames or name.startswith(prefixes):
            selected[key] = outcome
    return selected


def fr_test_outcomes(result: SuiteResult, fr_id: str) -> dict[str, str]:
    """The subset of *result*'s per-test outcomes belonging to *fr_id*.

    Returns {} when the run produced no outcome data at all; callers must read
    that together with `result.ran` / `result.passed` rather than as "this FR
    has no failing tests" (see `fr_suite_verdict`).
    """
    return select_fr_outcomes(result.test_outcomes or {}, fr_id)


# pytest's short summary: `FAILED <nodeid> - <reason>` / `ERROR <nodeid>`.
# `-r` defaults to `fE`, so both appear under `-q --tb=no --no-header` — the
# flags harness/toolchains/registry.py's `pytest-cov` ToolSpec uses. The
# nodeid is never truncated: _pytest/terminal.py builds the line as
# `f"{word} {node}"` and only elides the reason to fit the terminal width.
_SHORT_SUMMARY_LINE = re.compile(r"^(?:FAILED|ERROR)\s+(\S+)", re.M)
# The counts pytest itself printed, read off the counts line only. Reading
# them from anywhere in the output would also count the digits inside a
# failure's own message ("AssertionError: 3 failed").
_COUNTS_ANY = re.compile(
    r"(\d+)\s+(?:failed|errors?|passed|skipped|xfailed|xpassed|deselected)\b")
_COUNTS_BAD = re.compile(r"(\d+)\s+(?:failed|errors?)\b")
_COUNTS_DURATION = re.compile(r"\bin\s+[\d.]+\s*s\b")


def _counts_line(output: str) -> "str | None":
    """pytest's own counts line (`1 failed, 5 passed in 0.05s`), or None.

    The last such line wins: a run that prints one per xdist worker ends with
    the total, and a caller pasting two runs into one string gets the second.
    """
    found = None
    for line in output.splitlines():
        if _COUNTS_ANY.search(line) and _COUNTS_DURATION.search(line):
            found = line
    return found


def failing_nodeids(output: str) -> "list[str] | None":
    """Every nodeid pytest's short summary reports as FAILED or ERROR.

    Returns ``None`` when that list cannot be reconciled against pytest's own
    counts line — a colourised run, `-v` (which prints outcomes inline and no
    short summary), `--no-summary`, `-rN`, a non-pytest runner, or an excerpt
    that was truncated mid-list. None means "I could not read all of this
    output", which is not the same fact as "nothing failed" and must never be
    read as one.

    Round 77 站1. The check this feeds used to parse the agent's pasted
    500-character excerpt, where every one of those shapes is normal — and it
    returned the parsed subset with no reconciliation, so one recognisable
    FAILED line waived the other nineteen the summary declared.

    An ERROR nodeid may be a bare file (a collection error has no ``::``);
    that is returned as-is, and the caller's file-level ownership test still
    reaches it. That case is why this returns nodeids rather than a
    ``{nodeid: outcome}`` map: an import that never collected has no test
    name to key on, and inventing one would make the two shapes look alike.
    """
    counts = _counts_line(output or "")
    if counts is None:
        return None
    declared = sum(int(m.group(1)) for m in _COUNTS_BAD.finditer(counts))
    nodeids = [m.group(1) for m in _SHORT_SUMMARY_LINE.finditer(output)]
    return nodeids if len(nodeids) == declared else None


def fr_suite_verdict(project: "str | Path", fr_id: str) -> str:
    """GREEN / RED / UNKNOWN for *fr_id*'s own tests, from one suite run.

    Round 41 站1. This is the question a TDD step is defined by — GREEN means
    the failing test now passes, RED means it still fails — and until this
    round nothing asked it: step completion was decided by grepping the commit
    log for the step's own commit message.

    Scoped to this FR's tests on purpose. The whole suite may be red because of
    the FR being worked on next, and it is Gate 1's job, not TDD-GREEN's, to
    refuse on that. An FR answers for itself.

    UNKNOWN is a real answer and must not be collapsed into RED (Round 32: a
    measurement that could not be taken is not a failing measurement). It means
    the suite was not measured at all, or it was measured and none of the tests
    it collected belong to this FR — the framework cannot see this FR's tests,
    which is not the same as seeing them fail.

    A suite that could not even collect (`ran` with a non-zero return code and
    no outcomes at all) IS reported RED: nothing passed, so nothing of this FR
    passed. That is the canonical shape of a TDD-RED state — an import of the
    not-yet-written module — and reading it as UNKNOWN would let a broken GREEN
    call itself finished.

    Round 118 站2: measured through `run_suite_for_fr`, so another FR's
    uncollectable RED file does not make this FR's verdict RED as well.
    """
    result = run_suite_for_fr(project)
    if not result.ran:
        return UNKNOWN
    selected = fr_test_outcomes(result, fr_id)
    if not selected:
        if not (result.test_outcomes or {}) and not result.passed:
            return RED
        return UNKNOWN
    return GREEN if all(o == "passed" for o in selected.values()) else RED
