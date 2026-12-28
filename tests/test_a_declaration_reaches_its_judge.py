"""Round 134 — what a project declares has to reach something that judges it.

Measured on taskq-cool and the corpus: the SAB's FR→module map reached no
matrix, a value SPEC.md states outside its FR/NFR sections reached no test, an
ADR's `Proposed` reached no gate, the start command SPEC.md states was only ever
run with a PYTHONPATH no user sets, and the layering contract Gate 1 enforces
was not asked again of code an exit gate's own fix rounds changed.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent

SAD = """# SAD
<!-- SAB:START -->
```yaml
version: "1.0"
fr_module_traceability:
  FR-01: [shop.api.tasks, shop.service.tasks]
  FR-02: shop.service.runner
```
<!-- SAB:END -->
"""


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


# --- 站2 -------------------------------------------------------------------

def test_the_modules_come_from_the_sab_block(tmp_path):
    from core.traceability.scanner import scan_sad_fr_modules
    from scripts.plangen.artifact_parsers import parse_sad_modules

    sad = _write(tmp_path, "02-architecture/SAD.md", SAD)
    assert scan_sad_fr_modules(sad) == {
        "FR-01": ["shop.api.tasks", "shop.service.tasks"], "FR-02": ["shop.service.runner"]}
    assert parse_sad_modules(tmp_path)["FR-02"] == {
        "module": "shop.service.runner", "file": "03-development/src/shop/service/runner.py"}


def test_a_module_that_is_a_package_names_its_real_file(tmp_path):
    from scripts.plangen.artifact_parsers import parse_sad_modules

    _write(tmp_path, "02-architecture/SAD.md", SAD.replace("shop.service.runner", "src.shop.runner"))
    _write(tmp_path, "03-development/src/shop/service/tasks/__init__.py", "")
    _write(tmp_path, "src/shop/runner.py", "")
    modules = parse_sad_modules(tmp_path)
    assert modules["FR-01"]["file"] == (
        "03-development/src/shop/api/tasks.py, 03-development/src/shop/service/tasks/__init__.py")
    assert modules["FR-02"]["file"] == "src/shop/runner.py"


def test_the_matrix_row_names_every_module(tmp_path):
    from core.traceability.overlay import render_atomic_markdown
    from scripts.build_traceability import build_traceability

    _write(tmp_path, "02-architecture/SAD.md", SAD + "\n### FR-01\n### FR-02\n")
    _write(tmp_path, "01-requirements/SRS.md", "### FR-01: a\n### FR-02: b\n")
    text = render_atomic_markdown(build_traceability(tmp_path))
    assert "shop.api.tasks, shop.service.tasks" in text
    assert "shop.service.runner" in text


def test_a_sad_without_the_map_is_read_from_its_table(tmp_path):
    from core.traceability.scanner import scan_sad_fr_modules

    sad = _write(tmp_path, "SAD.md", "| FR-03 | runner | `runner.py` |\n")
    assert scan_sad_fr_modules(sad) == {"FR-03": ["runner.py"]}


# --- 站3 -------------------------------------------------------------------

@pytest.mark.parametrize("code,blocks", [(1, True), (0, False), (-5, False), (-3, False)])
def test_a_broken_contract_is_a_reason_and_an_unrun_one_is_not(tmp_path, monkeypatch, code, blocks):
    import harness.tool_runners as runners
    from core.quality_gate.arch_constraints import broken_contract_blocking_reason

    monkeypatch.setattr(runners, "run_tool", lambda tool, root: ("\x1b[31mContracts: 0 kept, 1 broken.\x1b[0m", code))
    reason = broken_contract_blocking_reason(tmp_path)
    assert bool(reason) is blocks
    assert not blocks or ("1 broken" in reason and "\x1b" not in reason)


@pytest.mark.parametrize("gate,asked", [(1, False), (2, True), (3, True), (4, True)])
def test_every_exit_gate_asks_the_contract(tmp_path, monkeypatch, gate, asked):
    import json

    import yaml

    import core.quality_gate.arch_constraints as arch
    import core.quality_gate.gate_thresholds as thresholds
    from core.quality_gate.constitution.profile import DimensionConfig, GateConfig
    from harness.harness_bridge import GateBlockedError, GateContext, HarnessBridge

    cfg = _write(tmp_path, "cfg.yaml", yaml.dump({"gate": gate, "dimensions": [{"name": "linting", "threshold": 75}]}))
    monkeypatch.setattr(thresholds, "gate_config_path", lambda g: cfg)
    seen = []
    monkeypatch.setattr(arch, "broken_contract_blocking_reason",
                        lambda project: seen.append(project) or "layers BROKEN")
    breakdown = {"linting": {"score": 90.0, "threshold": 75.0, "score_source": "framework"}}
    for name in (f"gate{gate}_result.json", f"gate{gate}_FR-01_result.json"):
        _write(tmp_path, f".sessi-work/{name}", json.dumps({
            "overall_score": 90.0, "quality_complete": True, "open_critical_count": 0,
            "open_high_count": 0, "breakdown": breakdown}))
    _write(tmp_path, ".methodology/state.json", json.dumps({"state": "ACTIVE", "current_phase": 3}))
    ctx = GateContext(
        gate_num=gate, config=GateConfig(gate_num=gate, score_gate=80.0, max_rounds=3,
                                         dimensions=[DimensionConfig(name="linting", threshold=75.0)]),
        project_root=str(tmp_path), phase=3, fr_id="FR-01" if gate == 1 else None,
        ssi_scripts_dir="", ssi_prompts_dir="", ssi_schemas_dir="",
        work_dir=str(tmp_path / ".sessi-work"), sab_data={})
    try:
        HarnessBridge().finalize_gate(ctx)
        details = {}
    except GateBlockedError as exc:
        details = exc.details
    assert bool(seen) is asked
    assert ("arch_contract_broken" in details) is asked, details


def test_the_block_names_a_way_out():
    from core.quality_gate.block_reason import _DETAIL_REGISTRY

    assert "arch_contract_broken" in _DETAIL_REGISTRY


# --- 站4 -------------------------------------------------------------------

SPEC = """## 1. Overview
Start with `uvicorn shop.app:app`.
### FR-01: Tags
Tag a task with `tag`.
## 5. Schema
| table | columns |
|---|---|
| `tags` | `id`, `label` |
| `SHOP_DB_URL` | `sqlite:///x.db` |
## 8. Tests
`test_fr01_x` per `AC-1.1` in `SRS.md`
"""


def test_a_value_no_requirement_names_is_listed_under_its_section():
    from scripts.canonical_diff import unowned_values

    srs = "## 2. Constraints\nTable `tags` has `label`; `uvicorn shop.app:app`.\n### FR-01: Tags\n- **AC-1.1** `tag` is stored in `tags` by `id`.\n"
    assert unowned_values(SPEC, srs) == {
        "1. Overview": ["uvicorn shop.app:app"], "5. Schema": ["label"]}


def test_a_criterion_that_states_the_value_owns_it():
    from scripts.canonical_diff import unowned_values

    srs = "### FR-01: Tags\n- **AC-1.1** `tags` has `id` and `label`; `uvicorn shop.app:app` starts it.\n## 9. Glossary\n"
    assert unowned_values(SPEC, srs) == {}


def test_the_report_carries_the_list(tmp_path):
    from scripts.canonical_diff import build_diff_report

    report = build_diff_report(_write(tmp_path, "SRS.md", "### FR-01: Tags\n- **AC-1.1** x\n"),
                               _write(tmp_path, "SPEC.md", SPEC))
    assert "label" in report["unowned_values"]["5. Schema"]


# --- 站5 -------------------------------------------------------------------

@pytest.mark.parametrize("status,blocked", [
    ("### Status\nProposed. The driver waits on a licence.", True),
    ("- **Status**: Proposed (Requires Verification)", True),
    ("**Status:** Accepted", False),
    ("| Status | Proposed |", True),
    ("### Context\nStatus codes: 200.\n\n### Status\nProposed", True),
    ("### Context\nProposed by the team.\n\n### Status\nAccepted", False),
    ("### Status\nAccepted (was Proposed)", False),
])
def test_a_proposed_adr_stops_the_phase_2_exit(tmp_path, status, blocked):
    from core.quality_gate.decision_issues import decision_issue_findings

    _write(tmp_path, "02-architecture/adr/ADR.md",
           f"# Architecture Decision Records\n| ADR-004 | driver | Proposed |\n\n## ADR-004: driver\n\n{status}\n\n### Context\nx\n")
    found = decision_issue_findings(tmp_path, [], entering_phase=3)
    assert any("ADR-004" in f for f in found) is blocked, found
    assert decision_issue_findings(tmp_path, [], entering_phase=4) == []


def test_no_workflow_prompt_carries_a_testbeds_design():
    """taskq-open and omnibot-new hold ADRs whose only source is the prompt's own
    example patterns; 13 of 20 TEST_SPECs declare `shared_TASKQ_HOME`."""
    for path in sorted((REPO / ".claude/workflows").glob("*.js")):
        text = path.read_text(encoding="utf-8")
        hits = re.findall(r"stdlib-only|ThreadPoolExecutor|TASKQ_HOME|breaker\.json", text)
        assert not hits, f"{path.name}: {sorted(set(hits))}"


# --- 站6 -------------------------------------------------------------------

def test_a_stated_command_is_tested_without_pythonpath(tmp_path):
    from cli.fr_prompts.tdd import build_tdd_green_prompt, build_tdd_red_prompt

    spec = (REPO / "harness/ssi/prompts/derive_test_cases.md").read_text(encoding="utf-8")
    red = build_tdd_red_prompt("FR-01", 3, tmp_path, None, "tests/test_fr01.py", "src")
    green = build_tdd_green_prompt("FR-01", 3, tmp_path, None, "tests/test_fr01.py", "src")
    for text in (spec, red, green, (REPO / ".claude/workflows/run-all.js").read_text(encoding="utf-8")):
        assert 'launch="as_stated"' in text


def test_an_editable_install_is_measured(tmp_path, monkeypatch):
    """mutmut 2 mutates the source in place and an editable install imports that
    source: measured 28.6 with and without one. The framework refused to run and
    advised `pip install .`, whose stale copy measures 0.0."""
    import json
    import subprocess

    import core.quality_gate.mutation_enforcer as me

    _write(tmp_path, "setup.cfg", "[mutmut]\npaths_to_mutate = src\n")
    _write(tmp_path, "src/shop.py", "def f(a):\n    return a + 1\n")
    _write(tmp_path, "tests/test_shop.py", "def test_f():\n    assert True\n")
    ran = []

    def run(cmd, **kwargs):
        ran.append(cmd[:2])
        listing = json.dumps([{"name": "shop", "editable_project_location": str(tmp_path)}])
        return subprocess.CompletedProcess(cmd, 0, stdout=listing if "--editable" in cmd else "", stderr="")

    monkeypatch.setattr(me, "run_isolated", run)
    monkeypatch.setattr(me.shutil, "which", lambda _n: "/usr/bin/mutmut")
    me.compute_mutation_score(tmp_path)
    assert ["mutmut", "run"] in ran


def test_an_editable_install_leaves_no_untracked_source(tmp_path):
    from harness.git_strategy import _GITIGNORE_ENTRIES

    assert "*.egg-info/" in _GITIGNORE_ENTRIES


def test_the_installer_runs_beside_the_manifest(tmp_path):
    """pip resolves `-e .` against the working directory, not the requirements file."""
    from harness.env_repair import install_project_dependencies

    _write(tmp_path, "requirements.txt", "fastapi==0.1\n")
    _write(tmp_path, "requirements-dev.txt", "-e .\n")
    cwds = []

    def run(argv, **kwargs):
        cwds.append(kwargs.get("cwd"))
        return type("P", (), {"returncode": 0, "stdout": "", "stderr": ""})()

    assert install_project_dependencies(tmp_path, run=run).installed
    assert cwds == [str(tmp_path)] * 2


# --- 站7 -------------------------------------------------------------------

def test_the_score_says_it_is_not_release_readiness():
    source = (REPO / "scripts/generate_quality_report.py").read_text(encoding="utf-8")
    after = source.split("**Overall Score**", 1)[1][:400]
    assert "not release readiness" in after and "RELEASE_CHECKLIST.md" in after
