"""Playbook §4 runtime-convention lint for the generated workflow files —
the 8 phase files (Round 11 station 5) plus run-all.js, which inlines all
eight of them (Round 23 站2). Guards against `scripts/workflowgen/` ever
regenerating a construct the Claude Code Workflow runtime rejects at
load time — see docs/WORKFLOW_PLAYBOOK.md §4 and
scripts/workflow_audit/js_lint.py's module docstring for why this is a
comment/string-aware scan rather than a substring search.

`bug-hunt-crg.js` and `standalone-mutmut.js` are out of scope for the
GENERATED-file conventions: they are not among the 8 phase files (Round 11
plan's 明確不做 list). `standalone-mutmut.js` has been workflowgen-generated
since Round 114 站1 — a standalone composite like `harness-repair.js`, whose
byte-for-byte match is guarded in test_workflowgen_shipped_parity. Round 111 站F6 split
that exemption in two — the four RUNTIME-LEGALITY checks now run over every
`.js` in `.claude/workflows/` (see SHIPPED_FILES), because who wrote a file
and whether the runtime will load it are different questions and only the
first one distinguishes those two.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from scripts.workflow_audit.js_lint import (
    comment_line_numbers,
    find_banned_constructs,
    strip_comments_and_strings,
)
from scripts.workflow_audit.js_parse import node_available, parse_problem
from scripts.workflowgen.artifact_limits import (
    MAX_BYTES,
    RUNALL_FILE,
    RUNALL_MAX_BYTES,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_DIR = REPO_ROOT / ".claude" / "workflows"

PHASE_FILES = [
    "phase1-requirements.js",
    "phase2-architecture.js",
    "phase3-implementation.js",
    "phase4-testing.js",
    "phase5-verification.js",
    "phase6-quality.js",
    "phase7-risk.js",
    "phase8-config.js",
]

# run-all.js inlines all eight bodies into one file (Round 23 站2). It is
# workflowgen-generated like the others, so every convention below applies to
# it too — and the 512 KB cap applies with far less headroom, which is why it
# additionally carries its own ratchet.
#
# Round 60 站1: both ceilings and the parse wrapper now live in
# scripts/workflowgen/artifact_limits.py and scripts/workflow_audit/js_parse.py,
# because `generate_workflows.py --write` has to apply them too. This file
# keeps guarding the SHIPPED files — a hand edit never passes the generator.
GENERATED_FILES = [*PHASE_FILES, RUNALL_FILE]

# Every .js the runtime can be asked to load, generated or not — Round 111
# 站F6. "Who wrote it" and "will the runtime take it" are different
# questions, and only the first one distinguishes `bug-hunt-crg.js`
# (and, until Round 114 站1, `standalone-mutmut.js`). Both are out of scope for the pipeline
# CONTRACTS below (every dispatch through the wrapper, every halt through
# the helper, the coverage layout) — those describe a generator's output and
# an independent tool has no such pipeline. What applies to them is the four
# runtime-legality checks, and only those four use this list.
#
# No live wound: measured 2026-09-09, both files pass all four today
# (banned constructs none, parse clean, `export const meta` first, 14 KB and
# 15 KB against a 512 KB cap). This is the denominator being made whole, and
# the round does not pretend otherwise.
SHIPPED_FILES = sorted(p.name for p in WORKFLOWS_DIR.glob("*.js"))


def _read(filename: str) -> str:
    return (WORKFLOWS_DIR / filename).read_text(encoding="utf-8")


@pytest.mark.parametrize("filename", SHIPPED_FILES)
def test_no_banned_runtime_constructs(filename):
    violations = find_banned_constructs(_read(filename))
    assert not violations, f"{filename}: playbook §4 banned construct(s) found: {violations}"


@pytest.mark.parametrize("filename", SHIPPED_FILES)
def test_under_512kb_hard_cap(filename):
    size = len(_read(filename).encode("utf-8"))
    assert size <= MAX_BYTES, f"{filename}: {size} bytes exceeds the {MAX_BYTES}-byte runtime parse limit"


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_every_schema_a_dispatch_names_is_defined(filename):
    """A `schema: X_SCHEMA` option whose `const X_SCHEMA` is missing is a
    ReferenceError at the dispatch, not at load — `node --check` and the
    banned-construct scan both pass it. run-all.js re-emits schemas from a
    hand-kept union (spec_runall._SCHEMA_UNION), and two P4 bug-hunt schemas
    were missing from it: the run halted `workflow-crash` only once it
    reached `hunt-pending`, hours in."""
    raw = _read(filename)
    used = set(re.findall(r"\bschema:\s*([A-Z][A-Z0-9_]*SCHEMA)\b", raw))
    defined = set(re.findall(r"^\s*const\s+([A-Z][A-Z0-9_]*SCHEMA)\b", raw, re.M))
    assert used - defined == set(), (
        f"{filename}: schema(s) used but never defined: {sorted(used - defined)}"
    )


@pytest.mark.parametrize("filename", SHIPPED_FILES)
def test_meta_is_first_statement(filename):
    stripped = strip_comments_and_strings(_read(filename)).lstrip()
    assert stripped.startswith("export const meta"), (
        f"{filename}: `export const meta` is not the first statement "
        f"(validator hard error) — found: {stripped[:40]!r}"
    )


@pytest.mark.skipif(
    not node_available(),
    reason="node not found on PATH — syntax gate needs Node.js (dev-only dependency)",
)
@pytest.mark.parametrize("filename", SHIPPED_FILES)
def test_node_check_syntax(filename):
    """Parse each SHIPPED file the way the RUNTIME parses it.

    Round 23 站2 — this test used to run `node --check <file>` directly and
    was a dead guard: a `.js` path with no package.json "type" is parsed as
    CommonJS, `export const meta` is a syntax error immediately, and
    `node --check` returns 0 anyway. Verified against a file containing a
    deliberate unescaped-apostrophe error — exit 0, no diagnostic. Every
    workflow file starts with `export const meta`, so the check could never
    fail for any of them.

    Round 60 站1 moved the wrapper into scripts/workflow_audit/js_parse.py so
    `generate_workflows.py --write` applies the same parse before it writes.
    What stays here is the shipped-file half: the generator cannot see an
    edit made directly to `.claude/workflows/`.
    """
    problem = parse_problem(_read(filename))
    assert problem is None, f"{filename}: {problem}"


def test_runall_stays_within_its_headroom_ratchet():
    """The 512 KB cap above is the cliff; this is the guard rail.

    run-all inlines eight bodies, so it absorbs eight files worth of
    growth. Hitting this means shortening prompts, not raising the number
    — see RUNALL_MAX_BYTES.
    """
    size = len(_read(RUNALL_FILE).encode("utf-8"))
    assert size <= RUNALL_MAX_BYTES, (
        f"{RUNALL_FILE}: {size} bytes over the {RUNALL_MAX_BYTES}-byte headroom "
        f"ratchet ({100 * size / MAX_BYTES:.0f}% of the runtime cap)"
    )


def _ratchet_line() -> str:
    source = (
        REPO_ROOT / "scripts" / "workflowgen" / "artifact_limits.py"
    ).read_text(encoding="utf-8")
    return next(
        ln for ln in source.splitlines() if ln.startswith("RUNALL_MAX_BYTES")
    )


def test_the_ratchet_notes_arithmetic_closes():
    """Round 65 站0 — every entry's `Previous:` must be the ceiling before it.

    The note is a chain, newest first: each entry states the delta it applied
    and the value it applied it to, so `Previous + delta` has to equal the
    ceiling the entry produced — the constant for the newest entry, and the
    next entry's `Previous` for every other. Six of the seven links held when
    this was written; the newest read `+35 … Previous: 348608` while the
    constant was still 348608, which is a ceiling that did not move written up
    as one that did.

    Round 64 added the sibling check below, on `Measured`. It passed: 348336
    was this tree's size. The entry lied in the one field the guard did not
    read — which is why this one reads the fields as a system rather than one
    at a time.
    """
    import re

    line = _ratchet_line()
    deltas = [int(m) for m in re.findall(r"(?<![\w.])([+-]\d+)\s*—", line)]
    previous = [int(m) for m in re.findall(r"Previous:\s*(\d+)", line)]
    assert deltas, "the RUNALL_MAX_BYTES note no longer states any delta"
    assert len(previous) >= len(deltas), (
        f"{len(deltas)} deltas but only {len(previous)} `Previous:` values — "
        f"every entry that moved the ceiling has to say what it moved it from"
    )
    produced = RUNALL_MAX_BYTES
    for index, (delta, prior) in enumerate(zip(deltas, previous)):
        assert prior + delta == produced, (
            f"entry {index} of the RUNALL_MAX_BYTES note says it applied "
            f"{delta:+d} to {prior}, which is {prior + delta}; the ceiling it "
            f"produced is {produced}. An entry that leaves the ceiling where it "
            f"was must record +0, not the size delta of the file underneath it"
        )
        produced = prior


def test_the_ratchet_note_reports_the_size_it_measured():
    """Round 64 站0 — the ceiling's own note must describe THIS tree.

    `RUNALL_MAX_BYTES`'s inline history opens with the current entry's
    measurement. Measured 2026-08-20: the newest entry claims 348693, a
    number run-all.js has never had — 348457 at the commit that wrote it
    (983b46e), 346724 today, because 6e7942e shrank the file by 1733 bytes
    and left the note alone. A ceiling standing 2276 bytes above a size
    nobody re-measured is not a ratchet; it is a memoir.

    The rule this pins is the cheapest one that stays honest: whatever the
    newest entry says it measured has to be what the shipped file weighs.
    Growing run-all then costs a re-measurement, which is the deliberate
    act the note itself asks for.
    """
    import re

    source = (
        REPO_ROOT / "scripts" / "workflowgen" / "artifact_limits.py"
    ).read_text(encoding="utf-8")
    line = next(
        ln for ln in source.splitlines() if ln.startswith("RUNALL_MAX_BYTES")
    )
    claimed = re.search(r"Measured (\d+)", line)
    assert claimed, "the RUNALL_MAX_BYTES note no longer states what it measured"
    size = len(_read(RUNALL_FILE).encode("utf-8"))
    assert int(claimed.group(1)) == size, (
        f"the RUNALL_MAX_BYTES note says it measured {claimed.group(1)} bytes; "
        f"{RUNALL_FILE} weighs {size}. Re-measure and update the entry — the "
        f"ceiling is only a ratchet while the number under it is this tree's"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_no_shipped_workflow_classifies_a_block_by_string_length(filename):
    """Round 64 站0 — `length < 10` misclassified a 9-char `SAB: PASS`.

    9fd9a12 pinned the absence of that token, but over `GENERATORS` — the
    eight phase generators. run-all.js and its driver are not in that dict:
    `spec_runall.py` writes the `session_limit_blocked` branch itself, from
    code no phase generator produces, so the same magic number could come
    back there with the guard still green. This scans the SHIPPED files,
    which is where the runtime reads them (Round 36).

    `length < 100` is the review-reason min-length check and out of scope.
    """
    import re

    hits = re.findall(r"\blength\s*<\s*10\b", _read(filename))
    assert not hits, (
        f"{filename}: {len(hits)} occurrence(s) of the magic number "
        f"`length < 10` — a short but non-empty reply would again be "
        f"misclassified as a session-limit block"
    )


class TestScannerHandlesRegexLiterals:
    """Round 23 站3 — a `/.../` literal may contain a quote character.

    `persistApproval` does `approvalPayload.replace(/'/g, "'\\''")`. Before
    the scanner knew about regex literals, that apostrophe opened a phantom
    string and everything after it was misclassified until the quote count
    happened to re-balance. In the eight per-phase files it re-balanced by
    luck; in run-all.js, where eight bodies follow one another, it did not,
    and Python source inside a bash command string (`os.path.getsize`)
    surfaced as a live `path.*` violation.

    This matters more than a false positive: comment_line_numbers DELETES
    what it classifies, so a desynced scanner could drop a prompt line
    containing `https://` as if it were a comment.
    """

    REAL_CASE = "const escaped = payload.replace(/'/g, \"'\\\\''\")\nconst after = 1\n"

    def test_quote_inside_a_regex_does_not_open_a_string(self):
        masked = strip_comments_and_strings(self.REAL_CASE)
        assert "const after = 1" in masked, (
            "code after a regex containing an apostrophe was swallowed as string"
        )

    def test_url_in_a_string_is_not_mistaken_for_a_comment(self):
        js = "const a = 1\nconst u = 'see https://example.com/x for details'\n"
        assert comment_line_numbers(js) == set()

    def test_division_is_still_division(self):
        js = "const half = total / 2\nconst rest = other / 3\n"
        assert "const half = total / 2" in strip_comments_and_strings(js)

    def test_pure_comment_lines_are_reported(self):
        js = "// leading note\nconst a = 1 // trailing\n/* block\n   more */\n"
        assert comment_line_numbers(js) == {1, 3, 4}

    def test_comment_text_inside_a_template_literal_is_not_a_comment(self):
        js = "const p = `line one\n// not a comment, this is prompt text\n`\n"
        assert comment_line_numbers(js) == set()


@pytest.mark.skipif(
    not node_available(),
    reason="node not found on PATH — syntax gate needs Node.js (dev-only dependency)",
)
def test_node_check_wrapper_actually_rejects_broken_syntax():
    """Negative control for the wrapper above — without it, this passes.

    The apostrophe is `f4be095`'s exact defect: it closes the single-quoted
    string early and everything after it is parsed as code.
    """
    broken = "export const meta = { d: 'it's broken' }\n"
    assert parse_problem(broken) is not None


# ---------------------------------------------------------------------------
# Round 26 站5 — every dispatch goes through the observability wrapper
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_every_dispatch_goes_through_the_wrapper(filename):
    """No raw `await agent(` outside the wrapper's own single call.

    The harness has two dispatch substrates and instrumented one: per-FR steps go
    through run-fr-step -> core/agent_spawner.spawn(), which logs cost/turns/
    outcome, while everything the workflow dispatches itself was invisible.
    taskq-plus: 42 spawn-log entries, all phase 3, so run-report's "42 dispatches,
    failure rate 9.52%" was a P3/P4 number presented as the run's.

    generate_workflows._inject_dispatch_wrapper rewrites the call sites (118 in
    run-all), which means a future spec module could still hand-write a raw one.
    This is the guard that makes that fail instead of silently leaving a hole.
    """
    text = _read(filename)
    if "await dispatch(" not in text:
        pytest.skip(f"{filename} dispatches no agents")
    # The wrapper itself must call agent() — that is the one legitimate site.
    assert text.count("res = await agent(") == 1, (
        f"{filename}: expected exactly one `res = await agent(` (the wrapper's own "
        f"call); found {text.count('res = await agent(')}"
    )
    assert text.count("await agent(") == 1, (
        f"{filename}: {text.count('await agent(') - 1} raw `await agent(` call(s) "
        f"bypass the dispatch() wrapper, so those dispatches never reach "
        f"sessions_spawn.log"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_the_wrapper_records_before_it_rethrows(filename):
    """A dead sub-agent cannot log itself; the wrapper observes the outcome.

    If the catch block ever stops pushing a record, failed dispatches vanish
    from the population again — which is the exact asymmetry that made the
    failure rate a P3-only number.

    Round 64 站0 restores this guard. 6e7942e deleted the mechanism it
    watches in a commit whose message says the wrapper's *comment* was
    trimmed, and 020695e rewrote this registry entry into the opposite
    claim. Measured on the corpus: the wrapper was still producing rows
    4.5 hours before it was removed, and the 11 EMPTY/ERROR rows it caught
    across six projects exist in no other record.
    """
    text = _read(filename)
    if "await dispatch(" not in text:
        pytest.skip(f"{filename} dispatches no agents")
    catch_start = text.index("} catch (err) {")
    catch_end = text.index("throw err", catch_start)
    assert "__dispatchLog.push(" in text[catch_start:catch_end], (
        f"{filename}: the wrapper rethrows without recording the failure"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_the_wrapper_is_declared_exactly_once(filename):
    """run-all inlines eight phase bodies; eight copies would be a SyntaxError.

    spec_runall consumes generate_raw() for exactly this reason — the composite is
    wrapped once, over the assembled file.
    """
    text = _read(filename)
    if "await dispatch(" not in text:
        pytest.skip(f"{filename} dispatches no agents")
    assert text.count("async function dispatch(") == 1
    assert text.count("const __dispatchLog = []") == 1


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_every_fanout_holds_back_the_bookkeeping(filename):
    """Every parallel()/pipeline() runs inside `__fanout(`.

    The runtime caches agent() on (prompt, opts). Inside a fan-out, the records
    buffered since the previous dispatch depend on which agent finished first, so
    a preamble flushed there made the prompt — and its cache key — timing-dependent
    (measured: a taskq-retry resume re-ran 106 of 185 cached calls). `__fanout`
    keeps the flush out of concurrent dispatches.
    """
    text = _read(filename)
    calls = re.findall(r"(.{0,24})\b(parallel|pipeline)\(", text)
    bare = [pre + fn for pre, fn in calls if "__fanout(() => " not in pre]
    assert not bare, f"{filename}: fan-out outside __fanout: {bare}"


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_the_preamble_does_not_suppress_the_agent(filename):
    """The bookkeeping preamble rides on a prompt whose reply matters.

    Round 64 站1: its old wording — "ignore its output, and do NOT mention it
    in your reply" — is the same suppress-verification clause 6e7942e removed
    from recordBlock's prompt, on a preamble prepended to nearly every
    dispatch in the run rather than to one.
    """
    text = _read(filename)
    if "__dispatchFlushPreamble" not in text:
        pytest.skip(f"{filename} dispatches no agents")
    start = text.index("function __dispatchFlushPreamble()")
    end = text.index("\n}\n", start)
    body = text[start:end]
    for clause in ("do NOT mention it", "ignore its output", "forget this block"):
        assert clause not in body, (
            f"{filename}: the bookkeeping preamble tells the agent to {clause!r}"
        )


@pytest.mark.parametrize("filename", [RUNALL_FILE])
def test_record_block_is_an_accountable_dispatch(filename):
    """recordBlock's dispatch is schema'd and its result is used, like every
    other verified dispatch in this file — not fired and discarded.

    recordBlock only exists in run-all.js (spec_runall composes it; the eight
    phase files and harness-repair.js do not call it).
    """
    text = _read(filename)
    start = text.index("async function recordBlock(")
    end = text.index("\n}\n", start)
    body = text[start:end]
    assert "schema: RECORD_BLOCK_SCHEMA" in body, (
        f"{filename}: recordBlock's dispatch no longer carries a schema"
    )
    assert "const result = await dispatch(" in body, (
        f"{filename}: recordBlock no longer captures its dispatch's result"
    )
    assert "Do nothing else" not in body, (
        f"{filename}: recordBlock's prompt reintroduced a suppress-verification clause"
    )
    assert "rather than retrying" not in body, (
        f"{filename}: recordBlock's prompt reintroduced a suppress-retry clause"
    )


# ---------------------------------------------------------------------------
# Round 50 站0 — every halt goes through the halt helper
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_every_terminal_halt_goes_through_the_halt_helper(filename):
    """No bare `return { error: ... }`.

    Round 48 站2 gave run-all six recordBlock call sites, all on the phase
    loop's boundary. Measured 2026-08-13 across the shipped workflows: the
    eight phase files return `{ error: ... }` from 55 distinct top-level sites
    and 38 nested ones. Every one of the 55 reaches the loop and is recorded —
    under the single step name `phase-error`.

    So the event is not lost; its coordinate is. A full P1–P8 run produced one
    workflow_blocks.jsonl row, and that row says the phase and nothing about
    which of Phase 6's eight halts fired. Reading the message and matching it
    back to a source line is the manual step the ledger exists to remove.

    Two smaller consequences of the same shape: a phase workflow launched on
    its own (not through run-all) records nothing at all, and the ~30 halts
    that the CLI raised and a workflow retried past never reach this ledger
    either — they are in degradations.jsonl under a different vocabulary.

    The helper is the one place that knows both the shape to return and the
    coordinate to record, so the two cannot come apart.
    """
    code = strip_comments_and_strings(_read(filename))
    bare = code.count("return { error:")
    assert bare == 0, (
        f"{filename}: {bare} bare `return {{ error: ... }}` site(s). Each is a "
        f"halt whose step name is lost by the time it is recorded — call the "
        f"halt() helper instead so the coordinate travels with the event"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_the_halt_helper_is_declared_exactly_once(filename):
    """Same rule the dispatch wrapper follows: one declaration per file."""
    text = _read(filename)
    if "halt(" not in strip_comments_and_strings(text):
        pytest.skip(f"{filename} has no halt sites")
    assert strip_comments_and_strings(text).count("function halt(") == 1, (
        f"{filename}: halt() must be declared exactly once"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_no_shipped_workflow_hardcodes_the_project_layout_into_a_coverage_run(filename):
    """Round 65 站0 — the coverage command must not out-guess resolve_targets.

    `03-development/tests` and `03-development/src` are the FIRST choice of
    `ProjectLayout.active_test_dir` / `active_src_dir`, not the only one: both
    fall back to root `tests/` and `src/`, documented and exercised. Gate 3
    re-measures coverage through `resolve_targets`, which honours the fallback
    and an explicit `.coveragerc` `[run] source` on top of it.

    So on a root-layout project `b12ff21`'s command exits 4 with no tests
    collected, `coverage_raw.txt` is written empty, and the same prompt tells
    the agent that a mismatch against the framework's own measurement is
    reported CRITICAL — a difference the framework manufactured, charged to
    the project. Round 32 站3 removed the fifth hand-rolled copy of this exact
    probe from `harness/tool_runners.py`; this is the same copy one layer up,
    in a prompt.

    The resolved targets travel in `.sessi-work/phaseN_ctx.json`, which
    `load-context` writes from `resolve_targets` and which these workflows
    already read for other fields.
    """
    for lineno, line in enumerate(_read(filename).splitlines(), 1):
        if "-m pytest" not in line or "--cov=" not in line:
            continue
        assert "03-development/" not in line, (
            f"{filename}:{lineno} builds a coverage run against a hardcoded "
            f"03-development/ path. The project's test and source directories "
            f"are resolve_targets' answer, not the prompt's"
        )


# Round 66 站0. `nohup … &` launches a harness run the agent then supervises by
# hand. Every one of those prompts ends its poll loop by telling the agent to
# walk away from a run that is still going.
_ABANDONMENT = re.compile(r"do\s+n[o']?t\s+kill", re.IGNORECASE)

# A launch is the shape that hands a PID to the agent to supervise. A bare
# `nohup` inside prose (phase 3 tells the agent it was NOT given a PID for the
# TDD steps, "unlike GATE1's step 6 below … `nohup … & echo $!`") is a mention,
# not a launch.
_LAUNCH = re.compile(r"nohup .*echo \$!")

# `kill -0 <PID>` is the poll: it asks whether the run is alive and signals
# nothing. Any other kill — `kill <PID>`, `pkill -TERM -P <PID>` — is a reap.
# Counted per occurrence, not per line, because a poll instruction and the
# cap's reap sit in the same sentence.
_REAP = re.compile(r"\bp?kill (?!-0\b)")


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_no_shipped_workflow_tells_the_agent_to_leave_a_run_behind(filename):
    """Round 66 站0 — abandoning a run is not the same as ending it.

    Measured on taskq-cc's live Phase 4, 2026-08-21 04:10-04:20: 99 processes
    with PPID 1, every one of their pgid leaders already dead; 25 concurrent
    `pytest … --cov`; 306 multiprocessing workers; load average 28-42. The
    orphaned command is verbatim the coverage command these prompts issue.

    One of the two phrasings says the quiet part: "do NOT kill the PID — it is
    still legitimately running; resume by re-running this same step". Leave it
    running AND start a replacement. The abandoned run keeps the CPU and the
    project's sqlite file, so the replacement is slower, so it hits the cap
    too. That is not a load spike, it is positive feedback.

    Whether an abandoned run can be reaped at all is the harness's half
    (`core.utils.subprocess_group.run_isolated` plus a SIGTERM handler); this
    is the prompt's half, and neither substitutes for the other.
    """
    for lineno, line in enumerate(_read(filename).splitlines(), 1):
        match = _ABANDONMENT.search(line)
        assert match is None, (
            f"{filename}:{lineno} instructs the agent to leave a background "
            f"harness run going: {match.group(0)!r}. A poll cap that does not "
            f"reap converts a slow run into an unowned one"
        )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_every_backgrounded_launch_has_a_reap(filename):
    """Counting, not phrasing: a prompt that can start it must be able to end it.

    The banned-phrase test above catches today's two wordings. This one holds
    the shape regardless of wording — if a prompt gains a `nohup` launch it has
    to gain the instruction that ends it, in the same edit.
    """
    text = _read(filename)
    launches = _LAUNCH.findall(text)
    reaps = _REAP.findall(text)
    assert len(reaps) >= len(launches), (
        f"{filename} hands the agent {len(launches)} background PID(s) but "
        f"carries only {len(reaps)} reap instruction(s). `kill -0` asks "
        f"whether it is alive; it does not end it"
    )


@pytest.mark.parametrize("filename", GENERATED_FILES)
def test_the_delta_fastpath_does_not_fan_out_over_the_frs(filename):
    """The probe's own comment says sequential; its instruction does not.

    `js_blocks.py` tells the agent to "Run it BACKGROUNDED for every FR, not
    just slow ones", and eight lines further down explains a backoff interval
    with "this probe walks the FRs one at a time". Ten `run-fr-step` processes
    were observed running concurrently against one project tree, each with its
    own agent, each running the full suite with xdist against the same sqlite
    file.

    Backgrounding exists to survive the Bash tool's own timeout, not to
    parallelise. Making the instruction say what the comment already claims is
    a wording fix, not a design change.
    """
    text = _read(filename)
    assert "BACKGROUNDED for every FR" not in text, (
        f"{filename} reads as an instruction to launch one background "
        f"run-fr-step per FR at once. These runs share one project tree, one "
        f"test database and one source_tree_lock — the probe walks the FRs one "
        f"at a time, and the prompt has to say so"
    )


# Round 79 站4 — a dispatch's phase label must be a box the file declares.
#
# `opts.phase` groups a dispatch into a progress box, and the same string is
# written to .methodology/sessions_spawn.log as `phase_label`. The vocabulary
# is each file's own `meta.phases[].title`, and nothing checked that a
# dispatch used one of them: core/spawn_log_schema.validate_row checks which
# KEYS a row carries, not which VALUES.
#
# Measured on 4c24cf37: its env-fp-init dispatch declared `phase: 'Phase
# Cursor'` in all ten generated files, and only run-all.js has that box —
# phase1-8 and harness-repair carry no such title. Nine files therefore
# stamped a phase_label outside their own vocabulary into the log, with no
# box in the progress view to group it under and nothing to say so.
#
# `harness-repair.js` is generated but is not in GENERATED_FILES (it is not
# one of the eight phase files and carries no size ratchet); it is added here
# because it was one of the nine.
_PHASE_TITLE = re.compile(r"^\s*\{\s*title:\s*'([^']*)'\s*\}", re.M)
# Only a phase label that IS the whole expression. run-all builds most of its
# labels by concatenation (`phase: 'P1 · ' + cfg.phaseName`), where the literal
# is a prefix and the box is decided at runtime; the negative lookahead drops
# those rather than reporting eight prefixes as unknown boxes. Found by writing
# the check without it and reading what it accused — same lesson as
# tests/test_no_hardcoded_paths.py, one level down.
_DISPATCH_PHASE = re.compile(r"\bphase:\s*'([^']*)'(?!\s*\+)")

# Two labels predate this guard, in phase1 / phase2 and their inlined copies in
# run-all: the B-review and approval-persist dispatches inside the shared
# sub-task loop. Measured at 0978364c, before Round 79 touched anything, so
# they are not this round's to fix — and picking a box for them is a change to
# the progress view, not a lint. DOWN ONLY: a third name here needs the reason
# in the same commit.
#
# run-all inlines each phase body and prefixes every label with `P<n> · `
# (its own meta.phases reads 'P1 · Preflight', …), so the same two arrive here
# as 'P1 · B Review' and friends. The prefix is stripped before the lookup
# rather than listed four more times.
_UNDECLARED_GRANDFATHERED = frozenset({"B Review", "Persist Approval"})
_RUNALL_PREFIX = re.compile(r"^P\d+ · ")


@pytest.mark.parametrize("filename", [*GENERATED_FILES, "harness-repair.js"])
def test_every_dispatch_phase_is_a_box_the_file_declares(filename):
    source = _read(filename)
    declared = set(_PHASE_TITLE.findall(source))
    assert declared, f"{filename}: no meta.phases titles found — the regex broke"

    commented = comment_line_numbers(source)
    lines = source.splitlines()
    used = {
        m.group(1)
        for n, line in enumerate(lines, start=1)
        if n not in commented
        for m in _DISPATCH_PHASE.finditer(line)
    }
    unknown = sorted(
        label for label in used - declared
        if _RUNALL_PREFIX.sub("", label) not in _UNDECLARED_GRANDFATHERED
    )
    assert not unknown, (
        f"{filename}: dispatch(es) declare a phase label this file never puts "
        f"in meta.phases: {unknown}. The label groups the progress box AND is "
        f"written to sessions_spawn.log as phase_label, so a value outside the "
        f"file's own vocabulary has no box and no meaning. Declared here: "
        f"{sorted(declared)}"
    )
