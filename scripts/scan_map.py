#!/usr/bin/env python3
"""Measure which part of the repo each scan test looks at (CIV-33f, task 6838).

A "scanner" is a test that lists source files (``affected_tests.scanning_tests``). The pull
request tier ran each one for each Python change, because no text rule can say what it reads.
This script RUNS each scanner alone and writes what it read to ``tests/scan_map.json``.
``affected_tests.gate`` then leaves out a scanner that looks at nothing the change touches.

    uv run python scripts/scan_map.py                 # measure the entries that are missing or old
    uv run python scripts/scan_map.py --all           # measure every scanner again
    uv run python scripts/scan_map.py --check         # only count: how many entries count today
    uv run python scripts/scan_map.py tests/unit/test_x.py

A scanner gets NO entry, and so always runs, when a test of it failed or skipped, or when no
test ran. A scanner that starts another process can read anything, so its entry is the whole
repo, and it always runs too. The entry only saves a second measurement.

An R8 scanner skips without a database, so it is measured only when the two addresses of
``scripts/dev_db.sh --export`` are set. ``refresh_test_durations.py --pr`` runs this script each
night with ``--minutes``. An entry that is old costs time and never a missed test.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests

ROOT = affected_tests.ROOT
NO_TIME = "no time left"
DB_VARS = ("TENANT_LADDER_DATABASE_URL", "CUSTOMER_CONSOLE_DATABASE_URL")


def tops(folders: list[str]) -> list[str]:
    """The folders with no parent in the list. An entry stands for all below it."""
    have = set(folders)
    if "." in have:
        return ["."]
    return sorted(f for f in have if not any(f[:i] in have for i, c in enumerate(f) if c == "/"))


def named_helpers(test: str, root: Path = ROOT) -> set[str]:
    """The test helpers and scripts that the test imports or names, and those of each of them.

    Such a file can hold the list of folders and do no listing itself, so the recorder does not
    see it. ``x.py`` in the text counts too, for a script that a test loads by its path."""
    paths = [*(root / "tests/unit").glob("_*.py"), *(root / "scripts").rglob("*.py")]
    files = {p.relative_to(root).as_posix(): p.stem for p in paths if p.stem != "__init__"}
    out: set[str] = set()
    todo = [test]
    while todo:
        body = (root / todo.pop()).read_text(encoding="utf-8", errors="replace")
        names = affected_tests.imports(body) | set(re.findall(r"[\w-]+(?=\.py\b)", body))
        new = {f for f, stem in files.items() if stem in names or f[:-3].replace("/", ".") in names} - out
        out |= new
        todo += new
    return out


def entry(test: str, seen: dict, root: Path = ROOT) -> dict | None:
    """The map entry of one measured test file, or None when the run proves too little."""
    if set(seen["outcomes"]) != {"passed"}:
        return None
    scan = ["."] if seen["child"] else tops(seen["folders"])
    # A file that the test made and removed again is no part of the repo. A file that it only
    # looked for stays in the list, because a change can add it.
    own = {f for f in seen["written"] if not (root / f).exists()}
    below = [f for f in seen["files"] if f not in own and not affected_tests.scan_hits({"scan": scan, "files": []}, [f])]
    sources = sorted({test, *seen["sources"], *named_helpers(test, root)})
    return {"scan": scan, "files": below, "sources": sources,
            "sig": affected_tests.scan_signature(sources, root)}


def measure(test: str, limit: int) -> tuple[str, dict | None, str]:
    """Run one test file alone. Returns (test, entry or None, why there is no entry)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "seen.json"
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "scripts"), os.environ.get("PYTHONPATH")]))}
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "scan_map_plugin", "-p", "no:cacheprovider",
               "-p", "no:xdist", f"--scan-map-out={out}", test]
        try:
            subprocess.run(cmd, cwd=ROOT, env=env, timeout=limit, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
            seen = json.loads(out.read_text(encoding="utf-8"))
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            return test, None, type(exc).__name__
    got = entry(test, seen)
    return test, got, ("starts a process" if seen["child"] else "") if got else str(seen["outcomes"])


def save(entries: dict[str, dict]) -> None:
    lines = [f"{json.dumps(t)}: {json.dumps(entries[t], sort_keys=True)}" for t in sorted(entries)]
    (ROOT / affected_tests.SCAN_MAP).write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true", help="measure every scanner again")
    ap.add_argument("--check", action="store_true", help="count the entries, and measure nothing")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--minutes", type=float, default=0, help="start no more measurements after this time")
    ap.add_argument("--timeout", type=int, default=600, help="seconds for one test file")
    ap.add_argument("tests", nargs="*")
    args = ap.parse_args(argv)

    texts = affected_tests._texts(sorted((ROOT / affected_tests.TESTS).glob("test_*.py")), ROOT)
    scanners = affected_tests.scanning_tests(texts)
    have = affected_tests.scan_map(ROOT)
    good = {t for t, e in have.items() if t in scanners and affected_tests.scan_entry_counts(e, ROOT)}
    print(f"{len(scanners)} scanners, {len(good)} with an entry that counts today")
    if args.check:
        return 0
    todo = sorted(args.tests or (scanners if args.all else scanners - good))
    if not args.tests and not all(os.environ.get(v) for v in DB_VARS):
        r8 = set(affected_tests.r8_files(ROOT))
        print(f"no database: {len(r8.intersection(todo))} R8 scanners are not measured")
        todo = [t for t in todo if t not in r8]
    end = time.monotonic() + args.minutes * 60 if args.minutes else float("inf")
    out = {t: have[t] for t in good}
    def one(test: str) -> tuple[str, dict | None, str]:
        return (test, None, NO_TIME) if time.monotonic() > end else measure(test, args.timeout)

    with ThreadPoolExecutor(args.workers) as pool:
        for n, (test, got, why) in enumerate(pool.map(one, todo), 1):
            if got:
                out[test] = got
            elif why != NO_TIME:
                out.pop(test, None)
            save(out)  # a run that is stopped keeps what it measured
            print(f"[{n}/{len(todo)}] {test}: {'ok' if got else 'no entry,'} {why}", flush=True)
    save(out)
    print(f"wrote {len(out)} entries to {affected_tests.SCAN_MAP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
