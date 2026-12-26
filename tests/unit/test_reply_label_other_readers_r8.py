"""Task 6875, slice 2: the other places that show a hidden reply (R8).

A reply with a label is hidden from a person who joined later and who lacks
something that the run held (``test_reply_label_r8.py``). Its text was also in
the preview of the chat list, in the files that the run saved, in a mail
attachment from the chat and in the tool ``query_history``.

Real rows on the H3 rehearsal catalog, read as the app role under FORCE RLS,
with real system roles. The files are on a temporary disk.

Mutations this suite catches (R7):

* the ``hidden_reply_chats`` step out of ``list_sessions``;
* ``_hides_run_output`` out of the tree, the file, the history or the events;
* the check out of the write or the delete of a file;
* ``_storable_preview`` back to ``_storable_text``;
* the ``chats_with_a_hidden_reply`` check out of ``_chat_thread_file``;
* the ``:labels`` predicate out of ``history_tools._SEARCH_TAIL``;
* ``return set(session_ids)`` of ``hidden_reply_chats`` to an empty set.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_reply_label_other_readers_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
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
    _email,
    _room,
    _rules,
    _user,
    ns,
    people,
)
from tests.unit.test_reply_label_r8 import (  # noqa: F401 (fixtures)
    _SECRET,
    _join,
    _label,
    _reply,
    chats,
)

pytestmark = _DB_GATE


@pytest.fixture
async def scene(chats, tmp_path, monkeypatch):  # noqa: F811
    """A chat of two listed people with one reply and one file of its run.
    Then a member who is not listed joins, and so does the owner."""
    import acb_memory
    from acb_skills import agent_paths
    from gateway.routes import workspace

    monkeypatch.setattr(agent_paths, "_configured_clone_dir", lambda: tmp_path)
    # A clone of the agent, so the mail path never reads the one of this machine.
    clone = tmp_path / "repos" / "orchestrator"
    clone.mkdir(parents=True)
    monkeypatch.setattr(workspace, "_agent_clone_dir", lambda _name: clone)
    w = chats
    listed, manager, member = _email("listed"), _email("manager"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, manager]}})
    room = _room(w, listed, [manager])
    _reply(w, room, await _label(w, room, listed))
    for person in (member, _email("owner")):
        _join(w, room, person)
    with w.p.admin_engine.begin() as c:
        c.execute(text("UPDATE chat_session SET last_preview = :p WHERE id = :s"),
                  {"p": _SECRET, "s": room})
    ws = agent_paths.ensure_state_dir(
        "orchestrator", agent_paths.tenant_instance(w.a)).resolve()
    slug = agent_paths.thread_slug(room)
    out, upload = f"outputs/{slug}/deal.txt", f"inputs/{slug}/brief.txt"
    for rel in (out, upload):
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_text(_SECRET, encoding="utf-8")
    monkeypatch.setattr(workspace, "_get_workspace_path", lambda *_a, **_k: ws)

    async def history(*_a: Any, **_k: Any) -> list[dict]:
        return [{"path": out, "session_id": room}, {"path": upload, "session_id": room}]

    monkeypatch.setattr(acb_memory, "file_history", history)
    return SimpleNamespace(w=w, room=room, out=out, upload=upload, listed=listed,
                           member=member, owner=_email("owner"))


@asynccontextmanager
async def _bound(w: Any):
    import acb_auth.access as access_mod
    from acb_common.db import bind_tenant, release_tenant

    async with tenant_engine_scope(w.dsn):
        token = bind_tenant(w.a)
        try:
            access_mod.invalidate()
            yield
        finally:
            release_tenant(token)


def _off(monkeypatch: Any) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "chat_reply_label_orgs", "", raising=False)


async def _preview(s: Any, email: str) -> str | None:
    from gateway.routes import chat

    async with _bound(s.w):
        rows = await chat.list_sessions(user=_user(email, None, s.w.a))
    (row,) = [r for r in rows if r["id"] == s.room]
    return row["lastPreview"]


async def _files(s: Any, email: str) -> dict[str, bool]:
    """Where the file of the run shows for *email*. The upload always shows."""
    from gateway.routes import workspace

    user = _user(email, None, s.w.a)
    async with _bound(s.w):
        tree = [f.path for f in (await workspace.get_workspace_tree(s.room, user)).files]
        rows = [r["path"] for r in
                (await workspace.get_workspace_history(s.room, None, 200, user))["history"]]
        assert s.upload in tree and s.upload in rows
        try:
            await workspace.get_workspace_file(s.room, s.out, None, user)
            opened = True
        except HTTPException as exc:
            assert exc.status_code == 404
            opened = False
        await workspace.get_workspace_file(s.room, s.upload, None, user)
        stream = await workspace.stream_artifact_events(s.room, user)
        (queue,) = workspace._artifact_subscribers[s.room]
        queue.put_nowait({"name": "artifact_created", "path": s.out})
        first = asyncio.ensure_future(anext(stream.body_iterator))
        done, _ = await asyncio.wait({first}, timeout=1.5)
        event = bool(done) and s.out in str(first.result())
        first.cancel()
        await asyncio.gather(first, return_exceptions=True)
        await stream.body_iterator.aclose()
    return {"tree": s.out in tree, "history": s.out in rows, "file": opened, "event": event}


async def test_the_chat_list_shows_no_preview_of_a_hidden_reply(scene, monkeypatch) -> None:
    assert await _preview(scene, scene.member) is None
    assert await _preview(scene, scene.listed) == _SECRET
    assert await _preview(scene, scene.owner) == _SECRET
    _off(monkeypatch)
    assert await _preview(scene, scene.member) == _SECRET


async def test_the_files_of_the_run_follow_the_reply(scene, monkeypatch) -> None:
    hidden = {"tree": False, "history": False, "file": False, "event": False}
    shown = dict.fromkeys(hidden, True)
    assert await _files(scene, scene.member) == hidden
    assert await _files(scene, scene.listed) == shown
    assert await _files(scene, scene.owner) == shown
    _off(monkeypatch)
    assert await _files(scene, scene.member) == shown


async def test_a_refused_person_changes_no_file_of_the_run(scene) -> None:
    from gateway.routes import workspace

    async with _bound(scene.w):
        user = _user(scene.member, None, scene.w.a)
        for call in (
            workspace.delete_workspace_file(scene.room, scene.out, user),
            workspace.write_workspace_file(
                scene.room, workspace.WriteFileRequest(content="x"), scene.out, user),
        ):
            with pytest.raises(HTTPException) as refused:
                await call
            assert refused.value.status_code == 404
    assert (await _files(scene, scene.listed))["file"], "the file stays"


async def test_the_notice_never_becomes_the_preview_of_the_chat(scene) -> None:
    from gateway.routes import chat

    async with _bound(scene.w):
        user = _user(scene.member, None, scene.w.a)
        await chat.patch_session(scene.room, chat.SessionPatchRequest(
            last_preview=chat.REDACTION_NOTICE[:119] + "…", message_count=1), user)
        await chat.upsert_session(chat.SessionUpsertRequest(
            id=scene.room, agent_name="orchestrator",
            last_preview=chat.REDACTION_NOTICE), user)
    assert await _preview(scene, scene.listed) == _SECRET


async def test_a_mail_takes_no_file_of_a_run_that_the_sender_missed(
        scene, monkeypatch) -> None:
    from gateway.routes.workspace import _chat_thread_file

    async def attach(rel: str, email: str) -> bool:
        async with _bound(scene.w):
            return await asyncio.to_thread(
                _chat_thread_file, "orchestrator", rel, email, scene.w.a) is not None

    assert not await attach(scene.out, scene.member)
    assert await attach(scene.out, scene.listed)
    assert await attach(scene.upload, scene.member), "an upload is a member's file"
    _off(monkeypatch)
    assert await attach(scene.out, scene.member)


async def test_a_fault_of_the_read_hides(scene, monkeypatch) -> None:
    from gateway.routes import chat

    def broken(*_a: Any, **_k: Any) -> set[str]:
        raise RuntimeError("down")

    monkeypatch.setattr(chat, "chats_with_a_hidden_reply", broken)
    assert await _preview(scene, scene.listed) is None


async def test_query_history_gives_no_reply_of_a_run_that_the_member_missed(
        scene, monkeypatch) -> None:
    from acb_common import bind_run_context
    from acb_skills.history_tools import query_history
    from orchestrator import executor

    monkeypatch.setenv("ACB_GRAPH_TENANT_BIND", "true")

    async def ask(email: str) -> bool:
        tid = f"own-{email}"
        executor._stream_relay_thread_id.set(tid)
        executor._bind_solo_room(True)
        bind_run_context(thread_id=tid, user=email, member_verified=True)
        monkeypatch.setitem(executor._RUN_ORG, tid, scene.w.a)
        async with _bound(scene.w):
            answer = await query_history(thread_id=scene.room)
        assert "failed" not in answer, answer
        return _SECRET in json.dumps(answer)

    assert not await ask(scene.member)
    assert await ask(scene.listed)
    _off(monkeypatch)
    assert await ask(scene.member)
