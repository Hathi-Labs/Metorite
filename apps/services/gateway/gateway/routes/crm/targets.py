"""CRM · the targets (CRX rung 9c, task 6151, part of task 2593).

Spec: ``project-docs/specs/crm_complete.md`` §15 9c. Why: "Are we on plan?" has
no answer.

    GET  /crm/targets                    the target lines of one month or quarter,
                                         each with its won side
                                         (``?period=month|quarter&start=YYYY-MM-DD``)
    PUT  /crm/targets                    set, change or clear one target (a CRM admin)
    POST /crm/targets/{change_id}/undo   the Undo of the screen: the one Undo of
                                         the Change history, for a target row

**The gates.** The CRM router runs the kill switch (404), ``feature:crm`` (403)
and the access rule (403). Then :func:`flags.require_crm_targets` gives 404 to
an org off ``CRM_TARGETS_ORGS``, before the admin check and before a body is
read. The write needs ``admin:access:manage``, the right of CRM settings, and a
member gets 403 ``not_crm_admin`` with plain words. A Mirror CRM gets 409: the
Zoho sync writes no ``closed_at``, so each target there would read a false 0%.

**Who reads a line** (the owner question of 9c, its safe default). A CRM admin
reads each line. Each other member reads the company line and their own.
:data:`VISIBLE_SQL` is the one place of that rule, and each read of the table
binds it in its statement. The CRM Home (``home.py``) and the Owners column
read through :func:`read_lines` too. A hidden line is not sent at all, because
its percent would give its amount away.

**The won side has ONE definition.** Each line reads
``reports.closed_in``, the read of Win/loss, with the dates of its period. A
target of one pipeline reads the scope of ``reports._deal_scope``, the rule of
the reports of each pipeline (``core.pipeline_takes_unset``). A target of one
owner reads the predicate of "By owner" (``reports._owner_scope``). So a target
and Win/loss give one won amount for the same dates. The sum is
``reports._amount`` in the currency of the target. A deal in another currency
shows apart (``apart``) and adds nothing to the percent.

**Dates.** A period is a calendar month or a calendar quarter. The code holds
no fiscal year. Its days are days in the CRM zone (``field_sql.crm_zone``), as
each other CRM report reads them. The window is ``[first instant, last
instant]`` of the period, and it ends at now, as Win/loss ends at now. So a
deal that Zoho dated in the future is no win yet.

**No target is not 0%.** A period with no target sends no line, and the screen
says "No target". A target with no won deal reads 0%.

**The history.** Each write is one Change history row (area ``target``), with
Undo. An Undo after a newer change is 409 ``changed_since`` with words, and so
is the Undo of a delete when a newer target holds the same key. The screen never
writes an Undo blind: its Undo is ``POST /crm/targets/{change_id}/undo``, which
runs that same Undo, so a clear and its Undo keep one id. Its write and its redo
send ``expect``, the amount that it read, and a newer change makes them 409.
Off the flag, the Change history reads the area as unknown (``change_log.gated``).

**Tenancy (R5).** The org is the bound session. No body key and no query names
it. Each statement names the org too, and FORCE RLS holds the table.

Fence: ``tests/unit/test_crm_targets_r8.py`` (R8).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any, Literal
from zoneinfo import ZoneInfo

from acb_auth import UserContext, get_current_user
from acb_common.brand import branded
from fastapi import Depends, HTTPException, Request
from gateway.routes.crm import change_log, flags
from gateway.routes.crm import reports as _reports
from gateway.routes.crm.access import ADMIN_PERMISSION
from gateway.routes.crm.change_log import Change, Logged, log_change
from gateway.routes.crm.core import (
    _tenant_session,
    actor,
    checked_uuid,
    current_tenant,
    now,
    refuse_in_mirror_mode,
    router,
)
from gateway.routes.crm.currency import DEFAULT_CURRENCY, normalise_currency, ordered_currencies
from gateway.routes.crm.field_sql import crm_zone
from gateway.routes.crm.own_modules import _read_body, _refused
from gateway.routes.crm.records import ACTIVE_MEMBER_RULE
from gateway.routes.crm.reports import _deal_scope, _deal_stages, closed_in
from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

#: The area of the Change history.
AREA = "target"
#: The two kinds of a period.
PERIODS: tuple[str, ...] = ("month", "quarter")
#: The most targets of one period. A write past it is 409.
LINES_MAX = 200
#: The largest amount. ``NUMERIC(16, 2)`` of migration 774 holds less than 10**14.
AMOUNT_MAX = Decimal("10000000000000")
#: The words of a member who is no CRM admin.
ADMIN_TEXT = "Only a CRM admin can set a target. Ask a CRM admin."
#: The words of a Mirror CRM, with the product name of this process.
def _mirror_text() -> str:
    return branded(
        "Targets need a CRM that Metorite keeps. A copy of Zoho has no close dates, "
        "so each target would read 0%."
    )

_GUARDS = [Depends(flags.require_crm_targets)]

# ── The rule of who reads a line ────────────────────────────────────────────

#: THE rule of who reads a target line: a CRM admin reads each line, and each
#: other member reads the company line and their own. Each read of the table
#: binds it in its statement, so no caller value gets round it.
VISIBLE_SQL = "(CAST(:admin AS boolean) OR t.owner_email IS NULL OR t.owner_email = :me)"

#: The CRM Home shows the member's own lines only: the company and their own,
#: for each pipeline. It narrows :data:`VISIBLE_SQL` and never widens it.
_HOME_SQL = " AND t.pipeline_id IS NULL AND (t.owner_email IS NULL OR t.owner_email = :me)"

_LINES_SQL = (
    "SELECT t.id, t.owner_email, t.pipeline_id, p.name AS pipeline_name, t.currency, "
    "t.amount FROM crm_targets t LEFT JOIN crm_pipelines p ON p.id = t.pipeline_id "
    "AND p.organization_id = t.organization_id "
    "WHERE t.organization_id = CAST(:org AS uuid) AND t.period_kind = :kind "
    f"AND t.period_start = :start AND {VISIBLE_SQL}{{extra}} "
    "ORDER BY t.owner_email NULLS FIRST, p.name NULLS FIRST, "
    "t.currency <> 'INR', t.currency"
)

# ── The store ───────────────────────────────────────────────────────────────

_COLUMNS = "id, period_kind, period_start, owner_email, pipeline_id, amount, currency"
#: One target by its key. The index ``crm_targets_one`` keys on the same
#: expressions, so a NULL owner and a NULL pipeline are one value each.
_FIND_SQL = (
    f"SELECT {_COLUMNS} FROM crm_targets WHERE organization_id = CAST(:org AS uuid) "
    "AND period_kind = :kind AND period_start = :start "
    "AND COALESCE(owner_email, '') = COALESCE(CAST(:owner AS text), '') "
    "AND COALESCE(pipeline_id, '00000000-0000-0000-0000-000000000000'::uuid) = "
    "COALESCE(CAST(:pipeline AS uuid), '00000000-0000-0000-0000-000000000000'::uuid) "
    "AND currency = :currency FOR UPDATE"
)
_BY_ID_SQL = (
    f"SELECT {_COLUMNS} FROM crm_targets WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid) FOR UPDATE"
)
_COUNT_SQL = (
    "SELECT count(*) FROM crm_targets WHERE organization_id = CAST(:org AS uuid) "
    "AND period_kind = :kind AND period_start = :start"
)
_INSERT_SQL = (
    "INSERT INTO crm_targets (id, organization_id, period_kind, period_start, owner_email, "
    "pipeline_id, amount, currency, created_by, updated_by) VALUES (CAST(:id AS uuid), "
    "CAST(:org AS uuid), :kind, :start, CAST(:owner AS text), CAST(:pipeline AS uuid), "
    ":amount, :currency, :who, :who)"
)
_UPDATE_SQL = (
    "UPDATE crm_targets SET amount = :amount, updated_by = :who, updated_at = now() "
    "WHERE organization_id = CAST(:org AS uuid) AND id = CAST(:id AS uuid)"
)
_DELETE_SQL = (
    "DELETE FROM crm_targets WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid)"
)
#: The deal pipeline of a target, read FOR KEY SHARE: the Undo of a pipeline
#: create holds it FOR UPDATE and refuses while a target names it
#: (``pipelines.delete_pipeline_in``), so the two never pass each other.
_PIPELINE_SQL = (
    "SELECT name FROM crm_pipelines WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid) AND kind = 'deal' FOR KEY SHARE"
)
_MEMBER_SQL = (
    "SELECT lower(email) AS email FROM app_user "
    f"WHERE lower(email) = :email AND {ACTIVE_MEMBER_RULE}"
)
#: One write of the targets of an org at a time.
_LOCK_SQL = "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"


def _org() -> str | None:
    """The bound tenant. None reads no row, and no INSERT passes the NOT NULL."""
    org = current_tenant()
    return str(org) if org else None


async def _lock(db: Any) -> None:
    await db.execute(text(_LOCK_SQL), {"key": f"crm_targets:{_org()}"})


# ── The wire ────────────────────────────────────────────────────────────────


class WonApart(BaseModel):
    """Won deals of the line in another currency. They add nothing to the percent."""

    currency: str
    amount: float
    deals: int


class TargetLine(BaseModel):
    id: str
    #: None: the company.
    owner_email: str | None
    #: The name in the directory, or None.
    owner_name: str | None = None
    #: None: each deal pipeline.
    pipeline_id: str | None
    pipeline_name: str | None = None
    currency: str
    amount: float
    #: The won amount in :attr:`currency`, the sum of Win/loss for these dates.
    won_amount: float
    #: The won deals in :attr:`currency`.
    won_deals: int
    #: ``won_amount / amount``, in whole percent, rounded down. 0 with no win.
    percent: int
    apart: list[WonApart] = []


class TargetsOut(BaseModel):
    #: ``month`` or ``quarter``.
    period: str
    #: The first day and the last day of the period, in the CRM zone.
    start: date
    end: date
    zone: str
    #: Today in the CRM zone.
    today: date
    #: True for a CRM admin, who may set a target.
    can_edit: bool
    #: The lines that the caller reads. Empty: no target in this period.
    lines: list[TargetLine]
    #: The answer of ``PUT /crm/targets`` only: the Change history row that the
    #: write logged, and its action (``create``, ``change`` or ``delete``). Both
    #: None when the write changed nothing. The Undo of the screen sends the id
    #: to ``POST /crm/targets/{change_id}/undo``.
    change_id: str | None = None
    action: str | None = None


class TargetIn(BaseModel):
    """The body of ``PUT /crm/targets``. ``amount`` None or 0 clears the target."""

    model_config = ConfigDict(extra="forbid")

    period: Literal["month", "quarter"]
    #: Any day of the period. The route takes the first day.
    start: date
    #: None: the company.
    owner_email: str | None = None
    #: None: each deal pipeline.
    pipeline_id: str | None = None
    currency: str = DEFAULT_CURRENCY
    amount: Decimal | None = None
    #: The amount that the screen read for this key, or null for no target. When
    #: the body names it and the stored amount differs, the write is 409
    #: ``changed_since`` and changes nothing. With no key, the write is blind.
    expect: Decimal | None = None


# ── The dates ───────────────────────────────────────────────────────────────


def period_bounds(kind: str, day: date) -> tuple[date, date]:
    """The first day of the period of *kind* that holds *day*, and the first day
    of the next period. A quarter is a calendar quarter."""
    months = 1 if kind == "month" else 3
    start = date(day.year, (day.month - 1) // months * months + 1, 1)
    over = start.month - 1 + months
    return start, date(start.year + over // 12, over % 12 + 1, 1)


@dataclass(frozen=True)
class Window:
    kind: str
    start: date
    #: The first day of the next period.
    next_start: date
    zone: str
    today: date
    #: The first instant of the period, and its last instant or now, the earlier.
    since: datetime
    until: datetime


async def window_of(db: Any, kind: str, day: date | None) -> Window:
    """The period of *kind* that holds *day* (today when None), on the clock of
    the CRM zone. Both bounds are in, as Win/loss reads them."""
    zone = await crm_zone(db, _org())
    tz = ZoneInfo(zone)
    clock = now()
    today = clock.astimezone(tz).date()
    start, next_start = period_bounds(kind, day or today)
    since = datetime(start.year, start.month, start.day, tzinfo=tz)
    end = datetime(next_start.year, next_start.month, next_start.day, tzinfo=tz)
    return Window(kind=kind, start=start, next_start=next_start, zone=zone, today=today,
                  since=since, until=min(end - timedelta(microseconds=1), clock))


# ── The read ────────────────────────────────────────────────────────────────


def _is_admin(user: Any) -> bool:
    return bool(user.has_permission(ADMIN_PERMISSION))


def _me(user: Any) -> str:
    return (getattr(user, "email", None) or "").strip().lower()


def _percent(won: float, amount: Decimal) -> int:
    """Whole percent, rounded down, so 99.6% never reads as 100%."""
    if amount <= 0:
        return 0
    return int((Decimal(str(won)) * 100) // amount)


async def _line(db: Any, row: Any, window: Window, lanes: list[Any],
                names: dict[str, str], scopes: dict[str, Any]) -> TargetLine:
    """One line with its won side. The won deals are the ones of Win/loss for
    the dates of the window, in the scope of the line. *scopes* keeps the scope
    of each pipeline, so the scope of one pipeline is read once."""
    pipeline = str(row.pipeline_id) if row.pipeline_id is not None else None
    if pipeline and pipeline not in scopes:
        scopes[pipeline] = await _deal_scope(db, pipeline)
    scope = scopes[pipeline] if pipeline else None
    _lanes, won, _lost = await closed_in(
        db, since=window.since, until=window.until, scope=scope,
        owner=row.owner_email, lanes=lanes)
    code = normalise_currency(row.currency)
    amount = Decimal(row.amount)
    won_amount = _reports._amount(won, code)
    others = [c for c in ordered_currencies(getattr(d, "currency", None) for d in won)
              if c != code]
    return TargetLine(
        id=str(row.id),
        owner_email=row.owner_email,
        owner_name=names.get(str(row.owner_email or "")),
        pipeline_id=pipeline,
        pipeline_name=row.pipeline_name,
        currency=code,
        amount=float(amount),
        won_amount=won_amount,
        won_deals=sum(1 for d in won if normalise_currency(getattr(d, "currency", None)) == code),
        percent=_percent(won_amount, amount),
        apart=[
            WonApart(currency=c, amount=_reports._amount(won, c),
                     deals=sum(1 for d in won
                               if normalise_currency(getattr(d, "currency", None)) == c))
            for c in others
        ],
    )


async def read_lines(db: Any, user: Any, window: Window, *, home: bool = False) -> list[TargetLine]:
    """The lines of *window* that *user* reads, each with its won side.

    THE one read of the lines: the route, the Owners column and the CRM Home
    call it. :data:`VISIBLE_SQL` decides who reads a line, in the statement.
    ``home`` narrows it to the company and the caller, for each pipeline.

    The cost: one ``closed_in`` statement for each line, and three statements
    once for each pipeline that a line names (``_deal_scope``). A period holds
    :data:`LINES_MAX` lines at most, so a read runs about 200 statements at
    most. Each one reads the deals that closed in one period, through an index
    of ``closed_at``."""
    from gateway.routes.people.core import names_of

    rows = (await db.execute(text(_LINES_SQL.format(extra=_HOME_SQL if home else "")), {
        "org": _org(), "kind": window.kind, "start": window.start,
        "admin": _is_admin(user), "me": _me(user),
    })).fetchall()
    if not rows:
        return []
    lanes = await _deal_stages(db)
    names = await names_of(db, {r.owner_email for r in rows if r.owner_email})
    scopes: dict[str, Any] = {}
    return [await _line(db, r, window, lanes, names, scopes) for r in rows]


async def _answer(db: Any, user: Any, window: Window) -> TargetsOut:
    return TargetsOut(
        period=window.kind, start=window.start,
        end=window.next_start - timedelta(days=1), zone=window.zone, today=window.today,
        can_edit=_is_admin(user), lines=await read_lines(db, user, window),
    )


def _kind(raw: str | None) -> str:
    kind = (raw or "month").strip().lower()
    if kind not in PERIODS:
        raise _refused(422, "period", "A period is a month or a quarter.", "period")
    return kind


#: The years that a period may start in. The end of a period must be a date too.
YEARS = (1900, 9998)


def _in_years(day: date) -> date:
    """*day*, or 422 when its year is outside :data:`YEARS`."""
    if not YEARS[0] <= day.year <= YEARS[1]:
        raise _refused(422, "start", f"Give a day from the year {YEARS[0]} to {YEARS[1]}.",
                       "start")
    return day


def _day(raw: str | None) -> date | None:
    if raw is None or not raw.strip():
        return None
    try:
        day = date.fromisoformat(raw.strip())
    except ValueError:
        raise _refused(422, "start", "Give the day as YYYY-MM-DD, such as 2026-12-01.",
                       "start") from None
    return _in_years(day)


@router.get("/targets", response_model=TargetsOut, dependencies=_GUARDS)
async def list_targets(
    period: str | None = None,
    start: str | None = None,
    user: UserContext = Depends(get_current_user),
) -> TargetsOut:
    """The target lines of one month or quarter that the caller reads, each with
    its won side. With no ``start``, the period of today in the CRM zone."""
    kind, day = _kind(period), _day(start)
    async with _tenant_session() as db:
        await refuse_in_mirror_mode(db, "mirror_mode_targets", _mirror_text())
        return await _answer(db, user, await window_of(db, kind, day))


class HomeTargets(BaseModel):
    """The lines of the CRM Home: the company and the caller, for each pipeline,
    in this month and in this quarter. An empty list says "No target"."""

    month_start: date
    quarter_start: date
    month: list[TargetLine]
    quarter: list[TargetLine]


async def home_targets(db: Any, user: Any) -> HomeTargets:
    """The target lines of the CRM Home, through :func:`read_lines` and
    :data:`VISIBLE_SQL`. ``home.py`` calls it only while the flag holds the org,
    in Native mode."""
    month = await window_of(db, "month", None)
    quarter = await window_of(db, "quarter", None)
    return HomeTargets(
        month_start=month.start, quarter_start=quarter.start,
        month=await read_lines(db, user, month, home=True),
        quarter=await read_lines(db, user, quarter, home=True),
    )


# ── The writes ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Target:
    id: str
    kind: str
    start: date
    owner: str | None
    pipeline: str | None
    currency: str
    amount: Decimal


def _target_of(row: Any) -> Target:
    return Target(
        id=str(row.id), kind=str(row.period_kind), start=row.period_start,
        owner=row.owner_email, pipeline=str(row.pipeline_id) if row.pipeline_id else None,
        currency=str(row.currency), amount=Decimal(row.amount),
    )


def _money(value: Decimal) -> str:
    """The amount as the history keeps it: text with two places, never a float."""
    return str(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _snapshot(target: Target) -> dict[str, Any]:
    """The values that a history row holds. The key and the amount."""
    return {
        "period": target.kind, "start": target.start.isoformat(),
        "owner": target.owner, "pipeline": target.pipeline,
        "currency": target.currency, "amount": _money(target.amount),
    }


def _period_words(kind: str, start: date) -> str:
    if kind == "month":
        return start.strftime("%B %Y")
    return f"Q{(start.month - 1) // 3 + 1} {start.year}"


def _whose(target: Target) -> str:
    who = target.owner or "the company"
    return who if target.pipeline is None else f"{who}, one pipeline"


def _summary(word: str, target: Target) -> str:
    return (f"{word} the target of {_period_words(target.kind, target.start)} for "
            f"{_whose(target)}: {target.currency} {_money(target.amount)}")


async def _find(db: Any, target: Target) -> Target | None:
    row = (await db.execute(text(_FIND_SQL), {
        "org": _org(), "kind": target.kind, "start": target.start, "owner": target.owner,
        "pipeline": target.pipeline, "currency": target.currency,
    })).first()
    return _target_of(row) if row is not None else None


async def _by_id(db: Any, target_id: str) -> Target | None:
    row = (await db.execute(text(_BY_ID_SQL), {"org": _org(), "id": target_id})).first()
    return _target_of(row) if row is not None else None


async def _create(db: Any, user: Any, target: Target, *, via: str,
                  undoes: str | None = None) -> str:
    """Write one new target with its history row, and give the id of the row.
    The caller holds the lock."""
    await db.execute(text(_INSERT_SQL), {
        "id": target.id, "org": _org(), "kind": target.kind, "start": target.start,
        "owner": target.owner, "pipeline": target.pipeline, "amount": target.amount,
        "currency": target.currency, "who": actor(user).lower()})
    return await log_change(db, user, Change(
        area=AREA, action=change_log.CREATE, ladder=change_log.COMPANY, entity_id=target.id,
        summary=_summary("Brought back" if undoes else "Set", target),
        after=_snapshot(target),
    ), via=via, undoes=undoes)


async def _change(db: Any, user: Any, old: Target, amount: Decimal, *, via: str,
                  undoes: str | None = None) -> str | None:
    """Change the amount of one target, with its history row, and give the id of
    the row. The same amount writes nothing and gives None."""
    new = replace(old, amount=amount)
    if _money(new.amount) == _money(old.amount):
        return None
    await db.execute(text(_UPDATE_SQL), {
        "org": _org(), "id": old.id, "amount": amount, "who": actor(user).lower()})
    return await log_change(db, user, Change(
        area=AREA, action=change_log.CHANGE, ladder=change_log.COMPANY, entity_id=old.id,
        summary=_summary("Changed", new),
        before={"amount": _money(old.amount)}, after={"amount": _money(new.amount)},
    ), via=via, undoes=undoes)


async def _remove(db: Any, user: Any, target: Target, *, via: str,
                  undoes: str | None = None) -> str:
    """Delete one target, with its history row, and give the id of the row. The
    row holds the whole target, so an Undo brings it back with the same id."""
    await db.execute(text(_DELETE_SQL), {"org": _org(), "id": target.id})
    return await log_change(db, user, Change(
        area=AREA, action=change_log.DELETE, ladder=change_log.COMPANY, entity_id=target.id,
        summary=_summary("Cleared", target), before=_snapshot(target),
    ), via=via, undoes=undoes)


def _from_snapshot(target_id: str, values: dict[str, Any]) -> Target:
    return Target(
        id=target_id, kind=str(values.get("period")),
        start=date.fromisoformat(str(values.get("start"))),
        owner=values.get("owner"), pipeline=values.get("pipeline"),
        currency=str(values.get("currency")), amount=Decimal(str(values.get("amount"))),
    )


#: Off ``CRM_TARGETS_ORGS``, the Change history reads the area as unknown and
#: refuses the Undo of its rows, as main did before the area existed.
change_log.gated(AREA, flags.targets_allowed)


@change_log.undoes(AREA)
async def _undo_target(db: Any, user: Any, logged: Logged) -> None:
    """A set target goes, a change goes back, and a cleared target comes back
    with its id. A target that changed again since is 409 ``changed_since``, and
    so is a cleared target whose key a newer target holds now. A row of a
    Native CRM that is in Mirror mode now never reaches here: ``undo_change``
    refuses it first with 409 ``mode_changed``."""
    await _lock(db)
    target_id = str(logged.entity_id or "")
    found = await _by_id(db, target_id)
    if logged.action == change_log.DELETE:
        if found is not None:
            raise change_log.changed_since()
        back = _from_snapshot(target_id, dict(logged.before or {}))
        if await _find(db, back) is not None:
            raise change_log.changed_since()
        if back.pipeline is not None and (await db.execute(text(_PIPELINE_SQL), {
                "org": _org(), "id": back.pipeline})).first() is None:
            raise change_log.gone(AREA)
        await _create(db, user, back, via=change_log.VIA_UI, undoes=logged.id)
        return None
    if found is None:
        raise change_log.gone(AREA)
    left = {"amount": (logged.after or {}).get("amount")}
    if not change_log.same_values({"amount": _money(found.amount)}, left):
        raise change_log.changed_since()
    if logged.action == change_log.CREATE:
        await _remove(db, user, found, via=change_log.VIA_UI, undoes=logged.id)
        return None
    await _change(db, user, found, Decimal(str((logged.before or {}).get("amount"))),
                  via=change_log.VIA_UI, undoes=logged.id)
    return None


def _require_admin(user: Any) -> None:
    """403 ``not_crm_admin`` in plain words, unless the caller may change CRM settings."""
    if not _is_admin(user):
        raise HTTPException(status_code=403, detail={"code": "not_crm_admin",
                                                     "message": ADMIN_TEXT})


def _checked_amount(raw: Decimal | None, name: str = "amount") -> Decimal | None:
    """The amount with two places, or None to clear. A bad amount is 422 that
    names the key *name* of the body."""
    if raw is None:
        return None
    try:
        if not raw.is_finite() or raw < 0 or raw > AMOUNT_MAX:
            raise InvalidOperation
        value = raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise _refused(422, name, "Give an amount of 0 or more, with two places at most.",
                       name) from None
    return value if value > 0 else None


#: The words of a write that met a newer change of the same target.
STALE_TEXT = ("Someone changed this target after you read it. Nothing was saved. "
              "Read the targets again, and then make your change.")


def _held(found: Target | None) -> str | None:
    """The stored amount of a key, or None for no target."""
    return _money(found.amount) if found is not None else None


def _stale(found: Target | None, expect: Decimal | None) -> bool:
    """True when the stored amount is not the amount that the screen read
    (*expect*, checked). None on both sides means "no target"."""
    return _held(found) != (_money(expect) if expect is not None else None)


#: The newest history row of the targets that one member wrote in the last
#: day. A retry comes within minutes, and the time bound keeps the scan on the
#: index of ``(organization_id, at DESC, id DESC)``.
_LAST_WRITE_SQL = (
    "SELECT id, action, entity_id, before, after, undone_by, undoes_id FROM crm_change_log "
    "WHERE organization_id = CAST(:org AS uuid) AND at > now() - interval '1 day' "
    "AND area = :area AND lower(actor_email) = lower(:who) "
    "ORDER BY at DESC, id DESC LIMIT 1"
)


def _key(target: Target) -> tuple[Any, ...]:
    return (target.kind, target.start, target.owner, target.pipeline, target.currency)


async def _landed(db: Any, user: Any, wanted: Target, found: Target | None, *,
                  checks: bool, expect: Decimal | None) -> tuple[str | None, str]:
    """The id and the action of the caller's newest write, when this request is
    a retry of it: a retry after an answer got lost, so the screen can still
    undo the write. ``(None, "")`` otherwise.

    A retry sends the ``expect`` of the first write, and that write passed the
    stale check with it. So the row must fit this ``expect``: a create had no
    target before (``expect`` None), and a change or a clear had ``expect`` as
    its amount before. A plain save of the amount that the screen shows sends
    that amount as ``expect``, so it fits no create or change that put it there,
    and it gets no Undo of an older write."""
    if not checks:
        return None, ""
    row = (await db.execute(text(_LAST_WRITE_SQL), {
        "org": _org(), "area": AREA, "who": actor(user)})).first()
    if row is None or row.undone_by is not None or row.undoes_id is not None:
        return None, ""
    action = str(row.action)
    before_amount = (change_log.from_jsonb(row.before) or {}).get("amount")
    if action == change_log.CREATE:
        fits = expect is None
    else:
        fits = expect is not None and before_amount == _money(expect)
    if not fits:
        return None, ""
    if found is not None:
        after = change_log.from_jsonb(row.after) or {}
        same = (action in (change_log.CREATE, change_log.CHANGE)
                and str(row.entity_id) == found.id and after.get("amount") == _held(found))
    else:
        before = change_log.from_jsonb(row.before) or {}
        same = action == change_log.DELETE and _key(
            _from_snapshot(str(row.entity_id), dict(before))) == _key(wanted)
    return (str(row.id), action) if same else (None, "")


def _checked_currency(raw: str) -> str:
    code = normalise_currency(raw)
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise _refused(422, "currency", "A currency is a code of three letters, such as INR.",
                       "currency")
    return code


@router.put("/targets", response_model=TargetsOut, dependencies=_GUARDS)
async def set_target(
    request: Request, user: UserContext = Depends(get_current_user),
) -> TargetsOut:
    """Set, change or clear the target of one key: the period, the owner, the
    pipeline and the currency. An amount of 0, or none, clears it. A CRM admin
    only. The answer is the read of that period, with the id and the action of
    the history row that the write logged.

    With ``expect`` in the body, a write whose key holds another amount than the
    one that the screen read is 409 ``changed_since`` and changes nothing. The
    screen sends it on each write, its redo included.

    A write that asks for what the key holds now writes nothing and answers
    200, before that check. When the caller's newest write is the one that put
    it there, the answer names that row: a retry after a lost answer keeps its
    Undo, and never reads "Nothing was saved"."""
    _require_admin(user)
    body = await _read_body(request, TargetIn)
    _in_years(body.start)
    checks = "expect" in body.model_fields_set
    expect = _checked_amount(body.expect, "expect")
    amount = _checked_amount(body.amount)
    currency = _checked_currency(body.currency)
    owner = (body.owner_email or "").strip().lower() or None
    pipeline = checked_uuid(body.pipeline_id, "pipeline_id") if body.pipeline_id else None
    via = await change_log.via_of(request)
    async with _tenant_session() as db:
        # `lock`: the settings row first, as the start over takes it (task 7554).
        await refuse_in_mirror_mode(db, "mirror_mode_targets", _mirror_text(), lock=True)
        await _lock(db)
        window = await window_of(db, body.period, body.start)
        wanted = Target(id=str(uuid.uuid4()), kind=window.kind, start=window.start,
                        owner=owner, pipeline=pipeline, currency=currency,
                        amount=amount or Decimal(0))
        found = await _find(db, wanted)
        if _held(found) == (_money(amount) if amount is not None else None):
            # Nothing to write: the key holds this amount, or no target, now.
            # This comes BEFORE the stale check, so a retry after a lost answer
            # never reads "Nothing was saved" for a write that landed. The
            # answer names that write, so the screen still offers its Undo.
            change, action = await _landed(db, user, wanted, found,
                                           checks=checks, expect=expect)
            return _logged(await _answer(db, user, window), change, action)
        if checks and _stale(found, expect):
            raise _refused(409, "changed_since", STALE_TEXT)
        if amount is None:
            # The write first: the answer is the read after it.
            removed = await _remove(db, user, found, via=via)
            return _logged(await _answer(db, user, window), removed, change_log.DELETE)
        if pipeline is not None:
            # A pipeline of another org reads as none (RLS), and a lead
            # pipeline is 422 with words: the rule of the reports.
            await db.execute(text(_PIPELINE_SQL), {"org": _org(), "id": pipeline})
            await _deal_scope(db, pipeline)
        if owner is not None and (found is None or found.owner != owner) and (
                await db.execute(text(_MEMBER_SQL), {"email": owner})).first() is None:
            raise _refused(422, "owner", "Pick an owner who is a member of your company.",
                           "owner_email")
        if found is None:
            held = int((await db.execute(text(_COUNT_SQL), {
                "org": _org(), "kind": window.kind, "start": window.start})).scalar() or 0)
            if held >= LINES_MAX:
                raise _refused(409, "too_many_targets",
                               f"A period holds {LINES_MAX} targets at most.")
            change, action = await _create(db, user, wanted, via=via), change_log.CREATE
        else:
            change, action = await _change(db, user, found, amount, via=via), change_log.CHANGE
        return _logged(await _answer(db, user, window), change, action)


def _logged(out: TargetsOut, change: str | None, action: str) -> TargetsOut:
    """*out* with the history row of the write. No row: nothing changed."""
    if change is not None:
        out.change_id, out.action = change, action
    return out


#: The area of one row of the Change history, in the bound org.
_AREA_SQL = (
    "SELECT area FROM crm_change_log WHERE organization_id = CAST(:org AS uuid) "
    "AND id = CAST(:id AS uuid)"
)


@router.post("/targets/{change_id}/undo", response_model=change_log.UndoOut,
             dependencies=_GUARDS)
async def undo_target_change(
    change_id: str, user: UserContext = Depends(get_current_user),
) -> change_log.UndoOut:
    """The Undo of the screen. It runs the one Undo of the Change history
    (``change_log.undo_change``) for a row of the area ``target`` only, so it
    meets each check of that Undo: a newer change is 409 ``changed_since``, and
    a cleared target comes back with its id. A CRM admin only."""
    _require_admin(user)
    wanted = checked_uuid(change_id, "change_id")
    async with _tenant_session() as db:
        row = (await db.execute(text(_AREA_SQL), {"org": _org(), "id": wanted})).first()
    if row is None or str(row.area) != AREA:
        raise _refused(404, "no_change", "There is no such change of a target.")
    return await change_log.undo_change(wanted, user)


__all__ = [
    "AREA", "LINES_MAX", "PERIODS", "VISIBLE_SQL", "HomeTargets", "TargetLine", "TargetsOut",
    "Window", "home_targets", "list_targets", "period_bounds", "read_lines", "set_target",
    "undo_target_change", "window_of",
]
