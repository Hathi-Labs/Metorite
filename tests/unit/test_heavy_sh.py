"""Fence of scripts/home_server/heavy.sh and box_health.sh (BOX-RES, task 4235).

heavy.sh runs a heavy job in one of N slots, after the free memory rises over a
floor. These tests run it with a fake /proc/meminfo, a fake cgroup tree and no
systemd, on short sleeps, and read the wait times from its log. The last part
runs the real premerge.sh and proves that it takes one slot (task 6664).
"""

from __future__ import annotations

import os
import signal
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
         "HEAVY_MEMINFO": str(mem), "HEAVY_POLL_S": "0.2", "HEAVY_SYSTEMD_RUN": "0",
         # The box may run these cases inside a heavy.sh, under a real user limit.
         "HEAVY_NESTED": "0", "HEAVY_CGROUP_ROOT": str(tmp_path / "cgroup"), "HEAVY_CGROUP_PATH": "/none"}
    for k in ("HEAVY_SLOTS", "HEAVY_MEM_FLOOR_MB", "HEAVY_EXTRA_ROOM_MB", "PREMERGE_HEAVY"):  # a lane may export these
        e.pop(k, None)
    return e, tmp_path, mem


def log_rows(tmp: Path) -> list[list[str]]:
    p = tmp / "heavy.tsv"
    return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []


def start(e, *cmd, start_new_session=False, **kw):
    return subprocess.Popen(["bash", str(HEAVY), "--", *cmd], env={**e, **kw}, stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE, text=True, start_new_session=start_new_session)


def test_three_slots_run_and_a_fourth_job_waits(env):
    e, tmp, _ = env
    jobs = [start(e, "sleep", "5") for _ in range(4)]
    for j in jobs:
        j.wait(timeout=60)
    rows = log_rows(tmp)
    assert len(rows) == 4 and all(r[5] == "0" for r in rows)
    waits = sorted(int(r[3]) for r in rows)
    # The 4th waited for a slot. On a loaded box a start alone can take 1 or 2 s.
    assert waits[2] <= 2 and waits[3] >= waits[2] + 2
    assert sorted(r[2] for r in rows).count("1") >= 1 and {r[2] for r in rows} <= {"1", "2", "3"}


def test_the_slot_count_is_a_setting(env):
    e, tmp, _ = env
    jobs = [start(e, "sleep", "1", HEAVY_SLOTS="1") for _ in range(2)]
    for j in jobs:
        j.wait(timeout=60)
    assert sorted(int(r[3]) for r in log_rows(tmp))[1] >= 1


def _queue(e, tmp: Path, n: int, **kw) -> list[subprocess.Popen]:
    """One job holds the only slot. Then n jobs come, one after the other."""
    jobs = [start(e, "sleep", "12", HEAVY_SLOTS="1")]
    _until(lambda: any(f.stat().st_size for f in (tmp / "slots").glob("wait.*"))
           or (not list((tmp / "slots").glob("wait.*")) and (tmp / "slots/slot.1").exists()))
    for i in range(n):
        jobs.append(start(e, "sh", "-c", f"echo {i} >> '{tmp}/order'", HEAVY_SLOTS="1", **kw))
        _until(lambda pid=jobs[-1].pid: list((tmp / "slots").glob(f"wait.*.{pid}")))
    return jobs


def _until(cond, seconds: float = 30) -> None:
    end = time.monotonic() + seconds
    while not cond():
        assert time.monotonic() < end, "it did not happen in time"
        time.sleep(0.05)


def test_the_jobs_get_the_slot_in_the_order_that_they_came(env):
    """On 2026-12-25 a job that came at 09:47 ran before one that came at 08:13."""
    e, tmp, _ = env
    for j in _queue(e, tmp, 7):
        assert j.wait(timeout=90) == 0
    assert (tmp / "order").read_text(encoding="utf-8").split() == list("0123456")


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="Linux only")
@pytest.mark.parametrize("kind", ["killed", "stopped", "another program", "holds a slot", "another user"])
def test_a_waiter_that_cannot_run_blocks_nobody(env, kind):
    e, tmp, _ = env
    (tmp / "slots").mkdir()
    me = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    other = subprocess.Popen(["sleep", "60"] if kind == "another program" else
                             ["bash", "-c", "sleep 60; :", "heavy.sh"])
    try:
        old = tmp / "slots" / f"wait.{'other' if kind == 'another user' else me}.{other.pid}"
        old.write_text("1" if kind == "holds a slot" else "", encoding="utf-8")
        os.utime(old, (1, 1))
        _until(lambda: b"sleep" in Path(f"/proc/{other.pid}/cmdline").read_bytes())
        if kind == "killed":
            other.kill()
            other.wait()
        elif kind == "stopped":
            other.send_signal(signal.SIGSTOP)
        # Ten looks of a minute each: the safety valve cannot help here.
        assert start(e, "true", HEAVY_SLOTS="2", HEAVY_POLL_S="60").wait(timeout=20) == 0
        assert old.exists() is (kind != "killed"), "only the file of a dead job goes"
    finally:
        other.kill()
        other.wait()


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="Linux only")
def test_an_earlier_waiter_goes_first_also_when_a_slot_is_free(env):
    """The control of the test above: a live earlier job is really waited for."""
    e, tmp, _ = env
    (tmp / "slots").mkdir()
    me = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    other = subprocess.Popen(["bash", "-c", "sleep 60; :", "heavy.sh"])
    try:
        old = tmp / "slots" / f"wait.{me}.{other.pid}"
        old.touch()
        os.utime(old, (1, 1))
        job = start(e, "true", HEAVY_SLOTS="2", HEAVY_POLL_S="1.5")
        time.sleep(4)
        assert job.poll() is None, "it did not wait for its turn"
        # The safety valve: this earlier job never takes the free slot, so a later one does.
        assert job.wait(timeout=40) == 0
        assert int(log_rows(tmp)[0][3]) >= 8, "it needs ten looks"
        assert f"an earlier job (pid {other.pid}) waits" in job.stderr.read()
    finally:
        other.kill()
        other.wait()


@pytest.mark.skipif(not Path("/proc/self/stat").exists(), reason="Linux only")
def test_the_safety_valve_needs_ten_free_looks_in_a_row(env):
    """The slot is free and taken in turn, as in a queue that moves. Then nobody jumps the line."""
    fcntl = pytest.importorskip("fcntl")
    e, tmp, _ = env
    (tmp / "slots").mkdir()
    me = subprocess.run(["id", "-un"], capture_output=True, text=True, check=True).stdout.strip()
    other = subprocess.Popen(["bash", "-c", "sleep 60; :", "heavy.sh"])
    old = tmp / "slots" / f"wait.{me}.{other.pid}"
    old.touch()
    os.utime(old, (1, 1))
    job = start(e, "true", HEAVY_SLOTS="1", HEAVY_POLL_S="0.3")
    try:
        with (tmp / "slots/slot.1").open("w") as slot:
            for _ in range(5):  # 5 looks at most while it is free, 25 in all
                time.sleep(1.5)
                fcntl.flock(slot, fcntl.LOCK_EX)
                time.sleep(1.2)
                assert job.poll() is None, "it jumped the line of a queue that moves"
                fcntl.flock(slot, fcntl.LOCK_UN)
    finally:
        for p in (job, other):
            p.kill()
            p.wait()


def test_a_job_waits_while_memory_is_under_the_floor(env):
    e, tmp, mem = env
    meminfo(mem, 2 * GB)  # under the 4 GB floor
    job = start(e, "true")
    time.sleep(1.5)
    assert job.poll() is None, "the job ran under the memory floor"
    [mine] = (tmp / "slots").glob(f"wait.*.{job.pid}")
    assert mine.read_text(encoding="utf-8").strip() == "1", "it has its slot, so it is in nobody's way"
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


# ── The memory limit of the user (task 6664) ───────────────────────────────

GIB = 1024 ** 3


def limit(tmp: Path, max_: str, used: int, cache: int = 0, level: str = "u.slice", slab: int = 0) -> dict:
    """A fake cgroup level with a memory.max, a use and *cache* bytes of page cache."""
    d = tmp / "cgroup" / level
    d.mkdir(parents=True, exist_ok=True)
    (d / "memory.max").write_text(f"{max_}\n", encoding="utf-8")
    (d / "memory.current").write_text(f"{used}\n", encoding="utf-8")
    (d / "memory.stat").write_text(f"anon {used - cache}\nfile {cache}\ninactive_file {cache // 2}\n"
                                   f"active_file {cache - cache // 2}\nshmem 0\nslab_reclaimable {slab}\n", encoding="utf-8")
    return {"HEAVY_CGROUP_PATH": "/u.slice/user@1.service"}


def test_a_job_waits_for_room_under_the_limit_of_its_user(env):
    """2026-12-23: the box had 20 GB free, the user stood at its 28 GB limit, and jobs died."""
    e, tmp, _ = env  # MemAvailable is 8 GB: over the floor
    cg = limit(tmp, str(28 * GIB), 27 * GIB)
    job = start(e, "true", **cg)
    time.sleep(1.5)
    assert job.poll() is None, "the job ran with 1 GB of room under the limit of its user"
    limit(tmp, str(28 * GIB), 20 * GIB)
    job.wait(timeout=30)
    assert "the memory limit of this user is 1024 MB, under the floor of 6144 MB" in job.stderr.read()
    assert int(log_rows(tmp)[0][3]) >= 1


@pytest.mark.parametrize("kind", ["cache", "slab"])
def test_what_the_kernel_can_reclaim_counts_as_room(env, kind):
    e, tmp, _ = env
    cg = limit(tmp, str(28 * GIB), 27 * GIB, **{kind: 7 * GIB})
    done = start(e, "true", **cg)
    assert done.wait(timeout=10) == 0 and "Waiting" not in done.stderr.read()


def test_the_box_still_counts_when_the_user_has_room(env):
    e, tmp, mem = env
    meminfo(mem, 2 * GB)
    job = start(e, "true", **limit(tmp, str(28 * GIB), 1 * GIB))
    time.sleep(1)
    assert job.poll() is None, "MemAvailable was not read"
    meminfo(mem, 8 * GB)
    job.wait(timeout=30)
    assert "MemAvailable is 2048 MB" in job.stderr.read()


def test_a_user_with_no_limit_keeps_the_old_defaults(env):
    e, tmp, mem = env
    meminfo(mem, 5 * GB)  # over 4 GB and under the 6 GB of a user with a limit
    cg = limit(tmp, "max", 27 * GIB)
    jobs = [start(e, "sleep", "1", **cg) for _ in range(3)]
    for j in jobs:
        assert j.wait(timeout=30) == 0
        assert "Waiting" not in j.stderr.read()
    assert {r[2] for r in log_rows(tmp)} == {"1", "2", "3"}


def _run_each(e, tmp, mem, cg, *seconds: str, **kw):
    """Start jobs one by one, each after the job before it runs. MemAvailable is high."""
    meminfo(mem, 40 * GB)
    jobs = []
    for i, s in enumerate(seconds):
        jobs.append(start(e, "sh", "-c", f"touch '{tmp}/runs.{i}'; sleep {s}", **cg, **kw))
        deadline = time.time() + 20
        while not (tmp / f"runs.{i}").exists():
            assert time.time() < deadline, f"job {i} did not start"
            time.sleep(0.05)
    return jobs


def _with_two_jobs(e, mem, cg, **kw):
    """Two jobs hold their slots, then a third one starts."""
    return [*_run_each(e, mem.parent, mem, cg, "6", "6", **kw), start(e, "sleep", "1", **cg, **kw)]


def test_a_free_first_slot_is_a_third_job_too_while_the_third_slot_is_busy(env):
    """The room goes while three jobs run, and the first one ends."""
    e, tmp, mem = env
    cg = limit(tmp, str(28 * GIB), 10 * GIB)
    one, two, three = _run_each(e, tmp, mem, cg, "2", "7", "7")
    limit(tmp, str(28 * GIB), 17 * GIB)
    assert one.wait(timeout=30) == 0
    four = start(e, "true", **cg)
    assert [j.wait(timeout=60) for j in (four, two, three)] == [0, 0, 0]
    # Job four is not the second one that ends: it had to wait for job two or job three.
    assert [r[7] == "true" for r in log_rows(tmp)][1] is False
    assert "all 2 slots are busy" in four.stderr.read()


@pytest.mark.parametrize("bad", ["12G", "-1"])
def test_a_bad_extra_room_is_a_usage_error(env, bad):
    e, _, _ = env
    assert start(e, "true", HEAVY_EXTRA_ROOM_MB=bad).wait(timeout=20) == 2


def test_a_third_job_waits_while_the_limit_has_little_room(env):
    """11 GB of room: over the floor of 6 GB, and under the 14 GB of a third job."""
    e, tmp, mem = env
    jobs = _with_two_jobs(e, mem, limit(tmp, str(28 * GIB), 17 * GIB))
    assert [j.wait(timeout=60) for j in jobs] == [0, 0, 0]
    assert {r[2] for r in log_rows(tmp)} == {"1", "2"}
    assert "all 2 slots are busy" in jobs[2].stderr.read()


def test_a_third_job_runs_while_the_limit_has_room(env):
    """Task 6889: two merge checks held 7 GB of 28 GB, and 13 jobs waited for hours."""
    e, tmp, mem = env
    jobs = _with_two_jobs(e, mem, limit(tmp, str(28 * GIB), 13 * GIB))
    assert [j.wait(timeout=60) for j in jobs] == [0, 0, 0]
    assert {r[2] for r in log_rows(tmp)} == {"1", "2", "3"}


def test_the_third_slot_opens_when_the_room_comes(env):
    e, tmp, mem = env
    cg = limit(tmp, str(28 * GIB), 17 * GIB)
    jobs = _with_two_jobs(e, mem, cg)
    time.sleep(1)
    assert jobs[2].poll() is None
    limit(tmp, str(28 * GIB), 10 * GIB)
    assert [j.wait(timeout=60) for j in jobs] == [0, 0, 0]
    assert log_rows(tmp)[0][2] == "3", "the third job did not end first"


def test_a_slot_count_of_the_caller_opens_no_third_slot(env):
    e, tmp, mem = env
    jobs = _with_two_jobs(e, mem, limit(tmp, str(28 * GIB), 1 * GIB), HEAVY_SLOTS="2")
    assert [j.wait(timeout=60) for j in jobs] == [0, 0, 0]
    assert {r[2] for r in log_rows(tmp)} == {"1", "2"}


@pytest.mark.parametrize("floor", [{}, {"HEAVY_MEM_FLOOR_MB": "8192"}])
def test_a_small_limit_does_not_wait_for_a_room_that_cannot_come(env, floor):
    """A 5 GB limit never shows 6 GB of room. The floor follows the limit."""
    e, tmp, _ = env
    done = start(e, "true", **limit(tmp, str(5 * GIB), GIB), **floor)
    assert done.wait(timeout=10) == 0


def test_the_limit_of_a_container_sits_at_the_root(env):
    e, tmp, _ = env
    limit(tmp, str(28 * GIB), 27 * GIB, level=".")
    job = start(e, "true", HEAVY_CGROUP_PATH="/")
    time.sleep(1)
    assert job.poll() is None, "the limit at the root of the cgroup namespace was not read"
    job.terminate()
    job.wait(timeout=10)


def test_the_command_keeps_its_stdin(env):
    e, _, _ = env
    done = subprocess.run(["bash", str(HEAVY), "--", "cat"], env=e, input="in\n", capture_output=True,
                          text=True, timeout=20)
    assert done.stdout == "in\n"


def test_the_command_does_not_ignore_ctrl_c(env):
    """bash starts a background command with INT and QUIT ignored, and its children inherit it.
    Then a test that sends INT hangs, and premerge runs its tests in a slot."""
    if subprocess.run(["env", "--default-signal=INT", "true"], capture_output=True).returncode:
        pytest.skip("this env has no --default-signal")
    e, _, _ = env
    read = ["grep", "SigIgn", "/proc/self/status"]
    want = ["env", "--default-signal=INT,QUIT", *read]
    got = [subprocess.run(c, env=e, capture_output=True, text=True, timeout=20).stdout
           for c in (want, ["bash", str(HEAVY), "--", *read])]
    assert got[0] == got[1] != ""


@pytest.mark.parametrize("sig", [signal.SIGTERM, signal.SIGINT, signal.SIGHUP])
def test_a_stopped_job_ends_before_its_slot_is_free(env, sig):
    """The signal reaches the command, and heavy.sh ends after it with its exit code."""
    e, tmp, _ = env
    job = start(e, "bash", "-c", "trap 'sleep 1; echo clean > $OUT/out; exit 9' TERM; touch $OUT/up; "
                "while :; do sleep 0.1; done", OUT=str(tmp))
    wait_for(tmp / "up")
    job.send_signal(sig)
    assert job.wait(timeout=20) == 9
    assert (tmp / "out").read_text(encoding="utf-8") == "clean\n"
    assert log_rows(tmp)[0][5] == "9"


@pytest.mark.parametrize("flags", [[], ["--norc"], ["-uo", "pipefail"], ["-ou", "pipefail"]])
def test_a_nested_heavy_does_not_wait_for_its_parent(env, flags):
    e, tmp, _ = env
    e = {k: v for k, v in e.items() if k != "HEAVY_NESTED"}
    # The outer one must take a slot also when this test runs inside a heavy.sh.
    done = subprocess.run(["env", "HEAVY_NESTED=0", "bash", *flags, str(HEAVY), "--", "env", "-u", "HEAVY_NESTED",
                           "timeout", "20", "bash", str(HEAVY), "--", "sh", "-c", "echo in; exit 7"],
                          env={**e, "HEAVY_SLOTS": "1"}, capture_output=True, text=True, timeout=40)
    assert (done.returncode, done.stdout) == (7, "in\n"), done.stderr
    assert len(log_rows(tmp)) == 1


def _under_heavy() -> bool:
    """True when this pytest itself runs in a slot (premerge on the box)."""
    p = os.getpid()
    while p > 1:
        argv = Path(f"/proc/{p}/cmdline").read_bytes().split(b"\0")
        if len(argv) > 1 and argv[0].endswith(b"sh") and argv[1].endswith(b"heavy.sh"):
            return True
        p = int(Path(f"/proc/{p}/stat").read_text().rsplit(")", 1)[1].split()[1])
    return False


@pytest.mark.parametrize("wrap", [["timeout", "30", "bash", str(HEAVY)],
                                  ["bash", "-c", f'x=1; bash {HEAVY} "$@"; exit $?', str(HEAVY)]])
def test_a_wrapper_that_names_heavy_holds_no_slot(env, wrap):
    """`timeout 60 bash heavy.sh -- x`: the parent names heavy.sh. The run must still queue."""
    if not Path("/proc/self/cmdline").exists() or _under_heavy():
        pytest.skip("this pytest runs in a slot, so each heavy.sh here is nested")
    e, tmp, _ = env
    e = {k: v for k, v in e.items() if k != "HEAVY_NESTED"}
    subprocess.run([*wrap, "--", "true"], env=e, check=True, timeout=40)
    assert len(log_rows(tmp)) == 1, "the run took no slot"


# ── premerge.sh takes its slot by itself (task 6664) ───────────────────────


@pytest.fixture
def behind(tmp_path) -> Path:
    """A clone on branch `feat`, one commit behind origin/main."""
    work = tmp_path / "work"

    def git(*args: str, cwd: Path = work) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *args],
                       cwd=cwd, check=True, capture_output=True)
    git("init", "-q", "--bare", "-b", "main", str(tmp_path / "origin.git"), cwd=tmp_path)
    git("clone", "-q", str(tmp_path / "origin.git"), str(work), cwd=tmp_path)
    git("checkout", "-q", "-b", "main")

    def commit(name: str) -> None:
        (work / name).write_text("x\n", encoding="utf-8")
        git("add", name)
        git("commit", "-q", "-m", name)
    commit("base.txt")
    git("branch", "feat")
    commit("moved.txt")
    git("push", "-q", "origin", "main")
    git("checkout", "-q", "feat")
    commit("mine.txt")
    return work


def wait_for(path: Path, seconds: float = 90) -> None:
    end = time.time() + seconds
    while not path.exists():
        assert time.time() < end, f"{path} never came"
        time.sleep(0.1)


def premerges_in(work: Path) -> list[str]:
    """The live premerge.sh processes whose folder is *work*."""
    out = []
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if b"/premerge.sh" in (p / "cmdline").read_bytes() and os.readlink(p / "cwd") == str(work):
                out.append(p.name)
        except OSError:
            continue
    return out


def premerge(e: dict, work: Path, *wrap: str, args: tuple = (), **kw: str) -> subprocess.Popen:
    env = {**e, "PREMERGE_NOW": "1794736800", "PREMERGE_LINT_LOG": os.devnull, "PREMERGE_PR": "1",
           "PREMERGE_MERGE_TEST": "1", "PREMERGE_AFFECTED_CMD": "echo ran >> ../ran", "PREMERGE_RERUN_CMD": "true",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com", **kw}
    return subprocess.Popen([*wrap, "bash", str(REPO / "scripts" / "premerge.sh"), *args], cwd=work, env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_premerge_waits_for_a_slot_and_the_wait_costs_no_budget(env, behind):
    e, tmp, _ = env
    e["HEAVY_SLOTS"] = "1"
    held = start(e, "sleep", "8")
    time.sleep(0.8)
    run = premerge(e, behind, args=("--with-tests",))
    time.sleep(2)
    assert run.poll() is None and not (tmp / "ran").exists(), "premerge ran its tests with no slot"
    out, err = run.communicate(timeout=60)
    held.wait(timeout=10)
    assert run.returncode == 0, out + err
    assert "all 1 slots are busy" in err and "PASS" in out
    assert (tmp / "ran").read_text(encoding="utf-8") == "ran\n"
    row = next(r for r in log_rows(tmp) if "premerge.sh --with-tests" in r[7])
    waited = int(row[3])
    assert waited >= 4
    # The last `stage` line prints the seconds of the budget that the run used.
    total = int(out.rsplit("(total ", 1)[1].split(" ")[0])
    assert total <= int(row[4]) + 1 and "total" in out
    assert out.count("this run takes a slot of heavy.sh") == 1


def test_premerge_inside_a_slot_does_not_wait_for_it(env, behind):
    e, tmp, _ = env
    e["HEAVY_SLOTS"] = "1"
    run = premerge(e, behind, "bash", str(HEAVY), "--", "env", "-u", "HEAVY_NESTED", "timeout", "60")
    out, err = run.communicate(timeout=90)
    assert run.returncode == 0, out + err
    assert "PASS" in out and "slots are busy" not in err
    assert len(log_rows(tmp)) == 1


def test_premerge_takes_no_slot_with_no_tests(env, behind):
    e, tmp, _ = env
    for kw in ({"args": ("--no-tests",)}, {"PREMERGE_HEAVY": "0"}):
        run = premerge(e, behind, **kw)
        out, err = run.communicate(timeout=60)
        assert run.returncode == 0, out + err
    assert log_rows(tmp) == []


def test_the_exit_code_of_a_queued_premerge_is_its_own(env, behind):
    e, tmp, _ = env
    run = premerge(e, behind, PREMERGE_AFFECTED_CMD="exit 3")
    out, err = run.communicate(timeout=60)
    assert run.returncode == 1 and "no test is named" in err, out + err
    assert log_rows(tmp)[0][5] == "1"


@pytest.mark.parametrize("how", ["pid", "timeout"])
def test_a_stopped_premerge_leaves_no_orphan_and_puts_the_branch_back(env, behind, how):
    """Review of PR 4966: the caller got its exit code while premerge ran on, on the trial merge.
    The next run then read "contains main. Merge now" with no test."""
    e, tmp, _ = env
    wrap = ("timeout", "300") if how == "timeout" else ()
    run = premerge(e, behind, *wrap, PREMERGE_AFFECTED_CMD="echo $PPID > ../pid; sleep 90")
    wait_for(tmp / "pid")
    assert premerges_in(behind), "the scan for a live premerge finds nothing"
    # ALRM is the own timer of `timeout`. A real short timer fires too early on a loaded box.
    run.send_signal(signal.SIGTERM if how == "pid" else signal.SIGALRM)
    run.communicate(timeout=40)
    assert run.returncode == (143 if how == "pid" else 124)
    head = subprocess.run(["git", "symbolic-ref", "--short", "HEAD"], cwd=behind, capture_output=True, text=True)
    assert head.stdout == "feat\n", "the worktree stayed on the trial merge"
    assert premerges_in(behind) == [], "premerge runs on with no caller"
    held = subprocess.run(["bash", str(HEAVY), "--", "true"], env={**e, "HEAVY_SLOTS": "1"}, timeout=20)
    assert held.returncode == 0


def test_premerge_refuses_a_detached_head_that_contains_main(env, behind):
    e, _, _ = env
    subprocess.run(["git", "checkout", "-q", "--detach", "origin/main"], cwd=behind, check=True)
    run = premerge(e, behind)
    out, err = run.communicate(timeout=60)
    assert run.returncode == 1 and "HEAD is detached" in err and "Merge now" not in out


def test_a_branch_that_conflicts_does_not_wait_for_a_slot(env, behind):
    e, tmp, _ = env
    (behind / "moved.txt").write_text("mine\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=behind, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "c"],
                   cwd=behind, check=True)
    run = premerge(e, behind)
    _, err = run.communicate(timeout=60)
    assert run.returncode == 1 and "conflicts in: moved.txt" in err
    assert log_rows(tmp) == []


ADJ = Path("/proc/self/oom_score_adj")
LINUX = pytest.mark.skipif(not ADJ.exists(), reason="Linux only")


@LINUX
def test_the_command_and_its_children_die_first_when_memory_is_full(env):
    """Task 6763: the kernel killed the systemd manager of the user, and not a test."""
    e, tmp, _ = env
    out, more = tmp / "adj", str(min(1000, int(ADJ.read_text()) + 7))
    read = f"cat {ADJ}"
    start(e, "bash", "-c", f"{read} > {out}; bash -c '{read}' >> {out}", HEAVY_OOM_ADJ=more).wait(timeout=60)
    assert out.read_text().split() == [more, more]


@LINUX
def test_a_higher_score_of_the_caller_stays_and_heavy_sh_keeps_its_own(env):
    e, tmp, _ = env
    out, mine = tmp / "adj", int(ADJ.read_text())
    if mine > 980:
        pytest.skip("no room above the score of this run")
    show = f"cat {ADJ} /proc/$PPID/oom_score_adj > {out}"
    # The caller is 10 above the setting: the command keeps the score of the caller.
    high = ["bash", "-c", f"echo {mine + 10} > {ADJ}; exec bash {HEAVY} -- bash -c '{show}'"]
    subprocess.run(high, env={**e, "HEAVY_OOM_ADJ": str(mine + 5)}, check=True, timeout=60)
    assert out.read_text().split() == [str(mine + 10)] * 2
    # The caller is below it: the command rises, and heavy.sh stays.
    start(e, "bash", "-c", show, HEAVY_OOM_ADJ=str(mine + 5)).wait(timeout=60)
    assert out.read_text().split() == [str(mine + 5), str(mine)]


@LINUX
def test_a_refused_score_does_not_stop_the_command(env):
    e, tmp, _ = env
    job = start(e, "touch", str(tmp / "ran"), HEAVY_OOM_ADJ="nonsense")
    _, err = job.communicate(timeout=60)
    assert (job.returncode, err) == (0, "") and (tmp / "ran").exists()


@LINUX
def test_a_pytest_run_outside_the_queue_dies_before_a_queued_job(env, monkeypatch):
    """Else the kernel kills the jobs that waited for memory, and spares the others."""
    from tests import conftest

    e, tmp, _ = env
    default = int(HEAVY.read_text(encoding="utf-8").split("HEAVY_OOM_ADJ:-")[1].split("}")[0])
    assert 0 < default < conftest.OOM_SCORE_ADJ
    f, top = tmp / "adj", str(conftest.OOM_SCORE_ADJ)

    def after(before: str) -> str:
        f.write_text(before + "\n", encoding="ascii")
        conftest.die_first_when_memory_is_full(str(f))
        return f.read_text(encoding="ascii").strip()

    monkeypatch.delenv("HEAVY_JOB", raising=False)
    # 200: a service of the user manager starts there.
    assert [after(s) for s in ("0", "200", "900", "junk")] == [top, top, "900", "junk"]
    conftest.die_first_when_memory_is_full(str(tmp / "missing"))
    monkeypatch.setenv("HEAVY_JOB", "1")
    assert after(str(default)) == str(default)
    # heavy.sh sets that mark for its command, and this very run has a raised score.
    e.pop("HEAVY_JOB", None)
    assert start(e, "bash", "-c", '[ -n "$HEAVY_JOB" ]').wait(timeout=60) == 0
    assert int(ADJ.read_text()) != 0


@pytest.mark.parametrize(("code", "said"), [("kill -TERM $$", True), ("kill -9 $$", True), ("exit 1", False)])
def test_a_job_that_the_system_stops_says_so(env, code, said):
    e, _, _ = env
    job = start(e, "bash", "-c", code)
    _, err = job.communicate(timeout=60)
    assert ("lack of memory" in err) is said


def test_a_signal_to_the_whole_group_keeps_the_code_of_the_command(env):
    """An outer `timeout` signals the group, so the command can end before heavy.sh reads its code.
    bash itself loses that code in about 3 of 100 stops, and heavy.sh then says 143."""
    e, tmp, _ = env
    body = f"trap 'exit 9' TERM; touch {tmp}/up; while :; do sleep 0.1; done"
    codes = []
    for _ in range(4):
        job = subprocess.Popen(["bash", str(HEAVY), "--", "bash", "-c", body], env=e, start_new_session=True)
        wait_for(tmp / "up")
        os.killpg(job.pid, signal.SIGTERM)
        codes.append(job.wait(timeout=60))
        (tmp / "up").unlink()
    assert 9 in codes and set(codes) <= {9, 143}, codes
    assert [r[5] for r in log_rows(tmp)] == [str(c) for c in codes]


def test_a_code_that_bash_lost_reads_as_stopped_and_a_real_255_stays(env):
    e, tmp, _ = env
    # A `wait` that gives what bash gives after the loss. The real one comes too seldom for a test.
    lost = tmp / "lost.sh"
    lost.write_text(HEAVY.read_text(encoding="utf-8").replace(
        'while kill -0 "$child"', 'rc=-1\nwhile kill -0 "$child"'), encoding="utf-8")
    assert "\nrc=-1\n" in lost.read_text(encoding="utf-8")
    assert subprocess.run(["bash", str(lost), "--", "true"], env=e, timeout=60).returncode == 143
    assert start(e, "bash", "-c", "exit 255").wait(timeout=60) == 255
    assert [r[5] for r in log_rows(tmp)] == ["143", "255"]


# ── The systemd manager of the user (task 6806) ─────────────────────────────

@pytest.fixture
def manager(env):
    """A fake user manager. It lives while the file `up` exists."""
    e, tmp, mem = env
    fake, up = tmp / "bin", tmp / "up"
    fake.mkdir()
    gone = f'[ -e {up} ] || {{ echo "Failed to connect to bus: Connection refused" >&2; exit 1; }}\n'
    (fake / "systemctl").write_text(f"#!/bin/bash\n{gone}", encoding="utf-8")
    (fake / "systemd-run").write_text(
        f'#!/bin/bash\n{gone}while [ "$1" != -- ]; do shift; done; shift\nVIA=systemd exec "$@"\n', encoding="utf-8")
    for f in fake.iterdir():
        f.chmod(0o755)
    e.update(PATH=f"{fake}:{e['PATH']}", HEAVY_SYSTEMD_RUN="1", HEAVY_SLOTS="1")
    e.pop("VIA", None)
    return e, tmp, mem, up


@pytest.mark.parametrize("wait_on", ["slot", "memory"])
@pytest.mark.parametrize(("before", "after"), [(True, False), (False, True), (True, True)])
def test_a_job_uses_the_user_manager_that_lives_after_the_wait(manager, wait_on, before, after):
    """2026-12-25: the kernel killed the manager, and each job in the queue ended with no run."""
    e, tmp, mem, up = manager
    if before:
        up.touch()
    go = tmp / "go"
    if wait_on == "slot":
        first = start(e, "bash", "-c", f"touch {tmp}/held; until [ -e {go} ]; do sleep 0.1; done")
        wait_for(tmp / "held")
    else:
        meminfo(mem, 2 * GB)
    # 7: the code of the command. One line for each run: a failed command never starts twice.
    job = start(e, "bash", "-c", f'echo "ran ${{VIA:-alone}}" >> {tmp}/runs; exit 7')
    said = job.stderr.readline()
    assert "Waiting" in said
    up.touch() if after else up.unlink()
    if wait_on == "slot":
        go.touch()
        assert first.wait(timeout=60) == 0
    else:
        meminfo(mem, 8 * GB)
    _, err = job.communicate(timeout=60)
    assert job.returncode == 7, err
    assert (tmp / "runs").read_text().splitlines() == ["ran systemd" if after else "ran alone"]
    assert ("does not answer now" in err) is (before and not after)


@LINUX
def test_the_room_and_the_floor_follow_the_new_cgroup(manager):
    """The manager's limit is full. After its death, the lower limit of this shell counts, with its own floor."""
    e, tmp, _, up = manager
    own = next((ln[3:] for ln in Path("/proc/self/cgroup").read_text().splitlines() if ln.startswith("0::")), "/")
    if own == "/":
        pytest.skip("this shell has no cgroup of its own")
    del e["HEAVY_CGROUP_PATH"]
    uid = os.getuid()
    limit(tmp, str(28 * GIB), 27 * GIB, level=f"user.slice/user-{uid}.slice/user@{uid}.service")
    limit(tmp, str(2 * GIB), GIB, level=own.strip("/"))
    up.touch()
    job = start(e, "touch", str(tmp / "ran"))
    assert "is 1024 MB, under the floor of 6144 MB" in job.stderr.readline()
    up.unlink()
    _, err = job.communicate(timeout=30)
    assert job.returncode == 0 and (tmp / "ran").exists(), err


def test_ctrl_c_ends_a_wait_with_a_check_that_hangs(manager):
    e, tmp, _, _up = manager
    (tmp / "bin" / "systemctl").write_text(f"#!/bin/bash\n: > {tmp}/asked\nexec sleep 30\n", encoding="utf-8")
    job = start(e, "touch", str(tmp / "ran"), start_new_session=True)
    wait_for(tmp / "asked")
    os.killpg(job.pid, signal.SIGINT)
    job.communicate(timeout=8)
    assert job.returncode != 0 and not (tmp / "ran").exists()
