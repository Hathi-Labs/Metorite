"""TC-3a: a reply drafted in a chat that read a team chat leaves no memory (task 6044).

Spec: ``project-docs/specs/team_chats.md`` §6.1. ``compose_reply`` with an
instruction, and ``draft_reply``, let the server write the text. The drafter
then writes "I replied: ..." to the memory of the mailbox, before the member
answers the card, also when the member rejects it. The text can hold a message
of a group that the chat read, and no memory keeps one (D251).

So the tool asks ``egress.chat_read_team_chat`` and sends ``remember: false``.
The route gives it to the one drafter, which then writes no memory. In each
other chat the request and the memory are those of before.

Mutations, each red here (R7): drop ``_no_memory`` from a tool; send the key in
each chat; drop ``remember`` from one of the hops; write the memory anyway.
"""

from __future__ import annotations

import asyncio
import contextlib
import types
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_skills import egress
from gateway.routes.email.automation import drafting
from gateway.routes.email.automation import reply_card as rc

from tests.unit.test_email_chat_reply import (  # noqa: F401 (fixtures)
    BOX,
    MAIL,
    MEMBER,
    USER,
    _card_answer,
    _mail,
    agents,
    card_drafts,
    gw,
)

ACCOUNT = "0b6c1f2e-3d4a-4b5c-8d6e-7f8091a2b3c4"


@pytest.fixture(params=["clear", "read", "unknown"])
def state(request, monkeypatch) -> str:
    """What the column says of the chat. A fault counts as a team chat."""
    async def _read(_ctx: Any = None) -> Any:
        return egress.TeamChatState(request.param)

    monkeypatch.setattr(egress, "team_chat_state", _read)
    monkeypatch.setattr(agents, "_egress_held", lambda: False)
    return request.param


@pytest.mark.parametrize("asked", [{}, {"instruction": "say yes"}, {"draft": "[Your Name]"}])
async def test_the_card_tool_asks_for_no_memory(gw, state, monkeypatch, asked) -> None:  # noqa: F811
    """*asked* with a draft of placeholder lines only: the server writes one."""
    _card_answer(monkeypatch, lambda _kw: False)  # the member rejects the card
    await agents.compose_reply(MAIL, BOX, **asked)
    body = gw.posts[0][1]
    assert body == {"message_id": MAIL, **asked,
                    **({} if state == "clear" else {"remember": False})}


async def test_the_draft_tool_asks_for_no_memory(state, monkeypatch) -> None:
    sent: list[dict[str, Any]] = []

    async def _post(path: str, body: dict[str, Any]) -> dict[str, Any]:
        sent.append(body)
        return {"draft": "Hi.", "created": False}

    async def _get(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"account_id": BOX}

    async def _name(_box: str) -> str:
        return "Work"

    monkeypatch.setattr(agents, "_post", _post)
    monkeypatch.setattr(agents, "_get", _get)
    monkeypatch.setattr(agents, "_mailbox_name", _name)
    await agents.draft_reply(MAIL, BOX, save=False)
    assert sent == [{"account_id": BOX, "message_id": MAIL, "create_draft": False,
                     "auto_reply_all": True,
                     **({} if state == "clear" else {"remember": False})}]


# ── The hops of the gateway ─────────────────────────────────────────────────


@pytest.mark.parametrize("remember", [True, False])
async def test_the_card_route_passes_it_on(monkeypatch, card_drafts, remember) -> None:  # noqa: F811
    asked: list[Any] = []

    async def _load(_mid: str, _owner: str) -> Any:
        return _mail()

    async def _drafter(req: Any, _user: Any) -> dict[str, Any]:
        asked.append(req.remember)
        return {"draft": "Hi Kim.", "created": False}

    monkeypatch.setattr(rc, "_load_mail", _load)
    monkeypatch.setattr(rc, "draft_reply_smart", _drafter)
    await rc.reply_card(rc.ReplyCardRequest(
        message_id=MAIL, **({} if remember else {"remember": False})), USER)
    assert asked == [remember]


@pytest.mark.parametrize("remember", [True, False])
async def test_the_draft_route_passes_it_on(monkeypatch, remember) -> None:
    asked: list[dict[str, Any]] = []

    @contextlib.asynccontextmanager
    async def _session():
        yield types.SimpleNamespace()

    async def _none(*_a: Any, **_k: Any) -> None:
        return None

    async def _context(*_a: Any, **_k: Any) -> dict[str, Any]:
        return {"subject": "s", "body": "b", "from": "rep@3ds.com", "thread_id": "t"}

    async def _files(*_a: Any, **_k: Any) -> Any:
        return types.SimpleNamespace(read_names=list, notices=list)

    async def _about(*_a: Any, **_k: Any) -> tuple[str, Any]:
        return "", drafting._NO_FORMS

    async def _only_draft(*_a: Any, **kw: Any) -> str:
        asked.append(kw)
        return "NO_DRAFT"

    for name, value in {"_tenant_session": _session, "_assert_account_owner": _none,
                        "_build_reply_context": _context, "load_draft_files": _files,
                        "_load_assistant_about": _about,
                        "_orchestrate_draft": _only_draft}.items():
        monkeypatch.setattr(drafting, name, value)
    out = await drafting.draft_reply_smart(drafting.DraftReplyRequest(
        account_id=ACCOUNT, message_id=MAIL,
        **({} if remember else {"remember": False})), USER)
    assert out["skipped"] == "low_confidence"
    assert [kw.get("remember", True) for kw in asked] == [remember]


@pytest.mark.parametrize("remember", [True, False])
async def test_the_drafter_writes_the_memory_or_not(monkeypatch, remember) -> None:
    wrote: list[Any] = []

    async def _add(_scope: str, messages: Any, **_kw: Any) -> None:
        wrote.append(messages)

    async def _nothing(_q: str) -> str:
        return "(no relevant memories found)"

    async def _draft(*_a: Any, **_kw: Any) -> str:
        return "Hi, the group said: later."

    async def _plan(*_a: Any, **_kw: Any) -> list[Any]:
        return []

    monkeypatch.setattr("acb_skills.memory_tools._set_memory_user_id", lambda _u: None)
    monkeypatch.setattr("acb_skills.memory_tools.remember", _nothing)
    monkeypatch.setattr("acb_memory.add_memories_background", _add)
    monkeypatch.setattr(drafting, "_llm_draft_reply", _draft)
    monkeypatch.setattr(drafting, "_draft_consult_plan", _plan)
    out = await drafting._orchestrate_draft(
        {"from": "rep@3ds.com", "subject": "s", "body": "b"}, about="", signature="",
        user_email=MEMBER, account_id=ACCOUNT,
        **({} if remember else {"remember": False}))
    while drafting._BG_TASKS:
        await asyncio.gather(*list(drafting._BG_TASKS), return_exceptions=True)
    assert out.startswith("Hi, the group")
    assert len(wrote) == (1 if remember else 0)
