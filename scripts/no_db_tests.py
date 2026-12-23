"""Run the database tests that a PR changes with NO database, as main's batch does.

The unit shards of pr-check have two Postgres services. The unit batch of main
has none, and there each R8 test must SKIP. A new R8 test with no gate
(``_DB_GATE``) is thus green on the PR and red on main. It turned main red on
2026-12-02, on 2026-12-07, and in 8 batches in a row on 2026-12-21 (task 5744).

Usage::

    python3 scripts/no_db_tests.py --base REF [--list]

It takes the test files that ``git diff REF HEAD`` adds or changes, keeps those
that ``affected_tests.r8_files()`` names, and drops the process fences, which
have their own step. Then pytest runs them with no database variable.
``--list`` prints the files and runs nothing.

Exit 0: every test passed or skipped, or there is no such file.
Exit 1: a test failed or did not collect.
It FAILS OPEN on a run over TIMEOUT_S: a warning, and exit 0. The shards judge a
slow test, and this step only looks for a missing gate.

A changed helper or fixture file does not select the tests that import it. Main's
batch still finds that case. Standard library only.
Fence: tests/unit/test_no_db_tests.py.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests  # noqa: E402  (scripts/, standard library only)

TIMEOUT_S = 600
# The variables that reach a database or a Redis in pr-check's shards.
DROP = (*affected_tests.R8_VARS, "DATABASE_URL", "LINK_R8_REDIS_URL",
        "_ACB_DATABASE_URL_AT_LAUNCH", "_ACB_TENANT_LADDER_URL_AT_LAUNCH")


def changed_r8_files(base: str, root: Path = ROOT) -> list[str]:
    """The R8 test files that HEAD adds or changes against ``base``."""
    out = subprocess.run(
        ["git", "diff", "--name-only", "--no-renames", "--diff-filter=d", base, "HEAD", "--", affected_tests.TESTS],
        cwd=root, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return sorted(set(out.split()) & set(affected_tests.r8_gate_files(root)))


def clean_env(env: dict[str, str]) -> dict[str, str]:
    return {**{k: v for k, v in env.items() if k not in DROP}, "PYTHONHASHSEED": "0"}


def run(files: list[str], root: Path = ROOT, timeout: float = TIMEOUT_S) -> int:
    cmd = [sys.executable, "-m", "pytest", "-q", "-rfE", "--reruns", "1", "-n", "4", "--dist", "loadfile", *files]
    try:
        rc = subprocess.run(cmd, cwd=root, env=clean_env(dict(os.environ)), timeout=timeout, check=False).returncode
    except subprocess.TimeoutExpired:
        print(f"::warning title=No-database run::It took over {timeout:.0f} s, so it gives no verdict.")
        return 0
    if rc in (0, 5):  # 5: no test in the files
        return 0
    print("::error title=A test fails with no database::Main's batch has no database, so this PR would turn main "
          "red. Put the gate of the file (`_DB_GATE`) on each test that needs a database. The names are above.")
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    ap.add_argument("--base", required=True, help="the commit to compare with, main in pr-check")
    ap.add_argument("--list", action="store_true", help="print the files and run nothing")
    a = ap.parse_args(argv)
    files = changed_r8_files(a.base)
    print(f"{len(files)} changed database test file(s)", flush=True)
    if a.list or not files:
        print("\n".join(files))
        return 0
    return run(files)


if __name__ == "__main__":
    raise SystemExit(main())
