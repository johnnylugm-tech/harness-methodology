"""rc 55 (EX_FR_STEP_ACCOUNT_LIMIT) halts the run the way a null wrapper reply does.

taskq-open FR-04, 2026-10-04: the workflow's wrapper agent was still running
when the `claude -p` it launched met the account's usage limit, so what came
back was run-fr-step's exit code — 36 then, which parked the FR, and parked it
again after the stated reset. Every per-FR loop already has the right halt for
a usage limit, `session_limit_blocked` ("resume after quota reset"), reached
only when the wrapper itself returns nothing. Exit 55 reaches it too.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from cli.exit_codes import EX_FR_STEP_ACCOUNT_LIMIT
from scripts.workflowgen.generate_workflows import generate

pytestmark = [pytest.mark.core]

_PER_FR_PHASES = (3, 4, 5, 7, 8)


def test_the_code_is_the_one_the_generators_read():
    assert EX_FR_STEP_ACCOUNT_LIMIT == 55


def _rc55_blocks(out: str) -> list[str]:
    """Every emitted `if (frRc === 55) { ... }` block, as text."""
    return re.findall(r"^[ ]*if \(frRc === 55\) \{\n(?:.*\n)*?[ ]*\}\n", out, re.M)


@pytest.mark.parametrize("phase", _PER_FR_PHASES)
def test_every_per_fr_loop_halts_on_55(phase):
    out = generate(phase)
    blocks = _rc55_blocks(out)
    assert blocks and all("session_limit_blocked: true" in b for b in blocks)
    assert "RC=55" in out, "the wrapper prompt does not tell the agent to stop on 55"


def test_the_parked_reattempt_halts_on_55_too():
    out = generate(3)
    reattempt = out[out.index("GATE1 re-attempt"):]
    assert _rc55_blocks(reattempt), "the parked re-attempt does not read rc 55"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
@pytest.mark.parametrize("phase", _PER_FR_PHASES)
def test_the_branch_returns_the_halt_when_run(phase):
    """Executed, not just read: each emitted branch returns the shape run-all's
    driver routes (`outcome.session_limit_blocked`), and a different rc falls
    through it."""
    blocks = _rc55_blocks(generate(phase))
    assert blocks, f"phase {phase}: no rc 55 branch to run"
    for block in blocks:
        script = (
            "function f(frRc) { const frId = 'FR-04'; const gate1Pass = ['FR-01'];\n"
            "const parkedFr = { fr: 'FR-04' }; const log = () => {};\n"
            + block + " return null }\n"
            "console.log(JSON.stringify([f(55), f(36)]))\n"
        )
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True)
        halt, other = json.loads(out.stdout)
        assert halt["session_limit_blocked"] is True and halt["phase"] == phase
        assert halt["fr_id"] == "FR-04" and halt["gate1Pass"] == ["FR-01"]
        assert halt["step"] == "FR-04"
        assert "Resume after quota reset" in halt["message"]
        assert other is None, "rc 36 was swallowed by the rc 55 branch"
