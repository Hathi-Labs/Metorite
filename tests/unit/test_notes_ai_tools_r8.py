"""Task 4727 (P-4g): R8 of the AI question, through the real route.

Spec: ``project-docs/specs/chat_parity.md`` section 6.4. Module:
``acb_skills.notes_ai_tools``.

The tool calls the real Notes router over ASGI, on the phase-4 promoted
catalog, as the app role under FORCE row level security. Org A holds Mel and
Priya. Org B holds Zed. Each member owns one meeting with three transcript
segments. A fake stands in for the one model call of the route
(``qa._llm_json``) and counts each call. Owner decision of 2026-12-01 (answer
``1c674848``): one approval card before each question. What is locked (R7):

1. Mel sees ONE card first. It shows the title and the start of her meeting as
   the database holds them, and the exact question. After the approve, the
   question of the card reaches the model with Mel's own transcript, once. The
   frame holds the answer and the segment numbers that the database holds. A
   number that the model made up is not in the frame. No row changes.
2. Priya (same org) and Zed (other org) get "not found" on Mel's meeting. They
   see no card, the model never runs, so no AI credit goes, and no row changes.
3. A declined card runs no model.
4. A model run that gives no answer (502) shows the one fixed sentence.

Run (a ladder database, one R8 suite at a time)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_notes_ai_tools_r8.py -v -rs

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
from acb_skills import ask_tools, egress
from acb_skills import notes_ai_tools as ai
from acb_skills import notes_read_tools as nt
from acb_skills import notes_write_tools as nw
from acb_skills.write_artifact import artifact_context_scope, bind_artifact_context
from fastapi import FastAPI, Request
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)

pytestmark = _DB_GATE

_REAL_CLIENT = httpx.AsyncClient


class _World:
    def __init__(self, promoted: Any) -> None:  # noqa: F811
        self.p = promoted
        self.tag = uuid.uuid4().hex[:8]
        self.mel = f"mel.{self.tag}@t4727-a.example.test"
        self.priya = f"priya.{self.tag}@t4727-a.example.test"
        self.zed = f"zed.{self.tag}@t4727-b.example.test"
        self.orgs = {self.mel: promoted.org_a, self.priya: promoted.org_a,
                     self.zed: promoted.org_b}
        self.member = self.mel
        self.meetings: dict[str, str] = {}
        self.model_calls: list[str] = []
        self.model_answer: dict[str, Any] | None = None
        self.cards: list[Any] = []
        self.card_answer: Any = True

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
                with artifact_context_scope():
                    bind_artifact_context(
                        run_id="r-t4727", session_id="chat-t4727",
                        agent_name="orchestrator", member=who, batch_thread=False,
                        no_egress=False)
                    return await tool(*args, **kw)
        return asyncio.run(go())

    def q(self, sql: str, **params: Any) -> list[dict[str, Any]]:
        with self.p.admin_engine.connect() as c:
            return [dict(r) for r in c.execute(text(sql), params).mappings()]

    def state(self) -> list[Any]:
        """Each meeting, segment, note and item of the three members."""
        mids = list(self.meetings.values())
        return [
            self.q("SELECT id::text, title, status, summary_md FROM meeting "
                   "WHERE id = ANY(CAST(:m AS uuid[])) ORDER BY id", m=mids),
            self.q("SELECT meeting_id::text, idx, text FROM transcript_segment "
                   "WHERE meeting_id = ANY(CAST(:m AS uuid[])) ORDER BY meeting_id, idx",
                   m=mids),
            self.q("SELECT count(*) AS n FROM meeting_note "
                   "WHERE meeting_id = ANY(CAST(:m AS uuid[]))", m=mids),
            self.q("SELECT count(*) AS n FROM action_item "
                   "WHERE meeting_id = ANY(CAST(:m AS uuid[]))", m=mids),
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
            mid = str(uuid.uuid4())
            w.meetings[email] = mid
            name = email.split(".", 1)[0]
            c.execute(text(
                "INSERT INTO meeting (id, organization_id, platform, start_at, title, status, "
                "owner_email) VALUES (CAST(:m AS uuid), CAST(:o AS uuid), 'meet', now(), :t, "
                "'ready', :own)"),
                {"m": mid, "o": org, "t": f"{name} title {w.tag}", "own": email})
            for idx in range(3):
                c.execute(text(
                    "INSERT INTO transcript_segment (meeting_id, organization_id, idx, "
                    "start_s, end_s, text, speaker_label) VALUES (CAST(:m AS uuid), "
                    "CAST(:o AS uuid), :i, :i, :i + 1, :x, 'S1')"),
                    {"m": mid, "o": org, "i": idx, "x": f"{name} {w.tag} said line {idx}"})


@pytest.fixture
def world(promoted, monkeypatch):  # noqa: F811
    from gateway.routes.notes import qa

    w = _World(promoted)
    _seed(w)
    transport = httpx.ASGITransport(app=_app(w))
    monkeypatch.setattr(nw.httpx, "AsyncClient",
                        lambda **kw: _REAL_CLIENT(transport=transport, **kw))
    monkeypatch.setattr(nt, "_current_user_email", lambda: w.member)

    async def model(system: str, user: str, model: str, **_k: Any) -> dict[str, Any] | None:
        w.model_calls.append(user)
        return w.model_answer

    monkeypatch.setattr(qa, "_llm_json", model)

    async def no_mark() -> None:
        return None

    monkeypatch.setattr(egress, "mark_untrusted_answer", no_mark)

    async def card(title: str, detail: str, context: str, **k: Any) -> Any:
        w.cards.append({"title": title, "detail": detail, "context": context,
                        "model_calls_before": len(w.model_calls), **k})
        return w.card_answer

    monkeypatch.setattr(ask_tools, "request_confirmation", card)
    monkeypatch.setattr(ask_tools, "confirmation_channel_open", lambda: True)
    yield w
    with promoted.admin_engine.begin() as c:
        c.execute(text("DELETE FROM meeting WHERE id = ANY(CAST(:ids AS uuid[]))"),
                  {"ids": list(w.meetings.values())})


def _frame(out: dict[str, Any]) -> dict[str, Any]:
    lines = out["answer"].split("\n")
    assert lines[0].startswith("<<<MEETING ANSWER "), out
    return json.loads("\n".join(lines[1:-1]))


def test_one_card_then_the_carded_question_reaches_my_transcript(world) -> None:
    """Mutation: send the question of another meeting, send another text than
    the card shows, take the title from the model, show a made-up segment
    number, or skip the card -> red."""
    w = world
    mine = w.meetings[w.mel]
    w.model_answer = {"answer": "Mel said line 1.", "refs": [1, 99]}
    before = w.state()
    out = w.act(w.mel, ai.notes_ask_meeting, mine, "What did Mel say?")
    assert out["ok"] is True and out["meeting_id"] == mine, out
    assert len(w.model_calls) == 1
    prompt = w.model_calls[0]
    assert "What did Mel say?" in prompt and f"mel {w.tag} said line 1" in prompt
    assert f"priya {w.tag}" not in prompt and f"zed {w.tag}" not in prompt
    body = _frame(out)
    held = [r["idx"] for r in w.q(
        "SELECT idx FROM transcript_segment WHERE meeting_id = CAST(:m AS uuid) ORDER BY idx",
        m=mine)]
    assert body == {"answer": "Mel said line 1.", "cited_segments": [1], "truncated": False}
    assert set(body["cited_segments"]) <= set(held)
    assert len(w.cards) == 1
    shown = w.cards[0]
    assert shown["model_calls_before"] == 0, "the card shows before the model runs"
    row = w.q("SELECT title, to_char(start_at AT TIME ZONE 'UTC', 'YYYY-MM-DD') AS d "
              "FROM meeting WHERE id = CAST(:m AS uuid)", m=mine)[0]
    assert f"Meeting: «{row['title']}»" in shown["context"]
    assert "Started: «" + row["d"] in shown["context"]
    # The card equals what was sent: the one question row is the prompt's question.
    carded = [line for line in shown["context"].split("\n") if "Question line" in line]
    assert carded == ["Question line 1: «What did Mel say?»"]
    assert carded[0].split("«", 1)[1].rstrip("»") in prompt
    assert ai.CREDITS_ROW in shown["context"]
    assert w.state() == before


def test_a_declined_card_runs_no_model(world) -> None:
    """Mutation: send the question on a decline -> the model runs -> red."""
    w = world
    w.model_answer = {"answer": "x", "refs": [0]}
    w.card_answer = False
    out = w.act(w.mel, ai.notes_ask_meeting, w.meetings[w.mel], "What did Mel say?")
    assert out["ok"] is False and "no AI credits were used" in out["error"], out
    assert len(w.cards) == 1 and w.model_calls == []


def test_no_colleague_and_no_other_org_asks_my_meeting(world) -> None:
    """Mutation: drop the owner check of the route, or check it after the
    model call -> the model runs and credits go -> red."""
    w = world
    mine = w.meetings[w.mel]
    w.model_answer = {"answer": "leaked", "refs": [0]}
    before = w.state()
    for other in (w.priya, w.zed):
        out = w.act(other, ai.notes_ask_meeting, mine, "What did Mel say?")
        assert out == {"ok": False, "error": ai._NOT_FOUND, "status": 404}, (other, out)
    assert w.model_calls == []
    assert w.cards == []
    assert w.state() == before


def test_a_model_with_no_answer_shows_the_fixed_sentence(world) -> None:
    w = world
    w.model_answer = None
    out = w.act(w.mel, ai.notes_ask_meeting, w.meetings[w.mel], "What did Mel say?")
    assert out == {"ok": False, "error": ai.NO_ANSWER, "status": 502}
    assert len(w.model_calls) == 1
