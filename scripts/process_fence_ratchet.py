"""The process-fence ratchet (D-number in engineering_practice.md §7a, task 5640).

A process fence that fails on a PR is NEW when it passes on the PR base, and OLD
when it fails on the base too. pr-check blocks a NEW failure. An OLD failure stays
advisory. premerge.sh step 0c prints the same verdicts before a merge.
This module is the ONE copy of the parse, filter and classify logic.

Usage::

    python3 scripts/process_fence_ratchet.py classify --log LOG --base REF \\
        [--base-cmd CMD] [--timeout SECONDS] [--fences PATH]

It reads the ``FAILED tests/<file>.py::<id>`` and ``ERROR tests/<file>.py[::<id>]`` lines of LOG (a pytest output, or a
GitHub job log with a time stamp before each line). It keeps the ids from the
files that ``tests/fences.json`` lists as process. Then it runs those files on
REF in a throwaway worktree and prints one line for each id, sorted::

    NEW<TAB><id>    the id passes on REF, so the change turns it red
    OLD<TAB><id>    the id fails on REF too
    ?<TAB><id>      the run on REF gave no verdict

The run on REF uses ``--continue-on-collection-errors``, so a file that does not
collect there is an ERROR id, and the run still exits 1. A collection error on
REF makes each id of that file OLD. The run on REF gives a verdict only when
pytest exits 0 or 1. A timeout, a missing REF or any other exit code gives
``?`` for every id.
A failed file that REF does not hold is not run: its ids are NEW.
``--base-cmd`` replaces the run on REF for a test: bash runs CMD with the ids on
stdin, and CMD prints the ids that fail on REF. A non-zero exit gives ``?``.
The exit code is 0, unless the arguments are wrong (2).

Standard library only, so premerge.sh and the Lint job can run it with python3.
Fence: tests/unit/test_process_fence_ratchet.py and tests/unit/test_premerge.py.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

# A pytest summary line: FAILED for a test, ERROR for a setup error (with an id)
# or a collection error (the file only). The line starts the line, or follows the
# time stamp that a GitHub job log puts before each line. The head log and the
# base run use this one pattern, so the two sides stay symmetric.
_SUMMARY = re.compile(
    r"^(?:[^\n]*?\d\d:\d\d:\d\d(?:\.\d+)?Z )?(?:FAILED|ERROR) (tests/[^\s:]+\.py(?:::\S+)?)(?=\s|$)",
    re.MULTILINE)
# The base run in flight, so a kill of this script stops it too.
_RUNNING: list[subprocess.Popen] = []


def _on_term(*_: object) -> None:
    for p in _RUNNING:
        with contextlib.suppress(OSError):
            os.killpg(p.pid, signal.SIGKILL)
    sys.exit(143)


def process_files(fences: Path) -> set[str] | None:
    """The process-fence files. None when the list cannot be read: then keep every id."""
    try:
        return set(json.loads(fences.read_text(encoding="utf-8"))["python"]["process"])
    except Exception:
        return None


def failed_ids(log_text: str, proc: set[str] | None) -> list[str]:
    """The failed process-fence ids of a log, sorted, each once."""
    ids = {m.group(1) for m in _SUMMARY.finditer(log_text)}
    return sorted(t for t in ids if proc is None or t.split("::")[0] in proc)


def _base_by_cmd(cmd: str, ids: list[str]) -> set[str] | None:
    try:
        res = subprocess.run(["bash", "-c", cmd], input="".join(f"{t}\n" for t in ids),
                             capture_output=True, text=True, encoding="utf-8")
    except OSError:
        return None
    if res.returncode != 0:
        return None
    return {ln.strip() for ln in res.stdout.splitlines() if ln.strip()}


def _venv_python() -> str | None:
    """The Python version of this checkout, so the base run uses the same one."""
    py = Path(".venv/bin/python")
    if not os.access(py, os.X_OK):
        return None
    try:
        out = subprocess.run([str(py), "-c", 'import sys; print("%d.%d" % sys.version_info[:2])'],
                             capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out.stdout.strip() or None


def _base_by_run(ref: str, ids: list[str], timeout: int) -> set[str] | None:
    """Run only the failed files on REF, in a throwaway worktree."""
    tmp = Path(tempfile.mkdtemp())
    wt = tmp / "b"
    try:
        add = subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), ref],
                             capture_output=True, text=True)
        if add.returncode != 0:
            return None
        env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
        py = _venv_python()
        if py:
            env["UV_PYTHON"] = py
        # A file that the base does not hold has no test that fails there, so its
        # ids count NEW. A missing file would also stop pytest with exit code 4.
        files = sorted(f for f in {t.split("::")[0] for t in ids} if (wt / f).is_file())
        if not files:
            return set()
        try:
            # Its own process group, so a timeout stops pytest too, not only uv.
            proc = subprocess.Popen(["uv", "run", "pytest", "-q", "-p", "no:cacheprovider",
                                     "--continue-on-collection-errors", *files],
                                    cwd=wt, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace", start_new_session=True)
        except OSError:
            return None
        _RUNNING.append(proc)
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate()
            return None
        if proc.returncode not in (0, 1):
            return None
        return set(failed_ids(out, None))
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(wt)], capture_output=True)
        shutil.rmtree(tmp, ignore_errors=True)
        subprocess.run(["git", "worktree", "prune"], capture_output=True)


def classify(ids: list[str], base_failed: set[str] | None) -> list[tuple[str, str]]:
    """An id is NEW only when the base gave a verdict and the id passed there."""
    if base_failed is None:
        return [("?", t) for t in ids]
    # A collection error on the base fails every test of that file there.
    return [("OLD" if t in base_failed or t.split("::")[0] in base_failed else "NEW", t) for t in ids]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="process_fence_ratchet.py")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("classify")
    c.add_argument("--log", required=True)
    c.add_argument("--base", required=True)
    c.add_argument("--base-cmd", default="")
    c.add_argument("--timeout", type=int, default=300)
    c.add_argument("--fences", default="tests/fences.json")
    args = ap.parse_args(argv)

    # A kill during the base run must not leave the worktree behind.
    signal.signal(signal.SIGTERM, _on_term)
    try:
        log_text = Path(args.log).read_text(encoding="utf-8", errors="replace")
    except OSError:
        log_text = ""
    ids = failed_ids(log_text, process_files(Path(args.fences)))
    if not ids:
        return 0
    if args.base_cmd:
        base_failed = _base_by_cmd(args.base_cmd, ids)
    elif args.base:
        base_failed = _base_by_run(args.base, ids, args.timeout)
    else:
        base_failed = None
    for verdict, t in classify(ids, base_failed):
        print(f"{verdict}\t{t}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
