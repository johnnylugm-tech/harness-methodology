"""check commands: one artifact read against another.

Split out of cli/check_cmds.py in R49-B. Six commands that all answer a
cross-artifact question — does the test suite match the spec, does the SRS
match the SAD, does a property test exist for the property that was declared.

They are grouped by that question, not by phase: the same command is called
from a workflow box, from a pre-push hook and by hand, and which artifact it
compares is the only thing that stays the same across those three.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

from core.state_io import load_state
from core.utils.project_layout import ProjectLayout

# ── NFR Layering Hard Rule (Round 73 站6) ──────────────────────────────────
#
# The rule requires every unit/static NFR test named in TEST_INVENTORY.yaml to
# appear in TEST_SPEC.md's "Deferred to Downstream Phases" section. It had two
# defects pointing opposite ways, and each hid the other:
#
#   1. the population was always empty — it read `tc["function_name"]`, and
#      `templates/TEST_INVENTORY.yaml` defines no such field. It defines no
#      `test_inventory:` key at all: that key is mandated by
#      `scripts/workflowgen/spec_phase1.py:735` so the LOADER can identify a
#      YAML artifact that has no H1, and nothing ever said what goes under it.
#      Seven projects wrote four spellings — `test_function` (renew, advance,
#      cc), `test_function_name` (api), `test_name` (super, new, run-all) —
#      and the old predicate selected 0 entries in every one of them.
#
#   2. the haystack was always empty — the section capture ran with
#      `re.MULTILINE | re.DOTALL`, where `$` matches at every line end, so the
#      lookahead was satisfied at the first newline and the group captured "".
#      Measured on the three projects that have the section: 0 characters,
#      with 17 / 0 / 11 `test_nfr` occurrences left outside it.
#
# Fixing (1) alone would have reported every unit/static NFR test in three
# delivered projects as missing from a section it is sitting in.
#
# The field name is not guessed from a list of spellings — an exception list
# with nothing reconciling it is the defect shape of this round's station 3.
# It is found the way station 1 finds a test name in a TEST_SPEC row: by what
# a value IS. Exactly one value in a declaration entry is an identifier
# beginning `test_`.
_TEST_IDENT = re.compile(r"^test_[A-Za-z0-9_]+$")
_NFR_ID = re.compile(r"^NFR-\d+$")
# Unanchored: used only to ask whether the file names NFRs SOMEWHERE, when
# no entry in its declaration list does (see nfr_layering_population).
_NFR_ID_ANYWHERE = re.compile(r"\bNFR-\d+\b")

# Fields that can carry the entry's SUBJECT. `cross_ref_nfrs` deliberately is
# not one: reading any NFR-shaped token in the row turns 63 FR tests across
# five projects into NFR tests — `test_fr01_pydantic_validation_422` among
# them — and the rule would demand each be moved into a section for NFR tests.
_SUBJECT_FIELDS = ("nfr", "nfr_id", "fr", "fr_id", "requirement", "req")

_DEFERRED_LAYERS = ("unit", "static")


def deferred_section_text(test_spec_text: str) -> str:
    """The body of TEST_SPEC.md's "Deferred to Downstream Phases" section."""
    lines = test_spec_text.splitlines()
    out: list[str] = []
    depth = 0
    for line in lines:
        heading = re.match(r"^(#{1,6})\s+(\S.*)$", line)
        if heading:
            level = len(heading.group(1))
            if depth and level <= depth:
                break          # a sibling or higher heading closes the section
            if not depth and re.search(r"deferred", heading.group(2), re.IGNORECASE):
                depth = level  # sub-headings below this one stay inside
                continue
        if depth:
            out.append(line)
    return "\n".join(out)


def _entry_test_fn(entry: dict) -> str:
    """The one identifier-shaped value in an inventory entry, or ""."""
    found = [v for v in entry.values()
             if isinstance(v, str) and _TEST_IDENT.match(v.strip())]
    return found[0].strip() if len(found) == 1 else ""


def _entry_subject_nfr(entry: dict) -> str:
    """The NFR this entry is ABOUT — a singular field whose whole value is an id."""
    for key in _SUBJECT_FIELDS:
        value = entry.get(key)
        if isinstance(value, str) and _NFR_ID.match(value.strip()):
            return value.strip()
    return ""


def nfr_layering_population(project: "str | Path") -> dict:
    """What the rule was able to read, before asking anything of it.

    Round 74 站4. Station 6 of Round 73 made this rule executable and measured
    the three projects where it started returning targets. Six of the nine
    still return none, `nfr_layering_violations` returned `[]` for every one,
    and `[]` is indistinguishable from "checked and clean" — the shape Rounds
    32 and 35 named for a single measurement, here for a population. That
    round's docstring went further and asserted the six were empty because
    the projects "declare no unit/static NFR entry at all", which is true of
    two of them and false of the rest:

      taskq-renew   49 NFR entries, every layer `integration`   truly none
      taskq-super   14 NFR entries, every layer `integration`   truly none
      taskq         entries live at top-level `tests:`          unreadable
      taskq-plus    no entry-shaped list anywhere               unreadable
      taskq-cc      92 entries, NFRs are in `cross_cutting`     unreadable
      taskq-new     50 entries, NFRs are in `cross_cutting`     unreadable

    The last four are not a missing spelling. `cross_cutting` and `fr_tests`
    — the two sections `templates/TEST_INVENTORY.yaml` actually defines — map
    a dimension or an FR to a list of names, and a bare name has no layer.
    The question this rule asks is which UNIT/STATIC NFR tests belong in the
    Deferred section, and under that schema the answer is not recoverable.
    Round 43: a check with no executor is written down, not invented. So it
    is said, not guessed and not silently passed.

    Returns ``{status, container, entries, with_layer, with_nfr, top_keys}``
    where `status` is one of:

      ``entries``       an entry list was found, with layers and NFR subjects
      ``nfr_elsewhere`` entries carry layers but name no NFR, while the file
                        names NFRs somewhere else — the NFR tests are in a
                        section with no layer
      ``no_layer``      entries were found and not one has a `layer` field
      ``no_entries``    no entry-shaped list under any key this can read
      ``absent``        no TEST_INVENTORY.yaml, or it does not parse

    The `nfr_elsewhere` split is decided from the file, not assumed: taskq,
    taskq-cc and taskq-new each carry a full entry list where every row has a
    layer and none has an NFR subject, and each also carries a
    `cross_cutting` block naming NFR ids. The NFR tests are declared; they are
    declared where no layer exists.
    """
    import yaml

    inventory_path = Path(project) / "TEST_INVENTORY.yaml"
    out = {"status": "absent", "container": "", "entries": 0,
           "with_layer": 0, "with_nfr": 0, "top_keys": []}
    if not inventory_path.is_file():
        return out
    try:
        inv = yaml.safe_load(inventory_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        print(f"[WARN] TEST_INVENTORY.yaml unreadable ({exc}) — the NFR "
              f"Layering Hard Rule is NOT being checked this run")
        return out
    if not isinstance(inv, dict):
        return out
    out["top_keys"] = sorted(inv)

    # `test_inventory.tests` is the shape the P1 prompt describes; `tests` at
    # the top level is where taskq put the same list. Neither is in the
    # template, which is station 5's subject.
    for container, section in (("test_inventory.tests", inv.get("test_inventory")),
                               ("tests", inv)):
        entries = section.get("tests") if isinstance(section, dict) else None
        if isinstance(entries, list) and entries:
            out["container"] = container
            out["entries"] = len(entries)
            out["with_layer"] = sum(
                1 for e in entries if isinstance(e, dict) and e.get("layer"))
            out["with_nfr"] = sum(
                1 for e in entries
                if isinstance(e, dict) and _entry_subject_nfr(e))
            if not out["with_layer"]:
                out["status"] = "no_layer"
            elif not out["with_nfr"] and _NFR_ID_ANYWHERE.search(
                    inventory_path.read_text(encoding="utf-8")):
                out["status"] = "nfr_elsewhere"
            else:
                out["status"] = "entries"
            return out

    out["status"] = "no_entries"
    return out


def nfr_layering_targets(project: "str | Path") -> list[dict]:
    """The unit/static NFR tests this project's inventory declares.

    ``[{"tc_id", "nfr", "layer", "test_fn"}, …]``; `test_fn` is "" when no
    value in the entry is identifier-shaped, which the caller reports rather
    than dropping — silently shrinking the population is what `function_name`
    did for as long as it existed.

    An empty list here is not an answer on its own. `nfr_layering_population`
    is what says whether it means "this project declares none" or "the entry
    list is somewhere this cannot read", and `nfr_layering_violations` reports
    the difference rather than returning clean for both.
    """
    import yaml

    inventory_path = Path(project) / "TEST_INVENTORY.yaml"
    if not inventory_path.is_file():
        return []
    try:
        inv = yaml.safe_load(inventory_path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        print(f"[WARN] TEST_INVENTORY.yaml unreadable ({exc}) — the NFR "
              f"Layering Hard Rule is NOT being checked this run")
        return []
    if not isinstance(inv, dict):
        return []
    entries = None
    for section in (inv.get("test_inventory"), inv):
        candidate = section.get("tests") if isinstance(section, dict) else None
        if isinstance(candidate, list) and candidate:
            entries = candidate
            break
    if not isinstance(entries, list):
        return []

    targets: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        nfr = _entry_subject_nfr(entry)
        if not nfr or str(entry.get("layer", "")).lower() not in _DEFERRED_LAYERS:
            continue
        targets.append({
            "tc_id": str(entry.get("tc_id") or "(no tc_id)"),
            "nfr": nfr,
            "layer": str(entry.get("layer")),
            "test_fn": _entry_test_fn(entry),
        })
    return targets


def nfr_layering_not_checked(project: "str | Path") -> str:
    """Why this project's population is empty, or "" if the rule ran.

    Round 74 站4. Kept apart from `nfr_layering_violations` on purpose: a
    caller that had to tell the two apart by reading a prefix off a sentence
    would be doing the thing this round keeps finding. A violation blocks; a
    reason the rule could not run is printed and does not.

    It does not block because the framework never defined the shape the rule
    needs. `templates/TEST_INVENTORY.yaml` ships `fr_tests` and
    `cross_cutting`, both of which map a key to a list of bare names with no
    layer, while the P1 prompt describes an entry list with `layer` and
    `tc_id` that the template does not contain (station 5). Charging a project
    for writing what it was given is Round 42's defect.
    """
    if nfr_layering_targets(project):
        return ""
    pop = nfr_layering_population(project)
    if pop["status"] == "no_entries":
        return (f"TEST_INVENTORY.yaml holds no entry list this rule can read "
                f"(top-level keys: {', '.join(pop['top_keys']) or 'none'}); "
                f"names under `cross_cutting` / `fr_tests` carry no layer, so "
                f"which of them are unit/static is not decidable here")
    if pop["status"] == "no_layer":
        return (f"{pop['entries']} entries under `{pop['container']}` and not "
                f"one carries a `layer` field, so no entry can be unit/static")
    if pop["status"] == "nfr_elsewhere":
        return (f"{pop['entries']} entries under `{pop['container']}`, all "
                f"with a layer and none naming an NFR, while the file names "
                f"NFR ids elsewhere — this project's NFR tests are declared "
                f"in a section that carries no layer")
    return ""


def nfr_layering_violations(project: "str | Path") -> list[str]:
    """Declared unit/static NFR tests not found in the Deferred section.

    Measured across the nine projects on this machine: taskq-api 17 targets,
    taskq-advance 6, run-all-by-workflow 11, every one present — the rule
    executes and blocks nobody.

    The other six return no targets, and Round 74 站4 is the correction of
    what Round 73 said about that. Two of them (taskq-renew, taskq-super)
    genuinely declare no unit/static NFR entry: they have 49 and 14 NFR
    entries and every layer is `integration`. The other four do not declare
    them anywhere this can read — taskq at a top-level `tests:` key, which is
    now read, and taskq-plus, taskq-cc and taskq-new in `cross_cutting`,
    where a bare test name has no layer at all and the rule's question is
    therefore unanswerable. That is said here rather than returned as clean.

    The could-not-read sentence is not a violation of the rule and not a
    verdict: `templates/TEST_INVENTORY.yaml` never defined the shape this
    needs (station 5), so charging a project for not writing it would be
    Round 42's defect. It is the sentence that makes "nothing to check"
    distinguishable from "nothing found".
    """
    project = Path(project)
    spec_path = ProjectLayout(project).test_spec_path
    if not spec_path.is_file():
        return []
    deferred = deferred_section_text(
        spec_path.read_text(encoding="utf-8", errors="replace"))

    violations: list[str] = []
    for target in nfr_layering_targets(project):
        if not target["test_fn"]:
            violations.append(
                f"{target['nfr']} ({target['tc_id']}) - layer: "
                f"{target['layer']} — the entry carries no test function name, "
                f"so nothing here can check where it lives")
            continue
        if not re.search(rf"\b{re.escape(target['test_fn'])}\b", deferred):
            violations.append(
                f"{target['nfr']} ({target['test_fn']}) - layer: {target['layer']}")
    return violations


#: A declared threshold in the Inputs form the FR tables already use:
#: `key="value"` or `key=value`, where the WHOLE value is a number. A number
#: embedded in a longer string (`key_id="k-revoked-1"`, a 64-hex digest) is
#: not a threshold, and Round 87 站3 measured what happens without that
#: restriction — 772 values checked across eight corpus projects, 107 absent
#: from their tests, of which the identifier-embedded ones were noise.
_DECLARED_THRESHOLD = re.compile(r'(\w+)\s*=\s*"?(\d+(?:\.\d+)?)"?(?=\s*;|\s*\||\s*$)')


def _deferred_rows_with_inputs(deferred: str) -> "tuple[bool, list[tuple[str, str]]]":
    """(`the table declares an Inputs column`, `[(test_fn, inputs_cell), …]`).

    Round 87 站3. The Deferred table's columns are dictated in exactly one
    place — `scripts/workflowgen/spec_phase2.py`'s Step 1 instruction — and
    until this round that sentence read "#, NFR, Test Function, Layer, Title"
    while the same sentence required `Inputs` and `Sub-assertions` of every
    integration-level NFR. So the 58 unit/static declarations taskq-redo wrote
    had no machine-checkable content but their own names, and the name is what
    `spec_coverage` scored. `test_project_mi_at_least_80` asserting `>= 78.0`
    with "SPEC floor 80.0" in its own failure message is what that buys.

    Reports "no column" rather than "no violations" when the header has none:
    the migration is forward-only (existing TEST_SPEC.md files predate the
    column) and a check that cannot run must say so, not pass.
    """
    header_cols: list[str] = []
    rows: list[tuple[str, str]] = []
    for line in deferred.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("|") and stripped.endswith("|")):
            continue
        cols = [c.strip() for c in stripped.split("|")[1:-1]]
        if any(c.lower() == "inputs" for c in cols) and not any(
                _TEST_IDENT.match(c.strip("`")) for c in cols):
            header_cols = [c.lower() for c in cols]
            continue
        if not header_cols:
            continue
        idx = header_cols.index("inputs")
        fn = next((c.strip("`") for c in cols if _TEST_IDENT.match(c.strip("`"))), "")
        if fn:
            rows.append((fn, cols[idx] if idx < len(cols) else ""))
    return bool(header_cols), rows


def deferred_inputs_violations(project: "str | Path") -> "tuple[str, list[str]]":
    """Deferred rows whose declared thresholds are missing or contradicted.

    Two findings, both decidable, both over `key=<number>` rather than prose:

    * a row with no `Inputs` cell — the declaration is a name again
    * a test that HARDCODES a number in its assertions while the declared
      threshold appears nowhere in its file — `test_project_mi_at_least_80`
      asserting `>= 78.0` against a declared `mi_floor="80"`

    The second condition has two halves on purpose, and the first draft of it
    had only one. Asking merely "is the declared value in the function body"
    reported taskq-cc-new's real p95 test, which reads
    `cfg["performance"]["p95_budget_ms"]` from a framework-owned constant
    rather than retyping 30 — the better implementation would have been the
    one blocked. A test that asserts against a name, a config lookup or a
    module constant states no competing number and is left alone; only a
    test that writes a literal of its own AND does not carry the declared one
    is claiming a different threshold than its criterion.

    Returns `(not_checked_reason, violations)`. Scoped to the Deferred table on
    purpose: the FR tables' Inputs carry fixture data as well as thresholds
    (ids, sample strings), and the same rule over them reports 64 rows across
    eight corpus projects — real signal at an 11% noise rate over content
    written before the rule existed. Recorded in the Round 87 ledger with its
    re-open condition rather than blocked on.
    """
    import ast

    project = Path(project)
    spec_path = ProjectLayout(project).test_spec_path
    if not spec_path.is_file():
        return ("", [])
    deferred = deferred_section_text(
        spec_path.read_text(encoding="utf-8", errors="replace"))
    if not deferred.strip():
        return ("", [])
    has_column, rows = _deferred_rows_with_inputs(deferred)
    if not has_column:
        return ("the Deferred table declares no `Inputs` column (it predates "
                "Round 87 站3; regenerate TEST_SPEC.md to add it)", [])

    # Scope is the FILE, not the function: a threshold lifted to a module
    # constant is still the threshold this test asserts against, and the
    # first draft of this check — which read `ast.unparse(node)` alone —
    # reported exactly that shape.
    scopes: dict = {}
    from core.quality_gate.spec_coverage import _get_test_directories
    for test_dir in _get_test_directories(project):
        for path in sorted(Path(test_dir).rglob("*.py")):
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                tree = ast.parse(text)
            except (SyntaxError, OSError):
                continue
            for node in ast.walk(tree):
                if not (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and node.name.startswith("test_")):
                    continue
                literals = {
                    str(c.value) for a in ast.walk(node)
                    if isinstance(a, ast.Assert)
                    for c in ast.walk(a.test)
                    if isinstance(c, ast.Constant)
                    and isinstance(c.value, (int, float))
                    and not isinstance(c.value, bool)
                }
                scopes.setdefault(node.name, []).append((text, literals))

    violations: list[str] = []
    for fn, cell in rows:
        declared = _DECLARED_THRESHOLD.findall(cell)
        if not declared:
            violations.append(
                f"{fn} — Inputs cell declares no `key=<number>` threshold, so "
                f"the only machine-checkable content of this declaration is "
                f"its name")
            continue
        if fn not in scopes:
            continue  # absent test: spec-coverage's finding, not this one
        for key, value in declared:
            for text, literals in scopes[fn]:
                if re.search(rf"(?<![\w.]){re.escape(value)}(?![\w.])", text):
                    continue  # the declared number is reachable here
                if not literals:
                    continue  # asserts against a name/config: states no rival
                violations.append(
                    f"{fn} — declares {key}={value}; its file never contains "
                    f"{value} and its assertions hardcode {sorted(literals)}. "
                    f"The test states a different threshold than its criterion.")
    return ("", violations)


def spec_consistency_findings(project: Path) -> "list[str]":
    """Every blocking finding check-test-spec-consistency reports, one line each.

    Round 113 站5. The command ran only when an agent prompt told an agent to
    run it; the P2 exit (cli/p2_transition.py) now asks this. The rules stay in
    `red_assertion_check.check_test_spec_consistency` and
    `spec_assertion_naming` — this is the walk over TEST_SPEC that collects
    what they block on, so the exit and the command read one verdict.
    """
    spec_path = ProjectLayout(Path(project)).test_spec_path
    if not spec_path.exists():
        return []
    from core.quality_gate.parsers import MalformedTableRowError, SpecAssertionParser
    from core.quality_gate.red_assertion_check import (
        cases_observing_nothing,
        check_test_spec_consistency,
    )
    from core.quality_gate.spec_assertion_naming import scan_stdlib_name_collisions

    try:
        parsed = SpecAssertionParser.parse(spec_path.read_text(encoding="utf-8"))
    except MalformedTableRowError as exc:
        return [f"TEST_SPEC.md malformed table row: {exc}"]
    found = [
        f"{fr_id} sub-assertion {rule_id!r}: predicate {predicate!r} shadows "
        f"stdlib; rename LHS to {suggested!r}"
        for fr_id, rule_id, predicate, suggested in scan_stdlib_name_collisions(parsed)
    ]
    for fr_id, (cases, assertions) in sorted(parsed.items()):
        for v in (check_test_spec_consistency(cases, assertions)
                  + cases_observing_nothing(cases, assertions)):
            if v.severity == "error":
                found.append(f"{fr_id} {v.check_type}: {v.message}")
    return found


def cmd_check_test_spec_consistency(args: argparse.Namespace) -> int:
    """P2 self-consistency gate — prove TEST_SPEC.md is not unsatisfiable.

    Correctness is locked in P2: for each declared case the sub-assertion
    predicates are evaluated / length-checked against that case's own concrete
    inputs. A contradiction (e.g. `" " in "ㄏㄢˋ"` False, or 4 one-char chunks
    for a 5-char input) means no implementation could satisfy the spec — FAIL,
    so P3 never implements an unsatisfiable catalog. The engine reads ONLY
    TEST_SPEC.md; it never opens any requirements source (SRS/SAD/SPEC).
    """
    project = Path(args.project).resolve()
    spec_path = ProjectLayout(project).test_spec_path
    if not spec_path.exists():
        print("[check-test-spec-consistency] 02-architecture/TEST_SPEC.md not found — skipping.")
        return 0

    from core.quality_gate.parsers import MalformedTableRowError, SpecAssertionParser
    from core.quality_gate.red_assertion_check import check_test_spec_consistency

    try:
        parsed = SpecAssertionParser.parse(spec_path.read_text(encoding="utf-8"))
    except MalformedTableRowError as exc:
        print(f"[FAIL] TEST_SPEC.md malformed table row: {exc}")
        print("\n[BLOCKED] TEST_SPEC.md self-consistency: table parsing failed — "
              "fix the malformed row above (likely a missing trailing '|') and re-run.")
        return 1
    fr_filter = getattr(args, "fr_id", None)
    if fr_filter:
        parsed = {k: v for k, v in parsed.items() if k == fr_filter}

    if not parsed:
        print("[check-test-spec-consistency] No Inputs + Sub-assertion tables (new "
              "schema) found — nothing to verify"
              + (f" [{fr_filter}]" if fr_filter else "") + ".")
        return 0

    # v2.13.0 (covers FR-05 P3 2026-07-16 lesson): sub-assertion predicate
    # LHS identifier must not shadow a Python stdlib top-level module/builtin.
    # The TDD-RED agent that mirrors a predicate as `json = "true"` shadows
    # `import json` and crashes `json.loads(...)` with AttributeError.
    from core.quality_gate.spec_assertion_naming import (
        scan_stdlib_name_collisions,
    )
    naming_violations = list(scan_stdlib_name_collisions(parsed))
    if naming_violations:
        total_naming = len(naming_violations)
        print(f"\n[FAIL] TEST_SPEC.md has {total_naming} sub-assertion naming "
              "collision(s) (v2.13.0 — stdlib shadow risk):")
        for fr_id, rule_id, predicate, suggested in naming_violations:
            print(f"  • {fr_id} sub-assertion {rule_id!r}: predicate {predicate!r} "
                  f"shadows stdlib; rename LHS to {suggested!r}")
        print("\n[BLOCKED] Fix the predicate(s) above in TEST_SPEC.md before P3 "
              "TDD-RED can run safely (the GREEN step would silently produce "
              "AttributeError when the test file imports the shadowed module).")
        return 1

    from core.quality_gate.red_assertion_check import cases_observing_nothing

    total_err = total_review = 0
    for fr_id, (cases, assertions) in sorted(parsed.items()):
        for v in (check_test_spec_consistency(cases, assertions)
                  + cases_observing_nothing(cases, assertions)):
            if v.severity == "error":
                total_err += 1
                print(f"[FAIL] {fr_id} {v.check_type}: {v.message}")
            elif v.severity == "info":
                total_review += 1
                print(f"[review] {fr_id}: {v.message}")

    if total_err:
        print(f"\n[BLOCKED] TEST_SPEC.md self-consistency: {total_err} contradiction(s) — "
              "P3 must not implement an unsatisfiable spec. Fix TEST_SPEC.md (P2).")
        return 1

    # NFR Layering Hard Rule
    not_checked = nfr_layering_not_checked(project)
    if not_checked:
        # Round 74 站4. Six of the nine projects on this machine returned an
        # empty population and a clean verdict, indistinguishable from each
        # other. This line is the difference. It does not block: the shape
        # the rule needs is one the framework's own template never defined.
        print(f"\n[not checked] NFR Layering Hard Rule did not run — {not_checked}")

    missing_nfrs = nfr_layering_violations(project)
    if missing_nfrs:
        print("\n[FAIL] TEST_SPEC.md is missing Unit/Static NFRs in the 'Deferred to Downstream Phases' table:")
        for m in missing_nfrs[:5]:
            print(f"  • {m}")
        if len(missing_nfrs) > 5:
            print(f"  ... and {len(missing_nfrs) - 5} more.")
        print("\n[BLOCKED] You MUST isolate all Unit/Static NFRs in a section titled 'Deferred to Downstream Phases'.")
        print("          Do NOT place them in the Integration table. Create the Deferred table if it does not exist.")
        return 1

    # Round 87 站3: being in the right table is not the same as being checkable.
    _inputs_not_checked, _inputs_bad = deferred_inputs_violations(project)
    if _inputs_not_checked:
        print(f"\n[not checked] Deferred-table thresholds — {_inputs_not_checked}")
    if _inputs_bad:
        print("\n[FAIL] Deferred-table declarations carry no checkable threshold, "
              "or state one their test does not:")
        for v in _inputs_bad[:5]:
            print(f"  • {v}")
        if len(_inputs_bad) > 5:
            print(f"  ... and {len(_inputs_bad) - 5} more.")
        print("\n[BLOCKED] Every Deferred row's `Inputs` cell declares the AC's "
              "thresholds as `key=\"value\"`, and the named test must contain each "
              "number (a literal, or the framework constant whose value it is).")
        return 1

    print("[check-test-spec-consistency] OK — 0 contradictions"
          + (f"; {total_review} needs-review (P2 Agent B sign-off)" if total_review else "") + ".")
    return 0


def cmd_open_questions(args: argparse.Namespace) -> int:
    """Exit 1 and list the questions SRS.md leaves for the user, else exit 0."""
    from core.quality_gate.decision_issues import unanswered_questions

    asked = unanswered_questions(Path(args.project).resolve())
    if not asked:
        print("[open-questions] SRS.md leaves no question for the user")
        return 0
    print(f"[open-questions] {len(asked)} question(s) SPEC.md does not settle — the USER decides, "
          "no agent may answer:")
    for issue_id, line in asked:
        print(f"  - {issue_id}: {line}")
    print("  → ask the user all of them, replace each line in 01-requirements/SRS.md (outside code blocks) with "
          "`<id>: resolved — <the user's answer>` (or `resolved — out of scope`), then relaunch.")
    return 1


def cmd_check_spec_alignment(args: argparse.Namespace) -> int:
    """Front-edge gate — prove SRS.md faithfully covers the canonical spec (PRD).

    The one boundary nothing else machine-checks: SPEC.md → SRS. Every canonical
    FR must appear in SRS.md and every SRS FR must trace back — a dropped or
    invented requirement FAILS, before P2 builds the wrong target. This
    mechanically enforces the ingestion prompt rule R-CANONICAL-INTERP-001 that
    today only Agent A/B (LLM) uphold. Distinct from check-test-spec-consistency
    (TEST_SPEC self-consistency) and preflight_fr_spec_consistency (SAD↔SPEC).

    Round 84: the canonical spec is project-root SPEC.md, full stop — there is
    no mode to resolve first. When neither SPEC.md nor SRS.md exists there is
    nothing to compare and the checker says so (see its module docstring).
    """
    project = Path(args.project).resolve()
    from core.quality_gate.spec_alignment import check_spec_alignment
    from core.utils.project_layout import ProjectLayout

    violations = check_spec_alignment(project)
    if not violations and not ProjectLayout(project).spec_path.exists():
        print("[check-spec-alignment] N/A — no canonical spec and no SRS.md; "
              "Phase 1 has not produced requirements yet.")
        return 0

    errors = [v for v in violations if v.severity == "error"]
    reviews = [v for v in violations if v.severity == "info"]
    for v in errors:
        print(f"[FAIL] {v.rule_id} {v.check_type}: {v.message}")
    for v in reviews:
        print(f"[review] {v.rule_id}: {v.message}")
    if errors:
        # Round 107: the two rule classes have different remediations and the
        # BLOCKED summary must say so — pointing an unread_config_key finding
        # at SRS.md sends the fixer to the wrong artifact.
        errors_fr = [v for v in errors if v.check_type != "unread_config_key"]
        errors_cfg = [v for v in errors if v.check_type == "unread_config_key"]
        if errors_fr:
            print(f"\n[BLOCKED] canonical_spec ↔ SRS: {len(errors_fr)} "
                  "FR divergence(s) — fix SRS.md to match canonical_spec. "
                  "A dropped/invented requirement means the build target no "
                  "longer matches the PRD.")
        if errors_cfg:
            print(f"\n[BLOCKED] canonical_spec ↔ SRS: {len(errors_cfg)} "
                  "unread config key(s) — implement the reads under src/ so "
                  "the delivered system can be configured as canonical_spec "
                  "declares.")
        return 1
    print("[check-spec-alignment] OK — SRS.md covers canonical_spec"
          + (f"; {len(reviews)} needs-review (Agent B sign-off)" if reviews else "") + ".")
    return 0


def cmd_check_property_spec(args: argparse.Namespace) -> int:
    """Lightweight property-declaration gate (Direction B).

    Opt-in: only FRs that declare a `**Properties**` table in TEST_SPEC.md are
    checked. Declared invariants are self-consistency-checked by the reused
    red_assertion engine (a false invariant is a spec contradiction), and —
    unless --no-require-execution — each property-declaring FR must have a
    property-based test (hypothesis @given / fast-check) actually executing it.
    Property *strength* is backed by the existing mutation_testing dimension,
    not re-scored here. No new gate dimension, no per-FR mutation.
    """
    project = Path(args.project).resolve()
    from core.quality_gate.property_check import check_property_spec

    require = not getattr(args, "no_require_execution", False)
    violations = check_property_spec(project, require_execution=require)
    errors = [v for v in violations if v.severity == "error"]
    reviews = [v for v in violations if v.severity == "info"]
    for v in errors:
        print(f"[FAIL] {v.rule_id} {v.check_type}: {v.message}")
    for v in reviews:
        print(f"[review] {v.rule_id}: {v.message}")
    if errors:
        print(f"\n[BLOCKED] property declarations: {len(errors)} issue(s) — a declared "
              "invariant that is false for its case, or is never executed by a property "
              "test, verifies nothing. Fix TEST_SPEC.md / add the hypothesis test.")
        return 1
    print("[check-property-spec] OK — declared property invariants consistent"
          + (" and executed" if require else "")
          + (f"; {len(reviews)} needs-review" if reviews else "") + ".")
    return 0


def cmd_check_artifact_consistency(args: argparse.Namespace) -> int:
    """P2/P3 gate — machine-catch P1/P2 artifact hallucinations (audit fix).

    check_forward_refs: a `NN-stage/FILE.md` reference must name a real framework
    deliverable (catches 02-architecture/ARCHITECTURE.md when the P2 deliverable
    is SAD.md). check_nfr_adr_coverage: every SRS NFR must appear in ADR.md's
    traceability TABLE (catches an NFR dropped from the table). (check_module_fr_coverage
    was retired in Round 114 站7 with the agent-written matrix it read.)
    check_security_design: SAD.md
    §6's STRIDE-lite threat model (Round 10) — structural rules from P3, test-
    existence rule from P5; a bare invocation with no readable current_phase
    runs the structural rules only (same "no phase context" convention as
    forward_refs/module_fr_coverage). All decidable, no LLM. NFR coverage is
    only meaningful once ADR.md exists (P3+).
    """
    project = Path(args.project).resolve()
    from core.quality_gate.artifact_consistency import (
        check_ac_identifiers,
        check_ac_test_spec_coverage,
        check_forward_refs,
        check_nfr_adr_coverage,
    )
    from core.quality_gate.security_design import check_security_design
    from core.quality_gate.srs_structure import check_srs_structure

    phase_val = load_state(project, lenient=True).get("current_phase")
    current_phase = phase_val if isinstance(phase_val, int) else None

    violations = (check_forward_refs(project)
                  # `--forward-refs-only` is a cheap pre-push fast-fail for
                  # invented filenames (Round 10's audit fix). Semantically
                  # only `check_forward_refs` belongs there; the other
                  # checks (nfr_adr_coverage /
                  # security_design / srs_structure) are cross-artifact
                  # consistency / structural checks that have their own
                  # callers and gates, and bundling them into a fast-fail
                  # route surfaces the wrong failure class to the workflow's
                  # P1 Forward Ref Check step (which then mis-reports e.g.
                  # an SRS-FR-BLOCK missing as "FWDREF: FAIL — invented
                  # filename ARCHITECTURE.md"). Keep the default (full)
                  # mode unchanged so all of them still run; only the
                  # `--forward-refs-only` route narrows to check_forward_refs.
                  + ([] if getattr(args, 'forward_refs_only', False)
                     else (check_nfr_adr_coverage(project)
                           # Round 62: AC checks (Round 51) wired into CLI.
                           # Gated on phase>=3 to mirror phase_hooks.py:1164-1167 —
                           # TEST_SPEC.md is produced in Phase 2 but the population
                           # is only meaningful at P3+; at earlier phases both
                           # checks short-circuit to no-op on empty population.
                           + (check_ac_identifiers(project)
                              + check_ac_test_spec_coverage(project)
                              if current_phase is not None and current_phase >= 3
                              else [])
                           + check_security_design(project, phase=current_phase)
                           # Round 42 站3: the SRS's machine-readable FR Block.
                           # The reason `check_security_design` keeps its phase
                           # rules inside itself is that two callers is two
                           # chances to disagree.
                           + check_srs_structure(project))))
    errors = [v for v in violations if v.severity == "error"]
    reviews = [v for v in violations if v.severity == "info"]
    for v in errors:
        print(f"[FAIL] {v.rule_id} {v.check_type}: {v.message}")
    for v in reviews:
        print(f"[review] {v.rule_id}: {v.message}")
    if errors:
        print(f"\n[BLOCKED] artifact consistency: {len(errors)} issue(s) — an invented "
              "filename (404s downstream automation) or an NFR missing from ADR's "
              "traceability table. Fix the P1/P2 artifact.")
        return 1
    print("[check-artifact-consistency] OK"
          + (f"; {len(reviews)} needs-review" if reviews else "") + ".")
    return 0


def cmd_check_test_mirrors_spec(args: argparse.Namespace) -> int:
    """P3 mirror gate — verify a RED test faithfully implements TEST_SPEC.md.

    Run AFTER the RED test is written (not before). Structure-only: no
    satisfiability, no eval of test logic. Correctness was locked in P2; this
    proves the test mirrors it. Divergence (a sub-assertion applied to a
    different case set, or a declared assertion missing) -> FAIL, so the fix is
    the test, never TEST_SPEC. Reads only TEST_SPEC.md and the test file.
    """
    project = Path(args.project).resolve()
    spec_path = ProjectLayout(project).test_spec_path
    fr_id = args.fr_id
    # Bug #26 fix: --test-file accepts nargs="+", so args.test_files is a list.
    # Iterate each file; aggregate violations across all files. The command
    # fails (exit 1) if any one file has an error-severity violation.
    # Round 116 站3: default to the FR's test file in the measured test root,
    # and resolve a relative path against the project, not the caller's cwd.
    test_files = ([(p if p.is_absolute() else project / p).resolve()
                   for p in map(Path, args.test_files)]
                  if args.test_files else [ProjectLayout(project).fr_test_file(fr_id)])

    if not spec_path.exists():
        print("[check-test-mirrors-spec] 02-architecture/TEST_SPEC.md not found — skipping.")
        return 0

    from core.quality_gate.parsers import MalformedTableRowError, SpecAssertionParser
    from core.quality_gate.red_assertion_check import (
        check_test_mirrors_spec,
        check_test_mirrors_spec_js,
    )

    try:
        parsed = SpecAssertionParser.parse(spec_path.read_text(encoding="utf-8"))
    except MalformedTableRowError as exc:
        print(f"[FAIL] TEST_SPEC.md malformed table row: {exc}")
        print("\n[BLOCKED] check-test-mirrors-spec: table parsing failed — "
              "fix the malformed row above (likely a missing trailing '|') and re-run.")
        return 1
    if fr_id not in parsed:
        print(f"[check-test-mirrors-spec] {fr_id} has no Inputs+Sub-assertion tables "
              "in TEST_SPEC.md — nothing to mirror.")
        return 0

    cases, assertions = parsed[fr_id]
    all_errs = []
    all_reviews = []
    for test_file in test_files:
        if not test_file.exists():
            print(f"[check-test-mirrors-spec] test file not found: {test_file} — skipping.")
            continue
        test_source = test_file.read_text(encoding="utf-8")
        suffix = test_file.suffix.lower()
        if suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            dialect = {"ts": "typescript", "tsx": "tsx"}.get(suffix.lstrip("."), "javascript")
            violations = check_test_mirrors_spec_js(test_source, cases, assertions, dialect)
        else:
            violations = check_test_mirrors_spec(test_source, cases, assertions, fr_id=fr_id)
        errs = [v for v in violations if v.severity == "error"]
        reviews = [v for v in violations if v.severity == "info"]
        # Round 12 站3a+3c: spec_unsatisfiable ships as a WARNING (the spec
        # itself demands the impossible — R5 incident class; blocking would
        # deadlock the pipeline against a constraint no test can meet).
        # Operators may graduate it to "block" via
        # values.checker_enforcement = {"spec_unsatisfiable": "block"}
        # after an E2E run shows zero false kills.
        unsat = [v for v in violations if v.check_type == "spec_unsatisfiable"]
        if unsat:
            from core.harness_config import get_checker_enforcement
            _level = get_checker_enforcement(project, "spec_unsatisfiable")
            for v in unsat:
                print(f"[{'FAIL' if _level == 'block' else 'UNSATISFIABLE'}] "
                      f"{fr_id} ({test_file.name}): {v.message}")
            if _level == "block":
                all_errs.extend(unsat)
        for v in errs:
            print(f"[FAIL] {fr_id} ({test_file.name}) {v.check_type}: {v.message}")
        for v in reviews:
            print(f"[review] {fr_id} ({test_file.name}): {v.message}")
        all_errs.extend(errs)
        all_reviews.extend(reviews)
    if all_errs:
        print(f"\n[BLOCKED] {len(test_files)} test file(s) checked; {len(all_errs)} divergence(s) from "
              f"TEST_SPEC.md. P3 implements the spec verbatim — fix the test, not TEST_SPEC.")
        return 1
    print(f"[check-test-mirrors-spec] OK — {len(test_files)} test file(s) mirror {fr_id} in TEST_SPEC.md."
          + (f" {len(all_reviews)} item(s) need P3 reviewer sign-off." if all_reviews else ""))
    return 0


def cmd_verify_spec(args: argparse.Namespace) -> int:
    """Verify implementation complies with spec requirements (6-dimension check)."""
    from scripts.verify_spec_compliance import SpecComplianceChecker

    project = str(Path(args.project).resolve())
    print(f"\n{'='*60}\nverify-spec  project={project}\n{'='*60}")

    checker = SpecComplianceChecker(project)
    result = checker.check_all()

    print(f"\n{'─'*60}")
    print("Spec Compliance Report")
    print(f"{'─'*60}")
    print(f"  Score : {result['score']}")

    if result["passed"]:
        print("\n  PASSED:")
        for p in result["passed"]:
            print(f"    + {p}")

    if result["issues"]:
        print("\n  ISSUES:")
        for issue in result["issues"]:
            print(f"    - {issue}")
        if getattr(args, "fix", False):
            print("\n  FIX SUGGESTIONS:")
            for hint in checker.suggest_fixes(result["issues"]):
                print(f"    → {hint}")
            print("\n  [INFO] --fix shows suggestions only. Apply fixes manually.")

    return 0 if not result["issues"] else 1


def register(sub) -> None:
    """Wire the cross-artifact check subcommands onto the main subparser action.

    R49-B 站3: a command's flags now live beside its body, so adding one
    touches this file and nothing else. Moved verbatim out of
    cli/check_cmds.py's 295-line register().
    """
    # check-test-spec-consistency (P2: TEST_SPEC.md self-consistency gate)
    ctsc = sub.add_parser(
        "check-test-spec-consistency",
        help="P2: prove TEST_SPEC.md sub-assertions are self-consistent (no unsatisfiable case)",
    )
    ctsc.add_argument("--project", default=".", help="Project root (default: .)")
    ctsc.add_argument("--fr-id", dest="fr_id", default=None, help="Check only this FR (e.g. FR-03)")
    ctsc.set_defaults(func=cmd_check_test_spec_consistency)

    # check-test-mirrors-spec (P3: test faithfully implements TEST_SPEC.md)
    ctms = sub.add_parser(
        "check-test-mirrors-spec",
        help="P3: verify a RED test mirrors TEST_SPEC.md verbatim (run after the test is written)",
    )
    ctms.add_argument("--project", default=".", help="Project root (default: .)")
    ctms.add_argument("--fr-id", dest="fr_id", required=True, help="FR id (e.g. FR-01)")
    ctms.add_argument("--test-file", dest="test_files", nargs="+", default=None, help="Path(s) to the RED test file(s), relative to --project; accepts one or more paths to support per-FR splits like test_fr01_inputs.py + test_fr01_edge.py. Default: the FR's test_fr<NN>.py in the measured test root")
    ctms.set_defaults(func=cmd_check_test_mirrors_spec)

    # check-spec-alignment (P1: canonical_spec ↔ SRS front-edge coverage gate)
    csa = sub.add_parser(
        "check-spec-alignment",
        help="P1: prove SRS.md covers the canonical_spec (no dropped/invented FR); "
             "ingestion-mode only, N/A under elicitation",
    )
    csa.add_argument("--project", default=".", help="Project root (default: .)")
    csa.set_defaults(func=cmd_check_spec_alignment)

    oq = sub.add_parser("open-questions",
                        help="Exit 1 and list the SRS questions only the user can answer")
    oq.add_argument("--project", default=".")
    oq.set_defaults(func=cmd_open_questions)

    # check-property-spec (Direction B: opt-in property-declaration gate)
    cps = sub.add_parser(
        "check-property-spec",
        help="Verify TEST_SPEC `**Properties**` invariants are self-consistent and "
             "executed by a property-based test (hypothesis/fast-check); opt-in per FR",
    )
    cps.add_argument("--project", default=".", help="Project root (default: .)")
    cps.add_argument("--no-require-execution", action="store_true",
                     dest="no_require_execution",
                     help="Check invariant self-consistency only (pre-P4 usage); do not "
                          "require an executing property test yet")
    cps.set_defaults(func=cmd_check_property_spec)

    # check-artifact-consistency (P2/P3: forward-ref legality + NFR→ADR coverage)
    aci = sub.add_parser(
        "check-artifact-consistency",
        help="P2/P3: catch invented forward-reference filenames (ARCHITECTURE.md vs "
             "SAD.md), module/FR-NFR ownership drift between TRACEABILITY_MATRIX.md "
             "and SPEC_TRACKING.md, and NFRs dropped from ADR.md's traceability table",
    )
    aci.add_argument("--project", default=".", help="Project root (default: .)")
    aci.add_argument("--forward-refs-only", action="store_true",
                     dest="forward_refs_only",
                     help="Check forward references only (skip NFR→ADR coverage; "
                          "useful at P1/P2 when ADR.md does not exist yet)")
    aci.set_defaults(func=cmd_check_artifact_consistency)

    # verify-spec
    vs = sub.add_parser(
        "verify-spec",
        help="Verify implementation complies with spec requirements (6-dimension check)",
    )
    vs.add_argument("--project", default=".", help="Project root (default: .)")
    vs.add_argument("--fix", action="store_true",
                    help="Show fix suggestions for each issue (no auto-fix)")
    vs.set_defaults(func=cmd_verify_spec)
