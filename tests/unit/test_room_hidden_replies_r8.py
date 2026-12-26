"""Task 6875: a run in a shared chat uses only what everybody there may read (R8).

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. Everybody in the
chat reads the answer of a run. So the replies that one of them may not read
stay out of the history, whoever asks.

Mutations this suite catches (R7):

* ``folded`` out of ``replies_hidden_in_room`` (the access of the asker alone);
* the ``here <= members`` test out of it: a chat of the same people loses turns;
* the 503 replaced by an empty set;
* ``skip`` out of ``_stored_history`` or ``_resume_note_for``;
* ``_refuse_hidden_replies`` out of ``_guard_run_thread``.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_room_hidden_replies_r8.py -v -rs
"""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from fastapi import HTTPException
from sqlalchemy import text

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
    _SECRET,
    _interrupted,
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


async def _hidden(w: Any, room: str, email: str) -> frozenset[str]:
    from gateway.routes.chat import replies_hidden_in_room

    async with _As(w):
        return await replies_hidden_in_room(room, _user(email, None, w.a))


async def _chat(w: Any) -> tuple[str, str]:
    """A shared chat with one labelled reply. Both of its people were in the run."""
    listed, team = _email("listed"), _email("team")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    return room, listed


@_DB_GATE
async def test_a_new_person_hides_the_reply_from_the_run_of_everybody(chats) -> None:  # noqa: F811
    w = chats
    room, listed = await _chat(w)
    assert await _hidden(w, room, listed) == frozenset()

    member = _email("member")
    _join(w, room, member)
    # `listed` still reads the reply. The run that `listed` starts does not.
    by_reader, by_member = await _hidden(w, room, listed), await _hidden(w, room, member)
    assert len(by_reader) == 1 and by_reader == by_member


@_DB_GATE
async def test_the_people_of_the_run_keep_the_reply_after_an_access_change(chats) -> None:  # noqa: F811
    w = chats
    room, listed = await _chat(w)
    _rules(w, {"mcp-x": {"subjects": [_email("owner")]}})
    assert await _hidden(w, room, listed) == frozenset()
    # The change counts for a person who was not in the run.
    _join(w, room, _email("member"))
    assert len(await _hidden(w, room, listed)) == 1


@_DB_GATE
async def test_the_history_and_the_continue_note_leave_it_out(chats) -> None:  # noqa: F811
    from gateway.routes import agent, chat

    w = chats
    room, listed = await _chat(w)
    _join(w, room, _email("member"))
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_message SET custom_events = CAST(:e AS jsonb) "
                       "WHERE session_id = :s"), {"s": room, "e": _interrupted()})
    skip = await _hidden(w, room, listed)
    async with _As(w):
        reader = await chat.reader_access(listed, w.a)
        kw: dict[str, Any] = {"room": None, "organization_id": w.a, "reader": reader}
        assert [t["content"] for t in agent._stored_history(room, listed, **kw)] == [_SECRET]
        assert agent._stored_history(room, listed, skip=skip, **kw) == []
        assert _SECRET in str(await agent._resume_note_for(room, listed, w.a))
        assert await agent._resume_note_for(room, listed, w.a, skip) is None


@_DB_GATE
async def test_the_doors_with_no_stored_history_refuse(chats) -> None:  # noqa: F811
    from gateway.routes import agent

    w = chats
    room, listed = await _chat(w)
    async with _As(w):
        await agent._guard_run_thread(_user(listed, None, w.a), room, "orchestrator")
    _join(w, room, _email("member"))
    async with _As(w):
        with pytest.raises(HTTPException) as exc:
            await agent._guard_run_thread(_user(listed, None, w.a), room, "orchestrator")
    assert exc.value.status_code == 409
    assert exc.value.detail["error"] == "hidden_replies"


@_DB_GATE
async def test_the_switch_off_and_a_chat_of_one_hide_nothing(chats, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    w = chats
    room, listed = await _chat(w)
    _join(w, room, _email("member"))
    assert await _hidden(w, room, listed)
    monkeypatch.setattr(get_settings(), "chat_reply_label_orgs", "", raising=False)
    assert await _hidden(w, room, listed) == frozenset()


@_DB_GATE
async def test_a_fault_starts_no_run(chats, monkeypatch) -> None:  # noqa: F811
    import acb_auth

    w = chats
    room, listed = await _chat(w)

    async def _boom(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("down")

    monkeypatch.setattr(acb_auth, "resolve_session_access", _boom)
    with pytest.raises(HTTPException) as exc:
        await _hidden(w, room, listed)
    assert exc.value.status_code == 503
