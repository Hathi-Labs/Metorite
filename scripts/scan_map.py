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

A scanner gets NO entry, and so always runs, when a test of it failed or skipped, when it
starts another process, or when no test ran. Set the two database addresses
(``scripts/dev_db.sh --export``), or each R8 scanner skips and gets no entry.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import affected_tests

ROOT = affected_tests.ROOT


def tops(folders: list[str]) -> list[str]:
    """The folders with no parent in the list. An entry stands for all below it."""
    have = set(folders)
    if "." in have:
        return ["."]
    return sorted(f for f in have if not any(f[:i] in have for i, c in enumerate(f) if c == "/"))


def entry(test: str, seen: dict, root: Path = ROOT) -> dict | None:
    """The map entry of one measured test file, or None when the run proves too little."""
    if seen["child"] or set(seen["outcomes"]) != {"passed"}:
        return None
    scan = tops(seen["folders"])
    below = [f for f in seen["files"] if not affected_tests.scan_hits({"scan": scan, "files": []}, [f])]
    sources = sorted({test, *seen["sources"]})
    return {"scan": scan, "files": below, "sources": sources,
            "sig": affected_tests.scan_signature(sources, root)}


def measure(test: str, limit: int) -> tuple[str, dict | None, str]:
    """Run one test file alone. Returns (test, entry or None, why there is no entry)."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "seen.json"
        env = {**os.environ, "SCAN_MAP_ROOT": str(ROOT), "SCAN_MAP_OUT": str(out),
               "PYTHONPATH": os.pathsep.join(filter(None, [str(ROOT / "scripts"), os.environ.get("PYTHONPATH")]))}
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "scan_map_plugin", "-p", "no:cacheprovider",
               "-p", "no:xdist", test]
        try:
            subprocess.run(cmd, cwd=ROOT, env=env, timeout=limit, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False)
            seen = json.loads(out.read_text(encoding="utf-8"))
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            return test, None, type(exc).__name__
    got = entry(test, seen)
    return test, got, "" if got else ("starts a process" if seen["child"] else str(seen["outcomes"]))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--all", action="store_true", help="measure every scanner again")
    ap.add_argument("--check", action="store_true", help="count the entries, and measure nothing")
    ap.add_argument("--workers", type=int, default=2)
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
    out = {t: e for t, e in have.items() if t in good and t not in todo}
    with ThreadPoolExecutor(args.workers) as pool:
        for n, (test, got, why) in enumerate(pool.map(lambda t: measure(t, args.timeout), todo), 1):
            if got:
                out[test] = got
            print(f"[{n}/{len(todo)}] {test}: {'ok' if got else 'no entry, ' + why}", flush=True)
    lines = [f"{json.dumps(t)}: {json.dumps(out[t], sort_keys=True)}" for t in sorted(out)]
    (ROOT / affected_tests.SCAN_MAP).write_text("{\n" + ",\n".join(lines) + "\n}\n", encoding="utf-8")
    print(f"wrote {len(out)} entries to {affected_tests.SCAN_MAP}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
