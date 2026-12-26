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
night with ``--minutes``.

**The modules that a test loads count as read.** A test can load a router by a name from a
manifest and check its routes. The modules that EVERY test loads (the fixtures of
``tests/conftest.py`` load them) are the ``baseline`` of the map, and they do not count.

**What an entry can miss.** A test can depend on a module of the baseline that no import rule ties
to it. After a git merge of two maps with another baseline, a new entry can miss a load. And an app module can name the next file that a test reads. When that
module changes, the test runs in that pull request, but the entry does not age. A later change to
the newly named file can then leave the test out. Main's batch still runs it.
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
BASELINE = "baseline"
MANY = 50  # this many tests share only what tests/conftest.py loads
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
    see it. A string that ends in ``x.py`` counts too, for a script that a test loads by its
    path. A name in a comment does not."""
    paths = [*(root / "tests/unit").glob("_*.py"), *(root / "scripts").rglob("*.py")]
    files = {p.relative_to(root).as_posix(): p.stem for p in paths if p.stem != "__init__"}
    out: set[str] = set()
    todo = [test]
    while todo:
        body = (root / todo.pop()).read_text(encoding="utf-8", errors="replace")
        names = affected_tests.imports(body) | set(re.findall(r"""([\w-]+)\.py["']""", body))
        new = {f for f, stem in files.items() if stem in names or f[:-3].replace("/", ".") in names} - out
        out |= new
        todo += new
    return out


def common(records: list[dict]) -> dict:
    """The loads and the files that each record has. Every test pays for them, so they say
    nothing about one test."""
    return {k: sorted(set.intersection(*(set(r[k]) for r in records))) for k in ("loads", "files")}


def entry(test: str, seen: dict, root: Path = ROOT, base: dict | None = None) -> dict | None:
    """The map entry of one measured test file, or None when the run proves too little.

    ``base`` is what every test loads and reads. Without it, each load counts."""
    if set(seen["outcomes"]) != {"passed"}:
        return None
    scan = ["."] if seen["child"] else tops(seen["folders"])
    # A file that the test made and removed again is no part of the repo. A path that it only
    # looked for stays in the list, because a change can add it.
    own = {f for f in seen["written"] if not (root / f).exists()}
    below = [f for f in seen["files"] if f not in own and not affected_tests.scan_hits({"scan": scan, "files": [], "loads": []}, [f])]
    base = base or {"loads": [], "files": []}
    more = set(seen["loads"]) - set(base["loads"])
    # The folder and not the file, because a router also takes a module that is new in it.
    loads = [] if scan == ["."] else sorted({os.path.dirname(m) for m in more if not m.startswith("tests/")})
    # Another test module can hold the folder list, and a data file can hold a list of files.
    decide = {m for m in more if m.startswith("tests/")}
    decide |= {f for f in below if not f.endswith(".py") and f not in base["files"] and (root / f).is_file()}
    # A text that a test compiles under a name of its own is no file, so it has no text to hash.
    sources = sorted(s for s in {test, *seen["sources"], *named_helpers(test, root), *decide} if (root / s).is_file())
    return {"scan": scan, "files": below, "loads": loads, "sources": sources,
            "sig": affected_tests.scan_signature(sources, root)}


def measure(test: str, limit: int) -> dict | str:
    """Run one test file alone. Returns the record of the plugin, or why there is none."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "seen.json"
        env = {**os.environ, "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "scripts"), os.environ.get("PYTHONPATH")]))}
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "scan_map_plugin", "-p", "no:cacheprovider",
               "-p", "no:xdist", f"--scan-map-out={out}", test]
        try:
            subprocess.run(cmd, cwd=ROOT, env=env, timeout=limit, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
            return json.loads(out.read_text(encoding="utf-8"))
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            return type(exc).__name__


def merged(have: dict[str, dict], records: dict[str, dict], root: Path = ROOT) -> dict[str, dict]:
    """The map with the entries of the new records.

    The baseline of the map only shrinks. When a module leaves it, each kept entry gets that
    module, because its test loaded it too when it was measured. With no baseline yet, a run of
    many tests makes one, and a run of a few tests counts every load."""
    out = {t: e for t, e in have.items() if t != BASELINE and t not in records}
    old = have.get(BASELINE)
    full = [r for r in records.values() if set(r["outcomes"]) == {"passed"}]
    if old:
        base = common([old, *full])
        gone = {os.path.dirname(m) for m in set(old["loads"]) - set(base["loads"])}
        if gone:
            out = {t: {**e, "loads": sorted(gone.union(e.get("loads", [])))} for t, e in out.items()}
    else:
        out = {}  # an entry with no baseline beside it is of an older shape
        base = common(full) if len(full) >= MANY else {"loads": [], "files": []}
    for test, seen in records.items():
        got = entry(test, seen, root, base)
        if got:
            out[test] = got
    return {**out, BASELINE: base}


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
    keep = {t: have[t] for t in good | ({BASELINE} & set(have))}
    records: dict[str, dict] = {}

    def one(test: str) -> tuple[str, dict | str | None]:
        return test, None if time.monotonic() > end else measure(test, args.timeout)

    with ThreadPoolExecutor(args.workers) as pool:
        for n, (test, got) in enumerate(pool.map(one, todo), 1):
            if isinstance(got, dict):
                records[test] = got
                why = "starts a process" if got["child"] else str(got["outcomes"])
            else:
                why = got or "no time left"
                if got:
                    keep.pop(test, None)
            print(f"[{n}/{len(todo)}] {test}: {why}", flush=True)
            if n % 20 == 0:
                save(merged(keep, records, ROOT))  # a run that is stopped keeps what it measured
    out = merged(keep, records, ROOT)
    save(out)
    print(f"wrote {len(out) - 1} entries to {affected_tests.SCAN_MAP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
