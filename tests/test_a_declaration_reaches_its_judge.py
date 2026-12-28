"""Round 134 — what a project declares has to reach something that judges it.

Measured on taskq-cool and the corpus: the SAB's FR→module map reached no
matrix, a value SPEC.md states outside its FR/NFR sections reached no test, an
ADR's `Proposed` reached no gate, the start command SPEC.md states was only ever
run with a PYTHONPATH no user sets, and the layering contract Gate 1 enforces
was not asked again of code an exit gate's own fix rounds changed.
"""
from __future__ import annotations

from pathlib import Path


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
