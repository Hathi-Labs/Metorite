"""premerge.sh runs a long list of test files in groups (task 6824).

A pytest worker never gives memory back. Five workers of one long run held 18.7 GB
on the shared box, so no other merge test could start. Each group is a new pytest.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.unit.test_premerge import (  # noqa: F401
    _advance_main,
    _commit,
    _git,
    _run,
    _stub_picker,
    pytestmark,
    repo,
)


def _pick(repo: Path, paths: list[str], first: int) -> None:  # noqa: F811
    _stub_picker(repo, (
        "import sys\n"
        "a = sys.argv\n"
        "out = lambda flag: a[a.index(flag) + 1]\n"
        f"open(out('--first-out'), 'w').write('{first}\\n')\n"
        "open(out('--note-out'), 'w').write('\\n')\n"
        f"print('\\n'.join({paths!r}))\n"))
    _advance_main(repo, "other.py")


def _fake(repo: Path, exits: dict[str, int | str]) -> str:  # noqa: F811
    """A pytest that logs its files, one line for a call. A file of `exits` sets the exit code
    (a 1 also names a red test), or it runs a line of shell."""
    path = repo.parent / "fake.sh"
    cases = "".join(
        f"  *{name}*) echo 'FAILED tests/{name}.py::test_x'; exit {code};;\n" if code == 1
        else f"  *{name}*) {code if isinstance(code, str) else f'exit {code}'};;\n" for name, code in exits.items())
    path.write_text(
        'files="$(tr "\\n" " " < "${1#@}")"; echo "$files" >> "$(dirname "$0")/calls"\n'
        f'case "$files" in\n{cases}esac\nexit 0\n', encoding="utf-8")
    return f"bash {path.as_posix()}"


def _go(repo: Path, n: int, exits: dict[str, int | str], first: int = 1, **env: str):  # noqa: F811
    paths = [f"tests/t{i}x.py" for i in range(n)]
    _pick(repo, paths, first)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_PYTEST_CMD=_fake(repo, exits), **env)
    calls = repo.parent / "calls"
    return res, paths, [c.split() for c in calls.read_text().splitlines()] if calls.exists() else []


def test_each_file_runs_once_in_groups_and_the_first_phase_stays_first(repo):  # noqa: F811
    res, paths, calls = _go(repo, 8, {}, first=3)
    assert res.returncode == 0, res.stdout + res.stderr
    assert [f for c in calls for f in c] == paths
    assert [len(c) for c in calls] == [2, 1, 2, 2, 1]


def test_a_short_list_is_one_call(repo):  # noqa: F811
    _pick(repo, ["tests/a.py", "tests/b.py"], 2)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_PYTEST_CMD=_fake(repo, {}))
    assert res.returncode == 0, res.stdout + res.stderr
    assert (repo.parent / "calls").read_text().splitlines() == ["tests/a.py tests/b.py "]


def test_a_red_group_is_red_and_the_groups_after_it_still_run(repo):  # noqa: F811
    res, paths, calls = _go(repo, 6, {"t1x": 1})
    assert res.returncode == 1, res.stdout
    assert "tests/t1x.py::test_x" in res.stderr
    assert [f for c in calls for f in c] == paths


@pytest.mark.parametrize(("code", "why"), [
    *[(c, f"exit {c} in args2.") for c in (3, 4, 124, 137, 139, 143)],
    # `uv run` exits 2 when it cannot start, and a lane wrapper can exit 1 after a kill.
    ("exit 1", "exit 1 with no test named in args2."),
    # With --max-worker-restart=0, one dead worker of two can end like this.
    ("echo 'no tests ran in 0.34s'; exit 0", "exit 0 and no test ran in args2."),
    ("echo 'error: Failed to spawn'; exit 2", "exit 2 with no test named in args2."),
])
def test_a_group_with_no_verdict_is_never_a_pass(repo, code, why):  # noqa: F811
    """A red test of another group must not hide it. Here that test is red on main
    too, so on its own it would not stop the merge."""
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "tests/t1x.py", "def test_x():\n    assert False\n")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "feat")
    red = "echo 'FAILED tests/t1x.py::test_x'; exit 1; #"
    res, _, _ = _go(repo, 6, {"t1x": 1}, PREMERGE_RERUN_CMD=red)
    assert res.returncode == 0, "the control: red on main alone does not stop the merge"
    (repo.parent / "calls").unlink()
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_PYTEST_CMD=_fake(repo, {"t1x": 1, "t4x": code}), PREMERGE_RERUN_CMD=red)
    assert res.returncode == 1, res.stdout
    assert f"gave no verdict on the merge result ({why}" in res.stderr
    assert "failed in the other groups: tests/t1x.py::test_x" in res.stderr


@pytest.mark.timeout(200)
def test_a_killed_group_stays_a_fail_when_a_later_group_hits_the_cap(repo):  # noqa: F811
    """At the cap alone the script says UNPROVEN and passes, as before."""
    res, _, _ = _go(repo, 6, {"t5x": "sleep 60"}, PREMERGE_TEST_TIMEOUT="4")
    assert res.returncode == 0 and "UNPROVEN. The affected tests passed no verdict in 4s" in res.stdout
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_TEST_TIMEOUT="4",
               PREMERGE_PYTEST_CMD=_fake(repo, {"t1x": 137, "t5x": "sleep 60"}))
    assert res.returncode == 1, res.stdout
    assert "gave no verdict on the merge result (exit 137 in args2." in res.stderr


def test_exit_5_needs_a_skip_and_each_file(repo):  # noqa: F811
    skip = "echo '1 skipped in 0.1s'; exit 5"
    res, _, _ = _go(repo, 4, {"t3x": skip})
    assert res.returncode == 1 and "exit 5 and not a skip" in res.stderr, "tests/t3x.py is not there"
    (repo.parent / "calls").unlink()
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_PYTEST_CMD=_fake(repo, {"t3x": "exit 5"}))
    assert res.returncode == 1, "pytest did not say that it skipped"


@pytest.mark.parametrize(("words", "ok"), [
    ("echo '1 skipped in 0.1s'", True), ("echo '2 deselected in 0.1s'", True), ("true", False),
    ("echo '1 skipped in 0.1s'; echo '[gw0] node down: Not properly terminated'", False),
    ("echo '1 skipped in 0.1s'; echo 'INTERNALERROR> boom'", False)])
def test_exit_5_reads_the_words_of_its_own_group(repo, words, ok):  # noqa: F811
    """Each file is there, so only the words of pytest decide. A file that skips itself beside
    a worker that dies prints both."""
    paths = [f"tests/t{i}x.py" for i in range(4)]
    _pick(repo, paths, 1)
    for path in paths:
        (repo / path).write_text("", encoding="utf-8")
    _git(repo, "add", "tests")
    _git(repo, "commit", "-q", "-m", "tests")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_PYTEST_CMD=_fake(repo, {"t3x": f"{words}; exit 5"}))
    assert (res.returncode == 0) is ok, res.stdout + res.stderr


@pytest.mark.timeout(200)
@pytest.mark.parametrize("workers", ["", "-n 2", "-n 2 --max-worker-restart=0"])
@pytest.mark.parametrize("bad", ["killed", "one worker killed", "missing"])
def test_real_pytest_that_loses_a_group_is_never_a_pass(repo, workers, bad):  # noqa: F811
    """With -n, pytest exits 5 ("no tests ran") when each worker dies during the
    collection, and when a path is missing. The failing test beside it never ran."""
    _pick(repo, ["tests/a_ok.py", "tests/b_ok.py", "tests/c_bad.py", "tests/d_red.py"], 2)
    for name in ("a_ok", "b_ok"):
        (repo / f"tests/{name}.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    (repo / "tests/d_red.py").write_text("def test_d():\n    assert 0\n", encoding="utf-8")
    if bad != "missing":
        only = "if os.environ.get('PYTEST_XDIST_WORKER', 'gw0') == 'gw0': " if bad != "killed" else ""
        (repo / "tests/c_bad.py").write_text(
            f"import os\n{only}os.kill(os.getpid(), 9)\n", encoding="utf-8")
    _git(repo, "add", "tests")
    _git(repo, "commit", "-q", "-m", "tests")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="2",
               PREMERGE_PYTEST_CMD=f"{sys.executable} -m pytest -q -p no:cacheprovider -rfE {workers}")
    assert res.returncode == 1, res.stdout + res.stderr
    # When xdist replaces the one dead worker, the red test beside it is named.
    assert "gave no verdict on the merge result (exit " in res.stderr or "d_red.py::test_d" in res.stderr


def test_a_file_that_skips_itself_beside_a_group_that_ran_is_no_red(repo):  # noqa: F811
    """The control with a real pytest: exit 5 is fine for a file that skips itself."""
    _pick(repo, ["tests/a_ok.py", "tests/b_skip.py"], 1)
    (repo / "tests/a_ok.py").write_text("def test_a():\n    pass\n", encoding="utf-8")
    (repo / "tests/b_skip.py").write_text(
        "import pytest\npytest.skip('no', allow_module_level=True)\n", encoding="utf-8")
    _git(repo, "add", "tests")
    _git(repo, "commit", "-q", "-m", "tests")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_GROUP_SIZE="1",
               PREMERGE_PYTEST_CMD=f"{sys.executable} -m pytest -q -p no:cacheprovider -n 2")
    assert res.returncode == 0, res.stdout + res.stderr


def test_a_run_that_collects_nothing_at_all_is_red(repo):  # noqa: F811
    res, _, calls = _go(repo, 4, {"t": 5})
    assert len(calls) == 3 and res.returncode == 1, res.stdout


@pytest.mark.parametrize("size", ["0", "x", "-1"])
def test_a_wrong_group_size_stops(repo, size):  # noqa: F811
    _pick(repo, ["tests/a.py"], 1)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_GROUP_SIZE=size)
    assert res.returncode == 1 and "PREMERGE_GROUP_SIZE must be a number" in res.stderr


_REAL = f"{sys.executable} -m pytest -q -p no:cacheprovider -rfE"


def _real(repo: Path, files: dict[str, str], flags: str = "", **env: str):  # noqa: F811
    """The real pytest on *files*. Each one is only on the merge result, as the picker names it."""
    for name, body in files.items():
        _commit(repo, name, body)
    _pick(repo, list(files), len(files))
    return _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_PYTEST_CMD=_REAL + flags, **env)


def test_a_test_that_is_red_once_does_not_block_and_is_named(repo):  # noqa: F811
    """Task 6766: a time limit under load. The two sides alone passed, so the merge took the blame."""
    res = _real(repo, {"tests/test_slow.py": (
        "import pytest\nseen = []\n\n\n@pytest.mark.parametrize('n', ['x y'])\n"
        "def test_a(n):\n    seen.append(1)\n    assert len(seen) == 2\n")})
    assert res.returncode == 0, res.stdout + res.stderr
    assert "red once." in res.stdout and "  tests/test_slow.py::test_a\n" in res.stdout


def test_a_test_that_is_red_each_time_still_blocks(repo):  # noqa: F811
    """It is green on each side alone (one parent), and red on the merge commit (two parents)."""
    res = _real(repo, {"tests/test_real.py": (
        "import subprocess\n\n\ndef test_r():\n"
        "    out = subprocess.run(['git', 'rev-list', '--parents', '-1', 'HEAD'], capture_output=True, text=True)\n"
        "    assert len(out.stdout.split()) < 3\n")})
    assert res.returncode == 1, res.stdout
    assert "  tests/test_real.py::test_r" in res.stderr and "red once" not in res.stdout


def test_a_red_that_needs_a_test_of_the_other_side_still_blocks(repo):  # noqa: F811
    """Review of PR 5196, P1. One file leaves state behind, and a file of the other side reads it.
    Alone, the second file is green, so a second try in a pytest of its own clears a real fault."""
    res = _real(repo, {
        "tests/test_a_leaves.py": "import os\n\n\ndef test_leaves():\n    os.environ['LEFT_6766'] = '1'\n",
        "tests/test_b_reads.py": "import os\n\n\ndef test_reads():\n    assert 'LEFT_6766' not in os.environ\n"})
    assert res.returncode == 1, res.stdout
    assert "  tests/test_b_reads.py::test_reads" in res.stderr and "red once" not in res.stdout


@pytest.mark.parametrize("workers", ["-n 1", "-n 2"])
def test_a_dead_worker_is_no_verdict_with_a_second_try(repo, workers):  # noqa: F811
    """The plugin turns the red of a dead worker into a retry that no worker runs: exit 0."""
    good = "".join(f"def test_{i}():\n    pass\n\n\n" for i in range(12))
    res = _real(repo, {"tests/test_dies.py": "import os\n\n\ndef test_die():\n    os._exit(9)\n",
                       "tests/test_good.py": good}, f" {workers} --max-worker-restart=0")
    assert res.returncode == 1, res.stdout
    assert "a test worker died in args1." in res.stderr


@pytest.mark.parametrize(("body", "code"), [
    ("import time\n\n\ndef test_s():\n    time.sleep(3)\n    assert False\n", 1),
    ("import time\n\n\ndef test_s():\n    time.sleep(30)\n", 0),  # No red was seen: UNPROVEN, as before.
])
def test_a_red_that_the_cap_cut_before_its_name_blocks(repo, body, code):  # noqa: F811
    more = "import time\n\n\ndef test_more():\n    time.sleep(30)\n"
    res = _real(repo, {"tests/test_a.py": body, "tests/test_b.py": more}, PREMERGE_TEST_TIMEOUT="10")
    assert res.returncode == code, res.stdout + res.stderr
    assert ("before pytest named it" in res.stderr) == bool(code)


# Red after 2 s. The second try outlasts the cap, so a loaded box has 13 s for two pytest starts.
_SLOW_RED = ("import pathlib\nimport time\n\n\ndef test_s():\n    p = pathlib.Path(__file__ + '.seen')\n"
             "    seen = p.exists()\n    p.touch()\n    time.sleep(60 if seen else 2)\n    assert False\n")


@pytest.mark.parametrize(("first", "second", "code"), [
    # A named red of the first group must not hide the red that the cap cut (review of PR 5196).
    ("def test_t():\n    assert False\n", _SLOW_RED, 1),
    # The red of the first group passed its second try, so only the cut group counts.
    ("import pathlib\n\n\ndef test_t():\n    p = pathlib.Path(__file__ + '.seen')\n    seen = p.exists()\n"
     "    p.touch()\n    assert seen\n", "import time\n\n\ndef test_s():\n    time.sleep(60)\n", 0),
])
def test_only_the_group_that_the_cap_cut_decides(repo, first, second, code):  # noqa: F811
    res = _real(repo, {"tests/test_a.py": first, "tests/test_b.py": second},
                PREMERGE_GROUP_SIZE="1", PREMERGE_TEST_TIMEOUT="15")
    assert res.returncode == code, res.stdout + res.stderr
    assert ("before pytest named it" in res.stderr) == bool(code)
    assert ("UNPROVEN. The affected tests passed no verdict" in res.stdout) == (not code)


def test_the_words_of_a_dead_worker_in_a_test_are_no_dead_worker(repo):  # noqa: F811
    """A name or an output can hold them. Here the test is red once, so its id is printed."""
    body = ("import pathlib\n\nimport pytest\n\n\n@pytest.mark.parametrize('x', ['[gw0] node down: Not properly'])\n"
            "def test_t(x):\n    print('node down')\n    p = pathlib.Path(__file__ + '.seen')\n    seen = p.exists()\n"
            "    p.touch()\n    assert seen\n")
    res = _real(repo, {"tests/test_a.py": body})
    assert res.returncode == 0, res.stdout + res.stderr
    assert "red once." in res.stdout
