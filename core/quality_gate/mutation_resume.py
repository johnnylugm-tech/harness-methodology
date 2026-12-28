"""When a mutmut cache may be carried into the next run (Round 133).

mutmut 2.x returns a cached OK_KILLED without comparing the suite it was
measured on (``mutmut/cache.py:get_cached_mutation_statuses``: "We assume that
if a mutant was killed, a change to the test suite will mean it's still
killed"). A kill recorded while the suite was red for another reason is
therefore permanent for as long as the cache is reused.

So the cache is resumed for the one purpose resuming has — finishing a run the
time limit cut short — and only on the inputs that run was measuring. The mark
lives inside the cache, in a table of its own, so it cannot outlive it.
"""
from __future__ import annotations

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path


_PYTEST_READS = ("pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg", "conftest.py")


def inputs_digest(cwd: Path, src_dirs: "list[Path]", test_dir: "str | Path") -> str:
    """Fingerprint of what a mutation run measures: source, tests, their config.

    Round 135: pytest takes its settings and conftest.py files from the tests
    directory and every directory above it, the project's parents included, not
    from mutmut's temp workdir.
    """
    files = [cwd / "setup.cfg"]
    files += [at / name for at in (Path(test_dir), *Path(test_dir).parents) for name in _PYTEST_READS]
    for root in [*src_dirs, Path(test_dir)]:
        files += sorted(root.rglob("*.py")) if root.is_dir() else [root]
    digest = hashlib.sha256()
    for path in files:
        if path.is_file():
            digest.update(str(path).encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def mark_interrupted(cache: Path, digest: str) -> None:
    """Record that *cache* is what a cut-short run on *digest* left behind.

    A cache the kill truncated cannot be marked, and is then not resumed.
    """
    try:
        with closing(sqlite3.connect(str(cache))) as db, db:
            db.execute("DROP TABLE IF EXISTS HarnessInterrupted")
            db.execute("CREATE TABLE HarnessInterrupted (inputs TEXT)")
            db.execute("INSERT INTO HarnessInterrupted VALUES (?)", (digest,))
    except sqlite3.Error:
        pass


def clear_mark(cache: Path) -> None:
    """The run now using *cache* has to earn its own mark.

    A cache whose mark cannot be removed is dropped, so the run starts clean:
    kept, it would pass for this run's own interrupted work next time.
    """
    try:
        with closing(sqlite3.connect(str(cache))) as db, db:
            db.execute("DROP TABLE IF EXISTS HarnessInterrupted")
    except sqlite3.Error:
        cache.unlink(missing_ok=True)


def was_interrupted_on(cache: Path, digest: str) -> bool:
    """Whether *cache* was left by a cut-short run on exactly *digest*."""
    try:
        with closing(sqlite3.connect(str(cache))) as db:
            row = db.execute("SELECT inputs FROM HarnessInterrupted").fetchone()
    except sqlite3.Error:
        return False
    return row is not None and row[0] == digest
