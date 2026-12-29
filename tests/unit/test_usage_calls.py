"""Which tier and which vendor model served each call (task 156).

Spec: ``ai_metering_and_analytics.md`` §5, O4. R8: the order, the cursor and the
filters are what Postgres does, so each test runs on a real one.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_usage_calls.py -v -rs
"""
from __future__ import annotations

import os
import uuid
from decimal import Decimal

import pytest

pytest.importorskip("sqlalchemy")
from sqlalchemy import create_engine, text

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
pytestmark = pytest.mark.skipif(not _URL, reason="CUSTOMER_CONSOLE_DATABASE_URL unset — R8")

URL = "/admin/usage/calls"
FLASH, PRO = "gemini/gemini-3.5-flash", "vertex_ai/gemini-3.5-pro"


@pytest.fixture(scope="module")
def db():
    eng = create_engine(_URL, future=True)
    with eng.begin() as c:
        apply_ladder(c)
        ensure_deployment(c)
    yield eng
    eng.dispose()


@pytest.fixture
def op(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "test-operator-token")
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", "test-enc-key-not-real")
    return {"Authorization": "Bearer test-operator-token"}


@pytest.fixture
def client(db):
    from customer_console.main import app
    from fastapi.testclient import TestClient

    return TestClient(app)


def _org(client, op) -> str:
    slug = f"calls-{uuid.uuid4().hex[:8]}"
    r = client.post("/orgs/provision", headers=op, json={
        "slug": slug, "name": "N", "owner_email": f"o@{slug}.com",
        "deployment_label": DEFAULT_DEPLOYMENT_LABEL})
    assert r.status_code == 200, r.text
    return slug


def _call(db, slug: str, *, ago: str = "1 hour", **over) -> None:
    row = {"tier": "tier-fast", "model": FLASH, "rank": 1, "module": "crm", "credits": "2",
           "cost": "0.01", "refusal": None, "email": "dana@acme.example", "task": "chat", **over}
    with db.begin() as c:
        c.execute(text(
            "INSERT INTO usage_event (organization_id, request_id, created_at, tier, model, "
            "served_rank, module_slug, billed_credits, provider_cost_usd, refusal_reason, "
            "user_email, task, prompt_tokens, completion_tokens) "
            "SELECT id, :rid, now() - CAST(:ago AS interval), :tier, :model, :rank, :module, "
            ":credits, :cost, :refusal, :email, :task, 100, 20 "
            "FROM organization WHERE slug = :slug"),
            {**row, "ago": ago, "slug": slug, "rid": uuid.uuid4().hex})


def _read(client, op, slug: str, **params):
    r = client.get(URL, headers=op, params={"org_slug": slug, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _bind(db, tier: str, *chain: tuple[str, str]) -> None:
    with db.begin() as c:
        for rank, (task, model) in enumerate(chain, 1):
            c.execute(text(
                "INSERT INTO tier_binding (tier, task, rank, model) VALUES (:t, :k, :r, :m)"),
                {"t": tier, "k": task, "r": rank, "m": model})


def _by(totals) -> dict:
    return {t["key"]: (t["calls"], Decimal(t["credits"])) for t in totals}


def test_a_call_names_its_tier_and_the_model_that_served_it(client, op, db):
    slug = _org(client, op)
    _call(db, slug, tier="tier-pro", model=PRO, rank=2)
    [call] = _read(client, op, slug)["calls"]
    assert (call["tier"], call["model"], call["rank"]) == ("tier-pro", PRO, 2)
    assert (call["module"], call["task"], Decimal(call["costUsd"])) == ("crm", "chat", Decimal("0.01"))


def test_the_totals_count_each_tier_and_each_model(client, op, db):
    """One tier had two models in the period, and the history keeps both."""
    slug = _org(client, op)
    _call(db, slug, model=PRO, ago="3 days")
    _call(db, slug)
    _call(db, slug)
    _call(db, slug, tier=None, model=None)
    got = _read(client, op, slug)
    assert _by(got["tiers"]) == {"tier-fast": (3, 6), None: (1, 2)}
    assert _by(got["models"]) == {FLASH: (2, 4), PRO: (1, 2), None: (1, 2)}


def test_a_refusal_is_no_call_and_another_customer_is_not_here(client, op, db):
    slug, other = _org(client, op), _org(client, op)
    with db.connect() as c:
        reason = c.execute(text(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
            "WHERE conname = 'usage_event_refusal_reason_known'")).scalar_one().split("'")[1]
    _call(db, slug, refusal=reason)
    _call(db, other)
    got = _read(client, op, slug)
    assert (got["calls"], got["tiers"], got["models"]) == ([], [], [])


def test_no_answer_names_a_person_or_the_app_of_a_customer(client, op, db):
    slug = _org(client, op)
    _call(db, slug, module="app:salary-planner")
    _call(db, slug, module="some free text")
    r = client.get(URL, headers=op, params={"org_slug": slug})
    assert "dana" not in r.text and "salary" not in r.text and "free text" not in r.text
    assert {c["module"] for c in r.json()["calls"]} == {"custom-app", None}


def test_the_answer_has_no_field_for_a_person_or_a_text(client, op, db):
    """🔴 A new field here is a decision about privacy, so it must fail first."""
    slug = _org(client, op)
    _call(db, slug)
    got = _read(client, op, slug)
    assert set(got) == {"orgSlug", "windowDays", "tiers", "models", "calls", "nextCursor"}
    assert set(got["calls"][0]) == {
        "id", "hour", "tier", "model", "task", "rank", "backup", "module", "credits",
        "costUsd", "costSource", "byok", "inputTokens", "outputTokens", "cachedTokens",
        "quantity", "unit"}
    assert set(got["tiers"][0]) == {"key", "calls", "credits", "costUsd"}


def test_the_time_is_the_hour_in_india_and_never_exact(client, op, db):
    slug = _org(client, op)
    _call(db, slug)
    _call(db, slug)
    with db.begin() as c:
        c.execute(text(
            "UPDATE usage_event SET created_at = date_trunc('day', now()) - interval '29 min 7 s' "
            "WHERE organization_id = (SELECT id FROM organization WHERE slug = :s)"), {"s": slug})
    r = client.get(URL, headers=op, params={"org_slug": slug, "limit": 1})
    # 23:30:53 UTC is 05:00:53 in India, so the hour there starts at 23:30 UTC.
    assert r.json()["calls"][0]["hour"][11:19] in ("23:30:00", "05:00:00")
    assert uuid.UUID(r.json()["nextCursor"]) and ":53" not in r.text and ":07" not in r.text


def test_a_backup_is_a_failure_and_not_only_a_rank(client, op, db):
    """🔴 H-82. An image call skips a model that reads no images, and nothing failed."""
    slug, tier = _org(client, op), f"tier-t{uuid.uuid4().hex[:6]}"
    _bind(db, tier, ("chat", FLASH), ("chat", PRO))
    for task, rank in (("chat", 1), ("chat", 2), ("vision", 2)):
        _call(db, slug, tier=tier, task=task, rank=rank)
    got = {(c["task"], c["rank"]): c["backup"] for c in _read(client, op, slug)["calls"]}
    assert got == {("chat", 1): False, ("chat", 2): True, ("vision", 2): False}


def test_a_sandbox_step_is_no_model_call(client, op, db):
    from customer_console.credits import SANDBOX_TASK

    slug = _org(client, op)
    _call(db, slug, tier="tier-sandbox", model=None, task=SANDBOX_TASK)
    got = _read(client, op, slug)
    assert (got["calls"], got["tiers"], got["models"]) == ([], [], [])


def test_a_cursor_of_another_customer_opens_nothing(client, op, db):
    slug, other = _org(client, op), _org(client, op)
    _call(db, slug)
    _call(db, other)
    foreign = _read(client, op, other)["calls"][0]["id"]
    assert _read(client, op, slug, cursor=foreign)["calls"] == []


def test_the_pages_hold_each_call_once_also_with_one_time(client, op, db):
    """Five calls share one stamp, so only the id keeps them apart."""
    slug = _org(client, op)
    for _ in range(5):
        _call(db, slug)
    with db.begin() as c:
        c.execute(text(
            "UPDATE usage_event SET created_at = date_trunc('hour', now()) - interval '1 hour' "
            "WHERE organization_id = (SELECT id FROM organization WHERE slug = :s)"), {"s": slug})
    seen, cursor, pages = [], None, 0
    while pages < 9:
        got = _read(client, op, slug, limit=2, **({"cursor": cursor} if cursor else {}))
        assert (got["tiers"] is None) == bool(cursor)
        seen += [c["id"] for c in got["calls"]]
        pages, cursor = pages + 1, got["nextCursor"]
        if cursor is None:
            break
    assert (pages, len(seen), len(set(seen))) == (3, 5, 5)


def test_a_filter_narrows_the_list_and_not_the_totals(client, op, db):
    slug = _org(client, op)
    _call(db, slug)
    _call(db, slug, tier="tier-pro", model=PRO)
    got = _read(client, op, slug, tier="tier-pro")
    assert [c["model"] for c in got["calls"]] == [PRO] and len(got["tiers"]) == 2
    assert [c["tier"] for c in _read(client, op, slug, model=FLASH)["calls"]] == ["tier-fast"]
    assert _read(client, op, slug, tier="tier-pro", model=FLASH)["calls"] == []


def test_the_period_cuts_the_list_and_the_totals(client, op, db):
    slug = _org(client, op)
    _call(db, slug, ago="10 days")
    assert _read(client, op, slug, days=7)["calls"] == [] == _read(client, op, slug, days=7)["tiers"]
    assert len(_read(client, op, slug, days=30)["calls"]) == 1


def test_the_start_date_of_the_customer_cuts_the_list_and_the_totals(client, op, db):
    """After a clean start (OPC-8), Usage and Money count from that day. So does this."""
    slug = _org(client, op)
    _call(db, slug, ago="10 days")
    _call(db, slug)
    with db.begin() as c:
        c.execute(text(
            "UPDATE organization SET counts_from = date_trunc('day', now() - interval '5 days', "
            "'Asia/Kolkata') WHERE slug = :s"), {"s": slug})
    for window in ({}, {"days": 90}):
        got = _read(client, op, slug, **window)
        assert len(got["calls"]) == 1 == got["tiers"][0]["calls"] == got["models"][0]["calls"]
        got = _read(client, op, slug, older="true", **window)
        assert len(got["calls"]) == 2 == got["tiers"][0]["calls"]
    assert len(_read(client, op, slug, days=3)["calls"]) == 1


def test_no_cost_on_record_is_not_a_cost_of_zero(client, op, db):
    slug = _org(client, op)
    _call(db, slug, cost=None)
    got = _read(client, op, slug)
    assert got["calls"][0]["costUsd"] is None and got["tiers"][0]["costUsd"] is None
    _call(db, slug)
    assert Decimal(_read(client, op, slug)["tiers"][0]["costUsd"]) == Decimal("0.01")


def test_the_door(client, op):
    from customer_console import operator_roles

    slug = _org(client, op)
    operator_roles.check_route("viewer", "GET", URL)
    # Our cost shows to the roles that see it on Money, and to no other one.
    rules = operator_roles.MATRIX
    assert rules[("GET", URL)] == rules[("GET", "/admin/usage/breakdown")]
    assert rules[("GET", URL)].min_role == rules[("GET", "/admin/usage/orgs")].min_role
    key = client.post("/keys", headers=op, json={"org_slug": slug}).json()["token"]
    r = client.get(URL, headers={"Authorization": f"Bearer {key}"}, params={"org_slug": slug})
    assert r.status_code in (401, 403)
    assert client.get(URL, headers=op, params={"org_slug": "no-such-org"}).status_code == 404
    assert client.get(URL, headers=op, params={"org_slug": slug, "cursor": "x"}).status_code == 422
