"""SBX-7a: the sandbox meter doors of the Customer Console, on a REAL Postgres.

Spec: ``project-docs/specs/agent_sandbox.md`` §12.9 (SBX-7, task 3806) and
§10 · ``customer_console.md`` §6 "SBX-7a".

The two doors are ``POST /sandbox/steps/admit`` and
``POST /sandbox/steps/record``, on the ``sandbox_meter`` capability. The
admit door checks the cap and places a hold before a step runs. The record
door prices the step from the card ``(tier-sandbox, sandbox)`` and draws it.

What only a real database can show, and why this suite is R8:

1. **A missing price writes nothing.** No hold row and no usage row. A fake
   ledger agrees with any count it is handed.
2. **One draw, and the hold goes in the same transaction.** The release is a
   partial unique index and an ``ON CONFLICT``, so a replay of one
   ``request_id`` draws nothing only on a real server.
3. **The org comes from the key and the proven member.** The derivation is a
   join over placement and membership.

⚠️ No test here sets a real price. Each card is a fixture row that the
teardown deletes, because the price is the owner's act (SBX-G6).

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_customer_console_sandbox_meter.py
"""
from __future__ import annotations

import logging
import os
import uuid
from decimal import Decimal
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from customer_console import store
from customer_console.auth import (
    RESOLVE_CAPABILITY,
    SANDBOX_METER_CAPABILITY,
    SERVE_CAPABILITY,
)
from customer_console.credits import SANDBOX_TASK, SANDBOX_TIER
from customer_console.main import app
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import (
    apply_ladder,
    ensure_deployment,
    mint_deployment_key,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_ROOT = Path(__file__).resolve().parents[2]

TOKEN = "test-operator-token"
INTERNAL = "test-internal-token"
OP = {"Authorization": f"Bearer {TOKEN}"}

BOX_LABEL = "sandbox-meter-suite-box"
ADMIT = "/sandbox/steps/admit"
RECORD = "/sandbox/steps/record"

#: The fixture price: half a credit for each second. Never a real price.
RATE = Decimal("0.5")


# ── Fixtures ─────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module", autouse=True)
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db():
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", INTERNAL)
    # 🔴 Decision 8: the admit checks the cap with the spend gate OFF. Every
    # test runs with the gate off, so a pass proves the check does not hang
    # off the flag.
    monkeypatch.delenv("CUSTOMER_CONSOLE_SPEND_GATE", raising=False)
    monkeypatch.delenv("CUSTOMER_CONSOLE_MIN_CHARGE_CREDITS", raising=False)
    return TestClient(app)


@pytest.fixture(autouse=True)
def _box_and_clean_card(db):
    with db.begin() as c:
        ensure_deployment(c, label=BOX_LABEL)
        c.execute(text("DELETE FROM tier_rate_card WHERE tier = :t"),
                  {"t": SANDBOX_TIER})
    yield
    # The ladder seeds no sandbox card, so every row here is a fixture row.
    with db.begin() as c:
        c.execute(text("DELETE FROM tier_rate_card WHERE tier = :t"),
                  {"t": SANDBOX_TIER})


def _card(db, mode: str, rate: Decimal = Decimal(0), unit: str = "seconds") -> None:
    with db.begin() as c:
        c.execute(text(
            "INSERT INTO tier_rate_card (tier, task, unit, credits_per_unit, "
            " pricing_mode, effective_from) "
            "VALUES (:t, :task, :u, :r, :m, now() - interval '1 second')"),
            {"t": SANDBOX_TIER, "task": SANDBOX_TASK, "u": unit, "r": rate,
             "m": mode})


def _deployment_id(db) -> str:
    with db.begin() as c:
        return str(c.execute(
            text("SELECT id FROM deployment WHERE label = :l"), {"l": BOX_LABEL},
        ).scalar_one())


def _key(db, capabilities: list[str]) -> str:
    with db.begin() as c:
        return mint_deployment_key(
            c, deployment_id=_deployment_id(db), capabilities=capabilities)


@pytest.fixture
def meter_key(db) -> str:
    """The gateway's own key, with ``sandbox_meter`` only (O-b's shape)."""
    return _key(db, [SANDBOX_METER_CAPABILITY])


def _org(client, *, credits: str | None = None) -> dict:
    slug = f"sbx7-{uuid.uuid4().hex[:8]}"
    owner = f"owner@{slug}.example"
    r = client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": owner,
        "core_seats": 2, "deployment_label": BOX_LABEL,
    })
    assert r.status_code == 200, r.text
    org = {"slug": slug, "owner": owner, "id": r.json()["organization_id"]}
    if credits is not None:
        g = client.post("/credits/grant", headers=OP,
                        json={"org_slug": slug, "credits": credits})
        assert g.status_code == 200, g.text
    return org


def _headers(key: str, member: str | None, proven: bool = True) -> dict:
    h = {"Authorization": f"Bearer {key}"}
    if member is not None:
        h["X-CC-Member"] = member
    if proven:
        h["X-CC-Member-Proven"] = "1"
    return h


def _admit(client, key, member, *, kind="run", budget_s=30, run_id=None,
           proven=True, **extra):
    body = {"kind": kind, "budget_s": budget_s, **extra}
    if run_id is not None:
        body["run_id"] = run_id
    return client.post(ADMIT, headers=_headers(key, member, proven), json=body)


def _record(client, key, member, request_id, *, kind="run", seconds=7,
            outcome="ok", **extra):
    return client.post(RECORD, headers=_headers(key, member), json={
        "request_id": request_id, "kind": kind, "seconds": seconds,
        "outcome": outcome, **extra})


def _ledger(db, org_id: str) -> list[tuple[str, Decimal, str | None]]:
    with db.begin() as c:
        return [
            (r.reason, Decimal(r.delta), r.ref)
            for r in c.execute(text(
                "SELECT reason, delta, ref FROM credit_ledger "
                "WHERE organization_id = :o "
                "  AND reason IN ('hold', 'usage', 'settle', 'release') "
                # `id` is a UUID, and one transaction shares one `now()`, so
                # the order of the cycle is spelled out.
                "ORDER BY created_at, CASE reason WHEN 'hold' THEN 0 "
                "  WHEN 'usage' THEN 1 WHEN 'settle' THEN 2 ELSE 3 END"),
                {"o": org_id})
        ]


def _usage(db, org_id: str) -> list:
    with db.begin() as c:
        return list(c.execute(text(
            "SELECT request_id, task, unit, quantity, tier, billed_credits, "
            "       refusal_reason, user_email, run_id, member_proven "
            "FROM usage_event WHERE organization_id = :o ORDER BY created_at"),
            {"o": org_id}))


# ── Done-when 1: a missing price fails closed ───────────────────────────────

class TestAMissingPriceFailsClosed:
    def test_no_card_is_409_with_no_hold_and_no_row(self, client, db, meter_key):
        org = _org(client, credits="1000")
        r = _admit(client, meter_key, org["owner"])
        assert r.status_code == 409, r.text
        assert r.json()["detail"] == {"reason": "sandbox_unpriced"}
        assert _ledger(db, org["id"]) == []
        assert _usage(db, org["id"]) == []

    def test_an_unpriced_card_is_409_with_no_hold_and_no_row(
        self, client, db, meter_key
    ):
        _card(db, "unpriced")
        org = _org(client, credits="1000")
        r = _admit(client, meter_key, org["owner"])
        assert r.status_code == 409, r.text
        assert r.json()["detail"]["reason"] == "sandbox_unpriced"
        assert _ledger(db, org["id"]) == []
        assert _usage(db, org["id"]) == []

    def test_a_card_in_another_unit_is_unpriced(self, client, db, meter_key):
        """A priced card in tokens could rate a step at zero. Refuse it."""
        _card(db, "priced", RATE, unit="tokens")
        org = _org(client, credits="1000")
        assert _admit(client, meter_key, org["owner"]).status_code == 409

    def test_the_refusal_logs_the_word_and_no_secret(
        self, client, db, meter_key, caplog
    ):
        org = _org(client, credits="1000")
        with caplog.at_level(logging.INFO, logger="platform.router"):
            _admit(client, meter_key, org["owner"])
        lines = [r for r in caplog.records
                 if r.getMessage().startswith("sandbox.meter.refused ")]
        assert len(lines) == 1
        assert lines[0].sbx_reason == "sandbox_unpriced"
        assert lines[0].sbx_org == org["id"]
        assert meter_key not in caplog.text

    def test_the_text_of_the_line_carries_its_fields(
        self, client, db, meter_key, caplog
    ):
        """The Console sets no log handler. Python's last resort handler then
        prints the bare message, so fields only in ``extra`` never reach the
        journal (review P3, 2026-12-04)."""
        org = _org(client, credits="1000")
        with caplog.at_level(logging.INFO, logger="platform.router"):
            _admit(client, meter_key, org["owner"])
        [line] = [r for r in caplog.records
                  if r.getMessage().startswith("sandbox.meter.refused ")]
        assert line.levelno == logging.WARNING
        text_ = line.getMessage()
        assert f"org={org['id']}" in text_
        assert "kind=run" in text_
        assert "reason=sandbox_unpriced" in text_


# ── Done-when 2: an absorbed card bills zero ────────────────────────────────

class TestAnAbsorbedCard:
    def test_it_admits_and_records_one_row_at_zero(self, client, db, meter_key):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        a = _admit(client, meter_key, org["owner"], kind="compute", budget_s=30)
        assert a.status_code == 200, a.text
        body = a.json()
        assert body["hold_credits"] == "0.0000"
        assert body["request_id"].startswith("sbx-compute-")
        assert body["organization_id"] == org["id"]
        assert body["organization_slug"] == org["slug"]

        r = _record(client, meter_key, org["owner"], body["request_id"],
                    kind="compute", seconds=12)
        assert r.status_code == 200, r.text
        assert r.json()["billed_credits"] == "0.0000"
        assert r.json()["recorded"] is True

        rows = _usage(db, org["id"])
        assert len(rows) == 1
        row = rows[0]
        assert (row.task, row.unit, row.tier) == ("sandbox", "seconds", "tier-sandbox")
        assert Decimal(row.billed_credits) == 0
        assert Decimal(row.quantity) == 12
        assert row.refusal_reason is None
        assert row.user_email == org["owner"]
        assert row.member_proven is True  # PLN-6a: the door refuses any other
        # No credit moved: no hold, no draw and no release. The org of the
        # step lives in `sandbox_step`, so no zero row reaches the ledger.
        assert _ledger(db, org["id"]) == []


# ── Done-when 3: a priced card draws once ───────────────────────────────────

class TestAPricedCard:
    def test_billed_is_the_floor_of_seconds_times_rate(self, client, db, meter_key):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        a = _admit(client, meter_key, org["owner"], kind="build", budget_s=100)
        assert a.status_code == 200, a.text
        rid = a.json()["request_id"]
        # The hold is the most the record can bill: (100 + 60) x 0.5.
        assert a.json()["hold_credits"] == "80.0000"

        r = _record(client, meter_key, org["owner"], rid, kind="build", seconds=7)
        assert r.status_code == 200, r.text
        assert r.json()["billed_credits"] == "3.5000"

        ledger = _ledger(db, org["id"])
        assert ledger == [
            ("hold", Decimal("-80.0000"), rid),
            ("usage", Decimal("-3.5000"), rid),
            ("release", Decimal("80.0000"), rid),
        ]

    def test_the_floor_lifts_a_small_step(self, client, db, meter_key, monkeypatch):
        """``floor_charge`` applies. The owner arms it, so the test sets it."""
        monkeypatch.setenv("CUSTOMER_CONSOLE_MIN_CHARGE_CREDITS", "5")
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        r = _record(client, meter_key, org["owner"], rid, seconds=2)
        assert r.json()["billed_credits"] == "5.0000"

    def test_a_replay_draws_nothing_and_answers_the_first_figure(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        first = _record(client, meter_key, org["owner"], rid, seconds=9)
        before = _ledger(db, org["id"])

        again = _record(client, meter_key, org["owner"], rid, seconds=999)
        assert again.status_code == 200, again.text
        assert again.json()["recorded"] is False
        assert again.json()["billed_credits"] == first.json()["billed_credits"] == "4.5000"
        assert _ledger(db, org["id"]) == before
        assert len(_usage(db, org["id"])) == 1

    def test_a_step_past_its_budget_bills_the_hold_and_no_more(
        self, client, db, meter_key
    ):
        """The clamp: ``budget_s`` plus 60. The hold carries it to the record."""
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        a = _admit(client, meter_key, org["owner"], budget_s=10)
        rid = a.json()["request_id"]
        assert a.json()["hold_credits"] == "35.0000"
        r = _record(client, meter_key, org["owner"], rid, seconds=500)
        assert r.json()["billed_credits"] == "35.0000"

    def test_the_run_id_reaches_the_row(self, client, db, meter_key):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        run = str(uuid.uuid4())
        rid = _admit(client, meter_key, org["owner"], run_id=run).json()["request_id"]
        # The record names no run. The run is the admit's (review F1).
        r = _record(client, meter_key, org["owner"], rid, seconds=4)
        assert r.status_code == 200, r.text
        with db.begin() as c:
            spent = store.run_spend(c, org_id=org["id"], run_id=run)
        assert spent == Decimal("2.0000")

    def test_the_record_body_cannot_name_a_run(self, client, db, meter_key):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"], run_id="run-a").json()["request_id"]
        r = _record(client, meter_key, org["owner"], rid, seconds=4, run_id="run-b")
        assert r.status_code == 422, r.text
        assert _usage(db, org["id"]) == []


# ── Done-when 4: the body, the key and the member ───────────────────────────

class TestTheBody:
    @pytest.mark.parametrize("seconds", [-1, 3661, 1.5, "7", True])
    def test_a_bad_seconds_is_422(self, client, db, meter_key, seconds):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        r = _record(client, meter_key, org["owner"], rid, seconds=seconds)
        assert r.status_code == 422, r.text
        assert _usage(db, org["id"]) == []

    @pytest.mark.parametrize("budget_s", [0, -5, 3601, 2.5])
    def test_a_bad_budget_is_422(self, client, db, meter_key, budget_s):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        r = _admit(client, meter_key, org["owner"], budget_s=budget_s)
        assert r.status_code == 422, r.text
        assert _ledger(db, org["id"]) == []

    def test_a_kind_that_is_not_the_request_kind_is_422(self, client, db, meter_key):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        rid = _admit(client, meter_key, org["owner"], kind="run").json()["request_id"]
        r = _record(client, meter_key, org["owner"], rid, kind="build")
        assert r.status_code == 422, r.text

    @pytest.mark.parametrize("rid", ["rtr-abc", "sbx-run-not-a-uuid", ""])
    def test_a_request_id_of_another_shape_is_422(self, client, db, meter_key, rid):
        org = _org(client, credits="10")
        assert _record(client, meter_key, org["owner"], rid).status_code == 422

    @pytest.mark.parametrize("field", [
        {"organization_id": "00000000-0000-0000-0000-000000000000"},
        {"org_slug": "other"},
        {"credits": "0"},
    ])
    def test_a_body_that_names_an_org_or_a_price_is_422(
        self, client, db, meter_key, field
    ):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        assert _admit(client, meter_key, org["owner"], **field).status_code == 422


class TestTheKey:
    def test_a_key_without_sandbox_meter_is_403_and_names_it(self, client, db):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        serve = _key(db, [RESOLVE_CAPABILITY, SERVE_CAPABILITY])
        for door in (ADMIT, RECORD):
            r = client.post(door, headers=_headers(serve, org["owner"]), json={})
            assert r.status_code == 403, r.text
            assert "sandbox_meter" in r.json()["detail"]

    def test_the_internal_token_is_401(self, client, db):
        org = _org(client, credits="10")
        h = {"Authorization": f"Bearer {INTERNAL}", "X-CC-Member": org["owner"],
             "X-CC-Member-Proven": "1"}
        for door in (ADMIT, RECORD):
            assert client.post(door, headers=h, json={}).status_code == 401

    def test_an_org_key_is_401(self, client, db):
        org = _org(client, credits="10")
        k = client.post("/keys", headers=OP, json={"org_slug": org["slug"]})
        h = _headers(k.json()["token"], org["owner"])
        for door in (ADMIT, RECORD):
            assert client.post(door, headers=h, json={}).status_code == 401

    def test_the_operator_token_is_403(self, client, db):
        for door in (ADMIT, RECORD):
            r = client.post(door, headers=OP, json={})
            assert r.status_code == 403, r.text


class TestTheMember:
    def test_a_member_with_no_org_is_403(self, client, db, meter_key):
        _card(db, "absorbed")
        r = _admit(client, meter_key, f"ghost-{uuid.uuid4().hex[:6]}@example.com")
        assert r.status_code == 403, r.text

    def test_an_unproven_member_is_403(self, client, db, meter_key):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        r = _admit(client, meter_key, org["owner"], proven=False)
        assert r.status_code == 403, r.text

    def test_no_member_is_400(self, client, db, meter_key):
        _card(db, "absorbed")
        r = _admit(client, meter_key, None)
        assert r.status_code == 400, r.text

    def test_each_member_bills_their_own_org(self, client, db, meter_key):
        """Two tenants on one box and one key. A wrong pick bills a stranger."""
        _card(db, "absorbed")
        a, b = _org(client, credits="10"), _org(client, credits="10")
        for org in (a, b):
            body = _admit(client, meter_key, org["owner"]).json()
            assert body["organization_id"] == org["id"]
            assert body["organization_slug"] == org["slug"]


# ── Done-when 5: the cap, with the spend gate off ───────────────────────────

class TestTheCap:
    def test_a_balance_below_the_grace_is_402_with_a_refusal_row(
        self, client, db, meter_key
    ):
        """A trial org has no grace, so a zero balance is below it."""
        _card(db, "absorbed")
        org = _org(client)
        r = _admit(client, meter_key, org["owner"])
        assert r.status_code == 402, r.text
        assert r.json()["detail"]["reason"] == "insufficient_credits"
        rows = _usage(db, org["id"])
        assert len(rows) == 1
        assert rows[0].refusal_reason == "insufficient_credits"
        assert (rows[0].task, rows[0].tier) == ("sandbox", "tier-sandbox")
        assert Decimal(rows[0].billed_credits) == 0
        assert _ledger(db, org["id"]) == []

    def test_a_hold_the_balance_cannot_cover_is_402_with_a_refusal_row(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        org = _org(client, credits="10")
        r = _admit(client, meter_key, org["owner"], budget_s=3600)
        assert r.status_code == 402, r.text
        assert r.json()["detail"]["reason"] == "insufficient_credits"
        assert [row.refusal_reason for row in _usage(db, org["id"])] == [
            "insufficient_credits"]
        assert _ledger(db, org["id"]) == []

    def test_a_step_near_the_end_reserves_its_whole_price_or_does_not_start(
        self, client, db, meter_key, monkeypatch
    ):
        """Task 7139. The bill stops at the reserve, so a part would be free use."""
        monkeypatch.setenv("CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT", "1")
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=f"chat-{uuid.uuid4()}",
                             credits=Decimal(600), to_last_credit=True)
        r = _admit(client, meter_key, org["owner"], budget_s=600)
        assert r.status_code == 200, r.text
        holds = sorted(-delta for reason, delta, _ in _ledger(db, org["id"]) if reason == "hold")
        assert holds[0] >= 600 * RATE  # the 600 of the chat is the larger one
        # Less than 100 are left. A second step does not fit, and the 800 stay for chat.
        assert _admit(client, meter_key, org["owner"], budget_s=600).status_code == 402
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=f"chat-{uuid.uuid4()}",
                             credits=Decimal(72), to_last_credit=True)

    def test_the_refusal_names_the_credits_that_are_left(
        self, client, db, meter_key, monkeypatch
    ):
        """Task 7139: the reserve of another call is not spent."""
        monkeypatch.setenv("CUSTOMER_CONSOLE_SPEND_TO_LAST_CREDIT", "1")
        _card(db, "priced", RATE)
        org = _org(client, credits="10")
        with pytest.raises(store.HoldRefused):  # until the overlap is full
            for _ in range(20):
                with db.begin() as c:
                    store.place_hold(
                        c, org_id=org["id"], request_id=f"other-{uuid.uuid4()}",
                        credits=Decimal(800), to_last_credit=True)
        r = _admit(client, meter_key, org["owner"], budget_s=3600)
        assert r.status_code == 402, r.text
        assert Decimal(r.json()["detail"]["balance_credits"]) == 10

    def test_a_run_past_its_ceiling_is_403_with_a_refusal_row(
        self, client, db, meter_key
    ):
        _card(db, "absorbed")
        org = _org(client, credits="1000")
        run = str(uuid.uuid4())
        with db.begin() as c:
            store.record_usage(c, org_id=org["id"], request_id=f"seed-{run}",
                               billed_credits=Decimal(500), run_id=run)
        r = _admit(client, meter_key, org["owner"], run_id=run)
        assert r.status_code == 403, r.text
        assert r.json()["detail"]["reason"] == "run_ceiling_exceeded"
        refused = [row for row in _usage(db, org["id"]) if row.refusal_reason]
        assert [(row.refusal_reason, row.run_id) for row in refused] == [
            ("run_ceiling_exceeded", run)]


# ── Review of 2026-12-04: the cap holds for the whole life of a step ────────

def _age_hold(db, org_id: str, rid: str, seconds: int) -> None:
    with db.begin() as c:
        c.execute(text(
            "UPDATE credit_ledger SET created_at = now() - make_interval(secs => :s) "
            "WHERE organization_id = CAST(:o AS uuid) AND ref = :r"),
            {"s": seconds, "o": org_id, "r": rid})


def _balance(db, org_id: str) -> Decimal:
    with db.begin() as c:
        return Decimal(c.execute(text(
            "SELECT COALESCE(SUM(delta), 0) FROM credit_ledger "
            "WHERE organization_id = CAST(:o AS uuid)"), {"o": org_id}).scalar_one())


class TestTheHoldLivesAsLongAsTheStep:
    def test_the_sweep_age_covers_the_queue_the_budget_and_the_slack(self):
        from customer_console import main
        from customer_console.credits import SANDBOX_RECORD_SLACK_S

        life = (main.SANDBOX_MAX_QUEUE_S + main.SANDBOX_MAX_BUDGET_S
                + SANDBOX_RECORD_SLACK_S)
        assert life < main.SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS
        assert main.SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS > (
            main.HOLD_SWEEP_OLDER_THAN_SECONDS)

    def test_the_sweeper_keeps_a_live_sandbox_hold(self, client, db, meter_key):
        """A one-hour step, one hour old. The Router age would free it."""
        from customer_console import main

        _card(db, "priced", RATE)
        org = _org(client, credits="2000")
        rid = _admit(client, meter_key, org["owner"], budget_s=3600).json()["request_id"]
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=f"rtr-{rid}",
                             credits=Decimal(10))
        age = main.HOLD_SWEEP_OLDER_THAN_SECONDS * 2
        assert age < main.SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS
        _age_hold(db, org["id"], rid, age)
        _age_hold(db, org["id"], f"rtr-{rid}", age)

        freed = {f["ref"] for f in main._sweep_holds_once()}

        assert f"rtr-{rid}" in freed, "the Router hold of the same age must go"
        assert rid not in freed
        assert ("release", Decimal("1830.0000"), rid) not in _ledger(db, org["id"])

    def test_the_sweeper_frees_a_sandbox_hold_past_its_own_age(
        self, client, db, meter_key
    ):
        from customer_console import main

        _card(db, "priced", RATE)
        org = _org(client, credits="100")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        _age_hold(db, org["id"], rid, main.SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS + 60)
        assert rid in {f["ref"] for f in main._sweep_holds_once()}

    def test_a_record_after_the_sweep_never_overdraws(self, client, db, meter_key):
        """The reviewer's case: the hold went, the org spent it, then the step
        recorded. It once left the balance at -1100."""
        from customer_console import main

        _card(db, "priced", RATE)
        org = _org(client, credits="2000")
        rid = _admit(client, meter_key, org["owner"], budget_s=3600).json()["request_id"]
        _age_hold(db, org["id"], rid, main.SANDBOX_HOLD_SWEEP_OLDER_THAN_SECONDS + 60)
        main._sweep_holds_once()
        # The freed credits are spent: 1900 of the 2000 go elsewhere.
        with db.begin() as c:
            store.record_usage(c, org_id=org["id"], request_id=f"spent-{rid}",
                               billed_credits=Decimal(1900))

        r = _record(client, meter_key, org["owner"], rid, seconds=3600)

        assert r.status_code == 200, r.text
        assert r.json()["billed_credits"] == "100.0000"
        assert _balance(db, org["id"]) == 0


    def test_a_sweep_during_the_record_never_overdraws(
        self, client, db, meter_key, monkeypatch
    ):
        """Review F3: a sweep that lands after the record starts and before
        its draw. A "released" flag read before the draw went stale, and the
        balance fell to -1700."""
        from customer_console import main

        _card(db, "priced", RATE)
        org = _org(client, credits="2000")
        rid = _admit(client, meter_key, org["owner"], budget_s=3600).json()["request_id"]
        real = store.sandbox_step

        def step_then_sweep_and_spend(conn, *, request_id):
            step = real(conn, request_id=request_id)
            with db.begin() as side:
                store.release_hold(side, org_id=org["id"], request_id=rid)
                store.record_usage(side, org_id=org["id"],
                                   request_id=f"spent-{rid}",
                                   billed_credits=Decimal(1900))
            return step

        monkeypatch.setattr(main.store, "sandbox_step", step_then_sweep_and_spend)
        r = _record(client, meter_key, org["owner"], rid, seconds=3600)

        assert r.status_code == 200, r.text
        assert r.json()["billed_credits"] == "100.0000"
        assert _balance(db, org["id"]) == 0


class TestTheRecordBillsTheOrgOfTheHold:
    def test_a_suspend_after_the_admit_does_not_make_the_step_free(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        with db.begin() as c:
            c.execute(text("UPDATE organization SET status = 'suspended' "
                           "WHERE id = CAST(:o AS uuid)"), {"o": org["id"]})

        r = _record(client, meter_key, org["owner"], rid, seconds=10)

        assert r.status_code == 200, r.text
        assert r.json()["billed_credits"] == "5.0000"
        assert r.json()["organization_id"] == org["id"]
        assert [row.request_id for row in _usage(db, org["id"])] == [rid]

    def test_a_member_who_moved_bills_the_org_of_the_admit(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        a, b = _org(client, credits="1000"), _org(client, credits="1000")
        member = a["owner"]
        rid = _admit(client, meter_key, member).json()["request_id"]
        # The member leaves A and joins B on the same box.
        with db.begin() as c:
            ident = c.execute(text(
                "SELECT id FROM user_identity WHERE email = :e"), {"e": member},
            ).scalar_one()
            c.execute(text(
                "DELETE FROM org_membership WHERE user_identity_id = :i"),
                {"i": ident})
            c.execute(text(
                "INSERT INTO org_membership (organization_id, user_identity_id, "
                " role, status) VALUES (CAST(:o AS uuid), :i, 'member', 'active')"),
                {"o": b["id"], "i": ident})

        r = _record(client, meter_key, member, rid, seconds=10)

        assert r.status_code == 200, r.text
        assert r.json()["organization_id"] == a["id"]
        assert r.json()["organization_slug"] == a["slug"]
        assert [row.request_id for row in _usage(db, a["id"])] == [rid]
        assert _usage(db, b["id"]) == []

    def test_a_record_with_no_admit_is_409_and_bills_nobody(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = f"sbx-run-{uuid.uuid4()}"

        r = _record(client, meter_key, org["owner"], rid, seconds=10)

        assert r.status_code == 409, r.text
        assert r.json()["detail"] == {"reason": "sandbox_no_admit"}
        with db.begin() as c:
            assert c.execute(text(
                "SELECT count(*) FROM usage_event WHERE request_id = :r"),
                {"r": rid}).scalar_one() == 0
        assert _ledger(db, org["id"]) == []

    def test_a_key_of_another_box_cannot_record_the_step(self, client, db, meter_key):
        """Review F1: a second box's key with a stranger member once billed
        another box's step (200, billed 50)."""
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        with db.begin() as c:
            other_box = ensure_deployment(c, label="sandbox-meter-suite-box-2")
            other_key = mint_deployment_key(
                c, deployment_id=str(other_box), capabilities=[SANDBOX_METER_CAPABILITY])
        for member in ("stranger@elsewhere.example", org["owner"]):
            r = _record(client, other_key, member, rid, seconds=10)
            assert r.status_code == 409, r.text
            assert r.json()["detail"] == {"reason": "sandbox_no_admit"}
        assert _usage(db, org["id"]) == []
        assert [row[0] for row in _ledger(db, org["id"])] == ["hold"]

    def test_another_member_on_the_same_box_cannot_record_the_step(
        self, client, db, meter_key
    ):
        _card(db, "priced", RATE)
        a, b = _org(client, credits="1000"), _org(client, credits="1000")
        rid = _admit(client, meter_key, a["owner"]).json()["request_id"]
        r = _record(client, meter_key, b["owner"], rid, seconds=10)
        assert r.status_code == 409, r.text
        assert _usage(db, a["id"]) == [] and _usage(db, b["id"]) == []

    def test_the_member_match_ignores_case(self, client, db, meter_key):
        _card(db, "priced", RATE)
        org = _org(client, credits="1000")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        r = _record(client, meter_key, org["owner"].upper(), rid, seconds=10)
        assert r.status_code == 200, r.text

    def test_one_request_id_names_one_step(self, client, db, meter_key):
        """Review F4. The step row's key is the id, so a second row with the
        same id cannot exist, and the record never picks between two orgs."""
        from sqlalchemy.exc import IntegrityError

        _card(db, "absorbed")
        a, b = _org(client, credits="10"), _org(client, credits="10")
        rid = _admit(client, meter_key, a["owner"]).json()["request_id"]
        with pytest.raises(IntegrityError), db.begin() as c:
            store.insert_sandbox_step(
                c, request_id=rid, org_id=b["id"], deployment_id=_deployment_id(db),
                member=b["owner"], run_id=None, kind="run", budget_s=30)

    def test_the_record_still_needs_a_proven_member(self, client, db, meter_key):
        _card(db, "absorbed")
        org = _org(client, credits="10")
        rid = _admit(client, meter_key, org["owner"]).json()["request_id"]
        h = _headers(meter_key, org["owner"], proven=False)
        r = client.post(RECORD, headers=h, json={
            "request_id": rid, "kind": "run", "seconds": 1, "outcome": "ok"})
        assert r.status_code == 403, r.text
        assert _usage(db, org["id"]) == []


# ── Done-when 6 (half): the catalog does not flag the new task ──────────────

class TestTheCatalogHealth:
    def test_neither_gap_read_flags_sandbox(self, db):
        """No model serves ``sandbox`` and none is bound, so neither gap shows."""
        from customer_console.catalog import unbound_capabilities, unserved_bindings

        with db.begin() as c:
            caps = [tuple(r) for r in c.execute(
                text("SELECT model, task FROM model_capability"))]
            # An unbound tier is a row whose `model` is NULL (task 4433).
            # The gap reads take bound pairs only.
            binds = [tuple(r) for r in c.execute(
                text("SELECT model, task FROM tier_binding "
                     "WHERE model IS NOT NULL"))]
        flagged = unbound_capabilities(caps, binds) + unserved_bindings(caps, binds)
        assert [g for g in flagged if g["task"] == "sandbox"] == []


# ── The hand-lists defend themselves ─────────────────────────────────────────

class TestThisSuiteIsRegistered:
    def test_this_suite_is_named_in_the_ci_skip_guard(self):
        assert "tests/unit/test_customer_console_sandbox_meter.py" in r8_lists.must_run()

    def test_this_suite_is_named_in_the_owning_spec_verify_block(self):
        spec = (_ROOT / "project-docs/specs/agent_sandbox.md").read_text(
            encoding="utf-8")
        assert "tests/unit/test_customer_console_sandbox_meter.py" in spec
