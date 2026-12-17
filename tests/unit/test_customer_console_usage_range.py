"""A chosen date range on the operator usage reads. WS-50 slice 7.

Spec: ``project-docs/specs/operator_console_money.md`` §4, slice 7.

The owner asked to analyse any period, not only "the last 30 days". The
usage reads take ``from`` and ``to`` (inclusive calendar days in India).

The failure modes:

  1. **An edge off by a day or a time zone.** A call at 23:30 IST on the last
     day is inside. A call at 00:10 IST the next day is outside. Cut in UTC,
     both land on the wrong side.
  2. **A range that changes the default.** With no ``from``, every read must
     answer exactly as before.
  3. **A range that is clamped instead of refused.** It would answer a
     question nobody asked.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL, reason="R8 requires a REAL Postgres; set CUSTOMER_CONSOLE_DATABASE_URL"
)

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}
IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        ensure_deployment(conn)
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    from customer_console.main import app

    return TestClient(app)


@pytest.fixture
def org(client):
    slug = f"rng-{uuid.uuid4().hex[:8]}"
    client.post(
        "/orgs/provision",
        headers=OP,
        json={
            "slug": slug,
            "name": "R",
            "owner_email": f"o@{slug}.com",
            "deployment_label": DEFAULT_DEPLOYMENT_LABEL,
        },
    )
    return slug


def _call(slug: str, at: datetime, credits: str, cost: str) -> None:
    eng = create_engine(_URL, future=True)
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO usage_event (organization_id, request_id, billed_credits, "
                "provider_cost_usd, created_at) "
                "SELECT id, :r, :b, :c, :at FROM organization WHERE slug = :s"
            ),
            {"r": f"rng-{uuid.uuid4().hex}", "b": credits, "c": cost, "at": at, "s": slug},
        )
    eng.dispose()


def _row(client, slug: str, **params):
    r = client.get("/admin/usage/orgs", headers=OP, params=params)
    assert r.status_code == 200, r.text
    body = r.json()
    mine = [x for x in body["rows"] if x["slug"] == slug]
    return body, (mine[0] if mine else None)


# A fixed month in the past, so "now" never matters to the edges.
D1 = datetime(2026, 8, 1, tzinfo=IST).date()
D31 = datetime(2026, 8, 31, tzinfo=IST).date()


# Millions of credits, so the org sorts onto the capped page (H-76) however
# many other orgs the shared scratch database holds for August 2026.
M = Decimal(1_000_000)


def _seed(slug: str) -> None:
    _call(slug, datetime(2026, 7, 31, 23, 50, tzinfo=IST), "1000000", "0.01")  # before
    _call(slug, datetime(2026, 8, 1, 0, 10, tzinfo=IST), "10000000", "0.10")  # first minutes
    _call(slug, datetime(2026, 8, 31, 23, 30, tzinfo=IST), "100000000", "1.00")  # last hour
    _call(slug, datetime(2026, 9, 1, 0, 10, tzinfo=IST), "1000000000", "10.0")  # after


class TestTheEdges:
    def test_a_range_counts_India_days_inclusive(self, client, org):
        _seed(org)
        body, row = _row(client, org, **{"from": D1.isoformat(), "to": D31.isoformat()})
        assert row is not None
        assert Decimal(row["credits"]) == 110 * M
        assert Decimal(row["costUsd"]) == Decimal("1.10")
        assert body["windowDays"] == 31
        assert body["rangeFrom"] == "2026-08-01"
        assert body["rangeTo"] == "2026-08-31"

    def test_a_one_day_range(self, client, org):
        _seed(org)
        _, row = _row(client, org, **{"from": "2026-08-31", "to": "2026-08-31"})
        assert Decimal(row["credits"]) == 100 * M

    def test_the_daily_series_spans_exactly_the_range(self, client, org):
        _seed(org)
        r = client.get(
            "/admin/usage/daily",
            headers=OP,
            params={"org_slug": org, "from": "2026-08-01", "to": "2026-08-31"},
        )
        assert r.status_code == 200, r.text
        days = r.json()["days"]
        assert len(days) == 31
        assert days[0]["day"] == "2026-08-01"
        assert days[-1]["day"] == "2026-08-31"
        # Bucketed in India: the 23:30 call is on the 31st, not the 1st of Sept.
        assert Decimal(days[-1]["credits"]) == 100 * M
        assert Decimal(days[0]["credits"]) == 10 * M

    def test_the_breakdown_takes_the_same_range(self, client, org):
        _seed(org)
        r = client.get(
            "/admin/usage/breakdown",
            headers=OP,
            params={"org_slug": org, "from": "2026-08-01", "to": "2026-08-31"},
        )
        assert r.status_code == 200, r.text
        total = sum(Decimal(a["credits"]) for a in r.json()["apps"])
        assert total == 110 * M


class TestTheDefaultIsUnchanged:
    def test_no_range_reads_the_last_days_as_before(self, client, org):
        # Large, so the org sorts onto the capped page (H-76).
        _call(org, datetime.now(IST) - timedelta(days=2), "90000000", "0.05")
        _call(org, datetime.now(IST) - timedelta(days=40), "50", "0.50")
        body, row = _row(client, org, days=30)
        assert row is not None
        assert Decimal(row["credits"]) == Decimal("90000000")
        assert body["rangeFrom"] is None and body["rangeTo"] is None


class TestRefusals:
    @pytest.mark.parametrize(
        "params",
        [
            {"from": "2026-08-31", "to": "2026-08-01"},  # backwards
            {"to": "2026-08-31"},  # an end with no start
            {"from": "2099-01-01"},  # a start after today, no end
            {"from": "2024-01-01", "to": "2026-08-31"},  # over a year
        ],
    )
    def test_an_unanswerable_range_is_a_422(self, client, params):
        r = client.get("/admin/usage/orgs", headers=OP, params=params)
        assert r.status_code == 422, r.text


# ── ORG-USAGE-1: the window of the per-member door (launch_surface.md §12.8) ──
#
# The usage report reads `POST /registry/usage/members` with `start` and `end`
# (India days) under the deployment key. It must keep a call of day 8 out of a
# 7-day window, return every member with no page cut, answer as before with no
# window, and take the org from the key and the acting member only.


def _member_door_key() -> str:
    from customer_console.auth import BILLING_READ_CAPABILITY, RESOLVE_CAPABILITY

    from tests.unit._customer_console_ladder import mint_deployment_key

    eng = create_engine(_URL, future=True)
    with eng.begin() as c:
        dep = ensure_deployment(c)
        key = mint_deployment_key(
            c, deployment_id=dep,
            capabilities=[RESOLVE_CAPABILITY, BILLING_READ_CAPABILITY],
        )
    eng.dispose()
    return key


def _spend(slug: str, email: str, at: datetime, credits: str) -> None:
    eng = create_engine(_URL, future=True)
    with eng.begin() as c:
        c.execute(
            text(
                "INSERT INTO usage_event (organization_id, request_id, billed_credits, "
                "user_email, created_at) "
                "SELECT id, :r, :b, :e, :at FROM organization WHERE slug = :s"
            ),
            {"r": f"om-{uuid.uuid4().hex}", "b": credits, "e": email, "at": at, "s": slug},
        )
    eng.dispose()


def _members_door(client, key: str, slug: str, **body):
    return client.post(
        "/registry/usage/members",
        headers={"Authorization": f"Bearer {key}"},
        json={"actor_email": f"o@{slug}.com", **body},
    )


@pytest.fixture
def member_door(client, monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    return _member_door_key()


class TestTheMemberDoorWindow:
    def test_a_call_of_day_8_is_out_of_a_7_day_window(self, client, org, member_door):
        today = datetime.now(IST).date()
        owner = f"o@{org}.com"
        _spend(org, owner, datetime.now(IST) - timedelta(minutes=5), "2")
        _spend(org, owner, datetime.combine(today - timedelta(days=7),
                                            datetime.min.time(), tzinfo=IST)
               + timedelta(hours=12), "5")
        r = _members_door(client, member_door, org,
                          start=(today - timedelta(days=6)).isoformat(),
                          end=today.isoformat())
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["windowDays"] == 7
        assert [(x["member"], Decimal(x["credits"])) for x in body["rows"]] == [
            (owner, Decimal(2))]

    def test_the_window_cuts_at_midnight_in_India(self, client, org, member_door):
        today = datetime.now(IST).date()
        last = today - timedelta(days=7)
        first = last - timedelta(days=6)
        owner = f"o@{org}.com"
        _spend(org, owner, datetime.combine(last, datetime.min.time(), tzinfo=IST)
               + timedelta(hours=23, minutes=30), "3")  # inside: 23:30 on the last day
        _spend(org, owner, datetime.combine(last + timedelta(days=1), datetime.min.time(),
                                            tzinfo=IST) + timedelta(minutes=10), "40")
        r = _members_door(client, member_door, org,
                          start=first.isoformat(), end=last.isoformat())
        assert r.status_code == 200, r.text
        assert [Decimal(x["credits"]) for x in r.json()["rows"]] == [Decimal(3)]

    def test_a_window_returns_every_member_with_no_page_cut(self, client, org, member_door):
        now = datetime.now(IST) - timedelta(minutes=5)
        for i in range(101):
            _spend(org, f"p{i:03d}@{org}.com", now, "1")
        today = datetime.now(IST).date()
        windowed = _members_door(client, member_door, org,
                                 start=(today - timedelta(days=6)).isoformat(),
                                 end=today.isoformat())
        assert windowed.status_code == 200, windowed.text
        assert len(windowed.json()["rows"]) == 101
        # With no window, the Billing page keeps its page of 100, as before.
        plain = _members_door(client, member_door, org)
        assert plain.status_code == 200, plain.text
        assert len(plain.json()["rows"]) == 100
        assert plain.json()["windowDays"] == 30

    def test_no_window_answers_what_the_org_key_twin_answers(self, client, org, member_door):
        _spend(org, f"o@{org}.com", datetime.now(IST) - timedelta(days=2), "7")
        r = client.post("/keys", headers=OP, json={"org_slug": org})
        assert r.status_code == 200, r.text
        twin = client.get("/my/usage/members",
                          headers={"Authorization": f"Bearer {r.json()['token']}"})
        door = _members_door(client, member_door, org)
        assert door.status_code == 200, door.text
        assert door.json() == twin.json()

    def test_naming_an_org_slug_is_400_also_with_a_window(self, client, org, member_door):
        today = datetime.now(IST).date().isoformat()
        r = _members_door(client, member_door, org, start=today, end=today, org_slug=org)
        assert r.status_code == 400, r.text
        assert "may not name an organization" in r.json()["detail"]

    @pytest.mark.parametrize("field", ["scope", "member", "organization_id"])
    def test_an_extra_field_is_422(self, client, org, member_door, field):
        r = _members_door(client, member_door, org, **{field: "org"})
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize("window", [
        {"start": "2026-08-31", "end": "2026-08-01"},  # backwards
        {"end": "2026-08-31"},  # an end with no start
        {"start": "2024-01-01", "end": "2026-08-31"},  # over a year
    ])
    def test_an_unanswerable_window_is_422(self, client, org, member_door, window):
        r = _members_door(client, member_door, org, **window)
        assert r.status_code == 422, r.text


# ── ORG-USAGE-3a: the activity door takes the window with the self scope ────
#
# `launch_surface.md` §12.8, slice ORG-USAGE-3. The member's own usage page
# reads the credits of the acting member over the 7 India days of the report,
# with `scope = self`. It must keep a call of day 8 and a colleague's call out,
# answer as before with no window, and refuse a window on the by-app door.


def _activity_door(client, key: str, slug: str, actor: str | None = None, **body):
    return client.post(
        "/registry/usage/activity",
        headers={"Authorization": f"Bearer {key}"},
        json={"actor_email": actor or f"o@{slug}.com", **body},
    )


class TestTheSelfDoorWindow:
    def test_the_self_scope_reads_the_actor_in_the_window(self, client, org, member_door):
        today = datetime.now(IST).date()
        owner = f"o@{org}.com"
        _spend(org, owner, datetime.now(IST) - timedelta(minutes=5), "2")
        _spend(org, owner.upper(), datetime.now(IST) - timedelta(minutes=4), "1")
        _spend(org, owner, datetime.combine(today - timedelta(days=7),
                                            datetime.min.time(), tzinfo=IST)
               + timedelta(hours=12), "5")  # day 8: out of the window
        _spend(org, f"colleague@{org}.com", datetime.now(IST) - timedelta(minutes=5), "40")
        r = _activity_door(client, member_door, org, scope="self",
                           start=(today - timedelta(days=6)).isoformat(),
                           end=today.isoformat())
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["windowDays"] == 7
        assert body["member"] == owner
        # The upper-case spelling is the same person (CITEXT). The colleague's
        # call and the call of day 8 are out.
        assert sum(Decimal(x["credits"]) for x in body["rows"]) == Decimal(3)

    def test_the_window_cuts_at_midnight_in_India(self, client, org, member_door):
        today = datetime.now(IST).date()
        last = today - timedelta(days=7)
        first = last - timedelta(days=6)
        owner = f"o@{org}.com"
        _spend(org, owner, datetime.combine(last, datetime.min.time(), tzinfo=IST)
               + timedelta(hours=23, minutes=30), "3")  # inside: 23:30 on the last day
        _spend(org, owner, datetime.combine(last + timedelta(days=1), datetime.min.time(),
                                            tzinfo=IST) + timedelta(minutes=10), "40")
        r = _activity_door(client, member_door, org, scope="self",
                           start=first.isoformat(), end=last.isoformat())
        assert r.status_code == 200, r.text
        assert [Decimal(x["credits"]) for x in r.json()["rows"]] == [Decimal(3)]

    def test_no_window_answers_as_before(self, client, org, member_door):
        _spend(org, f"o@{org}.com", datetime.now(IST) - timedelta(days=20), "7")
        r = _activity_door(client, member_door, org, scope="self")
        assert r.status_code == 200, r.text
        assert r.json()["windowDays"] == 30
        assert sum(Decimal(x["credits"]) for x in r.json()["rows"]) == Decimal(7)

    def test_the_by_app_door_refuses_a_window(self, client, org, member_door):
        today = datetime.now(IST).date().isoformat()
        r = client.post(
            "/registry/usage/apps",
            headers={"Authorization": f"Bearer {member_door}"},
            json={"actor_email": f"o@{org}.com", "scope": "self",
                  "start": today, "end": today},
        )
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize("field", ["member", "user_email", "organization_id"])
    def test_a_field_that_names_a_person_is_422(self, client, org, member_door, field):
        r = _activity_door(client, member_door, org, scope="self",
                           **{field: f"colleague@{org}.com"})
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize("window", [
        {"start": "2026-08-31", "end": "2026-08-01"},  # backwards
        {"end": "2026-08-31"},  # an end with no start
        {"start": "2024-01-01", "end": "2026-08-31"},  # over a year
    ])
    def test_an_unanswerable_window_is_422(self, client, org, member_door, window):
        r = _activity_door(client, member_door, org, scope="self", **window)
        assert r.status_code == 422, r.text
