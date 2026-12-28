# Evaluate Dimension Protocol

Evaluate a single quality dimension using **pure tool scoring**.
`score = tool_score` for every dimension and every tier. LLM does not compute or adjust the numeric score.

---

## Execution Contract (強制，每次執行前確認)

> **這是行為紅線宣告，不可跳過。違反任一項，本步驟結果視為無效。**
>
> ❌ **禁止行為：**
> - 未執行工具指令就填寫 `tool_score`（估分 = 造假）
> - findings[] 中填入無 `file:line` 或工具輸出支撐的項目
> - 任何維度以 `tool_score: null` 提交 score 文件（工具未安裝 → 評估 SUSPENDED）
> - 用 LLM 評估結果覆蓋或調整 `score`（score 只能等於 tool_score）
>
> ✅ **每個 score 文件必須滿足：**
> - `tool_outputs`: 指向實際執行工具的輸出檔（不得為 null）
> - `tool_score`: 工具輸出計算出的 0-100 分數
> - `score`: 必須等於 `tool_score`（score.py R4 機器驗證）
> - **若工具未安裝 → 評估 SUSPENDED。禁止寫入 score 文件。修復環境後從 Step 1 重新開始。**

---

## Gate result file — required top-level shape

The Gate 2/3/4 write step ("Write `.sessi-work/gate{N}_result.json`") never said what the
document's top level has to contain, so the only statement of that shape lived in
`harness/ssi/schemas/harness_gate_result.schema.json` — which `finalize-gate` validates the
file against. A contract enforced against a writer who was never shown it is not a contract;
it is a coin flip decided by what the agent happens to volunteer. Round 26 moved the
declaration here, next to the instruction that produces the file.

`finalize-gate` REJECTS the file (`malformed_gate_result`) when a required key is missing.
Write at least this:

<!-- GATE_RESULT_SHAPE:START -->
```json
{
  "quality_complete": false,
  "breakdown": {
    "<dimension>": {
      "score": 0,
      "threshold": 0,
      "tool_output": ".sessi-work/round_1/tools/<dimension>.txt",
      "tool_evidence": "<excerpt of the tool output that yields this score>"
    }
  },
  "overall_score": null,
  "rounds_used": 1,
  "failing_dimensions": []
}
```
<!-- GATE_RESULT_SHAPE:END -->

- `quality_complete` and `breakdown` are the only REQUIRED top-level keys. Everything else
  above is optional but conventional; `overall_score: null` is the normal value because
  `finalize-gate` recomputes the composite itself.
- `breakdown` needs one entry per dimension you scored, each carrying `score` + `threshold`
  (a framework-owned dimension carries `score: null` — write the null, do not omit the key).
- Do NOT invent `open_critical_count` / `open_high_count` to satisfy the schema: they are
  optional, self-reported, and absent means zero. Write them only when you actually have
  unresolved CRITICAL/HIGH findings to declare — a non-zero value blocks the gate on purpose.
- `tests/test_gate_result_producer_parity.py` holds this block and the Gate 1 template in
  `cli/fr_prompts/gate.py` to the schema's required list, in both directions.

---

## Step 1: Run Tools

Run all tools for this dimension. Save raw output:

```bash
# Output path: .sessi-work/round_<n>/tools/<dimension>.txt
```

> **Language resolution:** the project language lives in `.methodology/state.json`
> (`language`, plus `test_runner` for js/ts — set by init-project). Use the
> command block matching it. The single source of truth for tool↔dimension
> mapping is `harness/toolchains/registry.py`; S4 cross-validation re-runs the
> SAME resolved tool, so using another language's commands gets blocked.
> JS/TS rule: tools come from the project's pinned devDependencies via
> `npx --no-install` (run `npm ci` first) — never from the network.

**Tool commands by dimension:**

### linting (Tier 1)
```bash
# python:
python3 -m ruff check . --output-format json --exit-zero 2>&1 | head -200
# javascript / typescript:
npx --no-install eslint . -f json 2>&1 | head -200
```
**Score formula:** `tool_score = max(0, 100 − violations × 2)` — ruff: count JSON
array items; eslint: sum `errorCount + warningCount` across file results.

### type_safety (Tier 1)
```bash
# python:
python3 -m pyright src/ --outputjson 2>&1 | head -200
# typescript:
npx --no-install tsc --noEmit --pretty false 2>&1; echo "tsc exit=$?"
# javascript (JSDoc types via checkJs — tsconfig.checkjs.json from init-project):
npx --no-install tsc -p tsconfig.checkjs.json --noEmit --pretty false 2>&1; echo "tsc exit=$?"
```
**Score formula:** `tool_score = max(0, 100 - errors × 5)` — pyright: parse
`summary.errorCount`; tsc: count `error TS\d+:` lines. The trailing
`echo "tsc exit=$?"` is REQUIRED — clean tsc output is empty and the evidence
validator needs the marker.

### test_coverage (Tier 1)
```bash
# python — cov target: same resolution core.quality_gate.test_suite_run
# already applies for other consumers (gate1_evidence, FrameworkEnforcer,
# PhaseTruthVerifier, advance-phase's TDD-PRECHECK) — a bare `--cov`/`--cov=.`
# measures coverage's own "." default (test files + any tmp fixtures the
# test run creates), not just source, and can under-report a project that is
# genuinely at 100% source coverage.
#
# Round 94: dropped the original 3-fallback chain. The first two variants
# (`coverage run -m pytest --cov=X && coverage json -o -`) silently collected
# no data — `coverage run` and pytest-cov's `--cov=` instrumentation conflict
# when both are active, emitting `CoverageWarning: No data was collected` while
# still returning exit code 0. The `coverage json` step then emitted `No data
# to report.` and per-FR coverage was scored as 0% (LOW_COVERAGE → COVERAGE-FIX
# → no-progress → BLOCKED). The single command below is the same form
# `core.quality_gate.test_suite_run._measure` uses internally.
#
# Round 95: the JSON report is back, as pytest-cov's own reporter rather than a
# chained `coverage json`. Round 94 left only the term table, and score.py's
# `_parse_coverage_percent` recognises exactly two schemas — coverage.py's JSON
# and istanbul's coverage-summary.json. Anything else returns None and R9,
# the ONE rule that re-derives the percentage from `tool_outputs` at write
# time, skips in silence. Measured on the same claim: with the term table, an
# agent reporting 100.0 against a true 45.0 produced no R9 issue at all; with
# the JSON, R9 fires. A rule that stops running looks exactly like a rule with
# nothing to report.
#
# It writes into `.sessi-work/` (in the framework's own _GITIGNORE_ENTRIES),
# not the project root: Round 53 is the round about the framework leaving
# files in the tree it is judging.
#
# `PYTHONPATH=.` went with the two dropped variants and is NOT restored:
# measured, it does not help the layout the framework itself ships — on
# `03-development/src` both no-PYTHONPATH and `PYTHONPATH=.` fail identically
# with ModuleNotFoundError, and only `PYTHONPATH=<src dir>` works. Where the
# package lives is the project's own pytest config's answer (pytest.ini
# `pythonpath`, conftest.py); the mechanical run gets it from
# `ProjectLayout.active_src_dir` in harness/tool_runners.py. A third statement
# of it here would be one more place for the three to disagree.
COV_TARGET=$(python3 -c "from core.quality_gate.test_suite_run import resolve_targets; print(resolve_targets('.')[1])")
python3 -m pytest --cov="$COV_TARGET" --cov-report=term-missing --cov-report=json:.sessi-work/coverage.json

# javascript / typescript (vitest):
npx --no-install vitest run --coverage --coverage.reporter=json-summary --coverage.reporter=text
# javascript / typescript (jest):
npx --no-install jest --coverage --ci --coverageReporters=json-summary --coverageReporters=text
# then read the artifact — total.lines.pct is the score:
cat coverage/coverage-summary.json
```

**Automatic CRG enrichment** (added to `test_coverage.issues` at finalize-gate):
- `get_knowledge_gaps` → severity: medium (untested critical paths detected by CRG)
- `query_graph(tests_for)` on hub functions (fan_in≥8) → severity: high (hub with no test linkage)
- `tier3_context.test_coverage.knowledge_gaps` also injected into prepare_gate prompt context
  for Gates 3/4 where `crg.tier3_guidance` or `crg.reconnaissance` is enabled.

These are **advisory findings** — they do NOT change the tool-scored coverage percentage.

> **`tool_outputs` for `test_coverage` MUST be the JSON report** the command above writes
> (`.sessi-work/coverage.json` for python, `coverage/coverage-summary.json` for JS/TS).
> score.py R9 re-derives the true percentage from that file and rejects a `tool_score` that
> disagrees with it; pointing `tool_outputs` at a terminal-table capture instead makes R9
> skip silently, which is the one thing that cannot be told apart from a passing check.

> **If the command returns 0% or fails**: evaluation is **SUSPENDED** for `test_coverage`.
> Do NOT write a score file. Fix the pytest/coverage configuration and restart from Step 1.
> (`tool_score=null` is not accepted for Tier 1 — score.py R8 will block gate scoring.)
> ("all variants" until Round 95: the fallback chain this sentence was written for was
> removed in Round 94 and the wording outlived it. There is one command.)

### test_assertion_quality (Tier 2 — framework tool: ast-assertions)

> Framework-scored: during S4 the harness runs `ast-assertions` and scores
> `100 × asserted_tests / total_tests` — a test function with NO substantive
> assertion (`assert` / `self.assertXxx` / `pytest.raises`) is "zero-assert" and
> lowers the score. Your recorded score is cross-checked; fabrication is blocked.
> The snippet below reproduces the analysis for findings (its density value is
> diagnostic only — the gate uses asserted/total).

```bash
# Assertion density & zero-assert detection via Python AST.
# No external tool needed — uses stdlib ast.
python3 -c "
import ast, sys
from pathlib import Path
test_dir = Path('tests')
zero_assert = []
total_funcs = 0
total_asserts = 0
for f in sorted(test_dir.rglob('*.py')):
    try:
        tree = ast.parse(f.read_text())
        funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith('test_')]
        total_funcs += len(funcs)
        for n in funcs:
            ca = sum(1 for s in ast.walk(n) if isinstance(s, ast.Assert))
            total_asserts += ca
            if ca == 0:
                zero_assert.append(f'{f.name}::{n.name}')
    except SyntaxError:
        pass
density = total_asserts / max(total_funcs, 1)
zr = len(zero_assert) / max(total_funcs, 1)
print(f'assertion_density={density:.2f} zero_assert_ratio={zr:.3f}')
if zero_assert:
    for z in zero_assert[:20]:
        print(f'  ZERO-ASSERT: {z}')
score = min(100, density * 25 + (1 - zr) * 50)
print(f'tool_score={score:.0f}')
"

# javascript / typescript — run the framework scanner directly (same code path
# as S4 cross-validation; counts it()/test() cases without expect()/assert):
python3 -c "from harness.tool_runners import run_tool; print(run_tool('js-assertions', '.')[0])"
```

### security (Tier 2)
```bash
# python:
python3 -m bandit -r src/ -f json --exit-zero 2>&1 | head -300
# javascript / typescript — vendored ruleset only (reproducible scores; never remote packs):
semgrep scan --config harness/toolchains/semgrep_rules/js_security.yaml --json --metrics=off --quiet 2>&1 | head -300
```
**Score formula:** `tool_score = max(0, 100 - HIGH×10 - MEDIUM×3 - LOW×1)` — bandit: count `results[]` by `issue_severity`; semgrep: by `extra.severity` (ERROR/WARNING/INFO).

### secrets_scanning (Tier 1)
```bash
gitleaks detect --source . --report-format json
python3 -m detect_secrets scan . --baseline .secrets.baseline
```

### license_compliance (Tier 1)
```bash
scancode --license --processes 2 --json-pp - src/ 2>/dev/null
```
**No `2>&1` and no `head` here, unlike the blocks above.** This dimension has no
framework-produced number behind it, so the committed `tool_output` IS the
score's only backing and the harness parses it: it must be scancode's own JSON
document, whole. scancode writes that JSON to stdout and its warnings and
`Scanning done.` summary to stderr — a file holding both parses as neither, and
`head` truncates a pretty-printed document mid-object. Put any excerpt you want
to comment on in `tool_evidence`; `tool_output` is the tool's own file.

### mutation_testing (Tier 1)

**javascript / typescript — StrykerJS** (the whole mutmut protocol below is
python-only):
```bash
# stryker.conf.json comes from init-project (json reporter is REQUIRED —
# the framework reads reports/mutation/mutation.json).
npx --no-install stryker run 2>&1 | tail -50
# Score = mutation score from the report; surviving mutants list:
python3 -c "
import json
r = json.load(open('reports/mutation/mutation.json'))
mutants = [m for f in r.get('files', {}).values() for m in f.get('mutants', [])]
killed = sum(1 for m in mutants if m['status'] in ('Killed', 'Timeout'))
print(f'mutation_score={100 * killed / max(len(mutants), 1):.1f}')
for f, d in r.get('files', {}).items():
    for m in d.get('mutants', []):
        if m['status'] == 'Survived':
            print(f\"  SURVIVED: {f}:{m.get('location', {}).get('start', {}).get('line', '?')} {m.get('mutatorName')}\")
"
```

**python — mutmut 2.x protocol (framework-owned, Bug #105):**

> **Do NOT run `mutmut run` directly.** The framework owns the mutation_testing
> path: it sets up the temp workdir, rewrites `[mutmut]` in the workdir's
> setup.cfg (Bug #41), pins the runner to `sys.executable` (Bug #91), and
> publishes the result cache to the project root so downstream consumers can
> read it. Running `mutmut run` from the project root bypasses all of this —
> on macOS Homebrew Python 3.11+ the hardcoded `python` runner fails with
> `FileNotFoundError`, leaving the cache empty and the score at 0.
>
> Call the framework command:
> ```bash
> python3 harness/harness_cli.py mutation-test-score --project .
> # or, if harness/ is the project root (single-repo layout):
> python3 harness_cli.py mutation-test-score --project .
> ```
> Output is a single line of JSON:
> ```json
> {"success": true, "score": 87.5, "message": "killed=14 survived=2 score=87.5",
>  "cache_path": "/abs/path/.mutmut-cache"}
> ```
> When the run could not produce a score at all, `score` is `null` — never `0`.
> Zero means mutmut ran and every mutant survived; null means there was nothing
> to count:
> ```json
> {"success": false, "score": null, "message": "paths_to_mutate names ['src'] which does not exist …",
>  "cache_path": "/abs/path/.mutmut-cache"}
> ```
> **The command also writes `.methodology/mutation_score.json`, and THAT file is
> the score.** The gate reads it directly and overwrites whatever
> `mutation_testing.score` you wrote with the number the framework computed
> (`framework_override: true`, same as `traceability`). Two consequences:
>
> * If the artifact is missing, a passing `mutation_testing` claim is BLOCKED —
>   the framework will not accept a number it did not compute. Run the command.
> * Do not spend turns transcribing or defending the number. Your job on this
>   dimension is to make the score go up by killing surviving mutants; the
>   survivor list is in `.methodology/mutation_survivors.json`.
>
> Still write `tool_score` and a `tool_output` file: they are the audit trail
> the gate keeps beside its own measurement. If `success` is `false`, surface
> `message` verbatim in the gate report. The framework has already recorded the
> reason in `.methodology/mutation_score.json` (`score: null` plus
> `could_not_measure`), and the gate blocks on that as an infrastructure
> failure — repair the run, do not adjust the score. Write `tool_score=0` only
> because score.py R8 rejects a null one; it is a placeholder that nothing
> reads as a measurement, so do not open a CODE-FIX round trying to raise it.
>
> The framework's `compute_mutation_score` covers all the historical workarounds
> (editable-install detection, paths_to_exclude, data-only file exclusion, cwd
> isolation via temp workdir, 60-minute timeout) — the LLM agent does NOT need
> to re-implement them.

> **Bug #105 historical context (pre-fix shell protocol, kept for reference
> only — do NOT execute):**
```bash
# mutmut was pre-verified by run-gate (tool_checks.verify_gate_tools). No install needed here.
# REQUIRED: mutmut 2.x (pip install 'mutmut<3').
# mutmut 3.x uses a trampoline mechanism incompatible with most project layouts
# (projects with src/ layout or editable installs crash or produce all exit_code=-11).

_PROJECT_ROOT=$(pwd)
```

> The pre-fix shell protocol (Bug #91 + Bug #105) was 150+ lines of workarounds
> for `mutmut 2.x` quirks (editable install, sys.path[0] contamination, data-only
> file exclusion, `python` symlink on Homebrew Python 3.11+). The framework now
> encapsulates all of this in `compute_mutation_score` — the LLM agent should
> not re-implement it. See git history (commit before this change) for the
> legacy blockquote.

> **If mutmut is somehow unavailable at execution time**: evaluation is **SUSPENDED** for
> `mutation_testing`. Do NOT write a score file with `tool_score=null` — score.py R8 will
> block gate scoring. Re-run `run-gate` which will detect the missing tool and block before
> printing the evaluation prompt. All required tools must be installed via `init-project`
> before starting the project.
>
> **objective_primary**: the mutmut kill ratio IS the authoritative score. When writing the
> score file, include `"objective_primary": true` in the JSON and make `score` equal
> `tool_score` (score.py R4 enforces this — LLM annotation cannot adjust the numeric score).
> The `llm_score` field is recorded for annotation purposes only; it does not affect gate
> scoring. score.py R8b deviation warning was removed when LLM scoring was abolished.
>
> **Score formula**: `round(killed / (killed + survived) × 100, 1)`, with ⏰ (timeout) and
> 🤔 (suspicious) counted as survived — they were not killed by tests. When **no mutants
> were produced** there is *no score* — not a 0 and not a free 100: nothing was measured,
> `_compute_mutation_score` returns `None`, and the remedy is the mutate scope or the tool
> (the `could_not_measure` paragraph above is what the gate then reads). A 0 means the
> suite killed none of the mutants it was given, and its remedy — write assertions — points
> the other way. **You do not compute this**: the framework reads the
> counts out of mutmut's sqlite cache and writes the result to
> `.methodology/mutation_score.json`. The formula is here so the number is explicable, not
> so it gets re-derived. (Do not try to parse 🎉 out of `mutmut results` — mutmut 2.x never
> prints it; that instruction was wrong from Bug #108 until Round 31.)
>
> **Equivalent mutants**: some code changes produce identical behaviour — no test can kill
> them. Do NOT chase every survived mutant as a coverage gap. Signs of equivalence:
> string literal changes in dead-code paths, constant values never read, timeout values
> passed to in-process functions. If `mutmut apply <id> && pytest` still passes, the
> mutant is equivalent. Exclude confirmed equivalent mutants from the denominator:
> `adjusted = round(killed / (killed + survived − confirmed_equivalent) × 100, 1)`.
> Use the raw score for the gate; note the adjusted score and equivalent IDs in `gaps`.

### architecture_constraints (Tier 1 — Gate 1 only, tool-scored: import-linter)

**Gate 1 scores this at weight 0.25 — a quarter of the per-FR verdict.** The
harness runs the project's declared layer contracts:
```bash
lint-imports          # reads .importlinter from the project root
```
**Score formula:** exit 0 → 100, any other exit → 0. **No `.importlinter` in the
project root → the dimension is UNSCOREABLE (None), not a pass.** A missing
config used to return exit 0, which an exit-code scorer read as a perfect 100:
a project that had never declared a layer contract collected a quarter of Gate 1
for free. Create the file before the first Gate 1, not after — a contract that
appears late was never enforced on the FRs that passed before it.

> A project without layers may legitimately have no contract. Say so by leaving
> the file absent and letting the dimension read None; do not fabricate a
> single-`forbidden` contract to turn it green.

### integration_coverage (Tier 2 — tool-scored: pytest-cov-integration / vitest-jest)

**Line coverage of the SOURCE TREE, measured while running only the integration
suite** — not the pass rate of that suite, and not the coverage of the tests
themselves:
```bash
# python:
python3 -m pytest 03-development/tests/integration --cov=03-development/src --cov-report=term-missing -q --tb=no --no-header
# javascript / typescript:
vitest run tests/integration --coverage      # or the jest equivalent
```
**Score formula:** the reported TOTAL line coverage percentage. A missing
integration suite makes pytest exit 4/5 with no coverage table → score 0, which
blocks: an agent-claimed pass for a suite that does not exist is unverifiable.

> Scope the `--cov` target at the whole source tree. Narrowing it to the handful
> of modules the integration tests happen to touch reports a high number for a
> small denominator: `--cov=<pkg>.cli` over two files can read 100 while the NFR
> asked for ≥80 across all of `src`. The measurement must answer the question the
> requirement asked.

### execute_verification_target (Tier 1 — Gates 2/3/4, tool-scored: system-verification)

**Does the project's own end-to-end verification target actually run?**
```bash
make verify-system
```
**Score formula:** exit 0 → 100, any other exit → 0. The target is the project's
declaration of what "the system works" means end to end (full suite + a CLI or
API smoke path); the harness only checks that the declaration executes cleanly.

Re-run at every phase exit, not only at Gate 2 (Round 46 站5). What the target
*contains* is the project's own statement, and the harness does not read it —
so if the SPEC requires particular steps in it (a migration round-trip, a
service smoke path), the TEST_SPEC cases bound to that NFR's acceptance
criteria are what enforce that, and they must actually pass for the
requirement to count as covered (traceability 4c, Round 117).

### architecture (Tier 3 — CRG-ONLY, framework-owned)

**Scored by the framework's OWN independent CRG run — not the LLM, not the agent.**
At finalize-gate the harness itself runs `code-review-graph build` + `postprocess`
(via `harness/crg_independent.py`) and computes `community_cohesion.score` — percent of
healthy communities. Round 113 站L: a community is healthy when `size <= 50`; that is
the whole score. Cohesion is still computed and listed (`low_cohesion`, floor
`crg_cohesion_healthy`, default 0.3; communities with `size < 5` are not listed), but
not scored — CRG counts every library call as an external edge, so it measures
library-call density. Never add calls between files to move it.
Non-product communities are excluded from scoring when the name starts with
`tests`/`test`, OR >50 % of files are under `tests/`/`.methodology/`, OR >50 % of
files match a `crg_excludes` glob (below) — test files and project tooling have no
structural dependency edges with each other and always form zero-cohesion blobs
under directory-based grouping. Whatever value you record is **overwritten** by this
framework-computed score, so do not fabricate it.

**Per-project calibration** (top-level keys in `.methodology/harness_config.json`,
committed and reproducible — beats `CRG_*` env vars):
```json
{
  "crg_cohesion_healthy": 0.2,
  "crg_excludes": [".claude/*", "*.mjs"]
}
```
- `crg_cohesion_healthy` — lower the healthy floor for small packages (≤ ~10 source
  files) where Leiden over-fragments and per-community cohesion estimates are noisy.
- `crg_excludes` — fnmatch globs over repo-relative file paths; workflow scripts and
  root driver scripts are tooling, not product code.

`code-review-graph` is a REQUIRED component (like ruff/mypy); a missing binary BLOCKS
the gate (verified at run-phase preflight — no graceful degradation).

Findings enrichment (via CRG MCP tools — does not affect the score):
```bash
# list_communities / get_community — name low-cohesion communities in findings evidence
```

**Automatic framework enrichment** (added to `architecture.issues` by `_crg_enrich_gate_findings`
at finalize-gate — visible in `.sessi-work/gate{N}_result.json`):
- `find_large_functions` (≥300 lines) → severity: medium (refactoring advisory)
- `get_hub_nodes` (fan_in≥15) → severity: high (single-point failure risk)
- `refactor_tool(dead_code)` (>10 items) → severity: medium (dead code ratio)
- `get_review_context` / `get_impact_radius` / `get_affected_flows` → `crg_review_context` /
  `crg_impact_radius` / `crg_affected_flows` fields (review context for the current gate)

These are **advisory findings only** — they enrich the evidence but do NOT change the
`community_cohesion.score`. The architecture score remains fully framework-controlled.

#### ⚠ Orchestrator Pattern False Positive (Expected CRG Score: 0)

If your project has a single hub module (`pipeline.py`, `main.py`, `app.py`, etc.)
that imports from ≥5 sub-packages, CRG Leiden algorithm will report `score = 0` because:
- The hub creates a star topology → Leiden treats the whole codebase as one large community
- `cohesion < 0.3` is expected (hub fan_out >> leaf fan_in ≤ 1)
- This is **NOT** architectural debt — it is a valid hub-and-spoke / orchestrator design

**Detection**: `list_communities` shows 1 large community (size > 50) AND
`get_hub_nodes` shows 1 node with fan_out > 8, all other nodes fan_in ≤ 2.

**Gate 3 / Gate 4 path**: there is no waiver. Round 38 removed it, and a
request is now refused at gate-prerequisite time.

Why, measured: the waiver was read by `finalize-gate` and by nothing else.
`crg-arch-check` — which CI runs on every push from Phase 3 as an absolute
floor, and which the workflow ANDs into `gate{N}Pass` — had no waiver logic,
so a granted waiver produced a local PASS and a red build, and the gate loop
then spent its rounds on a remedy that could not clear the check. The one
waiver ever granted also rested on a false premise: its evidence named
communities that existed only in a truncated 11-of-47-file CRG graph.

Two routes remain, in this order:

1. **Fix the structure.** Split an oversized community; reduce cross-package
   coupling so CRG detects sub-communities. A ~100-member community is a
   finding, not a measurement artifact.
2. **Calibrate, for a genuine false positive** (workflow tooling counted as
   product code, small-package Leiden over-fragmentation): set `crg_excludes`
   and/or `crg_cohesion_healthy` in `.methodology/harness_config.json`. That
   file is committed, so the same calibration reaches CI — which is exactly
   what a waiver never did.

The architecture **score itself** has always come from the framework
independently re-running CRG (`harness/crg_independent.py`), never from the
agent. Recording a Devil's Advocate challenge for `architecture` is still
required at Gate 4 (A3) as design documentation; it does not change the score
and it does not lift the threshold.

### readability (Tier 3 — proxy metric: radon-mi / js-mi)

```bash
# python:
python3 -m radon mi src/ -j 2>&1 | head -100
# javascript / typescript — framework tree-sitter MI (radon-compatible output):
python3 -c "from harness.tool_runners import run_tool; print(run_tool('js-mi', '.')[0])"
```
**Score formula:** `tool_score = avg(mi for all files)` — both emit `{"file": {"mi": 0-100, "rank": ...}}`. Average the `mi` values across all files.

> **Proxy caveat:** maintainability-index (MI) is an *approximation* of readability, not
> a direct measure — it weighs Halstead volume / cyclomatic complexity / LOC, which
> correlate with but do not equal human readability. It is kept as the best automatable
> signal. When there is **no analysable source file**, the harness returns *no score*
> (not 100), and S4 cross-validation blocks an agent score it cannot independently
> reproduce — a missing metric is never silently treated as a pass.

### error_handling (Tier 3 — tool-scored: ast-error-handling / js-error-handling)

**Scored by the framework, not the LLM and not CRG.** The harness scans the source
tree (`03-development/src`, `src`) and computes **file-level error-handling coverage**:
the percentage of source files (that contain code) with at least one real handler —
python: `try/except`; js/ts: `try/catch` or a promise `.catch()`. Reproduce with:
`python3 -c "from harness.tool_runners import run_tool; print(run_tool('<ast-error-handling|js-error-handling>', '.')[0])"`

`error_handling.score = round(100 × files_with_handler / total − 5 × anti_patterns, 1)`

**(v2.9) Presence is no longer automatically positive.** A handler that exists but
undermines resilience is an *anti-pattern* and deducts 5 (type-error curve):
- `except_base_exception` — catches `BaseException`, **even with `raise`** (the
  tts-new Critical: `except BaseException: self._on_failure(); raise` still miscounted
  `CancelledError`). Error-path cleanup belongs in `finally` or `except Exception` + re-raise.
- `bare_except` — bare `except:` without re-raise.
- `broad_swallow` — broad type with a `pass`/`continue` body (errors vanish).
- js/ts `empty_catch` — `catch {}` / `catch (e) {}` (comment-only body counts as empty).

Narrow-typed except-pass (e.g. `except FileNotFoundError: pass`) is deliberate and NOT
flagged. This replaces the former CRG flow `has_error_handler` path (that field does
not exist in the package). S4 cross-validation re-runs the scan independently.

- Files with no functions/classes (e.g. empty `__init__.py`) are excluded.
- Files containing `# pragma: no error-handling` are EXEMPT — excluded from the
  denominator entirely. Use for Pydantic models, data-only classes, and pure
  pass-through files with no I/O to handle. A file that contains a handler is
  scored even with the pragma.

**Fix priority**: source files performing I/O, network, database, or external-service
calls with no `try/except` anywhere in the file. For files that genuinely cannot fail
(data models, config constants), add `# pragma: no error-handling` instead of adding
pointless try/except blocks.

### documentation (Tier 3 — tool-scored: ast-docstrings / js-doc-coverage)

**Scored by the framework, not the LLM and not CRG.** The harness scans the source
tree (`03-development/src`, `src`) and computes **public-API doc coverage** —
python: docstrings on public `def`/`class` (names not starting with `_`);
js/ts: `/** JSDoc */` blocks on `export`ed declarations and public methods of
exported classes.

`documentation.score = round(100 × public_with_docstring / total_public, 1)`

This replaces the former `pydocstyle`/`interrogate` proxy (a style/existence count the
agent could satisfy with trivial one-line stubs). S4 cross-validation re-runs this AST
scan independently, so a fabricated score is blocked.

- A project with no public API (`total_public == 0`) scores 100 (nothing to document).
- `_`-prefixed (private) symbols and nested defs are excluded.

### performance (Tier 3 — tool-scored: pytest-benchmark / js-bench)

**Scored by the framework via measured latency, not radon.** The harness runs the
benchmark suite and scores real mean latencies:
```bash
# python:
python3 -m pytest 03-development/tests --benchmark-only --benchmark-disable-gc --benchmark-columns mean,max --benchmark-json=.sessi-work/benchmark_report.json --benchmark-save-data --tb no -q
# javascript / typescript — normalized tinybench contract (template from init-project):
node benchmarks/run.mjs
```
**Read the score from `.sessi-work/benchmark_report.json`, not from the table.** `benchmarks[].stats.mean` is in SECONDS. The table pytest-benchmark prints is a rendering: it gains a relative-multiplier column (`4.7578 (1.0)`) as soon as there are two benchmarks, and thousands-separates at four digits, so a number read out of it changes shape with the size of the suite. Round 50 站1 removed the framework's own table parser for this reason.

**Score formula:** start at 100; per benchmark, `mean > 3000 ms → −50`, `mean > 1000 ms → −25`, otherwise no penalty. When the SRS declares typed latency `targets` (Round 115 站8), the framework judges each one — against the benchmark named after the AC's declared test (raw rounds), else the declared test's own pass — and a measured violation sets this dimension to 0; the result records each target's basis. **No benchmarks** (pytest exit 5 / missing `benchmarks/run.mjs`) → score is *None* (dimension not yet applicable — not a free 100). S4 cross-validation re-runs this independently, so a fabricated score is blocked.

> python: add `pytest-benchmark` micro-benchmarks (functions taking the `benchmark`
> fixture). js/ts: register cases in `benchmarks/run.mjs` (tinybench) — its output
> contract is `{"benchmarks": [{"name", "mean_ms"}]}`.

### adversarial_review (Tier 2 — Gate 3 only, framework-owned)

**Do NOT write a score file for this dimension.** Like `traceability`/`architecture`,
the framework computes it (`core/quality_gate/bug_hunt_verifier.py` over
`.methodology/bug_hunt_report.json`) and overrides whatever the breakdown contains.

Before finalizing Gate 3, run the adversarial bug hunt (protocol:
`harness/ssi/prompts/hunt_bugs.md`):
```bash
python harness_cli.py bug-hunt-targets --project .   # CRG hubs + mutation survivors + integration gaps
# run the hunt with a DIFFERENT model → writes .methodology/bug_hunt_report.json
```
Then resolve every confirmed **critical/high** finding — `resolved` (a `fix_commit` on
HEAD's history whose own diff changes the finding's file AND its `repro_test`, the repro
under the test directory the framework's suite runs) or `refuted` (with `refute_evidence`
that two independent verifiers upheld, recorded by `adjudicate-bug-hunt`;
`bug-hunt-pending` lists what still blocks). Score is **100**
only when none remain open; otherwise **0 / BLOCK**. Medium/low and unconfirmed
findings never block. Statically-determinable bugs are already caught by the
preflight battery and `error_handling` — hunters target semantic/concurrency bugs.

---

## Step 2: Compute Score and Gather Findings

**`score = tool_score` for every dimension. LLM does not compute or adjust the numeric score.**

1. Apply the scoring formula from Step 1 to the tool output → `tool_score`
2. Extract findings directly from tool violations / output lines
3. (Optional) Query CRG for structural context to enrich findings *descriptions* — CRG data may not change the score

### Tier 1/2: parse tool output directly

Score = formula from Step 1. Findings = each tool violation becomes one finding entry.

### Tier 3: CRG-scored dimensions vs tool-scored dimensions

**CRG-ONLY dimension** (architecture):
- Score comes from the framework's OWN independent CRG run (`harness/crg_independent.py`
  at finalize) → `community_cohesion.score`. It OVERWRITES any agent-recorded value.
- LLM does NOT compute or adjust the numeric score for this dimension
- `code-review-graph` is a required component; missing → gate BLOCKED (no degradation)

**Tool-scored Tier 3 dimensions** (readability, documentation, performance, error_handling):
- `error_handling` → `ast-error-handling` (file-level try/except coverage, framework AST)
- `documentation` → `ast-docstrings` (public-API docstring coverage, framework AST)
- `readability` → `radon-mi` (maintainability-index *proxy*; no analysable file → no score, not 100)
- `performance` → `pytest-benchmark` (measured benchmark latency; no benchmark tests → no score, not 100)
- Score = formula from Step 1 tool output
- Optionally query CRG (`get_minimal_context_tool`) to enrich finding descriptions
- CRG data enriches findings but does not change the score

> **NFR-backed dimensions (SAB)**: when the project's SAB maps an NFR to a dimension —
> `performance` / `security` / `readability`(maintainability) / `error_handling`(reliability) /
> `test_assertion_quality`(testability) — that dimension carries a `gate_score_overrides`
> threshold *floor* (raised, never lowered, not waivable). Treat NFR-mapped dimensions as
> non-negotiable: clear at least the floor. NFR types `deployability`/`scalability`/`usability`
> have no scoring tool → advisory-only (human review, not gated).

**For all Tier 3 dimensions**, first check CRG is available:
```bash
cat .sessi-work/crg_status.json
# {"available": true, ...}  — required; if available: false, BLOCK (CRG is mandatory)
```

CRG tool → finding mapping (for annotation context):

| Dimension | CRG tool | Finding context |
|-----------|----------|----------------|
| `architecture` | `get_hub_nodes`, `list_communities`, `get_community` | Name hub nodes / low-cohesion communities in findings evidence |
| `readability` | `find_large_functions`, `get_hub_nodes` | Cite function name + LOC + fan_in |
| `performance` | `get_hub_nodes`, `list_flows` | Cite hot-path depth + hub fan_in |
| `error_handling` | `get_affected_flows`, `semantic_search_nodes "except"` | Cite flow name + missing handler step |
| `documentation` | `get_hub_nodes`, `get_wiki_page` | Undocumented hub nodes = highest-priority gaps |

---

## Step 3: Write Score File

Save to `.sessi-work/round_<n>/scores/<dimension>.json`:

```json
{
  "dimension": "<name>",
  "round": <n>,
  "tool_score": <0-100>,
  "score": <equals tool_score>,
  "tool_outputs": "<path to raw tool output file>",
  "findings": [
    {
      "file": "<path|null>",
      "line": <int|null>,
      "severity": "critical|high|medium|low|info",
      "message": "<description>",
      "evidence": "<tool output excerpt or file:line>"
    }
  ],
  "gaps": ["<gap 1>", "<gap 2>"]
}
```

**Required fields (R1 enforced by score.py):** `dimension`, `round`, `tool_score`, `score`, `tool_outputs`. Missing any → `ScoreProtocolError` raised, gate score cannot be computed.

**Field contract:**
- `tool_score: null` → **REJECTED** by score.py R8 for **all** tiers. If tool is unavailable, evaluation is SUSPENDED — fix the tool environment, then re-evaluate.
- `score` → MUST equal `tool_score` (R4 auto-fixed and machine-enforced)
- `findings[].evidence` → MUST be non-empty for every finding (R5 enforced)

**Optional annotation fields** (not used in scoring, kept for human review):
- `llm_score`, `llm_tier`, `llm_provider` — may be included as annotations; score.py ignores them for scoring

**Severity canonicalization:** the registry requires one of `critical|high|medium|low|info`.
Map legacy tool outputs as: `error/critical → critical`, `warning → medium`, `info/note → info`,
known CVE high severities → `high`.

---

## Step 4: Register Findings in the Issue Registry

**Every finding from Step 3 MUST be written to the persistent issue registry.**
This is what makes the tool issue-driven (not score-driven): issues persist across rounds
until explicitly `fixed`, `deferred` (with reason), or `wontfix` (with reason).

For each finding in the score file:

```bash
# Write the finding to a temp JSON file with the exact keys: severity, message, file, line, evidence
echo '{"severity":"high","message":"...","file":"src/foo.py","line":42,"evidence":"..."}' \
  > /tmp/finding.json

python3 scripts/issue_tracker.py add \
  .sessi-work/issue_registry.json \
  <dimension> \
  <round_num> \
  /tmp/finding.json
```

Or equivalently, batch via a small loop over the `findings[]` array in `<dimension>.json`.

**Idempotency guarantee:** the registry hashes `(dimension, file, line, message[:80])` into a
deterministic ID, so repeating the same finding in round 2 updates `last_seen_round` rather than
duplicating the entry.

After Step 4 completes for all dimensions, print a registry summary:

```bash
python3 scripts/issue_tracker.py summary .sessi-work/issue_registry.json
```

The `open_critical` / `open_high` / `open_medium` counts feed directly into
`score.py` and the Step 3e early-stop decision in `SKILL.md`.

---

## Anti-Bias Rules (All Tiers)

1. `score = tool_score` — LLM cannot adjust the numeric score, no exceptions
2. Every finding needs `evidence` field — no bare assertions
3. If tool is missing or gives no output → evaluation **SUSPENDED** for this dimension, **all tiers**. Do not write score file. Fix the tool environment and restart from Step 1. (score.py R8 enforces this at machine level.)
4. Δ > 10 from previous round requires tool evidence or ≥ 3 lines of git diff
5. Trust the tool output — findings descriptions may be enriched with CRG context, but the score is the tool score
