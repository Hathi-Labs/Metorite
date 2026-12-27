"""Task 6875: no run starts in a chat with a reply that one person may not read (R8).

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. Everybody in the
chat reads the answer of a run, so the rule asks for each person there, and
not only for the one who asks.

Mutations this suite catches (R7):

* the access of the asker in place of ``folded``;
* the ``here <= members`` test out of it;
* ``strict=True`` out of it: a failed read of the participants opens the chat;
* the raise for a read with no tenant out of ``resolve_session_access``;
* the call out of ``_guard_run_thread``.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_room_hidden_reply_r8.py -v -rs
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401 (fixtures)
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_integration_access_r8 import (  # noqa: F401 (fixtures)
    GROUP,
    _email,
    _room,
    _rules,
    _user,
    ns,
    people,
)
from tests.unit.test_reply_label_r8 import (  # noqa: F401 (fixture)
    _join,
    _label,
    _reply,
    chats,
)


class _As:
    """Bind the tenant and drop the access cache, as a request does."""

    def __init__(self, w: Any) -> None:
        self.w = w

    async def __aenter__(self) -> None:
        import acb_auth.access as access_mod
        from acb_common.db import bind_tenant

        self.scope = tenant_engine_scope(self.w.dsn)
        await self.scope.__aenter__()
        self.token = bind_tenant(self.w.a)
        access_mod.invalidate()

    async def __aexit__(self, *exc: Any) -> None:
        from acb_common.db import release_tenant

        release_tenant(self.token)
        await self.scope.__aexit__(*exc)


async def _refused(w: Any, room: str, email: str) -> int:
    """The status of the refusal, or 0 when a run may start."""
    from gateway.routes.chat import refuse_if_a_reply_is_hidden

    async with _As(w):
        try:
            await refuse_if_a_reply_is_hidden(room, _user(email, None, w.a))
        except HTTPException as exc:
            return exc.status_code
    return 0


async def _chat(w: Any) -> tuple[str, str]:
    """A shared chat with one labelled reply. Both of its people were in the run."""
    listed, team = _email("listed"), _email("team")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    return room, listed


@_DB_GATE
async def test_a_new_person_stops_the_run_of_everybody(chats) -> None:  # noqa: F811
    w = chats
    room, listed = await _chat(w)
    assert await _refused(w, room, listed) == 0
    _join(w, room, _email("member"))
    # `listed` still reads the reply, and may start no run either.
    assert await _refused(w, room, listed) == 403
    assert await _refused(w, room, _email("member")) == 403


@_DB_GATE
async def test_the_people_of_the_run_go_on_after_an_access_change(chats) -> None:  # noqa: F811
    w = chats
    room, listed = await _chat(w)
    _rules(w, {"mcp-x": {"subjects": [_email("owner")]}})
    assert await _refused(w, room, listed) == 0
    # The change counts for a person who was not in the run.
    _join(w, room, _email("member"))
    assert await _refused(w, room, listed) == 403


@_DB_GATE
async def test_a_later_person_who_is_left_alone_may_not_run_either(chats) -> None:  # noqa: F811
    """The files and the memory of the chat still hold what the reply made."""
    from sqlalchemy import text

    w = chats
    room, listed = await _chat(w)
    member = _email("member")
    _join(w, room, member)
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session_participant WHERE session_id = :s "
                       "AND subject <> :m"), {"s": room, "m": member})
    assert await _refused(w, room, member) == 403
    assert await _refused(w, room, listed) == 403


@_DB_GATE
async def test_a_read_with_no_tenant_starts_no_run(chats) -> None:  # noqa: F811
    from acb_auth.access import resolve_session_access
    from acb_common.db import clear_tenant, release_tenant

    w = chats
    room, listed = await _chat(w)
    async with _As(w):
        token = clear_tenant()
        try:
            assert (await resolve_session_access(room, listed))[1] == [listed]
            with pytest.raises(RuntimeError, match="no tenant"):
                await resolve_session_access(room, listed, strict=True)
        finally:
            release_tenant(token)


@_DB_GATE
async def test_the_doors_with_no_stream_refuse(chats) -> None:  # noqa: F811
    from gateway.routes import agent

    w = chats
    room, listed = await _chat(w)
    async with _As(w):
        await agent._guard_run_thread(_user(listed, None, w.a), room, "orchestrator")
    _join(w, room, _email("member"))
    async with _As(w):
        with pytest.raises(HTTPException) as exc:
            await agent._guard_run_thread(_user(listed, None, w.a), room, "orchestrator")
    assert exc.value.status_code == 403
    assert "holds a reply that a person in it may not read" in exc.value.detail


@_DB_GATE
async def test_the_switch_off_refuses_nothing(chats, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    w = chats
    room, listed = await _chat(w)
    _join(w, room, _email("member"))
    assert await _refused(w, room, listed) == 403
    monkeypatch.setattr(get_settings(), "chat_reply_label_orgs", "", raising=False)
    assert await _refused(w, room, listed) == 0


@_DB_GATE
async def test_a_failed_read_of_the_participants_starts_no_run(chats, monkeypatch) -> None:  # noqa: F811
    """The real fold catches this fault, and then names the asker alone."""
    import acb_auth.access as access_mod

    w = chats
    room, listed = await _chat(w)
    _join(w, room, _email("member"))
    monkeypatch.setattr(access_mod, "_PARTICIPANT_SQL", "SELECT no_such_function(:sid)")
    async with _As(w):
        _, members = await access_mod.resolve_session_access(room, listed)
    assert members == [listed]
    assert await _refused(w, room, listed) == 503
