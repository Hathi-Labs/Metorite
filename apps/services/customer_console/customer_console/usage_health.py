"""How well each module works for a customer, in totals. USG-6 (task 7054).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.4. This module is the ONE
writer of ``usage_health_day`` and ``usage_health_report`` (migration 057). The door
and the read are in ``main.py``. The key, the placement, the lock and the deadline are
those of ``usage_days``. The size of the body is the default of ``body_limit``.

🔴 **No person.** The box counts, and it sends counts of closed keys. A body with any
other field or word gets 422, and the answer repeats nothing of it.

🔴 **Small groups are hidden.** A total of votes, of input or of records is the sum of
the days with :data:`MIN_PEOPLE` or more people. The read leaves each other day out, and
says so with ``partial``. When only small days are there, the count is None. A day with a count of 0 has nobody behind it.

**Full days only.** A window ends yesterday, so a total holds full days only.

**Not measured is not 0.** A push says which kinds the box could count. A kind that no
push of the window named has no rows in the read, and the page says "not measured".

Fences: ``tests/unit/test_usage_health_door.py`` and ``tests/unit/test_usage_health_r8.py``
(R8).
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from typing import Any, Self
from zoneinfo import ZoneInfo

from pydantic import Field, model_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console import store, usage_days, usage_keys

# The two base types of each usage body: no other field, and no 422 for a slug.
from customer_console.usage_days import _Closed, _Text

__all__ = ["MIN_PEOPLE", "WINDOWS", "HealthRequest", "health", "push", "sweep"]

#: The least number of people behind a count that shows (§7).
MIN_PEOPLE = 5
#: Fixed windows only (§7.1).
WINDOWS = (7, 30, 90)
#: The closed keys give 69 rows without departments.
MAX_ROWS = 500
#: The voice clips. ``usage_event`` is here and not on the box.
VOICE = "voice"


# ── The body ────────────────────────────────────────────────────────────────


class HealthRow(_Closed):
    kind: str
    key: str
    #: Only for an answer. None is Unknown: an agent that a customer made.
    module: str | None = None
    #: USG-4 opens it.
    department: None = None
    count: int = Field(ge=0, le=2**53)
    makers: int | None = Field(default=None, ge=0, le=2**31 - 1)

    @model_validator(mode="after")
    def _closed(self) -> Self:
        if self.key not in usage_keys.HEALTH_KEYS.get(self.kind, ()):
            raise ValueError("not a key of the list")
        if self.module is not None and (
                self.kind != "answer" or self.module not in usage_keys.MODULE_KEYS):
            raise ValueError("not a module of an answer")
        if (self.makers is None) == (self.kind in usage_keys.PEOPLE_KINDS):
            raise ValueError("the people of this kind")
        if self.makers is not None and (
                self.makers > self.count or bool(self.makers) != bool(self.count)):
            raise ValueError("each person has one act or more")
        return self


class HealthRequest(_Closed):
    org_slug: _Text
    day: date
    #: The kinds that the box could count. A kind that is not here is not measured.
    measured: list[str] = Field(max_length=len(usage_keys.HEALTH_KEYS))
    rows: list[HealthRow] = Field(max_length=MAX_ROWS, fail_fast=True)

    @model_validator(mode="after")
    def _one_of_each(self) -> Self:
        kinds = set(self.measured)
        if len(kinds) != len(self.measured) or not kinds <= usage_keys.HEALTH_KEYS.keys():
            raise ValueError("not the kinds of the list")
        if not {r.kind for r in self.rows} <= kinds:
            raise ValueError("a row of a kind that is not measured")
        if len({(r.kind, r.key, r.module) for r in self.rows}) != len(self.rows):
            raise ValueError("the same row is there twice")
        return self


# ── The push ────────────────────────────────────────────────────────────────


def push(conn: Connection, *, org_id: str, req: HealthRequest) -> None:
    """Replace the measured kinds of one day. The same push twice changes nothing.

    A kind that is not in ``measured`` keeps its rows. So a switch that goes off on
    the box takes no count of an old day away.

    The caller holds ``usage_days.lock_use`` from ``usage_days.placed_org``.
    """
    args = {"org": org_id, "day": req.day, "kinds": req.measured}
    for table in ("usage_health_day", "usage_health_report"):
        conn.execute(
            text(f"DELETE FROM {table} WHERE organization_id = :org AND day = :day "
                 "AND kind = ANY(CAST(:kinds AS text[]))"),  # the name is a literal of ours
            args)
    conn.execute(
        text("INSERT INTO usage_health_report (organization_id, day, kind) "
             "SELECT :org, :day, kind FROM unnest(CAST(:kinds AS text[])) AS kind"),
        args)
    conn.execute(
        text(
            """
            INSERT INTO usage_health_day (organization_id, day, kind, key, module, count, makers)
            SELECT :org, :day, r.kind, r.key, r.module, r.count, r.makers
            FROM jsonb_to_recordset(CAST(:rows AS jsonb))
                 AS r (kind text, key text, module text, count bigint, makers integer)
            """
        ),
        {**args, "rows": json.dumps([r.model_dump(exclude={"department"}) for r in req.rows])})


def sweep(conn: Connection) -> int:
    """Delete each row after 13 months, and each row of a customer that is gone.

    ⚠️ It skips a row that somebody holds, as ``usage_days.sweep_batch`` does. So it
    never waits for a purge, and no lock order binds it. The next day takes that row.
    """
    return sum(
        conn.execute(
            text(
                f"DELETE FROM {table} WHERE ctid = ANY(ARRAY(SELECT t.ctid FROM {table} t "
                f"WHERE t.day < CAST(:today AS date) - interval '{usage_days.NAMED_LIFE}' "
                "OR NOT EXISTS (SELECT 1 FROM organization o WHERE o.id = t.organization_id) "
                "FOR UPDATE OF t SKIP LOCKED))"
            ),  # two literals of ours
            {"today": usage_days.today()},
        ).rowcount
        for table in ("usage_health_day", "usage_health_report")
    )


# ── The read for our staff ──────────────────────────────────────────────────

#: The sum of the days that may show, and if a day is left out. *per_day* gives a row
#: for each day, with ``count`` and ``makers``. ``makers`` is NULL for an answer and an
#: error, which always show. ⚠️ Never sum the makers: one person can count on many days.
_FOLD = f"""
SELECT {{by}} COALESCE(sum(count) FILTER (WHERE shows), 0) AS count, COALESCE(bool_or(NOT shows), false) AS partial
FROM (SELECT d.*, makers IS NULL OR count = 0 OR makers >= {MIN_PEOPLE} AS shows FROM ({{per_day}}) d) f
"""

_ROWS_SQL = _FOLD.format(by="kind, key, module,", per_day="""
    SELECT day, kind, key, module, sum(count) AS count, sum(makers) AS makers
    FROM usage_health_day
    WHERE organization_id = :org AND day BETWEEN :first AND :last
    GROUP BY day, kind, key, module
""") + "GROUP BY kind, key, module"

#: A clip that a signed-in person of the customer spoke, and never one of our staff.
_VOICE_SQL = _FOLD.format(by="", per_day="""
    SELECT (u.created_at AT TIME ZONE :tz)::date AS day, count(*) AS count,
           count(DISTINCT u.user_email) AS makers
    FROM usage_event u
    WHERE u.organization_id = :org AND u.agent = 'chat.voice' AND u.member_proven
      AND u.refusal_reason IS NULL AND u.created_at >= :start AND u.created_at < :end
      AND NOT EXISTS (SELECT 1 FROM operator o WHERE CAST(o.email AS citext) = u.user_email)
    GROUP BY 1
""")


def _total(key: str, module: str | None, r: Any) -> dict[str, Any]:
    count, partial = (0, False) if r is None else (int(r.count), r.partial)
    return {"key": key, "module": module, "partial": partial,
            "count": None if partial and not count else count}


def health(
    conn: Connection, *, org_id: str, days: int, begins: date | None = None
) -> list[dict[str, Any]]:
    """The totals of ONE customer for the last *days* full India days.

    One entry for each kind: ``measured`` days, and ``rows`` or None when no day is
    measured. *begins* is the clean start of the customer (task 7048).

    ⚠️ Never add the number of people, a day, an address or an id to this answer.
    """
    last = usage_days.today() - timedelta(days=1)
    first = max(last - timedelta(days=days - 1), begins or date.min)
    args = {"org": org_id, "first": first, "last": last}
    measured = {r.kind: int(r.days) for r in conn.execute(
        text("SELECT kind, count(*) AS days FROM usage_health_report "
             "WHERE organization_id = :org AND day BETWEEN :first AND :last GROUP BY kind"), args)}
    found = {(r.kind, r.key, r.module): r for r in conn.execute(text(_ROWS_SQL), args)}
    out: list[dict[str, Any]] = []
    for kind, keys in usage_keys.HEALTH_KEYS.items():
        # An answer has a row for each module that has one. Unknown is last.
        modules = sorted({m for k, _, m in found if k == kind}, key=lambda m: (m is None, m or ""))
        out.append({"kind": kind, "measured": measured.get(kind, 0), "rows": None if kind not in measured else [
            _total(key, module, found.get((kind, key, module)))
            for module in (modules if kind == "answer" else [None]) for key in sorted(keys)]})
    out.append(_voice(conn, org_id=org_id, first=first, last=last))
    return out


def _voice(conn: Connection, *, org_id: str, first: date, last: date) -> dict[str, Any]:
    """The voice clips. ⚠️ Clips and not messages: one message can hold many.

    The switch of the microphone is on the box, and the Console cannot see it. So the
    first clip of the longest window starts the measured days. With none there, the
    voice is not measured.
    """
    midnight = lambda d: datetime.combine(d, datetime.min.time(), tzinfo=ZoneInfo(store.RANGE_TZ))  # noqa: E731
    began = conn.execute(
        text("SELECT (min(created_at) AT TIME ZONE :tz)::date FROM usage_event "
             "WHERE organization_id = :org AND agent = 'chat.voice' AND created_at >= :since"),
        {"org": org_id, "tz": store.RANGE_TZ,
         "since": midnight(last - timedelta(days=max(WINDOWS) - 1))}).scalar_one()
    known = store.ai_known_from(conn, org_id=org_id) or date.min
    if began is None or (first := max(first, known, began)) > last:
        return {"kind": VOICE, "measured": 0, "rows": None}
    r = conn.execute(text(_VOICE_SQL), {
        "org": org_id, "tz": store.RANGE_TZ,
        "start": midnight(first), "end": midnight(last + timedelta(days=1))}).one()
    return {"kind": VOICE, "measured": (last - first).days + 1, "rows": [_total("voice_clips", None, r)]}
