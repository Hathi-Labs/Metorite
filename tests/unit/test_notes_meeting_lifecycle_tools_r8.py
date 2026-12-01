"""Task 4645 (P-4e3): R8 of the four lifecycle writes, through the real routes.

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. Module:
``acb_skills.notes_meeting_lifecycle_tools``.

The tools call the real Notes router over ASGI, on the phase-4 promoted
catalog, as the app role under FORCE row level security. Org A holds Mel and
Priya. Org B holds Zed. Each member owns one meeting with two action items.
What is locked (R7):

1. For each tool, the card shows the row that the route then wrote. The test
   reads the row from the database as the superuser, and parses the card. The
   create card shows the stored meeting. The approve card shows the title and
   the notes of the stored task. The delete card shows the counts of the rows
   that went.
2. The approve of an email item makes a task of the member, and sends nothing:
   the reference of the item is the id of that task.
3. Priya (same org) and Zed (other org) get "not found" from each tool on
   Mel's meeting. Priya's own meeting with Mel's action id gets "not in that
   meeting". No card shows, and no row changes.

Run (a ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_meeting_lifecycle_tools_r8.py -v -rs

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.notes", reason="gateway not installed")

import httpx
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common.db import bind_tenant, release_tenant
from acb_skills import ask_tools
from acb_skills import notes_meeting_lifecycle_tools as lt
from acb_skills import notes_meeting_write_tools as mw
from acb_skills import notes_read_tools as nt
from acb_skills import notes_write_tools as nw
from fastapi import FastAPI, Request
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_REAL_CLIENT = httpx.AsyncClient
_FENCED = re.compile(r"«([^»]*)»")


class _World:
    def __init__(self, promoted: Any) -> None:  # noqa: F811
        self.p = promoted
        self.tag = uuid.uuid4().hex[:8]
        self.mel = f"mel.{self.tag}@t4645-a.example.test"
        self.priya = f"priya.{self.tag}@t4645-a.example.test"
        self.zed = f"zed.{self.tag}@t4645-b.example.test"
        self.orgs = {self.mel: promoted.org_a, self.priya: promoted.org_a,
                     self.zed: promoted.org_b}
        self.member = self.mel
        self.meetings: dict[str, str] = {}
        self.task_item: dict[str, str] = {}
        self.mail_item: dict[str, str] = {}
        self.cards: list[str] = []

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

    def q(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        with self.p.admin_engine.connect() as c:
            return [dict(r) for r in c.execute(text(sql), params).mappings()]

    def state(self) -> list[Any]:
        """Each meeting, item, task and audit row of the three members."""
        mids = list(self.meetings.values())
        people = [self.mel, self.priya, self.zed]
        return [
            self.q("SELECT id::text, title, status FROM meeting "
                   "WHERE id = ANY(CAST(:m AS uuid[])) ORDER BY id", m=mids),
            self.q("SELECT id::text, status, dispatch_ref FROM action_item "
                   "WHERE meeting_id = ANY(CAST(:m AS uuid[])) ORDER BY id", m=mids),
            self.q("SELECT count(*) AS n FROM pm_tasks WHERE lower(created_by) = ANY(:e)",
                   e=people),
            self.q("SELECT count(*) AS n FROM audit_event WHERE target = ANY(:t)",
                   t=[f"meeting:{m}" for m in mids]),
        ]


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
            # The member, for the task that an approve captures.
            c.execute(text(
                "INSERT INTO app_user (email, display_name, role, status, organization_id) "
                "SELECT :e, :e, 'employee', 'active', CAST(:o AS uuid) WHERE NOT EXISTS "
                "(SELECT 1 FROM app_user WHERE lower(email) = :e)"), {"e": email, "o": org})
            mid, task_item, mail_item = (str(uuid.uuid4()) for _ in range(3))
            w.meetings[email], w.task_item[email], w.mail_item[email] = mid, task_item, mail_item
            name = email.split(".", 1)[0]
            c.execute(text(
                "INSERT INTO meeting (id, organization_id, platform, start_at, title, status, "
                "owner_email, summary_md, scheduled_at) VALUES (CAST(:m AS uuid), "
                "CAST(:o AS uuid), 'meet', now(), :t, 'ready', :own, '# notes', "
                "'2026-12-01T10:00:00+00:00')"),
                {"m": mid, "o": org, "t": f"{name} title {w.tag}", "own": email})
            for idx in range(3):
                c.execute(text(
                    "INSERT INTO transcript_segment (meeting_id, organization_id, idx, "
                    "start_s, end_s, text, speaker_label) VALUES (CAST(:m AS uuid), "
                    "CAST(:o AS uuid), :i, :i, :i + 1, 'words', 'S1')"),
                    {"m": mid, "o": org, "i": idx})
            c.execute(text(
                "INSERT INTO meeting_recording (meeting_id, organization_id, channel, "
                "artifact_path) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'upload', :p)"),
                {"m": mid, "o": org, "p": f"t4645/{w.tag}/{name}.webm"})
            c.execute(text(
                "INSERT INTO meeting_note (meeting_id, organization_id, notes_md, updated_by) "
                "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), :n, :own)"),
                {"m": mid, "o": org, "n": f"{name} note", "own": email})
            for aid, desc, kind, due in ((task_item, f"{name} sends the quote", "task", "Friday"),
                                         (mail_item, f"{name} emails the deck", "email", None)):
                c.execute(text(
                    "INSERT INTO action_item (id, meeting_id, organization_id, description, "
                    "confidence, status, kind, due_hint) VALUES (CAST(:a AS uuid), "
                    "CAST(:m AS uuid), CAST(:o AS uuid), :d, 0.9, 'draft', :k, :due)"),
                    {"a": aid, "m": mid, "o": org, "d": desc, "k": kind, "due": due})


@pytest.fixture
def world(promoted, monkeypatch, tmp_path):  # noqa: F811
    from gateway.routes.projects import personal

    w = _World(promoted)
    _seed(w)
    transport = httpx.ASGITransport(app=_app(w))
    monkeypatch.setattr(nw.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    monkeypatch.setattr(nt, "_current_user_email", lambda: w.member)
    monkeypatch.setenv("NOTES_MEDIA_DIR", str(tmp_path))

    async def emit(event_type: str, payload: dict) -> None:
        return None

    monkeypatch.setattr(personal, "emit", emit)

    async def approve(_title: str, _detail: str = "", context: str = "", **_k: Any) -> bool:
        w.cards.append(str(context))
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", approve)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    yield w
    people = [w.mel, w.priya, w.zed]
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_tasks WHERE lower(created_by) = ANY(:e)"), {"e": people})
        c.execute(text("DELETE FROM pm_projects WHERE lower(personal_owner) = ANY(:e)"),
                  {"e": people})
        c.execute(text("DELETE FROM meeting WHERE lower(owner_email) = ANY(:e) "
                       "OR id = ANY(CAST(:ids AS uuid[]))"),
                  {"e": people, "ids": list(w.meetings.values())})
        c.execute(text("DELETE FROM audit_event WHERE lower(actor) = ANY(:e)"), {"e": people})
        c.execute(text("DELETE FROM app_user WHERE email = ANY(:e)"), {"e": people})


def _value(card: str, prefix: str) -> str:
    """The fenced value of the one card line that starts with *prefix*."""
    found = [_FENCED.search(line).group(1) for line in card.split("\n")
             if line.startswith(prefix) and _FENCED.search(line)]
    assert len(found) == 1, (prefix, card)
    return found[0]


def _count(card: str, prefix: str) -> int:
    lines = [line for line in card.split("\n") if line.startswith(prefix)]
    assert len(lines) == 1, (prefix, card)
    return int(re.search(r"\d+", lines[0][len(prefix):]).group(0))


def test_each_card_shows_the_row_that_the_route_writes(world) -> None:
    """Mutation: build a card from the input of the model and not from the
    read of the server, or show the item text where the route writes a cut
    title -> red."""
    w = world
    mine = w.meetings[w.mel]
    others = [w.q("SELECT id::text, title FROM meeting WHERE owner_email = :e", e=e)
              for e in (w.priya, w.zed)]

    # Create: the card is the stored meeting.
    out = w.act(w.mel, lt.notes_create_meeting, f"Board review {w.tag}", "other", "retro")
    assert out["ok"] is True and out["decision"] == "approved", out
    card = w.cards[-1]
    row = w.q("SELECT title, platform, template_key, scheduled_at, status, owner_email, "
              "organization_id::text AS org FROM meeting WHERE id = CAST(:m AS uuid)",
              m=out["meeting_id"])[0]
    assert _value(card, "Title:") == row["title"]
    assert _value(card, "Kind:") == row["platform"] == "other"
    assert _value(card, "Template:") == row["template_key"]
    assert "Planned for: (no time)" in card and row["scheduled_at"] is None
    assert (row["status"], row["owner_email"], row["org"]) == ("draft", w.mel, w.orgs[w.mel])
    w.meetings["created"] = out["meeting_id"]

    # Approve an email item: one task of the member, and no send.
    out = w.act(w.mel, lt.notes_approve_action, mine, w.mail_item[w.mel])
    assert out["ok"] is True and out["decision"] == "approved", out
    card = w.cards[-1]
    item = w.q("SELECT status, dispatch_ref, dispatched_at FROM action_item "
               "WHERE id = CAST(:a AS uuid)", a=w.mail_item[w.mel])[0]
    task = w.q("SELECT id::text, title, description, created_by, "
               "organization_id::text AS org FROM pm_tasks WHERE id::text = :t",
               t=item["dispatch_ref"])[0]
    assert item["status"] == "created" and out["task_id"] == task["id"]
    assert not item["dispatch_ref"].startswith(("sent:", "draft:", "artifact:"))
    assert _value(card, "New task title:") == task["title"]
    assert _value(card, "New task notes:") == task["description"]
    assert (task["created_by"].lower(), task["org"]) == (w.mel, w.orgs[w.mel])
    assert "It sends no email" in card

    # Approve a task item with a due hint: the notes hold it as the route writes it.
    out = w.act(w.mel, lt.notes_approve_action, mine, w.task_item[w.mel])
    assert out["ok"] is True, out
    task = w.q("SELECT t.title, t.description FROM pm_tasks t JOIN action_item a "
               "ON a.dispatch_ref = t.id::text WHERE a.id = CAST(:a AS uuid)",
               a=w.task_item[w.mel])[0]
    assert _value(w.cards[-1], "New task title:") == task["title"]
    assert _value(w.cards[-1], "New task notes:") == task["description"]
    assert "Due (as stated): Friday." in task["description"]

    # A decided item is refused, with no card.
    seen = len(w.cards)
    out = w.act(w.mel, lt.notes_reject_action, mine, w.task_item[w.mel])
    assert out["ok"] is False and "decided already" in out["error"], out
    assert len(w.cards) == seen

    # Reject: a fresh draft item of Mel's meeting.
    fresh = str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO action_item (id, meeting_id, organization_id, description, "
            "confidence, status, kind) VALUES (CAST(:a AS uuid), CAST(:m AS uuid), "
            "CAST(:o AS uuid), 'book the room', 0.6, 'draft', 'task')"),
            {"a": fresh, "m": mine, "o": w.orgs[w.mel]})
    out = w.act(w.mel, lt.notes_reject_action, mine, fresh)
    assert out["ok"] is True, out
    assert _value(w.cards[-1], "Action item:") == "book the room"
    assert w.q("SELECT status FROM action_item WHERE id = CAST(:a AS uuid)",
               a=fresh)[0]["status"] == "rejected"

    # Delete: the counts on the card are the rows that go.
    before = {
        "rec": w.q("SELECT count(*) AS n FROM meeting_recording "
                   "WHERE meeting_id = CAST(:m AS uuid)", m=mine)[0]["n"],
        "seg": w.q("SELECT count(*) AS n FROM transcript_segment "
                   "WHERE meeting_id = CAST(:m AS uuid)", m=mine)[0]["n"],
        "act": w.q("SELECT count(*) AS n FROM action_item "
                   "WHERE meeting_id = CAST(:m AS uuid)", m=mine)[0]["n"],
    }
    out = w.act(w.mel, lt.notes_delete_meeting, mine)
    assert out["ok"] is True and out["decision"] == "approved", out
    card = w.cards[-1]
    assert _value(card, "Meeting:") == f"mel title {w.tag}"
    assert _count(card, "Recordings that go:") == before["rec"] == 1
    assert _count(card, "Transcript segments that go:") == before["seg"] == 3
    assert _count(card, "Action items that go:") == before["act"] == 3
    assert "An edited note goes: yes" in card and "It cannot be undone." in card
    assert w.q("SELECT id FROM meeting WHERE id = CAST(:m AS uuid)", m=mine) == []
    assert w.q("SELECT id FROM action_item WHERE meeting_id = CAST(:m AS uuid)", m=mine) == []
    audit = w.q("SELECT actor FROM audit_event WHERE action = 'notes.meeting_deleted' "
                "AND target = :t", t=f"meeting:{mine}")
    assert [a["actor"] for a in audit] == [w.mel]
    # The tasks that Mel made stay.
    assert w.q("SELECT count(*) AS n FROM pm_tasks WHERE lower(created_by) = :e",
               e=w.mel)[0]["n"] == 2
    assert [w.q("SELECT id::text, title FROM meeting WHERE owner_email = :e", e=e)
            for e in (w.priya, w.zed)] == others


def test_no_colleague_and_no_other_org_acts_on_my_meeting(world) -> None:
    """Mutation: drop the owner check of a route, send an action POST by its id
    alone, or let a tool read a 404 as an empty row -> a card and a write -> red."""
    w = world
    mine = w.meetings[w.mel]
    before = w.state()
    for other in (w.priya, w.zed):
        for tool, args in ((lt.notes_delete_meeting, (mine,)),
                           (lt.notes_approve_action, (mine, w.task_item[w.mel])),
                           (lt.notes_reject_action, (mine, w.mail_item[w.mel]))):
            out = w.act(other, tool, *args)
            assert out == {"ok": False, "error": mw._NOT_FOUND, "status": 404}, (
                other, tool.__name__, out)
    # Priya's own meeting with Mel's item: the item is not in her meeting.
    for tool in (lt.notes_approve_action, lt.notes_reject_action):
        out = w.act(w.priya, tool, w.meetings[w.priya], w.task_item[w.mel])
        assert out == {"ok": False, "error": lt._NO_ITEM}, (tool.__name__, out)
    assert w.cards == []
    assert w.state() == before
