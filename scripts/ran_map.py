"""CIV-33g: the files that each test file runs, and what a pull request would run with that map.

    python3 scripts/ran_map.py merge --records junit --out ran_map.json
    uv run python scripts/ran_map.py report --map ran_map.json --count 30

``merge`` makes one map of the records of ``ran_map_plugin.py``. A FULL pr-check run does this,
and keeps the map as the artifact ``ran-map``.

``report`` is a shadow: the gate does not read the map. For each of the last commits of
``--ref`` it prints the share of the test time that the gate picks, and the share with the map.
With the map, a test that the gate picks only by the import graph stays only when it ran a
changed file. These stay in each case:
- a test that is not in the map, that changed, or that imports a changed test file,
- a test that names a changed path,
- a test that started a child process that can run code of the repo,
- each SAFETY fence, and each scanner that the gate runs.
A test that ran a changed file joins, also when the gate leaves it out.

A commit is ``blind`` when it changes a file that the recorder can never name, or did not name:
a migration, a data file, a module with no function, a new module. The map then answers nothing,
and the pick of the gate stays. The report counts these commits.

The report is a measure and no proof. The map is of one run, and the last commits are not in it.
A change of a constant, a model field or a decorator in a module that has functions also reads
as mapped, but the recorder sees functions only. Slice 2 has to keep the gate for such a change.

Fence: tests/unit/test_ran_map.py.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import affected_tests as sel  # noqa: E402

#: The programs that run no code of the repo. Each other child can, and the recorder does not see it.
SAFE_CHILD = {"git", "ps", "uname", "psql", "pg_dump", "pg_restore", "createdb", "dropdb"}
#: The FULL reasons that the map would answer: too many tests import or load a module.
GRAPH_REASON = re.compile(r"\d+ test files (import|load) it")


def merge(folder: Path) -> dict:
    """One map from every record below ``folder``: {"files": [...], "ran": {test: [index]},
    "child": {test: [program]}}. A file has a number, because each is in hundreds of lists."""
    ran: dict[str, set[str]] = {}
    child: dict[str, set[str]] = {}
    for path in sorted(folder.rglob("ran-*.json")):
        try:
            one = json.loads(path.read_text(encoding="utf-8"))
            parts = [{t: set(map(str, names)) for t, names in one[k].items()} for k in ("ran", "child")]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"::warning::{path.name} is no record of the plugin, so it is left out: {exc!r}")
            continue
        for whole, part in zip((ran, child), parts, strict=True):
            for test, names in part.items():
                whole.setdefault(test, set()).update(names)
    files = sorted(set().union(*ran.values())) if ran else []
    number = {f: i for i, f in enumerate(files)}
    return {
        "files": files,
        "ran": {t: sorted(number[f] for f in fs) for t, fs in sorted(ran.items())},
        "child": {t: sorted(p) for t, p in sorted(child.items())},
    }


def load(path: Path) -> tuple[dict[str, set[str]], set[str]]:
    """(test file -> the files that it ran, the tests that started a child not in SAFE_CHILD)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    ran = {t: {data["files"][i] for i in ids} for t, ids in data["ran"].items()}
    return ran, {t for t, ps in data["child"].items() if set(ps) - SAFE_CHILD}


def blind(changed: list[str], ran: dict[str, set[str]]) -> list[str]:
    """The changed files that the map cannot answer for. See the top of this file."""
    known = set().union(*ran.values())
    data = set(sel.data_files(changed))
    return [
        c for c in changed
        if c.startswith("infra/") or c in data
        or (c.endswith(".py") and c not in known and not c.startswith(("tests/", *sel.FRONTEND_APPS)))
    ]


def with_map(
    changed: list[str], verdict: dict, ran: dict[str, set[str]], child: set[str],
    tests: dict[str, str], floor: set[str],
) -> set[str]:
    """The test files that the gate would pick with the map. See the top of this file."""
    if any(not GRAPH_REASON.search(r) for r in verdict["reasons"]):
        return set(tests)
    picked = set(tests) if verdict["full"] else set(verdict["files"]) & set(tests)
    joins = {t for t in tests if ran.get(t, set()) & set(changed)}
    if blind(changed, ran):
        return picked | joins
    stay = {
        t for t in picked
        if t not in ran or t in child or t in floor or t in changed or any(c in tests[t] for c in changed)
    }
    return stay | joins


def _git(*args: str) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True, encoding="utf-8")
    return done.stdout


def report(path: Path, count: int, ref: str) -> None:
    ran, child = load(path)
    tests = sel._texts(sorted((ROOT / sel.TESTS).glob("test_*.py")), ROOT)
    seconds = sel.file_durations()
    whole = sum(seconds.get(t, 0) for t in tests)
    scanners, safety = sel.scanning_tests(tests), set(sel._safety_fences(ROOT))
    print(f"{len(set(ran) & set(tests))} of {len(tests)} test files in the map, {len(child & set(tests))} with a child process")
    helpers = sel._texts(sorted((ROOT / sel.TESTS).glob("_*.py")), ROOT)
    now, then, unseen = [], [], 0
    for commit in _git("log", "--first-parent", "--format=%H", "-n", str(count), ref).split():
        base = f"{commit}^1"
        changed = _git("diff", "--name-only", "--no-renames", base, commit).splitlines()
        if not any(c.endswith(".py") for c in changed):
            continue
        verdict = sel.gate(changed, diff=sel.gate_diff(base, ROOT, commit), texts=sel.gate_flag_texts(base, ROOT, commit))
        floor = safety | (scanners - sel.scanners_not_reached(scanners, changed, ROOT))
        floor |= sel.suffix_scanning_tests(changed, tests)
        floor |= sel.close_over_test_imports({c for c in changed if c in tests}, tests, helpers)
        gate = set(tests) if verdict["full"] else set(verdict["files"]) & set(tests)
        mapped = with_map(changed, verdict, ran, child, tests, floor)
        shares = [100 * sum(seconds.get(t, 0) for t in p) / whole for p in (gate, mapped)]
        dark = bool(blind(changed, ran))
        unseen += dark
        now.append(shares[0])
        then.append(shares[1])
        print(f"{commit[:9]} gate {shares[0]:3.0f}%{' FULL' if verdict['full'] else ''}  map {shares[1]:3.0f}%  "
              f"new {len(mapped - gate)}{'  blind' if dark else ''}", flush=True)
    if now:
        print(f"median of {len(now)} commits: gate {statistics.median(now):.0f}%, map {statistics.median(then):.0f}%, "
              f"{unseen} commits blind")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cmds = p.add_subparsers(dest="cmd", required=True)
    m = cmds.add_parser("merge")
    m.add_argument("--records", type=Path, required=True)
    m.add_argument("--out", type=Path, required=True)
    r = cmds.add_parser("report")
    r.add_argument("--map", type=Path, required=True)
    r.add_argument("--count", type=int, default=30)
    r.add_argument("--ref", default="origin/main")
    args = p.parse_args(argv)
    if args.cmd == "report":
        report(args.map, args.count, args.ref)
        return 0
    data = merge(args.records)
    args.out.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"{args.out}: {len(data['ran'])} test files, {len(data['files'])} files that ran")
    return 0


if __name__ == "__main__":
    sys.exit(main())
