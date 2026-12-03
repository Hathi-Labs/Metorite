"""Task 4677: the planned time of a meeting saves (R8).

``POST /notes/meetings`` and ``PATCH /notes/meetings/{id}`` bound
``scheduled_at`` as text into ``CAST(:scheduled AS TIMESTAMPTZ)``. asyncpg
refuses a ``str`` for a timestamptz parameter, so each request with a time
answered 500, and "When" on the Notes prep page saved nothing.

The request models now type the field as ``AwareDatetime``. Pydantic parses
the ISO text, and the route binds a real datetime. A time with no offset gets
422, because the stored instant would depend on the time zone of the session.

The suite runs the REAL ``/notes`` router in-process on a phase-4 promoted
scratch database, as the non-privileged app role, so FORCE RLS binds.

Fences (R7):

* ``notes-scheduled-create``: a create with a time answers 201 and stores that
  instant.
* ``notes-scheduled-patch``: a PATCH with the body that the Notes UI sends
  (``new Date(...).toISOString()``) answers 200, stores that instant, and
  keeps the title. A PATCH with no time keeps the stored time.
* ``notes-scheduled-naive``: a time with no offset gets 422 and writes nothing.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_scheduled_at_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_common.db import bind_tenant, release_tenant
from fastapi import FastAPI, Request
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

MEL = "mel@notes-scheduled-r8.test"

#: The instant of each test, with an offset, as a person in India types it.
WHEN_IST = "2026-12-02T09:00:00+05:30"
WHEN_UTC = datetime(2026, 12, 2, 3, 30, tzinfo=UTC)
#: What the Notes UI sends: ``new Date(local).toISOString()``.
LATER_Z = "2026-12-03T10:15:00.000Z"
LATER_UTC = datetime(2026, 12, 3, 10, 15, tzinfo=UTC)


def _app() -> FastAPI:
    from acb_auth import UserContext, UserRole, build_access, get_current_user
    from gateway.routes.notes import router as notes_router

    mel = UserContext(
        email=MEL, role=UserRole.EMPLOYEE, access=build_access(["feature:notes"]),
    )

    async def who(_request: Request) -> Any:
        return mel

    app = FastAPI()
    app.include_router(notes_router)
    app.dependency_overrides[get_current_user] = who
    return app


@pytest.fixture
def world(promoted):  # noqa: F811
    org = promoted.org_b
    with promoted.admin_engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO app_user (email, display_name, role, status, "
                "organization_id) SELECT :e, :e, 'employee', 'active', "
                "CAST(:o AS uuid) WHERE NOT EXISTS "
                "(SELECT 1 FROM app_user WHERE lower(email) = :e)"
            ),
            {"e": MEL, "o": org},
        )
    yield promoted
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM meeting WHERE owner_email = :e"), {"e": MEL})
        c.execute(text("DELETE FROM app_user WHERE email = :e"), {"e": MEL})


@asynccontextmanager
async def _client(p: Any) -> AsyncIterator[httpx.AsyncClient]:
    token = bind_tenant(p.org_b)
    try:
        url = p.app_url.render_as_string(hide_password=False)
        async with tenant_engine_scope(url):
            # A route error must come back as a 500, not raise in the test.
            transport = httpx.ASGITransport(app=_app(), raise_app_exceptions=False)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://gateway.test",
            ) as client:
                yield client
    finally:
        release_tenant(token)


def _stored(p: Any, mid: str) -> dict[str, Any]:
    with p.admin_engine.connect() as c:
        row = c.execute(
            text("SELECT title, scheduled_at, organization_id::text AS org "
                 "FROM meeting WHERE id = CAST(:m AS uuid)"),
            {"m": mid},
        ).mappings().one()
    return dict(row)


def _count(p: Any) -> int:
    with p.admin_engine.connect() as c:
        return c.execute(
            text("SELECT count(*) FROM meeting WHERE owner_email = :e"), {"e": MEL},
        ).scalar_one()


async def test_r8_a_create_with_a_time_stores_that_instant(world) -> None:
    async with _client(world) as c:
        r = await c.post("/notes/meetings", json={
            "title": "Acme pricing", "platform": "other", "scheduled_at": WHEN_IST,
        })
    assert r.status_code == 201, r.text
    row = _stored(world, r.json()["id"])
    assert row["scheduled_at"] == WHEN_UTC
    assert row["org"] == world.org_b
    assert datetime.fromisoformat(r.json()["scheduled_at"]) == WHEN_UTC


async def test_r8_a_patch_with_the_ui_body_stores_the_time_and_keeps_the_rest(
    world,
) -> None:
    async with _client(world) as c:
        made = await c.post("/notes/meetings", json={
            "title": "Acme pricing", "platform": "other",
        })
        assert made.status_code == 201, made.text
        mid = made.json()["id"]

        r = await c.patch(f"/notes/meetings/{mid}", json={"scheduled_at": LATER_Z})
        assert r.status_code == 200, r.text
        assert _stored(world, mid) == {
            "title": "Acme pricing", "scheduled_at": LATER_UTC, "org": world.org_b,
        }

        # A PATCH with no time keeps the stored time.
        r = await c.patch(f"/notes/meetings/{mid}", json={"title": "Acme, v2"})
        assert r.status_code == 200, r.text
        assert _stored(world, mid)["scheduled_at"] == LATER_UTC
        assert _stored(world, mid)["title"] == "Acme, v2"


async def test_r8_a_time_with_no_offset_gets_422_and_writes_nothing(world) -> None:
    async with _client(world) as c:
        before = _count(world)
        r = await c.post("/notes/meetings", json={
            "title": "No zone", "platform": "other", "scheduled_at": "2026-12-02T09:00:00",
        })
        assert r.status_code == 422, r.text
        assert _count(world) == before

        made = await c.post("/notes/meetings", json={"title": "Zone", "platform": "other"})
        mid = made.json()["id"]
        r = await c.patch(f"/notes/meetings/{mid}",
                          json={"scheduled_at": "2026-12-02T09:00:00"})
        assert r.status_code == 422, r.text
        assert _stored(world, mid)["scheduled_at"] is None


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_notes_scheduled_at_r8.py" in r8_lists.must_run()
