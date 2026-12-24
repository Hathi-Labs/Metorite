"""The runner of the scripted profiler eval (SEM-13c). See README.md.

    uv run python -m evals.semantic.profiler --check
    uv run python -m evals.semantic.profiler --scripted --out X.json
    uv run python -m evals.semantic.profiler --compare B.json,A.json
    uv run python -m evals.semantic.profiler --map-scripted [--out M.json]

``--scripted`` runs each server two times and writes ``X.json`` and
``X.holdout.json`` through ``splits.save``. ``--compare`` reads two such pairs
with ``compare.compare``. ``--check`` imports no gateway code and runs no
profile.

**The seal.** A server is held out when its id is in ``servers_holdout.py``,
whatever its tags say. A held-out server shows as its position only. Its run
writes no print, log or warning. A fault of its run becomes
:class:`HeldOutFailure`, which holds the type of the error and the position. A
fault of a tune run keeps its full detail.
"""

from __future__ import annotations

import argparse
import io
import logging
import warnings
from collections.abc import Iterator, Sequence
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any

from structlog.testing import capture_logs

from evals.one_assistant_measure import compare, splits
from evals.semantic.profiler import checks
from evals.semantic.profiler.servers import SERVERS
from evals.semantic.profiler.servers_holdout import HOLDOUT

#: The arm of each row, and the two repeats that ``compare.compare`` needs.
ARM = "scripted"
REPEATS = 2

EXIT_PASS, EXIT_FAIL, EXIT_NO_GO = 0, 1, 2

#: What a line says in place of the id of a held-out server.
HELD = "held-out server"


class HeldOutFailure(RuntimeError):
    """A run on a held-out server failed. The text holds the position of the
    server and the type of the error only."""


def held_position(server: checks.Server) -> int | None:
    """The position of *server* in the held-out module, from 1, or None for a
    tune server. The id decides, never a tag."""
    return next((n for n, held in enumerate(HOLDOUT, start=1) if held.id == server.id), None)


def label(server: checks.Server) -> str:
    """The name of *server* in a line: its id, or its held-out position."""
    position = held_position(server)
    return server.id if position is None else f"{HELD} #{position}"


def problems() -> list[str]:
    """Each fault of the two server sets, one line each. A held-out server has
    no name in a line."""
    every = (*SERVERS, *HOLDOUT)
    try:
        splits.check_unique_ids(every)
    except ValueError:
        return ["a server id is used by two servers"]
    return [message if server is None else f"{label(server)}: {message}"
            for server, message in checks.check_set(SERVERS, HOLDOUT)]


#: The stored baseline of the map arm (SEM-20e). The live run writes it.
MAP_BASELINE = Path(__file__).with_name("baseline.map.json")


def map_problems() -> list[str]:
    """Each fault of the map fixtures, the case of ``checks`` and the stored
    map baseline. No gateway code runs here."""
    import json

    from evals.semantic.profiler.map_servers import FAKE_TYPES, MAP_SERVERS

    found = checks.map_fixture_problems(MAP_SERVERS, FAKE_TYPES)
    found += [f"map_arm_scores_a_wrong_type_as_wrong: {m}"
              for m in checks.map_arm_scores_a_wrong_type_as_wrong()]
    stored = (json.loads(MAP_BASELINE.read_text(encoding="utf-8"))
              if MAP_BASELINE.exists() else None)
    return found + checks.map_baseline_problems(stored)


def check() -> int:
    found = problems() + map_problems()
    if found:
        for line in found:
            print(f"FAIL {line}")
        return EXIT_FAIL
    print(f"server sets whole: {len(SERVERS)} tune, {len(HOLDOUT)} held-out, "
          f"{len(checks.RULES)} rules covered")
    print("map baseline: " + ("stored" if MAP_BASELINE.exists()
                              else "none yet, the live run writes it"))
    for server in (*SERVERS, *HOLDOUT):
        detail = f"{len(server.tools)} tools" if held_position(server) is None else "whole"
        print(f"  {label(server)}: {detail}")
    return EXIT_PASS


@contextmanager
def _muted() -> Iterator[None]:
    """No print, log or warning of the block reaches a console or a report."""
    before = logging.root.manager.disable
    sink = io.StringIO()
    with redirect_stdout(sink), redirect_stderr(sink), warnings.catch_warnings(), capture_logs():
        warnings.simplefilter("ignore")
        logging.disable(logging.CRITICAL)
        try:
            yield
        finally:
            logging.disable(before)


def _run_one(server: checks.Server) -> tuple[Any, Any, dict[str, bool]]:
    from evals.semantic.profiler import world

    with world.open_world(server) as seen:
        out = seen.profile()
    breaches = seen.breaches(out)
    if breaches:
        raise world.NetworkReached(", ".join(breaches))
    return out, seen, checks.check_run(server, out.outcome, out.left_out, seen.calls, seen.bodies)


def observe(server: checks.Server) -> tuple[Any, Any, dict[str, bool]]:
    """``(profile, world, checks)`` of one run on *server*. It raises
    ``NetworkReached`` for a tune run that reached a network or a model. Each
    fault of a held-out run raises :class:`HeldOutFailure`."""
    # The import logs. It runs before the mute, and it reads no server.
    from evals.semantic.profiler import world  # noqa: F401

    position = held_position(server)
    if position is None:
        return _run_one(server)
    try:
        with _muted():
            return _run_one(server)
    except KeyboardInterrupt:
        raise
    except BaseException as exc:  # the message can hold a held-out value
        kind = type(exc).__name__
    # Outside the ``except`` block, so the new error keeps no trace of the old.
    raise HeldOutFailure(f"{HELD} #{position} raised {kind}")


def replay(repeats: int = REPEATS) -> tuple[dict[str, Any], list[tuple[int, str | None]]]:
    """``(results, sent)`` of *repeats* runs of each server. *sent* holds the
    ``requests`` and the ``decide`` reason of the ``Profile`` of each run. It
    raises ``NetworkReached`` or :class:`HeldOutFailure`, so no result of a
    failed run is written."""
    rows: list[dict[str, Any]] = []
    sent: list[tuple[int, str | None]] = []
    for repeat in range(1, repeats + 1):
        for server in (*SERVERS, *HOLDOUT):
            out, _seen, results = observe(server)
            sent.append((out.requests, out.decide))
            rows.append({
                "scenario": server.id,
                # The module of the server decides the split, never its tags.
                "split": splits.TUNE if held_position(server) is None else splits.HOLDOUT,
                "tags": list(server.tags),
                "arm": ARM,
                "repeat": repeat,
                "turn": 1,
                "checks": results,
            })
    # The header holds no id, no hash and no date: ``seal`` copies it to the
    # public file.
    return {"eval": "profiler_scripted", "repeats": repeats, "rows": rows}, sent


def _report(rows: list[dict[str, Any]]) -> bool:
    """Print one line for each server, and return True when each check passes.
    A held-out line holds counts only."""
    passed_all = True
    for server in (*SERVERS, *HOLDOUT):
        mine = [r for r in rows if r["scenario"] == server.id]
        total = sum(len(r["checks"]) for r in mine)
        failed = [name for r in mine for name, ok in r["checks"].items() if not ok]
        line = f"{label(server)}: {total - len(failed)} of {total} checks pass"
        if failed and held_position(server) is None:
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
        data, _sent = replay()
    except (NetworkReached, HeldOutFailure) as exc:
        print(f"NO-GO: {exc}")
        return EXIT_NO_GO
    out.parent.mkdir(parents=True, exist_ok=True)
    splits.save(out, data)
    passed = _report(data["rows"])
    print(f"wrote {out.name} and {splits.sibling(out).name}")
    return EXIT_PASS if passed else EXIT_FAIL


def map_scripted(out: Path | None) -> int:
    """The map arm with the scripted caller. It runs no model. It prints the
    scores of each arm, and it writes a file labelled ``scripted`` for --out."""
    import json

    from evals.semantic.profiler import map_arm

    results = map_arm.run_both()
    data = map_arm.report(results, "scripted")
    for arm, scores in data["arms"].items():
        print(f"{arm}: {scores['right']} right, {scores['wrong']} wrong, "
              f"{scores['unmapped']} unmapped of {scores['entities']}")
    if out is not None:
        out.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {out.name}")
    return EXIT_FAIL if checks.map_baseline_problems(data) else EXIT_PASS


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
    mode.add_argument("--map-scripted", action="store_true",
                      help="the map arm with a scripted caller, no model")
    args = parser.parse_args(argv)
    if args.map_scripted:
        return map_scripted(args.out)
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
