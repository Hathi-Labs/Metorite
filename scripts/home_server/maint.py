#!/usr/bin/env python3
"""maint: run one maintenance job of this machine from the code of origin/main (task 7194).

A timer starts it. The shared checkouts are days or weeks old, so a job never
runs a file of the checkout. One run does this:

1. Fetch ``main`` in the repo, and copy ``scripts/`` of that commit to
   ``<state>/code/<sha>`` with ``git archive``. No fetch, no run.
2. Start the copy of THIS file in that folder. So a merge updates each job, and
   only a change of the first step needs a new install.
3. Take the lock of the job, go to low priority, and start the job with a time limit.
4. Write the output to ``<state>/<job>.log`` and one line to ``<state>/runs.tsv``:
   ``<start>\t<end>\t<job>\t<mode>\t<result>\t<sha>``. The result is ``ok``,
   ``exit <n>``, ``error: <why>``, ``timeout``, ``freeze``, ``busy`` or ``no code: <why>``. The
   ``stalled`` report reads this file, so a job that did not run shows on the board.

    maint.py run <job> [--dry] [--repo <path>]   one run. --dry lists, and changes nothing
    maint.py install             copy this file and the units from origin/main. Starts nothing
    maint.py enable <job>        start the timer of a job, after a dry run of it on this machine
    maint.py disable <job>       stop the timer
    maint.py ready <job>         exit 0 when a dry run of it was good on this machine
    maint.py status              the last run of each job

``<state>`` is ``~/.local/state/metorite/maint``. The repo is ``METORITE_REPO``, or ``~/Metorite``.
On Windows, ``laptop_maint.ps1`` does the install, and it has the sweep and the stalled report only.
Standard library only. Fence: tests/unit/test_maint.py.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
REPO = Path(os.environ.get("METORITE_REPO") or HOME / "Metorite")
STATE = HOME / ".local" / "state" / "metorite" / "maint"
LIB = HOME / ".local" / "lib" / "metorite"
UNITS = HOME / ".config" / "systemd" / "user"
UNIT_DIR = "scripts/home_server/systemd"
SERVICE = "metorite-maint@.service"
WINDOWS = os.name == "nt"
RUNS_KEEP = 3000
CODE_KEEP_S = 3 * 86400
#: The repo of the home box is on a slow disk, with about 300 worktrees.
GIT_TIMEOUT_S = 900
#: What a job reads. idle_work.py loads the credential list by its path.
CODE = ("scripts", "packages/acb_common/acb_common/secret_shapes.py")
SHA_RE = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Job:
    argv: tuple[str, ...]  # the script below scripts/, and its arguments for a real run
    dry: tuple[str, ...]  # the arguments of a dry run
    limit_s: int
    every_h: float  # the stalled report calls a job late after this time, with a margin
    no_freeze: bool = False  # never inside a merge freeze, and it must end before the next one


JOBS = {
    # Stacks and left loops. The sweep owns the worktrees: its rules are the stronger ones.
    "reaper": Job(("reaper.py", "--repo", str(REPO), "--no-worktrees", "--apply"),
                  ("reaper.py", "--repo", str(REPO), "--no-worktrees", "--dry-run"), 900, 0.5),
    # Never --include-closed: only the owner decides on a PR that closed with no merge.
    "sweep": Job(("sweep.py", "--mine", "--apply"), ("sweep.py", "--mine"), 2 * 3600, 24, no_freeze=True),
    # Ended session records and left test volumes. leftovers.py holds the keep rules.
    "leftovers": Job(("home_server/leftovers.py", "--apply"), ("home_server/leftovers.py",), 2 * 3600, 24),
    # A report only. It writes one comment, and it deletes nothing.
    "stalled": Job(("home_server/stalled.py",), ("home_server/stalled.py", "--dry"), 9000, 24),
}


def jobs() -> dict[str, Job]:
    """The jobs that this machine can have. The reaper reads /proc, and `leftovers` is for a box."""
    return {j: JOBS[j] for j in ("sweep", "stalled")} if WINDOWS else JOBS


def utc() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def record(start: dt.datetime, job: str, mode: str, result: str, sha: str) -> None:
    """Add the last-run line. It keeps the newest RUNS_KEEP lines."""
    STATE.mkdir(parents=True, exist_ok=True)
    path = STATE / "runs.tsv"
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    row = "\t".join((start.strftime(stamp), utc().strftime(stamp), job, mode, " ".join(result.split()), sha[:12] or "-"))
    with path.open("a", encoding="utf-8") as f:
        f.write(row + "\n")
    lines = path.read_text(encoding="utf-8").splitlines()
    if len(lines) > RUNS_KEEP + 500:
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text("\n".join(lines[-RUNS_KEEP:]) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    print(f"maint: {job} ({mode}): {result}")


def runs() -> list[list[str]]:
    try:
        text = (STATE / "runs.tsv").read_text(encoding="utf-8")
    except OSError:
        return []
    return [r for r in (line.split("\t") for line in text.splitlines()) if len(r) == 6]


# --- step 1: the code of origin/main -----------------------------------------


def git(*args: str, text: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=text, timeout=GIT_TIMEOUT_S)


def fetch_main() -> str:
    """Fetch main and return its SHA. Another lane that fetches at the same moment takes the ref lock, so try again."""
    err = ""
    for wait in (5, 20, 0):
        r = git("fetch", "-q", "origin", "+refs/heads/main:refs/remotes/origin/main")
        if r.returncode == 0:
            sha = git("rev-parse", "refs/remotes/origin/main").stdout.strip()
            if SHA_RE.fullmatch(sha):
                return sha
            err = "origin/main has no SHA"
        else:
            err = (r.stderr.strip().splitlines() or ["git fetch failed"])[-1]
        time.sleep(wait)
    raise RuntimeError(err[:200])


def code_of(sha: str) -> Path:
    """The folder with ``scripts/`` of this commit. It is complete or it is not there."""
    root = STATE / "code"
    want = root / sha
    if want.is_dir():
        return want
    r = git("archive", "--format=tar", sha, *CODE, text=False)
    if r.returncode != 0:
        raise RuntimeError("git archive failed")
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{sha}.{os.getpid()}"
    with tarfile.open(fileobj=io.BytesIO(r.stdout)) as tar:
        tar.extractall(tmp, filter="data")
    try:
        os.replace(tmp, want)
    except OSError:  # another job made the same copy first
        shutil.rmtree(tmp, ignore_errors=True)
        if not want.is_dir():
            raise
    return want


def drop_old_code(keep: str) -> None:
    """Remove the copies that this file made for old commits. Never the copy of this run."""
    for d in (STATE / "code").glob("*"):
        name = d.name.lstrip(".").split(".")[0]
        if name == keep or not SHA_RE.fullmatch(name) or d.is_symlink():
            continue
        with contextlib.suppress(OSError):
            if time.time() - d.stat().st_mtime > CODE_KEEP_S:
                shutil.rmtree(d, ignore_errors=True)


def boot(job: str, dry: bool) -> int:
    start, mode = utc(), "dry" if dry else "real"
    try:
        sha = fetch_main()
        code = code_of(sha)
    except (RuntimeError, OSError, subprocess.SubprocessError, tarfile.TarError) as exc:
        record(start, job, mode, f"no code: {exc or type(exc).__name__}", "")
        return 1
    os.utime(code)
    drop_old_code(sha)
    argv = [sys.executable, str(code / "scripts" / "home_server" / "maint.py"), "job", job, "--sha", sha]
    # child_env: the runner prints the output of the job, and a Windows console has no UTF-8 of its own.
    code_no = subprocess.run(argv + (["--dry"] if dry else []), stdin=subprocess.DEVNULL, env=child_env()).returncode
    began = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    if code_no and not any(r[2] == job and r[3] == mode and r[0] >= began for r in runs()):
        # The copy stopped before its own line, such as an error at its import.
        record(start, job, mode, f"exit {code_no}: the runner of {sha[:12]} did not start the job", sha)
    return code_no


# --- step 3: the job -----------------------------------------------------------


@contextlib.contextmanager
def lock(job: str):
    """Yield True when this process holds the lock of the job. The system frees it when the process ends."""
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / f"{job}.lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def low_priority() -> None:
    if os.name == "nt":
        return  # Popen gets the priority class below
    with contextlib.suppress(OSError):
        os.nice(15)
    if shutil.which("ionice"):
        subprocess.run(["ionice", "-c3", "-p", str(os.getpid())], capture_output=True, timeout=30)


def gh_repo() -> str:
    m = re.search(r"[:/]([^/:]+/[^/]+?)(?:\.git)?/?$", git("remote", "get-url", "origin").stdout.strip())
    return m.group(1) if m else ""


def freezes(scripts: Path, limit_s: int) -> bool:
    """True when a merge freeze is on now, or starts before the job must end.

    ``release_freeze.sh`` is the one copy of the rule. Any answer but 0 counts as a freeze."""
    sys.path.insert(0, str(scripts))
    import sweep  # find_bash lives there: `bash` on Windows can be WSL

    bash = sweep.find_bash()
    if not bash:
        return True
    # The override of one merge (PREMERGE_FREEZE_OK) never opens the freeze for a timer: child_env drops it.
    env = {**child_env(), "GH_REPO": gh_repo()}
    now = int(time.time())
    # A freeze takes 70 minutes or more, so a look every 30 minutes misses none.
    for at in [*range(now, now + limit_s, 1800), now + limit_s]:
        r = subprocess.run([bash, str(scripts / "release_freeze.sh")], env={**env, "PREMERGE_NOW": str(at)},
                           capture_output=True, timeout=120)
        if r.returncode != 0:
            return True
    return False


def child_env() -> dict[str, str]:
    env = {**os.environ, "METORITE_GIT_TIMEOUT": str(GIT_TIMEOUT_S), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1",
           # The copy of this file that starts the job reads the repo of this run (`run --repo`).
           "METORITE_REPO": str(REPO),
           # A background git must not wait for a password.
           "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"}
    env.pop("PREMERGE_FREEZE_OK", None)
    return env


def start_job(argv: list[str], limit_s: int, log: Path) -> str:
    """Run the job in the repo, with its output in ``log``. Return the result word."""
    kw: dict = {"creationflags": 0x00004000} if os.name == "nt" else {}  # BELOW_NORMAL
    with log.open("w", encoding="utf-8") as out:
        # The sweep starts no removal that this limit would stop in the middle.
        env = {**child_env(), "METORITE_DEADLINE": str(int(time.time()) + limit_s)}
        p = subprocess.Popen(argv, cwd=REPO, env=env, stdin=subprocess.DEVNULL, stdout=out,
                             stderr=subprocess.STDOUT, **kw)
        try:
            code = p.wait(timeout=limit_s)
        except subprocess.TimeoutExpired:
            p.terminate()
            try:
                p.wait(timeout=30)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            return "timeout"
    return "ok" if code == 0 else f"exit {code}"


def run_job(name: str, dry: bool, sha: str) -> int:
    start, mode, job = utc(), "dry" if dry else "real", JOBS[name]
    scripts = Path(__file__).resolve().parents[1]
    with lock(name) as mine:
        if not mine:
            record(start, name, mode, "busy", sha)
            return 0
        try:
            low_priority()
            if job.no_freeze and not dry and freezes(scripts, job.limit_s):
                record(start, name, mode, "freeze", sha)
                return 0
            script, *args = job.dry if dry else job.argv
            log = STATE / (f"{name}.dry.log" if dry else f"{name}.log")
            result = start_job([sys.executable, str(scripts / script), *args], job.limit_s, log)
            print(log.read_text(encoding="utf-8", errors="replace"), end="")
        except Exception as exc:  # each failure needs its line, or the report sees only silence
            result = f"error: {type(exc).__name__}: {str(exc)[:150]}"
        record(start, name, mode, result, sha)
    return 0 if result == "ok" else 1


# --- install ---------------------------------------------------------------------


def timer(job: str) -> str:
    return f"metorite-maint-{job}.timer"


def is_on(job: str) -> bool:
    """Is the timer of this job on? A machine with no systemd says no."""
    if WINDOWS:  # the XML has the same words in each language of Windows
        r = subprocess.run(["schtasks", "/Query", "/XML", "/TN", f"\\Metorite maint {job}"], capture_output=True)
        return r.returncode == 0 and b"<Enabled>false</Enabled>" not in r.stdout.replace(b"\0", b"")
    try:
        r = subprocess.run(["systemctl", "--user", "is-enabled", "-q", timer(job)], capture_output=True)
    except OSError:
        return False
    return r.returncode == 0


def systemctl(*args: str) -> int:
    return subprocess.run(["systemctl", "--user", *args]).returncode


def install() -> int:
    """Every file comes from origin/main. Read all of them first, so the box never gets a mixed set."""
    sha = fetch_main()
    want = {LIB / "maint.py": "scripts/home_server/maint.py", UNITS / SERVICE: f"{UNIT_DIR}/{SERVICE}"}
    want |= {UNITS / timer(j): f"{UNIT_DIR}/{timer(j)}" for j in JOBS}
    data = {}
    for dst, src in want.items():
        r = git("show", f"{sha}:{src}", text=False)
        if r.returncode != 0:
            print(f"maint: {src} is not on origin/main. Nothing was installed.", file=sys.stderr)
            return 1
        data[dst] = r.stdout
    for dst, body in data.items():
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f".{dst.name}.tmp")
        tmp.write_bytes(body)
        os.replace(tmp, dst)
    print(f"maint: installed from origin/main {sha[:12]}. No timer was started.")
    return systemctl("daemon-reload")


def ready(job: str) -> int:
    """The first run of a job on a machine is a dry run that a person reads (task 7194)."""
    if not any(r[2] == job and r[3] == "dry" and r[4] == "ok" for r in runs()):
        print(f"maint: first run `maint.py run {job} --dry`, and read its list.", file=sys.stderr)
        return 2
    return 0


def enable(job: str) -> int:
    return ready(job) or systemctl("enable", "--now", timer(job))


def status() -> int:
    last = {r[2]: r for r in runs() if r[3] == "real"}
    for job in jobs():
        r = last.get(job)
        print(f"{job}\t{r[1]}\t{r[4]}\t{r[5]}" if r else f"{job}\tnever")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("run", "job", "enable", "disable", "ready"):
        p = sub.add_parser(cmd)
        # An old install can start a job that only the new code knows, so `run` takes each name.
        p.add_argument("job", **({} if cmd == "run" else {"choices": sorted(JOBS)}))
        if cmd == "run":  # a Windows scheduled task has no METORITE_REPO of a shell, so its command names the repo
            p.add_argument("--repo", default="")
        if cmd in ("run", "job"):
            p.add_argument("--dry", action="store_true")
        if cmd == "job":
            p.add_argument("--sha", default="")
    sub.add_parser("install")
    sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        if a.repo:
            global REPO
            REPO = Path(a.repo)
        return boot(a.job, a.dry)
    if a.cmd == "job":
        return run_job(a.job, a.dry, a.sha)
    if a.cmd == "ready":
        return ready(a.job)
    if WINDOWS and a.cmd in ("install", "enable", "disable"):
        print("maint: on Windows, use scripts/home_server/laptop_maint.ps1.", file=sys.stderr)
        return 2
    if a.cmd == "enable":
        return enable(a.job)
    if a.cmd == "disable":
        return systemctl("disable", "--now", timer(a.job))
    return install() if a.cmd == "install" else status()


if __name__ == "__main__":
    sys.exit(main())
