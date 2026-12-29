"""The low-credit word: one rule for the customer and for staff (task 7139)."""
from __future__ import annotations

import os
import uuid
from decimal import Decimal

import pytest

pytest.importorskip("fastapi")
from customer_console import store
from customer_console.credits import credit_notice
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
r8 = pytest.mark.skipif(
    not _URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres.")
OP = {"Authorization": "Bearer test-operator-token"}


@pytest.mark.parametrize(("balance", "topped_up_to", "word"), [
    ("-1", "5000", "out"), ("0", "5000", "out"), ("0.01", "5000", "low"),
    # 80% of 5,000 is used at 1,000 left.
    ("1000", "5000", "low"), ("1000.01", "5000", None),
    ("20", "100", "low"), ("21", "100", None), ("5", "0", None),
])
def test_the_rule(balance, topped_up_to, word):
    assert credit_notice(Decimal(balance), Decimal(topped_up_to)) == word


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.delenv("CUSTOMER_CONSOLE_SPEND_GATE", raising=False)
    monkeypatch.delenv("CUSTOMER_CONSOLE_CREDIT_CONTACT", raising=False)
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        ensure_deployment(conn)
    from customer_console.main import app
    c = TestClient(app)
    c.eng = eng
    yield c
    eng.dispose()


def _customer(client, credits):
    slug = f"low-{uuid.uuid4().hex[:8]}"
    made = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": f"o@{slug}.com",
        "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
    made.raise_for_status()
    key = {"Authorization": "Bearer " + client.post(
        "/keys", headers=OP, json={"org_slug": slug}).json()["token"]}
    org_id = _row(client, slug)["id"]
    with client.eng.begin() as conn:
        store.add_credit(conn, org_id=org_id, delta=Decimal(credits), reason="grant", ref=slug)
    return slug, key, org_id


def _row(client, slug):
    rows = client.get("/orgs", headers=OP).json()["organizations"]
    return next(r for r in rows if r["slug"] == slug)


@r8
def test_with_the_limit_off_nobody_reads_a_word(client):
    slug, key, _ = _customer(client, 10)
    body = client.get("/me/billing", headers=key).json()
    assert "creditNotice" not in body and "creditContact" not in body
    assert _row(client, slug)["credit_notice"] is None


@r8
def test_with_the_limit_on_both_sides_read_the_same_word(client, monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_SPEND_GATE", "1")
    monkeypatch.setenv("CUSTOMER_CONSOLE_CREDIT_CONTACT", "credits@example.com")
    slug, key, org_id = _customer(client, 4000)

    def words():
        body = client.get("/me/billing", headers=key).json()
        assert body["creditContact"] == "credits@example.com"
        return body["creditNotice"], _row(client, slug)["credit_notice"]

    assert words() == (None, None)
    with client.eng.begin() as conn:  # 801 of 4,000 left
        store.record_usage(conn, org_id=org_id, request_id="a", billed_credits=Decimal(3199))
    assert words() == (None, None)
    with client.eng.begin() as conn:  # 800 of 4,000 left, so 80% is used
        store.record_usage(conn, org_id=org_id, request_id="b", billed_credits=Decimal(1))
    assert words() == ("low", "low")
    with client.eng.begin() as conn:  # a call reserves all of it, for a moment
        store.place_hold(conn, org_id=org_id, request_id="h", credits=Decimal(800))
    assert words() == ("low", "low")
    with client.eng.begin() as conn:
        store.release_hold(conn, org_id=org_id, request_id="h")
        store.record_usage(conn, org_id=org_id, request_id="c", billed_credits=Decimal(850))
    assert words() == ("out", "out")
    # A top-up of 1,000 pays the 50 back. The next 80% is of the 950.
    with client.eng.begin() as conn:
        store.add_credit(conn, org_id=org_id, delta=Decimal(1000), reason="manual", ref="t")
    assert words() == (None, None)
    with client.eng.begin() as conn:
        store.record_usage(conn, org_id=org_id, request_id="d", billed_credits=Decimal(760))
    assert words() == ("low", "low")


@r8
def test_the_customer_reads_the_price_that_staff_saved(client, monkeypatch):
    """One source: `credit_price`. With the setting off, no key at all."""
    _, key, _ = _customer(client, 10)

    def seen():
        return [client.get(p, headers=key).json() for p in ("/me/billing", "/my/usage/members")]

    assert all("inrPerCredit" not in body for body in seen())
    monkeypatch.setenv("CUSTOMER_CONSOLE_SHOW_CREDIT_PRICE", "1")
    with client.eng.begin() as conn:
        old = conn.execute(text("DELETE FROM credit_price RETURNING *")).mappings().all()
    try:
        assert [body["inrPerCredit"] for body in seen()] == [None, None]
        client.post("/catalog/credit-price", headers=OP, json={
            "inr_per_credit": "1", "usd_to_inr": "90"}).raise_for_status()
        assert [Decimal(body["inrPerCredit"]) for body in seen()] == [1, 1]
    finally:
        with client.eng.begin() as conn:
            conn.execute(text("DELETE FROM credit_price"))
            for row in old:
                conn.execute(text(
                    "INSERT INTO credit_price (inr_per_credit, usd_to_inr, effective_from) "
                    "VALUES (:inr_per_credit, :usd_to_inr, :effective_from)"), dict(row))
