"""Architecture is scored per source file, so it does not move with Leiden."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "harness" / "ssi" / "scripts"))


def _score(counts, language="python", **kw):
    from crg_analysis import compute_file_size_score
    return compute_file_size_score(counts, language, **kw)


def test_every_file_within_the_cap_scores_100():
    out = _score({"src/a.py": 50, "src/b.py": 3})
    assert (out["score"], out["unhealthy"]) == (100, [])


def test_one_god_file_is_below_every_floor_however_large_the_project():
    counts = {f"src/m{i}.py": 5 for i in range(500)} | {"src/god.py": 51}
    out = _score(counts)
    assert out["score"] < 80
    assert [u["name"] for u in out["unhealthy"]] == ["src/god.py"]


def test_fixing_one_of_two_god_files_raises_the_score():
    two = _score({"src/a.py": 60, "src/b.py": 60})["score"]
    one = _score({"src/a.py": 60, "src/b.py": 10})["score"]
    assert two < one < 80


def test_test_files_and_excluded_files_are_not_scored():
    py = _score({"tests/h.py": 99, "src/test_x.py": 99, ".methodology/m.py": 99,
                 "tools/gen.py": 99}, extra_excludes=["tools/*"])
    js = _score({"src/x.test.ts": 99, "__tests__/y.ts": 99, "spec/z.spec.js": 99},
                "typescript")
    assert (py["score"], js["score"]) == (100, 100)
