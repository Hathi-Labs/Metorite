#!/usr/bin/env python3
"""How often is the guess of a project right? (WS-64 PF-2, task 6577).

Spec: ``project-docs/specs/one_projects_app.md`` §9f.5 item 5.

It takes tasks that people filed on company boards, hides the project, and asks
``guess.guess_standings`` for it again, as the person who made the task. The
task under test is left out, so it is never its own similar task. Run it on the
reduced production copy, as the application role::

    uv run python scripts/eval_project_guess.py
    uv run python scripts/eval_project_guess.py --sample 100 --seed 2

``DATABASE_URL`` names the copy. The host must be this machine: the script
refuses any other host, and a URL whose query names a server. Each transaction
is READ ONLY, and it needs no flag.

It prints counts only: no title, no name, no address and no id. An error prints
its class only. It stops after ``--seconds``, 60 by default.

**The sample.** A task with the source ``manual`` or ``email``, with an active
member as its maker. It is no subtask, because a subtask takes the project of
its parent. It is not archived, and it is in a project that its maker can still
add a task to. The order is a hash of the id and the seed, so one seed gives
one sample.

**The limits.** The later tasks of a project count too, so the share is a
little higher than on the day of the capture. A task that a person made on a
board, and not in a capture box, counts as well.

Fences: ``tests/unit/test_projects_guess_r8.py``, and
``tests/unit/test_projects_guess.py`` for the host.
"""
from __future__ import annotations

import argparse
import asyncio
import math
import sys
import time
from collections import Counter
from collections.abc import Sequence
from typing import Any, NamedTuple

SAMPLE = 300
SECONDS = 60.0
#: §9f.5 item 5: the share of the strong guesses that must be right.
PASS_RIGHT = 0.8
#: §9f.5 item 3: the time of one guess at p95.
PASS_MS = 300
LOCAL = frozenset({"localhost", "127.0.0.1", "::1"})
#: The query keys of a URL that can name another server.
SERVER_KEYS = frozenset({"host", "hostaddr", "service", "servicefile", "dsn"})
#: The pairs of a bar and a lead that the last table compares.
SCORES = (0.5, 0.6, 0.7, 0.75, 0.8, 0.9)
LEADS = (0.0, 0.1, 0.25, 0.4)


class Asked(NamedTuple):
    """One guess of the run. ``place`` is the place of the right project in the
    answer, from 0, or -1. No field holds a text of a person."""

    found: tuple[Any, ...]
    place: int
    kind: str
    ms: float


def _tasks_sql() -> str:
    from gateway.routes.projects.core import _COMPANY_HOMES_SQL, triage_exclusion_clause

    return (
        "SELECT t.id::text AS id, t.title, lower(t.created_by) AS maker, "
        "t.project_id::text AS project_id FROM pm_tasks t "
        "WHERE t.organization_id = CAST(:vis_org AS uuid) "
        "AND t.archived_at IS NULL AND t.parent_task_id IS NULL "
        "AND btrim(t.title) <> '' "
        "AND coalesce(t.source, 'manual') IN ('manual', 'email') "
        f"AND {triage_exclusion_clause('t')} "
        f"AND t.project_id IN ({_COMPANY_HOMES_SQL}) "
        "AND EXISTS (SELECT 1 FROM app_user u WHERE lower(u.email) = lower(t.created_by) "
        "AND u.status = 'active' AND u.organization_id = t.organization_id) "
        "ORDER BY md5(t.id::text || CAST(:seed AS text)) LIMIT :n"
    )


async def _organizations() -> list[str]:
    from gateway.db import get_db
    from sqlalchemy import text

    async with await get_db() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        return [r.id for r in (await db.execute(
            text("SELECT id::text AS id FROM organization ORDER BY id"))).fetchall()]


async def run(orgs: Sequence[str] = (), *, sample: int = SAMPLE, seed: str = "1",
              seconds: float = SECONDS) -> tuple[list[Asked], Counter[str]]:
    """The guesses of *sample* tasks over *orgs*, and the counts of the run."""
    from gateway.db import tenant_session
    from gateway.routes.projects import core, guess
    from sqlalchemy import text

    read_only = text("SET TRANSACTION READ ONLY")
    notes: Counter[str] = Counter()
    queue: list[tuple[str, Any]] = []
    for org in list(orgs) or await _organizations():
        async with tenant_session(org) as db:
            await db.execute(read_only)
            rows = (await db.execute(text(_tasks_sql()), {
                "vis_org": org, "seed": seed, "n": sample})).fetchall()
        if rows:
            notes["organizations"] += 1
            queue.append((org, rows))
    # In turns over the organizations, so a big one does not fill the sample.
    turns = [(org, rows[i]) for i in range(sample) for org, rows in queue if i < len(rows)]

    asked: list[Asked] = []
    until = time.monotonic() + seconds
    for org, task in turns[:sample]:
        if time.monotonic() > until:
            notes["stopped_by_time"] = 1
            break
        started = time.perf_counter()
        async with tenant_session(org) as db:
            await db.execute(read_only)
            vis = await core.resolve_visibility_for(db, task.maker)
            found = await guess.guess_standings(
                db, vis, task.title[:guess.TEXT_CHARS], exclude_task_ids=[task.id])
            ms = (time.perf_counter() - started) * 1000
            homes = {row.id for row in await core.company_task_homes(db, vis)}
        if task.project_id not in homes:
            notes["maker_cannot_add_there_now"] += 1
            continue
        ids = [str(s.home.id) for s in found]
        why = guess.answer_of(found)["why"]
        asked.append(Asked(tuple(found), ids.index(task.project_id) if task.project_id in ids
                           else -1, why["kind"] if why else "none", ms))
    return asked, notes


def _share(part: int, whole: int) -> str:
    return f"{part / whole:.1%} ({part}/{whole})" if whole else "n/a (0/0)"


def report(asked: Sequence[Asked], notes: Counter[str]) -> list[str]:
    """The lines of the report. Counts, shares and times only."""
    from gateway.routes.projects import guess

    strong = [a for a in asked if guess.is_strong(a.found)]
    right = [a for a in strong if a.place == 0]
    times = sorted(a.ms for a in asked)
    p95 = times[math.ceil(len(times) * 0.95) - 1] if times else 0.0
    out = [
        f"tasks asked: {len(asked)} in {notes['organizations']} organizations",
        f"left out, the maker cannot add there now: {notes['maker_cannot_add_there_now']}",
        f"stopped by the time limit: {'yes' if notes['stopped_by_time'] else 'no'}",
        f"bar {guess.STRONG_SCORE}, lead {guess.STRONG_LEAD}",
        f"strong: {_share(len(strong), len(asked))}",
        f"strong and right: {_share(len(right), len(strong))}",
    ]
    for kind in ("name", "similar"):
        ours = [a for a in strong if a.kind == kind]
        out.append(f"  by {kind}: {_share(sum(a.place == 0 for a in ours), len(ours))}")
    shown = [a for a in asked if a.found and a not in strong]
    out += [
        f"weak: {_share(len(shown), len(asked))}",
        f"weak, right project in the first two: {_share(sum(0 <= a.place < 2 for a in shown), len(shown))}",
        f"p95: {p95:.0f} ms",
        "bar  lead  strong  right",
    ]
    for score in SCORES:
        for lead in LEADS:
            hits = [a for a in asked if guess.is_strong(a.found, score=score, lead=lead)]
            out.append(f"{score:<4} {lead:<5} {_share(len(hits), len(asked))}  "
                       f"{_share(sum(a.place == 0 for a in hits), len(hits))}")
    passed = bool(strong) and len(right) / len(strong) >= PASS_RIGHT and p95 <= PASS_MS
    out.append(f"80% right and p95 of {PASS_MS} ms: {'PASS' if passed else 'FAIL'}")
    return out


def _on_this_machine() -> bool:
    """True when the engine will connect to this machine.

    It reads the URL that the engine takes (``DATABASE_URL`` of the
    environment wins over the setting) and the arguments that the driver gets.
    A query key that names a server is refused, also with a local value."""
    from acb_common.db import async_database_url
    from sqlalchemy.engine import make_url
    from sqlalchemy.exc import SQLAlchemyError

    try:
        url = make_url(async_database_url())
        if {key.lower() for key in url.query} & SERVER_KEYS:
            return False
        _, sent = url.get_dialect()().create_connect_args(url)
    except (SQLAlchemyError, ValueError):
        return False
    return url.host in LOCAL and sent.get("host") == url.host


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", action="append", default=[], help="one organization id. Repeat it")
    ap.add_argument("--sample", type=int, default=SAMPLE, help="the most tasks to ask")
    ap.add_argument("--seed", default="1", help="another seed gives another sample")
    ap.add_argument("--seconds", type=float, default=SECONDS, help="the time limit of the run")
    args = ap.parse_args(argv)
    if not _on_this_machine():
        print("DATABASE_URL does not name this machine. Use the reduced production copy.")
        return 2
    try:
        asked, notes = asyncio.run(run(
            args.org, sample=args.sample, seed=args.seed, seconds=args.seconds))
    except Exception as exc:
        print(f"The run failed: {type(exc).__name__}")
        return 1
    print("\n".join(report(asked, notes)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
