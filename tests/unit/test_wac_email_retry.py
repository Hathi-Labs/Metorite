"""Task 6849: an approved WhatsApp email act runs once, also when the run tries again.

The real ``run_agent`` and its real ``_self_anneal`` run here, with the harness of
``test_chat_packs_batch``. The model step is a stub: it makes the approved call of the
real email tool through the real injection seam, and then it fails with a rate limit.

Run: ``uv run pytest tests/unit/test_wac_email_retry.py -q``.
"""
from __future__ import annotations

import asyncio
import types
from typing import Any

import orchestrator._tool_injection as ti
import pytest
from acb_skills import integrations, loader
from acb_skills import whatsapp_acts as wacts
from acb_skills import whatsapp_ui as wui
from acb_skills.answer_claims import ACT_TOOLS, UNKNOWN, call_outcome
from orchestrator import executor as ex

from tests.unit import test_wac_email_confirm as mail
from tests.unit.test_chat_packs_batch import (  # noqa: F401
    MEMBER,
    ORG,
    THREAD,
    _tenant,
    store,
    wa_run,
)
from tests.unit.test_wac_email_confirm import gw  # noqa: F401

DRAFT = "0d0d0d0d-0000-4000-8000-00000000000d"
CALLS: dict[str, dict[str, Any]] = {
    "manage_inbox": {"action": "archive", "message_ids": [mail.MAIL]},
    "compose_reply": {"email_id": mail.MAIL, "account_id": mail.BOX, "instruction": "yes"},
    "send_draft": {"account_id": mail.BOX, "draft_id": DRAFT},
}


@pytest.fixture
def drafts(gw: Any, monkeypatch: pytest.MonkeyPatch) -> Any:  # noqa: F811
    """The draft leaves Drafts when it goes out, as on the real gateway: a read then
    finds it in Sent, and the held card answers 404."""
    plain, state = gw.post, types.SimpleNamespace(folder="drafts")

    async def post(path: str, body: dict[str, Any]) -> dict[str, Any]:
        if path == "/email/held-card" and state.folder != "drafts":
            gw.posts.append((path, body))
            raise mail.agents.GatewayError(404, "Draft not found", path)
        if path == "/email/drafts/send":
            gw.posts.append((path, body))
            gw.sent.append(dict(body))
            state.folder = "sent"
            return {"ok": True}
        out = await plain(path, body)
        if path == "/email/held-card/act":
            state.folder = "sent"
        return out

    async def get(_path: str, *_a: Any, **_k: Any) -> dict[str, Any]:
        return {"account_id": mail.BOX, "folder": state.folder, "subject": "Quote",
                "to_addresses": ["kim@contoso.test"]}

    async def sealed(*_a: Any, **_k: Any) -> tuple[str, str, None]:
        return "From Work", "Subject: Quote", None

    async def same(_draft: str, detail: str) -> str:
        return detail

    for name, new in (("_post", post), ("_get", get), ("_sealed_card", sealed),
                      ("_with_recent_reply", same)):
        monkeypatch.setattr(mail.agents, name, new)
    monkeypatch.setattr(mail.agents, "_card_expect", lambda *_a: ({}, None))
    monkeypatch.setattr(mail.agents, "_draft_list", lambda v: list(v or []))
    return gw


async def _through_the_seam(fn: Any, kwargs: dict[str, Any]) -> Any:
    return await ti._gate_injected_tool(fn)(**kwargs)


@pytest.mark.parametrize(("tool", "held"), [
    ("manage_inbox", False), ("compose_reply", False), ("send_draft", False),
    ("send_draft", True),
])
def test_the_real_retry_sends_once_and_asks_for_no_second_code(
    drafts: Any, wa_run: Any, monkeypatch: pytest.MonkeyPatch, tool: str, held: bool,  # noqa: F811
) -> None:
    """Mutation: the seam does not ask ``repeated_act`` -> ``send_draft`` says "Not
    sent" for a mail that went out, and ``compose_reply`` writes a new draft -> red."""
    fn = getattr(mail.agents, tool)
    monkeypatch.setattr(mail.agents, "_held_card_mode", lambda: held)
    _out, act = asyncio.run(mail._park(fn, CALLS[tool]))
    answers: list[str] = []
    posts: list[int] = []

    async def _step(_agents: list[Any], **_kw: Any) -> dict[str, Any]:
        answers.append(await _through_the_seam(fn, dict(act.arguments)))
        posts.append(len(drafts.posts))
        if len(answers) == 1:
            raise RuntimeError("429 rate limit")
        return {"answer": "ok"}

    monkeypatch.setattr(ex, "_run_with_maf_agent", _step)
    # The retry imports the loader and the integrations again, from their own modules.
    monkeypatch.setattr(loader, "load_agent", ex.load_agent)
    monkeypatch.setattr(integrations, "build_integrations", lambda *_a, **_k: ({}, {}))
    with wui.whatsapp_run("orchestrator", writes=True) as run, wacts.approving_email(
            act.card, tool=act.tool, arguments=act.arguments, org=mail.ORG,
            member=mail.MEMBER, thread=mail.THREAD) as yes, _tenant():
        out = asyncio.run(ex.run_agent(
            "orchestrator", {"message": "yes", "user_email": MEMBER}, run_id="r-6849",
            thread_id=THREAD, organization_id=ORG, session_user=MEMBER, solo_room=True))
    assert out == {"answer": "ok"} and len(answers) == 2, "the run tried again"
    assert yes.used and run.parked is None
    assert len(drafts.sent) == 1
    assert answers[0] != wacts.EMAIL_REPEAT_TEXT and answers[1] == wacts.EMAIL_REPEAT_TEXT
    assert posts[0] == posts[1], "the repeat asked the gateway for nothing"


@pytest.mark.parametrize("tool", sorted(wacts.EMAIL_ACTS))
@pytest.mark.parametrize(("used", "arguments", "agent", "runs"), [
    (True, {"a": 1, "text": "pinned"}, wacts.EMAIL_AGENT, False),  # the stored call
    (True, {"a": 1}, wacts.EMAIL_AGENT, False),  # the call before its pins
    (True, {"a": 2}, wacts.EMAIL_AGENT, True),  # a different act
    (False, {"a": 1, "text": "pinned"}, wacts.EMAIL_AGENT, True),  # the yes is not used
    (True, {"a": 1, "text": "pinned"}, "other-agent", True),
    (True, {"a": 1}, "other-agent", True),
])
async def test_the_seam_never_starts_the_approved_act_again(
    monkeypatch: pytest.MonkeyPatch, tool: str, used: bool, arguments: dict[str, Any],
    agent: str, runs: bool,
) -> None:
    """Each email act, at the seam. Mutation: ``repeated_act`` does not compare the
    arguments, the agent or the use of the yes -> red."""
    ran: list[dict[str, Any]] = []

    async def body(**kwargs: Any) -> str:
        ran.append(kwargs)
        return "ran"

    body.__name__ = tool
    monkeypatch.setattr(wacts, "_run_agent", lambda: agent)
    with wui.whatsapp_run("orchestrator", writes=True), wacts.approving_email(
            "card", tool=tool, arguments={"a": 1, "text": "pinned"}, org=mail.ORG,
            member=mail.MEMBER, thread=mail.THREAD) as yes:
        yes.used, yes.called = used, {"a": 1} if used else None
        out = await _through_the_seam(body, arguments)
    assert (ran == [arguments]) is runs and (out == wacts.EMAIL_REPEAT_TEXT) is not runs


async def test_a_repeat_with_no_pinned_text_starts_nothing(gw: Any) -> None:  # noqa: F811
    """The model can leave out the text that the tool pinned. The first call then gets
    the yes, because the tool writes the same text. The repeat has no text either, and
    it asks the gateway for nothing. Mutation: ``answer_email_card`` keeps no
    ``called`` -> the repeat asks for a new reply card -> red."""
    fn = mail.agents.compose_reply
    _out, act = await mail._park(fn, CALLS["compose_reply"])
    assert act.arguments != CALLS["compose_reply"], "the tool pinned its text"
    with wui.whatsapp_run("orchestrator", writes=True), wacts.approving_email(
            act.card, tool=act.tool, arguments=act.arguments, org=mail.ORG,
            member=mail.MEMBER, thread=mail.THREAD) as yes:
        await _through_the_seam(fn, dict(CALLS["compose_reply"]))
        assert yes.used and len(gw.sent) == 1
        posts = len(gw.posts)
        again = await _through_the_seam(fn, dict(CALLS["compose_reply"]))
    assert again == wacts.EMAIL_REPEAT_TEXT and len(gw.posts) == posts


async def test_an_act_that_waits_does_not_hide_the_repeat(gw: Any) -> None:  # noqa: F811
    """The approved call, another email act that parks, and the approved call again.
    "Another act waits" would say that nothing changed. The call here passes the card
    only, so it holds the backstop of ``answer_email_card``. Mutation: put the check
    after the ``run.parked`` test -> red."""
    fn = mail.agents.compose_reply
    _out, act = await mail._park(fn, CALLS["compose_reply"])
    with wui.whatsapp_run("orchestrator", writes=True) as run, wacts.approving_email(
            act.card, tool=act.tool, arguments=act.arguments, org=mail.ORG,
            member=mail.MEMBER, thread=mail.THREAD):
        await mail._call(fn, dict(act.arguments))
        await mail._call(mail.agents.manage_inbox, CALLS["manage_inbox"])
        assert run.parked is not None and run.parked.tool == "manage_inbox"
        again = await mail._call(fn, dict(act.arguments))
    assert again == wacts.EMAIL_REPEAT_TEXT and len(gw.sent) == 1
    assert run.parked.tool == "manage_inbox"


def test_the_repeat_text_claims_no_outcome() -> None:
    """"Nothing was sent" would be a guess, and the member could send the mail again.
    Mutation: start the text with "Not sent" -> red."""
    tools = sorted(wacts.EMAIL_ACTS & set(ACT_TOOLS))
    assert {"compose_reply", "send_draft", "send_email"} <= set(tools)
    for tool in tools:
        assert call_outcome(wacts.EMAIL_REPEAT_TEXT, tool=tool) == UNKNOWN, tool
