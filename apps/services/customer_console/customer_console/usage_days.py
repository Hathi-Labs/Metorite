"""How the people of a customer use the platform, day by day. USG-3 (task 7036).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.3, §5.3, §5.4 and §6.
This module is the ONE writer of ``usage_person_day``, ``usage_company_day``,
``usage_company_active``, ``usage_report`` and ``usage_refused_day``. The two doors and the read are in ``main.py``.

**The lock.** :func:`lock_use` is an advisory lock for each customer, until the
commit. The two doors and the purge of the customer take it, so they run one after
the other. 🔴 **A push holds no lock on the row of ``organization``.** Each AI call
takes that row ``FOR UPDATE`` (``store.locked_balance``), and usage never slows a
page. So the tables have no foreign key to it either. The purge takes the row first
and then this lock, and a door never takes the row, so no two wait for each other.

**A day is measured when the box reported on it.** Each accepted push marks its own
day in ``usage_report``, and no other day, also a push with no people. The box sends
one of those for today each hour while it counts. So 0 people and no tracking are not
the same, and a late push of an old day is no sign that the box counts today.

**A refused day never reads 0.** When the Console refused somebody, the box says so
(:func:`unmark`), and ``usage_refused_day`` keeps the day. Only this side knows who was
stored: a person with no membership, one of our staff and an empty push store nobody.
So each push and each :func:`unmark` ends with :func:`_no_false_0`.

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
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictBool,
    ValidationError,
    model_validator,
)
from sqlalchemy import text
from sqlalchemy.engine import Connection
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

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
    "lock_use",
    "placed_org",
    "push",
    "read_body",
    "set_lock_wait",
    "sweep_batch",
    "sweep_orphans",
    "today",
    "unmark",
]

#: The oldest day that a push may write. The box looks at 34 days.
MAX_AGE_DAYS = 35
#: The bytes of a body. 500 people with 42 rows each make 2 MB.
MAX_BODY = 10 * 2**20
#: The rows of a person and a day. The closed keys give 34, and each app 4 more.
MAX_ROWS = 500
#: A call that waits for a lock holds a connection of the pool, so the wait ends.
#: The box gives up at 10 s.
LOCK_WAIT = "8s"
#: More fields than this in one object is no body of ours. The largest has 5.
MAX_FIELDS = 20
#: A call that is older than this does not commit.
DEADLINE_S = 60.0
#: How long a named row lives.
NAMED_LIFE = "13 months"
#: The box reports each hour. After this time with no report, tracking stopped.
STOPPED_AFTER = "26 hours"
#: The named rows that one statement of the sweep deletes.
SWEEP_BATCH = 5000
#: The named rows of one INSERT.
INSERT_BATCH = 5000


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


async def read_body[Body: BaseModel](request: Request, model: type[Body]) -> Body:
    """The body of a door as *model*. ⚠️ Call it after the check of the key.

    It counts the bytes while they arrive, and stops above :data:`MAX_BODY` before
    the parse. The answer is 422, because the box goes on only after a 422.
    """
    too_long = RequestValidationError([{"type": "too_long", "loc": ("body",)}])
    length = request.headers.get("content-length", "")
    if length.isdecimal() and int(length) > MAX_BODY:
        raise too_long
    raw = bytearray()
    try:
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > MAX_BODY:
                raise too_long
    except ClientDisconnect:
        raise RequestValidationError([_NO_JSON]) from None
    return await parse_in_thread(model, raw)


async def parse_in_thread[Body: BaseModel](model: type[Body], raw: bytes | bytearray) -> Body:
    """The loop of the process also carries each AI stream, so the parse is not on it."""
    return await run_in_threadpool(_parse, model, raw)


_NO_JSON: dict[str, Any] = {"type": "json_invalid", "loc": ("body",)}


def _parse[Body: BaseModel](model: type[Body], raw: bytes | bytearray) -> Body:
    """⚠️ A thread alone is not enough: one call in C keeps the interpreter lock to
    its end. The Python function for each object lets the loop take it in between."""
    try:
        data = json.loads(raw, object_pairs_hook=_fields)
    except (ValueError, RecursionError):
        raise RequestValidationError([_NO_JSON]) from None
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise RequestValidationError([
            _quiet({**e, "loc": ("body", *e["loc"])})
            for e in exc.errors(include_url=False, include_context=False, include_input=False)
        ]) from None


def _fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """⚠️ Each unknown field makes an error of its own, and 800,000 of them stopped the
    loop for 4.9 s. So the parse stops at the first object that has too many."""
    if len(pairs) > MAX_FIELDS:
        raise ValueError("too many fields")
    return dict(pairs)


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


def _plain(rows: list[UsageRow]) -> list[dict[str, Any]]:
    """The checked rows of one person as plain dicts, each row once.

    ⚠️ The garbage collector does not walk a dict of plain values. With 100,000
    models alive, one full pass of it stopped each call of the process for 250 ms.
    """
    if len({(r.kind, r.key, r.app_id) for r in rows}) != len(rows):
        raise ValueError("the same row is there twice")
    return [
        {"kind": r.kind, "key": r.key, "app_id": None if r.app_id is None else str(r.app_id),
         "count": r.count, "minutes": r.minutes}
        for r in rows
    ]


class UsagePerson(_Closed):
    email: _Text
    #: USG-4 opens these two.
    department: None
    role: Literal["unknown"]
    #: Empty clears the person and the day.
    #: ⚠️ ``fail_fast``: a large body with a fault in each row gives one error.
    rows: Annotated[
        list[UsageRow], Field(max_length=MAX_ROWS, fail_fast=True), AfterValidator(_plain)]


class UsageDaysRequest(_Closed):
    org_slug: _Text
    day: date
    people: list[UsagePerson] = Field(max_length=500, fail_fast=True)
    #: The box lost a batch of this day, so nobody knows the count of the day.
    not_measured: StrictBool = False

    @model_validator(mode="after")
    def _nobody_or_measured(self) -> Self:
        if self.not_measured and self.people:
            raise ValueError("a day with people is measured")
        return self


class UsageForgetRequest(_Closed):
    org_slug: _Text
    emails: list[_Text] = Field(max_length=100)


def today() -> date:
    """The India day of now."""
    return datetime.now(ZoneInfo(store.RANGE_TZ)).date()


# ── Which customer ──────────────────────────────────────────────────────────


def set_lock_wait(conn: Connection) -> None:
    """No statement of this transaction waits for a lock longer than :data:`LOCK_WAIT`."""
    conn.execute(text("SELECT set_config('lock_timeout', :wait, true)"), {"wait": LOCK_WAIT})


def lock_use(conn: Connection, *, org_id: str) -> None:
    """Put each writer of the use of one customer in line, until the commit."""
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"usage-days:{org_id}"},
    )


def placed_org(
    conn: Connection, *, deployment_id: str, slug: str, also_off: bool = False
) -> str | None:
    """The customer of *slug*, with :func:`lock_use`, when this box serves it. Else
    ``None``.

    🔴 The boundary between two boxes. The key gives *deployment_id*, and the body
    gives only the slug. An app box reads ``org_app``, enabled, and each other box
    reads ``org_placement``, as sign-in does (``auth._caller_for_member``).

    *also_off* takes an app that is switched off too. A forget needs it, because the
    box is still the box of that customer. The state of the customer counts nowhere.

    ⚠️ It reads the customer again after the lock. A purge in the wait renamed the
    slug, and a new customer can have it by then.
    """
    args = {"dep": deployment_id, "slug": slug, "also_off": also_off}
    before = conn.execute(text(_PLACED_SQL), args).scalar()
    if before is None:
        return None
    lock_use(conn, org_id=str(before))
    return str(before) if conn.execute(text(_PLACED_SQL), args).scalar() == before else None


_PLACED_SQL = """
SELECT o.id FROM organization o
JOIN deployment dep ON dep.id = CAST(:dep AS uuid)
WHERE o.slug = :slug
  AND CASE WHEN dep.app IS NULL
      THEN EXISTS (SELECT 1 FROM org_placement p
                   WHERE p.organization_id = o.id AND p.deployment_id = dep.id)
      ELSE EXISTS (SELECT 1 FROM org_app a
                   WHERE a.organization_id = o.id AND a.deployment_id = dep.id
                     AND a.app = dep.app AND (a.enabled OR :also_off))
      END
"""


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
    """Replace the rows of each person for one day, and mark the day as measured.
    With no people it only marks. The same push twice changes nothing. The caller
    holds the lock of :func:`placed_org`.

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
    conn.execute(
        text(
            "INSERT INTO usage_report (organization_id, day, last_at) "
            "VALUES (:org, :day, now()) "
            "ON CONFLICT (organization_id, day) DO UPDATE SET last_at = excluded.last_at"
        ), {"org": org_id, "day": day})
    _drop_staff(conn, org_id=org_id)
    rows = [
        {"id": r.id, **row}
        for at, r in found.items() if not r.staff
        for row in people[at].rows
    ]
    _replace(conn, org_id=org_id, day=day, ids=ids, rows=rows)
    _no_false_0(conn, org_id=org_id)
    return [at for at in range(len(people)) if at not in found]


def unmark(conn: Connection, *, org_id: str, day: date) -> None:
    """The Console refused somebody of *day*. So the read shows the people who were
    stored, and None when there is nobody. It stays so (:func:`_no_false_0`)."""
    conn.execute(
        text("INSERT INTO usage_refused_day (organization_id, day) VALUES (:org, :day) "
             "ON CONFLICT DO NOTHING"), {"org": org_id, "day": day})
    _drop_staff(conn, org_id=org_id)
    _no_false_0(conn, org_id=org_id)


def _no_false_0(conn: Connection, *, org_id: str) -> None:
    """Take the mark of each refused day with no total away.

    ⚠️ Of all days, because :func:`_drop_staff` can empty an old one. It reads the
    totals and not the named rows, which a forget deletes.
    """
    conn.execute(
        text(
            "DELETE FROM usage_report r USING usage_refused_day f "
            "WHERE r.organization_id = :org AND f.organization_id = :org AND f.day = r.day "
            "AND NOT EXISTS (SELECT 1 FROM usage_company_day d "
            "WHERE d.organization_id = :org AND d.day = r.day)"
        ), {"org": org_id})


def _drop_staff(conn: Connection, *, org_id: str) -> None:
    """Take each person who became our staff out of the rows and the totals.

    ⚠️ It runs only in a push of the customer. Until the next one, the stored totals
    still count that person. A count from the named rows does not, but it is never
    under the busiest stored day, so it can hold that person too.
    """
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
    # In parts, because one ``dumps`` of 100,000 rows stops the loop of the process.
    for at in range(0, len(rows), INSERT_BATCH):
        part = json.dumps(rows[at:at + INSERT_BATCH])
        conn.execute(text(_INSERT_SQL), {"org": org_id, "day": day, "rows": part})
    if rows:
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
    A second call finds nothing, and that is no fault.

    ⚠️ So a person who comes back is a new person. That person counts twice in the
    totals of the same day, and in the 7 and 30 days for up to 30 days. No trace of
    the person stays here, so nothing can see it.
    """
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


def sweep_orphans(conn: Connection) -> int:
    """Delete each row of a customer that has no row in ``organization``.

    The five tables have no foreign key to it (051, 058). No code of ours deletes a
    customer, so this finds nothing until a person or new code does.
    """
    return sum(
        conn.execute(
            text(
                f"DELETE FROM {table} t WHERE NOT EXISTS "
                "(SELECT 1 FROM organization o WHERE o.id = t.organization_id)"
            )  # the name is a literal of the line below
        ).rowcount
        for table in ("usage_person_day", "usage_company_day", "usage_company_active",
                      "usage_report", "usage_refused_day")
    )


# ── The read for our staff ──────────────────────────────────────────────────

#: The people of a module or an act over the period. ⚠️ A person whom somebody
#: forgot is in the totals only. So the count is never under the busiest day.
#: ``at_least``: the totals hold more people than the named rows, our staff included. A
#: forget did that, so the count over the period can be too low. A total of a day is
#: never under its named rows, so the sum over the days says the same as each day.
#: ⚠️ A person has one row of a key and day, so ``named`` counts the rows. Only a key of
#: ``APP_ID_KEYS`` has more, one for each app (a CHECK of 051).
_KEYS_SQL = f"""
SELECT t.kind, t.key, t.count, t.minutes,
       CASE WHEN r.known THEN GREATEST(t.busiest, COALESCE(p.people, 0)) END AS people,
       r.known AND t.people_days > COALESCE(p.named, 0) AS at_least
FROM (SELECT kind, key, max(people) AS busiest, sum(people) AS people_days,
             sum(count) AS count, sum(minutes) AS minutes
      FROM usage_company_day
      WHERE organization_id = :org AND day BETWEEN :first AND :last GROUP BY kind, key) t
LEFT JOIN (SELECT u.kind, u.key,
                  count(DISTINCT u.user_identity_id)
                      FILTER (WHERE u.user_identity_id <> ALL({_STAFF_IDS})) AS people,
                  count(*) FILTER (WHERE u.key <> ALL(:app_keys))
                  + count(DISTINCT (u.day, u.user_identity_id))
                      FILTER (WHERE u.key = ANY(:app_keys)) AS named
           FROM usage_person_day u
           WHERE u.organization_id = :org AND u.day BETWEEN :first AND :last
           GROUP BY u.kind, u.key) p USING (kind, key)
CROSS JOIN (SELECT CAST(:first AS date) >= CAST(:today AS date) - interval '{NAMED_LIFE}' AS known) r
"""


def active_use(
    conn: Connection, *, org_id: str, first: date, last: date, begins: date | None = None
) -> dict[str, Any]:
    """How the people of ONE customer used the platform. **Counts only.**

    ⚠️ Never add an address, a name or an id to this answer.

    A day is measured when the box reported on it. A measured day with no use is 0,
    and each other day is None. ``since`` and ``last_day`` are the first and the last
    measured day. A figure is None only when its window has no measured day, and
    ``unmeasured`` says how many days are missing: of the period, and of each window.

    ⚠️ The window before is there only when each day of both windows is measured. If
    not, the page would show a growth or a fall that did not happen.

    ``at_least`` is true when ``people`` can be too low. A forget does that, but not to a
    whole window, because its stored count keeps the person. A day of
    ``usage_refused_day`` does it to each figure: somebody was active and not counted.

    The figures of 1, 7 and 30 days always end today. The lists hold *first* to
    *last*. *begins* is the clean start of a customer (task 7048).
    """
    now = today()
    floor = begins or date.min
    report = conn.execute(
        text(
            f"SELECT min(day) FILTER (WHERE day >= :floor) AS first, "
            f"max(day) FILTER (WHERE day >= :floor) AS last, "
            # Of the newest day. A late push of an old day says nothing about now.
            f"(array_agg(last_at ORDER BY day DESC))[1] > now() - interval '{STOPPED_AFTER}' "
            # The box can send an old day again each hour, for a person it cannot place.
            "AND max(day) >= CAST(:now AS date) - 1 AS on_time "
            "FROM usage_report WHERE organization_id = :org"
        ), {"org": org_id, "floor": floor, "now": now}).one()
    out: dict[str, Any] = {
        "tracking": {None: "never", True: "on", False: "stopped"}[report.on_time],
        "since": report.first, "last_day": report.last, "unmeasured": None, "minutes": None,
        "active": [{"days": n, "people": None, "before": None, "unmeasured": None, "at_least": False}
                   for n in (1, 7, 30)],
        "days": [], "modules": [], "acts": [],
    }
    if report.first is None:
        return out
    refused = set(conn.execute(
        text("SELECT day FROM usage_refused_day WHERE organization_id = :org "
             "AND day BETWEEN :floor AND :now"),
        {"org": org_id, "floor": floor, "now": now}).scalars())
    # Of the days that the page asked for, also before the first measured one.
    refused_here = any(first <= d <= last for d in refused)
    first, last = max(first, report.first), min(last, now)
    measured = set(conn.execute(
        text("SELECT day FROM usage_report WHERE organization_id = :org AND day >= :from"),
        {"org": org_id, "from": max(floor, min(first, now - timedelta(days=59)))}).scalars())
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

    def window(n: int) -> set[date]:
        return {now - timedelta(days=i) for i in range(n)}

    shorter = 0
    # Each window that the start date cuts has the same days: from it to today.
    since_start: tuple[int, bool] | None = None
    for figure in out["active"]:
        n = figure["days"]
        # Today counts here until its first report.
        figure["unmeasured"] = sum(d >= report.first for d in window(n) - measured)
        if not window(n) & measured:
            continue
        cut = begins is not None and begins > now - timedelta(days=n - 1)
        if cut:
            since_start = since_start or _people_since(conn, org_id=org_id, first=begins, last=now)
            # A longer window holds the shorter one, also after a forget.
            figure["people"] = max(shorter, since_start[0])
            figure["at_least"] = since_start[1]
        else:
            figure["people"] = people(now, n)
        figure["at_least"] = figure["at_least"] or bool(window(n) & refused)
        shorter = figure["people"]
        if window(2 * n) <= measured:
            figure["before"] = people(now - timedelta(days=n), n)
    period = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    # Each day has a row, so a chart never draws a line over a gap.
    out["days"] = [{"day": d, "people": people(d, 1) if d in measured else None} for d in period]
    out["unmeasured"] = sum(d not in measured for d in period)
    if out["unmeasured"] == len(period):
        return out
    keys = conn.execute(
        text(_KEYS_SQL), {"org": org_id, "first": first, "last": last, "today": now,
                          "app_keys": sorted(usage_keys.APP_ID_KEYS)}).all()
    total = out["minutes"] = sum(int(k.minutes) for k in keys)
    for k in sorted(keys, key=lambda k: (-k.minutes, -k.count, k.key)):
        at_least = k.people is not None and (k.at_least or refused_here)
        if k.kind == "module":
            out["modules"].append({
                "module": k.key, "people": k.people, "minutes": int(k.minutes), "visits": int(k.count),
                "share": round(int(k.minutes) / total, 4) if total else None,
                "at_least": at_least})
        else:
            out["acts"].append({"act": k.key, "people": k.people, "count": int(k.count),
                                "at_least": at_least})
    return out


def _people_since(
    conn: Connection, *, org_id: str, first: date | None, last: date
) -> tuple[int, bool]:
    """The different people from the named rows, and if a forget can make that too low.
    For a window that a clean start cuts, because the stored counts are of whole windows.

    ⚠️ A person whom somebody forgot is in the stored counts only. So the figure is
    never under the busiest day, and a day with more stored people than named ones says
    that somebody is missing. The same rules as :data:`_KEYS_SQL`.
    """
    row = conn.execute(
        text(
            f"""
            WITH named AS MATERIALIZED (
                SELECT day, user_identity_id AS id FROM usage_person_day
                WHERE organization_id = :org AND day BETWEEN :first AND :last
                GROUP BY day, user_identity_id
            ), per_day AS MATERIALIZED (
                SELECT day, count(*) AS people FROM named GROUP BY day
            )
            SELECT GREATEST((SELECT count(DISTINCT id) FROM named WHERE id <> ALL({_STAFF_IDS})),
                            COALESCE(max(a.active_1), 0)) AS people,
                   COALESCE(bool_or(a.active_1 > COALESCE(n.people, 0)), false) AS at_least
            FROM usage_company_active a
            LEFT JOIN per_day n USING (day)
            WHERE a.organization_id = :org AND a.day BETWEEN :first AND :last
            """  # the fragment is a literal
        ), {"org": org_id, "first": first, "last": last}).one()
    return row.people, row.at_least
