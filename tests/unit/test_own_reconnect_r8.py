"""R8: the Reconnect rows read the real mailbox and calendar rows (OB-16a, §12.5).

Against a real Postgres with the whole ladder, through the real provider run. An
account that needs a new sign-in gives its owner one row, and a reconnect removes
it on the next read. A colleague, a reader of a shared mailbox and another
organization get none.
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_setup_status_r8 import _addr, _admin_dsn, _app_dsn, _new_org, _seed_member

pytestmark = _DB_GATE

REFUSED = "Provider authentication failed"
BUSY = "Client error '429 Too Many Requests' for url 'https://graph.microsoft.com/v1.0/me'"
SOURCES = ("own_mailboxes", "own_calendars")


@pytest.fixture
def db(promoted, monkeypatch):  # noqa: F811 — a fixture
    for name in ("own_reconnect_orgs", "calendar_sync_read"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    monkeypatch.setattr(get_settings(), "calendar_sync_members", "", raising=False)
    return promoted


def _mailbox(db: Any, org: str, owner: str, *, error: str | None = REFUSED,
             shared: bool = False) -> str:
    box = str(uuid.uuid4())
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            "credentials_encrypted, organization_id, sync_status, sync_error, shared_since) "
            "VALUES (CAST(:i AS uuid), :u, 'imap', :a, 'x', CAST(:o AS uuid), :s, :e, "
            "CASE WHEN :shared THEN now() END)"),
            {"i": box, "u": owner, "a": f"box.{box[:8]}@ob16.test", "o": org,
             "s": "error" if error else "idle", "e": error, "shared": shared})
    return box


def _calendar(db: Any, org: str, owner: str, status: str = "needs_reconnect") -> str:
    with db.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO integration_connections (organization_id, provider, owning_app, "
            "scope_kind, member_email, status, connected_by, last_error) VALUES "
            "(CAST(:o AS uuid), 'google_calendar', 'calendar', 'member', :m, :s, :m, "
            "'invalid_grant') RETURNING id"), {"o": org, "m": owner, "s": status}).scalar())


async def _bell(org: str, email: str) -> tuple[dict[str, dict], dict[str, str]]:
    from gateway.routes.shell import needs

    user = UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:email", "feature:tasks"], roles=["member"]))
    token = bind_tenant(org)
    try:
        run = await needs.run_providers(
            user, [needs.REGISTRY[s] for s in SOURCES], budget_s=20.0, timeout_s=20.0,
            event="shell.needs")
    finally:
        release_tenant(token)
    answer = needs.needs_answer(run, needs.DEFAULT_LIMIT)
    return {i["id"]: i for i in answer["items"]}, answer["sources"]


async def test_a_dead_account_gives_its_owner_one_row_and_a_reconnect_removes_it(db) -> None:
    org, me, colleague = _new_org(db), _addr(), _addr()
    _seed_member(db, org, me)
    _seed_member(db, org, colleague)
    box, cal = _mailbox(db, org, me), _calendar(db, org, me)
    async with tenant_engine_scope(_app_dsn(db)):
        mine, sources = await _bell(org, me)
        theirs, _ = await _bell(org, colleague)
        with db.admin_engine.begin() as c:  # the loop tries the dead mailbox again
            c.execute(text("UPDATE email_accounts SET sync_status = 'syncing' "
                           "WHERE id = CAST(:i AS uuid)"), {"i": box})
        during, _ = await _bell(org, me)
        with db.admin_engine.begin() as c:
            c.execute(text("UPDATE email_accounts SET sync_status = 'idle', sync_error = NULL "
                           "WHERE id = CAST(:i AS uuid)"), {"i": box})
            c.execute(text("UPDATE integration_connections SET status = 'connected', "
                           "last_error = NULL WHERE id = CAST(:i AS uuid)"), {"i": cal})
        after, _ = await _bell(org, me)
    assert set(mine) == {f"own_account:email:{box}", f"own_account:calendar:{cal}"}
    assert sources == dict.fromkeys(SOURCES, "ok")
    row = mine[f"own_account:email:{box}"]
    assert row["href"] == f"/email?account={box}" and row["at"]
    assert REFUSED not in str(mine) and "invalid_grant" not in str(mine)
    assert during == mine, "the row goes away while the loop tries again"
    assert theirs == {} and after == {}


async def test_only_a_failed_sign_in_counts(db) -> None:
    """A 429 and a healthy account need no act of the member. A calendar that the
    member disconnected is no failure."""
    org, me = _new_org(db), _addr()
    _mailbox(db, org, me, error=BUSY)
    _mailbox(db, org, me, error=None)
    _calendar(db, org, me, "disconnected")
    async with tenant_engine_scope(_app_dsn(db)):
        rows, sources = await _bell(org, me)
    assert rows == {} and sources == dict.fromkeys(SOURCES, "ok")


async def test_a_shared_mailbox_gives_no_row_to_a_reader_or_its_connector(db) -> None:
    org, me, reader = _new_org(db), _addr(), _addr()
    _seed_member(db, org, reader)
    box = _mailbox(db, org, me, shared=True)
    with db.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_mailbox_grants (account_id, organization_id, subject, level, "
            "created_by) VALUES (CAST(:b AS uuid), CAST(:o AS uuid), :s, 'read', :g)"),
            {"b": box, "o": org, "s": reader, "g": me})
    async with tenant_engine_scope(_app_dsn(db)):
        assert (await _bell(org, reader))[0] == {}
        assert (await _bell(org, me))[0] == {}


@pytest.mark.parametrize("role", ["app", "owner"])
async def test_an_account_of_another_org_gives_no_row(db, role) -> None:
    """``owner`` bypasses RLS, so the predicate of each read is the fence there."""
    here, there, me = _new_org(db), _new_org(db), _addr()
    _mailbox(db, there, me)
    _calendar(db, there, me)
    async with tenant_engine_scope(_app_dsn(db) if role == "app" else _admin_dsn(db)):
        assert (await _bell(here, me))[0] == {}
        assert len((await _bell(there, me))[0]) == 2
