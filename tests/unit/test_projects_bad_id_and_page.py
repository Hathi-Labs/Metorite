"""Task 4513: a bad project id or a huge page answers 4xx or an empty page, never 500.

Found by the SF-9 verifier (task 4317). Two faults:

1. ``load_visible_project`` cast an unparsed ``project_id`` to uuid. Every
   route that scopes by a project calls it first (``scope_clause`` for the
   analytics panels, ``list_tasks`` for ``/projects/tasks``). The database
   refused ``not-a-uuid``, and the answer was 500. It is now 404, the same
   answer as a project the caller cannot see (R5).
2. ``Page`` bounded ``page_size`` but not ``page``. A huge ``page`` gave an
   offset past a Postgres bigint, and the answer was 500. ``Page.offset`` now
   caps at ``MAX_OFFSET``, so a page past the last one is empty.

The hermetic tests prove the 404 comes before any read, and that the routes
reach it. The R8 test proves that Postgres takes the capped offset and refuses
the old one.
"""
from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from gateway.routes.projects import analytics
from gateway.routes.projects.core import MAX_OFFSET, Page, load_visible_project


class _NoDb:
    """A session that fails the test if any SQL reaches it."""

    async def execute(self, *_a, **_k):
        raise AssertionError("a bad id must be refused before any read")


_VIS = SimpleNamespace(params={}, project_clause=lambda: "TRUE")


_GOOD = "0f8e2c1a-3b4d-4e5f-8a9b-0c1d2e3f4a5b"


@pytest.mark.parametrize("bad", [
    "not-a-uuid", "", "1", "' OR 1=1 --", "0" * 40,
    # Python's UUID() takes these, and Postgres refuses them (the verifier's
    # finding). Each one must be 404 too, never a cast error.
    f"urn:uuid:{_GOOD}", f"{_GOOD}\n", "0x" + "a" * 30,
    "1-2345678123456781234567812345678",
    "\uff11" * 8 + _GOOD[8:],  # full-width digits
])
def test_a_bad_id_is_404_before_any_read(bad):
    with pytest.raises(HTTPException) as exc:
        asyncio.run(load_visible_project(_NoDb(), _VIS, bad))
    assert exc.value.status_code == 404
    assert exc.value.detail == "Project not found"


def test_a_good_id_still_reads_and_an_unseen_one_is_the_same_404():
    calls: list[dict] = []

    class _Db:
        async def execute(self, _sql, params):
            calls.append(params)
            return SimpleNamespace(fetchone=lambda: None)

    pid = _GOOD.upper()
    with pytest.raises(HTTPException) as exc:
        asyncio.run(load_visible_project(_Db(), _VIS, pid))
    assert exc.value.status_code == 404
    assert exc.value.detail == "Project not found"
    assert calls == [{"project_id": pid}]


def test_a_uuid_object_still_reads():
    import uuid

    calls: list[dict] = []

    class _Db:
        async def execute(self, _sql, params):
            calls.append(params)
            return SimpleNamespace(fetchone=lambda: SimpleNamespace(id=1))

    asyncio.run(load_visible_project(_Db(), _VIS, uuid.UUID(_GOOD)))
    assert calls == [{"project_id": _GOOD}]


def test_the_offset_is_capped_and_a_normal_page_is_unchanged():
    assert Page(page=1, page_size=50).offset == 0
    assert Page(page=3, page_size=50).offset == 100
    assert Page(page=10**30, page_size=100).offset == MAX_OFFSET
    assert MAX_OFFSET < 2**63  # a Postgres bigint


@pytest.mark.parametrize("route", ["throughput", "finished"])
def test_the_analytics_routes_answer_404_on_a_bad_id(route, monkeypatch):
    @asynccontextmanager
    async def _session(*_a, **_k):
        yield _NoDb()

    async def _vis(_db, _user):
        return _VIS

    monkeypatch.setattr(analytics, "_tenant_session", _session)
    monkeypatch.setattr(analytics, "resolve_visibility", _vis)

    handler = getattr(analytics, route)
    with pytest.raises(HTTPException) as exc:
        asyncio.run(handler(
            project_id="not-a-uuid", include_subtree=True, weeks=4,
            subject=None, user=SimpleNamespace(),
        ))
    assert exc.value.status_code == 404


# ── R8: Postgres takes the capped offset ────────────────────────────────────

_TENANT_URL = os.environ.get("TENANT_LADDER_DATABASE_URL", "").strip()


@pytest.mark.skipif(
    not _TENANT_URL,
    reason="TENANT_LADDER_DATABASE_URL unset. R8 needs a real Postgres, and a skip is not a pass.",
)
def test_postgres_takes_the_capped_offset_and_refuses_the_old_one():
    pytest.importorskip("sqlalchemy")
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import DBAPIError

    eng = create_engine(_TENANT_URL, future=True)
    try:
        huge = Page(page=10**30, page_size=100)
        with eng.connect() as c:
            rows = c.execute(
                text("SELECT 1 FROM generate_series(1, 3) OFFSET :o"),
                {"o": huge.offset},
            ).fetchall()
            assert rows == []
        with eng.connect() as c, pytest.raises(DBAPIError):
            c.execute(
                text("SELECT 1 OFFSET :o"),
                {"o": (huge.page - 1) * huge.page_size},
            )
        with eng.connect() as c, pytest.raises(DBAPIError):
            c.execute(text("SELECT CAST(:p AS uuid)"), {"p": "not-a-uuid"})
    finally:
        eng.dispose()
