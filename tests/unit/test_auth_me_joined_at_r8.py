"""R8 — ``joined_at`` of ``GET /auth/me`` (THEME-1, task 4966).

``me._joined_at`` reads ``COALESCE(joined_at, created_at)`` of the session
member's ``app_user`` row. The client keys the default colour mode on it.

What this proves against a REAL Postgres (R8), as the NON-privileged role of
the phase-4 rehearsal (``acb_app_h3rls``), with two organizations:

- an invited member who activated later gets the activation time, not the
  invite time;
- a row with no ``joined_at`` gets ``created_at``;
- the read sees the row of the bound organization only (FORCE RLS);
- an address with no row gets None.

A hermetic fake agrees with any SQL it is handed, so the column choice
could not be proved without the database.
"""
from __future__ import annotations

import contextlib
import uuid
from datetime import UTC, datetime

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

INVITED = datetime(2025, 6, 1, 10, 0, tzinfo=UTC)
ACTIVATED = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def _address() -> str:
    return f"joined.{uuid.uuid4().hex[:8]}@theme1.test"


@pytest.fixture
def db(promoted):  # noqa: F811 — a fixture
    made: list[str] = []
    promoted.made = made
    yield promoted
    with promoted.admin_engine.begin() as c:
        for email in made:
            c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": email})


@contextlib.contextmanager
def _tenant(org: str):
    token = bind_tenant(org)
    try:
        yield
    finally:
        release_tenant(token)


def _app_dsn(ns) -> str:
    return ns.app_url.render_as_string(hide_password=False)


def _member(ns, org: str, email: str, joined: datetime | None) -> None:
    ns.made.append(email)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO app_user (email, display_name, role, status, organization_id, "
            "                      created_at, joined_at) "
            "VALUES (:e, :e, 'employee', 'active', CAST(:o AS uuid), :c, :j)"),
            {"e": email, "o": org, "c": INVITED, "j": joined})


async def _read(ns, org: str, email: str) -> str | None:
    from gateway.routes.admin import me

    async with tenant_engine_scope(_app_dsn(ns)):
        with _tenant(org):
            async with me._tenant_session() as s:
                return await me._joined_at(s, email)


async def test_the_activation_time_wins_over_the_invite_time(db) -> None:
    email = _address()
    _member(db, db.org_a, email, ACTIVATED)
    got = await _read(db, db.org_a, email)
    assert got is not None
    assert datetime.fromisoformat(got) == ACTIVATED


async def test_a_row_with_no_activation_time_gives_the_row_time(db) -> None:
    email = _address()
    _member(db, db.org_a, email, None)
    got = await _read(db, db.org_a, email)
    assert got is not None
    assert datetime.fromisoformat(got) == INVITED


async def test_another_organization_never_reads_the_row(db) -> None:
    email = _address()
    _member(db, db.org_a, email, ACTIVATED)
    assert await _read(db, db.org_b, email) is None


async def test_an_address_with_no_row_gives_none(db) -> None:
    assert await _read(db, db.org_a, _address()) is None
