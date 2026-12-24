"""CRM · the read of the Zoho stage history (CRX rung 1b, task 5884).

Spec: ``project-docs/specs/crm_complete.md`` §4, "1b". Runbook:
``docs/crm_zoho_history.md``. The command is ``scripts/crm_zoho_history.py``.
No route calls this module, and no job does: a run on a live organization is
an owner act.

An organization that moved from Zoho to Native has its deals and not the stages
that each one passed. Zoho still holds them. This job reads them, and writes:

* the entry of each deal to ``crm_status_changes``, in its first stage and with
  the time of it, and then its moves with their Zoho times;
* ``crm_leads.converted_deal_id`` and ``crm_deals.lead_id`` of each lead that
  Zoho converted, only where the column is empty.

It calls Zoho with GET only. It makes no record and removes none, it sends no
CRM event, so no workflow and no mail starts. It does not touch ``zoho_dirty``.

**Where the history ends.** The history of a deal stops at the switch to
Native (``crm_settings.cutover_at``), or with no switch at the day that the deal
came into this CRM. After that, this CRM is the truth, and a move of Zoho is
left out and counted.

**It never guesses.** The deal is skipped, and the report counts it, when a row
of its history has no stage or no zoned time, or when its history ends on
another stage than Zoho shows now. A stage id that nobody can name skips the
moves beside it. A stage NAME that this CRM no longer has is a fact of the
past, so the move keeps the name and has no stage id.

**Where the sign-in comes from** (:func:`open_source`). A Native organization
usually has no Zoho connection, because the switch revokes it. Then the
operator names the Zoho account of the server, the one that the import used.
Each run asks for a batch of the deals first, and stops when that account holds
none of them.

**A Mirror organization** (CRX 7a, task 6145, :func:`run_mirror`). The rules are
the same, with five differences:

* Two flags open it: ``CRM_MIRROR_JOURNEY_ORGS``, and ``CRM_MIRROR_HISTORY_ORGS``,
  which the owner sets for one customer, because a run spends their API credits.
* One run reads at most :data:`MIRROR_DEALS` deals and spends at most one day of
  the read budget of the sync (``engine.daily_budget``). The cursor row
  :data:`MIRROR_STATE` keeps the last deal, so the next run goes on there.
* It writes no link. The sync owns the links of a Mirror.
* The history of a deal ends at the LAST visit to the stage that this CRM shows.
  The sync writes each move after that, so no move comes twice.
* The moves that the sync saw (``origin = 'mirror'``) go in the same transaction
  as the recorded ones come. A deal that changed here during the call, or whose
  history has fewer moves than the sync saw, stays as it is.

**Safe beside live use.** No transaction is open during a call to Zoho. Each
batch is one short write that holds the settings row of the CRM ``FOR SHARE``
and one lock for the job, so two runs at one time write no row twice.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections import Counter
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any, TextIO

import httpx
from acb_common import get_settings
from fastapi import HTTPException
from gateway.connections import store
from gateway.crm_sources.base import (
    BudgetExhausted,
    NeedsReconnect,
    OAuthClientConfig,
    RateLimited,
    SourceCredential,
    SourceCursor,
    SourceError,
    SourceRecord,
    SourceScopeError,
)
from gateway.crm_sources.zoho import ZohoSource, auth
from gateway.crm_sources.zoho.mapping import instant, lead_conversion
from gateway.crm_sync import profiles, runs
from gateway.crm_sync.engine import CREDITS_FLOOR, daily_budget
from gateway.routes.crm import pipeline
from gateway.routes.crm.connection import OWNING_APP, PROVIDER, zoho_oauth_config
from gateway.routes.crm.core import _tenant_session, assert_writable, is_mirror_mode
from gateway.routes.crm.flags import journey_log_allowed, mirror_history_allowed
from gateway.routes.crm.journey_backfill import EARLIEST, LOCK_TIMEOUT, Refused, _name
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

#: Deals of one batch. Zoho gives at most 100 records for one call by ids.
BATCH = 50
BATCH_MAX = 100
PAUSE_S = 0.2
#: The API calls of one run. The smallest paid daily limit of Zoho is 5,000.
MAX_CALLS = 1000
#: Deals in a row that Zoho does not answer for, before the run stops.
FAILURES = 3

#: The deals of one run for a Mirror organization.
MIRROR_DEALS = 200
#: The row of ``crm_sync_cursors`` with the place of that job: ``after``, the last
#: deal, and ``spent``, the calls of each run of a day. Its name does not start
#: with ``zoho:``, so no read of the sync cursors sees it.
MIRROR_STATE = "stage_history:zoho"

#: Keyset start: no record has this id.
START = "00000000-0000-0000-0000-000000000000"

#: The counts of the report, in the order of the report.
FOUND = "Deals read from Zoho"
GONE = "Deals that Zoho no longer has"
FAILED = "Deals that Zoho did not answer for"
UNREADABLE = "Deals with a history that the command cannot read, skipped"
DISAGREES = "Deals whose history ends on another stage than Zoho shows now, skipped"
EMPTY = "Deals with no history"
STILL = "Deals that stayed in one stage"
MOVES = "Moves"
ROWS = "Entry rows and moves"
ALREADY = "Moves that the CRM has already"
LATE = "Moves in Zoho after the CRM took over, left out"
ENTRIES = "Entry rows"
BEHIND = "Deals whose history ends on another stage than this CRM shows"
UNKNOWN = "Moves beside a stage id that has no name, left out"
CONVERTED = "Converted leads in Zoho"
NO_LEAD = "Converted leads that this CRM does not hold"
NO_DEAL = "Converted leads with no deal in this CRM"
OTHER = "Converted leads with another link here, kept"
LINKED = "Converted leads with their link already"
LINK_LEAD = "Links from a lead to its deal"
LINK_DEAL = "Links from a deal to its lead"
#: The counts of a Mirror organization.
SEEN = "Moves that the sync saw until now"
TAKEN = "Moves of the sync that the history takes the place of"
CHANGED = "Deals that changed here during the read, skipped"
FEWER = "Deals whose history has fewer moves than the sync saw, skipped"
LEFT = "Deals that the next run reads"
_MIRROR = (SEEN, TAKEN, CHANGED, FEWER, LEFT)
_HISTORY = (FOUND, GONE, FAILED, UNREADABLE, DISAGREES, EMPTY, STILL, ENTRIES, MOVES,
            ALREADY, LATE, UNKNOWN, BEHIND)
_LINKS = (CONVERTED, NO_LEAD, NO_DEAL, OTHER, LINKED, LINK_LEAD, LINK_DEAL)

_ZID = "COALESCE(CASE WHEN r.ext_source = 'zoho' THEN r.ext_id END, r.zoho_id)"


class Stopped(Exception):
    """Zoho stopped the run. What the run wrote stays."""


@dataclass
class Report:
    """What one run found or wrote. It holds names of stages, and no record."""

    organization: str = ""
    #: The deals from Zoho after the start, and the calls that the run needs.
    deals: int = 0
    need: int = 0
    calls: int = 0
    counts: Counter[str] = field(default_factory=Counter)
    #: Stage names that this CRM does not have, and the moves that name one.
    old_stages: Counter[str] = field(default_factory=Counter)
    unknown_ids: set[str] = field(default_factory=set)
    #: The last deal of the last committed batch. The next run goes on there.
    after: str = ""
    #: Whether each part of the run came to its end.
    history_done: bool = False
    links_done: bool = False


def reason(exc: SourceError) -> str:
    """Why Zoho stopped the run. Never the text of the error."""
    if isinstance(exc, RateLimited):
        return "Zoho is at its rate limit"
    if isinstance(exc, BudgetExhausted):
        return "the run is at its limit of calls"
    if isinstance(exc, NeedsReconnect):
        return "Zoho refused the sign-in"
    if isinstance(exc, SourceScopeError):
        return "the Zoho sign-in may not read this data"
    return f"Zoho did not answer ({type(exc).__name__})"


@asynccontextmanager
async def _batch(org: str, *, write: bool, mirror: bool = False) -> AsyncIterator[Any]:
    """One short transaction in the tenant of *org*, after the checks. A run
    that does not write is READ ONLY in Postgres. *mirror* is the job of a
    Mirror organization, and then the organization must be one."""
    if mirror:
        if not mirror_history_allowed(org):
            raise Refused("The owner did not open the Zoho history of this organization. "
                          "CRM_MIRROR_JOURNEY_ORGS and CRM_MIRROR_HISTORY_ORGS must list "
                          "its id (docs/flag_reload.md).")
    elif not journey_log_allowed(org):
        raise Refused("CRM_JOURNEY_LOG_ORGS does not list this organization, or its CRM "
                      "is off. Turn the flag on first (docs/flag_reload.md).")
    async with _tenant_session(org) as db:
        if not write:
            await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SELECT set_config('lock_timeout', :t, true)"), {"t": LOCK_TIMEOUT})
        if await is_mirror_mode(db, org, lock=write) != mirror:
            raise Refused(
                "The CRM of this organization is not a Zoho mirror. Use the command "
                "without --mirror." if mirror else
                "The CRM of this organization is a Zoho mirror. Zoho owns its "
                "records, so this job does not run on it.")
        if write:
            await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                             {"k": f"crm.zoho_history:{org}"})
        yield db


# ── The sign-in ─────────────────────────────────────────────────────────────


async def open_source(
    org: str, *, server_account: bool = False, max_calls: int = MAX_CALLS,
    transport: httpx.AsyncBaseTransport | None = None, mirror: bool = False,
) -> ZohoSource:
    """The Zoho reader for *org*. It stores no token and prints none.

    The connection of the organization, or with *server_account* the
    ``ZOHO_*`` account of the server. A new access token lives in this object
    and dies with it. With *mirror* it is the connection, and the calls are in
    the read budget of the day too.
    """
    if mirror:
        if server_account:
            raise Refused("A mirror reads its own Zoho account only.")
        async with _batch(org, write=False, mirror=True) as db:
            profile = await profiles.latest(db, org)
            spent = sum(n for _at, n in _spent(await _state(db, org)))
        max_calls = min(max_calls,
                        daily_budget(profile.profile if profile else None) - spent)
        if max_calls < 1:
            raise Refused("The read budget of this day is spent. Run the same command "
                          "again after 24 hours.")
    if server_account:
        s = get_settings()
        if not (s.zoho_client_id and s.zoho_client_secret and s.zoho_refresh_token):
            raise Refused("This server has no Zoho account of its own.")
        config = OAuthClientConfig(s.zoho_client_id, s.zoho_client_secret, "")
        credential: SourceCredential | None = SourceCredential(
            access_token="", refresh_token=s.zoho_refresh_token,
            expires_at=datetime(2000, 1, 1, tzinfo=UTC),
            provider_meta={auth.META_ACCOUNTS_SERVER: s.zoho_accounts_url,
                           auth.META_API_DOMAIN: s.zoho_api_domain})
    else:
        async with _batch(org, write=False, mirror=mirror) as db:
            row = await store.get(db, org, PROVIDER, OWNING_APP)
            credential = (await store.load_credential(db, org, PROVIDER, OWNING_APP)
                          if row is not None and row.status == store.STATUS_CONNECTED else None)
        if credential is None:
            raise Refused("This organization has no Zoho connection." if mirror else
                          "This organization has no Zoho connection. Use --server-account "
                          "when its records came from the Zoho account of the server.")
        try:
            config = zoho_oauth_config()
        except HTTPException:
            raise Refused("This server has no Zoho client (CRM_ZOHO_CLIENT_ID).") from None
    return ZohoSource(config, credential, transport=transport, credit_budget=max_calls)


# ── What this CRM holds ─────────────────────────────────────────────────────


@dataclass(frozen=True)
class Deal:
    """A deal from Zoho: its id here, its Zoho id, the last day of its Zoho
    history, and its stage here. ``moved``: a person moved it here."""

    id: str
    zid: str
    until: datetime
    stage: str
    moved: bool


async def _deals(db: Any, org: str, after: str) -> list[Deal]:
    """The deals from Zoho after *after*, by id."""
    return [Deal(str(r.id), r.zid, r.until, r.stage, r.moved) for r in (await db.execute(text(
        f"SELECT r.id, {_ZID} AS zid, s.name AS stage, "
        "COALESCE((SELECT t.cutover_at FROM crm_settings t "
        " WHERE t.organization_id = CAST(:org AS uuid)), r.created_at) AS until, "
        "EXISTS (SELECT 1 FROM crm_status_changes c WHERE c.entity_type = 'deal' "
        " AND c.entity_id = r.id AND c.event = 'move' AND c.changed_by <> :actor) AS moved "
        "FROM crm_deals r JOIN crm_deal_statuses s ON s.id = r.status_id "
        f"WHERE r.organization_id = CAST(:org AS uuid) AND {_ZID} IS NOT NULL "
        "AND r.id > CAST(:after AS uuid) ORDER BY r.id"
    ), {"org": org, "after": after, "actor": pipeline.ZOHO_HISTORY_ACTOR})).fetchall()]


async def _probe(org: str, source: ZohoSource) -> None:
    """Refuse a Zoho account that holds none of the first deals."""
    async with _batch(org, write=False) as db:
        first = (await _deals(db, org, START))[:BATCH_MAX]
    try:
        if first and not await source.list_by_ids("deal", [d.zid for d in first]):
            raise Refused("This Zoho account holds none of the first deals of the "
                          "organization. It is the wrong account, or it is empty.")
    except SourceError as exc:
        raise Stopped(reason(exc)) from exc


async def plan(org: str, *, after: str = START, batch: int = BATCH) -> Report:
    """Count the deals and the calls to Zoho that a run needs. No call."""
    told = Report()
    async with _batch(org, write=False) as db:
        told.organization = await _name(db, org)
        told.deals = len(await _deals(db, org, after))
        leads = int((await db.execute(text(
            "SELECT count(*) FROM crm_leads r WHERE r.organization_id = CAST(:org AS uuid) "
            f"AND {_ZID} IS NOT NULL"), {"org": org})).scalar() or 0)
    # The probe, a call for each deal, one for each batch of deals, and the
    # pages of the leads. Zoho holds at least the leads that came here.
    told.need = 1 + told.deals + -(-told.deals // batch) + leads // 200 + 1
    return told


class _Stages:
    """The stages of the CRM, by name and by the id of Zoho."""

    def __init__(self, rows: list[Any], source: ZohoSource) -> None:
        self._names = {str(r.name).strip().casefold(): str(r.name) for r in rows}
        self._ids = {str(r.ext_id): str(r.name) for r in rows if r.ext_id}
        self._source = source
        self._asked = False

    def known(self, name: str) -> bool:
        return name.strip().casefold() in self._names

    async def name(self, value: Any) -> str | None:
        """The stage of a Zoho value: its name here, or the name in Zoho when
        this CRM has no such stage. None for an id that nobody can name."""
        ext_id = str(value.get("id") or "") if isinstance(value, dict) else ""
        word = value.get("name") if isinstance(value, dict) else value
        word = str(word or "").strip()
        if word.isdigit():
            ext_id, word = word, ""
        if word:
            return self._names.get(word.casefold(), word)
        if ext_id not in self._ids and not self._asked:
            self._asked = True
            await self._ask()
        return self._ids.get(ext_id)

    async def _ask(self) -> None:
        """The stage ids in the pipeline settings of Zoho, once a run. An
        account that may not read them leaves the ids without a name."""
        try:
            found = await self._source.list_pipelines("deal")
        except (RateLimited, BudgetExhausted, NeedsReconnect):
            raise
        except SourceError:
            return
        for pipe in found:
            for stage in pipe.get("maps") or pipe.get("stages") or []:
                word = str(stage.get("display_value") or "").strip()
                if stage.get("id") and word:
                    self._ids.setdefault(
                        str(stage["id"]), self._names.get(word.casefold(), word))


def _stays(rows: list[dict[str, Any]], now: datetime) -> list[tuple[datetime, Any]] | None:
    """When the deal came into each stage, oldest first. None when a row has
    no stage, or no time that a reader can trust. Zoho sends newest first."""
    out: list[tuple[datetime, Any]] = []
    for row in reversed(rows):
        at = instant(row.get("Modified_Time") or row.get("Last_Modified_Time"), zoned=True)
        if at is None or not EARLIEST <= at <= now or not row.get("Stage"):
            return None
        out.append((at.astimezone(UTC), row["Stage"]))
    return sorted(out, key=lambda stay: stay[0])


def _mirror_part(
    path: list[tuple[datetime, str | None, Any]], deal: Deal, seen: int, done: Report,
) -> list[tuple[datetime, str | None, Any]]:
    """The history of a deal of a Mirror, up to the LAST visit to the stage that
    this CRM shows. The sync writes each move after it. Empty for a deal to
    skip: it never reached that stage, a stage has no name, or the sync saw
    more moves than the history holds."""
    here = [i for i, step in enumerate(path) if step[1] == deal.stage]
    if not here:
        done.counts[BEHIND] += 1
        return []
    kept = path[:here[-1] + 1]
    lost = [raw for _at, name, raw in kept if name is None]
    if lost:
        done.counts[UNKNOWN] += len(lost)
        done.unknown_ids.update(
            str(raw.get("id") if isinstance(raw, dict) else raw) for raw in lost)
        return []
    if len(kept) - 1 < seen:
        done.counts[FEWER] += 1
        return []
    return kept


async def _read_deal(
    source: ZohoSource, stages: _Stages, deal: Deal, now_in: Any, done: Report,
    seen: int | None = None,
) -> tuple[list[pipeline.ZohoEntry], list[pipeline.ZohoMove]]:
    """The entry and the moves of one deal. *now_in* is the stage that Zoho
    shows today. *seen* is how many moves the sync of a Mirror saw, and None for
    a Native organization."""
    rows = await source.list_stage_history(deal.zid)
    if not rows:
        done.counts[EMPTY] += 1
        return [], []
    stays = _stays(rows, datetime.now(UTC))
    if stays is None:
        done.counts[UNREADABLE] += 1
        return [], []
    # Zoho adds a row for a new amount too, so one stage can come twice.
    path: list[tuple[datetime, str | None, Any]] = []
    for at, value in stays:
        name = await stages.name(value)
        if path and path[-1][1] == name and (name is not None or path[-1][2] == value):
            continue
        path.append((at, name, value))
    last = path[-1][1]
    today = await stages.name(now_in) if now_in else None
    if last is not None and today is not None and last != today:
        done.counts[DISAGREES] += 1
        return [], []
    if seen is not None:
        kept = _mirror_part(path, deal, seen, done)
        if not kept:
            return [], []
    else:
        kept = [step for step in path if step[0] <= deal.until]
    done.counts[LATE] += len(path) - max(len(kept), 1)
    if not kept:
        return [], []
    path, ends = kept, kept[-1][1]
    if not deal.moved and ends is not None and ends != deal.stage:
        done.counts[BEHIND] += 1
    if len(path) == 1:
        done.counts[STILL] += 1
    moves: list[pipeline.ZohoMove] = []
    for (since, old, old_raw), (at, new, new_raw) in pairwise(path):
        if old is None or new is None:
            done.counts[UNKNOWN] += 1
            for name, raw in ((old, old_raw), (new, new_raw)):
                if name is None:
                    done.unknown_ids.add(str(raw.get("id") if isinstance(raw, dict) else raw))
            continue
        moves.append((deal.id, old, new, at, int((at - since).total_seconds())))
    at, first, _raw = path[0]
    return ([(deal.id, first, at)] if first is not None else []), moves


async def _history(
    org: str, source: ZohoSource, told: Report, *, apply: bool, after: str, batch: int,
    pause_s: float, progress: Callable[[str], None], mirror: bool = False,
    state: Callable[[], Mapping[str, Any]] = dict,
) -> None:
    async with _batch(org, write=False, mirror=mirror) as db:
        deals = await _deals(db, org, after)
        if mirror:
            told.counts[LEFT] = len(deals)
            deals = deals[:MIRROR_DEALS]
        saw = (await pipeline.mirror_moves_of(db, org, [d.id for d in deals])
               if mirror else {})
        stages = _Stages(list((await db.execute(text(
            "SELECT name, ext_id FROM crm_deal_statuses "
            "WHERE organization_id = CAST(:org AS uuid)"), {"org": org})).fetchall()), source)
    failures = 0
    for start in range(0, len(deals), batch):
        done, entries, moves, last = Report(), [], [], ""
        stop: SourceError | None = None
        try:
            page = deals[start:start + batch]
            live = {r.ext_id: r.fields.get("Stage")
                    for r in await source.list_by_ids("deal", [d.zid for d in page])}
            for deal in page:
                if deal.zid not in live:
                    done.counts[GONE] += 1
                    last = deal.id
                    continue
                try:
                    entry, steps = await _read_deal(
                        source, stages, deal, live[deal.zid], done,
                        len(saw.get(deal.id, [])) if mirror else None)
                    entries += entry
                    moves += steps
                except SourceError as exc:
                    failures += 1
                    # A named error is about the account, so the next deal has it too.
                    if type(exc) is not SourceError or failures >= FAILURES:
                        raise
                    done.counts[FAILED] += 1
                    continue
                failures, last = 0, deal.id
                done.counts[FOUND] += 1
                await _floor(source)
        except SourceError as exc:
            stop = exc
        async with _batch(org, write=apply, mirror=mirror) as db:
            if mirror:
                entries, moves = await _replace(
                    db, org, page, saw, entries, moves, done, apply=apply)
            found = await pipeline.zoho_moves_state(db, org, moves, mirror=mirror)
            new = [m for m, s in zip(moves, found, strict=True) if s == "new"]
            done.counts[ALREADY] += found.count("already")
            done.counts[LATE] += found.count("late")
            done.counts[ENTRIES] += await pipeline.write_zoho_entries(
                db, org, entries, apply=apply)
            done.counts[MOVES] += (
                await pipeline.write_zoho_moves(db, org, new) if apply else len(new))
            if mirror and apply:
                await runs.merge_cursor_keys(
                    db, org, MIRROR_STATE,
                    {**state(), **({"after": last} if last else {})})
        # Here, the batch is committed.
        for _deal, old, new_stage, _at, _dwell in new:
            told.old_stages.update({n for n in (old, new_stage) if not stages.known(n)})
        told.counts.update(done.counts)
        told.unknown_ids |= done.unknown_ids
        told.after = last or told.after
        if mirror and last:
            told.counts[LEFT] -= [d.id for d in page].index(last) + 1
        if stop is not None:
            raise Stopped(reason(stop)) from stop
        progress(f"{min(start + batch, len(deals))} of {len(deals)} deals, "
                 f"{source.credits_used} calls. Last deal: {told.after or 'none'}")
        await asyncio.sleep(pause_s)
    told.history_done = True


async def _replace(
    db: Any, org: str, page: list[Deal], saw: dict[str, list[str]],
    entries: list[pipeline.ZohoEntry], moves: list[pipeline.ZohoMove], done: Report,
    *, apply: bool,
) -> tuple[list[pipeline.ZohoEntry], list[pipeline.ZohoMove]]:
    """Make the place for the history of a Mirror: lock its deals, leave out the
    ones that changed since the read, and delete the moves that the sync saw."""
    asked = {row[0] for row in (*entries, *moves)}
    if not apply:
        done.counts[TAKEN] += sum(len(saw.get(i, [])) for i in {m[0] for m in moves})
        return entries, moves
    same = await pipeline.lock_mirror_deals(
        db, org, {d.id: (d.stage, saw.get(d.id, [])) for d in page if d.id in asked})
    done.counts[CHANGED] += len(asked - same)
    entries = [e for e in entries if e[0] in same]
    moves = [m for m in moves if m[0] in same]
    done.counts[TAKEN] += await pipeline.drop_mirror_moves(
        db, org, sorted({m[0] for m in moves}))
    return entries, moves


async def _floor(source: ZohoSource) -> None:
    """Stop while the daily limit of the Zoho account still has a reserve for
    the people who use it."""
    left = await source.credits_remaining()
    if left is not None and left <= CREDITS_FLOOR:
        raise RateLimited("The Zoho account has few calls left", tries=0)


#: The Zoho id of a record, to its id here and the link that it holds.
_Held = dict[str, list[str | None]]


def _pair(
    records: Iterable[SourceRecord], leads: _Held, deals: _Held,
) -> tuple[Counter[str], dict[str, str], dict[str, str]]:
    """The links that one page of leads gives: the counts, then lead to deal
    and deal to lead. It marks each one in *leads* and *deals*, so a second
    lead of one deal does not take the deal again."""
    done: Counter[str] = Counter()
    lead_side: dict[str, str] = {}
    deal_side: dict[str, str] = {}
    for found in records:
        became = lead_conversion(found.fields)
        if became is None:
            continue
        done[CONVERTED] += 1
        lead, deal = leads.get(found.ext_id), deals.get(became.get("deal", ""))
        if lead is None:
            done[NO_LEAD] += 1
        elif deal is None:
            done[NO_DEAL] += 1
        elif lead[1] not in (None, deal[0]):
            done[OTHER] += 1
        elif lead[1] and deal[1]:
            done[LINKED if deal[1] == lead[0] else OTHER] += 1
        else:
            if lead[1] is None:
                lead[1] = lead_side[str(lead[0])] = str(deal[0])
                # The deal keeps the other lead that it names.
                done[OTHER] += deal[1] not in (None, lead[0])
            if deal[1] is None:
                deal[1] = deal_side[str(deal[0])] = str(lead[0])
    return done, lead_side, deal_side


async def _links(
    org: str, source: ZohoSource, told: Report, *, apply: bool, record: TextIO | None,
    pause_s: float,
) -> None:
    async with _batch(org, write=False) as db:
        async def load(table: str, column: str) -> _Held:
            return {r.zid: [str(r.id), str(r.link) if r.link else None]
                    for r in (await db.execute(text(
                        f"SELECT r.id, {_ZID} AS zid, r.{column} AS link FROM {table} r "
                        f"WHERE r.organization_id = CAST(:org AS uuid) AND {_ZID} IS NOT NULL"
                    ), {"org": org})).fetchall()}
        leads = await load("crm_leads", "converted_deal_id")
        deals = await load("crm_deals", "lead_id")
    cursor: SourceCursor | None = None
    while True:
        try:
            page = await source.list_changed("lead", cursor)
        except SourceError as exc:
            raise Stopped(reason(exc)) from exc
        done, lead_side, deal_side = _pair(page.records, leads, deals)
        if lead_side or deal_side:
            done[LINK_LEAD], done[LINK_DEAL] = len(lead_side), len(deal_side)
            if apply:
                async with _batch(org, write=True) as db:
                    done[LINK_LEAD] = await _write_links(
                        db, org, "crm_leads", "converted_deal_id", lead_side, record)
                    done[LINK_DEAL] = await _write_links(
                        db, org, "crm_deals", "lead_id", deal_side, record)
        told.counts.update(done)
        cursor = page.next_cursor
        if cursor is None:
            told.links_done = True
            return
        try:
            await _floor(source)
        except SourceError as exc:
            raise Stopped(reason(exc)) from exc
        await asyncio.sleep(pause_s)


async def _write_links(
    db: Any, org: str, table: str, column: str, pairs: dict[str, str], record: TextIO | None,
) -> int:
    """Fill the empty *column* of each row of *pairs*, and note each one in
    *record* before the commit. A link that a person made stays."""
    if not pairs:
        return 0
    await assert_writable(db, org, table)
    other = "crm_deals" if table == "crm_leads" else "crm_leads"
    rows = (await db.execute(text(
        f"UPDATE {table} r SET {column} = o.id "
        "FROM unnest(CAST(:ids AS uuid[]), CAST(:others AS uuid[])) AS p(id, other) "
        f"JOIN {other} o ON o.id = p.other AND o.organization_id = CAST(:org AS uuid) "
        f"WHERE r.id = p.id AND r.organization_id = CAST(:org AS uuid) AND r.{column} IS NULL "
        "RETURNING r.id"
    ), {"org": org, "ids": list(pairs), "others": list(pairs.values())})).fetchall()
    if record is not None and rows:
        for row in rows:
            record.write(json.dumps({"org": org, "table": table, "id": str(row.id),
                                     "to": pairs[str(row.id)]}) + "\n")
        record.flush()
        os.fsync(record.fileno())
    return len(rows)


# ── The run and its undo ────────────────────────────────────────────────────


async def run(
    org: str, source: ZohoSource, *, apply: bool = False, after: str = START,
    batch: int = BATCH, pause_s: float = PAUSE_S, history: bool = True, links: bool = True,
    record: TextIO | None = None, report: Report | None = None,
    progress: Callable[[str], None] | None = None,
) -> Report:
    """Read Zoho for *org*, and with *apply* write what it tells.

    Give it a *report* to keep the counts when Zoho stops the run
    (:class:`Stopped`). *record* takes each link, and the undo reads it.
    """
    if apply and links and record is None:
        raise ValueError("an apply of the links needs a record for the undo")
    told = report if report is not None else Report()
    counted = await plan(org, after=after, batch=batch)
    told.organization, told.deals, told.need = counted.organization, counted.deals, counted.need
    try:
        await _probe(org, source)
        if history:
            await _history(org, source, told, apply=apply, after=after, batch=batch,
                           pause_s=pause_s, progress=progress or (lambda _line: None))
        if links:
            await _links(org, source, told, apply=apply, record=record, pause_s=pause_s)
    finally:
        told.calls = source.credits_used
    return told


async def _state(db: Any, org: str) -> dict[str, Any]:
    """The place of the job of a Mirror (:data:`MIRROR_STATE`)."""
    row = (await runs.read_cursors(db, org, MIRROR_STATE)).get(MIRROR_STATE)
    return dict(row.state or {}) if row is not None else {}


def _spent(state: Mapping[str, Any]) -> list[tuple[str, int]]:
    """The calls of each run of the last 24 hours, with the start of it."""
    since = (datetime.now(UTC) - timedelta(hours=24)).isoformat()
    return [(str(at), int(n)) for at, n in state.get("spent") or [] if str(at) >= since]


async def plan_mirror(org: str, *, restart: bool = False, batch: int = BATCH) -> Report:
    """Count the deals that are left for a Mirror, the calls of the next run, and
    the moves that the sync saw. No call."""
    told = Report()
    async with _batch(org, write=False, mirror=True) as db:
        told.organization = await _name(db, org)
        told.after = START if restart else str((await _state(db, org)).get("after") or START)
        told.deals = len(await _deals(db, org, told.after))
        told.counts[SEEN] = int((await db.execute(text(
            "SELECT count(*) FROM crm_status_changes "
            "WHERE organization_id = CAST(:org AS uuid) AND origin = :origin"
        ), {"org": org, "origin": pipeline.ORIGIN_MIRROR})).scalar() or 0)
    now = min(told.deals, MIRROR_DEALS)
    told.counts[LEFT] = told.deals - now
    # A call for each deal, and one for each batch.
    told.need = now + -(-now // batch)
    return told


async def run_mirror(
    org: str, source: ZohoSource, *, apply: bool = False, restart: bool = False,
    batch: int = BATCH, pause_s: float = PAUSE_S, report: Report | None = None,
    progress: Callable[[str], None] | None = None,
) -> Report:
    """Read the history of the next :data:`MIRROR_DEALS` deals of a Mirror, and
    with *apply* write it. It starts after the last deal of the run before, or
    with *restart* at the first deal. A run with no *apply* keeps its place."""
    told = report if report is not None else Report()
    counted = await plan_mirror(org, restart=restart, batch=batch)
    told.organization, told.deals, told.need = counted.organization, counted.deals, counted.need
    told.counts.update(counted.counts)
    async with _batch(org, write=False, mirror=True) as db:
        before = _spent(await _state(db, org))
    started = datetime.now(UTC).isoformat()

    def state() -> dict[str, Any]:
        return {"spent": [*before, (started, source.credits_used)]}

    try:
        await _history(org, source, told, apply=apply, after=counted.after, batch=batch,
                       pause_s=pause_s, progress=progress or (lambda _line: None),
                       mirror=True, state=state)
    finally:
        told.calls = source.credits_used
        # A fault of the database is already on its way up. A dry run spends too.
        with contextlib.suppress(SQLAlchemyError, OSError):
            async with _tenant_session(org) as db:
                await runs.merge_cursor_keys(db, org, MIRROR_STATE, state())
    told.history_done = told.counts[LEFT] == 0
    return told


async def undo(
    org: str, *, apply: bool = False, record: list[str] | None = None, mirror: bool = False,
) -> Report:
    """Count what a run wrote, or with *apply* take it back: each entry and
    each move from Zoho, and each link of *record* that still holds what the run wrote."""
    told = Report()
    pairs: dict[str, dict[str, str]] = {"crm_leads": {}, "crm_deals": {}}
    for line in record or []:
        try:
            row = json.loads(line)
            if row["org"] == org:
                pairs[row["table"]][row["id"]] = row["to"]
        except (ValueError, KeyError, TypeError):
            raise Refused("The record file is not one of this command.") from None
    async with _tenant_session(org) as db:
        if not apply:
            await db.execute(text("SET TRANSACTION READ ONLY"))
        await db.execute(text("SELECT set_config('lock_timeout', :t, true)"), {"t": LOCK_TIMEOUT})
        told.organization = await _name(db, org)
        if await is_mirror_mode(db, org, lock=apply) != mirror:
            raise Refused("The CRM of this organization is not a Zoho mirror." if mirror
                          else "The CRM of this organization is a Zoho mirror.")
        if apply:
            if mirror:
                await runs.merge_cursor_keys(db, org, MIRROR_STATE, {"after": START})
            told.counts[ROWS] = await pipeline.delete_zoho_history(db, org)
        else:
            told.counts[ROWS] = int((await db.execute(text(
                "SELECT count(*) FROM crm_status_changes "
                "WHERE organization_id = CAST(:org AS uuid) AND changed_by = :actor"
            ), {"org": org, "actor": pipeline.ZOHO_HISTORY_ACTOR})).scalar() or 0)
        if mirror:  # It wrote no link.
            return told
        for table, column, key in (("crm_leads", "converted_deal_id", LINK_LEAD),
                                   ("crm_deals", "lead_id", LINK_DEAL)):
            told.counts[key] = await _clear_links(
                db, org, table, column, pairs[table], apply=apply)
    return told


async def _clear_links(
    db: Any, org: str, table: str, column: str, pairs: dict[str, str], *, apply: bool,
) -> int:
    if apply:
        await assert_writable(db, org, table)
    rows = list((await db.execute(text(
        f"SELECT r.id FROM {table} r JOIN unnest(CAST(:ids AS uuid[]), "
        "CAST(:others AS uuid[])) AS p(id, other) ON p.id = r.id "
        f"WHERE r.organization_id = CAST(:org AS uuid) AND r.{column} = p.other"
    ), {"org": org, "ids": list(pairs), "others": list(pairs.values())})).fetchall())
    if apply and rows:
        await db.execute(text(
            f"UPDATE {table} SET {column} = NULL WHERE id = ANY(CAST(:ids AS uuid[])) "
            "AND organization_id = CAST(:org AS uuid)"),
            {"org": org, "ids": [str(r.id) for r in rows]})
    return len(rows)


def lines(
    report: Report, *, apply: bool, history: bool = True, links: bool = True,
    mirror: bool = False,
) -> list[str]:
    """The report of a run, for a terminal. Counts and stage names only."""
    verb = " written" if apply else " to write"
    keys = (_HISTORY if history else ()) + (_LINKS if links else ())
    keys += _MIRROR if mirror else ()
    out = [f"Organization: {report.organization}",
           f"Deals from Zoho in this CRM: {report.deals}. Calls to Zoho: {report.calls}"]
    out += [f"{key}{verb if key in (ENTRIES, MOVES, LINK_LEAD, LINK_DEAL) else ''}: {report.counts[key]}"
            for key in keys]
    out += [f"  Stage that this CRM does not have: {name} ({n} moves)"
            for name, n in sorted(report.old_stages.items())]
    if report.unknown_ids:
        out.append("  Stage ids with no name: " + ", ".join(sorted(report.unknown_ids)))
    return out
