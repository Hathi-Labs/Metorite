"""An admin asks for credits, and a member asks their admin (task 7139).

Spec: ``operator_console_money.md`` §3c. Neither ask moves a credit.
"""
from __future__ import annotations

import os
import threading
import time
import uuid

import pytest

pytest.importorskip("fastapi")
from customer_console import store
from customer_console.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(
    not _URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres.")
OP = {"Authorization": "Bearer test-operator-token"}
REQUEST, ASK = "/registry/billing/credit-request", "/registry/billing/credit-ask"


class Box:
    """One server with its key, and one new company on it."""

    def __init__(self, client, eng):
        self.client, self.eng = client, eng
        label = f"ask-{uuid.uuid4().hex[:8]}"
        with eng.begin() as c:
            ensure_deployment(c, label=label)
            box = c.execute(text("SELECT id FROM deployment WHERE label = :l"),
                            {"l": label}).scalar_one()
            self.key = mint_deployment_key(c, deployment_id=str(box), capabilities=[
                "resolve", "member_admin", "billing_read"])
        self.slug = f"ask-{uuid.uuid4().hex[:8]}"
        self.owner = f"owner@{self.slug}.example"
        made = client.post("/orgs/provision", headers=OP, json={
            "slug": self.slug, "name": "N", "owner_email": self.owner,
            "core_seats": 3, "deployment_label": label})
        assert made.status_code == 200, made.text
        self.id = made.json()["organization_id"]

    def post(self, path, **body):
        return self.client.post(path, headers={"Authorization": f"Bearer {self.key}"}, json=body)

    def member(self):
        email = f"m-{uuid.uuid4().hex[:6]}@{self.slug}.example"
        assert self.post("/registry/members", member_email=email,
                         actor_email=self.owner).status_code == 200
        assert self.post("/registry/resolve", email=email).status_code == 200
        return email

    def page(self):
        return self.post("/registry/billing/summary", actor_email=self.owner).json()

    def staff(self):
        rows = self.client.get("/orgs", headers=OP).json()["organizations"]
        return next(r for r in rows if r["slug"] == self.slug)["credit_request"]

    def records(self, action):
        with self.eng.begin() as c:
            return c.execute(text(
                "SELECT count(*) FROM control_audit WHERE action = :a "
                "AND organization_id = CAST(:o AS uuid)"), {"a": action, "o": self.id}).scalar_one()

    def ledger(self):
        with self.eng.begin() as c:
            return c.execute(text("SELECT count(*) FROM credit_ledger "
                                  "WHERE organization_id = CAST(:o AS uuid)"), {"o": self.id}).scalar_one()


@pytest.fixture
def box(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "test-internal-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_SPEND_GATE", "1")
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    yield Box(TestClient(app), eng)
    eng.dispose()


def test_a_request_shows_to_staff_and_a_top_up_closes_it(box):
    before = box.ledger()
    assert box.staff() is None and box.page()["creditRequest"] is None

    assert box.post(REQUEST, actor_email=box.owner, credits=5000).json() == {
        "sent": True, "already": False}
    seen = box.staff()
    assert (seen["credits"], seen["by"]) == (5000, box.owner)
    # The company reads its request with no name in it.
    assert set(box.page()["creditRequest"]) == {"credits", "at"}
    # One open request for the company, and no credit moved.
    assert box.post(REQUEST, actor_email=box.owner, credits=9).json()["already"] is True
    assert box.staff()["credits"] == 5000
    assert box.ledger() == before

    box.client.post("/credits/grant", headers=OP, json={
        "org_slug": box.slug, "credits": "5000", "reason": "manual"}).raise_for_status()
    assert box.staff() is None and box.page()["creditRequest"] is None
    assert box.post(REQUEST, actor_email=box.owner, credits=9).json()["already"] is False


def test_a_correction_does_not_close_a_request(box):
    box.post(REQUEST, actor_email=box.owner, credits=5000)
    box.client.post("/credits/grant", headers=OP, json={
        "org_slug": box.slug, "credits": "10", "reason": "adjustment"}).raise_for_status()
    assert box.staff()["credits"] == 5000


def test_a_member_asks_once_a_day_and_the_admin_sees_a_number(box):
    one, two = box.member(), box.member()
    assert box.post(ASK, actor_email=one).json() == {"sent": True, "already": False}
    assert box.post(ASK, actor_email=one).json() == {"sent": True, "already": True}
    assert box.post(ASK, actor_email=two).json()["already"] is False
    assert box.page()["creditAsks"] == 2
    # Staff see a request of an admin only.
    assert box.staff() is None
    with box.eng.begin() as c:
        c.execute(text("UPDATE control_audit SET created_at = created_at - interval '25 hours' "
                       "WHERE action = 'credits.asked' AND actor = :a"), {"a": one})
    assert box.post(ASK, actor_email=one).json()["already"] is False
    assert box.page()["creditAsks"] == 2


def test_a_request_that_staff_leave_ends_after_7_days(box):
    box.post(REQUEST, actor_email=box.owner, credits=1_000_000)
    for age, is_open in (("6 days", True), ("8 days", False)):
        with box.eng.begin() as c:
            c.execute(text("UPDATE control_audit SET created_at = now() - CAST(:a AS interval) "
                           "WHERE action = :r AND organization_id = CAST(:o AS uuid)"),
                      {"a": age, "r": store.CREDITS_REQUESTED, "o": box.id})
        assert (box.staff() is not None) == is_open
        assert (box.page()["creditRequest"] is not None) == is_open
    again = box.post(REQUEST, actor_email=box.owner, credits=5000).json()
    assert again["already"] is False
    assert box.staff()["credits"] == 5000


def test_two_presses_at_the_same_moment_are_one_request(box, monkeypatch):
    """A slow read makes the presses overlap, so only the lock keeps one record."""
    gate, codes = threading.Barrier(4), []
    read = store.open_credit_asks

    def slow(*a, **k):
        asks = read(*a, **k)
        time.sleep(0.3)
        return asks

    monkeypatch.setattr(store, "open_credit_asks", slow)

    def go():
        gate.wait(10)
        codes.append(box.post(REQUEST, actor_email=box.owner, credits=100).status_code)

    threads = [threading.Thread(target=go) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(20)
    assert codes == [200] * 4
    assert box.records(store.CREDITS_REQUESTED) == 1


def test_a_stranger_a_wrong_number_and_a_named_company_are_refused(box):
    assert box.post(ASK, actor_email="nobody@elsewhere.example").status_code == 403
    for credits in (0, -5, 1_000_001, "x"):
        assert box.post(REQUEST, actor_email=box.owner, credits=credits).status_code == 422
    assert box.post(REQUEST, actor_email=box.owner, credits=5, org_slug="x").status_code == 400
    assert box.client.post(REQUEST, headers=OP, json={"credits": 5}).status_code == 403
    assert box.records(store.CREDITS_REQUESTED) == 0


def test_with_the_limit_off_there_is_no_request_and_no_field(box, monkeypatch):
    monkeypatch.delenv("CUSTOMER_CONSOLE_SPEND_GATE")
    assert box.post(REQUEST, actor_email=box.owner, credits=5).status_code == 409
    assert box.post(ASK, actor_email=box.owner).status_code == 409
    assert not {"creditRequest", "creditAsks", "creditNotice"} & set(box.page())
    assert box.staff() is None


def test_a_purge_takes_the_address_of_the_person(box):
    box.post(REQUEST, actor_email=box.owner, credits=5)
    from customer_console import main

    with box.eng.begin() as c:
        c.execute(text(main._AUDIT_ACTOR_PURGE_SQL), {"p": main._ACTOR_PURGED, "i": box.id})
    assert box.staff()["by"] == main._ACTOR_PURGED
