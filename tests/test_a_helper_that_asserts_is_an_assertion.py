"""A test that asserts through a helper of its own file is not a zero-assert test.

taskq-retry's Gate 4 listed four; each calls `_assert_401_problem(resp)`, whose
four assertions sit in the same file. With the count wrong, an SRS that demands
`zero_assert == 0` could not be reconciled against it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.quality_gate.phase_truth_verifier import PhaseTruthVerifier
from harness.lang_scanners import python_ast

_PY = '''
def _check(resp):
    assert resp == 401

def _outer(resp):
    _check(resp)

def _prepare(resp):
    return resp

def test_direct_helper():
    _check(401)

def test_through_two_helpers():
    _outer(401)

def test_explicit_raise():
    if 1 + 1 != 2:
        raise AssertionError("no")

class TestC:
    def _ok(self):
        assert self
    def test_method_helper(self):
        self._ok()

def test_helper_without_assertion():
    _prepare(401)

def test_swallowed_helper():
    try:
        _check(500)
    except Exception:
        pass
'''


def _tests(tmp_path: Path, body: str) -> Path:
    root = tmp_path / "03-development" / "tests"
    root.mkdir(parents=True)
    (root / "test_x.py").write_text(body)
    return tmp_path


def test_python_helpers_count_only_when_they_assert(tmp_path):
    out = json.loads(python_ast.run_assertions(str(_tests(tmp_path, _PY)))[0])
    assert [z.split("::")[1] for z in out["zero_assert"]] == ["test_helper_without_assertion"]
    assert [n.split("::")[1] for n in out["neutralised"]] == ["test_swallowed_helper"]
    assert out["asserted"] == 4


def test_js_helpers_count_only_when_they_assert(tmp_path):
    pytest.importorskip("tree_sitter_javascript")
    from harness.lang_scanners import treesitter_js

    root = tmp_path / "tests"
    root.mkdir()
    (root / "x.test.js").write_text(
        "function expectProblem(r) { expect(r).toBe(401) }\n"
        "const outer = (r) => { expectProblem(r) }\n"
        "const prepare = (r) => { return r }\n"
        "it('direct', () => { expectProblem(401) })\n"
        "it('nested', () => { outer(401) })\n"
        "it('none', () => { prepare(401) })\n")
    out = json.loads(treesitter_js.run_assertions(str(tmp_path))[0])
    assert out["asserted"] == 2 and [z.split("::")[1] for z in out["zero_assert"]] == ["none"]


def _names(out: dict, bucket: str) -> list[str]:
    return [n.split("::")[1] for n in out[bucket]]


def test_a_helper_that_swallows_its_assertion_passes_that_on(tmp_path):
    out = json.loads(python_ast.run_assertions(str(_tests(tmp_path, '''
def _dead(r):
    try:
        assert r == 1
    except Exception:
        pass
def _outer(r): _dead(r)
def _reraises(r):
    try:
        assert r == 1
    except AssertionError:
        print(r)
        raise
def test_dead(): _dead(2)
def test_through_another(): _outer(2)
def test_reraises(): _reraises(2)
''')))[0])
    assert _names(out, "neutralised") == ["test_dead", "test_through_another"]
    assert out["asserted"] == 1 and out["zero_assert"] == []


def test_a_method_is_looked_up_on_its_own_class(tmp_path):
    out = json.loads(python_ast.run_assertions(str(_tests(tmp_path, '''
class Base:
    def _shared(self): assert self
class TestA(Base):
    def _check(self): assert self
    def test_a(self): self._check()
    def test_inherited(self): self._shared()
class TestB:
    def _check(self): return 1
    def test_b(self): self._check()
class TestC:
    def _check(self): assert self
''')))[0])
    assert _names(out, "zero_assert") == ["test_b"] and out["asserted"] == 2


def test_js_a_helper_that_swallows_its_assertion_passes_that_on(tmp_path):
    pytest.importorskip("tree_sitter_javascript")
    from harness.lang_scanners import treesitter_js

    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "x.test.js").write_text(
        "function dead(r) { try { expect(r).toBe(1) } catch (e) {} }\n"
        "const outer = (r) => { dead(r) }\n"
        "it('dead', () => { dead(2) })\n"
        "it('nested', () => { outer(2) })\n"
        "it('one live', () => { dead(2); expect(2).toBe(2) })\n")
    out = json.loads(treesitter_js.run_assertions(str(tmp_path))[0])
    assert _names(out, "neutralised") == ["dead", "nested"] and out["asserted"] == 1


@pytest.mark.parametrize("clause,passes", [
    ("每個測試函式至少一個 `assert`(`zero_assert == 0`)", False),
    ("Every test function should assert something.", True),
])
def test_an_srs_that_demands_zero_is_held_to_zero(tmp_path, clause, passes):
    project = _tests(tmp_path, "def test_shell():\n    print('x')\n")
    srs = project / "01-requirements" / "SRS.md"
    srs.parent.mkdir()
    srs.write_text(f"# SRS\n\n### NFR-09: tests\n\n- **AC-N9.3**: {clause}\n")
    ok, _score, details = PhaseTruthVerifier(str(project), 6).check_srs_mandatory_reconciliation()
    assert ok is passes, details
    assert passes or "NFR-09" in details and "test_shell" in details
