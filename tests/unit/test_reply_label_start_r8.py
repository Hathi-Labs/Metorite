"""Task 6875: the label of a reply names the people who were there at the START (R8).

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The fold read the
label at the end of the run. So a person who joined during the run was in it,
read the reply, and no later check could see that.

The check of slice 3 reads the people once, and returns the label. The mint, the
fold and the restart sweep write that one value.

Mutations this suite catches (R7): ``authority`` out of the mint, the label out
of the fold or of the record of the run, and the sweep that drops it.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_reply_label_start_r8.py -v -rs
"""
from __future__ import annotations

import contextlib
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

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
    _user,
    ns,
    people,
)
from tests.unit.test_reply_label_r8 import (  # noqa: F401 (fixture)
    _SECRET,
    _join,
    _label,
    _read,
    chats,
)
from tests.unit.test_room_hidden_reply_r8 import _As
from tests.unit.test_steer_follow_up import _ORG, _body, _post, world  # noqa: F401


def _events() -> list[dict[str, Any]]:
    return [
        {"type": "RUN_STARTED", "runId": "r-1"},
        {"type": "TEXT_MESSAGE_START", "messageId": "x", "role": "assistant"},
        {"type": "TEXT_MESSAGE_CONTENT", "messageId": "x", "delta": _SECRET},
        {"type": "TEXT_MESSAGE_END", "messageId": "x"},
        {"type": "RUN_FINISHED", "runId": "r-1"},
    ]


@_DB_GATE
@pytest.mark.parametrize(("minted", "folded"), [
    (True, False),  # the row keeps its first label
    (False, True),  # the mint failed or came late, or it is a fallback row
    (False, False),  # no label at the start: the end decides, as before
])
async def test_a_person_who_joins_during_the_run_is_not_in_the_label(
    chats, monkeypatch, minted, folded,  # noqa: F811
) -> None:
    from gateway import chat_fold, run_trace
    from gateway.routes import agent, chat
    from orchestrator import stream_relay

    async def _replay(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return _events()

    async def _no_trace(**_k: Any) -> None:
        return None

    monkeypatch.setattr(stream_relay, "replay_events", _replay)
    monkeypatch.setattr(run_trace, "record_run_trace", _no_trace)
    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    reply = f"m-{uuid.uuid4().hex[:8]}"
    async with _As(w):
        start = await chat.refuse_if_a_reply_is_hidden(room, _user(listed, None, w.a))
    assert start == await _label(w, room, listed) and team in start["members"]
    await agent._mint_run_row_bounded(
        room, reply, member=listed, agent_name="orchestrator",
        organization_id=w.a, authority=start if minted else None)

    _join(w, room, member)
    assert member in (await _label(w, room, listed))["members"]
    async with _As(w):
        assert await chat_fold.persist_final_assistant_message(
            room, reply, user_id=listed, run_id="r-1", organization_id=w.a,
            holds_mail=False, chat_had_row=True, start_label=start if folded else None)

    assert (await _read(w, room, listed))["content"] == _SECRET
    row = await _read(w, room, member)
    assert (row.get("redacted") is True) is (minted or folded)


@pytest.mark.parametrize("dead_run", [False, True])
def test_the_route_gives_the_one_label_to_the_mint_the_fold_and_the_record(
    world, monkeypatch, dead_run,  # noqa: F811
) -> None:
    """Also for a steer that no live run heard, which starts a run."""
    from gateway import chat_fold
    from gateway.routes import agent, chat
    from orchestrator import stream_relay

    label = {"v": 2, "members": ["a", "b"], "caps": ["mcp:x"], "denied": []}
    seen: dict[str, Any] = {}

    async def _check(*_a: Any) -> dict[str, Any]:
        return label

    async def _mint(*_a: Any, **kw: Any) -> None:
        seen["mint"] = kw["authority"]

    async def _persist(*_a: Any, **kw: Any) -> None:
        seen["fold"] = kw["start_label"]

    async def _run(thread_id: str, _gen: Any, **kw: Any):
        seen["record"] = kw["record"].get("startLabel")
        yield {"type": "RUN_STARTED", "threadId": thread_id}
        await kw["on_complete"]()

    async def _starts(*_a: Any, **_k: Any) -> None:
        return None

    if dead_run:
        world.active = True
        monkeypatch.setattr(agent, "_apply_turn_decision", _starts)
    monkeypatch.setattr(chat, "refuse_if_a_reply_is_hidden", _check)
    monkeypatch.setattr(agent, "_mint_run_row_bounded", _mint)
    monkeypatch.setattr(chat_fold, "persist_final_assistant_message", _persist)
    monkeypatch.setattr(stream_relay, "run_detached", _run)
    code, _ = _post(_body("t-room", "Hello"))
    assert code == 200
    # The hash of the run records is not one tenant's, so no email goes there.
    assert seen == {"mint": label, "fold": label, "record": {**label, "members": []}}


async def test_part_two_of_a_reply_compares_the_label_of_its_start(monkeypatch) -> None:
    """RESUME-2b: the row of part one takes part two only with the same label."""
    from gateway import chat_fold, run_trace
    from orchestrator import stream_relay

    compared: list[Any] = []

    async def _replay(*_a: Any, **_k: Any) -> list[dict[str, Any]]:
        return _events()

    async def _same(_tid: str, _mid: str, authority: Any, *_a: Any) -> bool:
        compared.append(authority)
        raise RuntimeError("the test ends here")

    async def _no_trace(**_k: Any) -> None:
        return None

    label = {"v": 2, "members": ["a", "b"], "caps": [], "denied": []}
    monkeypatch.setattr(stream_relay, "replay_events", _replay)
    monkeypatch.setattr(run_trace, "record_run_trace", _no_trace)
    monkeypatch.setattr(chat_fold, "same_reply_events", lambda ev, *_a, **_k: (ev, "m"))
    monkeypatch.setattr(chat_fold, "_same_label_as_row", _same)
    with contextlib.suppress(RuntimeError):
        await chat_fold.persist_final_assistant_message(
            "t", "m", user_id="a", run_id="r-1", organization_id=_ORG, holds_mail=False,
            same_reply_fallback_id="fb", start_label=label)
    assert compared == [label]


async def test_the_sweep_of_a_dead_run_writes_the_label_of_its_record(monkeypatch) -> None:
    from gateway import chat_fold, chat_recovery

    calls: list[dict[str, Any]] = []

    async def _persist(*_a: Any, **kw: Any) -> dict[str, str]:
        calls.append(kw)
        return {"content": "x"}

    monkeypatch.setattr(chat_fold, "persist_final_assistant_message", _persist)
    base = {"threadId": "t", "messageId": "m", "org": _ORG, "runId": "r"}
    label = {"v": 2, "members": ["a", "b"], "caps": [], "denied": []}
    assert await chat_recovery.persist_interrupted([{**base, "startLabel": label}, base]) == 2
    assert calls[0]["start_label"] == label and "start_label" not in calls[1]
