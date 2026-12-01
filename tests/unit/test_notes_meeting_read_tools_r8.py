"""Task 4271: R8 of the eight meeting and live reads of the notes pack.

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. Module:
``acb_skills.notes_read_tools``.

The tools call the real Notes router over ASGI, on the phase-4 promoted
catalog, as the app role under FORCE row level security. Org A holds Mel and
Priya. Org B holds Zed. Each member owns one meeting with a note, an action, an
agenda, a live session and a bot. What is locked (R7):

1. Priya (same org) and Zed (other org) get nothing of Mel's meeting through
   any of the new tools. Each meeting tool answers "not found", and the live
   list of each does not name Mel's meeting. No worker call runs for them.
2. Mel still reads her own note, actions, agenda, progress, live session,
   live list and bot diagnostics.
3. No tool call writes. Each row of each meeting is the same before and after
   every call, as the superuser sees it.

Run (a ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_meeting_read_tools_r8.py -v -rs

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.notes", reason="gateway not installed")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common.db import bind_tenant, release_tenant
from acb_skills import egress
from acb_skills import notes_read_tools as nt
from fastapi import FastAPI, Request
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_REAL_CLIENT = httpx.AsyncClient

#: The tools of task 4271 that name one meeting.
MEETING_TOOLS: tuple[Callable[..., Awaitable[dict[str, Any]]], ...] = (
    nt.notes_meeting_note, nt.notes_meeting_actions, nt.notes_meeting_agenda,
    nt.notes_agenda_progress, nt.notes_bot_diagnostics, nt.notes_live_session)


class _World:
    def __init__(self, promoted: Any) -> None:  # noqa: F811
        self.p = promoted
        self.tag = uuid.uuid4().hex[:8]
        self.mel = f"mel.{self.tag}@t4271-a.example.test"
        self.priya = f"priya.{self.tag}@t4271-a.example.test"
        self.zed = f"zed.{self.tag}@t4271-b.example.test"
        self.orgs = {self.mel: promoted.org_a, self.priya: promoted.org_a,
                     self.zed: promoted.org_b}
        self.member = self.mel
        self.meetings: dict[str, str] = {}
        self.worker_calls: list[str] = []

    def user(self, email: str) -> UserContext:
        return UserContext(email=email, role=UserRole.EMPLOYEE,
                           organization_id=self.orgs[email],
                           access=build_access(["feature:*"]))

    def act(self, who: str, tool: Callable[..., Awaitable[dict[str, Any]]],
            *args: Any, **kw: Any) -> dict[str, Any]:
        self.member = who
        url = self.p.app_url.render_as_string(hide_password=False)

        async def go() -> dict[str, Any]:
            async with tenant_engine_scope(url):
                return await tool(*args, **kw)
        return asyncio.run(go())

    def state(self) -> dict[str, list[tuple[Any, ...]]]:
        """Every row of the three meetings that a route can change, past RLS."""
        ids = list(self.meetings.values())
        out: dict[str, list[tuple[Any, ...]]] = {}
        with self.p.admin_engine.connect() as c:
            for name, sql in (
                ("meeting", "SELECT id::text, title, status, agenda::text, copilot_brief, "
                            "summary_md, transcript, owner_email FROM meeting"),
                ("meeting_note", "SELECT meeting_id::text, notes_md, updated_by, "
                                 "updated_at FROM meeting_note"),
                ("action_item", "SELECT id::text, meeting_id::text, status, description, "
                                "dispatch_ref, dispatch_error FROM action_item"),
                ("live_session", "SELECT meeting_id::text, status, copilot_enabled, mode, "
                                 "deep_context, ended_at, updated_at FROM live_session"),
                ("meeting_bot", "SELECT id::text, meeting_id::text, status, error, "
                                "updated_at FROM meeting_bot"),
            ):
                col = "id" if name == "meeting" else "meeting_id"
                rows = c.execute(text(
                    f"{sql} WHERE {col} = ANY(CAST(:ids AS uuid[])) ORDER BY 1"),
                    {"ids": ids})
                out[name] = [tuple(r) for r in rows]
        return out


def _app(w: _World) -> Any:
    from gateway.routes.notes import router

    app = FastAPI()
    app.include_router(router)

    def who(request: Request) -> UserContext:
        return w.user(request.headers.get("x-user-email", ""))

    app.dependency_overrides[get_current_user] = who

    async def bound(scope: Any, receive: Any, send: Any) -> None:
        caller = dict(scope.get("headers") or []).get(b"x-user-email", b"").decode()
        token = bind_tenant(w.orgs[caller])
        try:
            await app(scope, receive, send)
        finally:
            release_tenant(token)

    return bound


def _seed(w: _World) -> None:
    with w.p.admin_engine.begin() as c:
        for email, org in w.orgs.items():
            mid = str(uuid.uuid4())
            w.meetings[email] = mid
            name = email.split(".", 1)[0]
            c.execute(text(
                "INSERT INTO meeting (id, organization_id, platform, start_at, title, "
                "status, owner_email, transcript, summary_md, attendees, agenda, "
                "copilot_brief) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now(), "
                ":t, 'ready', :own, 'we priced the pilot', '# notes', "
                "CAST(:att AS jsonb), CAST(:ag AS jsonb), 'Close the deal')"),
                {"m": mid, "o": org, "t": f"{name} title {w.tag}", "own": email,
                 "att": json.dumps([{"name": "Dev", "email": "dev@acme.test"}]),
                 "ag": json.dumps([{"title": f"{name} agenda pilot", "notes": ""}])})
            c.execute(text(
                "INSERT INTO meeting_note (meeting_id, organization_id, notes_md, updated_by) "
                "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), :n, :own)"),
                {"m": mid, "o": org, "n": f"{name} note {w.tag}", "own": email})
            c.execute(text(
                "INSERT INTO action_item (meeting_id, organization_id, description, "
                "confidence, status, kind) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), "
                ":d, 0.9, 'draft', 'task')"),
                {"m": mid, "o": org, "d": f"{name} action {w.tag}"})
            c.execute(text(
                "INSERT INTO live_session (meeting_id, organization_id, source, owner_email, "
                "status) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'bot', :own, 'live')"),
                {"m": mid, "o": org, "own": email})
            c.execute(text(
                "INSERT INTO meeting_bot (meeting_id, organization_id, provider, "
                "provider_bot_id, meeting_url, status, error, requested_by) VALUES "
                "(CAST(:m AS uuid), CAST(:o AS uuid), 'selfhosted', :pb, "
                "'https://meet.google.com/abc-defg-hij', 'failed', 'not admitted', :own)"),
                {"m": mid, "o": org, "pb": f"pb-{name}-{w.tag}", "own": email})


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    from gateway.routes.notes import agenda_progress, meeting_bot

    w = _World(promoted)
    _seed(w)
    transport = httpx.ASGITransport(app=_app(w))
    monkeypatch.setattr(nt.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    monkeypatch.setattr(nt, "_current_user_email", lambda: w.member)

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)

    async def diagnostics(_self: Any, bot_id: str) -> dict:
        w.worker_calls.append(bot_id)
        return {"id": bot_id, "status": "failed", "error": "token=WORKERTOK",
                "has_screenshot": False,
                "diagnostics": {"tag": "join", "title": "Meet", "controls": ["Ask to join"],
                                "url": "https://meet.google.com/x?k=URLKEY", "body": "BODY"}}

    provider = meeting_bot.SelfHostedProvider
    monkeypatch.setattr(meeting_bot, "resolve_bot_provider", lambda: provider())
    monkeypatch.setattr(provider, "diagnostics", diagnostics)
    for store in (agenda_progress._TEXT, agenda_progress._COVERED, agenda_progress._STARTED):
        store.clear()
    yield w
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": list(w.meetings.values())})


def test_no_colleague_and_no_other_org_reads_my_meeting(world) -> None:
    """Mutation: drop ``load_owned_meeting`` from a route, or let a tool read a
    404 as an empty answer -> red."""
    w = world
    before = w.state()
    mine = w.meetings[w.mel]
    for other in (w.priya, w.zed):
        for tool in MEETING_TOOLS:
            out = w.act(other, tool, mine)
            assert out == {"ok": False, "error": nt._NOT_FOUND, "status": 404}, (
                other, tool.__name__, out)
        listed = w.act(other, nt.notes_live_sessions)
        assert listed["ok"] is True, listed
        assert mine not in listed["rows"] and f"mel title {w.tag}" not in listed["rows"]
        assert w.meetings[other] in listed["rows"]
    assert w.worker_calls == []
    assert w.state() == before


def test_i_read_my_own_meeting_and_nothing_is_written(world) -> None:
    """Mutation: a tool sends a write, or a route refreshes a row -> the state
    changes -> red."""
    w = world
    before = w.state()
    mine = w.meetings[w.mel]
    note = w.act(w.mel, nt.notes_meeting_note, mine)
    assert note["has_note"] is True and f"mel note {w.tag}" in note["note_text"], note
    actions = w.act(w.mel, nt.notes_meeting_actions, mine)
    assert actions["total"] == 1 and f"mel action {w.tag}" in actions["rows"], actions
    agenda = w.act(w.mel, nt.notes_meeting_agenda, mine)
    assert agenda["total"] == 1 and "mel agenda pilot" in agenda["rows"], agenda
    progress = w.act(w.mel, nt.notes_agenda_progress, mine)
    # The stored transcript says "pilot", so the item reads as covered.
    assert progress["total"] == 1 and progress["covered_count"] == 1, progress
    session = w.act(w.mel, nt.notes_live_session, mine)
    assert session["has_session"] is True and '"live"' in session["session"], session
    listed = w.act(w.mel, nt.notes_live_sessions)
    assert listed["total"] == 1 and mine in listed["rows"], listed
    diag = w.act(w.mel, nt.notes_bot_diagnostics, mine)
    assert diag["has_bot"] is True and "Ask to join" in diag["diagnostics"], diag
    text_out = json.dumps(diag)
    for leak in ("WORKERTOK", "URLKEY", "BODY", "not admitted"):
        assert leak not in text_out, leak
    assert w.worker_calls == [f"pb-mel-{w.tag}"]
    status = w.act(w.mel, nt.notes_bot_status)
    assert status["ok"] is True and isinstance(status["configured"], bool), status
    assert w.state() == before


def test_each_member_reads_only_the_own_live_list(world) -> None:
    w = world
    for who in (w.mel, w.priya, w.zed):
        listed = w.act(who, nt.notes_live_sessions)
        assert listed["total"] == 1, (who, listed)
        assert w.meetings[who] in listed["rows"]
        for other, mid in w.meetings.items():
            if other != who:
                assert mid not in listed["rows"], (who, other)
