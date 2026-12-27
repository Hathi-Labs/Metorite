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


def _clean(base: Path, *args: str) -> str:
    done = subprocess.run(["bash", str(SCRIPT), *args], env={**os.environ, "PYTEST_TMP_BASE": str(base)},
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stderr


def test_an_old_folder_of_a_dead_run_goes(tmp_path: Path) -> None:
    dead = _folder(tmp_path, "pytest-7", lock=_gone_pid())
    no_lock = _folder(tmp_path, "pytest-8")
    closed = _folder(tmp_path, "pytest-9")
    (closed / "test_a0").chmod(0)  # some tests take the rights away
    said = _clean(tmp_path)
    assert not dead.exists() and not no_lock.exists()
    # `find` cannot read this one in full, so it stays for a person.
    (closed / "test_a0").chmod(0o700) if closed.exists() else None
    assert closed.exists() and "removed 2 old pytest folders" in said


def test_a_live_run_keeps_its_folder(tmp_path: Path) -> None:
    live = _folder(tmp_path, "pytest-7", hours=30, lock=os.getpid())
    _clean(tmp_path)
    assert live.exists()


def test_a_change_in_the_last_six_hours_keeps_the_folder(tmp_path: Path) -> None:
    young = _folder(tmp_path, "pytest-7", hours=5)
    deep = _folder(tmp_path, "pytest-8")
    os.utime(deep / "test_a0" / "file")  # only one file deep inside is new
    _clean(tmp_path)
    assert young.exists() and deep.exists()


def test_a_date_in_the_future_is_no_change(tmp_path: Path) -> None:
    faked = _folder(tmp_path, "pytest-7")
    later = time.time() + 900 * HOUR
    os.utime(faked / "test_a0" / "file", (later, later))
    _clean(tmp_path)
    assert not faked.exists()


@pytest.mark.parametrize("how", ["stands in it", "names it"])
def test_a_program_that_uses_the_folder_keeps_it(tmp_path: Path, how: str) -> None:
    used, other = _folder(tmp_path, "pytest-70"), _folder(tmp_path, "pytest-7")
    program = (subprocess.Popen(["sleep", "60"], cwd=used / "test_a0") if how == "stands in it"
               else subprocess.Popen(["bash", "-c", "sleep 60; :", str(used / "test_a0")]))
    try:
        _clean(tmp_path)
    finally:
        program.kill()
        program.wait()
    assert used.exists()
    assert not other.exists(), "pytest-7 is not pytest-70"


def test_only_the_run_folders_go(tmp_path: Path) -> None:
    outside = _folder(tmp_path / "outside", "pytest-5")
    base = tmp_path / "base"
    base.mkdir()
    kept = [_folder(base, n) for n in ("pytest-abc", "pytest-1x", "other", "pytest-")]
    current = _folder(base, "pytest-3")
    (base / "pytest-current").symlink_to(current)
    (base / "pytest-4").symlink_to(outside)
    inner = _folder(base, "pytest-6")
    (inner / "link").symlink_to(outside)
    _age(inner, 7)
    _clean(base)
    assert all(k.exists() for k in [*kept, current, outside])
    assert (outside / "test_a0" / "file").exists() and not inner.exists()


def test_a_time_limit_of_zero_and_no_base_change_nothing(tmp_path: Path) -> None:
    old = _folder(tmp_path, "pytest-7")
    _clean(tmp_path, "0")
    assert old.exists()
    _clean(tmp_path / "missing")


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


def test_a_heavy_job_starts_it_and_does_not_wait_for_it(tmp_path: Path) -> None:
    base = tmp_path / "base"
    old = _folder(base, "pytest-7", lock=_gone_pid())
    (tmp_path / "meminfo").write_text("MemAvailable: 9000000 kB\n", encoding="utf-8")
    env = {**os.environ, "PYTEST_TMP_BASE": str(base), "HEAVY_DIR": str(tmp_path / "slots"),
           "HEAVY_LOG": str(tmp_path / "log"), "HEAVY_MEMINFO": str(tmp_path / "meminfo"),
           "HEAVY_SYSTEMD_RUN": "0", "HEAVY_NESTED": "0", "HEAVY_CGROUP_ROOT": str(tmp_path / "cg"),
           "HEAVY_CGROUP_PATH": "/none", "HEAVY_POLL_S": "0.2"}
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
