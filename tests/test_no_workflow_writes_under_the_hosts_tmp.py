"""No generated workflow writes a log or relay file under the host-wide /tmp.

Round 119 站6. P3 GATE1 read run-fr-step's exit code from the `RC=` line of
`/tmp/gate1_<FR>.log`, env-check from `/tmp/envcheck_phase<N>.log`, and
loadFileViaPython relayed through `/tmp/load_<name>` — names keyed by FR, phase
or file only, so two projects running on one host could read each other's
verdicts. The generator's own WRITE_SCOPE rule already put agent artifacts under
REPO/.sessi-work/tmp; the framework's own files now go there too.
"""
from __future__ import annotations

import re
from pathlib import Path

_WORKFLOWS = Path(__file__).resolve().parents[1] / ".claude" / "workflows"


def test_no_workflow_names_an_absolute_tmp_path():
    hits = {path.name: len(re.findall(r"[ `'\"(]/tmp/", path.read_text(encoding="utf-8")))
            for path in sorted(_WORKFLOWS.glob("*.js"))}
    assert not {name: n for name, n in hits.items() if n}, hits


def test_every_workflow_that_writes_there_declares_it():
    for path in sorted(_WORKFLOWS.glob("*.js")):
        text = path.read_text(encoding="utf-8")
        if "WRITE_SCOPE_TMP" in text:
            assert "const WRITE_SCOPE_TMP = REPO + '/.sessi-work/tmp'" in text, path.name
