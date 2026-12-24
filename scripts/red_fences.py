"""The test files that turned pr-check red lately: `tests/red_fences.txt` (task 2329).

    python scripts/red_fences.py            # read the last 7 days of GitHub, rewrite the list
    python scripts/red_fences.py --days 2

An author who picks tests by hand misses the fences that read the source, and pr-check
says so 20 minutes later. The same fences catch one lane after another. So
`scripts/affected_tests.py --quick --run` runs this list before a push.

Measured on the red runs of 2026-12-22 to 12-24: a list of the files that were red on ANOTHER
branch 3 to 24 hours before touches 17% to 26% of the later red runs, with 156 s of test time.
The cheapest files of the whole selection touched 43%, but cost 600 s of test time, and the
box killed that run for lack of memory.

GitHub keeps the junit files of a run for about a week, so the list keeps its older lines for
KEEP_DAYS. A file over MAX_SECONDS stays out: pr-check runs it. Read only on GitHub.
The nightly PR of scripts/refresh_test_durations.py refreshes the list too.
Fence: tests/unit/test_affected_tests_quick.py.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIST = ROOT / "tests" / "red_fences.txt"
KEEP_DAYS = 30
MAX_SECONDS = 15.0
#: The whole list. Over it, a file that does not fit stays out, and the newest red days choose first.
MAX_TOTAL = 300.0
#: The nightly unit has 15 minutes, and the durations PR comes after this fetch.
FETCH_SECONDS = 300
HEAD = (
    "# The test files that turned pr-check red lately, with the last day. Written by\n"
    "# scripts/red_fences.py. `scripts/affected_tests.py --quick --run` runs them.\n"
)


def read_list(path: Path = LIST) -> dict[str, str]:
    """{test file: last red day}. A missing list is empty."""
    if not path.exists():
        return {}
    rows = [ln.split() for ln in path.read_text(encoding="utf-8").splitlines()]
    return {r[1]: r[0] for r in rows if len(r) == 2 and r[0] != "#"}


def red_files(junit: Path) -> set[str]:
    """The test files with a failure or an error in one junit file."""
    out = set()
    for case in ET.parse(junit).iter("testcase"):
        if any(k.tag in ("failure", "error") for k in case):
            parts = (case.get("classname") or "").split(".")
            stem = next((i for i, p in enumerate(parts) if p.startswith("test_")), None)
            if stem is not None:
                out.add("/".join(parts[: stem + 1]) + ".py")
            elif Path(case.get("file") or "").name.startswith("test_"):
                out.add(case.get("file", ""))  # a file that fails at import has no class name
    return out


def merge(old: dict[str, str], new: dict[str, str], today: dt.date, seconds: dict[str, float],
          root: Path = ROOT) -> dict[str, str]:
    """The newest day of each file, with no old, slow or deleted file, in MAX_TOTAL seconds."""
    days = dict(old)
    for name, day in new.items():
        days[name] = max(day, days.get(name, ""))
    first = (today - dt.timedelta(days=KEEP_DAYS)).isoformat()
    out: dict[str, str] = {}
    total = 0.0
    for name, day in sorted(days.items(), key=lambda r: (r[1], r[0]), reverse=True):
        cost = seconds.get(name, 0.0)
        if day >= first and cost <= MAX_SECONDS and total + cost <= MAX_TOTAL and (root / name).is_file():
            out[name] = day
            total += cost
    return out


def gh(*args: str) -> str:
    return subprocess.run(["gh", *args], cwd=ROOT, capture_output=True, text=True, check=True,
                          encoding="utf-8", timeout=60).stdout


def fetch(days: int, today: dt.date) -> dict[str, str]:
    since = (today - dt.timedelta(days=days)).isoformat()
    runs = json.loads(gh("run", "list", "--workflow", "pr-check.yml", "--status", "failure", "--limit", "1000",
                         "--created", f">={since}", "--json", "databaseId,createdAt"))
    out: dict[str, str] = {}
    end = time.monotonic() + FETCH_SECONDS
    late: list[int] = []
    with tempfile.TemporaryDirectory() as tmp:
        def safe(run: dict) -> tuple[str, set[str]]:
            try:
                return one(run)
            except (subprocess.SubprocessError, ValueError, ET.ParseError):
                late.append(run["databaseId"])  # one bad answer must not lose the other runs
                return "", set()

        def one(run: dict) -> tuple[str, set[str]]:
            rid = str(run["databaseId"])
            if time.monotonic() > end:
                late.append(run["databaseId"])
                return "", set()
            to = Path(tmp) / rid
            jobs = json.loads(gh("run", "view", rid, "--json", "jobs"))["jobs"]
            red = [re.search(r"Unit tests \(shard (\d+)\)", j["name"]) for j in jobs if j["conclusion"] == "failure"]
            names = [arg for m in red if m for arg in ("-n", f"junit-shard-{m[1]}")]
            if names:
                # An expired file makes gh exit 1. The other runs still count.
                subprocess.run(["gh", "run", "download", rid, *names, "-D", str(to)],
                               cwd=ROOT, capture_output=True, timeout=120)
            return run["createdAt"][:10], {f for x in to.rglob("*.xml") for f in red_files(x)}
        with ThreadPoolExecutor(12) as pool:
            for day, files in pool.map(safe, runs):
                for f in files:
                    out[f] = max(day, out.get(f, ""))
    print(f"{len(runs)} red runs since {since}: {len(out)} test files"
          + (f". Not read: {len(late)} runs" if late else ""))
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--days", type=int, default=7)
    args = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT / "scripts"))
    from affected_tests import file_durations

    today = dt.datetime.now(dt.UTC).date()
    seconds = file_durations()
    rows = merge(read_list(), fetch(args.days, today), today, seconds)
    LIST.write_text(HEAD + "".join(f"{d} {n}\n" for n, d in sorted(rows.items())), encoding="utf-8")
    print(f"{LIST.relative_to(ROOT)}: {len(rows)} files, {sum(seconds.get(n, 0) for n in rows):.0f} s of test time")
    return 0


if __name__ == "__main__":
    sys.exit(main())
