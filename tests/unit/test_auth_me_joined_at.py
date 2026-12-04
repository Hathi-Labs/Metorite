"""THEME-1 (task 4966): ``GET /auth/me`` answers ``joined_at``.

The client keys the default colour mode on it
(``workbench/control_plane/src/lib/theme/defaultMode.ts``). A member who
joined before the cut-over keeps dark, and a new member gets light.
The real-database proof of the SQL is ``test_auth_me_joined_at_r8.py``.

These tests hold three rules:

- the value is ``COALESCE(joined_at, created_at)`` of the SESSION member's
  ``app_user`` row, as ISO 8601. ``created_at`` is the invite time of an
  invited member, so ``joined_at`` (the activation) wins;
- the email comes from the session, never from request input (R5);
- a fault gives ``None`` and never changes the rest of the answer.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

ORG_ID = "00000000-0000-0000-0000-00000000a001"
JOINED = datetime(2025, 6, 1, 10, 0, tzinfo=UTC)


class _Rows:
    def __init__(self, row=None):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class _Savepoint:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _FakeDB:
    def __init__(self, joined=JOINED, fail=False):
        self.joined = joined
        self.fail = fail
        self.calls: list[tuple[str, dict | None]] = []

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.calls.append((sql, params))
        if "FROM app_user" in sql:
            if self.fail:
                raise RuntimeError("relation does not exist")
            return _Rows((self.joined,) if self.joined else None)
        return _Rows({"slug": "acme", "display_name": "Acme"})

    def begin_nested(self):
        return _Savepoint()


@pytest.fixture
def route(monkeypatch):
    from contextlib import asynccontextmanager

    from acb_common import get_settings
    from gateway.routes.admin import me

    box = SimpleNamespace(db=_FakeDB())

    @asynccontextmanager
    async def _session(organization_id=None):
        yield box.db

    async def _org(_db, _user):
        return ORG_ID

    async def _catalog(_db):
        return ["chat"]

    async def _registry(_db, _org_id):
        return {}

    monkeypatch.setattr(me, "_tenant_session", _session)
    monkeypatch.setattr(me, "get_org_id", _org)
    monkeypatch.setattr(me, "_catalog_slugs", _catalog)
    monkeypatch.setattr(me, "_registry_projection", _registry)
    monkeypatch.setattr(me, "_agent_names", lambda: [])
    monkeypatch.setattr(get_settings(), "package_host_orgs", "")
    box.me = me
    return box


def _user():
    from acb_auth import UserContext, UserRole
    from acb_auth.permissions import EffectiveAccess

    return UserContext(
        email="ana@acme.test",
        role=UserRole.EMPLOYEE,
        access=EffectiveAccess(roles=frozenset({"owner"}), role_granted=frozenset({"*"})),
        organization_id=ORG_ID,
    )


def test_joined_at_is_the_member_row_time_in_iso(route):
    body = asyncio.run(route.me.get_me(user=_user()))
    assert body["joined_at"] == JOINED.isoformat()
    assert body["organization"]["slug"] == "acme"


def test_the_read_prefers_the_activation_time(route):
    asyncio.run(route.me.get_me(user=_user()))
    reads = [sql for sql, _ in route.db.calls if "FROM app_user" in sql]
    assert len(reads) == 1
    assert "COALESCE(joined_at, created_at)" in reads[0]


def test_the_email_comes_from_the_session(route):
    asyncio.run(route.me.get_me(user=_user()))
    reads = [p for sql, p in route.db.calls if "FROM app_user" in sql]
    assert reads == [{"e": "ana@acme.test"}]


def test_no_row_gives_none(route):
    route.db = _FakeDB(joined=None)
    body = asyncio.run(route.me.get_me(user=_user()))
    assert body["joined_at"] is None


def test_a_failed_read_gives_none_and_keeps_the_rest(route):
    route.db = _FakeDB(fail=True)
    body = asyncio.run(route.me.get_me(user=_user()))
    assert body["joined_at"] is None
    assert body["organization"]["slug"] == "acme"
