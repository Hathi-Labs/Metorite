"""Run the database tests that a PR changes with NO database, as main's batch does.

The unit shards of pr-check have two Postgres services. The unit batch of main
has none, and there each R8 test must SKIP. A new R8 test with no gate
(``_DB_GATE``) is thus green on the PR and red on main. It turned main red on
2026-12-02, on 2026-12-07, and in 8 batches in a row on 2026-12-21 (task 5744).

Usage::

    python3 scripts/no_db_tests.py --base REF [--list]

It takes the test files that ``git diff REF HEAD`` adds or changes, and keeps a
file when one of these is true:

* ``affected_tests.r8_files()`` names it.
* Its name holds ``_r8``, or it imports a module whose name does. A file with no
  gate at all can miss the first rule, because that rule looks for the gate.

The process fences have their own step, so they leave the list. Then pytest runs
the rest with no database variable.
``--list`` prints the files and runs nothing.

Exit 0: every test passed or skipped, or there is no such file.
Exit 1: a test failed or did not collect, or pytest itself broke.
It FAILS OPEN on a run over TIMEOUT_S: a warning, and exit 0. The shards judge a
slow test, and this step only looks for a missing gate.

A changed helper or fixture file does not select the tests that import it. Main's
batch still finds that case, and a file with none of the marks above.
Standard library only.
Fence: tests/unit/test_no_db_tests.py.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests  # noqa: E402  (scripts/, standard library only)

TIMEOUT_S = 600
# The variables that reach a database or a Redis in pr-check's shards.
DROP = (*affected_tests.R8_VARS, *affected_tests.R8_REDIS_VARS, "DATABASE_URL", "R8_REDIS_URL",
        "_ACB_DATABASE_URL_AT_LAUNCH", "_ACB_TENANT_LADDER_URL_AT_LAUNCH")

_R8_IMPORT = re.compile(r"^\s*(?:from|import)\s[^\n]*_r8\b", re.MULTILINE)


def _marked(path: str, root: Path) -> bool:
    if "_r8" in Path(path).stem:
        return True
    return bool(_R8_IMPORT.search((root / path).read_text(encoding="utf-8", errors="replace")))


def changed_r8_files(base: str, root: Path = ROOT) -> list[str]:
    """The R8 test files that HEAD adds or changes against ``base``."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "--diff-filter=d", base, "HEAD", "--", affected_tests.TESTS],
        cwd=root, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    known = set(affected_tests.r8_files(root))
    process = set(json.loads((root / "tests" / "fences.json").read_text(encoding="utf-8"))["python"]["process"])
    tests = {p for p in out.split() if re.fullmatch(r"tests/unit/test_\w+\.py", p)}
    return sorted(p for p in tests - process if p in known or _marked(p, root))


def clean_env(env: dict[str, str]) -> dict[str, str]:
    return {**{k: v for k, v in env.items() if k not in DROP}, "PYTHONHASHSEED": "0"}


def run(files: list[str], root: Path = ROOT, timeout: float = TIMEOUT_S, workers: int = 4) -> int:
    cmd = [sys.executable, "-m", "pytest", "-q", "-rfE", "--reruns", "1", "-n", str(workers), "--dist", "loadfile",
           *files]
    # Its own process group, so a timeout or an interrupt stops the workers and
    # their children too.
    proc = subprocess.Popen(cmd, cwd=root, env=clean_env(dict(os.environ)), start_new_session=True)
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"::warning title=No-database run::It took over {timeout:.0f} s, so it gives no verdict.")
        return 0
    finally:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
    if rc in (0, 5):  # 5: no test in the files
        return 0
    print("::error title=A test fails with no database::Main's batch has no database, so this test would fail there. "
          "The names are above. For a database error, put the gate of the file (`_DB_GATE`) on the test. "
          "For any other error, read its text: the test may fail for another reason.")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--base", required=True, help="the commit to compare with, main in pr-check")
    ap.add_argument("--list", action="store_true", help="print the files and run nothing")
    ap.add_argument("--workers", type=int, default=4, help="pytest-xdist workers, 0 for one process")
    a = ap.parse_args(argv)
    files = changed_r8_files(a.base)
    print(f"{len(files)} changed database test file(s)", flush=True)
    if a.list or not files:
        print("\n".join(files))
        return 0
    return run(files, workers=a.workers)


if __name__ == "__main__":
    raise SystemExit(main())
