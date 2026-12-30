# Configuration Reference

**The one home for tunables is `<project>/.methodology/harness_config.json`.**
Every default equals the behavior the framework ships with — an absent or
empty config changes nothing. Unknown keys and out-of-range values print a
one-line WARN and fall back to the default (never crash, never silently
no-op). `tests/test_configuration_doc.py` fails the build if a registry key
is added without a row here, or an env var is read without appearing in the
table below.

The values in the example below are illustrative **overrides**, not the
defaults — every default is in the tables that follow, and
`tests/test_configuration_doc.py` compares those tables against the registry
that decides them.

```json
{
  "version": 1,
  "features": {
    "cross_artifact_live_cov": false
  },
  "values": {
    "drift_threshold": 85.0,
    "timeouts": {"mutation": 7200},
    "step_max_turns": {"GATE1": 90}
  },
  "crg_cohesion_healthy": 0.2,
  "crg_excludes": [".claude/*", "*.mjs"]
}
```

## `features` — boolean switches

| Key | Default | Effect |
|---|---|---|
| `cross_artifact_live_cov` | `false` | finalize-gate cross-artifact check re-runs live `pytest --cov` (up to ~120s) instead of reusing `.coverage` data. The `HARNESS_CROSS_ARTIFACT_COV` env var overrides this per invocation. |
| `security_design` | **`true`** | Enables `core.quality_gate.security_design`'s structural completeness check of SAD.md §6 (STRIDE-lite threat model — see §6 below). **The one deliberate exception to "default = pre-existing behavior"** (Round 10 gap-analysis response). This flag is a mechanism kill-switch for emergency rollback, not a per-project opt-out — a project with no real attack surface should declare `applicability: none` + a justification *inside* the SEC block instead of disabling the flag, keeping the structural discipline (an honest, reviewed statement) rather than silently opting out. |

Neither key above is a gate dimension. No key in this file is: Round 60 站2
retired the three that were (`mutation_testing`, `crg_architecture`,
`phase4_llm_review`) — see below. `security_design` is a decidable
preflight/CLI structural check, not a scored dimension (see §6).

### No dimension can be switched off (Round 60 站2)

`mutation_testing`, `crg_architecture` and `phase4_llm_review` each removed a
dimension from the gate's list. They are **retired**
(`core/harness_config.py::RETIRED_FEATURES`), and a config that still sets one
to `false` is refused by `run-gate` with exit 39 — silently ignoring the key
would leave a project believing a dimension was excluded while the gate scored
it.

Removing a dimension raised the composite (the mean is taken over what was
scored) and the file that removed it is committed by the project being judged.
Round 39 站2 made the switch visible; visibility was not the problem. A
dimension is measured, or the gate blocks and the run routes to repair — a
tool that cannot run here is an INFRA fact with a repair route (Round 32 站4),
not a scoring exemption.

To restore a project that carried one of these keys: remove it, and let the
dimension be scored. If its tool genuinely cannot finish in this environment,
that is a budget problem to fix (`core/quality_gate/mutmut_scope.py`'s
`scope_layers`, the Round 31 站3 cache resume, the Round 30 站5 wall-clock
budget), not a dimension to drop.

## `values` — tunable parameters

Precedence everywhere: **per-FR `fr_config` (quality_manifest.json) >
explicit CLI flag > `values` > built-in default.** (`fr_config` outranking
an explicit CLI flag is long-standing run-fr-step behavior, locked by
`tests/test_fr_cmds_values_wiring.py`.)

| Key | Default | Consumed by |
|---|---|---|
| `drift_threshold` | `85.0` | M2 drift ensemble score floor (0–100]; every production `PhaseHooks` construction (pre-commit-check, run-phase, finalize-gate, adapter). |
| `max_fix_rounds` | `3` | run-fr-step CODE-FIX/GATE1 retry budget. |
| `permission_mode` | `"bypassPermissions"` | permission mode for spawned sub-agents (every FR step). |
| `timeouts` | `{}` | per-key overlay onto `STALL_TIMEOUTS` (`subprocess`, `env_check`, `task_default`, `task_dev`, `fr_step`, `mutation`, `state_alert_min`, `gitleaks`); unknown keys WARN and are ignored. |
| `step_max_turns` | `{}` | per-step overlay onto run-fr-step's `_STEP_MAX_TURNS` (`TDD-RED`, `TDD-GREEN`, `TDD-IMPROVE`, `GATE1`, `GATE1-DELTA`, `CODE-FIX`, `TEST-FIX`, `INFRA-FIX`, `LINT-FIX`, `COVERAGE-FIX`); unknown steps WARN. |
| `phase_truth_threshold` | `90.0` | HR-11 Phase Truth score floor (migrated from enforcement.json `hr_overrides.HR-11_phase_truth_threshold`, which still works as a legacy fallback with a migration nudge). |
| `phase_truth_pytest_timeout` | `300` | Phase Truth pytest cap in seconds, floor 30 (migrated from enforcement.json `phase_truth.pytest_timeout_seconds`, same legacy fallback). |
| `gate_evidence_max_bytes` | `1048576` | Round 45 站1 per-file ceiling for copying a dimension's cited `tool_output` into `.methodology/gate_evidence/gate{N}/` at finalize time, so the verdict's citations survive the gitignored `.sessi-work/`. Over the ceiling the citation is left pointing at the original and a `gate:evidence-too-large` row lands in the degradation ledger. Sized from measurement: the largest cited evidence across five projects was 19,994 bytes. |
| `checker_enforcement` | `{}` | Round 12 站3c per-checker enforcement overlay, e.g. `{"spec_unsatisfiable": "block"}`; values `block`/`warn`. Graduation policy: checkers consulting `get_checker_enforcement` ship at `warn` and are promoted to `block` only after one E2E run with zero false kills (the R5 unsatisfiable-tightening incident is why). Existing hard-coded-block checkers do not consult this overlay — it cannot weaken them. Current participants: `spec_unsatisfiable` (check-test-mirrors-spec). |

## Top-level CRG calibration

| Key | Default | Effect |
|---|---|---|
| `crg_cohesion_healthy` | unset (scorer default 0.3) | floor below which a community is LISTED as low cohesion, float in (0, 1]. Round 113: cohesion is reported, not scored — this moves the list, not the architecture score. |
| `crg_excludes` | `[]` | fnmatch globs over repo-relative paths; a matched file is not scored for architecture. |

**These two keys are the only way to adjust the architecture dimension**
(Round 38). A Devil's-Advocate waiver used to zero its threshold; it was read
by `finalize_gate` and by nothing else, while `crg-arch-check` — CI's enforcer
on every push from phase 3 — had no waiver logic, so a granted waiver bought a
local PASS and a red build. `harness_config.json` is committed, so a
calibration written here applies to CI, to the local gates, and to
`crg-arch-check` alike.

What they cannot do: raise the size cap. Round 138: `architecture` is scored per
source file (more than 50 graph nodes is oversized). The cap is
`COMMUNITY_OVERSIZED`, deliberately not calibratable, and the floor (80) lives in
`harness/gate_configs/*.yaml`. A generated or tooling file is excluded by listing
it in `crg_excludes`; `crg_cohesion_healthy` only changes which communities are
listed as low cohesion.

Round 40 站3 made that paragraph true. It was written in Round 38 while
`crg_analysis.py` still read all three of the constants behind those numbers —
`COHESION_HEALTHY`, `COMMUNITY_OVERSIZED`, `COMMUNITY_MIN_SIZE` — from
`CRG_*` environment variables, so `CRG_COMMUNITY_OVERSIZED=1000` in a shell
profile turned a 97-member god community into a healthy one, in CI as easily
as locally. The env layer is gone and
`tests/test_gate_knobs_are_not_ambient.py` keeps it gone.

## Security Design (SAD.md §6 — threat-model-as-code)

Gated by `features.security_design` (default `true`). `core.quality_gate.
security_design.check_security_design()` decidably validates a `<!-- SEC:
START/END -->` YAML block in SAD.md §6 — no keyword-density scoring (that
approach was proven to false-positive-fail honest tool-type projects; see
Bug #35 and `ConstitutionProfile`'s P1/P3/P4 security-dimension removal).
Canonical template: `core.quality_gate.security_design.
render_canonical_security_template()` — never hand-write the YAML.

`applicability: none` + a `justification` (≥20 chars) is a fully valid,
honest declaration for projects with no real attack surface — it passes
every rule from R4 onward. `applicability: full` requires ≥1
`trust_boundaries` entry and ≥1 `threats` entry per boundary; each threat
declares a STRIDE `category`, `owner_module` (must be declared in the SAD
§5 SAB block), an optional `nfr` (must exist in SRS.md), and a
`verified_by` test name. Every SAB NFR typed `security` must be referenced
by ≥1 threat's `nfr`. From Phase 5, every `verified_by` name must exist in
the test suite (structural existence, not content evaluation). Threats
also seed `bug-hunt-targets`' `threat_model` source and force NP test
patterns in `derive_test_cases.md` regardless of SRS keywords (Step 1c).

## Other per-project configuration (different files, on purpose)

- **`state.json`** `language` / `test_runner`: operational identity set once
  by `init-project` — lives with the FSM state, not hand-tuned.
- **`quality_manifest.json` `fr_config`**: per-FR overrides
  (`timeout`, `max_fix_rounds`, `code_fix_max_turns`) — scoped to one FR,
  reviewed with the manifest; global defaults for the same knobs live in
  `values`.
- **`enforcement.json`**: mostly legacy. Its `hr_overrides`/`phase_truth`
  keys migrated to `values.phase_truth_*` (old location still honored as a
  fallback); the `constitution` key remains a live override layer for the
  on-demand constitution profile (`core/quality_gate/constitution/profile.py::load_profile`).
  doctor WARNs on any other key in the file.

## Environment variables

Per-invocation switches stay env vars (they differ run-to-run); persistent
per-project policy belongs in `values`/`features`. Every env var the
framework reads is registered here — `tests/test_configuration_doc.py`
scans the source and fails on unregistered additions.

| Variable | Kind | Effect |
|---|---|---|
| `HARNESS_NO_GIT` | harness | Skip git commit/push side effects for this invocation (advance-phase, FR steps, git strategy). |
| `HARNESS_CROSS_ARTIFACT_COV` | harness | `"1"` forces live `pytest --cov` in the cross-artifact check for this invocation; any other set value forces it off; unset defers to `features.cross_artifact_live_cov`. |
| `HARNESS_TOOLS_DIR` | harness | Where isolated tool environments (semgrep) are built, one venv per tool; default `$XDG_CACHE_HOME/harness-tools`. Set it to keep CI's tool venvs in a cached directory or to point a test at a scratch one. |
| `XDG_CACHE_HOME` | system | Read only to place the default `HARNESS_TOOLS_DIR` (`~/.cache` when unset). |
| `CRG_METRICS_PATH` | harness | Override the CRG metrics JSON path read by the SSI scorer. |
| `CRG_RISK_DEEP` | harness | CRG recon: risk score at or above which deep analysis is mandatory. |
| `CRG_RISK_FAST` | harness | CRG recon: risk score below which a fast scan is allowed. |
| `CRG_DEAD_CODE_RATIO` | harness | CRG recon: dead/total ratio above which a finding escalates low→medium. |
| `CRG_HUB_CRIT_FANIN` | harness | CRG recon: fan-in at or above which an untested hub is critical severity. |
| `CRG_HUB_HIGH_FANIN` | harness | CRG recon: fan-in at or above which an untested hub is high severity. |
| `CRG_FLOW_GOOD_PCT` | harness | CRG recon: percentage of flows with error handlers that counts as healthy. |
| `TASK_SIZE_THRESHOLD` | harness | reviewer_router: review-task size in chars above which the task is decomposed. |
| `SUBTASK_MAX_SIZE` | harness | reviewer_router: max chars per sub-task when decomposing (paragraph split). |
| `MAX_CONTEXT_LINES` | harness | reviewer_router: approved-summary lines injected as context into a sub-task. |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | external | Standard OpenTelemetry exporter endpoint (observability). |
| `OTEL_EXPORTER` | external | OpenTelemetry exporter selector (observability). |
| `VIRTUAL_ENV` | system | Read to locate the active interpreter's tooling during env checks. |
| `USER` | system | Default operator id for kill-switch audit logging. |
| `CI` | system | When set, `run-phase` skips the spawn-substrate preflight probe (Round 29) — CI never dispatches an interactive per-FR loop, so there is no sub-agent substrate to validate, and the probe (which requires the `claude` CLI) can only ever fail there. |
| `GITHUB_ACTIONS` | system | Same effect as `CI` above — GitHub Actions sets this even when the generic `CI` var is absent. |

### Variables the framework EXPORTS

Round 68 站2. The registry above covered every variable the framework
**reads**. It covered none of the eight the framework **writes** into a
subprocess environment, and a variable exported into a project's own test
process is as much a public interface as one consumed from the operator's
shell: a project's acceptance suite read `PYTEST_DISABLE_PLUGIN_AUTOLOAD` as
"you are the mutation baseline" — a proposition it does not state — because
nothing said what it did mean or offered anything that did.
`tests/test_mutation_baseline_sentinel.py` scans for `env["NAME"] = …` in the
production packages and fails on an unregistered addition, the same shape as
the read scan.

| Variable | Written by | Meaning for the process that receives it |
|---|---|---|
| `HARNESS_MUTATION_BASELINE` | `mutation_enforcer._mutmut_subprocess_env` | `"1"` means this pytest run is the mutation baseline or a mutant evaluation. A test that cannot be in the mutant-killing set (it shells out to a nested pytest, or re-runs the whole suite through `make`) may key on this; nothing else may, and it is not a licence to skip. |
| `PYTEST_DISABLE_PLUGIN_AUTOLOAD` | `mutation_enforcer._mutmut_subprocess_env` | `"1"` — pytest entry-point plugins are not auto-loaded for the mutation run (Bug #142 default-deny). Core pytest plugins are unaffected; demand expressed as a flag in the `[mutmut] runner` is re-enabled via `PYTEST_ADDOPTS`. **A fixture-only plugin has no flag to express demand with**, so its fixtures are unavailable here — that is the sandbox working, not a project defect. |
| `PYTEST_ADDOPTS` | `mutation_enforcer._mutmut_subprocess_env` | `-p <name>` re-enabling exactly the plugins the resolved runner asked for; prepended by pytest to every invocation including mutmut's internal ones. |
| `HARNESS_REACH_RUNNERS` | `quality_gate.verify_system_reach` | Sidecar handshake: which runners the reach probe expects to observe. |
| `HARNESS_REACH_SIDECAR` | `quality_gate.verify_system_reach` | Path the reach sidecar writes its observation to. |
| `COVERAGE_FILE` | `quality_gate.verify_system_reach` | Where coverage data for the reach measurement lands, so it does not collide with the project's own `.coverage`. |
| `COVERAGE_PROCESS_START` | `quality_gate.verify_system_reach` | Enables coverage in subprocesses the verification target spawns — the delivered entry point runs in one. |
| `PYTHONPATH` | `harness.tool_runners`, `scripts.check_fr_full` | The canonical source root (`03-development/src`) prepended so a tool run from the project root can import the delivered package. |
| `PATH` | `core.agent_spawner`, `core.utils.venv_env` | The project venv's `bin` prepended, so a spawned tool resolves the project's interpreter rather than the operator's. |
| `METHODOLOGY_CONSTITUTION_PROFILE` | harness | JSON string overriding the on-demand constitution profile. The name reaching `os.environ.get` is a module constant, not a literal at the call site, so the AST scan cannot see it and this row is hand-written. Round 40 站3 closed the neighbouring hole — a name passed through a one-line helper — by deriving the helpers rather than listing them; this remaining shape is a genuine limit, not a licence to hand-register whatever the scan misses. |

**Not in this table, on purpose:** `COHESION_HEALTHY`, `COMMUNITY_OVERSIZED`
and `COMMUNITY_MIN_SIZE` in `harness/ssi/scripts/crg_analysis.py`. They were
`CRG_*` env vars until Round 40 站3; they are the three constants that decide
the framework-owned `architecture_score`, so they belong in the anti-backdoor
list below rather than here. `tests/test_gate_knobs_are_not_ambient.py` fails
if an env layer comes back.

## Deliberately NOT configurable (anti-backdoor)

Values that guard gate integrity must not become knobs — a configurable
floor is a backdoor. This list is policy, enforced by review:

- Gate 1 per-FR coverage floor (100% of the FR's owned source).
- The CRG constants: `COMMUNITY_OVERSIZED` decides `architecture_score`;
  `COHESION_HEALTHY` and `COMMUNITY_MIN_SIZE` decide what the report lists as
  low cohesion (Round 113 站L — cohesion is reported, not scored). Round 40
  站3: the floor's one sanctioned per-project route is `crg_cohesion_healthy`
  above, which is committed and therefore applies to CI too.
- Milestone entry-gate evidence requirements (`_MILESTONE_ENTRY_GATES`).
- Ghost-detection / dispatch diff-budget heuristics (`agent_spawner`).
- Deterministic-failure signature registry (`_STRUCTURAL_FAILURE_SIGNATURES`).
- FR-token regex forms and the foreign-project token registry (parity-locked).
- ScoringProfile dimension keywords (framework calibration, not user policy).
- Workflow JS driver constants (driver layer owns its own pacing; pass args).
