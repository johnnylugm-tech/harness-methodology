"""D4 spec-coverage: TEST_SPEC.md → test-function traceability (unified v2.6).

Moved verbatim from harness_cli.py (方案六 final step) so that
core.quality_gate.spec_tracking_checker no longer imports the CLI layer —
core must never depend on cli/harness_cli. harness_cli re-exports these
names for its own callers and for existing monkeypatch targets.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from core.utils.project_layout import ProjectLayout
from core.quality_gate.parsers import SRS_SUBSECTION_PREFIX
from core.quality_gate.ac_case_binding import cited_acs, subassertion_columns

def _get_test_directories(project: Path) -> list[Path]:
    """Return all valid test directories (resolving symlinks and canonical layout)."""
    dirs = []
    
    # 1. Project root tests/
    tests_root = project / "tests"
    if tests_root.is_dir() and not tests_root.is_symlink():
        dirs.append(tests_root)
        
    if tests_root.is_symlink():
        try:
            real_tests = tests_root.resolve()
            if real_tests.is_dir() and real_tests not in dirs:
                dirs.append(real_tests)
        except ValueError:
            pass
            
    # 2. Canonical harness layout
    canonical_tests = ProjectLayout(project).phase3_development_dir / "tests"
    if canonical_tests.is_dir():
        # Avoid duplicate if symlink already resolved to canonical
        if canonical_tests.resolve() not in [d.resolve() for d in dirs]:
            dirs.append(canonical_tests)
            
    return dirs


def _scan_test_functions(test_dir: Path, language: str = "python") -> set[str]:
    """Scan test files for harness-convention test names.

    python: `def test_*` function definitions.
    js/ts:  it('test_*') / test("test_*") TITLES — the harness naming
            convention (templates/TEST_SPEC.md) that keeps D4 spec-coverage
            and P1 Naming Authority matching language-independent.
    """
    from core.utils.lang_patterns import JS_TEST_TITLE_PATTERN, iter_test_files

    fns: set[str] = set()
    if not test_dir.is_dir():
        return fns
    if language == "python":
        files = sorted(test_dir.rglob("*.py"))
    else:
        files = list(iter_test_files(test_dir, language))
    for f in files:
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if language == "python":
            for line in text.splitlines():
                m2 = re.match(r"^\s*(?:async\s+)?def\s+(test_\w+)\s*\(", line)
                if m2:
                    fns.add(m2.group(1))
        else:
            fns.update(JS_TEST_TITLE_PATTERN.findall(text))
    return fns


#: What a declared test function's own outcome must be for the declaration it
#: satisfies to count as delivered. Round 87 站1.
_DELIVERING_OUTCOME = "passed"


#: The `delivery_outcome` values in which no test of that name ran: a test to
#: write (Round 118 站6). Every other undelivered value ran and did not pass.
UNWRITTEN_OUTCOMES = frozenset({"absent", "not_collected"})


def delivery_outcome(
    test_fn: str, actual_fns: set, test_outcomes: "dict[str, str] | None"
) -> str:
    """Why this declared test does or does not count as delivered.

    Round 87 站1. `spec_coverage` decided delivery by "a `def` with this name
    exists" and nothing else — not what it asserts, not whether it ran. The
    rule applied here is not new: `core.traceability.scanner` has stated and
    implemented it since Round 73, in its own words, "only a mention inside a
    function whose own outcome is `passed` does [count] (matching NFR-09's own
    rule: VERIFIED requires the test to have 'actually ran and passed', not
    merely exist)". `test_suite_run.run_suite` has produced the per-test map it
    needs on every run since. The two halves were computed every time and
    nothing joined them, which is how taskq-redo closed a 55.4% spec-coverage
    to 100% with 29 correctly-named stubs and took `traceability` 100.0 —
    against taskq-cc-new's 60-ish for leaving the same criteria honestly
    undelivered.

    Returns one of:
      ``"delivered"``   — counts toward coverage
      ``"absent"``      — no test function of that name exists
      ``"skipped"`` / ``"failed"`` / ``"error"`` — it exists and the run said so
      ``"not_collected"`` — it exists but this run's report never named it

    `test_outcomes is None` means no measurement was taken (a non-Python
    project, or a caller with no live run). That preserves presence-only
    delivery, the same None-contract `scan_test_fr_coverage` documents — a
    caller without run data must not be told its declarations are undelivered.

    A name defined in two files counts as delivered when ANY occurrence passed.
    That matches the per-mention semantics of the scanner this borrows from,
    and the alternative (every occurrence) would charge a project for a
    duplicated helper name it never declared twice. The same is true across a
    parametrized test's cases: one passing case is evidence the declaration
    was exercised, and a case that skipped is reported by the row it belongs
    to rather than by voiding the whole declaration.
    """
    if test_fn not in actual_fns:
        return "absent"
    if test_outcomes is None:
        return "delivered"
    seen: list[str] = []
    for nodeid, status in test_outcomes.items():
        if _outcome_key_names(nodeid) != test_fn:
            continue
        if status == _DELIVERING_OUTCOME:
            return "delivered"
        seen.append(status)
    if not seen:
        return "not_collected"
    return seen[0]


def _outcome_key_names(nodeid: str) -> str:
    """The bare test-function name a `test_outcomes` key refers to.

    `_parse_junit_outcomes` builds `"<rel>::<name>"` or
    `"<rel>::<ClassName>.<name>"` from pytest's JUnit XML, and pytest writes a
    parametrized case's `name` attribute WITH its bracket suffix — verified
    against a real report: `name="test_param_case[1]"`. So `test_outcomes`
    never holds the bare name of a parametrized test, and a bare comparison
    reported every one of them as `not_collected`: a passing test accused of
    never having run. `core.traceability.scanner._name_passed` documents the
    same trap in its own docstring and handles it with a `key + "["` prefix;
    Round 87 站1 borrowed that module's rule and not its id matching.

    The bracket is stripped BEFORE the class prefix. A parameter value can
    contain a dot (`test_foo[1.5]`), and `rpartition(".")` on the unstripped
    id returns `5]`.

    Equality, not prefix: `test_foo` and `test_foobar` are different
    declarations, and a prefix rule would deliver the first out of the
    second's evidence.
    """
    return nodeid.partition("::")[2].partition("[")[0].rpartition(".")[2]


def _flatten_test_names(inventory: dict | None) -> set[str]:
    """Flatten TEST_INVENTORY.yaml fr_tests + cross_cutting into a set of function names."""
    names: set[str] = set()
    if not inventory:
        return names
    for fr_key in ("fr_tests", "cross_cutting"):
        section = inventory.get(fr_key, {})
        if isinstance(section, list):
            names.update(section)
        elif isinstance(section, dict):
            for layers in section.values():
                if isinstance(layers, list):
                    names.update(layers)
                elif isinstance(layers, dict):
                    for items in layers.values():
                        if isinstance(items, list):
                            names.update(items)
    return names


def _header_columns(header: str) -> dict:
    """Which column holds `Test Function`, `Type` and `Derivation`.

    Round 73 站1. The header row was already being read — searching it for
    "Test Function" is what decides a table has started — and then the name
    was taken from `cols[1]` no matter which column that header named.

    `templates/TEST_SPEC.md` writes `| # | Test Function | Type | Derivation |`,
    so the assumption held for the shape this framework ships. It does not hold
    for the shape this framework's own rules produce: `cli/checks/specs.py`'s
    NFR Layering Hard Rule requires every unit/static NFR test to live in a
    "Deferred to Downstream Phases" section, and every project on this machine
    writes that table as `| # | NFR | Test Function | Layer | Title |`. `cols[1]`
    is then the NFR id, and the row was dropped in silence — 34 of taskq-new's
    115 declarations, 36 of taskq-super's, 8 of taskq-advance's.

    `Type` and `Derivation` move with it. Read from `cols[2]`/`cols[3]`, they
    were one column off on the five-column FR table the projects actually write
    (`| # | Test Function | Inputs | Type | Derivation |`) — `type` carried the
    inputs, and `_record_spec_undelivered` copies both into the ledger.

    Returns `{}` when no column names a test function: a sub-assertion table
    (`| rule_id | predicate | phase |`) names none, and a header-driven index
    that fired on any table would put predicates into the denominator.
    """
    cols = [c.strip() for c in header.split("|")[1:-1]]
    out: dict = {}
    for i, col in enumerate(cols):
        for key, pattern in (("fn", r"Test Function"),
                             ("type", r"^Type$"),
                             ("derivation", r"^Derivation$")):
            if key not in out and re.search(pattern, col, re.IGNORECASE):
                out[key] = i
    return out if "fn" in out else {}


def _cell_identifier(cell: str) -> str:
    """The identifier a table cell names, with markdown code-span backticks
    and any trailing bracketed annotation removed — in whichever order the
    author wrote them.

    Round 99 站1. This was one expression, `re.sub(r"\\[.*\\]$", "",
    cell.strip("`").strip())`, and its two steps were order-dependent in a
    way nothing declared. `str.strip` removes characters only at the ENDS of
    a string, so a cell written ``  `test_x` [AC-1.1]  `` — which ends in
    `]` — keeps its CLOSING backtick, and after `re.sub` takes the
    annotation off, what is left is ``test_x` `` with a trailing space. The
    caller's `" " not in name` then rejects it. The row declared a test and
    was counted as declaring none.

    That is not a rare spelling. The framework asks for those ids: Step 1d
    of derive_test_cases.md and `check_ac_test_spec_coverage` require every
    declared AC-id to appear in TEST_SPEC.md, and the table template
    (derive_test_cases.md:389) has five columns and no AC column, so beside
    the test name is where they land. Measured on taskq-done: 109 of 120
    declaration rows dropped, `declared=11`, and the P1 Naming Authority
    check reported 91 of 91 TEST_INVENTORY.yaml names "missing in
    TEST_SPEC.md" — every one of them present and correctly spelled — with
    the remedy "Agent A may have hallucinated names. Re-run
    derive_test_cases.md", which regenerates the same file.

    The fix is a fixed point rather than a longer expression: strip both
    forms until nothing more comes off, so no order is privileged. Each
    pass either shortens the string or changes nothing, so it terminates.
    Removing a trailing `[...]` is load-bearing on its own — `test_x[case1]`
    must read as `test_x` (Round 87 站9: parametrized declarations were
    being reported `not_collected`) — and is kept exactly as it was.

    A/B over the 13 corpus TEST_SPEC.md files: twelve produce a
    byte-identical name list, taskq-done goes 11 → 119 with nothing lost.
    """
    name = cell.strip()
    while True:
        nxt = re.sub(r"\[.*\]$", "", name).strip().strip("`").strip()
        if nxt == name:
            return name
        name = nxt


def _row_test_fn(cols: list, header_index: "int | None") -> str:
    """The test function named by one table row, or "".

    The header locates `Type` and `Derivation`, which have no decidable
    content, and it arbitrates ties here. It does NOT locate the name on its
    own, and the reason is measured: taskq-renew's deferred-NFR table writes
    the header `| # | NFR | Test Function | Layer | Title |` above rows shaped
    `| 9 | \\`test_nfr02_bandit…\\` | NFR-02 | static | … |` — the header and its
    own rows disagree about column order. A first draft of this station trusted
    the header alone and dropped all 36 of that project's declarations; the
    monotonicity guard beside this function is what caught it.

    So the name is found by what a cell IS, not where it sits: exactly one cell
    in a declaration row is an identifier beginning `test_`. Zero means the row
    declares no test (a separator, a totals line, a sub-assertion). More than
    one is genuine ambiguity — a Title column repeating the name — and there
    the header decides, because with two candidates the position is the only
    thing left that can.
    """
    candidates = []
    for i, cell in enumerate(cols):
        name = _cell_identifier(cell)
        if name.startswith("test_") and len(name) > 6 and " " not in name:
            candidates.append((i, name))
    if not candidates:
        return ""
    if len(candidates) == 1:
        return candidates[0][1]
    for i, name in candidates:
        if i == header_index:
            return name
    return candidates[0][1]


_SEPARATOR_ROW = re.compile(r"^\|[-:| ]+\|$")


def _is_header_row(lines: list, i: int) -> bool:
    """Is `lines[i]` a markdown table header?

    Round 74 站1. A header is the row a separator row follows — that is what
    markdown says a header is. Round 73 left a different question in place,
    "does this row contain the words Test Function", and a Deferred-NFR table
    whose Title column describes what each test asserts answers yes on its own
    declaration rows. taskq-new's TEST_SPEC.md line 746:

        | 26 | NFR-09 | `test_nfr09_ac3_each_test_has_at_least_one_assert`
          | unit | every test function ≥ 1 assert (AC-N9.3) |

    Read as a header, it restarted the table with `header_skipped` false, so
    it and the nine rows after it were dropped in silence — among them
    `test_nfr09_ac4_no_ignore_deselect_collect_ignore_testpaths_removal`, the
    project's own check for the collection-hook workaround an external audit
    reported as missing, and six more with no `def` in the delivered tree.
    Measured: 115 rows declared, 105 read, and 4b published 100.0%.

    The second condition says a row naming a test function is a declaration,
    never a header: a column name is not an identifier. Both conditions are
    structural. Neither reads prose.
    """
    row = lines[i].strip()
    if not (row.startswith("|") and row.endswith("|")) or _SEPARATOR_ROW.match(row):
        return False
    nxt = next((s for s in (ln.strip() for ln in lines[i + 1:]) if s), "")
    if not _SEPARATOR_ROW.match(nxt):
        return False
    cols = [c.strip() for c in row.split("|")[1:-1]]
    return not _row_test_fn(cols, None)


def _parse_test_spec(spec_path: Path, unread: "list | None" = None) -> list[dict]:
    """Parse TEST_SPEC.md and return all named test cases.

    Handles the markdown table format produced by the derive_test_cases.md skill:
      | # | Test Function | Type | Derivation |
      |---|---|---|---|
      | 1 | `test_frXX_...` | happy_path | Q1 |

    and the five-column NFR shape the NFR Layering Hard Rule produces:
      | # | NFR | Test Function | Layer | Title |

    Which row is a header is decided by `_is_header_row` — structurally, not
    by the words in it. Which column holds what is then decided by
    `_header_columns` from that header, per table; resolving it once for the
    file would read a four-column table following a five-column one out of
    the wrong column.

    A header naming no test-function column closes the current table rather
    than continuing it: a sub-assertion table (`| rule_id | predicate |`) or
    a totals table sits between two declaration tables in six of the nine
    projects here, and rows read under the previous table's columns would be
    parsed against the wrong header.

    Returns a list of dicts with keys: test_fn, type, derivation, fr_id.
    Backtick-wrapped function names (e.g. `test_foo`) are unwrapped automatically.

    When *unread* is supplied, every table-shaped line inside a declaration
    table that this function does NOT turn into a row is appended to it as
    ``{"line", "text"}`` — Round 74 站2, and the same out-parameter shape as
    `_check_tool_evidence`'s `digests`. Round 73's approved plan asked for
    this and it was not built; had it been, that round could not have shipped
    the ten-row loss station 1 fixes. Measured on the nine corpus projects
    with Round 73's header rule in place: 81 unread rows across six projects,
    25 of them taskq-new's, starting at the line that swallowed the rest of
    its table. With station 1's rule: three, in two projects, every one a row
    that genuinely declares no test (`(cross-cutting tooling)`, `(none
    declared for this round)`).

    Silence is what this replaces. It is not a verdict: a table may carry a
    caveat row, and Round 42's rule is that a project obeying the substance
    must not be blocked for the letter.
    """
    results: list[dict] = []
    if not spec_path.exists():
        return results

    text = spec_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    current_fr: str = ""
    in_table = False
    columns: dict = {}
    # Round 117: a case's ACs, including those a sub-assertion attaches by
    # `applies_to` — numbers belong to the most recent declaration table.
    cases: dict = {}
    sub_cols: dict = {}

    for idx, line in enumerate(lines):
        stripped = line.strip()

        # Detect FR section headers: ## FR-XX: ... or ### FR-XX: ...
        # Accept both H2 and H3 levels so docs and concrete specs can use either.
        # SRS_SUBSECTION_PREFIX tolerates TOC-numbered subsections like
        # `### 2.1 FR-01` (see spec_alignment.py for the same bug class).
        fr_match = re.match(r"^#{2,3}\s+" + SRS_SUBSECTION_PREFIX + r"(FR-\d+)[:\s]", stripped)
        if fr_match:
            current_fr = fr_match.group(1)
            in_table = False
            continue

        # Detect any H2/H3 section that is NOT an FR header — prevents last FR
        # bleeding into the next section. Tags items under a normalised slug so
        # they're traceable but won't be confused with real FR-IDs (which follow
        # the FR-\d+ pattern).
        if re.match(r"^#{2,3}\s+\S", stripped) and not re.match(r"^#{2,3}\s+" + SRS_SUBSECTION_PREFIX + r"(FR-\d+)[:\s]", stripped):
            h_text = re.sub(r"^#{2,3}\s+", "", stripped).strip()
            current_fr = re.sub(r"\W+", "_", h_text.lower()).rstrip("_")[:30]
            in_table = False
            continue

        # Horizontal rule — close current table without changing FR context
        if re.match(r"^---+$", stripped) or re.match(r"^\*\*\*+$", stripped):
            in_table = False
            continue

        # Detect table header row (| # | Test Function | ...)
        if _is_header_row(lines, idx):
            columns = _header_columns(stripped)
            in_table = bool(columns)
            cases = {} if in_table else cases
            sub_cols = {} if in_table else subassertion_columns(stripped)
            continue

        if sub_cols and stripped.startswith("|"):
            cols = [c.strip() for c in stripped.split("|")[1:-1]]
            if len(cols) > max(sub_cols.values()):
                for n in re.findall(r"\d+", cols[sub_cols["applies_to"]]):
                    if int(n) in cases:
                        cases[int(n)]["acs"] = sorted(
                            set(cases[int(n)]["acs"]) | cited_acs(cols[sub_cols["rule_id"]]))
            continue

        # Skip the separator row (|---|---|...)
        if in_table and _SEPARATOR_ROW.match(stripped):
            continue

        # Parse data rows. Every table-shaped line inside an open table
        # reaches here — the header and the separator have already been
        # consumed by their own branches, and `header_skipped` (which used to
        # gate this one) could only ever be false between a header and the
        # separator that `_is_header_row` requires to follow it. Round 74 站2
        # needs that to be true by construction: a row that falls through to
        # no branch at all is exactly what Round 73's rule produced, and a
        # fall-through cannot be reported by a branch that is not reached.
        if in_table and stripped.startswith("|") and stripped.endswith("|"):
            cols = [c.strip() for c in stripped.split("|")[1:-1]]

            def _col(key: str) -> str:
                i = columns.get(key)
                return cols[i] if i is not None and i < len(cols) else ""

            raw_fn = _row_test_fn(cols, columns.get("fn"))
            if raw_fn:
                results.append({
                    "test_fn": raw_fn,
                    "type": _col("type"),
                    "derivation": _col("derivation"),
                    "fr_id": current_fr,
                    "acs": sorted(cited_acs(stripped)),
                })
                if re.match(r"\d+$", cols[0] if cols else ""):
                    cases[int(cols[0])] = results[-1]
            elif unread is not None:
                unread.append({"line": idx + 1, "text": stripped})
            continue

        # A blank line or non-table line ends the table
        if in_table and not stripped.startswith("|"):
            if stripped:
                in_table = False

    return results


def spec_coverage_report(
    project: Path,
    *,
    fr_id: "str | None" = None,
    test_outcomes: "dict[str, str] | None" = None,
    _items: "list[dict] | None" = None,
) -> dict:
    """Which declared tests are delivered, which are not, and the ratio between them.

    Round 42 站2. `_run_spec_coverage_check` has always known exactly which
    declared tests are absent — it prints them — and has always returned only
    `(exit_code, pct)`. The list was a local; stdout was the only place it
    went.

    Measured on taskq-renew with this module's own checker: 81/89 = 91.011...%
    against Gate 4's threshold of 90.0, over by one point. That ratio is not
    merely close to the `traceability` score in its committed
    gate4_result.json — it is that number to the last digit
    (91.01123595505618). So the count reached the verdict, the artifact and
    the quality report, and the eight names behind it reached a terminal:
    three `nfr_pattern`, four `fault_injection`, one static scan, every one of
    them a p95 budget or a survives-SIGKILL case.

    Returns ``{declared, implemented, covered, missing, unread, pct}`` where
    `covered` and `missing` are the parsed TEST_SPEC rows, each keeping its
    `type`, `derivation` and `fr_id` — without those a name cannot say which
    requirement lost its evidence. Every `missing` row also carries `why` from
    `delivery_outcome`, so "nobody wrote it" and "it was written and skipped"
    stop being the same report.

    `test_outcomes` (from `test_suite_run.run_suite(...).test_outcomes`) is
    Round 87 站1 — see `delivery_outcome` for the rule and why it is not new.
    `None` preserves presence-only delivery.

    `unread` is Round 74 站2: the table rows the parser saw inside a
    declaration table and turned into nothing. It is empty when `_items` is
    supplied, because the caller parsed and this function must not parse a
    second time; `_run_spec_coverage_check` collects its own and reports it.

    `pct` is 100.0 for an empty declaration set. That is the same vacuous-pass
    answer `_run_spec_coverage_check` gives, and it is that function, not this
    one, that decides whether an empty set is legitimate (it blocks when FRs
    are defined). This function reports; it does not adjudicate.

    `_items` is for `_run_spec_coverage_check`, which has already parsed and
    filtered the rows and must not parse them a second time — two parses is
    two chances to disagree about the denominator.
    """
    from core.utils.lang_patterns import project_language

    items = _items
    unread: list[dict] = []
    if items is None:
        spec_path = ProjectLayout(project).test_spec_path
        items = _parse_test_spec(spec_path, unread) if spec_path.exists() else []
        if fr_id:
            items = [i for i in items if i["fr_id"] == fr_id]

    # Bug #130 fix (2026-06-27): the canonical harness layout puts tests at
    # `03-development/tests/`, not `<project>/tests/`. _scan_test_functions
    # reads only the directory it's pointed at, so without scanning both
    # paths D4 spec-coverage reports 0% on the canonical layout. Combine
    # both scans (dedup via set union) so projects with either layout
    # produce the correct coverage percentage.
    _lang = project_language(project)
    actual_fns: set = set()
    for test_dir in _get_test_directories(project):
        actual_fns |= _scan_test_functions(test_dir, _lang)

    covered: list[dict] = []
    missing: list[dict] = []
    for item in items:
        why = delivery_outcome(item["test_fn"], actual_fns, test_outcomes)
        if why == "delivered":
            covered.append(item)
        else:
            missing.append({**item, "why": why})
    return {
        "declared": len(items),
        "implemented": len(covered),
        "covered": covered,
        "missing": missing,
        "unread": unread,
        "pct": (len(covered) / len(items) * 100) if items else 100.0,
    }


_DECLARED_NAME = re.compile(r"(?<![A-Za-z0-9_])test_[A-Za-z0-9_]{3,}")


def unreadable_declarations(unread: list) -> list:
    """The `unread` rows that name a test, out of the rows that name none.

    Round 99 站2. `_report_unread_rows` below is deliberately report-only,
    and its reason holds for one half of the population: taskq-advance's
    `(cross-cutting tooling)` and taskq-cc's `(none declared for this
    round …)` are a project saying the truth in the only column it has, and
    blocking those charges it for obeying the substance (Round 42).

    The other half is not that. A row reading ``| 2 | `test_x` (see NFR-03)
    | … |`` declares a test in a shape the parser dropped, and it is exactly
    as invisible to the denominator as a row that declares nothing — the
    defect this round is repairing. The two are decidable apart by asking
    whether the row names a `test_`-prefixed identifier. Measured over the
    13 corpus TEST_SPEC.md files: taskq-advance 2 unread / 0 naming a test,
    taskq-cc 1 / 0, taskq-done 109 / 108, ten others 0 / 0.

    `test_` with at least three more characters, and not preceded by a word
    character, so that prose in a Title column ("this is tested downstream",
    "integration test coverage") is not read as a declaration.
    """
    return [row for row in unread if _DECLARED_NAME.search(row.get("text", ""))]


def _report_unread_rows(project: Path, spec_path: Path, unread: list,
                        *, verbose: bool = True) -> None:
    """Say which TEST_SPEC rows the denominator did not include.

    Round 74 站2, the shape `harness/crg_independent.py` already uses for the
    delivered files its graph could not parse (`_unparsed_files`, Rounds
    39/40): a population the framework could not read is named, not rounded
    down to nothing.

    Round 73's approved plan asked for exactly this and it was not built.
    Measured on the nine corpus projects with that round's header rule still
    in place: 81 rows across six projects, 25 of them taskq-new's, beginning
    at the row that had swallowed the rest of its table. The loss station 1
    fixes could not have survived a round in which this existed.

    Report-only. A declaration table may legitimately carry a row that names
    no test — taskq-advance writes `(cross-cutting tooling)` for two NFRs
    whose verifier is pip-licenses and mutmut, taskq-cc writes `(none
    declared for this round …)` — and blocking on those would charge a
    project for obeying the substance (Round 42). What the row buys is that
    the next reader can tell those apart from a parser that stopped reading.
    """
    if verbose:
        print(f"  [spec-coverage] {len(unread)} row(s) in a declaration table "
              f"named no test function and are NOT in the denominator:")
        for row in unread[:10]:
            print(f"    - {spec_path.name}:{row['line']}  {row['text'][:100]}")
        if len(unread) > 10:
            print(f"    ... and {len(unread) - 10} more")
    from core.degradation_ledger import record_degradation
    record_degradation(
        str(project), "spec-coverage:unread-row",
        f"{len(unread)} TEST_SPEC.md row(s) inside a declaration table named "
        f"no test function; first at line {unread[0]['line']}",
        why="those rows are not in the spec-coverage denominator, and before "
            "this they left no trace of having been skipped",
        owner="project",
    )


def _run_spec_coverage_check(
    project: Path,
    threshold: float = 80.0,
    *,
    fr_id: str | None = None,
    verbose: bool = True,
    gate1_passed_only: bool = False,
) -> tuple[int, float]:
    """Check TEST_SPEC.md items against actual test function implementations.

    This is the UNIFIED D4 check (v2.6). TEST_SPEC.md is the single source of
    truth for all test traceability. For each test case declared in TEST_SPEC.md
    (P2 deliverable), verify that a matching test function ran and passed.
    Replaces the prior two-check model (I-1 TEST_INVENTORY.yaml forward +
    I-5 TEST_SPEC.md backward).

    Round 87 站1 changed "exists" to "ran and passed" — see `delivery_outcome`.
    The outcomes are fetched here, once, by `_live_test_outcomes`.

    Args:
        project: Project root directory.
        threshold: Minimum percentage of spec items that must be implemented.
        fr_id: If set, check only items for that FR (e.g. "FR-03").
        verbose: Print detailed results.
        gate1_passed_only: While some FR has no Gate 1 PASS, score only the FRs
            that do (Round 132 站3) — see `_unfinished_frs`.

    Returns:
        (exit_code, coverage_pct). 0 = pass, 1 = below threshold.
        If TEST_SPEC.md is absent, returns (0, 100.0) — non-blocking.
    """
    spec_path = ProjectLayout(project).test_spec_path
    if not spec_path.exists():
        sad_path = ProjectLayout(project).sad_path
        sad_has_frs = False
        if sad_path.exists():
            sad_text = sad_path.read_text(encoding="utf-8", errors="replace")
            if re.search(r"\bFR-\d+\b", sad_text):
                sad_has_frs = True

        if sad_has_frs:
            if verbose:
                print("[spec-coverage] ERROR: TEST_SPEC.md not found at 02-architecture/TEST_SPEC.md but SAD.md has FRs.")
            return (1, 0.0)
            
        if verbose:
            print("[spec-coverage] TEST_SPEC.md not found and SAD.md has no FRs — skipping.")
        return (0, 100.0)

    unread: list[dict] = []
    items = _parse_test_spec(spec_path, unread)
    if unread:
        _report_unread_rows(project, spec_path, unread, verbose=verbose)

    # ── Round 99 站2: a row that names a test nobody can read ─────────────
    # Ahead of the naming-authority check below, and that ordering is the
    # point. Both facts are computed in this function and only the second
    # was ever spoken: on taskq-done, 109 rows were dropped here and the
    # check twenty lines down reported 91 of 91 TEST_INVENTORY.yaml names
    # "missing in TEST_SPEC.md — Agent A may have hallucinated names",
    # about names that were present and correctly spelled in those rows,
    # with a remedy that regenerates the same file. Every unreadable row
    # hiding an inventory name contains that name, so this population is a
    # superset and one message is enough.
    #
    # Not scoped to `fr_id`: `unread` is collected over the whole file
    # before the per-FR filter, and a file with rows the parser cannot read
    # is a fact about every FR in it, not only the one being asked about.
    _unreadable = unreadable_declarations(unread)
    if _unreadable:
        if verbose:
            print(f"\n[BLOCKED] {len(_unreadable)} TEST_SPEC.md row(s) name a "
                  f"test the parser could not read, so those declarations are "
                  f"not in the coverage denominator:")
            for row in _unreadable[:10]:
                print(f"  - {spec_path.name}:{row['line']}  {row['text'][:110]}")
            if len(_unreadable) > 10:
                print(f"  ... and {len(_unreadable) - 10} more")
            print("  → Fix the shape of those cells, then re-run. The Test "
                  "Function cell must resolve to one identifier: a bare or "
                  "`backticked` name, optionally followed by a [bracketed] "
                  "annotation. Anything else after the name (a parenthesised "
                  "note, a second name, prose) leaves the cell unreadable. "
                  "Do NOT delete the rows — that removes the declaration "
                  "instead of the ambiguity.")
        from core.degradation_ledger import record_degradation
        record_degradation(
            str(project), "spec-coverage:unreadable-declaration",
            f"{len(_unreadable)} TEST_SPEC.md row(s) name a test the parser "
            f"could not read; first at line {_unreadable[0]['line']}",
            why="those declarations are absent from the coverage denominator "
                "and indistinguishable there from rows that declare nothing",
            owner="project",
        )
        return (1, 0.0)

    if fr_id:
        items = [i for i in items if i["fr_id"] == fr_id]

    if not items:
        # v2.9 B.3 fix: vacuous pass was masking wrong-shape TEST_SPEC.md
        # (e.g. prose strategy doc instead of derive_test_cases.md table).
        # Check whether FRs are actually defined — if yes, 0 cases is a real
        # failure (orchestrator skipped derive_test_cases.md skill), not a
        # vacuous pass.
        fr_defined = False
        # Authoritative source: SAD.md FR table (P2 deliverable).
        # Fallback: SPEC_TRACKING.md (P1 deliverable) — if SAD doesn't exist
        # but SPEC_TRACKING does, FRs are still declared.
        for probe_rel in (
            "02-architecture/SAD.md",
            "01-requirements/SPEC_TRACKING.md",
        ):
            probe_path = project / probe_rel
            if probe_path.exists():
                try:
                    _probe_text = probe_path.read_text(encoding="utf-8", errors="replace")
                    if re.search(r"\bFR-\d+\b", _probe_text):
                        fr_defined = True
                        break
                except OSError:
                    pass
        scope = f" for {fr_id}" if fr_id else ""
        if fr_defined:
            if verbose:
                print(
                    f"[spec-coverage] BLOCKED{scope}: TEST_SPEC.md has 0 parseable "
                    f"test cases but FRs are defined. The file is likely the wrong "
                    f"shape (prose strategy doc instead of derive_test_cases.md "
                    f"table). Re-run the derive_test_cases.md skill in Phase 2."
                )
            return (1, 0.0)
        if verbose:
            print(f"[spec-coverage] No test cases found in TEST_SPEC.md{scope} and no FRs defined — vacuous pass.")
        return (0, 100.0)

    # v2.6.1: Enforce P1 Naming Authority to prevent LLM hallucinations
    inventory_path = project / "TEST_INVENTORY.yaml"
    if inventory_path.exists() and not fr_id:
        try:
            import yaml
            inventory = yaml.safe_load(inventory_path.read_text())
        except ImportError:
            inventory = _parse_inventory_fallback(inventory_path.read_text())
            
        all_required = set(_flatten_test_names(inventory))
        spec_fns = {i["test_fn"] for i in items}
        missing_in_spec = all_required - spec_fns
        if missing_in_spec:
            if verbose:
                print(f"\n[BLOCKED] P1 Naming Authority Violation: {len(missing_in_spec)} test(s) from TEST_INVENTORY.yaml missing in TEST_SPEC.md.")
                for m in sorted(missing_in_spec)[:10]:
                    print(f"  - {m}")
                print("  Agent A may have hallucinated names. Re-run derive_test_cases.md.")
            return (1, 0.0)

        # Round 111 站F1: the check above reads the working-tree file, so a
        # declaration that shrinks satisfies it. The P1 copy is what
        # state.json.test_inventory_checksum was recorded to protect, and
        # nothing read it back until now. Reported here and recorded once per
        # advance in cli/advance_prechecks.py; the verdict is unchanged.
        from core.quality_gate.naming_authority import (
            declaration_movement,
            movement_report,
        )
        _moved = declaration_movement(project)
        if _moved and verbose:
            print(movement_report(_moved))

    unfinished = _unfinished_frs(project, items) if gate1_passed_only else set()
    if unfinished:
        declared = len(items)
        items = [i for i in items if _FR_ROW.fullmatch(i["fr_id"]) and i["fr_id"] not in unfinished]
        if verbose:
            print(f"[spec-coverage] Phase 3 in progress: scoring {len(items)} of {declared} "
                  f"declared tests — no Gate 1 PASS yet for {', '.join(sorted(unfinished))}")
        if not items:
            return (0, 100.0)

    outcomes = _live_test_outcomes(project, per_fr=bool(unfinished))
    report = spec_coverage_report(
        project, fr_id=fr_id, test_outcomes=outcomes, _items=items
    )
    covered, missing, pct = report["covered"], report["missing"], report["pct"]

    if verbose:
        scope = f" [{fr_id}]" if fr_id else ""
        measured = "ran-and-passed" if outcomes is not None else "presence-only (suite not measured)"
        print(f"[spec-coverage]{scope} {len(covered)}/{len(items)} ({pct:.1f}%) — delivery = {measured}")
        if missing:
            print(f"  Undelivered ({len(missing)}):")
            for item in missing[:20]:
                print(f"    - {item['test_fn']}  [{item['why']}]  "
                      f"(criterion={item['fr_id']}, type={item['type']}, deriv={item['derivation']})")
            if len(missing) > 20:
                print(f"    ... and {len(missing) - 20} more")

    if pct < threshold:
        if verbose:
            print(f"\n[BLOCKED] spec-coverage {pct:.1f}% < {threshold}% threshold")
            print(_undelivered_remedy(missing))
        return (1, pct)
    return (0, pct)


#: `undelivered_declared_tests`'s default: measure the suite (memoised).
LIVE_OUTCOMES = object()
_FR_ROW = re.compile(r"FR-\d+", re.IGNORECASE)


def undelivered_declared_tests(
    project: "str | Path", *, non_fr: bool = False, test_outcomes=LIVE_OUTCOMES,
) -> "list[dict]":
    """The declared tests with no passing result — with *non_fr*, only those
    no FR's rows declare (NFR sections, the deferred table, smoke rows).

    Round 114 站5. On the eight corpus projects that carry any, all 89
    undelivered declared tests are non-FR rows: FR rows have an owner (the
    P3 per-FR loop) and a judge (Gate 1's FR-scoped coverage); the rest had
    neither, and the gate percentage let taskq-super reach Phase 8 without
    its whole deferred NFR table. Same `delivery_outcome` rule as the score.
    """
    project = Path(project)
    outcomes = _live_test_outcomes(project) if test_outcomes is LIVE_OUTCOMES else test_outcomes
    missing = spec_coverage_report(project, test_outcomes=outcomes)["missing"]
    if non_fr:
        missing = [m for m in missing if not _FR_ROW.fullmatch(str(m.get("fr_id") or ""))]
    return missing


def _unfinished_frs(project: Path, items: "list[dict]") -> "set[str]":
    """The FRs TEST_SPEC declares tests for that have no recorded Gate 1 PASS.

    Round 132 站3. Phase 3 delivers one FR at a time and the workflow pushes at
    a third of them, while CI asked every Phase 3 push for 60% of the whole
    file: taskq-cool's p3-mid (5 of 10 FRs) scored 81/197 and could not be
    green. Empty once the last FR passes, so the P3 exit is judged as before.
    """
    from core.state_io import load_quality_manifest

    gate1 = (load_quality_manifest(project, lenient=True).get("gate_results") or {}).get("gate1") or {}
    return {i["fr_id"] for i in items if _FR_ROW.fullmatch(i["fr_id"])
            and (gate1.get(i["fr_id"]) or {}).get("quality_complete") is not True}


def _live_test_outcomes(project: Path, *, per_fr: bool = False) -> "dict[str, str] | None":
    """This run's per-test outcomes, or None when the suite was not measured.

    Round 87 站1. Fetched here rather than passed in by each of the seven
    callers of `_run_spec_coverage_check`: a rule with seven entry points is
    a rule with seven chances to disagree, which is the defect this round is
    repairing, not a shape to reproduce.

    `run_suite` memoises per process behind a source-tree fingerprint, and
    `gate1_evidence`, `advance_prechecks` and `phase_truth_verifier` already
    call it inside the same advance-phase, so the gate paths hit the memo.
    A caller that runs alone (the standalone `spec-coverage-check` command)
    pays for one suite run and the line above says which basis it used.

    Never raises: an unmeasurable suite must degrade to presence-only, not
    stop the gate that was asking a different question.

    Round 88 站0. That sentence was written here in Round 87 and only one of
    the three ways a suite can be unmeasurable was handled — the one that
    raises. `run_suite` also returns `ran=False` (no source or test directory,
    a non-Python project) and, on a pytest collection error, `ran=True` with a
    non-zero exit and an EMPTY outcome map. Both handed back `{}`, and
    `delivery_outcome` reads `{}` as a measurement in which every declared
    test failed to be collected.

    `_parse_junit_outcomes`, which produces that `{}`, already states the rule:
    callers "must treat that the same as 'no outcome data available', never as
    'zero tests ran'". Two consumers already obey it —
    `spec_tracking_checker`'s `if suite_result.ran and
    suite_result.test_outcomes` and `scanner`'s identical expression. This was
    the third and it did not, so the guard here is theirs, not a new rule.

    Measured: `check_ac_deferral_targets` against taskq-cc-new's frozen P3
    tree — the commit its own `phase_completed["3"]` names, a tree that passed
    its P3 exit — returned 35 blocking violations, 33 reading
    `[not_collected]`, from a suite reporting `ran=True rc=2` because an
    archived tree has no `.venv`. With the guard: 2, both `[absent]`, both
    real. The project it punished hardest is the one Round 87 held up as
    having done the work honestly; a project that answered every criterion
    with a correctly-named stub has nothing that can be reported uncollected.

    The guard is here rather than in `delivery_outcome` on purpose: a caller
    that genuinely measured a suite containing no matching tests must still be
    able to say so, and moving it would make `{}` mean "unmeasured" for
    everyone, including the caller who meant it.
    """
    try:
        from core.quality_gate.test_suite_run import run_suite, run_suite_for_fr

        # An FR still in RED may not import; that is no answer about the others.
        result = run_suite_for_fr(project) if per_fr else run_suite(project)
        if result.ran and result.test_outcomes:
            return result.test_outcomes
        print(f"[WARN] spec_coverage: suite outcomes unavailable "
              f"(ran={result.ran}, rc={result.returncode}, "
              f"{len(result.test_outcomes or {})} outcome(s)); "
              f"delivery falls back to presence-only", file=sys.stderr)
        return None
    except Exception as exc:  # noqa: BLE001 — see docstring
        print(f"[WARN] spec_coverage: suite outcomes unavailable ({exc}); "
              f"delivery falls back to presence-only", file=sys.stderr)
        return None


def _undelivered_remedy(missing: list[dict]) -> str:
    """The instruction a blocked run reads, naming criteria rather than names.

    Round 87 站2. The line this replaces was "Fix: add test cases for the
    uncovered TEST_SPEC.md sections, then re-run." — and adding a correctly
    named function was, until 站1, the whole of what the check measured. That
    sentence is where taskq-redo's 29-stub `test_nfr_deferred.py` came from:
    it named the cheapest satisfying action, and the framework scored exactly
    that action. An instruction that can be obeyed without verifying anything
    is the defect, not the agent that obeyed it.
    """
    by_why: dict[str, list[str]] = {}
    for item in missing:
        by_why.setdefault(item.get("why", "absent"), []).append(
            f"{item['fr_id']}:{item['test_fn']}")
    lines = ["  These acceptance criteria have no passing verifier:"]
    for why in sorted(by_why):
        names = sorted(by_why[why])
        lines.append(f"    [{why}] {', '.join(names[:6])}"
                     + (f" … +{len(names) - 6} more" if len(names) > 6 else ""))
    lines.append("  A declared test counts as delivered only when THIS run's report "
                 "records it as passed.")
    lines.append("  Writing a function with the right name that skips, fails, or "
                 "asserts nothing falsifiable does not close this.")
    return "\n".join(lines)


def _parse_inventory_fallback(text: str) -> dict:
    """Minimal YAML-free parser for flat test name lists."""
    result: dict = {"fr_tests": {}, "cross_cutting": {}}
    current_section = "fr_tests"
    current_sub = "unit"
    for line in text.splitlines():
        line_s = line.strip()
        if line_s.startswith("cross_cutting"):
            current_section = "cross_cutting"
        elif line and line[0] == " " and (_m := re.match(r"^(\w+):\s*$", line_s)):
            # Indented YAML key (sub-section like unit:, integration:, security:).
            # Must check original `line` for indentation (line_s is stripped).
            # Must NOT catch list items like "      - test_name" which also have
            # leading spaces but do not match r"^(\w+):\s*$".
            current_sub = _m.group(1)
        elif line_s.startswith("- "):
            name = line_s[2:].strip()
            result.setdefault(current_section, {}).setdefault(current_sub, []).append(name)
    return result


# --- test-path resolution (moved verbatim from harness_cli.py, S4e) ---

def _collect_shared_test_files(project: Path, base: str,
                                existing: list[str]) -> None:
    """Append git-tracked conftest.py and helpers/**/*.py under *base*."""
    import subprocess as _sp
    try:
        r = _sp.run(
            ["git", "ls-files", f"{base}/conftest.py", f"{base}/helpers/"],
            capture_output=True, text=True, cwd=str(project),
        )
        for line in r.stdout.splitlines():
            if line.endswith(".py") and line not in existing:
                existing.append(line)
    except Exception as exc:
        print(f"[WARN] spec_coverage: git ls-files for {base}/conftest.py+helpers/ "
              f"failed, shared test files may be undercounted: {exc}", file=sys.stderr)


def _git_test_patterns(project: Path, num: str, num_raw: str) -> list[str]:
    """Return git-tracked test file path patterns, resolving symlinks.

    Bug #130 fix (2026-06-27): canonical harness layout places tests at
    ``03-development/tests/``. Without explicit patterns for it, `git log`
    returns empty and D1-RED blocks. We scan all valid test directories
    returned by `_get_test_directories`.
    """
    patterns = []
    # Always include 'tests/' by default to preserve historical behavior
    test_dirs_rel = ["tests"]

    for d in _get_test_directories(project):
        try:
            d_rel = str(d.resolve().relative_to(project.resolve()))
            if d_rel not in test_dirs_rel:
                test_dirs_rel.append(d_rel)
        except ValueError:
            continue

    for d_rel in test_dirs_rel:
        patterns.extend([
            f"{d_rel}/test_fr{num}.py",
            f"{d_rel}/test_fr{num_raw}.py",
        ])
        _collect_shared_test_files(project, d_rel, patterns)

    return patterns
