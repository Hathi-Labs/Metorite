"""How a new company starts, on a real Postgres (OPC-9, task 7055).

Spec: ``project-docs/specs/operator_console_money.md`` §3b.

Two settings of the deployment hold the free credits and a fixed last day of
the trial. The create act has two arms, the staff form and the self sign-up,
and each rule here must hold on both.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "")

pytestmark = pytest.mark.skipif(
    not _URL, reason="R8 requires a REAL Postgres; set CUSTOMER_CONSOLE_DATABASE_URL"
)

TOKEN = "op-token-for-tests"
IST = ZoneInfo("Asia/Kolkata")
CREDITS = "CUSTOMER_CONSOLE_STARTER_CREDITS"
ENDS_ON = "CUSTOMER_CONSOLE_TRIAL_ENDS_ON"


@pytest.fixture(scope="module")
def db():
    from sqlalchemy import create_engine

    from tests.unit._customer_console_ladder import apply_ladder

    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    yield eng
    eng.dispose()


@pytest.fixture()
def client(db, monkeypatch):
    from customer_console.main import app
    from fastapi.testclient import TestClient

    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_STARTER_DAILY_CAP", "0")
    monkeypatch.delenv(CREDITS, raising=False)
    monkeypatch.delenv(ENDS_ON, raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture(params=["staff form", "self sign-up"])
def create(request, client, db):
    """Create a company through one arm. Returns its slug, or creates it again."""
    from customer_console.auth import PROVISION_CAPABILITY

    from tests.unit._customer_console_ladder import (
        DEFAULT_DEPLOYMENT_LABEL,
        ensure_deployment,
        mint_deployment_key,
    )

    staff = request.param == "staff form"
    with db.begin() as c:
        deployment = ensure_deployment(c)
        token = TOKEN if staff else mint_deployment_key(
            c, deployment_id=deployment, capabilities=[PROVISION_CAPABILITY])

    def _create(slug: str | None = None) -> str:
        slug = slug or f"new-{uuid.uuid4().hex[:10]}"
        body = {"slug": slug, "name": "New Co", "owner_email": f"o@{slug}.example"}
        if staff:
            body["deployment_label"] = DEFAULT_DEPLOYMENT_LABEL
        r = client.post(
            "/orgs/provision", headers={"Authorization": f"Bearer {token}"}, json=body)
        assert r.status_code == 200, r.text
        return slug

    return _create


def start_of(db, slug: str) -> tuple[datetime, Decimal, list[str]]:
    """The trial end, the balance, and the kind of each lot."""
    from sqlalchemy import text

    with db.begin() as c:
        row = c.execute(
            text(
                "SELECT s.trial_ends_at, s.status, o.id::text AS id, "
                "  (SELECT COALESCE(sum(l.delta), 0) FROM credit_ledger l "
                "   WHERE l.organization_id = o.id) AS balance, "
                "  ARRAY(SELECT source FROM credit_lot b WHERE b.organization_id = o.id) AS lots "
                "FROM organization o JOIN org_subscription s ON s.organization_id = o.id "
                "WHERE o.slug = :s"
            ),
            {"s": slug},
        ).one()
    assert row.status == "trial"
    return row.trial_ends_at, row.balance, list(row.lots)


def is_14_days(end: datetime) -> bool:
    return abs(end - (datetime.now(UTC) + timedelta(days=14))) < timedelta(minutes=5)


def in_days(n: int) -> date:
    return datetime.now(IST).date() + timedelta(days=n)


def test_no_setting_keeps_500_credits_and_14_days(create, db):
    end, balance, lots = start_of(db, create())
    assert is_14_days(end)
    assert (balance, lots) == (Decimal("500"), ["grant"])


def test_the_two_settings_give_the_credits_and_the_whole_last_day(create, db, monkeypatch):
    monkeypatch.setenv(CREDITS, "5000")
    monkeypatch.setenv(ENDS_ON, in_days(90).isoformat())
    end, balance, lots = start_of(db, create())
    assert end.astimezone(IST).replace(tzinfo=None) == datetime.combine(
        in_days(90), datetime.max.time()).replace(microsecond=0)
    assert (balance, lots) == (Decimal("5000"), ["grant"])


@pytest.mark.parametrize(("days", "normal"), [(-1, True), (0, False), (3, False), (729, False)])
def test_the_fixed_day_holds_to_its_end_and_then_the_normal_length_applies(
    create, db, monkeypatch, days, normal
):
    monkeypatch.setenv(ENDS_ON, in_days(days).isoformat())
    end, _, _ = start_of(db, create())
    assert is_14_days(end) is normal
    if not normal:
        assert end.astimezone(IST).date() == in_days(days)


@pytest.mark.parametrize("bad", ["soon", "31-03-2027", "2027-02-30", "9999-12-31", "far"])
def test_a_bad_day_gives_the_normal_length_and_never_breaks_the_create(
    create, db, monkeypatch, bad
):
    monkeypatch.setenv(ENDS_ON, in_days(732).isoformat() if bad == "far" else bad)
    end, _, _ = start_of(db, create())
    assert is_14_days(end)


def test_a_repeat_after_a_new_setting_changes_nothing(create, db, monkeypatch):
    slug = create()
    before = start_of(db, slug)
    monkeypatch.setenv(CREDITS, "5000")
    monkeypatch.setenv(ENDS_ON, in_days(90).isoformat())
    create(slug)
    assert start_of(db, slug) == before


def test_a_create_that_resumes_an_old_company_keeps_its_start(create, db, monkeypatch):
    """With no run row, the repeat goes past the early return and reaches the SQL."""
    from sqlalchemy import text

    monkeypatch.setenv(CREDITS, "0")
    slug = create()
    before = start_of(db, slug)
    assert before[1] == 0
    with db.begin() as c:
        gone = c.execute(
            text("DELETE FROM provisioning_run WHERE idempotency_key = :k"),
            {"k": f"provision:{slug}"},
        )
        assert gone.rowcount == 1
    monkeypatch.setenv(CREDITS, "5000")
    monkeypatch.setenv(ENDS_ON, in_days(90).isoformat())
    create(slug)
    assert start_of(db, slug) == before
