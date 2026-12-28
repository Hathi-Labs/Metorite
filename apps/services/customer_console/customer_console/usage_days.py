"""How the people of a customer use the platform, day by day. USG-3 (task 7036).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.3, §5.3, §5.4 and §6.
This module is the ONE writer of ``usage_person_day``, ``usage_company_day`` and
``usage_company_active``. The two doors and the read are in ``main.py``.

**The lock.** :func:`placed_org` holds the row of the customer ``FOR NO KEY
UPDATE`` until the commit, before each other statement. So the pushes and the
forgets of one customer run one after the other, and a purge of the customer
waits, or comes first and leaves no such slug. The purge takes the same row first
(task 7018), so the two cannot lock each other. ⚠️ An AI call of the customer
waits for that row too (``store.locked_balance``), so keep a push short.

**The totals follow the change.** A push takes the old rows of its people out of
the two company tables and puts the new ones in. It does not count the day again
from the named rows, because a forget deletes named rows and the totals stay.
So: a stored row is counted, and a row that a forget or the sweep deleted stays
counted.

🔴 **No address in an answer, a log line or an error.** The refused body goes
through :class:`QuietRoute`, and the doors replace each fault with a word of ours.

Fences: ``tests/unit/test_usage_days_door.py``, ``tests/unit/test_usage_days_r8.py``
(R8).
"""
from __future__ import annotations

import json
import re
import time
from collections import defaultdict
from collections.abc import Collection
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.engine import Connection
from starlette.exceptions import HTTPException

from customer_console import store, usage_keys

__all__ = [
    "MAX_AGE_DAYS",
    "QuietRoute",
    "TooLate",
    "UsageDaysRequest",
    "UsageForgetRequest",
    "active_use",
    "check_deadline",
    "forget",
    "placed_org",
    "push",
    "sweep_batch",
    "today",
]

#: The oldest day that a push may write. The box looks at 34 days.
MAX_AGE_DAYS = 35
#: A call that is older than this does not commit.
DEADLINE_S = 60.0
#: How long a named row lives.
NAMED_LIFE = "13 months"
#: The named rows that one statement of the sweep deletes.
SWEEP_BATCH = 5000


# ── The bodies ──────────────────────────────────────────────────────────────


class QuietRoute(APIRoute):
    """A route whose 422 holds the kind and the place of each error, and nothing
    that the caller sent. FastAPI repeats the refused value, and here it can be an
    address. ``gateway/no_echo.py`` is the same idea on the box.

    It also keeps the moment that the call arrived, for :func:`check_deadline`."""

    def get_route_handler(self) -> Any:
        handler = super().get_route_handler()

        async def run(request: Request) -> Response:
            # Before the read of the body, the key check and each wait for the pool.
            request.state.arrived = time.monotonic()
            try:
                return await handler(request)
            except RequestValidationError as exc:
                raise RequestValidationError([_quiet(e) for e in exc.errors()]) from None
            except HTTPException as exc:
                # FastAPI's own 400, for bytes that are no text or too deep.
                if exc.status_code == 400 and "parsing the body" in str(exc.detail):
                    raise RequestValidationError([{"type": "json_invalid", "loc": ("body",)}]) from None
                raise

        return run


class TooLate(Exception):
    """The call arrived more than :data:`DEADLINE_S` ago, so nothing commits."""


def check_deadline(request: Request) -> None:
    """Call it as the last act before the commit.

    ⚠️ The box sends a forget again 1 hour later, and that one must find each row
    of a push that was in flight. So no push commits long after it arrived.
    """
    if time.monotonic() - request.state.arrived > DEADLINE_S:
        raise TooLate


def _quiet(error: Any) -> dict[str, Any]:
    loc = tuple(error["loc"])
    # The last part of an extra field is the caller's own word.
    return {"type": error["type"], "loc": loc[:-1] if error["type"] == "extra_forbidden" else loc}


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _storable(value: Any) -> Any:
    """Text that Postgres cannot hold becomes empty text, which names nobody."""
    if isinstance(value, str) and re.search("[\x00\ud800-\udfff]", value):
        return ""
    return value


#: An address or a slug. ⚠️ No text of it gives 422: a wrong one names nobody. One
#: bad address must not stop the push or the forget of the people beside it.
_Text = Annotated[str, BeforeValidator(_storable)]


class UsageRow(_Closed):
    """One module or one act of a person on the day of the body (§4.3)."""

    kind: Literal["module", "act"]
    key: str
    app_id: UUID | None
    count: int = Field(ge=0, le=2**31 - 1)
    minutes: int = Field(ge=0, le=1440)

    @model_validator(mode="after")
    def _closed(self) -> Self:
        keys = usage_keys.MODULE_KEYS if self.kind == "module" else usage_keys.ACT_KEYS
        if self.key not in keys:
            raise ValueError("not a key of the list")
        if self.app_id is not None and self.key not in usage_keys.APP_ID_KEYS:
            raise ValueError("this key takes no app")
        if self.kind == "act" and self.minutes:
            raise ValueError("an act has no minutes")
        return self


class UsagePerson(_Closed):
    email: _Text
    #: USG-4 opens these two.
    department: None
    role: Literal["unknown"]
    #: Empty clears the person and the day.
    rows: list[UsageRow]

    @model_validator(mode="after")
    def _each_row_once(self) -> Self:
        if len({(r.kind, r.key, r.app_id) for r in self.rows}) != len(self.rows):
            raise ValueError("the same row is there twice")
        return self


class UsageDaysRequest(_Closed):
    org_slug: _Text
    day: date
    people: list[UsagePerson] = Field(max_length=500)


class UsageForgetRequest(_Closed):
    org_slug: _Text
    emails: list[_Text] = Field(max_length=100)


def today() -> date:
    """The India day of now."""
    return datetime.now(ZoneInfo(store.RANGE_TZ)).date()


# ── Which customer ──────────────────────────────────────────────────────────


def placed_org(conn: Connection, *, deployment_id: str, slug: str) -> str | None:
    """The customer of *slug*, locked, when this box serves it. Else ``None``.

    🔴 The boundary between two boxes. The key gives *deployment_id*, and the body
    gives only the slug. An app box reads ``org_app``, enabled, and each other box
    reads ``org_placement``, as sign-in does (``auth._caller_for_member``).

    The slug is read again after a wait, so a customer that a purge renamed in
    the wait is not here.
    """
    row = conn.execute(
        text(
            """
            SELECT o.id FROM organization o
            JOIN deployment dep ON dep.id = CAST(:dep AS uuid)
            WHERE o.slug = :slug
              AND CASE WHEN dep.app IS NULL
                  THEN EXISTS (SELECT 1 FROM org_placement p
                               WHERE p.organization_id = o.id AND p.deployment_id = dep.id)
                  ELSE EXISTS (SELECT 1 FROM org_app a
                               WHERE a.organization_id = o.id AND a.deployment_id = dep.id
                                 AND a.app = dep.app AND a.enabled)
                  END
            FOR NO KEY UPDATE OF o
            """
        ),
        {"dep": deployment_id, "slug": slug},
    ).scalar()
    return None if row is None else str(row)


# ── The push ────────────────────────────────────────────────────────────────

#: Our own staff, in any state: a test for one person, and the ids for a read.
_IS_STAFF = "EXISTS (SELECT 1 FROM operator op WHERE CAST(op.email AS citext) = ui.email)"

_STAFF_IDS = (
    "ARRAY(SELECT ui.id FROM operator op JOIN user_identity ui ON ui.email = CAST(op.email AS citext))"
)

_PEOPLE_SQL = f"""
SELECT p.at - 1 AS at, CAST(ui.id AS text) AS id, m.status, m.joined_at, {_IS_STAFF} AS staff
FROM unnest(CAST(:emails AS citext[])) WITH ORDINALITY AS p (email, at)
JOIN user_identity ui ON ui.email = p.email
JOIN org_membership m ON m.user_identity_id = ui.id AND m.organization_id = :org
WHERE p.email <> ''
ORDER BY p.at
"""

#: The totals of some people for one day.
_SUMS = """
SELECT kind, key, count(DISTINCT user_identity_id) AS people,
       sum(count) AS count, sum(minutes) AS minutes
FROM usage_person_day
WHERE organization_id = :org AND day = :day AND user_identity_id = ANY(CAST(:ids AS uuid[]))
GROUP BY kind, key
"""
_TAKE_OUT_SQL = f"""
UPDATE usage_company_day t
SET people = t.people - s.people, count = t.count - s.count, minutes = t.minutes - s.minutes
FROM ({_SUMS}) s
WHERE t.organization_id = :org AND t.day = :day AND t.kind = s.kind AND t.key = s.key
"""
_PUT_IN_SQL = f"""
INSERT INTO usage_company_day AS t (organization_id, day, kind, key, people, count, minutes)
SELECT :org, :day, s.kind, s.key, s.people, s.count, s.minutes FROM ({_SUMS}) s
ON CONFLICT (organization_id, day, kind, key) DO UPDATE
SET people = t.people + excluded.people, count = t.count + excluded.count,
    minutes = t.minutes + excluded.minutes
"""

_INSERT_SQL = """
INSERT INTO usage_person_day (organization_id, user_identity_id, day, kind, key, app_id, count, minutes)
SELECT :org, r.id, :day, r.kind, r.key, r.app_id, r.count, r.minutes
FROM jsonb_to_recordset(CAST(:rows AS jsonb))
     AS r (id uuid, kind text, key text, app_id uuid, count integer, minutes integer)
"""

#: A day changes the windows of the 30 days from it. A person counts in a window
#: once, so the day moves a window only when no other day of the person is in it.
#: ``before`` and ``after`` are the nearest other days with a use.
#: ⚠️ One scan, and no probe for each person and window. With no statistics, as on
#: a new table, Postgres took the wrong index for each probe, and 500 people took
#: 38 seconds.
_WINDOWS_SQL = """
WITH near AS MATERIALIZED (
    SELECT user_identity_id AS id, max(day) FILTER (WHERE day < :day) AS before,
           min(day) FILTER (WHERE day > :day) AS after
    FROM usage_person_day
    WHERE organization_id = :org AND user_identity_id = ANY(CAST(:ids AS uuid[]))
      AND day BETWEEN CAST(:day AS date) - 29 AND CAST(:day AS date) + 29
    GROUP BY user_identity_id
)
UPDATE usage_company_active t
SET active_1 = t.active_1 + s.n1, active_7 = t.active_7 + s.n7, active_30 = t.active_30 + s.n30
FROM (
    SELECT d, COALESCE(sum(p.sign) FILTER (WHERE d = :day), 0) AS n1,
           COALESCE(sum(p.sign) FILTER (WHERE d < CAST(:day AS date) + 7
                                          AND (before IS NULL OR before <= d - 7)), 0) AS n7,
           COALESCE(sum(p.sign) FILTER (WHERE before IS NULL OR before <= d - 30), 0) AS n30
    FROM unnest(CAST(:ids AS uuid[]), CAST(:signs AS integer[])) AS p (id, sign)
    LEFT JOIN near ON near.id = p.id
    CROSS JOIN (SELECT CAST(:day AS date) + i AS d FROM generate_series(0, 29) i) w
    WHERE after IS NULL OR after > d
    GROUP BY d
) s
WHERE t.organization_id = :org AND t.day = s.d
"""


def _has_membership(status: str, joined_at: datetime | None) -> bool:
    """Does the use of this member count? ``suspended`` does when the person ever
    joined, because the days before the suspension are real. An invitation that
    nobody accepted does not (task 7052, ``lifecycle.drop_unaccepted``)."""
    return status == "active" or (status == "suspended" and joined_at is not None)


def push(
    conn: Connection, *, org_id: str, day: date, people: list[UsagePerson]
) -> list[int]:
    """Replace the rows of each person for one day. The same push twice changes
    nothing. The caller holds the lock of :func:`placed_org`.

    Returns the positions in *people* that have no membership here. A second
    spelling of one person is there too, and the first one is stored. ⚠️ A person of
    our own staff is not there, and nothing is stored for that person.
    """
    found: dict[int, Any] = {}
    ids: list[str] = []
    for r in conn.execute(
            text(_PEOPLE_SQL), {"org": org_id, "emails": [p.email for p in people]}):
        if _has_membership(r.status, r.joined_at) and r.id not in ids:
            found[r.at] = r
            ids.append(r.id)
    _drop_staff(conn, org_id=org_id)
    rows = [
        {"id": r.id, **row.model_dump(mode="json")}
        for at, r in found.items() if not r.staff
        for row in people[at].rows
    ]
    _replace(conn, org_id=org_id, day=day, ids=ids, rows=rows)
    return [at for at in range(len(people)) if at not in found]


def _drop_staff(conn: Connection, *, org_id: str) -> None:
    """Take each person who became our staff out of the rows and the totals."""
    days = defaultdict(list)
    for who, day in conn.execute(
        text(
            "SELECT DISTINCT CAST(u.user_identity_id AS text), u.day FROM operator op "
            "JOIN user_identity ui ON ui.email = CAST(op.email AS citext) "
            "JOIN usage_person_day u ON u.organization_id = :org AND u.user_identity_id = ui.id"
        ),
        {"org": org_id},
    ):
        days[day].append(who)
    for day, ids in days.items():
        _replace(conn, org_id=org_id, day=day, ids=ids, rows=[])


def _replace(
    conn: Connection, *, org_id: str, day: date, ids: Collection[str], rows: list[dict[str, Any]]
) -> None:
    """Put *rows* in the place of the rows of *ids* for *day*, and move the totals."""
    args = {"org": org_id, "day": day, "ids": list(ids)}
    had = set(conn.execute(
        text(
            "SELECT DISTINCT CAST(user_identity_id AS text) FROM usage_person_day "
            "WHERE organization_id = :org AND day = :day "
            "AND user_identity_id = ANY(CAST(:ids AS uuid[]))"
        ), args).scalars())
    if had:
        conn.execute(text(_TAKE_OUT_SQL), args)
        conn.execute(
            text(
                "DELETE FROM usage_person_day WHERE organization_id = :org AND day = :day "
                "AND user_identity_id = ANY(CAST(:ids AS uuid[]))"
            ), args)
    if rows:
        conn.execute(text(_INSERT_SQL), {"org": org_id, "day": day, "rows": json.dumps(rows)})
        conn.execute(text(_PUT_IN_SQL), args)
    if had:
        conn.execute(
            text("DELETE FROM usage_company_day WHERE organization_id = :org AND day = :day "
                 "AND people = 0"), args)
    has = {r["id"] for r in rows}
    if had == has:
        return
    changed = sorted(had ^ has)
    conn.execute(
        text(
            "INSERT INTO usage_company_active (organization_id, day, active_1, active_7, active_30) "
            "SELECT :org, CAST(:day AS date) + i, 0, 0, 0 FROM generate_series(0, 29) i "
            "ON CONFLICT DO NOTHING"
        ), args)
    conn.execute(
        text(_WINDOWS_SQL),
        {"org": org_id, "day": day, "ids": changed, "signs": [1 if w in has else -1 for w in changed]})
    conn.execute(
        text(
            "DELETE FROM usage_company_active WHERE organization_id = :org AND active_30 = 0 "
            "AND day BETWEEN CAST(:day AS date) AND CAST(:day AS date) + 29"
        ), args)


# ── The two ways that a named row goes ──────────────────────────────────────


def forget(conn: Connection, *, org_id: str, emails: list[str]) -> None:
    """Delete each named row of these people in this customer. The totals stay.
    A second call finds nothing, and that is no fault."""
    conn.execute(
        text(
            "DELETE FROM usage_person_day u USING user_identity ui "
            "WHERE u.organization_id = :org AND u.user_identity_id = ui.id "
            "AND ui.email = ANY(CAST(:emails AS citext[])) AND ui.email <> ''"
        ),
        {"org": org_id, "emails": emails},
    )


def sweep_batch(conn: Connection) -> int:
    """Delete some named rows that are older than :data:`NAMED_LIFE`, of all
    customers. Returns how many. ⚠️ It skips a row that somebody holds, so it never
    waits, and no lock order binds it. The next day takes that row."""
    return conn.execute(
        text(
            f"""
            DELETE FROM usage_person_day WHERE ctid = ANY(ARRAY(
                SELECT old.ctid FROM organization o CROSS JOIN LATERAL (
                    SELECT u.ctid FROM usage_person_day u
                    WHERE u.organization_id = o.id
                      AND u.day < CAST(:today AS date) - interval '{NAMED_LIFE}'
                    LIMIT :n FOR UPDATE SKIP LOCKED
                ) old LIMIT :n
            ))
            """  # the fragment is a literal
        ),
        {"today": today(), "n": SWEEP_BATCH},
    ).rowcount


# ── The read for our staff ──────────────────────────────────────────────────

#: The people of a module or an act over the period. ⚠️ A person whom somebody
#: forgot is in the totals only. So the count is never under the busiest day.
_KEYS_SQL = f"""
SELECT t.kind, t.key, t.count, t.minutes,
       CASE WHEN CAST(:first AS date) >= CAST(:today AS date) - interval '{NAMED_LIFE}'
            THEN GREATEST(t.busiest, COALESCE(p.people, 0)) END AS people
FROM (SELECT kind, key, max(people) AS busiest, sum(count) AS count, sum(minutes) AS minutes
      FROM usage_company_day
      WHERE organization_id = :org AND day BETWEEN :first AND :last GROUP BY kind, key) t
LEFT JOIN (SELECT u.kind, u.key, count(DISTINCT u.user_identity_id) AS people
           FROM usage_person_day u
           WHERE u.organization_id = :org AND u.day BETWEEN :first AND :last
             AND u.user_identity_id <> ALL({_STAFF_IDS})
           GROUP BY u.kind, u.key) p USING (kind, key)
"""


def active_use(
    conn: Connection, *, org_id: str, first: date, last: date, begins: date | None = None
) -> dict[str, Any]:
    """How the people of ONE customer used the platform. **Counts only.**

    ⚠️ Never add an address, a name or an id to this answer.

    ``since`` is the first day of the record, or *begins* when that is later. Each
    figure starts there. With no day of the record, each figure is None, never 0.
    The period before is None too when the record does not hold all of it, because
    a part of a period would show a growth that did not happen.

    The figures of 1, 7 and 30 days always end today. The lists hold *first* to
    *last*. *begins* is the clean start of a customer (task 7048).
    """
    now = today()
    start, latest = conn.execute(
        text(
            "SELECT (SELECT min(day) FROM usage_company_active WHERE organization_id = :org), "
            "(SELECT max(day) FROM usage_company_day WHERE organization_id = :org)"
        ), {"org": org_id}).one()
    if start is not None and begins is not None:
        start = max(start, begins)
    out: dict[str, Any] = {
        "since": start, "last_day": latest, "minutes": None,
        "active": [{"days": n, "people": None, "before": None} for n in (1, 7, 30)],
        "days": [], "modules": [], "acts": [],
    }
    if start is None or start > now:
        return out
    first, last = max(first, start), min(last, now)
    stored = {r.day: r for r in conn.execute(
        text(
            "SELECT day, active_1, active_7, active_30 FROM usage_company_active "
            "WHERE organization_id = :org AND (day BETWEEN :first AND :last OR day = ANY(:ends))"
        ),
        {"org": org_id, "first": first, "last": last,
         "ends": [now, *(now - timedelta(days=n) for n in (1, 7, 30))]})}

    def people(day: date, n: int) -> int:
        row = stored.get(day)
        return 0 if row is None else int(getattr(row, f"active_{n}"))

    for figure in out["active"]:
        n = figure["days"]
        cut = begins is not None and begins > now - timedelta(days=n - 1)
        figure["people"] = (
            _people_since(conn, org_id=org_id, first=begins, last=now) if cut else people(now, n))
        if start <= now - timedelta(days=2 * n - 1):
            figure["before"] = people(now - timedelta(days=n), n)
    if first > last:
        return out
    # Each day has a row, so a chart never draws a line over a gap.
    out["days"] = [
        {"day": day, "people": people(day, 1)}
        for day in (first + timedelta(days=i) for i in range((last - first).days + 1))
    ]
    keys = conn.execute(
        text(_KEYS_SQL), {"org": org_id, "first": first, "last": last, "today": now}).all()
    total = out["minutes"] = sum(int(k.minutes) for k in keys)
    for k in sorted(keys, key=lambda k: (-k.minutes, -k.count, k.key)):
        if k.kind == "module":
            out["modules"].append({
                "module": k.key, "people": k.people, "minutes": int(k.minutes), "visits": int(k.count),
                "share": round(int(k.minutes) / total, 4) if total else None})
        else:
            out["acts"].append({"act": k.key, "people": k.people, "count": int(k.count)})
    return out


def _people_since(conn: Connection, *, org_id: str, first: date | None, last: date) -> int:
    """The different people from the named rows. For a window that a clean start
    cuts, because the stored counts are of whole windows."""
    return conn.execute(
        text(
            "SELECT count(DISTINCT user_identity_id) FROM usage_person_day "
            "WHERE organization_id = :org AND day BETWEEN :first AND :last "
            f"AND user_identity_id <> ALL({_STAFF_IDS})"
        ), {"org": org_id, "first": first, "last": last}).scalar_one()
