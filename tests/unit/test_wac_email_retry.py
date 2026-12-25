"""Task 6849: an approved WhatsApp email act runs once, also when the run tries again.

The real ``run_agent`` and its real ``_self_anneal`` run here, with the harness of
``test_chat_packs_batch``. The model step is a stub: it makes the approved call of the
real email tool, and then it fails with a rate limit.

Run: ``uv run pytest tests/unit/test_wac_email_retry.py -q``.
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest
from acb_skills import integrations, loader
from acb_skills import whatsapp_acts as wacts
from acb_skills import whatsapp_ui as wui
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


@pytest.mark.parametrize("tool", ["manage_inbox", "compose_reply"])
def test_the_real_retry_sends_once_and_asks_for_no_second_code(
    gw: Any, wa_run: Any, monkeypatch: pytest.MonkeyPatch, tool: str,  # noqa: F811
) -> None:
    """Mutation: drop the ``state.used`` branch of ``answer_email_card`` -> the retry
    parks the act, ``bot_run`` sends a second code, and this is red."""
    fn = getattr(mail.agents, tool)
    asked = ({"action": "archive", "message_ids": [mail.MAIL]} if tool == "manage_inbox"
             else {"email_id": mail.MAIL, "account_id": mail.BOX, "instruction": "yes"})
    _out, act = asyncio.run(mail._park(fn, asked))
    answers: list[str] = []

    async def _step(_agents: list[Any], **_kw: Any) -> dict[str, Any]:
        answers.append(await mail._call(fn, dict(act.arguments)))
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
    assert len(gw.sent) == 1
    assert wacts.EMAIL_REPEAT_TEXT not in answers[0] and wacts.EMAIL_REPEAT_TEXT in answers[1]
