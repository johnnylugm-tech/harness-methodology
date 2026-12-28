"""Deterministic lifecycle gate for specification decisions deferred past P1.

An identifier ending in ``-deferred`` is an explicit statement that the
canonical requirement is not yet settled.  P2 must register it in the SAB and
either resolve it to durable evidence or explicitly assign a later blocking
phase.  This prevents an implementation agent from silently making an
architecture decision merely because prose was carried forward.
"""

from __future__ import annotations

import re
from pathlib import Path

from core.quality_gate.content_ref import record_line, ref_file
from core.utils.project_layout import ProjectLayout

#: The whole id as written. ASCII: a Chinese character ends an id, as a space does.
_DEFERRED_ID = re.compile(r"\b(N?FR-\d+-deferred(?:-\w+)*)\b", re.IGNORECASE | re.ASCII)


def _deferred_lines(project: "str | Path") -> "dict[str, list[str]]":
    """{deferred id: the SRS.md lines that name it}.

    Round 135. The ids and their lines were found by two patterns that ended an
    id differently, so `FR-01-deferred-note` had an id and no line: IndexError.
    """
    path = ProjectLayout(Path(project)).srs_path
    found: dict[str, list[str]] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            for issue_id in {m.upper() for m in _DEFERRED_ID.findall(line)}:
                found.setdefault(issue_id, []).append(line.strip())
    return found


def deferred_ids_from_srs(project: str | Path) -> set[str]:
    return set(_deferred_lines(project))


def unanswered_questions(project: "str | Path") -> list[tuple[str, str]]:
    """(id, the SRS line that asks it) for every deferred id SRS.md does not answer.

    Round 132 站7. SRS §7 listed the SPEC's contradictions in Phase 1 and no
    step put them to the user: taskq-cool stopped for one at the Phase 2 exit
    and for another at the Phase 3 exit, and its Phase 2 was redone in between.
    The answer is a line in SRS.md reading `<id>: resolved — <answer>`.
    """
    project = Path(project).resolve()
    ref = str(ProjectLayout(project).srs_path.relative_to(project))
    asked: list[tuple[str, str]] = []
    for issue_id, hits in sorted(_deferred_lines(project).items()):
        if record_line(project, ref, issue_id, ("resolved",)) is not None:
            continue
        written = next(m for m in _DEFERRED_ID.findall(hits[0]) if m.upper() == issue_id)
        asked.append((written, next((ln for ln in hits if re.search(r":\W*open\b", ln, re.I)), hits[0])))
    return asked


def decision_issue_findings(
    project: str | Path, issues: list | None, *, entering_phase: int,
) -> list[str]:
    """Return every malformed, unregistered, or currently-blocking issue."""
    project = Path(project)
    declared = deferred_ids_from_srs(project)
    rows = issues if isinstance(issues, list) else []
    findings: list[str] = []
    by_id: dict[str, dict] = {}
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            findings.append(f"decision_issues[{index}] must be a mapping")
            continue
        issue_id = str(row.get("id") or "").upper()
        if not issue_id:
            findings.append(f"decision_issues[{index}] has no id")
            continue
        if issue_id in by_id:
            findings.append(f"decision issue {issue_id} is declared more than once")
            continue
        by_id[issue_id] = row

    for issue_id in sorted(declared - set(by_id)):
        findings.append(
            f"{issue_id} appears in SRS.md but has no decision_issues lifecycle entry"
        )

    # Round 113 站9: a TEST_SPEC case whose Inputs name a deferred id is a
    # test Phase 3 must write against that decision — taskq-sol has 12 such
    # cases over 6 ids, each `precondition="… from ADR (SRS §7 FR-xx-deferred)"`.
    for issue_id, cases in sorted(_test_spec_dependencies(project).items()):
        row = by_id.get(issue_id)
        if row is None:
            if issue_id in declared:
                continue  # already named above as unregistered
            findings.append(
                f"{issue_id} is a precondition of TEST_SPEC case(s) {', '.join(cases)} "
                "but has no decision_issues lifecycle entry"
            )
        elif str(row.get("status") or "").lower() != "resolved" and entering_phase >= 3:
            findings.append(
                f"TEST_SPEC case(s) {', '.join(cases)} depend on {issue_id}, which is "
                f"still open — Phase 3 would have to invent the decision to write them"
            )

    for issue_id, row in sorted(by_id.items()):
        status = str(row.get("status") or "").lower()
        if status not in {"open", "resolved"}:
            findings.append(f"{issue_id} status must be open or resolved")
            continue
        if status == "resolved":
            reason = _resolution_defect(project, issue_id, row)
            if reason:
                findings.append(reason)
            continue
        findings.extend(due_open_decision_findings([row], entering_phase=entering_phase))
    if entering_phase == 3:
        findings.extend(proposed_adr_findings(project))
    return findings


_ADR_HEADING = re.compile(r"^#{2,4}\s+(ADR-\d+)\b.*$", re.MULTILINE | re.IGNORECASE)
_ADR_STATUS = re.compile(r"^\W*Status\b(?=[^\w\n]*(?:[:*|—–-]|\n))\W*?(\w+)", re.MULTILINE | re.IGNORECASE)


def proposed_adr_findings(project: "str | Path") -> list[str]:
    """ADRs still `Proposed`: decisions Phase 3 would build before they are made.

    Round 134 站5. Nothing read the status. taskq-cool's PostgreSQL driver
    waited "on licence verification" through Phase 8 and shipped no driver.
    """
    path = ProjectLayout(Path(project)).adr_path
    if not path.is_file():
        return []
    text = re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8", errors="replace"), flags=re.DOTALL)
    parts = _ADR_HEADING.split(text)
    return [
        f"{adr} is still Proposed — settle what it rests on and record it as "
        "Accepted with the evidence, or get the user's decision"
        for adr, body in zip(parts[1::2], parts[2::2])
        if (m := _ADR_STATUS.search(body)) and m[1].lower() == "proposed"
    ]


def due_open_decision_findings(issues: list | None, *, entering_phase: int) -> list[str]:
    """Open rows whose own deadline has arrived — the question for every boundary.

    Round 113 站9. `decision_issue_findings` is asked once, at the P2 exit; an
    open row with `blocks_phase: 5` was never asked again. This is the part of
    it that holds at any boundary: only each row's declared deadline. Whether
    every SRS id is registered stays a P2-exit question, so a project that
    closed Phase 2 before this gate existed is not judged by it a second time.
    """
    findings: list[str] = []
    for row in issues if isinstance(issues, list) else []:
        if not isinstance(row, dict) or str(row.get("status") or "").lower() != "open":
            continue
        issue_id = str(row.get("id") or "").upper()
        blocks = row.get("blocks_phase")
        if not isinstance(blocks, int) or blocks < 2 or blocks > 9:
            findings.append(f"{issue_id} open issue needs integer blocks_phase 2..9")
        elif blocks <= entering_phase:
            findings.append(
                f"{issue_id} remains open and blocks entry to Phase {entering_phase}"
            )
    return findings


def _resolution_defect(project: Path, issue_id: str, row: dict) -> "str | None":
    """Why a `resolved` row's evidence does not close it, or None.

    Round 113 站9. 91fd4ba9 accepted any reference to a file that exists, and
    taskq-sol's ADR.md exists while saying "remain unresolved" of the very
    decisions it would be cited for. The evidence is the RECORD: a line
    reading `<id>: resolved — <decision>`.

    Round 114 站3: found by content in the file the ref names (`path`, or
    `path:N` with N ignored). Pinning the line number added nothing to that
    check but a way for an edit above the record to break it — taskq-open
    re-pinned four refs by hand (55415df) after one inserted line.
    """
    ref = str(row.get("resolution_ref") or "").strip()
    if not ref:
        return f"{issue_id} is resolved but has no resolution_ref"
    if ref_file(project, ref) is None:
        return f"{issue_id} resolution_ref does not resolve: {ref} is not a file in this project"
    if record_line(project, ref, issue_id, ("resolved",)) is None:
        return (f"{issue_id} resolution_ref does not resolve: {ref} has no unambiguous "
                f"`{issue_id}: resolved — <decision>` record outside examples/comments")
    return None


def _test_spec_dependencies(project: Path) -> "dict[str, list[str]]":
    """{deferred id: [FR#case, …]} for every TEST_SPEC case whose Inputs name it."""
    path = ProjectLayout(project).test_spec_path
    if not path.is_file():
        return {}
    from core.quality_gate.parsers.spec_assertion_parser import SpecAssertionParser

    try:
        parsed = SpecAssertionParser.parse(
            path.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return {}  # a malformed table is check-test-spec-consistency's finding
    deps: dict[str, list[str]] = {}
    for fr_id, (cases, _assertions) in parsed.items():
        for case in cases:
            for value in case.inputs.values():
                for issue_id in {m.upper() for m in _DEFERRED_ID.findall(value)}:
                    deps.setdefault(issue_id, []).append(f"{fr_id}#{case.case_id}")
    return deps
