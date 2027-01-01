"""Task 7210: the runner of the maintenance timers (scripts/home_server/maint.py).

A real git repo in a tmp folder serves as origin. No timer, no systemd and no real job.
"""

import datetime as dt
import importlib.util
import itertools
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "home_server" / "maint.py"
SYSTEMD = ROOT / "scripts" / "home_server" / "systemd"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.invalid", *args], cwd=cwd,
                   env={**os.environ, **GIT_ENV}, check=True, capture_output=True)


def own_priority():
    return os.getpriority(os.PRIO_PROCESS, 0) if hasattr(os, "getpriority") else None


@pytest.fixture
def box(tmp_path, monkeypatch):
    """An origin with a job script, and a checkout of it that is one commit old.

    ``run_job`` lowers the priority of its own process, and nothing can raise it again. Here
    that process is the test run, so ``lowered`` records the call (task 7462)."""
    before = own_priority()
    origin, repo = tmp_path / "origin", tmp_path / "Metorite"
    (origin / "scripts" / "home_server").mkdir(parents=True)
    (origin / "scripts" / "home_server" / "maint.py").write_bytes(SCRIPT.read_bytes())
    shapes = origin / "packages" / "acb_common" / "acb_common" / "secret_shapes.py"
    shapes.parent.mkdir(parents=True)
    shapes.write_text("", encoding="utf-8")
    job = origin / "scripts" / "reaper.py"
    job.write_text("print('old code')\n", encoding="utf-8")
    git(origin, "init", "-q", "-b", "main")
    git(origin, "add", "-A")
    git(origin, "commit", "-q", "-m", "one")
    git(tmp_path, "clone", "-q", str(origin), str(repo))
    job.write_text("import sys\nprint('new code', sys.argv[1:])\n", encoding="utf-8")
    git(origin, "commit", "-q", "-am", "two")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("METORITE_REPO", str(repo))
    monkeypatch.setenv("PATH", os.environ["PATH"])
    spec = importlib.util.spec_from_file_location("maint", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, "maint", mod)
    spec.loader.exec_module(mod)
    mod.origin = origin
    mod.log_of = lambda n: (mod.STATE / n).read_text(encoding="utf-8")
    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    mod.lowered = []
    monkeypatch.setattr(mod, "low_priority", lambda: mod.lowered.append(True))
    yield mod
    assert own_priority() == before, "a test changed the priority of the whole test run"


def test_a_run_uses_the_code_of_origin_main_and_not_the_checkout(box):
    assert box.main(["run", "reaper"]) == 0
    assert box.log_of("reaper.log") == f"new code ['--repo', '{box.REPO}', '--no-worktrees', '--apply']\n"
    assert "old code" in (box.REPO / "scripts" / "reaper.py").read_text(encoding="utf-8")
    [row] = box.runs()
    assert row[2:5] == ["reaper", "real", "ok"]
    assert len(row[5]) == 12


def test_a_dry_run_never_passes_apply(box):
    assert box.main(["run", "reaper", "--dry"]) == 0
    assert box.log_of("reaper.dry.log") == f"new code ['--repo', '{box.REPO}', '--no-worktrees', '--dry-run']\n"
    assert box.runs()[0][3] == "dry"
    for job in box.JOBS.values():
        assert "--apply" not in job.dry


def test_a_failed_fetch_runs_nothing_and_leaves_a_line(box):
    box.origin.rename(box.origin.with_name("away"))
    assert box.main(["run", "reaper"]) == 1
    assert not (box.STATE / "reaper.log").exists()
    assert box.runs()[0][4].startswith("no code: ")


def test_a_failed_job_and_a_timeout_have_a_result(box):
    for body, limit, want in (("raise SystemExit(3)", 60, "exit 3"), ("import time; time.sleep(60)", 1, "timeout")):
        (box.origin / "scripts" / "reaper.py").write_text(body, encoding="utf-8")
        assert box.start_job([sys.executable, str(box.origin / "scripts" / "reaper.py")], limit,
                             box.HOME / "x.log") == want


def test_an_error_of_the_runner_leaves_a_line(box, monkeypatch):
    def slow(*a):
        raise subprocess.TimeoutExpired("release_freeze.sh", 120)

    monkeypatch.setattr(box, "freezes", slow)
    monkeypatch.setattr(box, "start_job", lambda *a: pytest.fail("the sweep ran with no answer on the freeze"))
    assert box.run_job("sweep", False, "a" * 40) == 1
    assert [r[4].split(":")[0] for r in box.runs()] == ["error"]


def test_a_job_starts_after_the_run_lowered_its_priority(box, monkeypatch):
    def job(argv, limit_s, log):
        log.write_text("", encoding="utf-8")
        return "ok" if box.lowered == [True] else "the priority was not lowered first"

    monkeypatch.setattr(box, "start_job", job)
    assert box.run_job("reaper", False, "a" * 40) == 0
    assert box.runs()[-1][4] == "ok"


def test_a_broken_runner_on_main_leaves_a_line(box):
    (box.origin / "scripts" / "home_server" / "maint.py").write_text("raise RuntimeError\n", encoding="utf-8")
    git(box.origin, "commit", "-q", "-am", "broken")
    old = box.utc() - dt.timedelta(hours=1)
    box.record(old, "reaper", "real", "ok", "a" * 40)
    late = [old.strftime("%Y-%m-%dT%H:%M:%SZ"), "2999-01-01T00:00:00Z", "reaper"]
    with (box.STATE / "runs.tsv").open("a", encoding="utf-8") as f:  # it started before, and it ends after this start
        f.write("\t".join([*late, "real", "ok", "a"]) + "\n")
        f.write("\t".join(["2999-01-01T00:00:00Z"] * 2 + ["reaper", "dry", "ok", "a"]) + "\n")  # a dry run by hand
    assert box.main(["run", "reaper"]) == 1
    assert [(r[2], r[4].split(":")[0]) for r in box.runs()][3:] == [("reaper", "exit 1")]


def test_one_copy_of_a_job_runs_at_a_time(box, monkeypatch):
    monkeypatch.setattr(box, "start_job", lambda *a: pytest.fail("it ran twice"))
    with box.lock("reaper") as mine:
        assert mine
        assert box.run_job("reaper", False, "a" * 40) == 0
    assert box.runs()[-1][4] == "busy"


@pytest.mark.parametrize("codes", [[75], [0, 75], [0, 0, 0, 0, 75], [1]])
def test_the_sweep_never_runs_in_a_freeze_or_into_one(box, monkeypatch, codes):
    monkeypatch.setattr(box, "start_job", lambda *a: pytest.fail("it ran in a freeze"))
    real, seen = subprocess.run, []

    def run(argv, **kw):
        if argv[-1].endswith("release_freeze.sh"):
            seen.append(int(kw["env"]["PREMERGE_NOW"]))
            return subprocess.CompletedProcess(argv, codes[len(seen) - 1])
        return real(argv, **kw)

    monkeypatch.setattr(box.subprocess, "run", run)
    assert box.run_job("sweep", False, "a" * 40) == 0
    assert box.runs()[-1][2:5] == ["sweep", "real", "freeze"]
    assert len(seen) == len(codes)


def test_the_freeze_looks_cover_the_whole_run(box, monkeypatch):
    seen = []

    def run(argv, **kw):
        if argv[-1].endswith("release_freeze.sh"):
            seen.append(int(kw["env"]["PREMERGE_NOW"]))
        return subprocess.CompletedProcess(argv, 0, "", "")

    monkeypatch.setattr(box.subprocess, "run", run)
    assert not box.freezes(ROOT / "scripts", 7200)
    assert seen[-1] - seen[0] == 7200
    assert max(b - a for a, b in itertools.pairwise(seen)) <= 1800


def test_an_override_of_a_merge_freeze_does_not_open_it_for_a_timer(box, monkeypatch):
    monkeypatch.setenv("PREMERGE_FREEZE_OK", "1234")
    envs = []
    monkeypatch.setattr(box.subprocess, "run",
                        lambda argv, **kw: envs.append(kw.get("env")) or subprocess.CompletedProcess(argv, 0, "", ""))
    box.freezes(ROOT / "scripts", 60)
    assert all("PREMERGE_FREEZE_OK" not in e for e in envs if e)


def test_a_freeze_answer_needs_bash_and_the_name_of_the_repo(box, monkeypatch):
    """The code folder is no git repo, so `gh` in release_freeze.sh needs GH_REPO."""
    envs = []

    def run(argv, **kw):
        if argv[-1].endswith("release_freeze.sh"):
            envs.append(kw["env"])
        return subprocess.CompletedProcess(argv, 0, "git@github.com:Some-Org/repo.git\n", "")

    monkeypatch.setattr(box.subprocess, "run", run)
    assert not box.freezes(ROOT / "scripts", 60)
    assert {e["GH_REPO"] for e in envs} == {"Some-Org/repo"}
    monkeypatch.setattr(sys.modules["sweep"], "find_bash", lambda: None)
    assert box.freezes(ROOT / "scripts", 60)


def test_a_job_runs_in_the_repo_with_the_safe_environment(box, monkeypatch):
    monkeypatch.setenv("PREMERGE_FREEZE_OK", "1234")
    body = "import os; print(os.getcwd(), os.environ.get('PREMERGE_FREEZE_OK'), *[os.environ[k] for k in " \
           "('METORITE_GIT_TIMEOUT', 'GIT_TERMINAL_PROMPT', 'METORITE_DEADLINE')])"
    now = int(box.time.time())
    assert box.start_job([sys.executable, "-c", body], 60, box.HOME / "x.log") == "ok"
    cwd, override, git_s, prompt, deadline = (box.HOME / "x.log").read_text(encoding="utf-8").split()
    assert (cwd, override, git_s, prompt) == (str(box.REPO), "None", "900", "0")
    assert 60 <= int(deadline) - now <= 75


def test_the_jobs_keep_the_safe_flags(box):
    """The rules of the owner (task 7194): never --include-closed, never the work of another author."""
    sweep, reaper = box.JOBS["sweep"], box.JOBS["reaper"]
    assert "--mine" in sweep.argv and "--mine" in sweep.dry
    assert sweep.no_freeze
    assert "--no-worktrees" in reaper.argv
    assert "include-closed" not in " ".join(a for j in box.JOBS.values() for a in j.argv + j.dry)


def test_enable_needs_a_good_dry_run_first(box, monkeypatch):
    calls = []
    monkeypatch.setattr(box, "systemctl", lambda *a: calls.append(a) or 0)
    assert box.main(["enable", "reaper"]) == 2
    box.record(box.utc(), "reaper", "dry", "exit 1", "")
    box.record(box.utc(), "sweep", "dry", "ok", "")
    box.record(box.utc(), "reaper", "real", "ok", "")
    assert box.main(["enable", "reaper"]) == 2
    assert calls == []
    box.record(box.utc(), "reaper", "dry", "ok", "")
    assert box.main(["enable", "reaper"]) == 0
    assert calls == [("enable", "--now", "metorite-maint-reaper.timer")]


def test_a_run_can_name_its_repo(box, monkeypatch, tmp_path):
    """The command of a Windows task names it, because a task has no variable of a shell."""
    seen = []
    monkeypatch.setattr(box, "boot", lambda job, dry: seen.append((job, dry, box.REPO, box.child_env()["METORITE_REPO"])) or 0)
    was = box.REPO
    assert box.main(["run", "sweep", "--dry"]) == 0
    assert box.main(["run", "sweep", "--repo", str(tmp_path)]) == 0
    assert seen == [("sweep", True, was, str(was)), ("sweep", False, tmp_path, str(tmp_path))]


def test_windows_has_two_jobs_and_reads_its_scheduled_task(box, monkeypatch, capsys):
    monkeypatch.setattr(box, "WINDOWS", True)
    assert set(box.jobs()) == {"sweep", "stalled"}
    answer = [0, b""]
    monkeypatch.setattr(box.subprocess, "run", lambda argv, **kw: box.subprocess.CompletedProcess(argv, *answer))
    on = "<Task><Settings><Enabled>{}</Enabled></Settings></Task>"
    for text, want in ((on.format("true"), True), (on.format("false"), False), ("<Task/>", True)):
        for coding in ("utf-8", "utf-16"):  # schtasks writes one or the other
            answer[1] = text.encode(coding)
            assert box.is_on("sweep") is want
    answer[0] = 1
    assert not box.is_on("sweep")
    for args in (["install"], ["enable", "sweep"], ["disable", "sweep"]):
        assert box.main(args) == 2
    assert box.main(["ready", "sweep"]) == 2
    box.record(box.utc(), "sweep", "dry", "ok", "")
    assert box.main(["ready", "sweep"]) == 0
    assert "laptop_maint.ps1" in capsys.readouterr().err


def test_install_takes_all_files_from_origin_main_or_none(box, monkeypatch):
    calls = []
    monkeypatch.setattr(box, "systemctl", lambda *a: calls.append(a) or 0)
    assert box.main(["install"]) == 1
    assert not (box.LIB / "maint.py").exists()
    units = box.origin / "scripts" / "home_server" / "systemd"
    units.mkdir()
    for f in SYSTEMD.glob("metorite-maint*"):
        (units / f.name).write_bytes(f.read_bytes())
    git(box.origin, "add", "-A")
    git(box.origin, "commit", "-q", "-m", "units")
    assert box.main(["install"]) == 0
    assert (box.LIB / "maint.py").read_bytes() == SCRIPT.read_bytes()
    assert {p.name for p in box.UNITS.iterdir()} == {f.name for f in SYSTEMD.glob("metorite-maint*")}
    assert calls == [("daemon-reload",)]


def test_each_job_has_a_timer_that_starts_its_service(box):
    svc = (SYSTEMD / box.SERVICE).read_text(encoding="utf-8")
    assert "ExecStart=/usr/bin/python3 %h/.local/lib/metorite/maint.py run %i" in svc
    assert "IOSchedulingClass=idle" in svc and "Nice=" in svc
    for job in box.JOBS:
        assert f"Unit=metorite-maint@{job}.service" in (SYSTEMD / box.timer(job)).read_text(encoding="utf-8")


def test_the_last_run_file_stays_short(box, monkeypatch):
    monkeypatch.setattr(box, "RUNS_KEEP", 10)
    box.STATE.mkdir(parents=True)
    (box.STATE / "runs.tsv").write_text("a\tb\tc\td\te\tf\n" * 600, encoding="utf-8")
    box.record(box.utc(), "reaper", "real", "ok", "")
    assert len(box.runs()) == 10
    assert box.runs()[-1][2] == "reaper"


def test_old_code_goes_and_nothing_else_does(box):
    code = box.STATE / "code"
    old, new, own, other = "a" * 40, "b" * 40, "c" * 40, "notes"
    for n in (old, new, own, other):
        (code / n).mkdir(parents=True)
    for n in (old, own, other):
        os.utime(code / n, (1, 1))
    box.drop_old_code(own)
    assert {p.name for p in code.iterdir()} == {new, own, other}
