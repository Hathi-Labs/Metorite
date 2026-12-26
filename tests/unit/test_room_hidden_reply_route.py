"""Task 6875: the stream door asks for a hidden reply before a run starts.

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The database half
is ``test_room_hidden_reply_r8.py``. Hermetic: no SQL. The route is the REAL
``run_agent_stream_endpoint``, with the edges of ``test_steer_follow_up.py`` faked.

Mutations this suite catches (R7): the call out of the stream door, the call
after the mint, and a steer that the check
refuses, the claim of the send kept, a live run that a refused edit stops, and a
card that a refused late answer closes.
"""
from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

from tests.unit.test_chat_deploy_recovery import (  # noqa: F401
    _answer_client,
    fake_redis,
    liveness,
    no_persist,
)
from tests.unit.test_steer_follow_up import _body, _post, world  # noqa: F401


@pytest.fixture
def asked(monkeypatch) -> list[str]:
    from gateway.routes import chat

    seen: list[str] = []

    async def _refuse(session_id: str, _user: Any) -> None:
        seen.append(session_id)
        raise HTTPException(status_code=403, detail=chat.HIDDEN_REPLY_REFUSAL)

    monkeypatch.setattr(chat, "refuse_if_a_reply_is_hidden", _refuse)
    return seen


def test_a_refused_chat_starts_no_run_and_saves_nothing(world, asked) -> None:  # noqa: F811
    code, _ = _post(_body("t-room", "Hello"))
    assert code == 403
    assert asked == ["t-room"]
    assert world.calls == [], "no run, no saved turn and no dispatch"


def test_a_refused_send_gives_its_claim_back(world, asked, monkeypatch) -> None:  # noqa: F811
    """Or the same message is refused as a repeat after the chat is repaired."""
    from types import SimpleNamespace

    from gateway.routes import agent
    from orchestrator import send_once

    released: list[bool] = []

    class _Claim:
        async def release(self) -> None:
            released.append(True)

    async def _begin(*_a: Any) -> Any:
        return SimpleNamespace(kind=send_once.NEW, claim=_Claim())

    monkeypatch.setattr(agent, "_send_once_id", lambda **_k: "m-1")
    monkeypatch.setattr(send_once, "begin", _begin)
    code, _ = _post(_body("t-room", "Hello"))
    assert code == 403 and released == [True]


def test_a_steer_into_a_live_run_is_not_asked(world, asked) -> None:  # noqa: F811
    world.active = True
    code, body = _post(_body("t-live", "Also add a due date"))
    assert code == 202 and body["steered"] is True
    assert asked == []


def test_a_refused_edit_leaves_the_live_run_alone(world, asked, monkeypatch) -> None:  # noqa: F811
    from gateway import chat_supersede

    stopped: list[str] = []

    async def _settle(thread_id: str, *_a: Any, **_k: Any) -> None:
        stopped.append(thread_id)

    monkeypatch.setattr(chat_supersede, "check_supersede", lambda *_a, **_k: None)
    monkeypatch.setattr(chat_supersede, "settle_active_run", _settle)
    body = _body("t-room", "Hello again")
    body["payload"].update(user_message_id="u-2", supersedes="u-1")
    code, _ = _post(body)
    assert code == 403 and asked == ["t-room"]
    assert stopped == []


@pytest.mark.parametrize(("answer", "status", "took"), [
    ("APPROVE", 403, []), ("REJECT", 409, ["REJECT"]),
])
def test_a_late_answer_keeps_its_card_and_a_late_no_closes_it(
    liveness, no_persist, asked, monkeypatch, answer, status, took,  # noqa: F811
) -> None:
    from gateway.routes import agent

    seen: list[str] = []

    async def _late(req: Any, _user: Any) -> tuple[None, bool]:
        seen.append(req.answer)
        return None, True

    monkeypatch.setattr(agent, "_late_answer_from_row", _late)
    res = _answer_client(monkeypatch).post("/agent/respond-input", json={
        "request_id": "req-1", "answer": answer, "thread_id": "t-room",
    })
    assert res.status_code == status
    assert seen == took


def test_a_steer_that_no_run_heard_is_asked_too(world, asked, monkeypatch) -> None:  # noqa: F811
    """The run died, so ``_apply_turn_decision`` turns the steer into a new run.

    The steers that it took go back, and the claim of the send goes."""
    from types import SimpleNamespace

    from gateway.routes import agent
    from orchestrator import send_once, steer

    world.active = True
    done: list[Any] = []

    async def _starts(*_a: Any, **_k: Any) -> None:
        agent._TAKEN_STEERS.get().append({"id": "s-1", "text": "earlier"})

    async def _give_back(thread_id: str, steers: list[Any], **_k: Any) -> None:
        done.append((thread_id, [s["id"] for s in steers]))

    class _Claim:
        async def release(self) -> None:
            done.append("released")

    async def _begin(*_a: Any) -> Any:
        return SimpleNamespace(kind=send_once.NEW, claim=_Claim())

    monkeypatch.setattr(agent, "_apply_turn_decision", _starts)
    monkeypatch.setattr(agent, "_send_once_id", lambda **_k: "m-1")
    monkeypatch.setattr(send_once, "begin", _begin)
    monkeypatch.setattr(steer, "give_back", _give_back)
    code, _ = _post(_body("t-dead", "Also add a due date"))
    assert code == 403 and asked == ["t-dead"]
    assert done == [("t-dead", ["s-1"]), "released"]
    assert world.calls == []
