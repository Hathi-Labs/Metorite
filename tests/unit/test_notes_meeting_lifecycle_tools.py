"""Task 4645 (P-4e3): the four lifecycle writes of the ``notes`` pack, hermetic.

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. Module:
``acb_skills.notes_meeting_lifecycle_tools``.

A fake gateway answers each route over ``httpx.MockTransport`` and records each
request. What is locked, each with its mutation (R7):

1. One card shows BEFORE the one write, and the write sends what the card shows.
2. A decline, a steer and a chat with no card write nothing.
3. A meeting or an item that moved while the card waited stops the write.
4. A meeting of another member (404), an item that is not in the meeting, a bad
   id, a shared room and no member send no write and show no card.
5. An item that is decided already is refused before the card.
6. The approve card shows the task title and notes that the route builds, and
   the card of an email item says that it sends no email.
7. The delete card shows the counts of what goes, and says it has no undo.
8. A held chat holds off each write. The 4 rows are COVERED, and the two
   action rows that can reach a person stay debt.

Run: ``uv run pytest tests/unit/test_notes_meeting_lifecycle_tools.py -q``.
"""
from __future__ import annotations

import copy
import inspect
import json
from typing import Any

import httpx
import pytest
from acb_common import get_settings
from acb_skills import ask_tools, egress
from acb_skills import chat_parity as cp
from acb_skills import notes_meeting_lifecycle_tools as lt
from acb_skills import notes_meeting_write_tools as mw
from acb_skills import notes_read_tools as nt
from acb_skills import notes_write_tools as nw

MEMBER = "mel@example.test"
MID = "5b1d7c3e-2a4f-4e6b-8c9d-0e1f2a3b4c5d"
OTHER = "9a8b7c6d-5e4f-4a3b-9c2d-1e0f9a8b7c6d"
AID = "1c2d3e4f-5a6b-4c7d-8e9f-0a1b2c3d4e5f"
AID2 = "2d3e4f5a-6b7c-4d8e-9f0a-1b2c3d4e5f6a"
NEW = "7e6d5c4b-3a2f-4e1d-9c8b-7a6f5e4d3c2b"
_REAL_CLIENT = httpx.AsyncClient

MEETING: dict[str, Any] = {
    "id": MID, "title": "Sales sync", "platform": "meet", "status": "ready",
    "owner_email": MEMBER, "scheduled_at": "2026-12-01T10:00:00+00:00",
    "start_at": "2026-12-01T10:02:00+00:00", "has_notes": True,
    "summary_md": "# Notes", "attendees": [{"name": "Dev", "email": "dev@acme.test"}],
    "recordings": [{"id": "r1"}, {"id": "r2"}],
    "segments": [{"idx": 0}, {"idx": 1}, {"idx": 2}],
}
ACTIONS: list[dict[str, Any]] = [
    {"id": AID, "description": "Send the quote to Acme", "confidence": 0.9,
     "status": "draft", "due_hint": "Friday", "kind": "task", "resulting_task_id": None,
     "dispatch_ref": None},
    {"id": AID2, "description": "Email the deck", "confidence": 0.7, "status": "created",
     "due_hint": None, "kind": "email", "resulting_task_id": None, "dispatch_ref": "sent:1"},
]
TEMPLATES = [{"key": k, "label": k.title()} for k in ("standup", "retro")]


class _Gateway:
    def __init__(self) -> None:
        self.meeting = copy.deepcopy(MEETING)
        self.actions = copy.deepcopy(ACTIONS)
        self.calls: list[tuple[str, str, Any]] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        method, path = request.method, request.url.path
        body = json.loads(request.content) if request.content else None
        self.calls.append((method, path, body))
        assert request.headers["x-user-email"] == MEMBER
        if f"/{OTHER}" in path:
            return httpx.Response(404, json={"detail": "meeting not found"})
        base = f"/notes/meetings/{MID}"
        if (method, path) == ("GET", "/notes/templates"):
            return httpx.Response(200, json=TEMPLATES)
        if (method, path) == ("GET", base):
            return httpx.Response(200, json=copy.deepcopy(self.meeting))
        if (method, path) == ("GET", f"{base}/actions"):
            return httpx.Response(200, json=copy.deepcopy(self.actions))
        if (method, path) == ("POST", "/notes/meetings"):
            return httpx.Response(201, json={**body, "id": NEW, "status": "draft"})
        if (method, path) == ("DELETE", base):
            return httpx.Response(204)
        if method == "POST" and path.startswith("/notes/actions/"):
            aid = path.split("/")[3]
            verb = path.rsplit("/", 1)[1]
            return httpx.Response(200, json={
                "action_id": aid, "status": "created" if verb == "approve" else "rejected",
                "resulting_task_id": "t-1" if verb == "approve" else None})
        return httpx.Response(404, json={"detail": "Not Found"})

    def writes(self) -> list[tuple[str, str, Any]]:
        return [c for c in self.calls if c[0] != "GET"]


@pytest.fixture
def gw(monkeypatch) -> _Gateway:
    g = _Gateway()
    transport = httpx.MockTransport(g.handle)
    monkeypatch.setattr(nw.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    monkeypatch.setattr(nt, "_current_user_email", lambda: MEMBER)
    return g


class _Card:
    def __init__(self, g: _Gateway) -> None:
        self.g = g
        self.answer: Any = True
        self.open = True
        self.during: Any = None
        self.shown: list[dict[str, Any]] = []

    async def ask(self, title: str, detail: str = "", context: str = "", **kw: Any) -> Any:
        self.shown.append({"title": title, "detail": detail, "context": str(context),
                           "kw": kw, "writes_before": len(self.g.writes())})
        if self.during is not None:
            self.during()
        return self.answer


@pytest.fixture
def card(gw, monkeypatch) -> _Card:
    c = _Card(gw)
    monkeypatch.setattr(ask_tools, "request_confirmation", c.ask)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: c.open)
    return c


BASE = f"/notes/meetings/{MID}"
CALLS = {
    "notes_create_meeting": lambda: lt.notes_create_meeting(
        "Board review", "other", "retro"),
    "notes_delete_meeting": lambda: lt.notes_delete_meeting(MID),
    "notes_approve_action": lambda: lt.notes_approve_action(MID, AID),
    "notes_reject_action": lambda: lt.notes_reject_action(MID, AID),
}
WRITES = {
    "notes_create_meeting": ("POST", "/notes/meetings", {
        "title": "Board review", "platform": "other", "template_key": "retro",
        "scheduled_at": None}),
    "notes_delete_meeting": ("DELETE", BASE, None),
    "notes_approve_action": ("POST", f"/notes/actions/{AID}/approve", None),
    "notes_reject_action": ("POST", f"/notes/actions/{AID}/reject", None),
}
#: The tools that read a stored row first, and how that row moves.
MOVES = {
    "notes_delete_meeting": lambda g: g.meeting["recordings"].append({"id": "r3"}),
    "notes_approve_action": lambda g: g.actions[0].update(description="Moved"),
    "notes_reject_action": lambda g: g.actions[0].update(status="rejected"),
}


# ── 1. One card, then one write ─────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(CALLS))
async def test_one_card_shows_before_the_one_write(gw, card, name) -> None:
    """Mutation: write before the card, or write twice -> red."""
    out = await CALLS[name]()
    assert out["ok"] is True and out["decision"] == "approved", out
    assert len(card.shown) == 1 and card.shown[0]["writes_before"] == 0
    assert gw.writes() == [WRITES[name]]
    kw = card.shown[0]["kw"]
    assert kw["non_interactive_default"] == "deny" and kw["responder"] == MEMBER
    assert kw["fenced"] is True and kw["close_on_steer"] is True


def test_each_tool_has_a_call_and_a_write() -> None:
    assert ({fn.__name__ for fn in lt.NOTES_MEETING_LIFECYCLE_TOOLS}
            == set(CALLS) == set(WRITES))


# ── 2. No approve, no write ─────────────────────────────────────────────────


@pytest.mark.parametrize("name", sorted(CALLS))
@pytest.mark.parametrize(("answer", "channel", "decision"), [
    (False, True, "stopped"), (None, True, "stopped"),
    (ask_tools.REVISED, True, "revised"), (False, False, "no_card")])
async def test_no_approve_writes_nothing(gw, card, name, answer, channel, decision) -> None:
    """Mutation: send on any answer that is not ``True`` -> red."""
    card.answer, card.open = answer, channel
    out = await CALLS[name]()
    assert out["ok"] is False and out["decision"] == decision, out
    assert gw.writes() == []


# ── 3. A row that moved stops the write ─────────────────────────────────────


@pytest.mark.parametrize("name", sorted(MOVES))
async def test_a_row_that_moved_while_the_card_waited_writes_nothing(gw, card, name) -> None:
    """Mutation: drop the second read -> the write acts on a row that the card
    did not show -> red."""
    card.during = lambda: MOVES[name](gw)
    out = await CALLS[name]()
    assert out["ok"] is False and "changed" in out["error"], out
    assert out["decision"] == "approved"
    assert gw.writes() == []


async def test_a_meeting_that_is_gone_after_the_card_deletes_nothing(gw, card) -> None:
    """Mutation: read a 404 of the second read as a match -> red."""
    def gone() -> None:
        gw.meeting["id"] = OTHER
    card.during = gone
    out = await lt.notes_delete_meeting(MID)
    assert out == {"ok": False, "error": lt._MEETING_MOVED, "decision": "approved"}, out
    assert gw.writes() == []


# ── 4. Another member's meeting, an unknown item, a bad id, no member ──────


@pytest.mark.parametrize("name", ["notes_delete_meeting", "notes_approve_action",
                                  "notes_reject_action"])
async def test_a_meeting_of_another_member_is_refused(gw, card, name) -> None:
    """The route answers 404 for a meeting of another member. Mutation: read a
    404 as an empty row -> a card and a write -> red."""
    tool = getattr(lt, name)
    out = await (tool(OTHER) if name == "notes_delete_meeting" else tool(OTHER, AID))
    assert out == {"ok": False, "error": mw._NOT_FOUND, "status": 404}, out
    assert card.shown == [] and gw.writes() == []


@pytest.mark.parametrize("name", ["notes_approve_action", "notes_reject_action"])
async def test_an_item_that_is_not_in_the_meeting_is_refused(gw, card, name) -> None:
    """An item of another member is not in the list of my meeting. Mutation:
    send the POST by the action id alone -> red."""
    out = await getattr(lt, name)(MID, OTHER)
    assert out == {"ok": False, "error": lt._NO_ITEM}, out
    assert card.shown == [] and gw.writes() == []


@pytest.mark.parametrize("name", ["notes_approve_action", "notes_reject_action"])
async def test_an_item_that_the_route_no_longer_finds_says_so(gw, card, name,
                                                             monkeypatch) -> None:
    real = gw.handle

    def handle(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            gw.calls.append((request.method, request.url.path, None))
            return httpx.Response(404, json={"detail": "action item not found"})
        return real(request)

    transport = httpx.MockTransport(handle)
    monkeypatch.setattr(nw.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    out = await getattr(lt, name)(MID, AID)
    assert out == {"ok": False, "error": lt._NO_ITEM, "status": 404}, out


@pytest.mark.parametrize("bad", ["", "abc", f"{MID}/../x", "1" * 36])
async def test_a_bad_id_sends_no_request(gw, card, bad) -> None:
    for out in (await lt.notes_delete_meeting(bad), await lt.notes_approve_action(bad, AID),
                await lt.notes_reject_action(bad, AID)):
        assert out == {"ok": False, "error": mw._BAD_ID}, out
    for out in (await lt.notes_approve_action(MID, bad),
                await lt.notes_reject_action(MID, bad)):
        assert out == {"ok": False, "error": lt._BAD_ACTION_ID}, out
    assert gw.calls == [] and card.shown == []


@pytest.mark.parametrize("name", sorted(CALLS))
@pytest.mark.parametrize(("user", "room"), [("", False), (MEMBER, True)])
async def test_a_room_or_no_member_sends_no_request(gw, card, monkeypatch, name, user,
                                                    room) -> None:
    monkeypatch.setattr(nt, "_current_user_email", lambda: user)
    if room:
        monkeypatch.setattr(nw, "run_member_address", lambda _u: None)
    out = await CALLS[name]()
    assert out["ok"] is False and out["error"] in (nw._NO_MEMBER, nw._SHARED_ROOM), out
    assert gw.calls == [] and card.shown == []


# ── 5. A decided item ───────────────────────────────────────────────────────


@pytest.mark.parametrize("name", ["notes_approve_action", "notes_reject_action"])
@pytest.mark.parametrize("change", [
    {"status": "rejected"}, {"status": "created"}, {"dispatch_ref": "sent:9"},
    {"resulting_task_id": "t-9"}])
async def test_a_decided_item_is_refused_before_the_card(gw, card, name, change) -> None:
    """The approve route makes a task from a rejected item, and it replaces the
    reference of a sent email. Mutation: drop the check -> red."""
    gw.actions[0].update(change)
    out = await getattr(lt, name)(MID, AID)
    assert out["ok"] is False and "decided already" in out["error"], out
    assert card.shown == [] and gw.writes() == []


async def test_a_held_item_gets_no_approve_card_and_keeps_reject(gw, card) -> None:
    """Task 4862: the route marks a held email item with ``held``. Approve
    refuses it before the card. Reject still shows its card.
    Mutation: drop the held check -> red."""
    gw.actions[0].update(kind="email", held=True)
    out = await lt.notes_approve_action(MID, AID)
    assert out["ok"] is False and "possible repeat" in out["error"], out
    assert card.shown == [] and gw.writes() == []
    out = await lt.notes_reject_action(MID, AID)
    assert out["ok"] is True and len(card.shown) == 1
    assert gw.writes() == [("POST", f"/notes/actions/{AID}/reject", None)]


# ── 6. The approve card ─────────────────────────────────────────────────────


async def test_the_approve_card_shows_the_task_that_the_route_builds(gw, card) -> None:
    """Mutation: show the item text and not the task title, or drop the due
    hint from the notes -> red."""
    out = await lt.notes_approve_action(MID, AID)
    assert out == {"ok": True, "decision": "approved", "note": "The task is made.",
                   "meeting_id": MID, "action_id": AID, "task_id": "t-1"}, out
    body = card.shown[0]["context"]
    assert "Meeting: «Sales sync»" in body
    assert "New task title: «Send the quote to Acme»" in body
    assert "New task notes: «From meeting notes. Confidence 90%. Due (as stated): Friday.»" in body
    assert "your own task list" in body and "Kind of item: task" in body


def test_the_approve_tool_says_to_sort_and_not_inbox() -> None:
    """The member reads "To sort" for the list of new tasks (task 7108)."""
    words = lt.notes_approve_action.__doc__ or ""
    assert "To sort" in words and "inbox" not in words.lower()


async def test_the_card_of_an_email_item_says_that_it_sends_no_email(gw, card) -> None:
    """approve_action makes a task for each kind. Mutation: drop the words ->
    the member thinks that approve sends the mail -> red."""
    gw.actions[0]["kind"] = "email"
    out = await lt.notes_approve_action(MID, AID)
    assert out["ok"] is True
    body = card.shown[0]["context"]
    assert "It sends no email" in body and "Kind of item: email" in body


async def test_a_long_item_says_that_the_title_holds_the_first_500(gw, card) -> None:
    gw.actions[0]["description"] = "a" * 640
    out = await lt.notes_approve_action(MID, AID)
    assert out["ok"] is True, out
    body = card.shown[0]["context"]
    assert f"New task title: «{'a' * 500}»" in body
    assert "The item has 640 characters. The task title holds the first 500 only." in body


@pytest.mark.parametrize("text", ["two\nlines", "a «quote»", "x​y", "  padded  "])
async def test_an_item_that_a_card_cannot_show_as_it_is_gets_no_card(gw, card, text) -> None:
    """The route writes the text as it is. Mutation: show a cleaned copy -> the
    card names a title that the route does not write -> red."""
    gw.actions[0]["description"] = text
    out = await lt.notes_approve_action(MID, AID)
    assert out == {"ok": False, "error": lt._WONT_SHOW}, out
    assert card.shown == [] and gw.writes() == []


async def test_the_reject_card_says_that_it_has_no_undo(gw, card) -> None:
    out = await lt.notes_reject_action(MID, AID)
    assert out["ok"] is True
    body = card.shown[0]["context"]
    assert "Action item: «Send the quote to Acme»" in body
    assert "makes no task and sends nothing" in body and "no undo" in body


# ── 7. The delete card and the create card ──────────────────────────────────


async def test_the_delete_card_shows_what_goes_and_has_no_undo(gw, card) -> None:
    """Mutation: drop a count, or the words of no undo -> red."""
    out = await lt.notes_delete_meeting(MID)
    assert out == {"ok": True, "decision": "approved", "note": "The meeting is deleted.",
                   "meeting_id": MID}, out
    shown = card.shown[0]
    body = shown["context"]
    assert shown["title"] == "Delete this meeting for good?"
    for line in ("Meeting: «Sales sync»", "Planned for: «2026-12-01T10:00:00+00:00»",
                 "Recordings that go: 2", "Transcript segments that go: 3",
                 "An edited note goes: yes", "An AI summary goes: yes",
                 "Action items that go: 2, of which 1 are not decided"):
        assert line in body, line
    assert "It cannot be undone." in body and lt._DELETE_MINE in body


async def test_a_meeting_with_no_owner_says_that_the_delete_reaches_each_member(
        gw, card) -> None:
    gw.meeting["owner_email"] = None
    out = await lt.notes_delete_meeting(MID)
    assert out["ok"] is True
    assert lt._DELETE_SHARED in card.shown[0]["context"]


async def test_the_create_card_shows_the_row_that_the_route_stores(gw, card) -> None:
    out = await CALLS["notes_create_meeting"]()
    assert out == {"ok": True, "decision": "approved", "note": "The meeting is created.",
                   "meeting_id": NEW}, out
    body = card.shown[0]["context"]
    for line in ("Title: «Board review»", "Kind: «other»", "Template: «retro»",
                 "Planned for: (no time)"):
        assert line in body, line
    out = await lt.notes_create_meeting("  Plain  ")
    assert gw.writes()[-1] == ("POST", "/notes/meetings", {
        "title": "Plain", "platform": "other", "template_key": None, "scheduled_at": None})
    assert "Template: (none" in card.shown[-1]["context"]


@pytest.mark.parametrize(("kw", "field"), [
    ({"title": ""}, "title"), ({"title": "a" * 201}, "title"),
    ({"title": "x", "platform": "zoom"}, "platform"),
    ({"title": "x", "template_key": "nope"}, "template_key"),
    ({"title": "a «b»"}, "title")])
async def test_a_create_value_the_route_would_change_shows_no_card(gw, card, kw,
                                                                    field) -> None:
    """Mutation: send a value that the route would store in another form -> red."""
    out = await lt.notes_create_meeting(**kw)
    assert out["ok"] is False and field in out["error"], out
    assert card.shown == [] and gw.writes() == []


def test_the_create_tool_sends_no_planned_time() -> None:
    """The route binds the time as text, and asyncpg refuses it (R8 of task
    4645). Mutation: add a time parameter back -> red until the route is fixed."""
    assert "scheduled_at" not in inspect.signature(lt.notes_create_meeting).parameters


# ── 8. The hold and the rows ────────────────────────────────────────────────


def test_no_tool_takes_an_organization_a_caller_or_an_owner() -> None:
    """R5. Mutation: add ``owner_email`` to a tool -> red."""
    identity = {"organization_id", "org_id", "tenant_id", "email", "user", "user_email",
                "owner_email", "member"}
    for fn in lt.NOTES_MEETING_LIFECYCLE_TOOLS:
        assert not set(inspect.signature(fn).parameters) & identity, fn.__name__


def test_a_held_chat_holds_off_each_write(monkeypatch) -> None:
    """Mutation: mark a write ``read_only=True`` -> it stays -> red."""
    monkeypatch.setattr(get_settings(), "held_card_writes_orgs", "*")
    for fn in lt.NOTES_MEETING_LIFECYCLE_TOOLS:
        for item in (fn, fn.__name__):
            assert egress.is_held_off_write(item) is True, fn.__name__
        assert fn.__name__ not in egress.HELD_CARD_WRITE_TOOLS


def test_the_4_lifecycle_rows_are_covered_and_the_sends_stay_debt() -> None:
    rows = {
        "POST /api/notes/meetings": "notes_create_meeting",
        "DELETE /api/notes/meetings/{}": "notes_delete_meeting",
        "POST /api/notes/actions/{}/approve": "notes_approve_action",
        "POST /api/notes/actions/{}/reject": "notes_reject_action",
    }
    for key, tool in rows.items():
        assert cp.COVERED[key] == tool and key not in cp.DEBT, key
    assert {fn.__name__ for fn in lt.NOTES_MEETING_LIFECYCLE_TOOLS} == set(rows.values())
    # `_dispatch` sends by kind, and it can email an attendee.
    for key in ("POST /api/notes/actions/{}/dispatch",
                "POST /api/notes/meetings/{}/actions/approve-all"):
        assert cp.DEBT[key] == "P-4", key
    # Task 4727 paid the question about one meeting (22 to 21).
    assert cp.DEBT_CEILING["notes"] == 21


def test_no_tool_names_a_route_that_sends() -> None:
    """Mutation: send the dispatch or the approve-all route -> red."""
    src = inspect.getsource(lt)
    assert "/dispatch" not in src and "approve-all" not in src
