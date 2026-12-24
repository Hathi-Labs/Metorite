"""STU-I8b-2 (task 3298) — the chat twin of Ask an admin and Withdraw, with no database.

Spec: ``project-docs/specs/ai_studio_rows/I8b-2.md``. Code:
``studio_connection_ask`` in ``packages/acb_skills/acb_skills/studio_tools.py``.
The route is ``gateway/routes/studio/connections.py`` (I8b-1a). Its own fences
are ``test_studio_connection_ask.py`` and ``test_studio_connection_ask_r8.py``.

Here a fake gateway (``httpx.MockTransport``) answers the two ask routes with
the shapes and the codes of the route. Each copy of a route value in the tool
is read against the real value.

1. Each path is a literal in the source, and the tool reaches each verb.
2. The tool takes a package id, a name and withdraw only (R5).
3. A bad id or a bad name sends nothing.
4. The card rule: no card in a clear chat, one card where ``_must_ask`` says.
5. The answers of the route: the ask, the second ask, the withdraw, and each
   refusal, with the route's own sentence and code.

**R7, the mutation (2026-12-02).** Point the POST of the tool at
``/connections/asks``: section 1 and ``test_chat_parity.py`` go red.
"""

from __future__ import annotations

import inspect
import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

import httpx
from acb_skills import ask_tools, egress
from acb_skills import studio_tools as st
from gateway.routes.studio import connections

from tests.unit import _chat_parity_reader as r
from tests.unit.test_studio_skill_tools import Card, Mark

ANN = "ann@i8b2.test"
PID = str(uuid.uuid4())
ROUTE = f"/studio/packages/{PID}/connections/ask"


class _Gateway:
    """The two ask routes. ``answer`` is the status and the body of the next reply."""

    def __init__(self) -> None:
        self.answer: tuple[int, Any] = (200, {"asked": True, "new": True})
        self.seen: list[tuple[str, str, Any]] = []
        self.down = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        body = json.loads(request.content) if request.content else None
        query = request.url.query.decode()
        self.seen.append((request.method, request.url.path + (f"?{query}" if query else ""), body))
        return httpx.Response(self.answer[0], json=self.answer[1])


class _World:
    def __init__(self, gw: _Gateway, card: Card, mark: Mark) -> None:
        self.gw, self.card, self.mark = gw, card, mark


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> _World:
    gw = _Gateway()
    real = httpx.AsyncClient
    monkeypatch.setattr(st.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(gw), **kw))
    monkeypatch.setattr(st, "_current_user_email", lambda: ANN)
    mark, card = Mark(), Card()
    monkeypatch.setattr(egress, "write_must_show_card", mark)
    monkeypatch.setattr(egress, "chat_is_held", mark.chat_is_held)
    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: card.open)
    return _World(gw, card, mark)


def _refused(code: str, message: str, status: int = 409) -> tuple[int, Any]:
    return status, {"detail": {"code": code, "message": message}}


def _msg(out: dict[str, Any]) -> str:
    return out["errors"][0]["message"]


# ── 1. The paths and the copies ───────────────────────────────────────────


def test_each_path_is_a_literal_and_the_tool_reaches_each_verb() -> None:
    source = inspect.getsource(st.studio_connection_ask)
    assert 'f"/studio/packages/{pid}/connections/ask"' in source
    assert 'f"/studio/packages/{pid}/connections/ask?name=' in source
    for verb in ("POST", "DELETE"):
        assert r.reaches("studio_connection_ask", verb, "/studio/packages/{}/connections/ask")


def test_each_copy_of_a_route_value_matches_the_route() -> None:
    assert st.MAX_ASK_NAME_CHARS == connections.MAX_NAME


# ── 2. No identity argument ───────────────────────────────────────────────


def test_the_tool_takes_no_identity_argument() -> None:
    """R5. The org and the member come from the run, never an argument."""
    assert list(inspect.signature(st.studio_connection_ask).parameters) == [
        "package_id", "name", "withdraw"]
    assert st.studio_connection_ask in st.STUDIO_APPROVAL_TOOLS


# ── 3. Nothing is sent for a bad argument ─────────────────────────────────


@pytest.mark.parametrize("pid", ["", "not-a-uuid", "1; drop", None])
async def test_a_bad_id_sends_nothing(world: _World, pid: Any) -> None:
    out = await st.studio_connection_ask(pid, "gmail")
    assert out["ok"] is False and world.gw.seen == [] and world.card.shown == []


@pytest.mark.parametrize("name", ["", "x" * 61, " gmail", "gm​ail", "a\x00b", 7, None])
async def test_a_bad_name_sends_nothing(world: _World, name: Any) -> None:
    out = await st.studio_connection_ask(PID, name)
    assert out["ok"] is False and out["code"] == "bad_ask" and out["status"] == 422
    assert world.gw.seen == [] and world.card.shown == []


async def test_a_withdraw_that_is_not_a_bool_sends_nothing(world: _World) -> None:
    out = await st.studio_connection_ask(PID, "gmail", withdraw="yes")  # type: ignore[arg-type]
    assert out["ok"] is False and world.gw.seen == []


# ── 4. The card rule ──────────────────────────────────────────────────────


async def test_a_clear_chat_asks_with_no_card(world: _World) -> None:
    out = await st.studio_connection_ask(PID, "gmail")
    assert world.card.shown == []
    assert world.gw.seen == [("POST", ROUTE, {"name": "gmail"})]
    assert out["ok"] is True and out["asked"] is True and out["new"] is True
    assert st.ASK_PRIVACY in out["note"]


async def test_a_held_chat_shows_one_card_and_sends_after_approved(world: _World) -> None:
    world.mark.held = True
    out = await st.studio_connection_ask(PID, "gmail")
    [shown] = world.card.shown
    assert shown["title"] == "Ask an admin to connect «gmail»?"
    assert shown["detail"] == st.ASK_PRIVACY
    assert shown["responder"] == ANN
    assert out["ok"] is True and out["decision"] == "approved" and len(world.gw.seen) == 1


async def test_a_held_chat_that_rejects_sends_nothing(world: _World) -> None:
    world.mark.held = True
    world.card.answer = False
    out = await st.studio_connection_ask(PID, "gmail", withdraw=True)
    assert out["ok"] is False and out["decision"] == "stopped" and world.gw.seen == []
    assert world.card.shown[0]["title"] == "Withdraw your ask to connect «gmail»?"


async def test_a_fault_of_the_mark_shows_a_card(world: _World) -> None:
    world.mark.fault = True
    await st.studio_connection_ask(PID, "gmail")
    assert len(world.card.shown) == 1


# ── 5. The answers of the route ───────────────────────────────────────────


async def test_a_second_ask_says_that_the_ask_is_live(world: _World) -> None:
    world.gw.answer = (200, {"asked": True, "new": False})
    out = await st.studio_connection_ask(PID, "gmail")
    assert out["ok"] is True and out["new"] is False and out["note"] == st._ASK_LIVE


async def test_the_withdraw_sends_the_delete_with_the_name_in_the_query(world: _World) -> None:
    world.gw.answer = (200, {"asked": False, "withdrawn": True})
    out = await st.studio_connection_ask(PID, "mcp:my tools", withdraw=True)
    assert world.gw.seen == [("DELETE", f"{ROUTE}?name=mcp%3Amy%20tools", None)]
    assert out["ok"] is True and out["withdrawn"] is True and out["note"] == st._ASK_WITHDRAWN


async def test_a_withdraw_of_no_ask_says_so(world: _World) -> None:
    world.gw.answer = (200, {"asked": False, "withdrawn": False})
    out = await st.studio_connection_ask(PID, "gmail", withdraw=True)
    assert out["ok"] is True and out["withdrawn"] is False and out["note"] == st._ASK_NONE


@pytest.mark.parametrize(("status", "code", "text"), [
    (409, connections.ALREADY_MET, connections.ALREADY_MET_TEXT),
    (409, connections.CAN_CONNECT, connections.CAN_CONNECT_TEXT),
    (409, connections.ADMIN_CANNOT_CONNECT, connections.ADMIN_CANNOT_CONNECT_TEXT),
    (409, connections.NOT_CHECKABLE, connections.NOT_CHECKABLE_TEXT),
    (422, connections.NOT_IN_DRAFT, connections.NOT_IN_DRAFT_TEXT),
    (429, connections.TOO_MANY_ASKS, connections.TOO_MANY_ASKS_TEXT),
])
async def test_a_refusal_gives_the_sentence_and_the_code_of_the_route(
    world: _World, status: int, code: str, text: str,
) -> None:
    """The route decides who may ask. The tool gives its words plainly.
    Mutation: give a fixed sentence in ``_ask_fail`` -> red."""
    world.gw.answer = _refused(code, text, status)
    out = await st.studio_connection_ask(PID, "gmail")
    assert out["ok"] is False and _msg(out) == text
    assert out["code"] == code and out["status"] == status


async def test_a_404_names_each_cause(world: _World) -> None:
    world.gw.answer = (404, {"detail": "Not found"})
    out = await st.studio_connection_ask(PID, "gmail")
    assert out["ok"] is False and out["status"] == 404 and _msg(out) == st._ASK_NOT_FOUND


async def test_a_network_fault_says_the_ask_may_have_worked(world: _World) -> None:
    world.gw.down = True
    out = await st.studio_connection_ask(PID, "gmail")
    assert out["ok"] is False and _msg(out) == st._ASK_MAYBE
