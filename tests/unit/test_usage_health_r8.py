"""What the health push writes, and what our staff read. USG-6 (task 7054).

Spec: ``project-docs/specs/operator_usage_analytics.md`` §4.4 and §7.1.

R8: each rule runs on a real Postgres, in a database that this module makes and drops.
The failure modes:

  1. **A total holds a day with fewer than 5 people.**
  2. **A kind that nobody measured reads as 0.**
  3. **The same push counts twice**, or a box writes for a customer of another box.
  4. **The totals stay after the purge of the customer.**
"""
from __future__ import annotations

import os
import pathlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest

pytest.importorskip("fastapi")
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import ladder
from tests.unit.test_usage_days_r8 import (  # noqa: F401  (four are fixtures)
    HANG_S,
    STAFF,
    TODAY,
    Box,
    _age,
    _purge,
    _scratch_db,
    _waits,
    box,
    client,
    eng,
    module,
    staff,
)

pytestmark = pytest.mark.skipif(
    not os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip(),
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

DOOR, READ = "/registry/usage/health", "/admin/usage/health"
ALL = ("answer", "error", "vote", "input", "record")
TABLES = ("usage_health_day", "usage_health_report")
#: The last full day, which is the last day of each window.
YESTERDAY = TODAY - timedelta(days=1)


def total(kind, key, count, makers=None, **more):
    return {"kind": kind, "key": key, "count": count, "makers": makers, **more}


def push(box, org, *rows, measured=ALL, back=0):  # noqa: F811
    return box._post(DOOR, {
        "org_slug": getattr(org, "slug", org), "day": (YESTERDAY - timedelta(days=back)).isoformat(),
        "measured": list(measured), "rows": list(rows)})


def read(client, org, days=30, **more):  # noqa: F811
    r = client.get(READ, params={"org_slug": org.slug, "days": days, **more}, headers=STAFF)
    assert r.status_code == 200, r.text
    return {k["kind"]: k for k in r.json()["kinds"]}


def counts(kind):
    return {(r["key"], r["module"]): r["count"] for r in kind["rows"]}


def stored(eng, org):  # noqa: F811
    with eng.connect() as conn:
        return [conn.execute(text(f"SELECT count(*) FROM {t} WHERE organization_id = :o"),
                             {"o": org.id}).scalar() for t in TABLES]


def test_the_migration_replays_and_keeps_the_rows(eng, box):  # noqa: F811
    one = box.org()
    push(box, one, total("vote", "up", 9, 6))
    before = stored(eng, one)
    [path] = [p for p in ladder() if p.endswith("_usage_health.sql")]
    with eng.begin() as conn:
        conn.exec_driver_sql(pathlib.Path(path).read_text(encoding="utf-8"))
    assert before == [1, 5] == stored(eng, one)


@pytest.mark.parametrize("values", [
    "'leak', 'up', NULL, NULL, 9, 6", "'vote', 'Ada Smith', NULL, NULL, 9, 6",
    "'vote', 'up', 'crm', NULL, 9, 6", "'vote', 'up', NULL, 'Sales', 9, 6",
    "'vote', 'up', NULL, NULL, 9, NULL", "'answer', 'ok', 'crm', NULL, 9, 6",
    "'vote', 'up', NULL, NULL, 5, 6", "'vote', 'up', NULL, NULL, -1, NULL"])
def test_the_table_refuses_a_row_outside_the_shape(eng, box, values):  # noqa: F811
    with eng.connect() as conn, pytest.raises(IntegrityError):
        conn.execute(text(
            "INSERT INTO usage_health_day (organization_id, day, kind, key, module, department, count, makers) "
            f"VALUES (:o, :d, {values})"), {"o": box.org().id, "d": TODAY})


def test_a_kind_that_nobody_measured_is_null_and_never_0(client, box):  # noqa: F811
    one = box.org()
    assert all(k["rows"] is None and k["measured"] == 0
               for name, k in read(client, one).items() if name != "voice")
    assert push(box, one, measured=["vote"]).json() == {"stored": True}
    found = read(client, one)
    assert found["vote"]["measured"] == 1
    assert counts(found["vote"]) == {("up", None): 0, ("down", None): 0}
    assert all(found[k]["rows"] is None for k in ALL if k != "vote")


def test_the_totals_equal_a_sum_of_the_days(client, box):  # noqa: F811
    one, other = box.org(), box.org()
    push(box, one, total("answer", "failed", 2, module="crm"), total("answer", "failed", 1),
         total("answer", "ok", 40, module="crm"), total("error", "studio", 3),
         total("record", "task", 10, 6))
    push(box, one, total("answer", "failed", 5, module="crm"), total("record", "task", 7, 5), back=3)
    push(box, one, total("answer", "failed", 100, module="crm"), back=20)
    push(box, other, total("error", "studio", 1000))
    week = read(client, one, 7)
    assert counts(week["answer"]) == {
        ("ok", "crm"): 40, ("failed", "crm"): 7, ("ok", None): 0, ("failed", None): 1}
    assert counts(week["record"])[("task", None)] == 17
    assert counts(week["error"])[("studio", None)] == 3
    assert week["answer"]["measured"] == 2
    assert counts(read(client, one, 30)["answer"])[("failed", "crm")] == 107


@pytest.mark.parametrize("makers, shown", [(1, None), (4, None), (5, 9), (6, 9)])
@pytest.mark.parametrize("kind, key", [("vote", "down"), ("input", "typed"), ("record", "task")])
def test_a_total_of_fewer_than_5_people_does_not_show(client, box, kind, key, makers, shown):  # noqa: F811
    one = box.org()
    push(box, one, total(kind, key, 9, makers))
    found = read(client, one)
    assert counts(found[kind])[(key, None)] == shown
    assert "makers" not in str(found)


def test_one_person_on_many_days_is_never_five_people(client, box):  # noqa: F811
    one = box.org()
    for back in range(7):
        push(box, one, total("record", "task", 3, 1), back=back)
    assert counts(read(client, one, 7)["record"])[("task", None)] is None


def test_a_small_day_is_in_no_total(client, eng, box):  # noqa: F811
    one = box.org()
    push(box, one, total("record", "task", 10, 6))
    push(box, one, total("record", "task", 40, 1), back=10)
    task = lambda days: next(  # noqa: E731
        r for r in read(client, one, days)["record"]["rows"] if r["key"] == "task")
    assert task(7) == {"key": "task", "module": None, "count": 10, "partial": False}
    assert task(30) == {"key": "task", "module": None, "count": 10, "partial": True}
    people = [f"p{i}@customer.example" for i in range(5)]
    clips(eng, one, *people)
    clips(eng, one, people[0], back=10)
    assert read(client, one)["voice"]["rows"][0] == {
        "key": "voice_clips", "module": None, "count": 5, "partial": True}


def test_today_shows_only_tomorrow(client, eng, box):  # noqa: F811
    one, people = box.org(), [f"p{i}@customer.example" for i in range(5)]
    push(box, one, total("vote", "up", 9, 6), back=-1)
    clips(eng, one, *people, back=-1)
    found = read(client, one)
    assert found["vote"]["rows"] is None and found["voice"]["rows"] is None


def test_the_same_push_twice_counts_once_and_a_new_one_replaces_the_day(client, eng, box):  # noqa: F811
    one = box.org()
    for _ in range(2):
        push(box, one, total("vote", "up", 9, 6), total("error", "chat", 4))
    assert counts(read(client, one)["vote"])[("up", None)] == 9
    push(box, one, total("vote", "up", 8, 6), measured=["vote"])
    found = read(client, one)
    assert counts(found["vote"])[("up", None)] == 8
    # A kind that this push did not measure keeps its rows.
    assert counts(found["error"])[("chat", None)] == 4
    push(box, one, measured=["vote", "error"])
    found = read(client, one)
    assert counts(found["vote"])[("up", None)] == 0 == counts(found["error"])[("chat", None)]
    assert stored(eng, one) == [0, 5]


def test_a_box_writes_only_its_own_customers(client, eng, box):  # noqa: F811
    theirs = Box(client, eng).org()
    for org in (theirs, "no-such-customer"):
        r = push(box, org, total("vote", "up", 9, 6))
        assert (r.status_code, r.json()["detail"]) == (404, "no such organization")
    assert stored(eng, theirs) == [0, 0]
    assert client.post(DOOR, json={}, headers=STAFF).status_code in (401, 403)


def test_a_clean_start_hides_the_days_before_it(client, eng, box):  # noqa: F811
    one = box.org()
    push(box, one, total("error", "chat", 4), back=5)
    push(box, one, total("error", "chat", 1))
    with eng.begin() as conn:
        conn.execute(text(
            "UPDATE organization SET counts_from = CAST(:d AS date)::timestamp AT TIME ZONE 'Asia/Kolkata' "
            "WHERE id = :o"), {"d": TODAY - timedelta(days=2), "o": one.id})
    assert counts(read(client, one)["error"])[("chat", None)] == 1
    assert counts(read(client, one, older=True)["error"])[("chat", None)] == 5


def clips(eng, org, *emails, proven=True, agent="chat.voice", refused=None, back=0, at="12:00"):  # noqa: F811
    with eng.begin() as conn:
        for email in emails:
            conn.execute(text(
                "INSERT INTO usage_event (request_id, organization_id, user_email, agent, module_slug, member_proven, "
                "refusal_reason, created_at) VALUES (:q, :o, :e, :a, 'chat', :p, :r, "
                "(CAST(:d AS date) + CAST(:t AS time)) AT TIME ZONE 'Asia/Kolkata')"),
                {"q": uuid.uuid4().hex, "o": org.id, "e": email, "a": agent, "p": proven, "r": refused,
                 "d": YESTERDAY - timedelta(days=back), "t": at})


def test_the_voice_clips_need_no_push_and_leave_our_staff_out(client, eng, box):  # noqa: F811
    one, us, left = box.org(), "helper@staff.example", "left@staff.example"
    people = [f"p{i}@customer.example" for i in range(5)]
    staff(eng, us)
    staff(eng, left, "suspended")
    clips(eng, one, *people[:4], people[0].upper(), us, left)
    clips(eng, one, people[4], proven=False)
    voice = lambda: read(client, one)["voice"]["rows"]  # noqa: E731
    assert voice() == [{"key": "voice_clips", "module": None, "count": None, "partial": True}]
    clips(eng, one, people[4])
    assert voice()[0]["count"] == 6
    clips(eng, one, *people, agent="chat.direct")
    clips(eng, one, *people, refused="insufficient_credits")
    clips(eng, one, *people, back=31)
    clips(eng, box.org(), *people)
    assert voice()[0]["count"] == 6


def test_voice_is_measured_only_with_a_clip_and_a_proof(client, eng, box):  # noqa: F811
    one = box.org()
    assert read(client, one)["voice"] == {"kind": "voice", "measured": 0, "rows": None}
    clips(eng, one, "p@customer.example", back=60)
    assert read(client, one)["voice"] == {"kind": "voice", "measured": 30, "rows": [
        {"key": "voice_clips", "module": None, "count": 0, "partial": False}]}
    # The days before the first clip are not measured, and a very old clip says nothing.
    assert read(client, one, 90)["voice"]["measured"] == 61
    old = box.org()
    clips(eng, old, "p@customer.example", back=90)
    assert read(client, old, 90)["voice"]["rows"] is None
    # A customer whose calls never had a proof, up to the last full day.
    two = box.org()
    clips(eng, two, "p@customer.example", proven=None)
    assert read(client, two)["voice"] == {"kind": "voice", "measured": 0, "rows": None}


def test_the_voice_day_is_an_india_day(client, eng, box):  # noqa: F811
    one, people = box.org(), [f"p{i}@customer.example" for i in range(5)]
    clips(eng, one, *people, at="00:00")
    clips(eng, one, *people, at="23:59:59.999")
    clips(eng, one, *people, back=6, at="00:00")
    clips(eng, one, *people, back=7, at="23:59:59.999")
    # Three clips each, so that a wrong midnight cannot lose and win the same number.
    clips(eng, one, *people * 3, back=-1, at="00:00")
    assert read(client, one, 7)["voice"]["rows"][0]["count"] == 15


def test_the_people_of_a_voice_day_are_those_of_an_india_day(client, eng, box):  # noqa: F811
    """These are two days in UTC, with 3 people and 2 people."""
    one = box.org()
    clips(eng, one, *(f"p{i}@customer.example" for i in range(3)), at="01:00")
    clips(eng, one, *(f"p{i}@customer.example" for i in range(3, 5)), at="12:00")
    [row] = read(client, one)["voice"]["rows"]
    assert (row["count"], row["partial"]) == (5, False)


@pytest.mark.parametrize("back, at, measured", [(2, "01:00", 3), (89, "00:00", 90)])
def test_the_voice_days_start_at_the_first_clip_of_90_days(client, eng, box, back, at, measured):  # noqa: F811
    """01:00 in India is the day before in UTC."""
    one = box.org()
    clips(eng, one, *(f"p{i}@customer.example" for i in range(5)), back=back, at=at)
    voice = read(client, one, 90)["voice"]
    assert (voice["measured"], voice["rows"][0]["count"]) == (measured, 5)


def test_a_customer_with_no_clip_has_no_voice_and_no_zero(client, eng, box):  # noqa: F811
    one = box.org()
    clips(eng, one, *(f"p{i}@customer.example" for i in range(5)), agent="chat.direct")
    assert read(client, one)["voice"] == {"kind": "voice", "measured": 0, "rows": None}


def test_voice_starts_at_the_first_day_with_a_proof(client, eng, box):  # noqa: F811
    one, people = box.org(), [f"p{i}@customer.example" for i in range(5)]
    clips(eng, one, "p@customer.example", proven=None, back=3)
    for back in (3, 2, 1):
        clips(eng, one, *people, back=back, at="13:00")
    voice = read(client, one)["voice"]
    assert (voice["measured"], voice["rows"][0]["count"]) == (3, 10)


def test_eight_pushes_at_once_leave_the_rows_of_one(eng, box):  # noqa: F811
    one, start = box.org(), threading.Barrier(8)

    def go(n):
        start.wait(HANG_S)
        return push(box, one, total("vote", "up", n * 10, 6), total("record", "task", n * 10, 6)).status_code

    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(go, range(1, 9))) == [200] * 8
    with eng.connect() as conn:
        left = conn.execute(text("SELECT count FROM usage_health_day WHERE organization_id = :o"),
                            {"o": one.id}).scalars().all()
    assert len(left) == 2 and left[0] == left[1]


def test_a_push_that_waits_for_a_purge_gets_404(client, eng, box):  # noqa: F811
    one = box.org(status="deleted")
    push(box, one, total("vote", "up", 9, 6))
    with ThreadPoolExecutor(2) as pool:
        with eng.begin() as hold:
            hold.execute(text("SELECT 1 FROM usage_health_day WHERE organization_id = :o FOR UPDATE"),
                         {"o": one.id})
            purge = pool.submit(_purge, client, one)
            _waits(eng, 1, purge.done)
            late = pool.submit(push, box, one, total("vote", "up", 8, 6))
            _waits(eng, 2, late.done)
        assert (purge.result(HANG_S).status_code, late.result(HANG_S).status_code) == (200, 404)
    assert stored(eng, one) == [0, 0]


def test_a_push_that_waited_too_long_commits_nothing(eng, box, monkeypatch):  # noqa: F811
    from customer_console import usage_days

    one = box.org()
    monkeypatch.setattr(usage_days, "DEADLINE_S", 0.5)
    with ThreadPoolExecutor(1) as pool:
        with eng.begin() as hold:
            usage_days.lock_use(hold, org_id=one.id)
            late = pool.submit(push, box, one, total("vote", "up", 9, 6))
            _waits(eng, 1, late.done)
            time.sleep(0.7)
        assert late.result(HANG_S).status_code == 503
    assert stored(eng, one) == [0, 0]


def test_a_purge_deletes_the_totals_of_that_customer_only(client, eng, box):  # noqa: F811
    one, other = box.org(status="deleted"), box.org()
    for org in (one, other):
        push(box, org, total("record", "task", 2, 1))
    r = _purge(client, one)
    assert r.status_code == 200, r.text
    assert [r.json()["deleted"][t] for t in TABLES] == [1, 5]
    assert stored(eng, one) == [0, 0] and stored(eng, other) == [1, 5]


def test_the_sweep_takes_old_rows_and_rows_of_no_customer(eng, box):  # noqa: F811
    from customer_console import main

    one, gone = box.org(), str(uuid.uuid4())
    push(box, one, total("error", "chat", 1))
    with eng.begin() as conn:
        for org, day in ((one.id, TODAY - timedelta(days=430)), (gone, TODAY)):
            conn.execute(text("INSERT INTO usage_health_day (organization_id, day, kind, key, count) "
                              "VALUES (:o, :d, 'error', 'chat', 1)"), {"o": org, "d": day})
            conn.execute(text("INSERT INTO usage_health_report VALUES (:o, :d, 'error')"),
                         {"o": org, "d": day})
    main._sweep_usage_days_once()
    assert stored(eng, one) == [1, 5]
    with eng.connect() as conn:
        for t in TABLES:
            assert not conn.execute(text(f"SELECT count(*) FROM {t} WHERE organization_id = :o"),
                                    {"o": gone}).scalar()


def test_the_sweep_waits_for_nobody_and_a_fault_of_it_keeps_no_named_row(eng, box, monkeypatch):  # noqa: F811
    from customer_console import main, usage_health

    one = box.org()
    box.push(one, {one.member(): [module()]})
    _age(eng, one, TODAY - timedelta(days=500))
    old = {"o": one.id, "d": TODAY - timedelta(days=500)}
    with eng.begin() as conn:
        conn.execute(text("INSERT INTO usage_health_report VALUES (:o, :d, 'error')"), old)
    with monkeypatch.context() as m, pytest.raises(ZeroDivisionError):
        m.setattr(usage_health, "sweep", lambda _conn: 1 / 0)
        main._sweep_usage_days_once()
    assert not one.held() and stored(eng, one) == [0, 1]
    with ThreadPoolExecutor(1) as pool, eng.begin() as hold:
        hold.execute(text("SELECT 1 FROM usage_health_report WHERE organization_id = :o FOR UPDATE"), old)
        assert pool.submit(main._sweep_usage_days_once).result(HANG_S) == 0
    assert main._sweep_usage_days_once() == 1 and stored(eng, one) == [0, 0]


def test_this_suite_is_named_in_the_ci_skip_guard() -> None:
    assert "tests/unit/test_usage_health_r8.py" in r8_lists.must_run()
