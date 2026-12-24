"""Round 120 站4: the halt row carries the step's own last report."""
import argparse

from cli.report_cmds import _workflow_block_report, cmd_record_block
from core.workflow_blocks import block_signature, read_blocks


def _record(project, detail):
    return cmd_record_block(argparse.Namespace(
        project=str(project), phase=4, step="advance", message="m",
        exit_code=None, owner=None, detail=detail))


def test_the_report_is_stored_and_shown(tmp_path):
    assert _record(tmp_path, "C5 regex cannot match our ids") == 0
    assert read_blocks(tmp_path)[0]["detail"] == "C5 regex cannot match our ids"
    assert _workflow_block_report(tmp_path)["open_blocks"][0]["detail"].startswith("C5")


def test_it_neither_moves_the_signature_nor_decides_the_owner(tmp_path):
    _record(tmp_path, "[HARNESS-BUG] says the agent")
    row = read_blocks(tmp_path)[0]
    assert row["signature"] == block_signature(4, "advance", "m")
    assert row["owner"] == "unknown"
