import subprocess
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
CODE = """
import sys, argparse; sys.path.insert(0, {root!r}); import harness_cli
def body(a):
    for i in range(20000): print('line', i, file=getattr(sys, {stream!r}))
    open({done!r}, 'w').write('done'); {tail}; return 7
harness_cli.build_parser = lambda: type('P', (), {{'parse_args': lambda s: argparse.Namespace(func=body, project={proj!r})}})()
sys.argv = ['x']
sys.exit(harness_cli.main())
"""


def _run(tmp_path, stream, tail="pass"):
    done = tmp_path / "done"
    code = CODE.format(root=str(ROOT), stream=stream, done=str(done), proj=str(tmp_path), tail=tail)
    p = subprocess.Popen([sys.executable, "-c", code], cwd=tmp_path, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    pipe, other = (p.stdout, p.stderr) if stream == "stdout" else (p.stderr, p.stdout)
    pipe.readline()
    pipe.close()
    rest = other.read().decode()
    return p.wait(60), done.exists(), rest, list(tmp_path.glob(".methodology/crash/*"))


@pytest.mark.parametrize("stream", ["stdout", "stderr"])
def test_the_command_finishes_with_its_own_exit_code(tmp_path, stream):
    rc, done, rest, bundles = _run(tmp_path, stream)
    assert (rc, done, bundles) == (7, True, []) and "HARNESS-BUG" not in rest


def test_a_broken_pipe_that_is_not_our_output_is_still_a_crash(tmp_path):
    rc, _, rest, _ = _run(tmp_path, "stdout", "raise BrokenPipeError(32, 'child')")
    assert rc == 70 and "HARNESS-BUG" in rest
