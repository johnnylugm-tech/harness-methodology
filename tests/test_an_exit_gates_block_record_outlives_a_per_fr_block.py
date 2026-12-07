"""write-deferred-fixes reads the exit gate's own block record, whatever blocked after it.

Round 118 review F7. finalize-gate wrote .methodology/last_block.json for every
block, per-FR Gate 1 included, while its one reader asks for an exit gate's
(gate N, no fr_id). A GATE1-DELTA that blocked between Gate 3's rounds replaced
the record, and deferred_fixes.md listed only `gate3-unrecorded`. The reader
did not check the phase either. The file is also last_block.md's twin in the
harness-volatile and gitignore registries.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from types import SimpleNamespace

import harness_cli  # noqa: F401  entry-first before cli imports
from cli.checks.gates import cmd_write_deferred_fixes  # noqa: E402
from core.quality_gate.block_reason import BlockReason, write_block_json  # noqa: E402

RECORD = Path(".methodology") / "last_block.json"


def _block(project: Path, *, gate: int, phase: int, fr_id: "str | None", kind: str) -> None:
    write_block_json(project, gate_num=gate, phase=phase, fr_id=fr_id,
                     result=SimpleNamespace(score=70.0, rounds_used=1),
                     reasons=[BlockReason(kind=kind, headline=kind, remediation="fix it", items=[kind])])


def _deferred(project: Path, *, gate: int = 3, phase: int = 4) -> str:
    ns = argparse.Namespace(project=str(project), gate=gate, phase=phase, d4_threshold=80.0)
    assert cmd_write_deferred_fixes(ns) == 0
    return (project / ".methodology" / "deferred_fixes.md").read_text(encoding="utf-8")


def test_a_per_fr_block_does_not_replace_the_exit_gates_record(tmp_path):
    _block(tmp_path, gate=3, phase=4, fr_id=None, kind="dimension_below_threshold")
    _block(tmp_path, gate=1, phase=4, fr_id="FR-02", kind="test_failures")
    text = _deferred(tmp_path)
    assert "dimension_below_threshold" in text
    assert "gate3-unrecorded" not in text


def test_another_phases_record_of_the_same_gate_is_not_this_ones(tmp_path):
    _block(tmp_path, gate=3, phase=5, fr_id=None, kind="dimension_below_threshold")
    text = _deferred(tmp_path, gate=3, phase=4)
    assert "gate3-unrecorded" in text and "dimension_below_threshold" not in text


def test_an_exit_gate_block_is_still_recorded(tmp_path):
    """Counterexample: the exit gate's own block is the record."""
    _block(tmp_path, gate=3, phase=4, fr_id=None, kind="dimension_below_threshold")
    assert json.loads((tmp_path / RECORD).read_text())["gate"] == 3


def test_the_record_is_registered_beside_its_twin():
    from core.utils.delivery_scope import HARNESS_VOLATILE_PATHS
    from harness.git_strategy import _GITIGNORE_ENTRIES

    for twin in (".methodology/last_block.md", ".methodology/last_block.json"):
        assert twin in HARNESS_VOLATILE_PATHS and twin in _GITIGNORE_ENTRIES, twin
