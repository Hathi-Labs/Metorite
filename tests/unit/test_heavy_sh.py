"""Fence of scripts/home_server/heavy.sh and box_health.sh (BOX-RES, task 4235).

heavy.sh runs a heavy job in one of N slots, after MemAvailable rises over a
floor. These tests run it with a fake /proc/meminfo and no systemd, on short
sleeps, and read the wait times from its log.
"""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
HEAVY = REPO / "scripts" / "home_server" / "heavy.sh"
HEALTH = REPO / "scripts" / "home_server" / "box_health.sh"
GB = 1024 * 1024  # kB


def meminfo(path: Path, avail_kb: int) -> None:
    path.write_text(f"MemTotal: {24 * GB} kB\nMemAvailable: {avail_kb} kB\n"
                    f"SwapTotal: {16 * GB} kB\nSwapFree: {15 * GB} kB\n", encoding="utf-8")


@pytest.fixture
def env(tmp_path):
    mem = tmp_path / "meminfo"
    meminfo(mem, 8 * GB)
    e = {**os.environ, "HEAVY_DIR": str(tmp_path / "slots"), "HEAVY_LOG": str(tmp_path / "heavy.tsv"),
         "HEAVY_MEMINFO": str(mem), "HEAVY_POLL_S": "0.2", "HEAVY_SYSTEMD_RUN": "0"}
    return e, tmp_path, mem


def log_rows(tmp: Path) -> list[list[str]]:
    p = tmp / "heavy.tsv"
    return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def start(e, *cmd, **kw):
    return subprocess.Popen(["bash", str(HEAVY), "--", *cmd], env={**e, **kw}, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True)


def test_three_slots_run_and_a_fourth_job_waits(env):
    e, tmp, _ = env
    jobs = [start(e, "sleep", "2") for _ in range(4)]
    for j in jobs:
        j.wait(timeout=60)
    rows = log_rows(tmp)
    assert len(rows) == 4 and all(r[5] == "0" for r in rows)
    waits = sorted(int(r[3]) for r in rows)
    assert waits[:3] == [0, 0, 0] and waits[3] >= 1  # the 4th waited for a slot
    assert sorted(r[2] for r in rows).count("1") >= 1 and {r[2] for r in rows} <= {"1", "2", "3"}


def test_the_slot_count_is_a_setting(env):
    e, tmp, _ = env
    jobs = [start(e, "sleep", "1", HEAVY_SLOTS="1") for _ in range(2)]
    for j in jobs:
        j.wait(timeout=60)
    assert sorted(int(r[3]) for r in log_rows(tmp))[1] >= 1


def test_a_job_waits_while_memory_is_under_the_floor(env):
    e, tmp, mem = env
    meminfo(mem, 2 * GB)  # under the 4 GB floor
    job = start(e, "true")
    time.sleep(1.5)
    assert job.poll() is None, "the job ran under the memory floor"
    meminfo(mem, 6 * GB)
    job.wait(timeout=30)
    [row] = log_rows(tmp)
    assert int(row[3]) >= 1 and row[5] == "0"
    assert "under the floor of 4096 MB" in job.stderr.read()


def test_the_exit_code_is_the_commands(env):
    e, tmp, _ = env
    assert subprocess.run(["bash", str(HEAVY), "--", "sh", "-c", "exit 7"], env=e).returncode == 7
    assert log_rows(tmp)[0][5] == "7"


def test_a_background_child_does_not_keep_the_slot(env):
    e, tmp, _ = env
    one = {"HEAVY_SLOTS": "1"}
    pidfile = tmp / "child.pid"
    first = subprocess.run(["bash", str(HEAVY), "--", "sh", "-c",
                            f"sleep 20 >/dev/null 2>&1 & echo $! > {pidfile}"],
                           env={**e, **one}, timeout=30)
    assert first.returncode == 0
    try:
        t = time.time()
        subprocess.run(["bash", str(HEAVY), "--", "true"], env={**e, **one}, timeout=30, check=True)
        assert time.time() - t < 5, "the left background process held the only slot"
    finally:
        os.kill(int(pidfile.read_text(encoding="utf-8")), 15)


def test_a_tab_in_the_command_cannot_break_the_log(env):
    e, tmp, _ = env
    subprocess.run(["bash", str(HEAVY), "--", "echo", "a\tb"], env=e, check=True, capture_output=True)
    assert len(log_rows(tmp)[0]) == 8


def test_no_command_is_a_usage_error(env):
    e, _, _ = env
    assert subprocess.run(["bash", str(HEAVY)], env=e, capture_output=True).returncode == 2


def test_box_health_writes_one_line_with_slots_and_queue(env, tmp_path):
    e, _, _ = env
    pressure = tmp_path / "pressure"
    pressure.mkdir()
    for f in ("cpu", "memory", "io"):
        (pressure / f).write_text("some avg10=1.00 avg60=12.50 avg300=3.00 total=1\n"
                                  "full avg10=0.50 avg60=6.25 avg300=1.00 total=1\n", encoding="utf-8")
    claude = tmp_path / "claude"
    claude.write_text('#!/bin/sh\necho \'[{"state":"working"},{"state":"blocked"}]\'\n', encoding="utf-8")
    claude.chmod(0o755)
    keeper = tmp_path / "keeper.log"
    keeper.write_text("2026-11-28 18:23:24Z lane-a: usage limit, no wake before 19:00 UTC\n", encoding="utf-8")
    out = tmp_path / "health.tsv"
    held = start(e, "sleep", "3")  # one busy slot
    time.sleep(0.8)
    subprocess.run(["bash", str(HEALTH)], check=True, timeout=60, env={
        **e, "BOX_HEALTH_OUT": str(out), "BOX_HEALTH_PRESSURE": str(pressure),
        "BOX_HEALTH_CLAUDE": str(claude), "BOX_HEALTH_KEEPER_LOG": str(keeper),
        # A temp HOME holds no runner token, so the run sends no record (IDLE-6b).
        "HOME": str(tmp_path)})
    held.wait(timeout=30)
    [row] = [ln.split("\t") for ln in out.read_text(encoding="utf-8").splitlines()]
    assert len(row) == 15
    assert row[1:6] == ["12.50", "12.50", "6.25", "12.50", "6.25"]
    assert row[6] == str(8 * 1024) and row[7] == "1024"
    assert row[9:12] == ["1", "3", "0"]  # one slot busy, 3 slots, no queue
    assert row[12:14] == ["2", "1"] and row[14] == "limited:1"


def _fake_docker(tmp_path: Path, names: list[str]) -> dict:
    """A docker that lists *names* as running and starts nothing else."""
    bin_ = tmp_path / "bin"
    bin_.mkdir(exist_ok=True)
    calls = tmp_path / "docker.calls"
    listing = "\\n".join(names)
    (bin_ / "docker").write_text(
        "#!/bin/sh\n"
        f'echo "$*" >> "{calls}"\n'
        'case "$1" in\n'
        "  info) exit 0 ;;\n"
        f'  ps) printf "{listing}\\n" ;;\n'
        '  inspect) echo false ;;\n'
        "  rm) exit 0 ;;\n"
        "  run) exit 0 ;;\n"
        "esac\n", encoding="utf-8")
    (bin_ / "docker").chmod(0o755)
    return {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "METORITE_BOX_LIMITS": "1",
            "METORITE_SCRATCH_LOG_DIR": str(tmp_path), "METORITE_SCRATCH_LEASE_DIR": str(tmp_path / "lease")}


SETS = ["metorite-scratch-console", "metorite-scratch-tenant",
        "metorite-scratch-console-s3", "metorite-scratch-tenant-s3",
        "metorite-scratch-console-s5", "metorite-scratch-tenant-s5"]


def test_dev_db_refuses_a_fourth_scratch_set_on_the_box(tmp_path):
    env = _fake_docker(tmp_path, SETS)
    res = subprocess.run(["bash", str(REPO / "scripts" / "dev_db.sh")], capture_output=True, text=True,
                         timeout=60, env={**env, "METORITE_SCRATCH_SLOT": "7"})
    assert res.returncode == 1
    assert "3 scratch sets run on this box already" in res.stdout + res.stderr
    assert not any(ln.startswith("run ") for ln in (tmp_path / "docker.calls").read_text().splitlines())


def test_dev_db_cap_is_off_away_from_the_box_and_counts_no_own_set(tmp_path):
    env = _fake_docker(tmp_path, SETS)
    for extra in ({"METORITE_BOX_LIMITS": "0", "METORITE_SCRATCH_SLOT": "7"},
                  {"METORITE_SCRATCH_SLOT": "5"}):  # slot 5 runs already: not a new set
        res = subprocess.run(["bash", str(REPO / "scripts" / "dev_db.sh")], capture_output=True, text=True,
                             timeout=60, env={**env, **extra})
        assert "scratch sets run on this box already" not in res.stdout + res.stderr, extra


def test_dev_db_cap_counts_a_two_digit_slot_and_no_own_one(tmp_path):
    """Task 4699: a -s10 or -s11 set counts toward the cap, and the own slot does not."""
    sets = ["metorite-scratch-console-s10", "metorite-scratch-tenant-s10",
            "metorite-scratch-console-s11", "metorite-scratch-tenant-s11",
            "metorite-scratch-console-s3", "metorite-scratch-tenant-s3"]
    env = _fake_docker(tmp_path, sets)
    res = subprocess.run(["bash", str(REPO / "scripts" / "dev_db.sh")], capture_output=True, text=True,
                         timeout=60, env={**env, "METORITE_SCRATCH_SLOT": "12"})
    assert res.returncode == 1
    assert "3 scratch sets run on this box already" in res.stdout + res.stderr
    res = subprocess.run(["bash", str(REPO / "scripts" / "dev_db.sh")], capture_output=True, text=True,
                         timeout=60, env={**env, "METORITE_SCRATCH_SLOT": "10"})
    assert "scratch sets run on this box already" not in res.stdout + res.stderr
