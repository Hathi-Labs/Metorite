"""R8: the label of a shared reply names the room of the run's own company.

Task 6061a. Module: ``gateway/chat_fold.py``, ``_run_authority``. The label
tells a later reader who was in the room. The read of the room runs under row
level security. With no tenant bound it finds nothing, the reply gets no label,
and nothing says so.

What this proves on a real Postgres, as the NON-privileged role of the phase-4
rehearsal, with ``IDENTITY_CUTOVER`` on. Org A and org B each hold a group with
the same slug, and a room that names it:

1. with no tenant bound, the label holds the team of the run's own org, and no
   member of the other org;
2. with the OTHER org bound, the label is the same, and that binding comes back;
3. a run of org B never reads the room of org A;
4. the sweep after a restart, the one caller with no tenant bound, saves the
   label of the room.

Each runs twice: on the tables of today, and with FORCE row level security on
``org_group``. Slice 2 of task 6061 adds that, so this slice must work with it.
The fixture puts the table back.

Mutation, ran 2026-12-11: with the bind of ``_run_authority`` removed, cases 1,
2 and 4 go red. The hermetic half is ``test_run_authority_tenant.py``.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import acb_auth.access as access_mod
from acb_common.db import bind_tenant, clear_tenant, current_tenant
from sqlalchemy import text

from tests.unit import _r8_lists as r8_lists
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    _seed_shared_room,
    _unseed_shared_room,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

_TAG = uuid.uuid4().hex[:8]
#: Both organizations hold a group with this slug.
_SLUG = f"t6061-team-{_TAG}"

_FORCE = (
    "ALTER TABLE org_group ENABLE ROW LEVEL SECURITY",
    "ALTER TABLE org_group FORCE ROW LEVEL SECURITY",
    "CREATE POLICY t6061_org_group ON org_group "
    "USING (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid) "
    "WITH CHECK (organization_id = NULLIF(current_setting('app.tenant_id', true), '')::uuid)",
)
_UNFORCE = (
    "DROP POLICY IF EXISTS t6061_org_group ON org_group",
    "ALTER TABLE org_group NO FORCE ROW LEVEL SECURITY",
    "ALTER TABLE org_group DISABLE ROW LEVEL SECURITY",
)


@pytest.fixture(params=[False, True], ids=["group-open", "group-forced"])
def rooms(promoted, request, monkeypatch):  # noqa: F811 (a fixture)
    """One room in each org: the actor, and the group with one more member."""
    # A later migration may put the policy there. Then this fixture changes
    # nothing, and it must not take that policy away.
    with promoted.admin_engine.begin() as c:
        here = c.execute(text(
            "SELECT relforcerowsecurity FROM pg_class "
            "WHERE oid = 'org_group'::regclass")).scalar_one()
        add = request.param and not here
        for sql in _FORCE if add else ():
            c.execute(text(sql))
    sides: dict[str, dict[str, str]] = {}
    try:
        for side, org in (("a", promoted.org_a), ("b", promoted.org_b)):
            uniq = f"{side}-{uuid.uuid4().hex[:8]}"
            sides[side] = {
                "org_id": org, "group_slug": _SLUG, "session_id": f"t6061-{uniq}",
                "actor_email": f"actor-{uniq}@t6061.test",
                "member_email": f"member-{uniq}@t6061.test",
                "actor_role": f"t6061-actor-{uniq}", "member_role": f"t6061-member-{uniq}",
            }
            _seed_shared_room(promoted.admin_engine, **sides[side])
        monkeypatch.setenv("IDENTITY_CUTOVER", "1")
        yield SimpleNamespace(
            **sides, forced=request.param or here,
            dsn=promoted.app_url.render_as_string(hide_password=False))
    finally:
        clear_tenant()
        access_mod.invalidate()
        for seeded in sides.values():
            _unseed_shared_room(promoted.admin_engine, **seeded)
        if add:
            with promoted.admin_engine.begin() as c:
                for sql in _UNFORCE:
                    c.execute(text(sql))


async def _label(ns: Any, room: dict[str, str], org: str | None,
                 bound: str | None = None, actor: str | None = None) -> Any:
    from gateway import chat_fold

    async with tenant_engine_scope(ns.dsn):
        clear_tenant()
        if bound:
            bind_tenant(bound)
        access_mod.invalidate()
        got = await chat_fold._run_authority(
            room["session_id"], actor or room["actor_email"], organization_id=org)
        assert current_tenant() == bound, "the binding of the caller did not come back"
        return got


def _team(room: dict[str, str]) -> list[str]:
    return sorted([room["actor_email"], room["member_email"]])


def test_this_suite_is_on_the_must_run_list() -> None:
    assert "tests/unit/test_run_authority_tenant_r8.py" in r8_lists.must_run()


async def test_0_the_role_is_bound_and_the_group_table_is_as_the_case_says(
    rooms, promoted, app_engine,  # noqa: F811
) -> None:
    """Non-vacuity. With FORCE on the table, an unbound read of the app role
    finds no group. Without it, the read finds both."""
    with app_engine.connect() as c:
        assert c.execute(text(
            "SELECT rolsuper OR rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user")).scalar_one() is False
        seen = c.execute(text("SELECT count(*) FROM org_group WHERE slug = :s"),
                         {"s": _SLUG}).scalar_one()
    assert seen == (0 if rooms.forced else 2)


@pytest.mark.parametrize("side", ["a", "b"])
@pytest.mark.parametrize("other_bound", [False, True], ids=["unbound", "other-org-bound"])
async def test_1_2_the_label_holds_the_team_of_the_runs_own_org(
    rooms, side: str, other_bound: bool,
) -> None:
    room = getattr(rooms, side)
    other = getattr(rooms, "b" if side == "a" else "a")
    got = await _label(rooms, room, room["org_id"],
                       bound=other["org_id"] if other_bound else None)
    assert got is not None, "the reply of a shared room got no label"
    assert got["members"] == _team(room)
    assert not set(got["members"]) & set(_team(other))


async def test_3_a_run_of_org_b_never_reads_the_room_of_org_a(rooms) -> None:
    got = await _label(rooms, rooms.a, rooms.b["org_id"], actor=rooms.b["actor_email"])
    assert got is None


async def test_the_unbound_read_is_what_the_bind_removes(rooms, monkeypatch) -> None:
    """The negative control: no org and no binding gives no label, and one
    warning says so."""
    warned: list[str] = []
    real = access_mod._log

    class _Log:
        def __getattr__(self, name: str) -> Any:
            return getattr(real, name)

        def warning(self, event: str, **_kw: Any) -> None:
            warned.append(event)

    monkeypatch.setattr(access_mod, "_log", _Log())
    assert await _label(rooms, rooms.a, None) is None
    assert warned.count("session_access_unbound") == 1


async def test_4_the_sweep_after_a_restart_saves_the_label(rooms, monkeypatch) -> None:
    """``chat_recovery.persist_interrupted`` runs from the heartbeat of the
    process, with no request. The stores are fakes, and the room is real."""
    import orchestrator.stream_relay as relay
    from gateway import chat_deleted, chat_fold, chat_recovery, run_trace
    from gateway.routes import chat as chat_routes

    rows: list[Any] = []

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    async def _mail(*_a: Any, **_k: Any) -> bool:
        return True

    async def _replay(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return [{"type": "RUN_STARTED", "runId": "r-1"},
                {"type": "TEXT_MESSAGE_CONTENT", "delta": "Half of the answer"}]

    def _upsert(*_a: Any, authority: Any, **_k: Any) -> list[Any]:
        rows.append(authority)
        return []

    monkeypatch.setattr(relay, "replay_events", _replay)
    monkeypatch.setattr(run_trace, "record_run_trace", _none)
    monkeypatch.setattr(chat_deleted, "run_chat_is_gone", _none)
    monkeypatch.setattr(chat_fold, "_run_holds_mail", _mail)
    monkeypatch.setattr(chat_routes, "_ensure_session", lambda *_a, **_k: None)
    monkeypatch.setattr(chat_routes, "_upsert_messages", _upsert)

    room = rooms.a
    async with tenant_engine_scope(rooms.dsn):
        clear_tenant()
        access_mod.invalidate()
        done = await chat_recovery.persist_interrupted([{
            "threadId": room["session_id"], "messageId": "m-1", "runId": "r-1",
            "org": room["org_id"], "actor": room["actor_email"],
        }])
        assert current_tenant() is None
    assert done == 1
    assert [r and r["members"] for r in rows] == [_team(room)]
