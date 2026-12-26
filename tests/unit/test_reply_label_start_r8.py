"""Task 6875: the label of a reply names the people who were there at the START (R8).

Spec: ``project-docs/specs/groups_sessions_authority.md`` §4. The fold read the
label at the end of the run. So a person who joined during the run was in it,
read the reply, and no later check could see that.

Mutations this suite catches (R7): ``authority`` out of the mint, the read of
the label out of the route, and the read with the flag off.

Run::

    eval "$(METORITE_SCRATCH_SLOT=<n> bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_reply_label_start_r8.py -v -rs
"""
from __future__ import annotations

import asyncio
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
from tests.unit.test_steer_follow_up import _ORG, _body, _post, world  # noqa: F401


@_DB_GATE
@pytest.mark.parametrize("minted", [True, False])
async def test_a_person_who_joins_during_the_run_is_not_in_the_label(chats, minted) -> None:  # noqa: F811
    from gateway.routes import agent
    from gateway.routes.chat import MessageRecord, _upsert_messages

    w = chats
    listed, team, member = _email("listed"), _email("team"), _email("member")
    _rules(w, {"mcp-x": {"subjects": [listed, f"group:{GROUP}"]}})
    room = _room(w, listed, [team])
    reply = f"m-{uuid.uuid4().hex[:8]}"
    start = await _label(w, room, listed)
    await asyncio.to_thread(
        agent._mint_run_row, room, reply, member=listed, agent_name="orchestrator",
        organization_id=w.a, authority=start if minted else None)

    _join(w, room, member)
    end = await _label(w, room, listed)
    assert member in end["members"] and member not in start["members"]
    await asyncio.to_thread(
        _upsert_messages, room,
        [MessageRecord(id=reply, role="assistant", content=_SECRET, timestamp=1000)],
        actor_email=listed, agent_name="orchestrator", authority=end,
        author_from_run=True, organization_id=w.a)

    assert (await _read(w, room, listed))["content"] == _SECRET
    row = await _read(w, room, member)
    # With no label at the start, the label of the end shows it, as before.
    assert (row.get("redacted") is True) is minted


@pytest.mark.parametrize("on", [True, False])
def test_the_route_reads_the_label_before_the_run(world, monkeypatch, on) -> None:  # noqa: F811
    from gateway import chat_fold
    from gateway.routes import agent, chat

    label = {"v": 2, "members": ["a", "b"], "caps": ["mcp:x"], "denied": []}
    asked: list[tuple[Any, ...]] = []
    minted: list[Any] = []

    async def _authority(thread_id: str, member: str, *, organization_id: str) -> Any:
        asked.append((thread_id, organization_id))
        return label

    async def _mint(*_a: Any, **kw: Any) -> None:
        minted.append(kw["authority"])

    async def _open(*_a: Any) -> None:
        return None

    monkeypatch.setattr(chat_fold, "_run_authority", _authority)
    monkeypatch.setattr(chat, "reply_label_on", lambda _org: on)
    monkeypatch.setattr(chat, "refuse_if_a_reply_is_hidden", _open)
    monkeypatch.setattr(agent, "_mint_run_row_bounded", _mint)
    code, _ = _post(_body("t-room", "Hello"))
    assert code == 200
    assert asked == ([("t-room", _ORG)] if on else [])
    assert minted == [label if on else None]
