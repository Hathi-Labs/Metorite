"""The credit numbers agree, and the check finds each way that they do not (task 7139).

R8: the check is one SQL statement, so it runs on a real Postgres.
"""
from __future__ import annotations

import os
import uuid
from decimal import Decimal

import pytest

pytest.importorskip("fastapi")
from customer_console import store
from customer_console.credit_check import check_credits
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import apply_ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason="CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres.",
)


@pytest.fixture(scope="module")
def eng():
    engine = create_engine(_URL, future=True)
    with engine.begin() as conn:
        apply_ladder(conn)
    yield engine
    engine.dispose()


@pytest.fixture
def conn(eng):
    """One transaction for each test, and it rolls back."""
    with eng.connect() as c:
        tx = c.begin()
        yield c
        tx.rollback()


@pytest.fixture
def org(conn):
    slug = f"chk-{uuid.uuid4().hex[:8]}"
    org_id = str(conn.execute(
        text("INSERT INTO organization (slug, name, status) "
             "VALUES (:s, 'N', 'trial') RETURNING id"), {"s": slug}).scalar_one())
    return org_id, slug


def _problems(conn, slug):
    for row in check_credits(conn)["differences"]:
        if row["slug"] == slug:
            return {p["check"]: Decimal(p["credits"]) for p in row["problems"]}
    return {}


def _use(conn, org_id, credits):
    store.record_usage(conn, org_id=org_id, request_id=uuid.uuid4().hex,
                       billed_credits=Decimal(credits), tier="tier-balanced")


def test_a_normal_life_agrees(conn, org):
    """Grant, use, go below zero, top up, use again, with one open hold."""
    org_id, slug = org
    store.add_credit(conn, org_id=org_id, delta=Decimal(10), reason="grant", ref="a")
    _use(conn, org_id, "7.25")
    _use(conn, org_id, "5")
    store.add_credit(conn, org_id=org_id, delta=Decimal(100), reason="manual", ref="b")
    _use(conn, org_id, "3.5")
    store.place_hold(conn, org_id=org_id, request_id="open", credits=Decimal(4))
    store.add_credit(conn, org_id=org_id, delta=Decimal(-2), reason="adjustment", ref="c")
    assert _problems(conn, slug) == {}


def test_it_finds_a_call_without_its_ledger_row_and_the_other_way(conn, org):
    org_id, slug = org
    store.add_credit(conn, org_id=org_id, delta=Decimal(50), reason="grant", ref="a")
    _use(conn, org_id, "5")
    conn.execute(text("UPDATE usage_event SET billed_credits = 8 "
                      "WHERE organization_id = CAST(:o AS uuid)"), {"o": org_id})
    assert _problems(conn, slug) == {"charges": Decimal(3)}

    conn.execute(text("DELETE FROM usage_event WHERE organization_id = CAST(:o AS uuid)"),
                 {"o": org_id})
    assert _problems(conn, slug) == {"charges": Decimal(-5)}


def test_it_finds_a_lot_that_moved_alone(conn, org):
    org_id, slug = org
    store.add_credit(conn, org_id=org_id, delta=Decimal(50), reason="grant", ref="a")
    conn.execute(text("UPDATE credit_lot SET credits_used = 20 "
                      "WHERE organization_id = CAST(:o AS uuid)"), {"o": org_id})
    assert _problems(conn, slug) == {"lots": Decimal(20)}


def test_it_finds_a_reserve_that_nobody_gave_back(conn, org):
    org_id, slug = org
    store.add_credit(conn, org_id=org_id, delta=Decimal(50), reason="grant", ref="a")
    store.place_hold(conn, org_id=org_id, request_id="old", credits=Decimal(4))
    conn.execute(text("UPDATE credit_ledger SET created_at = now() - interval '2 hours' "
                      "WHERE organization_id = CAST(:o AS uuid) AND reason = 'hold'"),
                 {"o": org_id})
    assert _problems(conn, slug) == {"holds": Decimal(4)}


def test_a_clean_start_below_zero_agrees(conn, org):
    org_id, slug = org
    store.add_credit(conn, org_id=org_id, delta=Decimal(10), reason="grant", ref="a")
    _use(conn, org_id, "310")
    store.restart_credits(conn, org_id=org_id, credits=Decimal(5000), delta=Decimal(5300),
                          reason="adjustment", ref="clean-start:t")
    conn.execute(text(
        "INSERT INTO control_audit (organization_id, action, actor) "
        "VALUES (CAST(:o AS uuid), 'org.clean_start', 'test')"), {"o": org_id})
    assert _problems(conn, slug) == {}
