"""CRM · the repair of the app links that older merges left behind (BRAIN-12c, task 7257).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``, "12c, the design". Runbook:
``docs/crm_merge_links_repair.md``. The command is ``scripts/crm_merge_links_repair.py``. No
route calls this module, and no job does. ⚠️ A run that writes on a live company is an owner
act, because it changes customer data.

A merge before ``CRM_MERGE_APP_LINKS_ORGS`` left the links of the Studio apps on the record
that went. This module does for each of those merges what ``merge._move`` does today
(``objects_store.move_core_links``). It adds what moved to the row of the Recycle bin, so
the Undo of the merge gives it back.

**The order.** The merge that took A into B runs before the merge that took B away. So a link
goes A, B, C, and each merge holds its own part. ⚠️ The count of a merge comes right before
its own transaction. The links that the merge before it brought are there only then.

**Safe beside live use.** One merge is one short transaction. It takes the turn lock of the
imports, the mode of the CRM, the bin row, and then the org lock of the store, as an Undo
does. It reads the trace again under the locks. A second run changes nothing.

Fence: ``tests/unit/test_crm_merge_links_repair_r8.py``.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from acb_common.studio_query import QueryError
from gateway.routes.crm import change_log, flags, imports, recycle
from gateway.routes.crm.core import _tenant_session, is_mirror_mode
from gateway.routes.crm.journey_backfill import Refused, _name, organizations
from gateway.routes.crm.merge import _APPS, _HOST_KIND, MAX_MOVES
from gateway.studio import objects_store
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

#: Who the history of a record names.
ACTOR = "system:merge-repair"
#: How long one step waits for a lock. The org lock of the store has its own bound.
LOCK_TIMEOUT = "5s"
#: A save waits one second for the org lock, so the run gives it time after each merge.
PAUSE_S = 0.2
#: The merges between two lines of progress.
PROGRESS_EVERY = 50

BUSY, SLOW = "the company was busy", "the count or the move took too long"
MERGED_ON = "a person merged one of the records again during the run"
_NOUNS = {"leads": "leads", "contacts": "people", "organizations": "companies"}


@dataclass
class Report:
    """What one run found or moved. Counts only, and no record."""

    organization: str = ""
    #: The merges with a trace.
    merges: int = 0
    #: Of them, the ones that lead to no live record, or whose record is live again.
    no_end: int = 0
    #: The app records to move, or moved, by the kind of the CRM record.
    records: Counter[str] = field(default_factory=Counter)
    #: The merges that had such records.
    touched: int = 0
    #: App records that can never change (append-only).
    fixed: int = 0
    #: App records that stayed on the old id: they would pass the size limit, or a member
    #: changed them in the same moment.
    no_room: int = 0
    #: Merges that an Undo, an erase or a start over took during the run.
    changed: int = 0
    #: Merges with more rows than one merge can move. A new run does not help.
    too_large: int = 0
    #: Merges that stay for the next run, by the reason.
    left: Counter[str] = field(default_factory=Counter)

    @property
    def total(self) -> int:
        return sum(self.records.values())

    @property
    def whole(self) -> bool:
        """False when a merge stays that this command should have repaired."""
        return not (self.left or self.too_large)


def _flag(org: str) -> None:
    if not flags.app_links_allowed(org):
        raise Refused("CRM_MERGE_APP_LINKS_ORGS does not list this organization, or its CRM, its "
                      "merge or its Recycle bin is off. Turn the flag on first "
                      "(docs/flag_reload.md).")


async def _native(db: Any, org: str, *, lock: bool) -> None:
    if await is_mirror_mode(db, org, lock=lock):
        raise Refused("The CRM of this organization is a Zoho mirror. It has no merge, so this "
                      "job does not run on it.")


@asynccontextmanager
async def _session(org: str, *, write: bool = False) -> AsyncIterator[Any]:
    """One short transaction in the tenant of *org*. Without *write* it is READ ONLY."""
    async with _tenant_session(org) as db:
        if not write:
            await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SELECT set_config('lock_timeout', :t, true)"), {"t": LOCK_TIMEOUT})
        yield db


def in_order(found: Iterable[recycle.OldMerge], live: Mapping[tuple[str, str], str],
             ) -> list[recycle.OldMerge]:
    """The merges of *found* that end at a live record, the first one of each chain first.
    *live* is that record, from ``recycle.kept_records``."""
    found = list(found)
    kept = {(m.slug, m.gone): m.kept for m in found}

    def hops(m: recycle.OldMerge) -> int:
        n, now, end = 1, m.kept, live[m.slug, m.gone]
        while now != end and (m.slug, now) in kept and n <= recycle._MAX_HOPS:
            n, now = n + 1, kept[m.slug, now]
        return n

    return sorted((m for m in found if (m.slug, m.gone) in live),
                  key=lambda m: (-hops(m), m.at, m.gone))


async def _move(org: str, m: recycle.OldMerge, end: str, moves: int, told: Report) -> int | None:
    """Move the links of one merge, and save its trace, in one transaction. It gives the
    number of the app records, or None when it left the merge alone.

    ⚠️ *end* is the live record of the list. When a person merged a record of the chain again
    since, the list does not hold that merge. The link would stop on a record that is gone, so
    the merge waits for the next run."""
    _flag(org)
    async with _session(org, write=True) as db:
        await db.execute(text(imports._TURN_SQL), {"key": f"crm:import:{org}"})
        await _native(db, org, lock=True)
        held = await recycle.hold_merge(db, org, m.slug, m.gone)
        now = (await recycle.kept_records(db, org, [(m.slug, m.gone)])).get((m.slug, m.gone))
        if held is None or now is None:
            told.changed += 1
            return None
        if held.kept != m.kept or now != end:
            told.left[MERGED_ON] += 1
            return None
        if moves + sum(len(x["ids"]) for x in held.merged.get("moved") or []) > MAX_MOVES:
            told.too_large += 1
            return None
        items = [{"t": _APPS, **x} for x in await objects_store.move_core_links(
            db, ACTOR, _HOST_KIND[m.slug], m.gone, m.kept)]
        if items and held.entry is not None:
            await recycle.add_moved(db, org, held, items)
    return len({rid for x in items for rid in x["ids"]})


async def _one(org: str, m: recycle.OldMerge, end: str, told: Report, *, apply: bool) -> bool:
    """Count the links of one merge, or with *apply* move them. True when it tried to write."""
    async with _session(org) as db:
        moves, stays = await objects_store.count_core_links(db, _HOST_KIND[m.slug], m.gone)
    told.fixed += stays
    if not moves:
        return False
    done: int | None = moves
    if apply:
        done = await _move(org, m, end, moves, told)
    elif moves + m.rows > MAX_MOVES:
        told.too_large += 1
        done = None
    if done:
        told.records[m.slug] += done
        told.touched += 1
    if done is not None:
        told.no_room += max(0, moves - done)
    return apply


async def run(
    org: str, *, apply: bool = False, pause_s: float = PAUSE_S, report: Report | None = None,
    progress: Callable[[str], None] | None = None,
) -> Report:
    """Count the app records that older merges of *org* left behind, or with *apply* give
    them the record that stayed.

    A count needs no flag. Give it a *report* to keep the counts of the committed merges
    when a later one fails. A run that stops is safe to start again."""
    told = report if report is not None else Report()
    if apply:
        _flag(org)
    async with _session(org) as db:
        told.organization = await _name(db, org)
        if apply:
            await _native(db, org, lock=False)
        found = await recycle.old_merges(db, org)
        live = await recycle.kept_records(db, org, [(m.slug, m.gone) for m in found])
    todo = in_order(found, live)
    told.merges, told.no_end = len(found), len(found) - len(todo)
    for n, m in enumerate(todo, 1):
        wrote = apply
        try:
            wrote = await _one(org, m, live[m.slug, m.gone], told, apply=apply)
        except objects_store.StoreBusy:
            told.left[BUSY] += 1
        except QueryError:
            told.left[SLOW] += 1
        except DBAPIError as exc:
            if not change_log._LOCK_STATES & change_log._sqlstates(exc):
                raise
            told.left[BUSY] += 1
        if progress is not None and n % PROGRESS_EVERY == 0:
            progress(f"{n} of {len(todo)} merges done, {told.total} app records so far")
        if wrote and pause_s > 0:
            await asyncio.sleep(pause_s)
    return told


def lines(report: Report, *, apply: bool) -> list[str]:
    """The report of a run, for a terminal. Counts only."""
    verb = "moved" if apply else "to move"
    out = [f"Organization: {report.organization}",
           f"Merges with a trace: {report.merges}",
           f"App records {verb}: {report.total}, from {report.touched} merges"]
    out += [f"  {_NOUNS[slug]}: {n}" for slug, n in sorted(report.records.items())]
    out += [f"App records that can never change, and stay: {report.fixed}",
            f"Merges with no live record at the end, or live again: {report.no_end}"]
    if report.no_room:
        out.append("App records that stay, with no room for the change or changed during the run: "
                   f"{report.no_room}")
    if report.changed:
        out.append(f"Merges that changed during the run, and stay as they are: {report.changed}")
    if report.too_large:
        out.append(f"Merges with more than {MAX_MOVES:,} rows, and stay: {report.too_large}. "
                   "A new run does not help.")
    out += [f"Merges for the next run, because {why}: {n}"
            for why, n in sorted(report.left.items())]
    return out


__all__ = ["ACTOR", "Refused", "Report", "in_order", "lines", "organizations", "run"]
