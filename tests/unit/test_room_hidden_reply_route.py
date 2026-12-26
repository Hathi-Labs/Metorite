"""Task 6875: the stream door asks for a hidden reply before a run starts.

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The database half
is ``test_room_hidden_reply_r8.py``. Hermetic: no SQL. The route is the REAL
``run_agent_stream_endpoint``, with the edges of ``test_steer_follow_up.py`` faked.

Mutations this suite catches (R7): the call out of the stream door, the call
after the mint, and a steer that the check
refuses, and the claim of the send kept.
"""
from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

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
