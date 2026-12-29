"""Fence of scripts/home_server/clean_pytest_tmp.sh (task 4672).

A killed pytest run leaves its temp folder, and on 2026-12-25 such folders filled
the disk of aroh-dev-1. The script deletes files, so most cases here prove what it
does NOT delete. Each case works in a base folder of its own.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="the script runs on the Linux boxes")

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "home_server" / "clean_pytest_tmp.sh"
HOUR = 3600


def _gone_pid() -> int:
    p = subprocess.Popen(["true"])
    p.wait()
    return p.pid


def _folder(base: Path, name: str, hours: float = 7, lock: int | None = None) -> Path:
    d = base / name
    (d / "test_a0").mkdir(parents=True)
    (d / "test_a0" / "file").write_text("x", encoding="utf-8")
    if lock is not None:
        (d / ".lock").write_text(str(lock), encoding="utf-8")
    _age(d, hours)
    return d


def _age(d: Path, hours: float) -> None:
    at = time.time() - hours * HOUR
    for p in [*d.rglob("*"), d]:
        os.utime(p, (at, at), follow_symlinks=False)


def _clean(base: Path, *args: str, **env: str) -> str:
    """Run the script on `base`. Return what its log says."""
    log = base.parent / f"{base.name}.log"
    env = {**os.environ, "PYTEST_TMP_BASE": str(base), "CLEAN_PYTEST_LOG": str(log), **env}
    done = subprocess.run(["bash", str(SCRIPT), *args], env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    return log.read_text(encoding="utf-8") if log.exists() else ""


def test_an_old_folder_of_a_dead_run_goes(tmp_path: Path) -> None:
    dead = _folder(tmp_path, "pytest-7", lock=_gone_pid())
    no_lock = _folder(tmp_path, "pytest-8")
    closed = _folder(tmp_path, "pytest-9")
    (closed / "test_a0").chmod(0)  # some tests take the rights away
    said = _clean(tmp_path)
    assert not dead.exists() and not no_lock.exists()
    # `find` cannot read this one in full, so it stays for a person.
    (closed / "test_a0").chmod(0o700) if closed.exists() else None
    assert closed.exists()
    assert [ln.split(" removed ")[1] for ln in said.splitlines()] == [str(dead), str(no_lock)]
    assert not list(tmp_path.glob("garbage-*"))


def test_the_folder_of_this_user_is_found_with_no_help(tmp_path: Path) -> None:
    """The other cases name the folder. This one proves the default name."""
    user = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    old = _folder(tmp_path / f"pytest-of-{user}", "pytest-7")
    _clean(tmp_path, TMPDIR=f"{tmp_path}/", PYTEST_TMP_BASE="")
    assert not old.exists()


def test_a_file_outside_keeps_its_rights(tmp_path: Path) -> None:
    """A git clone in a test folder shares its files with the source repo by hard links."""
    base = tmp_path / "base"
    old = _folder(base, "pytest-7")
    outside = tmp_path / "object"
    outside.write_text("x", encoding="utf-8")
    outside.chmod(0o400)
    os.link(outside, old / "test_a0" / "object")
    (old / "test_a0").chmod(0o500)
    _age(old, 7)
    _clean(base)
    assert not old.exists()
    assert not list(base.glob("garbage-*")), "a folder with closed rights went in full"
    assert outside.stat().st_mode & 0o777 == 0o400


def test_a_folder_that_was_cut_goes_with_the_next_run(tmp_path: Path) -> None:
    rest = _folder(tmp_path, "garbage-clean-1-7", hours=0)
    other = _folder(tmp_path, "garbage-5f0c")  # of pytest itself
    _clean(tmp_path)
    assert not rest.exists() and other.exists()


def test_a_live_run_keeps_its_folder(tmp_path: Path) -> None:
    live = _folder(tmp_path, "pytest-7", hours=30, lock=os.getpid())
    of_another_user = _folder(tmp_path, "pytest-8", hours=30, lock=1)
    _clean(tmp_path)
    assert live.exists() and of_another_user.exists()


@pytest.mark.parametrize("text", ["", "no number"])
def test_a_lock_that_says_nothing_keeps_the_folder(tmp_path: Path, text: str) -> None:
    odd = _folder(tmp_path, "pytest-7")
    (odd / ".lock").write_text(text, encoding="utf-8")
    _age(odd, 30)
    _clean(tmp_path)
    assert odd.exists()


def test_a_change_in_the_last_six_hours_keeps_the_folder(tmp_path: Path) -> None:
    young = _folder(tmp_path, "pytest-7", hours=5)
    deep = _folder(tmp_path, "pytest-8")
    five = time.time() - 5 * HOUR
    os.utime(deep / "test_a0" / "file", (five, five))  # only one file deep inside is new
    _clean(tmp_path)
    assert young.exists() and deep.exists()


def test_a_date_in_the_future_is_no_change(tmp_path: Path) -> None:
    faked = _folder(tmp_path, "pytest-7")
    later = time.time() + 900 * HOUR
    os.utime(faked / "test_a0" / "file", (later, later))
    _clean(tmp_path)
    assert not faked.exists()


@pytest.mark.parametrize("path", ["real", "slash", "link"])
@pytest.mark.parametrize("how", ["stands in it", "names it"])
def test_a_program_that_uses_the_folder_keeps_it(tmp_path: Path, how: str, path: str) -> None:
    """/proc shows the real path, and TMPDIR can hold a link or a double slash."""
    link = tmp_path.parent / f"{tmp_path.name}-link"
    link.symlink_to(tmp_path.parent)
    base = {"real": tmp_path, "slash": f"{tmp_path.parent}//{tmp_path.name}", "link": link / tmp_path.name}[path]
    used, other = _folder(tmp_path, "pytest-70"), _folder(tmp_path, "pytest-7")
    program = (subprocess.Popen(["sleep", "60"], cwd=used / "test_a0") if how == "stands in it"
               else subprocess.Popen(["bash", "-c", "sleep 60; :", str(used / "test_a0")]))
    try:
        _clean(tmp_path, PYTEST_TMP_BASE=str(base))
    finally:
        program.kill()
        program.wait()
    assert used.exists()
    assert not other.exists(), "pytest-7 is not pytest-70"


def test_a_program_that_it_cannot_read_hides_no_other(tmp_path: Path) -> None:
    """The readlink of Ubuntu 26.04 stops at the first path that it cannot read (task 6958).

    pr-check runs on 24.04, so this case brings a readlink that stops in the same way."""
    base, stops = tmp_path / "base", tmp_path / "bin"
    stops.mkdir()
    (stops / "readlink").write_text(
        '#!/bin/sh\ncase "$1" in -*) exec /usr/bin/readlink "$@" ;; esac\n'
        '/usr/bin/readlink /nonexistent || exit 1\n', encoding="utf-8")
    (stops / "readlink").chmod(0o755)
    used, other = _folder(base, "pytest-70"), _folder(base, "pytest-7")
    program = subprocess.Popen(["sleep", "60"], cwd=used / "test_a0")
    try:
        _clean(base, PATH=f"{stops}:{os.environ['PATH']}")
    finally:
        program.kill()
        program.wait()
    assert used.exists() and not other.exists()


def test_only_the_run_folders_go(tmp_path: Path) -> None:
    outside = _folder(tmp_path / "outside", "pytest-5")
    base = tmp_path / "base"
    base.mkdir()
    kept = [_folder(base, n) for n in ("pytest-abc", "pytest-1x", "other", "pytest-")]
    current = _folder(base, "pytest-3")
    (base / "pytest-current").symlink_to(current)
    (base / "pytest-4").symlink_to(outside)
    linked_base = tmp_path / "linked"
    linked_base.symlink_to(tmp_path / "outside")
    _clean(linked_base)
    assert outside.exists(), "a base that is a link is not the folder that pytest made"
    inner = _folder(base, "pytest-6")
    (inner / "link").symlink_to(outside)
    _age(inner, 7)
    at = time.time() - 7 * HOUR
    os.utime(base / "pytest-4", (at, at), follow_symlinks=False)
    (base / "garbage-clean-1-9").symlink_to(outside)
    _clean(base)
    assert all(k.exists() for k in [*kept, current, outside]) and (base / "pytest-4").is_symlink()
    assert (base / "garbage-clean-1-9").is_symlink()
    assert (outside / "test_a0" / "file").exists() and not inner.exists()


def test_a_time_limit_of_zero_and_no_base_change_nothing(tmp_path: Path) -> None:
    old = _folder(tmp_path, "pytest-7")
    _clean(tmp_path, "0")
    assert old.exists()
    _clean(tmp_path / "missing")


def test_no_home_and_no_log_folder_stop_nothing(tmp_path: Path) -> None:
    old = _folder(tmp_path, "pytest-7")
    env = {k: v for k, v in os.environ.items() if k not in ("HOME", "CLEAN_PYTEST_LOG")}
    done = subprocess.run(["bash", str(SCRIPT)], env={**env, "PYTEST_TMP_BASE": str(tmp_path)},
                          capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (0, "", "") and not old.exists()


def test_two_never_run_at_once(tmp_path: Path) -> None:
    old = _folder(tmp_path, "pytest-7")
    holder = subprocess.Popen(["bash", "-c", 'exec 9<"$0"; flock 9; echo held; exec sleep 60', str(tmp_path)],
                              stdout=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline() == "held\n"
        _clean(tmp_path)
        assert old.exists()
    finally:
        holder.kill()
        holder.wait()
    _clean(tmp_path)
    assert not old.exists()


def test_it_keeps_no_descriptor_of_its_caller(tmp_path: Path) -> None:
    """A caller can hold a lock on one, and the clean-up can outlive the caller."""
    # fd 8 is the write end of a pipe. The read ends only when nobody holds it.
    for i in range(2):
        _folder(tmp_path / "base", f"pytest-{i}")
    slow = tmp_path / "bin"
    slow.mkdir()
    (slow / "find").write_text("#!/bin/sh\nsleep 10\nexit 1\n", encoding="utf-8")
    (slow / "find").chmod(0o755)
    env = {**os.environ, "PATH": f"{slow}:{os.environ['PATH']}", "PYTEST_TMP_BASE": str(tmp_path / "base")}
    began = time.monotonic()
    subprocess.run(["bash", "-c", '{ bash "$0" 30 8>&1 >/dev/null 2>&1 & } | cat', str(SCRIPT)],
                   env=env, check=True, timeout=60)
    assert time.monotonic() - began < 8


def test_it_ends_near_its_limit(tmp_path: Path) -> None:
    old = _folder(tmp_path, "pytest-7")
    slow = tmp_path / "bin"
    slow.mkdir()
    (slow / "rm").write_text("#!/bin/sh\nexec sleep 30\n", encoding="utf-8")
    (slow / "rm").chmod(0o755)
    began = time.monotonic()
    _clean(tmp_path, "2", PATH=f"{slow}:{os.environ['PATH']}")
    assert time.monotonic() - began < 6 and not old.exists()
    assert list(tmp_path.glob("garbage-clean-*")), "the rest waits for the next run"


def test_a_heavy_job_starts_it_and_does_not_wait_for_it(tmp_path: Path) -> None:
    base = tmp_path / "base"
    old = _folder(base, "pytest-7", lock=_gone_pid())
    (tmp_path / "meminfo").write_text("MemAvailable: 9000000 kB\n", encoding="utf-8")
    env = {**os.environ, "PYTEST_TMP_BASE": str(base), "HEAVY_DIR": str(tmp_path / "slots"),
           "HEAVY_LOG": str(tmp_path / "log"), "HEAVY_MEMINFO": str(tmp_path / "meminfo"),
           "HEAVY_SYSTEMD_RUN": "0", "HEAVY_NESTED": "0", "HEAVY_CGROUP_ROOT": str(tmp_path / "cg"),
           "HEAVY_CGROUP_PATH": "/none", "HEAVY_POLL_S": "0.2", "CLEAN_PYTEST_LOG": str(tmp_path / "removed")}
    env.pop("HEAVY_CLEAN", None)
    heavy = ["bash", str(REPO / "scripts/home_server/heavy.sh"), "--", "sh", "-c", "echo ran; exit 7"]
    off = subprocess.run(heavy, env={**env, "HEAVY_CLEAN": "0"}, capture_output=True, text=True, timeout=60)
    time.sleep(1)
    assert off.returncode == 7 and old.exists()
    # The code and the output are the ones of the job, and nothing of the clean-up.
    done = subprocess.run(heavy, env=env, capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout, done.stderr) == (7, "ran\n", "")
    end = time.monotonic() + 30
    while old.exists():
        assert time.monotonic() < end, "heavy.sh did not start the clean-up"
        time.sleep(0.1)
    # A clean-up that hangs does not hold the job.
    slow = tmp_path / "bin"
    slow.mkdir()
    (slow / "flock").write_text('#!/bin/sh\ncase "$2" in 9) exec sleep 20 ;; esac\nexec /usr/bin/flock "$@"\n',
                                encoding="utf-8")
    (slow / "flock").chmod(0o755)
    began = time.monotonic()
    done = subprocess.run(heavy, env={**env, "PATH": f"{slow}:{os.environ['PATH']}"}, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 7 and time.monotonic() - began < 15
