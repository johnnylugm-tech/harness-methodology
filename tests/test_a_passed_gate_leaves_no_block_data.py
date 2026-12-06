"""A gate that passes takes its block's data record with it, not only its report.

Round 32 站6 deletes `last_block.md` when the gate it describes passes. The
data twin `last_block.json` (written beside it by `write_block_json` so that
`write-deferred-fixes` reads recorded reasons instead of prose) was added
without that half. On taskq-retry, P8 FR-08 blocked at 12:14 UTC and passed at
12:15:59 (571d00f): the .md is gone, the .json still describes the block.

The path that turns this into wrong debt: Gate 3 round 1 blocks (json written),
round 2's finalize passes but verify-gate fails, rounds run out, and
`write-deferred-fixes` lists round 1's cleared reasons as open `- [ ]` items —
which advance-phase then treats as unresolved.
"""

from __future__ import annotations

import argparse
import json

import pytest

from cli.checks.gates import cmd_write_deferred_fixes
from cli.gate_cmds import _clear_last_block_for
from core.quality_gate.block_reason import BlockReason, write_block_json

pytestmark = [pytest.mark.core]


def _block(project, gate, phase, fr_id):
    write_block_json(project, gate_num=gate, phase=phase, fr_id=fr_id, result=None,
                     reasons=[BlockReason(kind="dimension_below_threshold",
                                          headline="adversarial_review below threshold",
                                          remediation="close the findings",
                                          items=["adversarial_review"])])


@pytest.fixture
def project(tmp_path):
    (tmp_path / ".methodology").mkdir()
    return tmp_path


def test_the_block_data_goes_when_that_gate_passes(project):
    _block(project, 3, 4, None)
    _clear_last_block_for(project, 3, 4, None)
    assert not (project / ".methodology" / "last_block.json").exists()


@pytest.mark.parametrize("passed", [(2, 3, None), (3, 5, None), (1, 4, "FR-02")])
def test_another_gates_block_data_stays(project, passed):
    """Counterexample: a pass elsewhere says nothing about this block."""
    _block(project, 3, 4, None)
    _clear_last_block_for(project, *passed)
    assert json.loads((project / ".methodology" / "last_block.json").read_text())["gate"] == 3


def test_deferred_fixes_do_not_reopen_a_cleared_reason(project):
    _block(project, 3, 4, None)                    # round 1 blocks
    _clear_last_block_for(project, 3, 4, None)     # round 2's finalize passes
    rc = cmd_write_deferred_fixes(argparse.Namespace(
        project=str(project), gate=3, phase=4, d4_threshold=80.0))
    assert rc == 0
    text = (project / ".methodology" / "deferred_fixes.md").read_text()
    assert "adversarial_review below threshold" not in text
    assert "gate3-unrecorded" in text
