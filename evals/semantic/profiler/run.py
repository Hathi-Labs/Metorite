"""The runner of the scripted profiler eval (SEM-13c). See README.md.

    uv run python -m evals.semantic.profiler --check
    uv run python -m evals.semantic.profiler --scripted --out X.json
    uv run python -m evals.semantic.profiler --compare B.json,A.json

``--scripted`` runs each server two times and writes ``X.json`` and
``X.holdout.json`` through ``splits.save``. ``--compare`` reads two such pairs
with ``compare.compare``. ``--check`` imports no gateway code and runs no
profile.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from evals.one_assistant_measure import compare, splits
from evals.semantic.profiler import checks
from evals.semantic.profiler.servers import SERVERS
from evals.semantic.profiler.servers_holdout import HOLDOUT

#: The arm of each row, and the two repeats that ``compare.compare`` needs.
ARM = "scripted"
REPEATS = 2

EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2


def problems() -> list[str]:
    """Each fault of the two server sets, one line each. A held-out server has
    no name in a line."""
    every = (*SERVERS, *HOLDOUT)
    try:
        splits.check_unique_ids(every)
    except ValueError:
        return ["a server id is used by two servers"]
    return [message if server is None else f"{splits.label(server)}: {message}"
            for server, message in checks.check_set(SERVERS, HOLDOUT)]


def check() -> int:
    found = problems()
    if found:
        for line in found:
            print(f"FAIL {line}")
        return EXIT_FAIL
    print(f"server sets whole: {len(SERVERS)} tune, {len(HOLDOUT)} held-out, "
          f"{len(checks.RULES)} rules covered")
    for server in (*SERVERS, *HOLDOUT):
        print(f"  {splits.label(server)}: {len(server.tools)} tools")
    return EXIT_PASS


def replay(repeats: int = REPEATS) -> tuple[dict[str, Any], list[Any]]:
    """``(results, profiles)`` of *repeats* runs of each server. Each profile
    is the ``Profile`` of one run. It raises ``NetworkReached`` when a run
    reached a network or a model, so no result of such a run is written."""
    from evals.semantic.profiler import world

    rows: list[dict[str, Any]] = []
    profiles: list[Any] = []
    for repeat in range(1, repeats + 1):
        for server in (*SERVERS, *HOLDOUT):
            with world.open_world(server) as seen:
                out = seen.profile()
            breaches = seen.breaches(out)
            if breaches:
                raise world.NetworkReached(", ".join(breaches))
            profiles.append(out)
            rows.append({
                "scenario": server.id,
                "split": splits.split_of(server),
                "tags": list(server.tags),
                "arm": ARM,
                "repeat": repeat,
                "turn": 1,
                "checks": checks.check_run(server, out.outcome, out.left_out, seen.calls,
                                           seen.bodies),
            })
    # The header holds no id, no hash and no date: ``seal`` copies it to the
    # public file.
    return {"eval": "profiler_scripted", "repeats": repeats, "rows": rows}, profiles


def _report(rows: list[dict[str, Any]]) -> bool:
    """Print one line for each server, and return True when each check passes.
    A held-out line holds counts only."""
    passed_all = True
    for server in (*SERVERS, *HOLDOUT):
        mine = [r for r in rows if r["scenario"] == server.id]
        total = sum(len(r["checks"]) for r in mine)
        failed = [name for r in mine for name, ok in r["checks"].items() if not ok]
        line = f"{splits.label(server)}: {total - len(failed)} of {total} checks pass"
        if failed and splits.split_of(server) == splits.TUNE:
            line += f" (fails: {', '.join(sorted(set(failed)))})"
        print(line)
        passed_all = passed_all and not failed
    for name in (splits.TUNE, splits.HOLDOUT):
        mine = [r for r in rows if r["split"] == name]
        print(f"{name}: {sum(bool(splits.turn_passes(r)) for r in mine)} of {len(mine)} "
              "runs pass")
    return passed_all


def scripted(out: Path) -> int:
    from evals.semantic.profiler.world import NetworkReached

    try:
        data, _profiles = replay()
    except NetworkReached as exc:
        print(f"NO-GO: {exc}")
        return EXIT_NO_GO
    out.parent.mkdir(parents=True, exist_ok=True)
    splits.save(out, data)
    passed = _report(data["rows"])
    print(f"wrote {out.name} and {splits.sibling(out).name}")
    return EXIT_PASS if passed else EXIT_FAIL


def compare_files(pair: str) -> int:
    """``compare.compare`` of ``B.json,A.json``, with the tag and the arm of
    this eval. The exit code is the code of ``compare``."""
    parts = [p.strip() for p in pair.split(",") if p.strip()]
    if len(parts) != 2:
        print("NO-GO: --compare takes two files, B.json,A.json")
        return EXIT_NO_GO
    try:
        report, code = compare.compare(Path(parts[0]), Path(parts[1]),
                                       t_tag=checks.T_TAG, arm=ARM)
    except (OSError, ValueError) as exc:
        print(f"NO-GO: cannot read the files ({type(exc).__name__})")
        return EXIT_NO_GO
    print(report)
    return code


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.semantic.profiler")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check the two server sets")
    mode.add_argument("--scripted", action="store_true", help="run the profiler, no model")
    mode.add_argument("--compare", metavar="B.json,A.json", help="apply the win margin")
    parser.add_argument("--out", type=Path, help="the results file of --scripted")
    args = parser.parse_args(argv)
    if args.check:
        return check()
    if args.compare is not None:
        return compare_files(args.compare)
    if args.out is None:
        parser.error("--scripted needs --out X.json")
    found = problems()
    if found:
        print(f"NO-GO: the server sets have {len(found)} faults. Run --check.")
        return EXIT_NO_GO
    return scripted(args.out)
