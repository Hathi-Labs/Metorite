"""Task 6875: the access label of a reply, from the run to a later reader (R8).

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The label of a
shared run was written by hand in each older test. Here the real fold writes
it (``chat_fold._run_authority``) and the real route reads it
(``routes/chat.py::get_messages``), on the phase-4 catalog, as the app role
under FORCE RLS, with the real system roles.

Mutations this suite catches (R7):

* ``access_label(folded)`` back to ``folded.allowed``: the label is empty;
* ``denied`` out of ``label_missing``: a reader who is denied one app reads all;
* ``run_denied`` out of ``label_missing``: a denial that the run had hides;
* ``check`` out of ``_render_message``: the flag no longer holds it back;
* ``reader`` out of ``get_messages``: a cleared reader sees the notice.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_reply_label_r8.py -v -rs
"""
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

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
    _use,
    _user,
    ns,
    people,
)

_SECRET = "The deal is worth 4 crore."


def _interrupted() -> str:
    """The mark of a reply that a restart cut."""
    from orchestrator.run_liveness import INTERRUPTED_EVENT

    return json.dumps([{"name": INTERRUPTED_EVENT}])


@pytest.fixture
def chats(ns, monkeypatch):  # noqa: F811
    """``acb_graph`` on the app role, and the switch on for each org."""
    import acb_graph.db as graph_db
    from acb_common import get_settings

    engine = create_engine(ns.p.app_url, poolclass=NullPool, future=True)
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    monkeypatch.setattr(graph_db, "_session_factory", lambda: factory)
    monkeypatch.setattr(get_settings(), "chat_reply_label_orgs", "*", raising=False)
    yield ns
    engine.dispose()


async def _label(ns: Any, room: str, actor: str) -> dict[str, Any] | None:  # noqa: F811
    import acb_auth.access as access_mod
    from gateway.chat_fold import _run_authority

    async with tenant_engine_scope(ns.dsn):
        access_mod.invalidate()
        return await _run_authority(room, actor, organization_id=ns.a)


def _reply(ns: Any, room: str, label: Any) -> None:  # noqa: F811
    with ns.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
            "authority, author_kind, organization_id, reasoning, tool_events, "
            "progress_lines, custom_events, agent_state) VALUES (:i, :s, 'assistant', :w, "
            "1000, CAST(:l AS jsonb), 'agent', CAST(:o AS uuid), :w, CAST(:t AS jsonb), "
            "CAST(:t AS jsonb), CAST(:t AS jsonb), CAST(:st AS jsonb))"),
            {"i": f"m-{uuid.uuid4().hex[:8]}", "s": room, "w": _SECRET, "o": ns.a,
             "l": json.dumps(label) if label is not None else None,
             # Every field of the row holds the text, as a streamed reply does.
             "t": json.dumps([{"name": "x", "text": _SECRET}]),
             "st": json.dumps({"segments": [{"id": "s1", "text": _SECRET}],
                               "todos": [{"content": _SECRET}]})})


def _join(ns: Any, room: str, email: str) -> None:  # noqa: F811
    with ns.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO chat_session_participant (session_id, subject, role, "
            "organization_id) VALUES (:s, :u, 'member', CAST(:o AS uuid))"),
            {"s": room, "u": email, "o": ns.a})


async def _read(ns: Any, room: str, email: str) -> dict[str, Any]:  # noqa: F811
    """The one reply of the chat, as the route gives it to *email*."""
    import acb_auth.access as access_mod
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes import chat

    async with tenant_engine_scope(ns.dsn):
        token = bind_tenant(ns.a)
        try:
            access_mod.invalidate()
            rows = await chat.get_messages(room, user=_user(email, None, ns.a))
        finally:
            release_tenant(token)
    assert len(rows) == 1, rows
    return rows[0]


def _shown(row: dict[str, Any]) -> bool:
    if row["content"] == _SECRET:
        assert "redacted" not in row
        return True
    assert row["redacted"] is True and _SECRET not in json.dumps(row)
    return False


@_DB_GATE
async def test_a_reader_who_joins_later_needs_what_the_run_held(chats) -> None:
    """Only three members may use the server. Two of them are in the run."""
    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}", _email("manager")]}})
    room = _room(w, listed, [team])
    label = await _label(w, room, listed)
    assert label is not None and label["v"] == 2 and label["members"] == sorted([listed, team])
    assert "integrations:use:*" in label["caps"], label
    assert _use("mcp-x") not in label["denied"]
    _reply(w, room, label)
    for person in (member, _email("manager"), _email("owner"), _email("guest")):
        _join(w, room, person)

    assert _shown(await _read(w, room, listed)) and _shown(await _read(w, room, team))
    assert _shown(await _read(w, room, _email("manager"))), "a listed reader"
    assert _shown(await _read(w, room, _email("owner"))), "an owner"
    refused = await _read(w, room, member)
    assert not _shown(refused) and refused["redactedCaps"] == [_use("mcp-x")]
    assert not _shown(await _read(w, room, _email("guest")))


@_DB_GATE
async def test_a_denial_that_the_run_had_hides_nothing(chats) -> None:
    """The member was in the run, so the run could not use the server."""
    w = chats
    listed, member = _email("listed"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed]}})
    room = _room(w, listed, [member])
    label = await _label(w, room, listed)
    assert label is not None and label["denied"] == [_use("mcp-x")]
    _reply(w, room, label)
    _join(w, room, _email("team"))  # the same denial
    assert _shown(await _read(w, room, _email("team")))


@_DB_GATE
async def test_a_chat_opened_to_the_organization_checks_the_label_too(chats) -> None:
    """The reader has no participant row, and ``room.is_shared`` is False
    after the second person leaves."""
    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    with w.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_session_participant WHERE session_id = :s "
                       "AND subject = :u"), {"s": room, "u": team})
        c.execute(text("UPDATE chat_session SET visibility = 'org' WHERE id = :s"), {"s": room})
    assert not _shown(await _read(w, room, member))
    assert _shown(await _read(w, room, _email("owner")))


@_DB_GATE
async def test_the_switch_off_and_an_older_label_show_the_reply(chats, monkeypatch) -> None:
    from acb_common import get_settings

    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    old = _room(w, listed, [team, member])
    _reply(w, old, {"members": [listed, team], "caps": []})
    assert _shown(await _read(w, old, member))

    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    _join(w, room, member)
    assert not _shown(await _read(w, room, member)), "the positive control"
    monkeypatch.setattr(get_settings(), "chat_reply_label_orgs", w.b, raising=False)
    assert _shown(await _read(w, room, member))


@_DB_GATE
async def test_a_fault_of_the_access_read_hides_the_reply(chats, monkeypatch) -> None:
    import acb_auth

    w = chats
    listed, team, owner = _email("listed"), _email("team"), _email("owner")
    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    _join(w, room, owner)
    assert _shown(await _read(w, room, owner)), "the positive control"

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("no database")

    monkeypatch.setattr(acb_auth, "resolve_access", broken)
    assert not _shown(await _read(w, room, owner))
    assert _shown(await _read(w, room, team)), "a member of the run"


@_DB_GATE
async def test_the_stored_history_of_a_run_leaves_the_reply_out(chats) -> None:
    """The model of a later reader never gets the turn."""
    import acb_auth.access as access_mod
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes import agent, chat

    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    _reply(w, room, await _label(w, room, listed))
    _join(w, room, member)
    _join(w, room, _email("owner"))
    async with tenant_engine_scope(w.dsn):
        token = bind_tenant(w.a)
        try:
            with w.p.admin_engine.begin() as c:
                c.execute(text("UPDATE chat_message SET custom_events = CAST(:e AS jsonb) "
                               "WHERE session_id = :s"), {"s": room, "e": _interrupted()})
            access_mod.invalidate()
            assert await agent._resume_note_for(room, member, w.a) is None
            assert _SECRET in str(await agent._resume_note_for(room, _email("owner"), w.a))
            for person, turns in ((member, 0), (_email("owner"), 1)):
                access_mod.invalidate()
                reader = await chat.reader_access(person, w.a)
                assert len(agent._stored_history(
                    room, person, room=None, organization_id=w.a, reader=reader)) == turns
        finally:
            release_tenant(token)


# ── The two pure functions ──────────────────────────────────────────────────


def _access(*grants: str, denied: tuple[str, ...] = (), allowed: tuple[str, ...] = ()) -> Any:
    from acb_auth import EffectiveAccess

    return EffectiveAccess(role_granted=frozenset(grants), denied=frozenset(denied),
                           allowed=frozenset(allowed))


def test_the_label_names_grants_and_denials_of_the_two_families() -> None:
    from acb_auth import EffectiveAccess, access_label

    assert access_label(_access("*")) == {
        "caps": ["agents:run:*", "integrations:use:*"], "denied": []}
    assert access_label(_access(
        "integrations:*", "feature:crm", "agents:run:orchestrator", "agents:run:x",
        denied=("integrations:use:zoho", "agents:run:x", "feature:email"))) == {
        "caps": ["agents:run:orchestrator", "integrations:use:*"],
        "denied": ["agents:run:x", "integrations:use:zoho"]}
    assert access_label(_access("*", denied=("integrations:use:*",)))["caps"] == ["agents:run:*"]
    # Nobody can say what the run held, so only a cleared person reads it.
    assert access_label(EffectiveAccess(is_active=False)) == {
        "caps": ["agents:run:*", "integrations:use:*"], "denied": []}


@pytest.mark.parametrize(("reader", "run_denied", "missing"), [
    (_access("*"), (), []),
    (_access("integrations:use:*"), (), []),
    (_access("integrations:use:zoho"), (), ["integrations:use:*"]),
    (_access(), (), ["integrations:use:*"]),
    (_access("*", denied=("integrations:use:zoho",)), (), ["integrations:use:zoho"]),
    (_access("*", denied=("integrations:use:zoho",)), ("integrations:use:zoho",), []),
    (_access("*", denied=("integrations:use:*",)), ("integrations:use:zoho",),
     ["integrations:use:*"]),
    (_access("*", denied=("feature:email", "agents:run:x")), (), []),
    (None, (), ["integrations:use:*"]),
])
def test_what_a_reader_misses(reader, run_denied, missing) -> None:
    from acb_auth import label_missing

    assert label_missing(["integrations:use:*"], run_denied, reader) == missing


def test_an_exact_cap_asks_the_decision_of_the_reader() -> None:
    from acb_auth import label_missing

    cap = "integrations:use:zoho"
    assert label_missing([cap], (), _access("*")) == []
    assert label_missing([cap], (), _access("*", denied=(cap,))) == [cap]
    assert label_missing([cap], (), _access(allowed=(cap,))) == []


def test_a_changed_denial_changes_the_label_of_a_parked_turn() -> None:
    from gateway.routes.chat import label_of

    base = {"v": 2, "members": ["a@x.io", "b@x.io"], "caps": ["agents:run:*"]}
    assert label_of({**base, "denied": []}) == label_of(base)
    assert label_of({**base, "denied": ["agents:run:x"]}) != label_of(base)
    assert label_of({**base, "denied": "x"}) == ((), ())
