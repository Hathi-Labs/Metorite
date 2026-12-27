"""`scripts/premerge.sh` tests the merge with today's main, before `gh pr merge`.

Spec: HANDOFF H-10 (Metorite #639) · `.claude/commands/next-ticket.md` step 7 ·
Metorite task LD-3.

pr-check tests a PR against main as it was when the run started. Without a
merge queue (owner decision, 2026-10-16), a PR can then merge onto a main that
took the same migration number in between. These tests build a throwaway git
repo with a bare `origin`, so they need git and bash, and no network.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "premerge.sh"


def _bash() -> str | None:
    if os.name == "nt":
        # Git's bash, not WSL's bash.exe, as in test_daily_release.py.
        git_bash = Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Git/bin/bash.exe"
        return str(git_bash) if git_bash.is_file() else None
    return shutil.which("bash")


_BASH = _bash()
pytestmark = pytest.mark.skipif(_BASH is None or shutil.which("git") is None,
                                reason="needs bash and git")

_ENV = {
    **os.environ,
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    # Step 0c reads the Lint log of HEAD through gh. An empty log keeps each case offline.
    "PREMERGE_LINT_LOG": os.devnull,
    # No case joins the real queue of the box (task 6664). tests/unit/test_heavy_sh.py tests it.
    "PREMERGE_HEAVY": "0",
}


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True,
                         encoding="utf-8", env=_ENV, check=True)
    return res.stdout.strip()


def _commit(repo: Path, path: str, text: str = "x\n") -> None:
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")
    _git(repo, "add", path)
    _git(repo, "commit", "-q", "-m", f"add {path}")


def make_repo(tmp_path: Path) -> Path:
    """A clone of a bare origin. main holds migration 315. Branch `feat` is cut."""
    origin = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    _git(work, "checkout", "-q", "-b", "main")
    _commit(work, "infra/postgres/315_base.sql")
    _commit(work, "shared.md", "a\nb\nc\nd\ne\n")
    _commit(work, "tests/t.py", "def test_a():\n    pass\n")
    _git(work, "push", "-q", "origin", "main")
    _git(work, "checkout", "-q", "-b", "feat")
    return work


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    return make_repo(tmp_path)


def _advance_main(repo: Path, path: str, text: str = "x\n") -> None:
    """Another PR merges: main moves on while `feat` waits."""
    _git(repo, "checkout", "-q", "main")
    _commit(repo, path, text)
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "feat")


def _at(h: int, m: int) -> int:
    """Epoch seconds of h:m UTC on 2026-11-16."""
    import calendar
    return calendar.timegm((2026, 11, 16, h, m, 0))


def _tmp(repo: Path) -> Path:
    """The temp folder of the script under test, so a kept log never stays in /tmp."""
    tmp = repo.parent / "script-tmp"
    tmp.mkdir(exist_ok=True)
    return tmp


def _run(repo: Path, *args: str, merged: bool = False, **env: str) -> subprocess.CompletedProcess[str]:
    # The throwaway repo has no scripts/affected_tests.py: stub the test run unless a case sets it.
    # 10:00 UTC is outside every release freeze window, so the cases do not depend on the clock.
    # PREMERGE_MERGE_TEST=1 pins the default: a merger that exports auto must not run these in auto.
    env = {"PREMERGE_MERGE_TEST": "1", "PREMERGE_AFFECTED_CMD": "true", "PREMERGE_RERUN_CMD": "true",
           "PREMERGE_NOW": str(_at(10, 0)), "TMPDIR": _tmp(repo).as_posix(), **env}
    # merged: one stream in the order of the lines, as merge_bot.sh reads it (2>&1).
    return subprocess.run([_BASH, SCRIPT.as_posix(), *args], cwd=repo, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT if merged else subprocess.PIPE, text=True, encoding="utf-8", env={**_ENV, **env}, timeout=120)


def _both_sides_change_shared(repo: Path) -> None:
    """Both sides edit shared.md on different lines: a clean merge with overlap."""
    _commit(repo, "shared.md", "A\nb\nc\nd\ne\n")
    _advance_main(repo, "shared.md", "a\nb\nc\nd\nE\n")


_FAILS = 'echo "FAILED tests/t.py::test_a - boom"; exit 1'


def test_a_test_that_fails_only_when_merged_blocks(repo):
    """Green alone, red together: the case the overlap step exists for."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD="true")
    assert res.returncode == 1
    assert "tests/t.py::test_a" in res.stderr and "pass on the branch alone" in res.stderr
    assert not (repo / ".git" / "MERGE_HEAD").exists()


_FAILS_WITH_A_REASON = 'echo "E   assert 1 == 2"; ' + _FAILS


@pytest.mark.parametrize(("affected", "rerun", "code", "reason"), [
    (_FAILS_WITH_A_REASON, "true", 1, "assert 1 == 2"),               # the merge is blamed
    (_FAILS_WITH_A_REASON, _FAILS, 0, "assert 1 == 2"),               # red on one side too
    ('echo "E   ImportError: no x"; exit 2', "true", 1, "ImportError: no x"),  # no test named
])
def test_a_red_run_keeps_its_logs_and_shows_the_reason(repo, affected, rerun, code, reason):
    """Task 6489: a blamed merge once left no trace of what failed."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=affected, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == code, res.stderr
    assert f"  E   {reason}" in res.stderr
    [line] = [ln for ln in res.stderr.splitlines() if "logs of the test run stay in" in ln]
    kept = _tmp(repo) / re.search(r"premerge\.\w+", line)[0]
    assert reason in (kept / "affected.log").read_text(encoding="utf-8")
    shutil.rmtree(kept)
    _tmp(repo).rmdir()  # it fails when anything else stays
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"


def test_the_last_lines_still_name_the_red_test(repo):
    """merge_bot.sh sends `tail -n 3` of both streams to the lane as the reason."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS_WITH_A_REASON, PREMERGE_RERUN_CMD="true", merged=True)
    last = res.stdout.splitlines()[-3:]
    assert "tests/t.py::test_a" in last[0] and "premerge: FAIL." in last[2], last
    res = _run(repo, PREMERGE_AFFECTED_CMD='echo "the real error"; exit 2', merged=True)
    last = res.stdout.splitlines()[-3:]
    assert "the real error" in last[1] and "premerge: FAIL." in last[2], last


def test_the_shown_reasons_have_a_limit_and_no_control_characters(repo):
    _both_sides_change_shared(repo)
    many = f"for i in $(seq 1 50); do printf 'E   \\033[31mline-%s\\n' $i; done; {_FAILS}"
    res = _run(repo, PREMERGE_AFFECTED_CMD=many, PREMERGE_RERUN_CMD="true")
    assert res.stderr.count("line-") == 20
    assert "\033" not in res.stderr


def test_a_run_with_no_red_test_leaves_no_logs(repo):
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD='echo "E   not a red run"')
    assert res.returncode == 0, res.stderr
    # It fails when a log stays. A listing here would make this slow file a
    # scanner for the picker, over the budget of test_scanner_budget.py.
    _tmp(repo).rmdir()
    assert "logs of the test run stay" not in res.stdout + res.stderr


def test_no_tests_flag_runs_no_affected_tests(repo):
    """--no-tests (or PREMERGE_MERGE_TEST=0) keeps the collision fences only."""
    _both_sides_change_shared(repo)
    marker = repo.parent / "affected-ran"
    cmd = f"touch {marker.as_posix()}; {_FAILS}"
    for res in (_run(repo, "--no-tests", PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD="true"),
                _run(repo, PREMERGE_MERGE_TEST="0", PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD="true")):
        assert res.returncode == 0, res.stderr
        assert "PASS" in res.stdout
        assert not marker.exists(), "the affected tests ran with the merge test off"


def test_the_default_runs_the_affected_tests_and_prints_minutes(repo):
    """CIV-MT (task 3277): the merge test is on by default."""
    _both_sides_change_shared(repo)
    marker = repo.parent / "affected-ran"
    res = _run(repo, PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}", PREMERGE_RERUN_CMD="true")
    assert res.returncode == 0, res.stderr
    assert marker.exists()
    assert "stage tests:" in res.stdout


def test_files_no_side_shares_still_run_the_tests(repo):
    """The 2026-11-13/14 cases: the two PRs touched different files. The union
    list holds the branch's file AND main's file."""
    _commit(repo, "a_feat.py")
    _advance_main(repo, "b_main.py")
    res = _run(repo, PREMERGE_AFFECTED_CMD="true", PREMERGE_RERUN_CMD="true")
    assert res.returncode == 0, res.stderr
    assert "2 files in the union" in res.stdout


def test_a_timeout_is_unproven_and_not_a_red(repo):
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_TEST_TIMEOUT="1", PREMERGE_AFFECTED_CMD="sleep 30", PREMERGE_RERUN_CMD="true")
    assert res.returncode == 0, res.stderr
    assert "UNPROVEN" in res.stdout


def test_a_test_that_is_red_on_main_alone_does_not_block(repo):
    """Main is red (2026-11-14, four times). The PR did not cause it. The re-run
    on main alone (a detached head) fails too, so the merge is not blamed."""
    _both_sides_change_shared(repo)
    rerun = "f() { git symbolic-ref -q HEAD >/dev/null || { echo 'FAILED tests/t.py::test_a - boom'; return 1; }; }; f"
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout


def test_a_test_file_that_only_main_has_blocks_when_it_passes_on_main_alone(repo):
    """2026-11-14: main added a fence (new file), the PR added a source. The fence
    fails on the merge, passes on main alone, and has no file on the branch.
    No file is no evidence, so the merge is blamed."""
    _both_sides_change_shared(repo)
    cmd = 'echo "FAILED tests/new_on_main.py::test_x - boom"; exit 1'
    # main (a detached head) has the file. Make the re-run pass there.
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "tests/new_on_main.py", "def test_x():\n    pass\n")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "feat")
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD="true")
    assert res.returncode == 1, res.stdout
    assert "tests/new_on_main.py::test_x" in res.stderr


def test_a_test_file_that_only_main_has_and_is_red_on_main_does_not_block(repo):
    _both_sides_change_shared(repo)
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "tests/new_on_main.py", "def test_x():\n    pass\n")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "feat")
    cmd = 'echo "FAILED tests/new_on_main.py::test_x - boom"; exit 1'
    rerun = "f() { git symbolic-ref -q HEAD >/dev/null || { echo 'FAILED tests/new_on_main.py::test_x - boom'; return 1; }; }; f"
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout


def test_a_rename_keeps_the_old_path_in_the_lists(repo):
    _git(repo, "checkout", "-q", "main")
    _commit(repo, "mod_old.py", "x = 1\nprint(1)\nprint(2)\nprint(3)\n")
    _git(repo, "push", "-q", "origin", "main")
    _git(repo, "checkout", "-q", "feat")
    _git(repo, "merge", "-q", "--ff-only", "main")
    _git(repo, "mv", "mod_old.py", "mod_new.py")
    _git(repo, "commit", "-q", "-m", "rename")
    _advance_main(repo, "other.py")
    res = _run(repo, PREMERGE_AFFECTED_CMD="true")
    assert res.returncode == 0, res.stderr
    body = SCRIPT.read_text(encoding="utf-8")
    assert body.count("--no-renames --name-only") >= 2


def _stub_picker(repo: Path, body: str) -> None:
    """A scripts/premerge_select.py that writes what a Windows Python would: CRLF."""
    (repo / "scripts").mkdir(exist_ok=True)
    (repo / "scripts" / "premerge_select.py").write_text(body, encoding="utf-8")
    _git(repo, "add", "scripts/premerge_select.py")
    _git(repo, "commit", "-q", "-m", "picker stub")


_PICKER_CRLF = (
    "import sys\n"
    "a = sys.argv\n"
    "out = lambda flag: a[a.index(flag) + 1]\n"
    "open(out('--first-out'), 'wb').write(b'1\\r\\n')\n"
    "open(out('--note-out'), 'wb').write(b'\\r\\n')\n"
    "sys.stdout.buffer.write(b'tests/a.py\\r\\ntests/b.py\\r\\n')\n"
)


def _fake_pytest(repo: Path) -> Path:
    path = repo.parent / "fake_pytest.sh"
    # The stage passes the selection as @argsfile (task 5875). The fake reads it back, so the
    # log still holds one path for each test, as when they were on argv.
    path.write_text(
        'for a in "$@"; do case "$a" in\n'
        '  @*) while IFS= read -r l; do printf "%s|" "$l"; done < "${a#@}" >> "$(dirname "$0")/pytest-args";;\n'
        '  *) printf "%s|" "$a" >> "$(dirname "$0")/pytest-args";;\n'
        'esac; done\n',
        encoding="utf-8",
    )
    return path


def test_a_cr_in_the_picker_output_never_reaches_pytest(repo):
    """Review of 2026-11-15, P1: a Windows Python wrote CRLF, Git Bash kept the CR on
    each path but the last, and pytest stopped with 'file not found'."""
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3",
               PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stderr
    args = (repo.parent / "pytest-args").read_text(encoding="utf-8")
    assert "\r" not in args and "tests/a.py|" in args and "tests/b.py|" in args


def test_a_long_selection_goes_through_an_argsfile_not_argv(repo):
    """Task 5875: on Windows a selection of many tests failed with 'env: uv: Argument list too
    long'. The stage passes the paths as @argsfile, as affected_tests.py does (PR 4106). Fence:
    this test. A stub pytest records its argv and the argsfile it was given."""
    n = 3000
    paths = [f"tests/unit/test_generated_{i:04d}_with_a_long_name_for_the_command_line.py" for i in range(n)]
    picker = (
        "import sys\n"
        "a = sys.argv\n"
        "out = lambda flag: a[a.index(flag) + 1]\n"
        "open(out('--first-out'), 'w').write('1\\n')\n"
        "open(out('--note-out'), 'w').write('\\n')\n"
        f"print('\\n'.join({paths!r}))\n"
    )
    _stub_picker(repo, picker)
    _advance_main(repo, "other.py")
    stub = repo.parent / "argv_stub.sh"
    stub.write_text(
        'd="$(dirname "$0")"; n=$(($(cat "$d/calls" 2>/dev/null || echo 0) + 1)); echo $n > "$d/calls"\n'
        'echo "$#" > "$d/argc-$n"\n'
        'for a in "$@"; do case "$a" in @*) cp "${a#@}" "$d/argsfile-$n";; esac; done\n',
        encoding="utf-8",
    )
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3",
               PREMERGE_PYTEST_CMD=f"bash {stub.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    seen = []
    for k in range(1, int((repo.parent / "calls").read_text()) + 1):
        assert int((repo.parent / f"argc-{k}").read_text().strip()) == 1, "argv holds only the @file"
        seen += (repo.parent / f"argsfile-{k}").read_text(encoding="utf-8").split()
    assert seen == paths


def _bash_stub(repo: Path, name: str, body: str) -> str:
    """A PREMERGE_PY that is a bash script: it runs in place of python, with the picker's args."""
    path = repo.parent / name
    path.write_text(body, encoding="utf-8")
    return f"bash {path.as_posix()}"


def test_no_time_for_the_picker_fails_and_names_the_seconds(repo):
    """Verifier of PR 2407 at 4cdde6256d, 3b: with too little budget left, the picker did not
    start, no test ran, and the run passed with "no verdict within -23s". Now it FAILs and
    names the seconds that are left, never a negative number."""
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_TOTAL_BUDGET="50",
               PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 1, res.stdout
    assert re.search(r"no time is left for the picker \(\d+ s of the budget", res.stderr), res.stderr
    assert "-" not in re.search(r"picker \(([^)]*)\)", res.stderr).group(1)
    assert "stage picker:" in res.stdout
    assert not (repo.parent / "pytest-args").exists()


def test_a_picker_killed_before_its_cap_fails(repo):
    """Verifier of PR 2407 at 4cdde6256d, 3c: exit 137 for another reason (the system ran out
    of memory) read as a timeout and passed. Main's `sel || fail` FAILs, so this does too."""
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    py = _bash_stub(repo, "killed.sh", "kill -9 $$\n")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY=py, PREMERGE_PYTEST_CMD="false")
    assert res.returncode == 1, res.stdout
    assert "the picker was killed after" in res.stderr and "before its cap" in res.stderr


def test_a_short_budget_still_runs_the_picked_tests(repo):
    """Review of PR 2407 at e349723573, P1: the tests always get at least 60 s, as on main.
    At 250 s, what is left after the picker minus two re-runs is under 60 s."""
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_TOTAL_BUDGET="250",
               PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stderr
    args = (repo.parent / "pytest-args").read_text(encoding="utf-8")
    assert "tests/a.py|" in args and "timeout 60s" in res.stdout


def test_a_short_budget_still_runs_the_affected_tests(repo):
    """The same floor for a caller that sets PREMERGE_AFFECTED_CMD: the tests run, a red blocks."""
    _both_sides_change_shared(repo)
    marker = repo.parent / "affected-ran"
    res = _run(repo, PREMERGE_TOTAL_BUDGET="250", PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}; {_FAILS}",
               PREMERGE_RERUN_CMD="true")
    assert marker.exists(), res.stdout
    assert res.returncode == 1, res.stdout
    assert "tests/t.py::test_a" in res.stderr


def test_no_time_for_the_type_check_fails(repo):
    """Main runs tsc with no budget, so a type check that the budget cannot start is a FAIL.
    At 150 s the type check cannot keep PREMERGE_RESERVE (200 s)."""
    _frontend_pair(repo)
    _stub_picker(repo, _PICKER_CRLF)
    marker = repo.parent / "tsc-ran"
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_TOTAL_BUDGET="150",
               PREMERGE_TSC_CMD=f"touch {marker.as_posix()}", PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 1, res.stdout
    assert not marker.exists()
    assert "no time is left for the type check" in res.stderr
    assert "stage type check:" in res.stdout
    assert not (repo.parent / "pytest-args").exists()


def test_an_early_kill_of_the_test_run_fails(repo):
    """Review of PR 2407 at d874c32dfc, P1: an exit 137 at once (the system killed the run) read
    as a timeout, said UNPROVEN after 0 s and passed. Main FAILs ("did not run cleanly")."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="kill -9 $$", PREMERGE_RERUN_CMD="true")
    assert res.returncode == 1, res.stdout
    assert "the affected test run was killed after" in res.stderr and "before its cap" in res.stderr


def test_an_early_kill_of_the_type_check_fails(repo):
    """The same for tsc: an early 137 is a kill, not a cap. It FAILs and names the kill."""
    _frontend_pair(repo)
    res = _run(repo, PREMERGE_TSC_CMD="kill -9 $$")
    assert res.returncode == 1, res.stdout
    assert "the type check of the merge result was killed after" in res.stderr


def test_each_stage_says_how_long_it_took(repo):
    _stub_picker(repo, _PICKER_CRLF)
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3", PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stderr
    for stage in ("collision fences", "picker", "tests"):
        assert f"stage {stage}:" in res.stdout, stage


def test_an_empty_selection_runs_no_pytest(repo):
    """Review of 2026-11-15, P2: an empty list made pytest run the whole tree."""
    _stub_picker(repo, "import sys\na = sys.argv\nopen(a[a.index('--first-out') + 1], 'w').write('0\\n')\n")
    _advance_main(repo, "other.py")
    fake = _fake_pytest(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3",
               PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stderr
    assert not (repo.parent / "pytest-args").exists()


def test_any_value_that_is_not_an_off_word_leaves_the_tests_on(repo):
    _both_sides_change_shared(repo)
    marker = repo.parent / "affected-ran"
    _run(repo, PREMERGE_MERGE_TEST="yes", PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}")
    assert marker.exists()
    marker.unlink()
    res = _run(repo, PREMERGE_MERGE_TEST="false", PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 0 and not marker.exists() and "did not run" in res.stdout


def test_a_function_that_one_side_lacks_gives_no_evidence_there(repo):
    """Review of 2026-11-15, P2: pytest exits 4 on a missing id and runs nothing, so a red
    that main caused was blamed on the PR. The id of a function that is not in the file of
    a side is neither run nor counted there. The fake pytest returns 4 on main (a detached head) for the id main lacks."""
    _both_sides_change_shared(repo)
    # The branch adds test_g to tests/t.py. Main does not have it, and main is red on test_a.
    _commit(repo, "tests/t.py", "def test_a():\n    pass\n\ndef test_g():\n    pass\n")
    cmd = 'echo "FAILED tests/t.py::test_a - boom"; echo "FAILED tests/t.py::test_g - boom"; exit 1'
    rerun = (
        'f() { for a in "$@"; do case "$a" in *test_g) git symbolic-ref -q HEAD >/dev/null || { echo "ERROR: not found: $a"; return 4; };; esac; done;'
        " git symbolic-ref -q HEAD >/dev/null || { echo 'FAILED tests/t.py::test_a - boom'; return 1; }; }; f"
    )
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=rerun)
    # test_a is red on main alone: not the merge's. test_g is not on main (no evidence there) and
    # passes on the branch alone here: the merge is to blame, and only for test_g.
    assert res.returncode == 1, res.stdout + res.stderr
    assert "tests/t.py::test_g" in res.stderr and "tests/t.py::test_a" not in res.stderr


def _second_try(on_merge: str, code: int = 1) -> str:
    """A fake pytest: green on each side alone, and *on_merge* on the merge result.
    The merge commit is the one detached head with two parents."""
    return ("f() { git rev-parse -q --verify HEAD^2 >/dev/null || return 0; "
            f"{on_merge}; return {code}; }}; f")


_P, _F = "echo 'PASSED tests/t.py::test_a'", "echo 'FAILED tests/t.py::test_a - boom'"


def test_a_test_that_passes_a_second_try_on_the_merge_does_not_block(repo):
    """Task 6766: a test with a time limit went red by load, and the merge took the blame."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD=_second_try(_P, 0))
    assert res.returncode == 0, res.stderr
    assert "red once under load" in res.stdout and "  tests/t.py::test_a" in res.stdout
    assert "did not cause them" not in res.stdout  # No side is red, so nothing says so.
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"


@pytest.mark.parametrize(("on_merge", "code"), [
    (_F, 1),
    (f"{_P}; {_F}", 1),                                         # one case of the function is red
    (f"{_P}; echo 'ERROR tests/t.py::test_a - teardown'", 1),
    (":", 0),                                                   # it proves nothing
    ("echo 'PASSED tests/t.py::test_ab'", 0),                   # another test
    (f"{_P}; echo '1 passed, 1 skipped in 0.1s'", 0),
    (_P, 5),
    (_P, 137),                                                  # a kill, often for memory
], ids=["red", "one-case-red", "error", "silent", "other-id", "skip", "exit-5", "killed"])
def test_a_second_try_with_no_proof_still_blocks(repo, on_merge, code):
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD=_second_try(on_merge, code))
    assert res.returncode == 1, res.stdout
    assert "  tests/t.py::test_a" in res.stderr and "red once" not in res.stdout


def test_a_second_try_clears_only_the_test_that_passed(repo):
    _both_sides_change_shared(repo)
    _commit(repo, "tests/t.py", "def test_a():\n    pass\n\ndef test_g():\n    pass\n")
    cmd = 'echo "FAILED tests/t.py::test_a - boom"; echo "FAILED tests/t.py::test_g - boom"; exit 1'
    rerun = _second_try("echo 'PASSED tests/t.py::test_a[x y]'; echo 'FAILED tests/t.py::test_g - boom'")
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == 1, res.stdout
    assert "  tests/t.py::test_g" in res.stderr and "  tests/t.py::test_a" not in res.stderr
    assert "  tests/t.py::test_a" in res.stdout


def test_a_second_try_of_a_whole_file(repo):
    """An id with no `::` is a file that did not load. It is clear when its tests pass."""
    _both_sides_change_shared(repo)
    cmd = 'echo "ERROR tests/t.py - OSError"; exit 1'
    assert _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=_second_try(_P, 0)).returncode == 0
    assert _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=_second_try(f"{_P}; {_F}")).returncode == 1


def test_the_second_try_asks_pytest_for_the_passed_lines(repo):
    """The real pytest prints a PASSED line only with `p` in -r. Else nothing is ever clear."""
    _both_sides_change_shared(repo)
    seen = _tmp(repo) / "args"
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS,
               PREMERGE_RERUN_CMD=f'g() {{ echo "$@" > "{seen.as_posix()}"; }}; g')
    assert res.returncode == 1
    flag, *ids = seen.read_text(encoding="utf-8").split()
    assert ids == ["tests/t.py::test_a"]
    probe = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfE", flag,
                            f"{Path(__file__).as_posix()}::test_the_collision_fences_are_named"],
                           capture_output=True, text=True, encoding="utf-8", cwd=ROOT, timeout=100)
    assert re.search(r"^PASSED \S*test_premerge\.py::test_the_collision_fences_are_named", probe.stdout, re.M), probe.stdout


def test_a_rerun_with_no_time_tells_the_operator(repo):
    """Review of PR 2407 at e349723573, P3: rerun_fail's notes went to stdout, which the
    callers capture as the id list. They go to stderr, so the operator sees them.
    A re-run cap under 15 s skips the re-run and says so."""
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD="true", PREMERGE_RERUN_TIMEOUT="1")
    assert res.returncode == 1, res.stdout
    assert "No time is left for a re-run" in res.stderr
    assert "  tests/t.py::test_a" in res.stderr
    # Review of PR 2407 at d874c32dfc, P3: the FAIL must not claim a pass on main that no
    # re-run showed. It says the re-run did not run, and names what to raise.
    assert "pass on origin/main alone" not in res.stderr
    assert "did not run or did not finish" in res.stderr and "PREMERGE_RERUN_TIMEOUT" in res.stderr


def test_a_collection_error_red_on_both_sides_does_not_block(repo):
    """Review of 2026-11-15, finding 1: an id with no `::` is a whole file. The file alone decides."""
    _both_sides_change_shared(repo)
    cmd = 'echo "ERROR tests/t.py - ImportError"; exit 1'
    rerun = 'echo "ERROR tests/t.py - ImportError"; exit 1'
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout


def test_a_cr_in_the_pytest_log_does_not_hide_a_red_on_main(repo):
    """A Windows pytest ends each summary line with CRLF and an id with no ' - message'
    keeps the CR through awk, so the re-run cannot match it. failed_ids strips CR."""
    _both_sides_change_shared(repo)
    cmd = "printf 'FAILED tests/t.py::test_a\\r\\n'; exit 1"
    rerun = "f() { git symbolic-ref -q HEAD >/dev/null || { printf 'FAILED tests/t.py::test_a\\r\\n'; return 1; }; }; f"
    res = _run(repo, PREMERGE_AFFECTED_CMD=cmd, PREMERGE_RERUN_CMD=rerun)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout


def test_an_empty_selection_says_that_nothing_is_proven(repo):
    _stub_picker(repo, "import sys\na = sys.argv\nopen(a[a.index('--first-out') + 1], 'w').write('0\\n')\n")
    _advance_main(repo, "other.py")
    res = _run(repo, PREMERGE_AFFECTED_CMD="", PREMERGE_PY="python3",
               PREMERGE_PYTEST_CMD="false")
    assert res.returncode == 0, res.stderr
    assert "UNPROVEN. The selector picked no test" in res.stdout


def _frontend_pair(repo: Path) -> None:
    """The branch adds one front-end file, main adds another: two PRs that each pass alone."""
    (repo / "workbench/control_plane/node_modules").mkdir(parents=True, exist_ok=True)
    _commit(repo, "workbench/control_plane/src/a.ts", "export const a = 1\n")
    _advance_main(repo, "workbench/control_plane/src/b.ts", "export const b = 2\n")


def test_tsc_runs_on_the_merge_result_for_a_front_end_diff(repo):
    """CIV-MT-2 (task 3369): 2354 and 2295 each passed tsc alone, and main's tsc went red."""
    _frontend_pair(repo)
    marker = repo.parent / "tsc-ran"
    res = _run(repo, PREMERGE_TSC_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 0, res.stderr
    assert marker.exists() and "type check passed" in res.stdout


def test_tsc_is_skipped_for_a_python_only_diff(repo):
    _commit(repo, "scripts/x.py")
    _advance_main(repo, "scripts/y.py")
    marker = repo.parent / "tsc-ran"
    res = _run(repo, PREMERGE_TSC_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 0, res.stderr
    assert not marker.exists()


def test_a_type_error_that_only_the_merge_has_blocks_and_is_named(repo):
    _frontend_pair(repo)
    both = ('if [ -f src/a.ts ] && [ -f src/b.ts ]; then '
            'echo "src/a.ts(3,5): error TS2739: Type is missing the property layout"; exit 1; fi')
    res = _run(repo, PREMERGE_TSC_CMD=both)
    assert res.returncode == 1
    assert "error TS2739" in res.stderr and "src/a.ts" in res.stderr
    assert not (repo / ".git" / "MERGE_HEAD").exists()
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"


def test_a_type_error_that_main_has_alone_does_not_block(repo):
    """Main's tsc was red for 50 minutes. That must not block every PR behind it."""
    _frontend_pair(repo)
    on_main = 'if [ -f src/b.ts ]; then echo "src/b.ts(1,1): error TS2322: boom"; exit 1; fi'
    res = _run(repo, PREMERGE_TSC_CMD=on_main)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout


def test_a_baseline_that_gives_no_verdict_does_not_block(repo):
    """Review of PR 2394, F1: a baseline run on main that times out or crashes cannot
    clear or blame the merge. It is UNPROVEN, not a block."""
    _frontend_pair(repo)
    cmd = ('if [ -f src/a.ts ] && [ -f src/b.ts ]; then echo "src/a.ts(1,1): error TS2322: boom"; exit 1; fi; '
           'if [ -f src/b.ts ]; then exit 134; fi')
    res = _run(repo, PREMERGE_TSC_CMD=cmd)
    assert res.returncode == 0, res.stderr
    assert "UNPROVEN. The type check of" in res.stdout


def test_a_lockfile_change_runs_npm_ci_even_with_node_modules(repo):
    _commit(repo, "workbench/control_plane/package-lock.json", "{}\n")
    _advance_main(repo, "workbench/control_plane/src/b.ts", "export const b = 2\n")
    (repo / "workbench/control_plane/node_modules").mkdir(parents=True, exist_ok=True)
    res = _run(repo, PREMERGE_TSC_CMD="true", PREMERGE_NPM_TIMEOUT="5")
    assert "a lockfile changed: running npm ci" in res.stdout


def test_a_front_end_config_file_triggers_the_type_check(repo):
    (repo / "workbench/control_plane/node_modules").mkdir(parents=True, exist_ok=True)
    _commit(repo, "workbench/control_plane/vitest.config.ts", "export default {}\n")
    _advance_main(repo, "scripts/y.py")
    marker = repo.parent / "tsc-ran"
    _run(repo, PREMERGE_TSC_CMD=f"touch {marker.as_posix()}")
    assert marker.exists()


def test_tsc_off_switch(repo):
    _frontend_pair(repo)
    marker = repo.parent / "tsc-ran"
    res = _run(repo, PREMERGE_TSC="0", PREMERGE_TSC_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 0, res.stderr
    assert not marker.exists()


def test_an_unknown_flag_is_refused(repo):
    res = _run(repo, "--bogus")
    assert res.returncode == 1 and "--bogus" in res.stderr


def test_a_test_that_fails_alone_too_does_not_block(repo):
    """Six tests fail on the Windows PC and pass in CI. They must not block a
    merge they did not come from (LD-3b, 2026-10-30)."""
    _both_sides_change_shared(repo)
    head = _git(repo, "rev-parse", "HEAD")
    res = _run(repo, "--with-tests", PREMERGE_AFFECTED_CMD=_FAILS, PREMERGE_RERUN_CMD=_FAILS)
    assert res.returncode == 0, res.stderr
    assert "did not cause them" in res.stdout and "PASS" in res.stdout
    assert _git(repo, "rev-parse", "HEAD") == head
    assert _git(repo, "status", "--porcelain") == ""
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"


def test_a_run_that_names_no_test_blocks(repo):
    _both_sides_change_shared(repo)
    res = _run(repo, "--with-tests", PREMERGE_AFFECTED_CMD="echo boom; exit 2", PREMERGE_RERUN_CMD="true")
    assert res.returncode == 1
    assert "no test is named" in res.stderr


def test_a_branch_that_contains_main_passes(repo):
    _commit(repo, "infra/postgres/316_feat.sql")
    res = _run(repo)
    assert res.returncode == 0, res.stderr
    assert "Merge now" in res.stdout


def test_a_migration_number_main_took_meanwhile_fails_by_name(repo):
    """The R1 collision: both PRs took 316, and the other merged first."""
    _commit(repo, "infra/postgres/316_feat.sql")
    _advance_main(repo, "infra/postgres/316_other.sql")
    res = _run(repo)
    assert res.returncode == 1
    assert "316_feat.sql" in res.stderr and "Take 317" in res.stderr


def test_a_migration_below_mains_highest_fails(repo):
    """Main reached 317. A late 316 would apply after 317 in production."""
    _commit(repo, "infra/postgres/316_feat.sql")
    _advance_main(repo, "infra/postgres/317_other.sql")
    res = _run(repo)
    assert res.returncode == 1
    assert "Take 318" in res.stderr


def test_a_conflict_fails_and_leaves_the_worktree_as_it_was(repo):
    _commit(repo, "notes.md", "feat\n")
    _advance_main(repo, "notes.md")
    head = _git(repo, "rev-parse", "HEAD")
    res = _run(repo)
    assert res.returncode == 1
    assert "conflicts in: notes.md" in res.stderr
    assert _git(repo, "rev-parse", "HEAD") == head
    assert _git(repo, "status", "--porcelain") == ""
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"
    assert not (repo / ".git" / "MERGE_HEAD").exists()


def test_an_untracked_file_in_the_way_is_named_and_kept(repo):
    """Main adds a file that is untracked here. git refuses the merge. The
    message must say why, and the untracked file must survive."""
    _commit(repo, "feat.md")
    _advance_main(repo, "zone.md")
    (repo / "zone.md").write_text("mine\n", encoding="utf-8")
    res = _run(repo)
    assert res.returncode == 1
    assert "zone.md" in res.stderr and "untracked" in res.stderr
    assert (repo / "zone.md").read_text(encoding="utf-8") == "mine\n"


def test_a_clean_behind_branch_passes_and_the_trial_merge_is_undone(repo):
    _commit(repo, "infra/postgres/317_feat.sql")
    _advance_main(repo, "infra/postgres/316_other.sql")
    head = _git(repo, "rev-parse", "HEAD")
    res = _run(repo)
    assert res.returncode == 0, res.stderr
    assert "PASS" in res.stdout
    assert _git(repo, "rev-parse", "HEAD") == head
    assert _git(repo, "status", "--porcelain") == ""
    assert _git(repo, "symbolic-ref", "--short", "HEAD") == "feat"
    assert not (repo / ".git" / "MERGE_HEAD").exists()


def test_uncommitted_work_is_refused(repo):
    (repo / "wip.md").write_text("wip\n", encoding="utf-8")
    _git(repo, "add", "wip.md")
    res = _run(repo)
    assert res.returncode == 1
    assert "uncommitted" in res.stderr


def test_the_collision_fences_are_named():
    body = SCRIPT.read_text(encoding="utf-8")
    for fence in ("test_migration_prefixes.py", "test_handoff_queue.py", "test_decision_ids.py"):
        assert fence in body
        assert (ROOT / "tests" / "unit" / fence).is_file(), fence


# ── The release freeze (task 3415): step 00 runs scripts/release_freeze.sh ──
# tests/unit/test_release_freeze.py holds the cases of the rule itself.
_NO_RUN = "true"  # gh answers, and lists no dispatch run


_FROZEN = {"PREMERGE_NOW": str(_at(20, 30)), "PREMERGE_RUNS_CMD": _NO_RUN}


def _refused_by_the_freeze(repo: Path, res: subprocess.CompletedProcess[str]) -> None:
    assert res.returncode == 75, res.stdout + res.stderr  # merge_bot reads 75 as a wait, not a BACK
    assert "release freeze" in res.stderr and "21:30" in res.stderr
    last = res.stdout.strip().splitlines()[-1]
    assert "wait for the end of the freeze" in last and "git fetch origin main" in last
    assert _git(repo, "rev-parse", "--short=12", "origin/main").strip() in last, "main can move until then"
    assert "merge now" not in (res.stdout + res.stderr).lower(), "callers match these words"


def test_a_freeze_refuses_a_branch_that_contains_main(repo):
    _refused_by_the_freeze(repo, _run(repo, **_FROZEN))


@pytest.mark.parametrize("args", [(), ("--no-tests",)])
def test_a_freeze_runs_the_checks_and_only_the_last_line_refuses(repo, args):
    """Task 6843: a run that had waited 4.7 hours for its slot ended here with no check."""
    _both_sides_change_shared(repo)
    ran = repo.parent / "ran"
    res = _run(repo, *args, PREMERGE_AFFECTED_CMD=f"touch '{ran.as_posix()}'", **_FROZEN)
    _refused_by_the_freeze(repo, res)
    assert ran.exists() is (args == ()), res.stdout
    assert "PASS. The merge with origin/main is clean" in res.stdout
    assert _git(repo, "symbolic-ref", "--short", "HEAD").strip() == "feat"


def test_a_red_check_in_a_freeze_reads_as_red(repo):
    _both_sides_change_shared(repo)
    res = _run(repo, PREMERGE_AFFECTED_CMD=_FAILS, **_FROZEN)
    assert res.returncode == 1, res.stdout + res.stderr
    assert "premerge: FAIL." in res.stderr and "wait for the end of the freeze and" not in res.stdout


def test_the_last_line_reads_the_freeze_again(repo):
    """A run can start before a window and end in it, and the other way round."""
    _both_sides_change_shared(repo)
    count = (repo.parent / "asked").as_posix()
    nightly = "printf '2026-11-16T21:20:00Z\\tdeploy (nightly)\\n'"
    asked = f'n=$(cat "{count}" 2>/dev/null || echo 0); echo $((n + 1)) > "{count}"; '
    at = {"PREMERGE_NOW": str(_at(21, 25))}
    res = _run(repo, PREMERGE_RUNS_CMD=f'{asked} if [ "$n" = 0 ]; then {nightly}; fi', **at)
    _refused_by_the_freeze(repo, res)
    (repo.parent / "asked").unlink()
    res = _run(repo, PREMERGE_RUNS_CMD=f'{asked} if [ "$n" != 0 ]; then {nightly}; fi', **at)
    assert res.returncode == 0 and "Merge now: gh pr merge --squash" in res.stdout, res.stdout + res.stderr


def test_each_yes_of_premerge_goes_through_the_freeze():
    lines = [ln for ln in SCRIPT.read_text(encoding="utf-8").splitlines() if not ln.lstrip().startswith("#")]
    says = [ln.strip() for ln in lines if "Merge now" in ln]
    assert len(says) == 1 and says[0].startswith('if [ -n "${2:-}" ]; then say "$1 Merge now'), says
    assert sum(ln.strip().startswith("land ") for ln in lines) == 2


def test_premerge_override_names_the_task_and_passes(repo):
    res = _run(repo, PREMERGE_NOW=str(_at(12, 30)), PREMERGE_RUNS_CMD=_NO_RUN,
               PREMERGE_FREEZE_OK="3415")
    assert res.returncode == 0, res.stderr
    assert "OVERRIDDEN for task 3415" in res.stdout


def test_premerge_refuses_an_override_that_is_not_a_task_number(repo):
    res = _run(repo, PREMERGE_NOW=str(_at(12, 30)), PREMERGE_RUNS_CMD=_NO_RUN,
               PREMERGE_FREEZE_OK="yes please")
    assert res.returncode == 1 and "must be a task number" in res.stderr


# ── LBB-5a (task 4046): PREMERGE_MERGE_TEST=auto, engineering_practice.md 7b.9 ──
# Two harness traps (7b.9 "Fences"). `_run` copies os.environ, and pr-check sets both R8
# variables, so `_run_auto` drops both and sets only the ones a case names. `_run` sets
# PREMERGE_AFFECTED_CMD=true, and then R counts as true, so `_run_auto` clears it and each case
# commits a stub picker and a stub scripts/affected_tests.py that answers `--r8`.
# The names are built, never written out: a literal name makes this file an R8 file for
# `affected_tests.r8_files()`, and then the release R8 gate runs it (review of PR 2921, P3).
_R8_VARS = tuple(f"{p}_DATABASE_URL" for p in ("CUSTOMER_CONSOLE", "TENANT_LADDER"))
_R8_SUITE = "tests/unit/test_db_r8.py"
_PLAIN = "tests/unit/test_plain.py"
_SKIP_LINE = ("auto: no migration and no R8 suite in the merge. The trial merge, the fences, "
              "the type check and the green pr-check decide.")
_DB_FAIL = ('auto: the merge touches R8 suites, and the database is not exported. Run '
            '`eval "$(bash scripts/dev_db.sh --export)"`, then run premerge again. One R8 run '
            'at a time: dev_db uses one shared scratch database.')
# What a Windows Python writes: CRLF. A CR left on a path would make R false for every merge.
_R8_LIST = ("import sys\n"
            "sys.stdout.buffer.write(b'tests/unit/test_other_r8.py\\r\\n" + _R8_SUITE + "\\r\\n')\n")


def _run_auto(repo: Path, *args: str, db: tuple[str, ...] = (), **env: str) -> subprocess.CompletedProcess[str]:
    base = {k: v for k, v in _ENV.items() if k.upper() not in _R8_VARS}
    env = {"PREMERGE_MERGE_TEST": "auto", "PREMERGE_AFFECTED_CMD": "", "PREMERGE_RERUN_CMD": "true",
           "PREMERGE_PY": "python3", "PREMERGE_NOW": str(_at(10, 0)), "TMPDIR": _tmp(repo).as_posix(),
           **{v: "postgresql://stub/r8" for v in db}, **env}
    return subprocess.run([_BASH, SCRIPT.as_posix(), *args], cwd=repo, capture_output=True,
                          text=True, encoding="utf-8", env={**base, **env}, timeout=170)


def _picker_lists(*files: str) -> str:
    """A stub picker that prints these test files (CRLF) and puts none in the first tier."""
    out = "".join(f"{f}\\r\\n" for f in files)
    return ("import sys\na = sys.argv\nout = lambda flag: a[a.index(flag) + 1]\n"
            "open(out('--first-out'), 'w').write('0\\n')\n"
            "open(out('--note-out'), 'w').write('')\n"
            f"sys.stdout.buffer.write(b'{out}')\n")


def _stub_r8(repo: Path, body: str = _R8_LIST) -> None:
    (repo / "scripts").mkdir(exist_ok=True)
    (repo / "scripts" / "affected_tests.py").write_text(body, encoding="utf-8")
    _git(repo, "add", "scripts/affected_tests.py")
    _git(repo, "commit", "-q", "-m", "affected_tests stub")


def _auto_stubs(repo: Path, *picked: str, r8: str = _R8_LIST) -> Path:
    """The stub picker and the stub --r8 on the branch. It gives the fake pytest to pass."""
    _stub_picker(repo, _picker_lists(*picked))
    _stub_r8(repo, r8)
    return _fake_pytest(repo)


def _pytest_ran(repo: Path) -> str:
    log = repo.parent / "pytest-args"
    return log.read_text(encoding="utf-8") if log.exists() else ""


def test_auto_runs_step_4_for_a_migration_of_the_pr(repo):
    """Fence 1. M alone needs no database: the picker's list holds no R8 suite."""
    fake = _auto_stubs(repo, _PLAIN)
    _commit(repo, "infra/postgres/316_x.sql")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "auto: migration infra/postgres/316_x.sql" in res.stdout
    assert f"{_PLAIN}|" in _pytest_ran(repo) and "stage tests:" in res.stdout
    assert _SKIP_LINE not in res.stdout


def test_auto_runs_step_4_for_a_migration_of_main(repo):
    """Fence 2. The migration is on the main side only."""
    fake = _auto_stubs(repo, _PLAIN)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "infra/postgres/316_other.sql")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "auto: migration infra/postgres/316_other.sql" in res.stdout
    assert f"{_PLAIN}|" in _pytest_ran(repo)


def test_auto_runs_step_4_for_an_r8_suite_with_the_database_exported(repo):
    """Fence 3. The CRLF of the stub --r8 is stripped, so the suite matches."""
    fake = _auto_stubs(repo, _PLAIN, _R8_SUITE)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, db=_R8_VARS, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"auto: R8 suite {_R8_SUITE}" in res.stdout and "auto: migration" not in res.stdout
    assert f"{_R8_SUITE}|" in _pytest_ran(repo)


@pytest.mark.parametrize("with_migration", [False, True], ids=["r8-only", "migration-and-r8"])
@pytest.mark.parametrize("exported", _R8_VARS)
def test_auto_fails_on_an_r8_suite_with_one_database_variable_unset(repo, exported, with_migration):
    """Fence 4. Each variable alone is not enough. M does not lift the rule: --r8 runs for
    every behind merge, so the rule holds also when the PR adds a migration."""
    fake = _auto_stubs(repo, _R8_SUITE)
    _commit(repo, "infra/postgres/316_x.sql" if with_migration else "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, db=(exported,), PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 1, res.stdout + res.stderr
    assert _DB_FAIL in res.stderr
    missing = next(v for v in _R8_VARS if v != exported)
    assert f"auto: not exported: {missing}" in res.stdout
    assert _pytest_ran(repo) == "", "no test may run when the R8 suites would skip"


def test_auto_with_a_test_override_counts_r_as_true(repo):
    """7b.9: PREMERGE_AFFECTED_CMD set, R counts as true. So the database rule applies."""
    _both_sides_change_shared(repo)
    marker = repo.parent / "affected-ran"
    res = _run_auto(repo, PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 1 and _DB_FAIL in res.stderr and not marker.exists()
    res = _run_auto(repo, db=_R8_VARS, PREMERGE_AFFECTED_CMD=f"touch {marker.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert marker.exists() and "auto: R8 suite (PREMERGE_AFFECTED_CMD is set" in res.stdout


def test_auto_skips_step_4_with_no_migration_and_no_r8_suite(repo):
    """Fence 5. The list is not empty, so only auto keeps pytest from running."""
    fake = _auto_stubs(repo, _PLAIN)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _SKIP_LINE in res.stdout and "PASS" in res.stdout
    assert _pytest_ran(repo) == "", "step 4 ran with neither M nor R"
    assert "auto: migration" not in res.stdout and "auto: R8 suite" not in res.stdout


def test_auto_always_runs_the_type_check(repo):
    """Fence 6. Front-end files on both sides: the type check runs, and step 4 does not."""
    _frontend_pair(repo)
    fake = _auto_stubs(repo, _PLAIN)
    marker = repo.parent / "tsc-ran"
    res = _run_auto(repo, PREMERGE_TSC_CMD=f"touch {marker.as_posix()}",
                    PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert marker.exists() and "type check passed" in res.stdout
    assert _SKIP_LINE in res.stdout and _pytest_ran(repo) == ""


def test_auto_fails_with_no_picker(repo):
    """Fence 7, the absent case."""
    _stub_r8(repo)
    _advance_main(repo, "other.py")
    res = _run_auto(repo, db=_R8_VARS)
    assert res.returncode == 1, res.stdout
    assert "auto: scripts/premerge_select.py is not in the merge result" in res.stderr


@pytest.mark.parametrize(("body", "said"), [
    ("import sys\nsys.exit(3)\n", "`affected_tests.py --r8` failed (exit 3"),
    ("import sys\nsys.stdout.buffer.write(b'\\r\\n')\n", "`affected_tests.py --r8` printed no file"),
    ("import time\ntime.sleep(60)\n", "`affected_tests.py --r8` hit its cap of 5 s"),
], ids=["fails", "no-file", "cap"])
def test_auto_fails_when_the_r8_list_gives_no_answer(repo, body, said):
    """Fence 8, three cases. Each FAILs and names the command. No test runs after it."""
    fake = _auto_stubs(repo, _PLAIN, r8=body)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, db=_R8_VARS, PREMERGE_R8_TIMEOUT="5",
                    PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 1, res.stdout + res.stderr
    assert said in res.stderr
    assert _SKIP_LINE not in res.stdout and _pytest_ran(repo) == ""


def test_auto_with_a_head_that_holds_main_exits_at_once(repo):
    """Fence 9. The early exit comes before every auto step."""
    _commit(repo, "infra/postgres/316_feat.sql")
    res = _run_auto(repo)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "Merge now" in res.stdout and "auto:" not in res.stdout + res.stderr


def test_auto_with_both_sides_full_and_a_migration_runs_the_changed_tests(repo):
    """Fence 10. FULL is no trigger of its own. M is, and step 4 runs the changed tests."""
    fake = _auto_stubs(repo, "FULL", "tests/unit/test_changed.py")
    _commit(repo, "infra/postgres/316_x.sql")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "auto: migration infra/postgres/316_x.sql" in res.stdout
    assert "UNPROVEN in part. Both sides changed a file" in res.stdout
    assert "tests/unit/test_changed.py|" in _pytest_ran(repo)


def test_the_last_mode_flag_wins(repo):
    """Fence 11. The default and --no-tests keep their tests above, unchanged."""
    _auto_stubs(repo, _PLAIN)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    no_tests = "did not run (PREMERGE_MERGE_TEST=0 or --no-tests)"
    for args, mode in ((("--auto-tests", "--no-tests"), "1"), (("--no-tests",), "auto")):
        res = _run_auto(repo, *args, PREMERGE_MERGE_TEST=mode, PREMERGE_PYTEST_CMD="false")
        assert res.returncode == 0, res.stdout + res.stderr
        assert no_tests in res.stdout and "auto:" not in res.stdout, args
    for args, mode in ((("--no-tests", "--auto-tests"), "1"), (("--auto-tests",), "0")):
        res = _run_auto(repo, *args, PREMERGE_MERGE_TEST=mode, PREMERGE_PYTEST_CMD="false")
        assert res.returncode == 0, res.stdout + res.stderr
        assert _SKIP_LINE in res.stdout and no_tests not in res.stdout, args
    res = _run_auto(repo, "--auto-tests", "--with-tests", PREMERGE_PYTEST_CMD="true")
    assert "auto:" not in res.stdout and "running the tests both sides can affect" in res.stdout


def test_auto_with_step_4_at_its_cap_is_unproven(repo):
    """Fence 12. A cap hit at the step's own cap is UNPROVEN with exit 0, as the default."""
    _auto_stubs(repo, _PLAIN)
    slow = _bash_stub(repo, "slow_pytest.sh", "sleep 30\n")
    _commit(repo, "infra/postgres/316_x.sql")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_TEST_TIMEOUT="1", PREMERGE_PYTEST_CMD=slow)
    assert res.returncode == 0, res.stdout + res.stderr
    assert "UNPROVEN. The affected tests passed no verdict in 1s" in res.stdout


def test_auto_fails_with_no_picker_where_the_default_passes(repo):
    """Fence 13. The default says UNPROVEN and exits 0. auto is stricter."""
    _stub_r8(repo)
    _advance_main(repo, "other.py")
    default = _run(repo, PREMERGE_AFFECTED_CMD="")
    assert default.returncode == 0, default.stdout + default.stderr
    assert "UNPROVEN. scripts/premerge_select.py is not in the merge result" in default.stdout
    res = _run_auto(repo, db=_R8_VARS)
    assert res.returncode == 1, res.stdout
    assert "auto: scripts/premerge_select.py is not in the merge result" in res.stderr


def test_auto_with_an_empty_picker_list_is_unproven(repo):
    """Review of PR 2921, P3: where the default says UNPROVEN, auto says it too, not the skip line."""
    fake = _auto_stubs(repo)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "UNPROVEN. The selector picked no test" in res.stdout
    assert _SKIP_LINE not in res.stdout and _pytest_ran(repo) == ""


def test_auto_with_both_sides_full_and_neither_m_nor_r_is_unproven(repo):
    fake = _auto_stubs(repo, "FULL", "tests/unit/test_changed.py")
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "UNPROVEN. Both sides changed a file that makes every test affected" in res.stdout
    assert _SKIP_LINE not in res.stdout and _pytest_ran(repo) == ""


def test_auto_counts_an_empty_database_variable_as_unset(repo):
    fake = _auto_stubs(repo, _R8_SUITE)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "other.py")
    res = _run_auto(repo, db=_R8_VARS, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}",
                    **{_R8_VARS[1]: ""})
    assert res.returncode == 1, res.stdout + res.stderr
    assert _DB_FAIL in res.stderr and _pytest_ran(repo) == ""


def test_auto_counts_a_customer_console_file_as_a_migration(repo):
    fake = _auto_stubs(repo, _PLAIN)
    _commit(repo, "a_feat.py")
    _advance_main(repo, "infra/customer_console/020_x.sql")
    res = _run_auto(repo, PREMERGE_PYTEST_CMD=f"bash {fake.as_posix()}")
    assert res.returncode == 0, res.stdout + res.stderr
    assert "auto: migration infra/customer_console/020_x.sql" in res.stdout
    assert f"{_PLAIN}|" in _pytest_ran(repo)


# ── Step 0c: the process fences that the Lint job saw fail (task 5619) ─────
# The shards skip each process fence, and Lint only warns on one. PR 3953 merged
# past that warning on 2026-12-08 and turned main red. The step names each failed
# process-fence test, says NEW or OLD against main, and never changes the exit code.
_PF = "tests/unit/test_pf.py::test_parity"
_PF_BANNER = "READ BEFORE gh pr merge: the process fences"


def _lint_log(repo: Path, *lines: str) -> str:
    """A Lint log as GitHub serves it: a time stamp before each line."""
    _commit(repo, "tests/fences.json",
            '{"python": {"safety": ["tests/unit/test_safe.py"], "process": ["tests/unit/test_pf.py"]}}\n')
    path = repo.parent / "lint.log"
    path.write_text("".join(f"2026-12-08T04:37:33.0000000Z {ln}\n" for ln in lines), encoding="utf-8")
    return path.as_posix()


def test_a_process_fence_that_passes_on_main_is_new_and_printed_before_the_pass(repo):
    log = _lint_log(repo, f"FAILED {_PF} - AssertionError: no decision")
    _advance_main(repo, "other.py")
    res = _run(repo, "--no-tests", PREMERGE_LINT_LOG=log, PREMERGE_PF_BASE_CMD="true")
    assert res.returncode == 0, res.stdout + res.stderr
    assert res.stderr.count(_PF_BANNER) == 2
    assert f"NEW  {_PF}" in res.stderr and "this merge turns it red" in res.stderr
    # The PASS line comes after the second copy of the block.
    assert "PASS." in res.stdout


def test_a_process_fence_that_fails_on_main_too_is_old(repo):
    log = _lint_log(repo, f"FAILED {_PF} - AssertionError")
    res = _run(repo, PREMERGE_LINT_LOG=log, PREMERGE_PF_BASE_CMD="cat")
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"OLD  {_PF}" in res.stderr and f"NEW  {_PF}" not in res.stderr


def test_a_failed_test_outside_the_process_list_is_not_named(repo):
    log = _lint_log(repo, "FAILED tests/unit/test_safe.py::test_x - boom", "FAILED tests/unit/test_other.py::test_y")
    res = _run(repo, PREMERGE_LINT_LOG=log, PREMERGE_PF_BASE_CMD="true")
    assert res.returncode == 0, res.stdout + res.stderr
    assert _PF_BANNER not in res.stderr
    assert "reports no failed process-fence test" in res.stdout


def test_a_base_run_with_no_verdict_says_so(repo):
    log = _lint_log(repo, f"FAILED {_PF}")
    res = _run(repo, PREMERGE_LINT_LOG=log, PREMERGE_PF_BASE_CMD="exit 3")
    assert res.returncode == 0, res.stdout + res.stderr
    assert f"?    {_PF}" in res.stderr and "gave no verdict" in res.stderr


def test_an_unreadable_lint_job_is_unproven_in_the_block(repo):
    bindir = repo.parent / "bin"
    bindir.mkdir()
    (bindir / "gh").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (bindir / "gh").chmod(0o755)
    env = {k: v for k, v in _ENV.items() if k != "PREMERGE_LINT_LOG"}
    env.update({"PREMERGE_MERGE_TEST": "0", "PREMERGE_NOW": str(_at(10, 0)),
                "PATH": f"{bindir}{os.pathsep}{os.environ['PATH']}"})
    res = subprocess.run([_BASH, SCRIPT.as_posix()], cwd=repo, capture_output=True,
                         text=True, encoding="utf-8", env=env, timeout=120)
    assert res.returncode == 0, res.stdout + res.stderr
    assert _PF_BANNER in res.stderr and "UNPROVEN. No finished Lint job" in res.stderr
