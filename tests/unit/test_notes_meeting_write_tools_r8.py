"""Task 4345 (P-4e-2): R8 of the seven meeting writes, through the real routes.

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. Module:
``acb_skills.notes_meeting_write_tools``.

The tools call the real Notes router over ASGI, on the phase-4 promoted
catalog, as the app role under FORCE row level security. Org A holds Mel and
Priya. Org B holds Zed. Each member owns one meeting. What is locked (R7):

1. For each tool, the card shows the row that the database held before the
   write, and the row that the route then wrote. The test reads both from the
   database as the superuser, and parses the card. They are the same.
2. Priya (same org) and Zed (other org) get "not found" from each tool on
   Mel's meeting. They see no card, and no row of any meeting changes.
3. The speaker write keeps each name that the member did not name.
4. The meeting read shows the brief, and the detail says ``has_brief``. The
   card of a meeting with no owner says that the organization shares it.

Run (a ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_meeting_write_tools_r8.py -v -rs

Without the database every test here SKIPS. A skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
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
        self.mel = f"mel.{self.tag}@t4345-a.example.test"
        self.priya = f"priya.{self.tag}@t4345-a.example.test"
        self.zed = f"zed.{self.tag}@t4345-b.example.test"
        self.orgs = {self.mel: promoted.org_a, self.priya: promoted.org_a,
                     self.zed: promoted.org_b}
        self.member = self.mel
        self.meetings: dict[str, str] = {}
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

    def row(self, who: str) -> dict[str, Any]:
        """The meeting of *who* and its note, as the superuser sees them."""
        with self.p.admin_engine.connect() as c:
            m = c.execute(text(
                "SELECT title, template_key, copilot_enabled, scratch_notes, copilot_brief, "
                "agenda, attendees, speaker_names, owner_email, organization_id::text "
                "FROM meeting WHERE id = CAST(:m AS uuid)"), {"m": self.meetings[who]}
            ).mappings().one()
            note = c.execute(text(
                "SELECT notes_md, updated_by FROM meeting_note "
                "WHERE meeting_id = CAST(:m AS uuid)"), {"m": self.meetings[who]}
            ).mappings().one_or_none()
        return {**dict(m), "notes_md": note["notes_md"] if note else None,
                "note_by": note["updated_by"] if note else None}

    def state(self) -> list[dict[str, Any]]:
        return [self.row(who) for who in (self.mel, self.priya, self.zed)]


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
                "INSERT INTO meeting (id, organization_id, platform, start_at, title, status, "
                "owner_email, template_key, scratch_notes, copilot_brief, attendees, agenda, "
                "speaker_names) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now(), "
                ":t, 'ready', :own, 'standup', :s, :b, CAST(:att AS jsonb), "
                "CAST(:ag AS jsonb), CAST(:sp AS jsonb))"),
                {"m": mid, "o": org, "t": f"{name} title {w.tag}", "own": email,
                 "s": f"{name} rough\nsecond line", "b": f"{name} brief",
                 "att": json.dumps([{"name": "Dev", "email": "dev@acme.test"},
                                    {"name": "Ana", "email": "ana@acme.test"}]),
                 "ag": json.dumps([{"title": f"{name} pricing", "notes": "dates"},
                                   {"title": "Next steps", "notes": ""}]),
                 "sp": json.dumps({"S1": name.title(), "S2": "Dev"})})
            for idx, label in enumerate(("S1", "S2", "S3")):
                c.execute(text(
                    "INSERT INTO transcript_segment (meeting_id, organization_id, idx, "
                    "start_s, end_s, text, speaker_label) VALUES (CAST(:m AS uuid), "
                    "CAST(:o AS uuid), :i, :i, :i + 1, 'words', :l)"),
                    {"m": mid, "o": org, "i": idx, "l": label})
            c.execute(text(
                "INSERT INTO meeting_note (meeting_id, organization_id, notes_md, updated_by) "
                "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), :n, :own)"),
                {"m": mid, "o": org, "n": f"{name} note {w.tag}\nline two", "own": email})


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    w = _World(promoted)
    _seed(w)
    transport = httpx.ASGITransport(app=_app(w))
    monkeypatch.setattr(nw.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    monkeypatch.setattr(nt, "_current_user_email", lambda: w.member)

    async def approve(_title: str, _detail: str = "", context: str = "", **_k: Any) -> bool:
        w.cards.append(str(context))
        return True

    monkeypatch.setattr(ask_tools, "request_confirmation", approve)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    yield w
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": list(w.meetings.values())})


def _lines(card: str, prefix: str) -> list[str]:
    """The fenced value of each card line that starts with *prefix*."""
    return [_FENCED.search(line).group(1) for line in card.split("\n")
            if line.startswith(prefix) and _FENCED.search(line)]


def _list(card: str, part: str) -> list[list[str]]:
    """The fenced values of each list row of *part* (``now`` or ``after``)."""
    return [_FENCED.findall(line) for line in card.split("\n")
            if line.startswith(f"- {part} ")]


def _calls(mid: str) -> dict[str, Callable[[], Callable[..., Any]]]:
    return {
        "notes_update_meeting": (mw.notes_update_meeting, (mid,),
                                 {"title": "Pilot review", "copilot_enabled": True}),
        "notes_set_meeting_note": (mw.notes_set_meeting_note, (mid, "New note\nline 2"), {}),
        "notes_set_meeting_scratch": (mw.notes_set_meeting_scratch, (mid, "Stress dates"), {}),
        "notes_set_meeting_brief": (mw.notes_set_meeting_brief, (mid, "Win the pilot"), {}),
        "notes_set_meeting_agenda": (mw.notes_set_meeting_agenda, (mid, [
            {"title": "- Pricing", "notes": "dates"}, {"title": "Close"}]), {}),
        "notes_set_meeting_attendees": (mw.notes_set_meeting_attendees, (mid, [
            {"name": "Dev", "email": "dev@acme.test"}, {"name": "Bo", "email": ""}]), {}),
        "notes_name_meeting_speakers": (mw.notes_name_meeting_speakers,
                                        (mid, {"S2": "", "S3": "Ana"}), {}),
    }


def test_each_card_shows_the_row_before_and_the_row_written(world) -> None:
    """Mutation: build a card from the input of the model and not from the
    read of the server, or send a value that the route changes -> red."""
    w = world
    mine = w.meetings[w.mel]
    others = [w.row(w.priya), w.row(w.zed)]
    for name, (tool, args, kw) in _calls(mine).items():
        before = w.row(w.mel)
        w.cards.clear()
        out = w.act(w.mel, tool, *args, **kw)
        assert out["ok"] is True and out["decision"] == "approved", (name, out)
        assert len(w.cards) == 1, name
        card, after = w.cards[0], w.row(w.mel)
        if name == "notes_update_meeting":
            assert f"title: «{before['title']}» to «{after['title']}»" in card
            assert after["title"] == "Pilot review" and after["copilot_enabled"] is True
            assert "copilot_enabled: (the account default) to «on»" in card
        elif name == "notes_set_meeting_note":
            assert _lines(card, "Note, now line") == before["notes_md"].split("\n")
            assert "\n".join(_lines(card, "Note, new line")) == after["notes_md"]
            assert after["note_by"] == w.mel
        elif name == "notes_set_meeting_scratch":
            assert _lines(card, "Rough notes, now line") == before["scratch_notes"].split("\n")
            assert "\n".join(_lines(card, "Rough notes, new line")) == after["scratch_notes"]
        elif name == "notes_set_meeting_brief":
            assert _lines(card, "Brief, now line") == [before["copilot_brief"]]
            assert "\n".join(_lines(card, "Brief, new line")) == after["copilot_brief"]
        elif name == "notes_set_meeting_agenda":
            shown = [[i["title"], i["notes"]] if i["notes"] else [i["title"]]
                     for i in after["agenda"]]
            assert _list(card, "after") == shown == [["Pricing", "dates"], ["Close"]]
            assert _list(card, "now") == [[i["title"], i["notes"]] if i["notes"]
                                          else [i["title"]] for i in before["agenda"]]
        elif name == "notes_set_meeting_attendees":
            def rows(items: list[dict[str, str]]) -> list[list[str]]:
                return [[a[k] for k in ("name", "email") if a[k]] for a in items]
            assert _list(card, "after") == rows(after["attendees"])
            assert _list(card, "now") == rows(before["attendees"])
            assert "This save removes 1 of the rows now: name «Ana»" in card
        else:
            assert after["speaker_names"] == {"S1": "Mel", "S3": "Ana"}
            assert "Speaker S2: «Dev» to (empty)" in card
            assert "Speaker S3: (empty) to «Ana»" in card
            assert "The 1 other names stay as they are." in card
        assert after["owner_email"] == w.mel and after["organization_id"] == w.orgs[w.mel]
    assert [w.row(w.priya), w.row(w.zed)] == others


def test_no_colleague_and_no_other_org_writes_my_meeting(world) -> None:
    """Mutation: drop the owner check of a route, or let a tool read a 404 as
    an empty row -> a card and a write -> red."""
    w = world
    before = w.state()
    for other in (w.priya, w.zed):
        for name, (tool, args, kw) in _calls(w.meetings[w.mel]).items():
            out = w.act(other, tool, *args, **kw)
            assert out == {"ok": False, "error": mw._NOT_FOUND, "status": 404}, (
                other, name, out)
    assert w.cards == []
    assert w.state() == before


def test_the_read_shows_the_brief_and_a_shared_meeting_says_so(world, monkeypatch) -> None:
    """Mutation: drop ``has_brief`` from the detail columns, or keep "Your own
    meeting" on a meeting with no owner -> red."""
    from acb_skills import egress

    async def mark(*_a: Any, **_k: Any) -> bool:
        return True

    monkeypatch.setattr(egress, "mark_untrusted_answer", mark)
    w = world
    read = w.act(w.mel, nt.notes_meeting, w.meetings[w.mel])
    assert read["ok"] is True, read
    assert '"has_brief":true' in read["meeting"] and "mel brief" in read["meeting"]
    legacy = str(uuid.uuid4())
    w.meetings["legacy"] = legacy
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO meeting (id, organization_id, platform, start_at, title, status) "
            "VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now(), :t, 'ready')"),
            {"m": legacy, "o": w.orgs[w.mel], "t": f"legacy {w.tag}"})
    out = w.act(w.priya, mw.notes_set_meeting_brief, legacy, "Shared brief")
    assert out["ok"] is True, out
    assert mw._SHARED_CARD in w.cards[-1] and mw._NOTE_CARD not in w.cards[-1]
    out = w.act(w.zed, mw.notes_set_meeting_brief, legacy, "Other org")
    assert out == {"ok": False, "error": mw._NOT_FOUND, "status": 404}, out
