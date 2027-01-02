"""What the two usage doors write, and what the Usage tab reads. USG-3 (task 7036).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.3, §5.4, §6 and §7.

R8: each rule runs on a real Postgres, in a database that this module makes and
drops. The failure modes:

  1. **A box writes the rows of a customer of another box**, or learns that a
     customer is there.
  2. **A row of a purged person stays**, or comes back with a late push.
  3. **The same push counts twice**, or two pushes lose a count.
  4. **Our own staff count as use of the customer.**
  5. **A forget, or a purge of a customer, waits for a push that waits for it.**
  6. **An answer for our staff holds a person.**
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import pathlib
import random
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder, ladder, mint_deployment_key
from tests.unit.test_usage_days_door import longest_wait

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

DAYS, FORGET, READ = "/registry/usage/days", "/registry/usage/forget", "/admin/usage/active"
SHARED = "test-operator-token"
STAFF = {"Authorization": f"Bearer {SHARED}"}
#: A fixed day, so that no test runs over midnight.
TODAY = date(2026, 12, 28)
HANG_S = 20.0
APP = str(uuid.UUID(int=7))
TABLES = ("usage_person_day", "usage_company_day")


@pytest.fixture(scope="module")
def _scratch_db():
    from customer_console.db import get_engine

    name = f"cc_usage_{uuid.uuid4().hex[:12]}"
    server = create_engine(_URL, future=True, isolation_level="AUTOCOMMIT")
    with server.connect() as c:
        c.execute(text(f'CREATE DATABASE "{name}"'))
    scratch = _URL.rsplit("/", 1)[0] + "/" + name
    eng = create_engine(scratch, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()

    os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = scratch
    get_engine.cache_clear()
    try:
        yield scratch
    finally:
        get_engine().dispose()
        os.environ["CUSTOMER_CONSOLE_DATABASE_URL"] = _URL
        get_engine.cache_clear()
        with server.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        server.dispose()


@pytest.fixture
def eng(_scratch_db):
    e = create_engine(_scratch_db, future=True)
    with e.begin() as conn:
        conn.execute(text("DELETE FROM operator"))
        conn.execute(text("UPDATE deployment SET app = NULL"))
    yield e
    e.dispose()


@pytest.fixture
def client(monkeypatch, eng):
    from customer_console import usage_days
    from customer_console.main import app

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", SHARED)
    monkeypatch.setenv("OPERATOR_USAGE", "1")
    monkeypatch.delenv("OPERATOR_CUSTOMER_SCOPE", raising=False)
    monkeypatch.setattr(usage_days, "today", lambda: TODAY)
    return TestClient(app)


class Box:
    """A box with its own key, and the calls that it makes."""

    def __init__(self, client, eng, app: str | None = None, caps=("serve",)) -> None:
        self.client, self.eng, self.app = client, eng, app
        with eng.begin() as conn:
            self.id = str(conn.execute(
                text("INSERT INTO deployment (label, base_url, app) VALUES (:l, 'https://b.invalid', :a) "
                     "RETURNING id"), {"l": f"box-{uuid.uuid4().hex[:10]}", "a": app}).scalar_one())
            token = mint_deployment_key(conn, deployment_id=self.id, capabilities=list(caps))
        self.auth = {"Authorization": f"Bearer {token}"}

    def org(self, *, on: bool = True, status: str = "active") -> Org:
        slug = f"co-{uuid.uuid4().hex[:10]}"
        with self.eng.begin() as conn:
            org_id = str(conn.execute(
                text("INSERT INTO organization (slug, name, status) VALUES (:s, :s, :t) RETURNING id"),
                {"s": slug, "t": status}).scalar_one())
            if self.app:
                conn.execute(text("INSERT INTO org_app (organization_id, app, deployment_id, enabled) "
                                  "VALUES (:o, :a, :d, :e)"),
                             {"o": org_id, "a": self.app, "d": self.id, "e": on})
            elif on:
                conn.execute(text("INSERT INTO org_placement (organization_id, deployment_id) "
                                  "VALUES (:o, :d)"), {"o": org_id, "d": self.id})
        return Org(self.eng, org_id, slug)

    def push(self, org: Org | str, use: dict[str, list], day: date = TODAY):
        return self._post(DAYS, {
            "org_slug": getattr(org, "slug", org), "day": day.isoformat(),
            "people": [{"email": e, "department": None, "role": "unknown", "rows": rows}
                       for e, rows in use.items()]})

    def report(self, org: Org, back: range) -> None:
        """A report with nobody for each day, as the box sends one."""
        for n in back:
            assert self.push(org, {}, TODAY - timedelta(days=n)).json() == {"dropped": []}

    def forget(self, org: Org | str, *emails: str):
        return self._post(FORGET, {"org_slug": getattr(org, "slug", org), "emails": list(emails)})

    def _post(self, path: str, body: dict):
        # ``json.dumps`` escapes, so half a letter reaches the door too.
        return self.client.post(path, content=json.dumps(body),
                                headers={**self.auth, "Content-Type": "application/json"})


class Org:
    def __init__(self, eng, org_id: str, slug: str) -> None:
        self.eng, self.id, self.slug = eng, org_id, slug

    def member(self, status: str = "active", joined: bool = True, email: str | None = None) -> str:
        email = email or f"p{uuid.uuid4().hex[:10]}@customer.example"
        with self.eng.begin() as conn:
            who = conn.execute(text(
                "INSERT INTO user_identity (email) VALUES (:e) "
                "ON CONFLICT (email) DO UPDATE SET email = user_identity.email RETURNING id"),
                {"e": email}).scalar_one()
            conn.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, status, joined_at) "
                "VALUES (:o, :w, :s, CASE WHEN :j THEN now() END)"),
                {"o": self.id, "w": who, "s": status, "j": joined})
        return email

    def leave(self, email: str) -> None:
        with self.eng.begin() as conn:
            conn.execute(text(
                "UPDATE org_membership m SET status = 'removed' FROM user_identity ui "
                "WHERE ui.id = m.user_identity_id AND ui.email = :e AND m.organization_id = :o"),
                {"e": email, "o": self.id})

    def held(self) -> set[tuple]:
        """Each named row: the address, the day and the row."""
        with self.eng.begin() as conn:
            return {tuple(r) for r in conn.execute(text(
                "SELECT CAST(ui.email AS text), d.day, d.kind, d.key, CAST(d.app_id AS text), "
                "d.count, d.minutes FROM usage_person_day d "
                "JOIN user_identity ui ON ui.id = d.user_identity_id WHERE d.organization_id = :o"),
                {"o": self.id})}

    def totals(self) -> dict[tuple, tuple]:
        with self.eng.begin() as conn:
            return {(r.day, r.kind, r.key): (r.people, r.count, r.minutes) for r in conn.execute(text(
                "SELECT day, kind, key, people, count, minutes FROM usage_company_day "
                "WHERE organization_id = :o"), {"o": self.id})}

    def active(self) -> dict[date, tuple]:
        with self.eng.begin() as conn:
            return {r.day: (r.active_1, r.active_7, r.active_30) for r in conn.execute(text(
                "SELECT day, active_1, active_7, active_30 FROM usage_company_active "
                "WHERE organization_id = :o"), {"o": self.id})}

    def counted(self) -> tuple[dict, dict]:
        """The two company tables, made again from the named rows by plain SQL."""
        with self.eng.begin() as conn:
            days = {(r.day, r.kind, r.key): (r.p, r.c, r.m) for r in conn.execute(text(
                "SELECT day, kind, key, count(DISTINCT user_identity_id) AS p, sum(count) AS c, "
                "sum(minutes) AS m FROM usage_person_day WHERE organization_id = :o "
                "GROUP BY day, kind, key"), {"o": self.id})}
            active = {r.d: (r.a, r.b, r.c) for r in conn.execute(text(
                "SELECT d, count(DISTINCT u.user_identity_id) FILTER (WHERE u.day = d) AS a, "
                "count(DISTINCT u.user_identity_id) FILTER (WHERE u.day > d - 7) AS b, "
                "count(DISTINCT u.user_identity_id) AS c FROM (SELECT DISTINCT day + i AS d "
                "FROM usage_person_day, generate_series(0, 29) i WHERE organization_id = :o) x "
                "JOIN usage_person_day u ON u.organization_id = :o AND u.day <= d AND u.day > d - 30 "
                "GROUP BY d"), {"o": self.id})}
        return days, active


def module(key: str = "crm", count: int = 1, minutes: int = 5, app: str | None = None) -> dict:
    return {"kind": "module", "key": key, "app_id": app, "count": count, "minutes": minutes}


def act(key: str = "app_made", count: int = 1, app: str | None = None) -> dict:
    return {"kind": "act", "key": key, "app_id": app, "count": count, "minutes": 0}


@pytest.fixture
def box(client, eng):
    return Box(client, eng)


def staff(eng, email: str, status: str = "active") -> None:
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO operator (email, role, status) VALUES (:e, 'viewer', :s)"),
                     {"e": email.lower(), "s": status})


# ── Migration 051 ──────────────────────────────────────────────────────────


def test_the_migration_replays_and_keeps_the_rows(eng, box):
    one = box.org()
    who = one.member()
    assert box.push(one, {who: [module()]}).status_code == 200
    _not_measured(box, one)
    paths = [p for p in ladder() if p.endswith(("_usage_days.sql", "_usage_refused_day.sql"))]
    assert len(paths) == 2
    with eng.begin() as conn:
        for path in paths * 2:
            conn.exec_driver_sql(pathlib.Path(path).read_text(encoding="utf-8"))
    assert len(one.held()) == 1 and _refused_days(eng, one) == [TODAY]


@pytest.mark.parametrize("change", [
    "kind = 'x'", "key = 'Acme payroll'", "count = -1", "minutes = 1441", "role = 'boss'",
    "department = repeat('x', 61)", "app_id = organization_id", "kind = 'act'",
])
def test_the_table_refuses_a_row_outside_the_shape(eng, box, change):
    one = box.org()
    assert box.push(one, {one.member(): [module()]}).status_code == 200
    with pytest.raises(IntegrityError), eng.begin() as conn:
        conn.execute(text(f"UPDATE usage_person_day SET {change} WHERE organization_id = :o"),
                     {"o": one.id})


# ── Which customers a box may write ────────────────────────────────────────


@pytest.mark.parametrize("app", [None, "aroh"])
def test_a_box_writes_only_the_customers_that_are_placed_on_it(client, eng, app):
    """Both kinds of placement. The other customer is on another box, off, or on
    the box of the other kind. Each one answers as a slug that is not there."""
    mine, other = Box(client, eng, app), Box(client, eng, None)
    # An app that is off refuses the push only, so a forget has a test of its own.
    own, theirs, nowhere = mine.org(), other.org(), mine.org(on=False)
    who = own.member()
    for org in (theirs, nowhere):
        org.member(email=who)
    assert mine.push(own, {who: [module()]}).json() == {"dropped": []}
    other.push(theirs, {who: [module("email")]})
    refused = [mine.push(o, {who: [module()]}) for o in (theirs, nowhere, "co-nobody", "", "x' OR 1=1", "a\x00", "\ud800")]
    refused += [mine.forget(o, who) for o in (theirs, *([] if app else [nowhere]), "co-nobody")]
    assert {(r.status_code, r.text) for r in refused} == {(404, '{"detail":"no such organization"}')}
    assert [len(o.held()) for o in (own, theirs, nowhere)] == [1, 1, 0]
    assert {r[3] for r in theirs.held()} == {"email"}


def test_a_key_with_no_serve_and_no_key_are_refused(client, eng, box):
    one, narrow = box.org(), Box(client, eng, caps=("resolve", "billing_read"))
    assert narrow.push(one, {}).status_code == 403
    assert narrow.forget(one, "a@b.example").status_code == 403
    assert client.post(DAYS, json={}).status_code == 401


# ── The push ───────────────────────────────────────────────────────────────


def test_a_push_stores_each_row_with_its_values(box):
    one = box.org()
    a, b = one.member(), one.member()
    r = box.push(one, {a: [module("crm", 2, 9), module("custom-app", 1, 3, APP), module("custom-app", 4, 0),
                           act("app_made", 1, APP)], b: [module("crm", 1, 1)]})
    assert (r.status_code, r.json()) == (200, {"dropped": []})
    assert one.held() == {
        (a, TODAY, "module", "crm", None, 2, 9), (a, TODAY, "module", "custom-app", APP, 1, 3),
        (a, TODAY, "module", "custom-app", None, 4, 0), (a, TODAY, "act", "app_made", APP, 1, 0),
        (b, TODAY, "module", "crm", None, 1, 1)}
    assert one.totals() == {
        (TODAY, "module", "crm"): (2, 3, 10), (TODAY, "module", "custom-app"): (1, 5, 3),
        (TODAY, "act", "app_made"): (1, 1, 0)}
    assert one.active()[TODAY] == (2, 2, 2)


def test_the_same_push_twice_changes_nothing(box):
    one = box.org()
    use = {one.member(): [module(), act()], one.member(): [module("email", 3, 2)]}
    box.push(one, use)
    first = (one.held(), one.totals(), one.active())
    assert box.push(one, use).json() == {"dropped": []}
    assert (one.held(), one.totals(), one.active()) == first


def test_a_person_whose_rows_fall_to_none_is_cleared_and_leaves_no_total(box):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    box.push(one, {who: [module("email")]}, TODAY - timedelta(days=1))
    box.push(one, {who: []})
    assert {r[1] for r in one.held()} == {TODAY - timedelta(days=1)}
    assert (one.totals(), one.active()) == one.counted()
    box.push(one, {who: []}, TODAY - timedelta(days=1))
    assert not one.held() and not one.totals() and not one.active()


@pytest.mark.parametrize("status, joined, stays", [
    ("active", True, True), ("active", False, True), ("suspended", True, True),
    ("suspended", False, False), ("invited", False, False), ("invited", True, False),
    ("removed", True, False),
])
def test_who_has_a_membership(box, status, joined, stays):
    one = box.org()
    who = one.member(status, joined)
    assert box.push(one, {who: [module()]}).json() == {"dropped": [] if stays else [0]}
    assert bool(one.held()) == stays


def test_a_dropped_person_is_a_position_and_the_others_stay(box):
    one, other = box.org(), box.org()
    a, stranger, c = one.member(), other.member(), one.member()
    r = box.push(one, {"nobody@x.example": [module()], a: [module()], stranger: [module()],
                       c.upper(): [module()]})
    assert r.json() == {"dropped": [0, 2]} and "@" not in r.text
    assert {x[0] for x in one.held()} == {a, c} and not other.held()


def test_the_second_spelling_of_one_person_is_dropped(box):
    one = box.org()
    who = one.member()
    r = box.push(one, {who.upper(): [module()], who: [module("email")]})
    assert (r.status_code, r.json()) == (200, {"dropped": [1]})
    assert {x[3] for x in one.held()} == {"crm"} and one.active()[TODAY] == (1, 1, 1)


#: Text that is no address of a member, also text that Postgres cannot hold.
ODD = ["", " ", "no-at-sign", "x" * 100_000 + "@x.example", "a\x00@x.example", "\x00", "\ud800@x.example",
       "'; DROP TABLE operator; --", "%", "{}", "İ@x.example"]


def test_no_text_of_an_address_gives_422(box):
    """One bad address must not stop the people beside it."""
    one = box.org()
    who = one.member()
    r = box.push(one, {**{e: [module()] for e in ODD}, who: [module()]})
    assert (r.status_code, r.json()) == (200, {"dropped": list(range(len(ODD)))})
    assert {x[0] for x in one.held()} == {who}
    r = box.forget(one, *ODD, who.upper())
    assert (r.status_code, r.json()) == (200, {"forgotten": True}) and not one.held()


@pytest.mark.parametrize("back, code", [(-1, 422), (0, 200), (35, 200), (36, 422)])
def test_the_day_is_not_in_the_future_and_not_older_than_35_days(box, back, code):
    one = box.org()
    r = box.push(one, {one.member(): [module()]}, TODAY - timedelta(days=back))
    assert r.status_code == code
    assert bool(one.held()) == (code == 200)


@pytest.mark.parametrize("status", ["active", "deactivated"])
def test_our_own_staff_is_accepted_and_stored_for_nobody(eng, box, status):
    one = box.org()
    ours, theirs = one.member(email=f"S{uuid.uuid4().hex[:8]}@Staff.example"), one.member()
    staff(eng, ours, status)
    assert box.push(one, {ours: [module()], theirs: [module()]}).json() == {"dropped": []}
    assert {r[0] for r in one.held()} == {theirs}
    assert one.active()[TODAY] == (1, 1, 1)


def test_a_person_who_becomes_our_staff_goes_out_of_each_count(eng, box):
    one = box.org()
    ours, theirs = one.member(), one.member()
    for back in (0, 3, 30):
        box.push(one, {ours: [module()], theirs: [module()]}, TODAY - timedelta(days=back))
    staff(eng, ours)
    box.push(one, {theirs: [module()]})
    assert {r[0] for r in one.held()} == {theirs}
    assert (one.totals(), one.active()) == one.counted()


def test_the_company_totals_equal_a_count_of_the_named_rows(box):
    """Pushes in a random order, some of them twice, some that clear."""
    rng, one = random.Random(7036), box.org()
    people = [one.member() for _ in range(6)]
    keys = [module("crm", 1, 4), module("email", 2, 0), module("custom-app", 1, 9, APP),
            act("app_made", 2, APP), act("person_invited")]
    for _ in range(90):
        some = rng.sample(people, rng.randint(1, 4))
        r = box.push(one, {p: rng.sample(keys, rng.randint(0, 4)) for p in some},
                     TODAY - timedelta(days=rng.randint(0, 35)))
        assert r.json() == {"dropped": []}
    assert len(one.active()) > 30
    assert (one.totals(), one.active()) == one.counted()


def test_two_pushes_at_once_lose_no_count(box):
    one = box.org()
    people = [one.member() for _ in range(12)]
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda p: box.push(one, {p: [module()]}).status_code, people))
    assert codes == [200] * 12
    assert one.active()[TODAY] == (12, 12, 12) and (one.totals(), one.active()) == one.counted()


def full_day(n: int) -> list[dict]:
    """The rows of a busy person: each module, eight custom apps, each act."""
    from customer_console.usage_keys import ACT_KEYS, MODULE_KEYS

    return [*(module(k, n % 5, n % 90) for k in sorted(MODULE_KEYS)),
            *(module("custom-app", 1, 2, str(uuid.UUID(int=i))) for i in range(1, 9)),
            *(act(k, 1 + n % 3) for k in sorted(ACT_KEYS))]


def test_a_push_of_500_busy_people_ends_long_before_the_box_gives_up(eng, box):
    """The box waits 10 s for a call. The numbers of a full table are in the spec."""
    one = box.org()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO user_identity (email) SELECT :s || i || '@big.example' "
                          "FROM generate_series(1, 500) i"), {"s": one.slug})
        conn.execute(text("INSERT INTO org_membership (organization_id, user_identity_id) SELECT :o, id "
                          "FROM user_identity WHERE CAST(email AS text) LIKE :s"),
                     {"o": one.id, "s": f"{one.slug}%@big.example"})
    use = {f"{one.slug}{i}@big.example": full_day(i) for i in range(1, 501)}
    for _ in range(2):
        before = time.monotonic()
        assert box.push(one, use).json() == {"dropped": []}
        assert time.monotonic() - before < 8
    assert len(one.held()) == 500 * 42 and one.active()[TODAY] == (500, 500, 500)
    assert (one.totals(), one.active()) == one.counted()


def test_the_largest_legal_push_stops_no_other_call(eng, box):
    """10 MiB through the whole door, with the insert. The process also carries each
    AI stream, so another async call never waits 100 ms. ⚠️ The best of 3, because
    a busy machine and the collector of the test process add waits of their own."""
    import httpx
    from customer_console import main, usage_days

    one = box.org()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO user_identity (email) SELECT :s || i || '@big.example' "
                          "FROM generate_series(1, 500) i"), {"s": one.slug})
        conn.execute(text("INSERT INTO org_membership (organization_id, user_identity_id) SELECT :o, id "
                          "FROM user_identity WHERE CAST(email AS text) LIKE :s"),
                     {"o": one.id, "s": f"{one.slug}%@big.example"})
    each = 170
    rows = json.dumps([module("custom-app", 1, 5, str(uuid.UUID(int=i))) for i in range(each)],
                      separators=(",", ":"))
    people = ",".join(f'{{"email":"{one.slug}{i}@big.example","department":null,"role":"unknown","rows":{rows}}}'
                      for i in range(1, 501))
    raw = f'{{"org_slug":"{one.slug}","day":"{TODAY}","people":[{people}]}}'.encode()
    assert usage_days.MAX_BODY * 0.85 < len(raw) <= usage_days.MAX_BODY

    async def measure() -> tuple[float, float]:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(main.app), base_url="http://t") as http:
            async def push() -> float:
                began = time.perf_counter()
                r = await http.post(DAYS, content=raw, headers={**box.auth, "Content-Type": "application/json"})
                assert (r.status_code, r.json()) == (200, {"dropped": []})
                return time.perf_counter() - began

            work = asyncio.create_task(push())
            return await longest_wait(work), await work

    runs = [asyncio.run(measure()) for _ in range(3)]
    print("largest push:", len(raw), "bytes,", 500 * each, "rows; (wait ms, seconds):",
          [(round(w * 1000), round(t, 1)) for w, t in runs])
    assert min(w for w, _ in runs) < 0.1, runs
    assert len(one.held()) == 500 * each


# ── The forget ─────────────────────────────────────────────────────────────


def test_a_forgotten_person_who_comes_back_counts_twice(box):
    """The Console keeps no trace of a forgotten person, so it cannot know."""
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]}, TODAY - timedelta(days=2))
    box.forget(one, who)
    box.push(one, {who: [module()]})
    assert one.active()[TODAY] == (1, 2, 2)


def test_a_forget_deletes_the_named_rows_and_keeps_the_totals(box):
    one, other = box.org(), box.org()
    gone, stays = one.member(), one.member()
    other.member(email=gone)
    for back in (0, 20):
        box.push(one, {gone: [module()], stays: [module()]}, TODAY - timedelta(days=back))
    box.push(other, {gone: [module()]})
    totals = (one.totals(), one.active())
    r = box.forget(one, gone.upper(), "nobody@x.example")
    assert (r.status_code, r.json()) == (200, {"forgotten": True})
    assert {x[0] for x in one.held()} == {stays}
    assert len(other.held()) == 1, "the same person in another customer lost a row"
    assert (one.totals(), one.active()) == totals
    # The push of another person counts the day again. The person who is gone stays in it.
    one.leave(gone)
    box.push(one, {stays: [module(), module("email")]})
    assert one.totals()[(TODAY, "module", "crm")] == (2, 2, 10)
    assert one.active()[TODAY] == (2, 2, 2)


def test_the_same_forget_many_times_and_a_forget_of_nobody_answer_200(box):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    said = [box.forget(one, who), box.forget(one, who), box.forget(one, "n@x.example"), box.forget(one)]
    assert [(r.status_code, r.json()) for r in said] == [(200, {"forgotten": True})] * 4


def test_a_late_push_after_a_forget_stores_nothing(box):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    one.leave(who)
    assert box.forget(one, who).status_code == 200
    assert box.push(one, {who: [module()]}).json() == {"dropped": [0]}
    assert not one.held()


def _waits(eng, n: int, done: Callable[[], bool]) -> None:
    """Return when *n* backends of this database wait for a lock."""
    deadline = time.monotonic() + HANG_S
    while True:
        with eng.connect() as conn:
            if conn.execute(text(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND wait_event_type = 'Lock'")).scalar_one() >= n:
                return
        assert time.monotonic() < deadline and not done(), "nothing waited"
        time.sleep(0.02)


@pytest.fixture
def held_push(eng, monkeypatch):
    """Stops each push after its rows are in, until the test lets it go."""
    import threading

    from customer_console import usage_days

    inside, go, real = threading.Event(), threading.Event(), usage_days.push

    def slow(*a, **k):
        out = real(*a, **k)
        inside.set()
        assert go.wait(HANG_S)
        return out

    monkeypatch.setattr(usage_days, "push", slow)
    yield inside, go
    go.set()


def test_a_push_in_flight_and_a_forget_leave_no_row(eng, box, held_push):
    """The push read the membership before the purge. The box sends each forget twice."""
    inside, go = held_push
    one = box.org()
    who = one.member()
    with ThreadPoolExecutor(2) as pool:
        push = pool.submit(box.push, one, {who: [module()]})
        assert inside.wait(HANG_S)
        one.leave(who)
        forget = pool.submit(box.forget, one, who)
        _waits(eng, 1, forget.done)
        go.set()
        assert [f.result(HANG_S).status_code for f in (push, forget)] == [200, 200]
    assert box.forget(one, who).status_code == 200
    assert not one.held()


def test_an_ai_call_and_a_sign_in_never_wait_for_a_push(eng, box, held_push):
    """The hold takes the row of the customer FOR UPDATE, and each foreign key takes
    it FOR KEY SHARE. So a push may hold no lock on that row at all."""
    from decimal import Decimal

    from customer_console import store

    inside, go = held_push
    one = box.org()
    who = one.member()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO credit_ledger (organization_id, delta, reason, ref) "
                          "VALUES (:o, 100, 'manual', 'a test')"), {"o": one.id})
    call = f"req-{uuid.uuid4().hex}"
    with ThreadPoolExecutor(1) as pool:
        push = pool.submit(box.push, one, {who: [module()]})
        assert inside.wait(HANG_S)
        try:
            with eng.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout = '1s'"))
                assert store.place_hold(conn, org_id=one.id, request_id=call, credits=Decimal(5))
            with eng.begin() as conn:
                conn.execute(text("SET LOCAL lock_timeout = '1s'"))
                assert store.record_usage(conn, org_id=one.id, request_id=call, billed_credits=Decimal(3),
                                          user_email=who)
                # The settle gave the hold back, so only the charge of 3 is left.
                assert store.release_hold(conn, org_id=one.id, request_id=call) == 0
                assert store.locked_balance(conn, org_id=one.id) == 97
                store.ensure_identity(conn, email=who, display_name="A name")
                conn.execute(text("UPDATE organization SET name = 'New' WHERE id = :o"), {"o": one.id})
            assert not push.done(), "the push did not hold its transaction"
        finally:
            go.set()
        assert push.result(HANG_S).status_code == 200
    assert len(one.held()) == 1


@pytest.mark.parametrize("status", ["trial", "suspended", "cancelled", "deleted"])
@pytest.mark.parametrize("app", [None, "aroh"])
def test_a_forget_works_in_each_state_of_the_customer(client, eng, app, status):
    """Switched off, suspended or cancelled: the box is still the box of it."""
    mine, other = Box(client, eng, app), Box(client, eng, None)
    one = mine.org()
    who = one.member()
    mine.push(one, {who: [module()]})
    with eng.begin() as conn:
        conn.execute(text("UPDATE organization SET status = :s WHERE id = :o"), {"s": status, "o": one.id})
        conn.execute(text("UPDATE org_app SET enabled = FALSE WHERE organization_id = :o"), {"o": one.id})
    if app:
        assert mine.push(one, {who: [module("email")]}).status_code == 404
    unknown, foreign = mine.forget("co-nobody", who), other.forget(one, who)
    assert (unknown.status_code, unknown.text) == (foreign.status_code, foreign.text) == (
        404, '{"detail":"no such organization"}')
    assert len(one.held()) == 1
    assert mine.forget(one, who).status_code == 200 and not one.held()


@pytest.mark.parametrize("call", ["push", "forget"])
def test_a_wait_for_a_lock_ends_and_gives_503(eng, box, monkeypatch, call):
    """A call that waits holds a connection of the pool."""
    from customer_console import usage_days

    assert usage_days.LOCK_WAIT == "8s", "the box gives up at 10 s"
    monkeypatch.setattr(usage_days, "LOCK_WAIT", "200ms")
    one = box.org()
    who = one.member()
    with ThreadPoolExecutor(1) as pool, eng.begin() as hold:
        usage_days.lock_use(hold, org_id=one.id)
        late = pool.submit(box.push, one, {who: [module()]}) if call == "push" else pool.submit(
            box.forget, one, who)
        r = late.result(HANG_S)
    assert (r.status_code, r.json()) == (503, {"detail": "the usage record failed"})
    assert not one.held()


@pytest.mark.parametrize("call", ["push", "forget"])
def test_a_call_that_waited_too_long_commits_nothing(eng, box, monkeypatch, call):
    """The second forget comes 1 hour later, so no push may commit after it. The
    lock is held here for longer than the deadline."""
    from customer_console import usage_days

    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    before = (one.held(), one.totals(), one.active())
    monkeypatch.setattr(usage_days, "DEADLINE_S", 0.5)
    act_ = {"push": lambda: box.push(one, {who: [module("email")]}), "forget": lambda: box.forget(one, who)}[call]
    with ThreadPoolExecutor(1) as pool:
        with eng.begin() as hold:
            usage_days.lock_use(hold, org_id=one.id)
            late = pool.submit(act_)
            _waits(eng, 1, late.done)
            time.sleep(0.7)
        r = late.result(HANG_S)
    assert (r.status_code, r.json()) == (503, {"detail": "the usage record failed"})
    assert (one.held(), one.totals(), one.active()) == before
    assert act_().status_code == 200


def test_the_clock_starts_before_the_wait_for_a_connection(box, monkeypatch):
    from customer_console import main, usage_days

    one = box.org()
    who, real = one.member(), main.get_engine

    def slow():
        time.sleep(0.7)
        return real()

    monkeypatch.setattr(usage_days, "DEADLINE_S", 0.5)
    monkeypatch.setattr(main, "get_engine", slow)
    assert box.push(one, {who: [module()]}).status_code == 503 and not one.held()


def test_the_deadline_is_a_minute():
    from customer_console import usage_days

    assert usage_days.DEADLINE_S == 60


# ── The purge of a customer ────────────────────────────────────────────────


def _purge(client, one: Org):
    return client.post("/orgs/purge", headers=STAFF,
                       json={"org_slug": one.slug, "confirm": one.slug, "reason": "a test"})


def test_a_purge_deletes_the_named_rows_and_keeps_the_totals(client, eng, box):
    one, other = box.org(status="deleted"), box.org()
    for org in (one, other):
        box.push(org, {org.member(): [module()]})
        _not_measured(box, org)
    totals = (one.totals(), one.active())
    r = _purge(client, one)
    assert r.status_code == 200 and r.json()["deleted"]["usage_person_day"] == 1
    assert r.json()["deleted"]["usage_report"] == r.json()["deleted"]["usage_refused_day"] == 1
    assert (_refused_days(eng, one), _refused_days(eng, other)) == ([], [TODAY])
    assert not one.held() and other.held() and (one.totals(), one.active()) == totals
    assert any("usage_company_day" in k for k in r.json()["kept"])
    assert any("usage_company_active" in k for k in r.json()["kept"])


def test_a_push_in_flight_makes_the_purge_wait_and_leaves_no_row(client, eng, box, held_push):
    inside, go = held_push
    one = box.org(status="deleted")
    with ThreadPoolExecutor(2) as pool:
        push = pool.submit(box.push, one, {one.member(): [module()]})
        assert inside.wait(HANG_S)
        purge = pool.submit(_purge, client, one)
        _waits(eng, 1, purge.done)
        go.set()
        assert [f.result(HANG_S).status_code for f in (push, purge)] == [200, 200]
    assert not one.held()


def test_a_push_and_a_forget_that_wait_for_a_purge_get_404(client, eng, box):
    one = box.org(status="deleted")
    who = one.member()
    box.push(one, {who: [module()]})
    with ThreadPoolExecutor(3) as pool:
        with eng.begin() as hold:
            hold.execute(text("SELECT 1 FROM usage_person_day WHERE organization_id = :o FOR UPDATE"),
                         {"o": one.id})
            purge = pool.submit(_purge, client, one)
            _waits(eng, 1, purge.done)
            late = [pool.submit(box.push, one, {who: [module()]}), pool.submit(box.forget, one, who)]
            _waits(eng, 3, lambda: any(f.done() for f in late))
        assert purge.result(HANG_S).status_code == 200
        assert [f.result(HANG_S).status_code for f in late] == [404, 404]
    assert not one.held()


def test_a_race_of_a_purge_a_push_a_forget_and_the_sweep_makes_no_fault(client, eng, box):
    from customer_console import main

    rng = random.Random(3)
    with ThreadPoolExecutor(4) as pool:
        for _ in range(25):
            one = box.org(status="deleted")
            who = [one.member() for _ in range(4)]
            box.push(one, {w: [module(), module("email")] for w in who})
            _age(eng, one, TODAY - timedelta(days=500))
            box.push(one, {w: [module()] for w in who})
            jobs = [lambda o=one: _purge(client, o).status_code, main._sweep_usage_days_once,
                    lambda o=one, w=who: box.push(o, {x: [module("chat")] for x in reversed(w)}).status_code,
                    lambda o=one, w=who: box.forget(o, *w).status_code]
            rng.shuffle(jobs)
            said = [f.result(HANG_S) for f in [pool.submit(j) for j in jobs]]
            assert 500 not in said and 503 not in said
            assert not one.held()


# ── The 13 months ──────────────────────────────────────────────────────────


def _age(eng, one: Org, day: date) -> None:
    with eng.begin() as conn:
        for table in TABLES:
            conn.execute(text(f"UPDATE {table} SET day = :d WHERE organization_id = :o"),
                         {"d": day, "o": one.id})


def test_named_rows_go_after_13_months_with_no_push_and_the_flag_off(eng, box, monkeypatch):
    from customer_console import main, usage_days

    old, edge = box.org(), box.org()
    for one, day in ((old, date(2025, 11, 27)), (edge, date(2025, 11, 28))):
        box.push(one, {one.member(): [module(), act()]})
        _age(eng, one, day)
    monkeypatch.delenv("OPERATOR_USAGE")
    monkeypatch.setattr(usage_days, "SWEEP_BATCH", 1)
    assert main._sweep_usage_days_once() == 2
    assert not old.held() and len(old.totals()) == 2
    assert len(edge.held()) == 2


def test_the_sweep_never_waits_for_a_row_that_somebody_holds(eng, box):
    from customer_console import main

    one, two = box.org(), box.org()
    for org in (one, two):
        box.push(org, {org.member(): [module()]})
        _age(eng, org, TODAY - timedelta(days=500))
    with ThreadPoolExecutor(1) as pool, eng.begin() as hold:
        hold.execute(text("SELECT 1 FROM usage_person_day WHERE organization_id = :o FOR UPDATE"),
                     {"o": one.id})
        assert pool.submit(main._sweep_usage_days_once).result(HANG_S) == 1
    assert one.held() and not two.held()
    assert main._sweep_usage_days_once() == 1 and not one.held()


def test_the_sweep_takes_the_rows_of_a_customer_that_is_gone(eng, box):
    """No code deletes a row of ``organization``. A person with a shell can."""
    from customer_console import main

    one, gone = box.org(), str(uuid.uuid4())
    box.push(one, {one.member(): [module()]})
    kept = (one.held(), one.totals(), one.active())
    _not_measured(box, one)
    tables = (*TABLES, "usage_company_active", "usage_report", "usage_refused_day")
    with eng.begin() as conn:
        for table in tables:
            columns = ", ".join(conn.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name = :t "
                "AND column_name NOT IN ('id', 'organization_id')"), {"t": table}).scalars())
            conn.execute(text(f"INSERT INTO {table} (organization_id, {columns}) "
                              f"SELECT :gone, {columns} FROM {table} WHERE organization_id = :o"),
                         {"gone": gone, "o": one.id})
    main._sweep_usage_days_once()
    with eng.connect() as conn:
        for table in tables:
            assert not conn.execute(text(f"SELECT count(*) FROM {table} WHERE organization_id = :o"),
                                    {"o": gone}).scalar(), table
    assert (one.held(), one.totals(), one.active()) == kept


def test_the_console_runs_the_sweep_once_a_day(monkeypatch):
    import asyncio
    import inspect

    from customer_console import main

    naps: list[float] = []

    def broken():
        raise RuntimeError("no database")

    async def nap(seconds: float) -> None:
        naps.append(seconds)
        if len(naps) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(main, "_sweep_usage_days_once", broken)
    monkeypatch.setattr(main.asyncio, "sleep", nap)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main._usage_days_sweeper())
    assert naps == [86_400, 86_400]
    assert "_usage_days_sweeper()" in inspect.getsource(main._lifespan)


# ── The flag ───────────────────────────────────────────────────────────────


def test_off_a_push_stores_nothing_and_a_forget_still_deletes(client, box, monkeypatch):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    monkeypatch.setenv("OPERATOR_USAGE", "0")
    for org in (one, "co-nobody"):
        r = box.push(org, {who: [module("email")]})
        assert (r.status_code, r.json()) == (404, {"detail": "usage_off"})
    r = client.get(READ, headers=STAFF, params={"org_slug": one.slug})
    assert (r.status_code, r.json()) == (404, {"detail": "usage_off"})
    assert {x[3] for x in one.held()} == {"crm"}
    assert box.forget(one, who).status_code == 200 and not one.held()


def test_no_answer_and_no_log_line_holds_an_address(client, eng, box, caplog):
    caplog.set_level(logging.DEBUG)
    one = box.org()
    who = one.member()
    said = [box.push(one, {who: [module()], "stranger@x.example": [module()]}),
            box.push("co-nobody", {who: [module()]}), box.forget(one, who), box.forget("co-nobody", who),
            box.push(one, {who: [module()]}, TODAY + timedelta(days=1)),
            client.get(READ, headers=STAFF, params={"org_slug": one.slug})]
    assert all("@" not in r.text for r in said)
    ours = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith("sqlalchemy"))
    assert "@" not in ours


# ── The read for the tab ───────────────────────────────────────────────────


@pytest.fixture
def read(client):
    def get(one: Org, **params) -> dict:
        r = client.get(READ, headers=STAFF, params={"org_slug": one.slug, **params})
        assert r.status_code == 200, r.text
        return r.json()
    return get


def test_a_customer_with_no_push_has_no_figure_and_never_0(box, read):
    assert read(box.org()) == {
        "windowDays": 30, "tracking": "never", "since": None, "lastDay": None,
        "unmeasuredDays": None, "minutes": None,
        "active": [{"days": n, "people": None, "before": None, "unmeasured": None, "at_least": False} for n in (1, 7, 30)],
        "days": [], "modules": [], "acts": []}


def test_tracking_on_with_nobody_is_0_and_touches_no_total(box, read):
    one = box.org()
    assert box.push(one, {}).json() == {"dropped": []}
    got = read(one)
    assert (got["tracking"], got["since"], got["lastDay"]) == ("on", "2026-12-28", "2026-12-28")
    assert [f["people"] for f in got["active"]] == [0, 0, 0] and got["minutes"] == 0
    assert got["days"] == [{"day": "2026-12-28", "people": 0}] and got["unmeasuredDays"] == 0
    assert not one.held() and not one.totals() and not one.active()


def test_a_push_marks_only_its_own_day(eng, box, read):
    """The capture is off and the push is on. A late push of an old day is no sign
    that the box counts today."""
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]}, TODAY - timedelta(days=3))
    got = read(one)
    assert (got["since"], got["lastDay"], got["unmeasuredDays"]) == ("2026-12-25", "2026-12-25", 3)
    assert [d["people"] for d in got["days"]] == [1, None, None, None]
    with eng.begin() as conn:
        conn.execute(text("UPDATE usage_report SET last_at = now() - interval '27 hours' "
                          "WHERE organization_id = :o"), {"o": one.id})
    assert read(one)["tracking"] == "stopped"
    box.push(one, {who: [module("email")]}, TODAY - timedelta(days=9))
    got = read(one)
    assert (got["tracking"], got["lastDay"]) == ("stopped", "2026-12-25")
    assert got["active"][0] == {"days": 1, "people": None, "before": None, "unmeasured": 1, "at_least": False}


@pytest.mark.parametrize("back, word", [(0, "on"), (1, "on"), (2, "stopped")])
def test_a_new_report_of_an_old_day_is_not_on(box, read, back, word):
    """The box sends an old day again for a person with no membership, each hour."""
    one = box.org()
    box.push(one, {"stranger@x.example": [module()]}, TODAY - timedelta(days=back))
    assert read(one)["tracking"] == word


def _refused_days(eng, one: Org) -> list[date]:
    with eng.connect() as conn:
        return list(conn.execute(text("SELECT day FROM usage_refused_day WHERE organization_id = :o "
                                      "ORDER BY day"), {"o": one.id}).scalars())


def _not_measured(box, one, day=TODAY):
    return box._post(DAYS, {"org_slug": getattr(one, "slug", one), "day": day.isoformat(),
                            "people": [], "not_measured": True})


def test_a_day_that_is_not_measured_reads_as_null_and_never_0(box, read):
    """A quiet run marked today, and then the Console refused a batch of today."""
    one = box.org()
    box.report(one, range(3))
    for _ in range(2):
        r = _not_measured(box, one)
        assert (r.status_code, r.json()) == (200, {"dropped": []})
    got = read(one)
    assert (got["tracking"], got["lastDay"], got["unmeasuredDays"]) == ("on", "2026-12-27", 1)
    assert got["days"][-1] == {"day": "2026-12-28", "people": None} and len(got["days"]) == 3
    assert got["active"][0]["people"] is None
    box.push(one, {one.member(): [module()]})
    got = read(one)
    assert got["days"][-1]["people"] == 1 and got["unmeasuredDays"] == 0


@pytest.mark.parametrize("later", ["report", "dropped", "staff", "cleared"])
def test_a_push_that_stores_nobody_leaves_a_refused_day_null(eng, box, read, later):
    """The Console answers 200 and stores nobody. The day stays refused for ever."""
    one = box.org()
    box.report(one, range(3))
    yesterday = TODAY - timedelta(days=1)
    who = one.member()
    if later == "cleared":
        box.push(one, {who: [module()]}, yesterday)
    if later == "staff":
        staff(eng, who)
    assert _not_measured(box, one, yesterday).status_code == 200
    use = {"report": {}, "dropped": {"stranger@x.example": [module()]},
           "staff": {who: [module()]}, "cleared": {who: []}}[later]
    for _ in range(2):
        assert box.push(one, use, yesterday).status_code == 200
        assert [d["people"] for d in read(one)["days"]] == [0, None, 0]
    box.push(one, {one.member(): [module()]}, yesterday)
    assert [d["people"] for d in read(one)["days"]] == [0, 1, 0]


def test_a_person_who_becomes_staff_empties_an_old_refused_day_to_null(eng, box, read):
    """Of the customer of the push only."""
    one, other = box.org(), box.org()
    old = TODAY - timedelta(days=2)
    who = one.member()
    for org in (one, other):
        box.report(org, range(4))
        _not_measured(box, org, old)
    box.push(one, {who: [module()]}, old)
    box.push(other, {other.member(): [module()]}, old)
    staff(eng, who)
    box.report(one, range(1))
    assert [d["people"] for d in read(one)["days"]] == [0, None, 0, 0]
    assert [d["people"] for d in read(other)["days"]] == [0, 1, 0, 0]


def test_a_day_with_an_accepted_person_stays_measured(box, read):
    """Also when that person was forgotten, because the totals of the day stay."""
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    before = (one.held(), one.totals(), one.active())
    assert _not_measured(box, one).status_code == 200
    assert read(one)["days"] == [{"day": "2026-12-28", "people": 1}]
    assert (one.held(), one.totals(), one.active()) == before
    box.forget(one, who)
    _not_measured(box, one)
    assert read(one)["days"] == [{"day": "2026-12-28", "people": 1}]


def test_only_the_box_of_a_customer_takes_a_mark_away(client, eng, box, read):
    one = box.org()
    box.report(one, range(1))
    for r in (_not_measured(Box(client, eng), one), _not_measured(box, "co-nobody")):
        assert (r.status_code, r.json()) == (404, {"detail": "no such organization"})
    assert read(one)["days"] == [{"day": "2026-12-28", "people": 0}]


def test_tracking_off_for_10_days_does_not_read_as_0(eng, box, read, monkeypatch):
    """On for 6 days, off for 10 days, and on again for 5 days."""
    from customer_console import usage_days

    one = box.org()
    who, on = one.member(), [*range(20, 14, -1), *range(4, -1, -1)]
    for back in on:
        day = TODAY - timedelta(days=back)
        monkeypatch.setattr(usage_days, "today", lambda d=day: d)
        box.push(one, {who: [module()]} if back in (18, 3) else {}, day)
    got = read(one)
    by_day = {(TODAY - date.fromisoformat(d["day"])).days: d["people"] for d in got["days"]}
    assert by_day == {n: None if 4 < n < 15 else int(n in (18, 3)) for n in range(21)}
    assert (got["tracking"], got["unmeasuredDays"]) == ("on", 10)
    assert got["active"] == [{"days": 1, "people": 0, "before": 0, "unmeasured": 0, "at_least": False}, {"days": 7, "people": 1, "before": None, "unmeasured": 2, "at_least": False},
                             {"days": 30, "people": 1, "before": None, "unmeasured": 10, "at_least": False}]
    assert read(one, days=5)["unmeasuredDays"] == 0


def test_tracking_that_stopped_says_so_and_its_new_days_are_not_0(eng, box, read, monkeypatch):
    from customer_console import usage_days

    one = box.org()
    box.push(one, {one.member(): [module()]})
    for hours, word in ((25, "on"), (27, "stopped")):
        with eng.begin() as conn:
            conn.execute(text("UPDATE usage_report SET last_at = now() - make_interval(hours => :h) "
                              "WHERE organization_id = :o"), {"h": hours, "o": one.id})
        assert read(one)["tracking"] == word
    monkeypatch.setattr(usage_days, "today", lambda: TODAY + timedelta(days=8))
    got = read(one)
    assert [f["people"] for f in got["active"]] == [None, None, 1]
    assert [d["people"] for d in got["days"]] == [1] + [None] * 8 and got["unmeasuredDays"] == 8
    late = read(one, days=3)
    assert (late["minutes"], late["modules"], late["unmeasuredDays"]) == (None, [], 3)


def test_the_active_people_and_the_period_before(box, read):
    one = box.org()
    a, b, c = one.member(), one.member(), one.member()
    for back, who in ((0, [a]), (1, [a, b]), (8, [b]), (20, [c]), (35, [a, c])):
        box.push(one, {p: [module()] for p in who}, TODAY - timedelta(days=back))
    box.report(one, range(36))
    got = read(one)
    assert (got["tracking"], got["unmeasuredDays"]) == ("on", 0)
    # The 30 days before start before the first report, so they are not known.
    assert got["active"] == [{"days": 1, "people": 1, "before": 2, "unmeasured": 0, "at_least": False}, {"days": 7, "people": 2, "before": 1, "unmeasured": 0, "at_least": False},
                             {"days": 30, "people": 3, "before": None, "unmeasured": 0, "at_least": False}]
    assert (got["since"], got["lastDay"]) == ("2026-11-23", "2026-12-28")
    assert len(got["days"]) == 30 and got["days"][-1] == {"day": "2026-12-28", "people": 1}
    assert {d["day"]: d["people"] for d in got["days"] if d["people"]} == {
        "2026-12-28": 1, "2026-12-27": 2, "2026-12-20": 1, "2026-12-08": 1}


def test_the_30_days_before_are_known_when_the_record_is_old_enough(eng, box, read):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]}, TODAY - timedelta(days=35))
    assert read(one)["active"][2]["before"] is None
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO usage_report SELECT :o, CAST(:d AS date) - i, now() "
                          "FROM generate_series(0, 59) i ON CONFLICT DO NOTHING"),
                     {"o": one.id, "d": TODAY})
    assert read(one)["active"][2] == {"days": 30, "people": 0, "before": 1, "unmeasured": 0, "at_least": False}


def test_the_modules_and_the_acts_of_a_period(box, read):
    one = box.org()
    a, b = one.member(), one.member()
    box.push(one, {a: [module("crm", 2, 30), module("custom-app", 1, 5, APP), module("custom-app", 1, 5)],
                   b: [module("crm", 1, 20), act("app_made", 2, APP), act("app_made")]})
    box.push(one, {a: [module("crm", 1, 40)]}, TODAY - timedelta(days=2))
    box.push(one, {a: [module("email", 9, 99)]}, TODAY - timedelta(days=20))
    got = read(one, days=7)
    assert got["windowDays"] == 7 and got["minutes"] == 100
    assert got["modules"] == [
        {"module": "crm", "people": 2, "minutes": 90, "visits": 4, "share": 0.9, "at_least": False},
        {"module": "custom-app", "people": 1, "minutes": 10, "visits": 2, "share": 0.1, "at_least": False}]
    assert got["acts"] == [{"act": "app_made", "people": 1, "count": 3, "at_least": False}]
    old = read(one, **{"from": "2026-12-01", "to": "2026-12-10"})
    assert [m["module"] for m in old["modules"]] == ["email"] and old["windowDays"] == 10
    assert [(d["day"], d["people"]) for d in old["days"]] == [
        ("2026-12-08", 1), ("2026-12-09", None), ("2026-12-10", None)]
    assert old["unmeasuredDays"] == 2
    assert old["active"] == got["active"], "the three figures always end today"


def test_minutes_of_0_give_no_share(box, read):
    one = box.org()
    box.push(one, {one.member(): [module("crm", 1, 0)]})
    got = read(one)
    assert got["minutes"] == 0 and got["modules"][0]["share"] is None


def test_a_forgotten_person_leaves_no_module_with_0_people(box, read):
    one = box.org()
    who = one.member()
    box.push(one, {who: [module()]})
    before = read(one)
    box.forget(one, who)
    after = read(one)
    assert before["modules"][0].pop("at_least") is False
    assert after["modules"][0].pop("at_least") is True
    assert after == before


def test_the_people_of_a_module_are_not_known_before_13_months(eng, box, read):
    one = box.org()
    box.push(one, {one.member(): [module()]})
    _age(eng, one, date(2025, 3, 3))
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO usage_report VALUES (:o, '2025-03-03', now())"), {"o": one.id})
    got = read(one, **{"from": "2025-01-01", "to": "2025-12-01"})
    assert got["modules"] == [{"module": "crm", "people": None, "minutes": 5, "visits": 1, "share": 1.0,
                               "at_least": False}]


def test_a_clean_start_counts_from_its_day_and_keeps_the_rows(eng, box):
    """``begins`` is the one argument that task 7048 sets from ``counts_from``."""
    from customer_console import usage_days

    one = box.org()
    a, b = one.member(), one.member()
    box.push(one, {a: [module("email")]}, TODAY - timedelta(days=5))
    box.push(one, {b: [module()]}, TODAY - timedelta(days=2))
    box.report(one, range(6))
    args = {"org_id": one.id, "first": TODAY - timedelta(days=29), "last": TODAY}
    with eng.begin() as conn:
        cut = usage_days.active_use(conn, **args, begins=TODAY - timedelta(days=3))
        later = usage_days.active_use(conn, **args, begins=TODAY + timedelta(days=1))
        whole = usage_days.active_use(conn, **args)
    assert cut["since"] == TODAY - timedelta(days=3) and [d["people"] for d in cut["days"]] == [0, 1, 0, 0]
    assert [f["people"] for f in cut["active"]] == [0, 1, 1]
    assert [f["before"] for f in cut["active"]] == [0, None, None]
    assert [m["module"] for m in cut["modules"]] == ["crm"]
    assert [f["people"] for f in later["active"]] == [None] * 3 and later["days"] == []
    assert [f["people"] for f in whole["active"]] == [0, 2, 2] and len(one.held()) == 2


def _start(eng, one: Org, back: int) -> None:
    """The clean start of a customer (migration 052): 00:00 in India of a day."""
    with eng.begin() as conn:
        conn.execute(text("UPDATE organization SET counts_from = CAST(CAST(:d AS date) AS timestamp) "
                          "AT TIME ZONE 'Asia/Kolkata' WHERE id = :o"),
                     {"d": TODAY - timedelta(days=back), "o": one.id})


def test_no_day_before_the_start_date_shows_until_older_is_asked(eng, box, read):
    """14 days with a report. Before the start: one person, one module, one act."""
    one = box.org()
    old, new = one.member(), one.member()
    box.report(one, range(14))
    box.push(one, {old: [module("email", 1, 40), act("app_made")]}, TODAY - timedelta(days=9))
    box.push(one, {old: [module("email", 1, 40)]}, TODAY - timedelta(days=4))
    box.push(one, {new: [module("crm", 2, 5)]}, TODAY - timedelta(days=3))
    whole = read(one)
    assert whole["active"] == [{"days": 1, "people": 0, "before": 0, "unmeasured": 0, "at_least": False}, {"days": 7, "people": 2, "before": 1, "unmeasured": 0, "at_least": False},
                               {"days": 30, "people": 2, "before": None, "unmeasured": 0, "at_least": False}]
    _start(eng, one, 3)
    got = read(one)
    assert (got["since"], got["lastDay"], got["unmeasuredDays"]) == ("2026-12-25", "2026-12-28", 0)
    # The start is in the middle of the 7 days. The first day counts too.
    assert got["active"] == [{"days": 1, "people": 0, "before": 0, "unmeasured": 0, "at_least": False}, {"days": 7, "people": 1, "before": None, "unmeasured": 0, "at_least": False},
                             {"days": 30, "people": 1, "before": None, "unmeasured": 0, "at_least": False}]
    assert [(d["day"], d["people"]) for d in got["days"]] == [
        ("2026-12-25", 1), ("2026-12-26", 0), ("2026-12-27", 0), ("2026-12-28", 0)]
    assert got["modules"] == [{"module": "crm", "people": 1, "minutes": 5, "visits": 2, "share": 1.0, "at_least": False}]
    assert (got["minutes"], got["acts"], got["tracking"]) == (5, [], "on")
    past = read(one, **{"from": "2026-12-15", "to": "2026-12-20"})
    assert (past["days"], past["modules"], past["acts"], past["minutes"]) == ([], [], [], None)
    assert read(one, older=True) == whole


def test_each_window_says_how_many_of_its_days_have_no_report(eng, box, read):
    """A report for long ago, none for 20 days, and then one each day again."""
    one = box.org()
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO usage_report SELECT :o, CAST(:d AS date) - i, now() "
                          "FROM generate_series(0, 45) i WHERE i NOT BETWEEN 8 AND 27"),
                     {"o": one.id, "d": TODAY})

    def missing(**params) -> list:
        return [f["unmeasured"] for f in read(one, **params)["active"]]

    assert missing() == [0, 0, 20]
    # The windows end today for each period, and the period changes nothing.
    assert missing(days=7) == [0, 0, 20]
    # The start date is in the gap. The first day with a report after it counts.
    _start(eng, one, 10)
    assert missing() == [0, 0, 0] and missing(older=True) == [0, 0, 20]
    # The start date is before the gap, and inside the 30 days.
    _start(eng, one, 28)
    assert missing() == [0, 0, 20]
    # Today has no report yet.
    with eng.begin() as conn:
        conn.execute(text("DELETE FROM usage_report WHERE organization_id = :o AND day = :d"),
                     {"o": one.id, "d": TODAY})
    got = read(one)["active"]
    assert [f["unmeasured"] for f in got] == [1, 1, 21] and got[0]["people"] is None


@pytest.mark.parametrize("leaves", ["forget", "staff"])
def test_a_start_date_and_a_person_who_leaves_give_no_false_0(eng, box, read, leaves):
    """A window that the start date cuts counts the named rows, and those go. The
    totals keep the person, so no window says fewer people than its busiest day."""
    one = box.org()
    two = [one.member(), one.member()]
    before = one.member()
    box.report(one, range(20))
    box.push(one, {who: [module()] for who in [*two, before]}, TODAY - timedelta(days=4))
    box.push(one, {who: [module()] for who in two})
    _start(eng, one, 3)
    if leaves == "forget":
        assert box.forget(one, *two).status_code == 200
    else:
        for who in two:
            staff(eng, who)
    # 2 and never 3: the busier day before the start date does not count.
    assert [f["people"] for f in read(one)["active"]] == [2, 2, 2]


def test_after_a_forget_30_days_are_never_under_7_days(eng, box, read):
    """7 days are whole and 30 days are cut. Two people, each on a day of their own."""
    one = box.org()
    two = [one.member(), one.member()]
    box.report(one, range(12))
    for back, who in enumerate(two, start=1):
        box.push(one, {who: [module()]}, TODAY - timedelta(days=back))
    _start(eng, one, 10)
    assert [f["people"] for f in read(one)["active"]] == [0, 2, 2]
    assert box.forget(one, *two).status_code == 200
    assert [f["people"] for f in read(one)["active"]] == [0, 2, 2]


def _at_least(got: dict) -> tuple[list, dict, dict]:
    return ([f["at_least"] for f in got["active"]],
            {m["module"]: m["at_least"] for m in got["modules"]},
            {a["act"]: a["at_least"] for a in got["acts"]})


@pytest.mark.parametrize(("event", "back", "low"), [
    ("forget", 1, True), ("forget", 5, False), ("staff", 1, False), ("drop", 1, False),
    ("none", 1, False),
])
def test_a_count_says_when_a_deleted_person_can_be_missing(eng, box, read, event, back, low):
    """The start date cuts the windows of 7 and 30 days at 3 days ago. The window of 1
    day is whole. A person who used other keys only changes nothing for the crm."""
    one = box.org()
    stays, goes, other = one.member(), one.member(), one.member()
    box.report(one, range(10))
    day = TODAY - timedelta(days=back)
    box.push(one, {stays: [module(), act()], goes: [module(), act()],
                   other: [module("tasks"), act("workflow_made")]}, day)
    box.push(one, {stays: [module(), module("tasks"), act(), act("workflow_made")]})
    _start(eng, one, 3)
    if event == "forget":
        assert box.forget(one, goes).status_code == 200
    elif event == "staff":
        staff(eng, goes)
    elif event == "drop":
        one.leave(goes)
        assert box.push(one, {goes: [module()]}, day).json() == {"dropped": [0]}
    period = {"from": (TODAY - timedelta(days=3)).isoformat(), "to": TODAY.isoformat()}
    assert _at_least(read(one, **period)) == (
        [False, low, low], {"crm": low, "tasks": False}, {"app_made": low, "workflow_made": False})
    # With the older records no window is cut, and the period holds the forget.
    windows, modules, acts = _at_least(read(one, older=True))
    gone = event == "forget"
    assert windows == [False] * 3
    assert modules == {"crm": gone, "tasks": False}
    assert acts == {"app_made": gone, "workflow_made": False}


@pytest.mark.parametrize(("back", "low", "here"), [
    # The windows of 1, 7 and 30 days, and the period of 7 days.
    (0, [True, True, True], True), (3, [False, True, True], True),
    (10, [False, False, True], False), (34, [False, False, False], False),
])
def test_a_refused_day_makes_each_count_of_it_at_least(box, read, back, low, here):
    """The Console refused somebody on a day, so that person is in no total. The totals
    equal the named rows, and still a person is missing."""
    one, other = box.org(), box.org()
    who = one.member()
    box.report(one, range(12))
    box.push(one, {who: [module(), act()]})
    box.push(other, {other.member(): [module(), act()]})
    _not_measured(box, one, TODAY - timedelta(days=back))
    windows, modules, acts = _at_least(read(one, days=7))
    assert (windows, modules, acts) == (low, {"crm": here}, {"app_made": here})
    assert _at_least(read(other)) == ([False] * 3, {"crm": False}, {"app_made": False})


def test_a_refused_day_before_the_start_date_counts_only_with_the_older_records(eng, box, read):
    one = box.org()
    who = one.member()
    box.report(one, range(12))
    box.push(one, {who: [module()]})
    _not_measured(box, one, TODAY - timedelta(days=5))
    _start(eng, one, 3)
    assert _at_least(read(one)) == ([False] * 3, {"crm": False}, {})
    assert _at_least(read(one, older=True)) == ([False, True, True], {"crm": True}, {})


def test_two_apps_of_one_person_do_not_hide_a_deleted_person(box, read):
    """A key with an app has one row for each app, so the rows are not the people."""
    one = box.org()
    stays, goes = one.member(), one.member()
    two = [module("custom-app", app=APP), module("custom-app", app=str(uuid.UUID(int=8))),
           act("app_shared", app=APP), act("app_shared")]
    box.push(one, {stays: two, goes: two})
    for low in (False, True):
        _windows, modules, acts = _at_least(read(one))
        assert (modules, acts) == ({"custom-app": low}, {"app_shared": low})
        box.forget(one, goes)


def test_a_day_before_the_named_rows_has_no_count_and_no_at_least(eng, box, read):
    """The sweep deleted the rows, and that is no forget."""
    from customer_console import main

    one = box.org()
    box.push(one, {one.member(): [module()]})
    _not_measured(box, one)
    old = date(2025, 3, 3)
    _age(eng, one, old)
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO usage_report VALUES (:o, :d, now())"), {"o": one.id, "d": old})
        conn.execute(text("UPDATE usage_refused_day SET day = :d WHERE organization_id = :o"),
                     {"o": one.id, "d": old})
    main._sweep_usage_days_once()
    [got] = read(one, **{"from": "2025-01-01", "to": "2025-12-01"})["modules"]
    assert not one.held() and (got["people"], got["at_least"]) == (None, False)


def test_a_start_date_of_tomorrow_gives_no_false_0(eng, box, read):
    """The operator can choose tomorrow. The box still reports, so ``tracking`` says
    ``on``. Nothing counts yet, so each figure is unknown. ``never`` would say that
    this customer has no tracking."""
    one = box.org()
    box.push(one, {one.member(): [module(), act()]})
    whole = read(one)
    _start(eng, one, -1)
    assert read(one) == {
        "windowDays": 30, "tracking": "on", "since": None, "lastDay": None, "unmeasuredDays": None,
        "minutes": None, "active": [{"days": n, "people": None, "before": None, "unmeasured": None, "at_least": False} for n in (1, 7, 30)],
        "days": [], "modules": [], "acts": []}
    assert read(one, older=True) == whole and whole["active"][0]["people"] == 1


def test_the_read_holds_no_person_and_no_other_customer(eng, box, read):
    one, other = box.org(), box.org()
    who = one.member()
    box.push(one, {who: [module("custom-app", 1, 1, APP)]})
    box.push(other, {other.member(): [module("email")]})
    got = read(one)
    said = json.dumps(got)
    with eng.begin() as conn:
        identity = conn.execute(text("SELECT CAST(id AS text) FROM user_identity WHERE email = :e"),
                                {"e": who}).scalar_one()
    for word in ("@", who, identity, APP, one.id, "email"):
        assert word not in said
    assert set(got) == {"windowDays", "tracking", "unmeasuredDays", "since", "lastDay", "active", "days", "minutes", "modules", "acts"}


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_usage_days_r8.py" in r8_lists.must_run()
