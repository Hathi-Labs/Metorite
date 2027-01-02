"""Tasks 7246 and 7531, R8: a purge deletes the phone and the nudges of a member, on a REAL
Postgres with two organizations (``whatsapp_assistant_channel.md`` §5.3).

The REAL body of the purge runs as the non-privileged app role, with RLS forced. The
same address holds the same phone in both organizations, and a colleague holds a row
in each table too.

Mutations, each red here:

* drop one of the six entries of ``_PURGE_DELETES``:
  ``test_a_purge_deletes_the_phone_and_the_nudges_of_the_member``;
* drop the org from one clause:
  ``test_each_clause_keeps_the_other_org_without_rls``;
* drop ``outbox.STILL_HERE`` from one of the five inserts:
  ``test_a_nudge_after_or_during_a_purge_leaves_no_row``, the case of that insert;
* drop the ``FOR UPDATE`` of the member from ``purge_member_rows``:
  ``test_a_purge_waits_for_a_nudge_that_runs``;
* take that lock before the first delete:
  ``test_a_purge_and_the_usage_job_end_with_no_deadlock``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, release_tenant, tenant_session
from gateway.reach import outbox, requests
from gateway.routes.admin import members as admin
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_wac_bot_link_r8 import (  # noqa: F401  (fixtures used by name)
    _DB_GATE,
    app_engine,
    granted,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
LEAVER, STAYS = f"leaver-{TAG}@purge.test", f"stays-{TAG}@purge.test"

#: The table, and the key of its count in the answer of the purge.
TABLES = {
    "whatsapp_pending_acts": "whatsapp_cards",
    "whatsapp_bot_messages": "whatsapp_messages",
    "whatsapp_member_links": "whatsapp_links",
    "reach_outbox": "nudges",
    "reach_signal_log": "nudge_signals",
    "reach_requests": "nudge_requests",
}


def _seed(c: Any, org: str, email: str, phone: str, *, current: bool) -> None:
    """One row of *email* in each table. The member has a chat in the org."""
    at = {"o": org, "m": email, "p": phone, "k": uuid.uuid4().hex, "cur": current}
    at["s"] = f"chat-{at['k']}"
    c.execute(text("INSERT INTO chat_session (id, organization_id, user_id, agent_name, title) "
                   "VALUES (:s, CAST(:o AS uuid), :m, 'orchestrator', 'WhatsApp')"), at)
    at["l"] = c.execute(text(
        "INSERT INTO whatsapp_member_links (organization_id, member_email, wa_id, status, "
        "is_current, linked_at, opted_in_at) VALUES (CAST(:o AS uuid), :m, :p, 'active', :cur, "
        "now(), now()) RETURNING id::text"), at).scalar_one()
    for sql in (
        "INSERT INTO whatsapp_bot_messages (organization_id, member_email, wa_id, wamid, "
        "chat_session_id) VALUES (CAST(:o AS uuid), :m, :p, :k, :s)",
        "INSERT INTO whatsapp_pending_acts (organization_id, member_email, wa_id, "
        "chat_session_id, link_id, tool_name, arguments, card_text, expires_at) VALUES "
        "(CAST(:o AS uuid), :m, :p, :s, CAST(:l AS uuid), 'make_task', '{}', 'Make it?', "
        "now() + interval '1 hour')",
        "INSERT INTO reach_outbox (organization_id, member_email, kind, dedupe_key, body) "
        "VALUES (CAST(:o AS uuid), :m, 'interrupt', :k, 'Your task is due')",
        "INSERT INTO reach_signal_log (organization_id, member_email, signal_id, fingerprint, "
        "outcome) VALUES (CAST(:o AS uuid), :m, 'tasks:x', :k, 'sent')",
        "INSERT INTO reach_requests (organization_id, member_email, source, title, "
        "requested_by, dedupe_key) VALUES (CAST(:o AS uuid), :m, 'test', 'Look', 'test', :k)",
    ):
        c.execute(text(sql), at)


def _wipe(c: Any) -> None:
    for table in TABLES:
        c.execute(text(f"DELETE FROM {table} WHERE lower(member_email) LIKE :m"),
                  {"m": f"%{TAG}@purge.test"})
    c.execute(text("DELETE FROM chat_session WHERE lower(user_id) LIKE :m"),
              {"m": f"%{TAG}@purge.test"})
    c.execute(text("DELETE FROM app_user WHERE email LIKE :m"), {"m": f"%{TAG}@purge.test"})


@pytest.fixture()
def world(granted: Any) -> Iterator[Any]:  # noqa: F811
    phone, other = ("93" + str(uuid.uuid4().int)[:10] for _ in range(2))
    a, b = str(granted.org_a), str(granted.org_b)
    with granted.admin_engine.begin() as c:
        _wipe(c)
        for email in (LEAVER, STAYS):
            c.execute(text("INSERT INTO app_user (organization_id, email, display_name, status) "
                           "VALUES (CAST(:o AS uuid), :e, 'N', 'active')"), {"o": a, "e": email})
        # The link keeps the capitals of the sign-in. The purge must find it.
        _seed(c, a, LEAVER.capitalize(), phone, current=True)
        _seed(c, b, LEAVER, phone, current=False)
        _seed(c, a, STAYS, other, current=True)
    yield SimpleNamespace(p=granted, a=a, b=b, phone=phone)
    with granted.admin_engine.begin() as c:
        _wipe(c)


def _left(w: Any, org: str, email: str) -> dict[str, int]:
    with w.p.admin_engine.connect() as c:
        return {t: c.execute(text(
            f"SELECT count(*) FROM {t} WHERE lower(member_email) = :m "
            "AND organization_id = CAST(:o AS uuid)"), {"m": email, "o": org}).scalar_one()
            for t in TABLES}


ONE, NONE = dict.fromkeys(TABLES, 1), dict.fromkeys(TABLES, 0)


async def test_a_purge_deletes_the_phone_and_the_nudges_of_the_member(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _an_owner_stays(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(admin, "assert_owner_survives", _an_owner_stays)
    assert _left(world, world.a, LEAVER) == ONE
    async with tenant_engine_scope(world.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(world.a)
        try:
            async with tenant_session(world.a) as db:
                member = await admin.get_member(db, world.a, LEAVER)
                deleted, _, _ = await admin.purge_member_rows(
                    db, world.a, member, actor_email=STAYS)
        finally:
            release_tenant(token)

    # The answer names one row of each table.
    assert {key: deleted[key] for key in TABLES.values()} == dict.fromkeys(TABLES.values(), 1)
    assert _left(world, world.a, LEAVER) == NONE
    assert _left(world, world.b, LEAVER) == ONE, "the other company lost a row"
    assert _left(world, world.a, STAYS) == ONE, "a colleague lost a row"
    with world.p.admin_engine.connect() as c:
        for table in ("whatsapp_pending_acts", "whatsapp_bot_messages", "whatsapp_member_links"):
            assert c.execute(text(f"SELECT count(*) FROM {table} WHERE wa_id = :p "
                                  "AND organization_id = CAST(:o AS uuid)"),
                             {"p": world.phone, "o": world.a}).scalar_one() == 0, table


@pytest.mark.parametrize("table", list(TABLES))
def test_each_clause_keeps_the_other_org_without_rls(world: Any, table: str) -> None:
    """The owner role bypasses RLS, so here only the clause keeps the other org."""
    [rows] = [r for r in admin._PURGE_DELETES if r.table == table]
    with world.p.admin_engine.begin() as c:
        assert c.execute(text("SELECT rolsuper OR rolbypassrls FROM pg_roles "
                              "WHERE rolname = current_user")).scalar_one()
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.a})
        assert c.execute(text(rows.count_sql), {"email": LEAVER}).scalar_one() == 1
        c.execute(text(rows.delete_sql), {"email": LEAVER})
    assert _left(world, world.a, LEAVER)[table] == 0
    assert _left(world, world.b, LEAVER)[table] == 1
    assert _left(world, world.a, STAYS)[table] == 1


# ── A nudge and a purge at the same moment (task 7531) ──────────────────────

async def _push(org: str, *, note: bool = False) -> None:
    async with tenant_session(org) as db:
        await _push_on(db, note=note)


async def _push_on(db: Any, *, note: bool = False) -> None:
    row = {"kind": "interrupt", "signal_ids": ["tasks:y"], "key": uuid.uuid4().hex,
           "body": "interrupt", "local_date": date(2027, 1, 2)}
    if note:
        await outbox.note_push(db, LEAVER, reason="baseline", **row)
    else:
        await outbox.plan_push(db, LEAVER, **row)


#: Each way that Reach adds a row, and the table.
WRITERS = {
    "log": ("reach_signal_log", lambda o: outbox.log(
        o, LEAVER, [("tasks:y", uuid.uuid4().hex)], "sent")),
    "plan": ("reach_outbox", lambda o: outbox.plan(
        o, LEAVER, kind="interrupt", signal_ids=["tasks:y"], key=uuid.uuid4().hex,
        body="Your task is due", local_date=date(2027, 1, 2),
        cards=[{"id": "tasks:y", "kind": "due", "fp": "1"}])),
    "push": ("reach_outbox", _push),
    "note": ("reach_outbox", lambda o: _push(o, note=True)),
    "request": ("reach_requests", lambda o: requests.tell_me(
        o, LEAVER, source="workflow", title="Look", requested_by=STAYS)),
}


@contextlib.asynccontextmanager
async def _bound(w: Any, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[None]:
    async def _an_owner_stays(*_a: Any, **_kw: Any) -> None:
        return None

    monkeypatch.setattr(admin, "assert_owner_survives", _an_owner_stays)
    async with tenant_engine_scope(w.p.app_url.render_as_string(hide_password=False)):
        token = bind_tenant(w.a)
        try:
            yield
        finally:
            release_tenant(token)


async def _purge(w: Any, db: Any) -> None:
    member = await admin.get_member(db, w.a, LEAVER)
    await admin.purge_member_rows(db, w.a, member, actor_email=STAYS)


@pytest.mark.parametrize("writer", list(WRITERS))
async def test_a_nudge_after_or_during_a_purge_leaves_no_row(
    world: Any, monkeypatch: pytest.MonkeyPatch, writer: str,
) -> None:
    """The pass of the member read that they are here, and the purge came then."""
    table, write = WRITERS[writer]
    async with _bound(world, monkeypatch):
        await write(world.a)
        assert _left(world, world.a, LEAVER)[table] == 2, "a member who is here gets the row"
        async with tenant_session(world.a) as db:
            await _purge(world, db)
            # The purge is not committed. The nudge does not wait for it.
            await asyncio.wait_for(write(world.a), 5)
        assert _left(world, world.a, LEAVER) == NONE
        await write(world.a)
    assert _left(world, world.a, LEAVER) == NONE


async def test_a_purge_waits_for_a_nudge_that_runs(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The nudge wrote its row and did not commit. The purge cannot see that row yet."""
    async def _whole() -> None:
        async with tenant_session(world.a) as db:
            await _purge(world, db)

    async with _bound(world, monkeypatch):
        async with tenant_session(world.a) as db:
            await _push_on(db)
            purge = asyncio.create_task(_whole())
            await asyncio.sleep(1)
            assert not purge.done(), "the purge did not wait"
        await asyncio.wait_for(purge, 20)
    assert _left(world, world.a, LEAVER) == NONE


async def test_a_purge_and_the_usage_job_end_with_no_deadlock(
    world: Any, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The hourly job holds the usage rows, and then it needs the key of the member."""
    w, at = world, {"o": world.a, "m": LEAVER}
    new = text("INSERT INTO usage_day (organization_id, user_id, day, kind, key, count) SELECT "
               "organization_id, id, current_date, 'module', 'chat', 1 FROM app_user "
               "WHERE email = :m")
    with w.p.admin_engine.begin() as c:
        c.execute(new, at)

    async def _whole() -> None:
        async with tenant_session(w.a) as db:
            await _purge(w, db)

    async with _bound(w, monkeypatch):
        with w.p.admin_engine.connect() as job:
            job.execute(text("DELETE FROM usage_day WHERE organization_id = CAST(:o AS uuid)"), at)
            purge = asyncio.create_task(_whole())
            await asyncio.sleep(1)
            assert not purge.done(), "the purge did not wait for the job"
            job.execute(text("SET LOCAL lock_timeout = '3s'"))
            job.execute(new, at)
            job.commit()
        await asyncio.wait_for(purge, 20)
    with w.p.admin_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM app_user WHERE email = :m"),
                         at).scalar_one() == 0
