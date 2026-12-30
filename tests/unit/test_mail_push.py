"""Task 6997: "Notify me", the web push of an email rule. The pure rules.

Spec: ``project-docs/specs/proactive_reach.md`` §11.5. The SQL runs in
``test_mail_push_r8.py``.
"""

from __future__ import annotations

import contextlib
from typing import Any
from unittest.mock import AsyncMock

import pytest
from acb_common.db import bind_tenant, release_tenant
from gateway.reach import interrupt_push, mail_push, push_channel, push_message, requests
from gateway.routes.email.automation import rules
from gateway.routes.email.automation.actions import _apply_rule_actions

ACC = "22222222-2222-2222-2222-222222222222"
ORG = "11111111-1111-4111-8111-111111111111"
MID = "22222222-2222-4222-8222-222222222222"


class _NoDb:
    async def execute(self, *a: Any, **k: Any) -> None:
        raise AssertionError("the push reads no mail table in the rule run")


async def _run(action: dict[str, Any]) -> tuple[list[str], list[Any]]:
    errors: list[Any] = []
    token = bind_tenant(ORG)
    try:
        done = await _apply_rule_actions(
            _NoDb(), None, MID, "pmid", [action],
            {"from": "Bank", "subject": "Statement", "thread_id": "t"},
            user_email="owner@org.test", account_id="acc-1", errors_out=errors,
            rule_id="rule-1")
    finally:
        release_tenant(token)
    return done, errors


class TestTheAction:
    async def test_push_goes_to_the_mailbox_owner_and_never_to_whatsapp(self, monkeypatch):
        got: list[Any] = []

        async def plan(org: str, member: str, **kw: Any) -> str:
            got.append((org, member, kw))
            return "x"

        async def never(*a: Any, **k: Any) -> None:
            raise AssertionError("push must not use WhatsApp")

        monkeypatch.setattr(mail_push, "plan", plan)
        monkeypatch.setattr(requests, "tell_me", never)
        monkeypatch.setattr(requests, "reach_status", never)
        done, errors = await _run({"type": "NOTIFY_ME", "label": "push"})
        assert done == ["NOTIFY_ME"] and errors == []
        assert got == [(ORG, "owner@org.test", {"message_id": MID, "rule_id": "rule-1"})]

    @pytest.mark.parametrize(("status", "reason"), [
        ((False, False), mail_push.OFF), ((True, False), mail_push.NO_DEVICE)])
    async def test_history_says_why_nothing_went(self, monkeypatch, status, reason):
        async def answer(org: str, member: str) -> tuple[bool, bool]:
            return status

        monkeypatch.setattr(mail_push, "status", answer)
        done, errors = await _run({"type": "NOTIFY_ME", "label": "push"})
        assert done == [] and errors == [{"type": "NOTIFY_ME", "error": reason}]


async def test_the_flag_off_reads_no_device(monkeypatch):
    from gateway.push import store

    async def never(*a: Any) -> None:
        raise AssertionError("a closed gate reads no device")

    monkeypatch.setattr(store, "devices", never)
    monkeypatch.setattr(push_channel, "push_on", lambda: False)
    assert await mail_push.status(ORG, "a@x.test") == (False, False)


def test_the_key_holds_the_mail_and_the_rule():
    key = mail_push.dedupe_key(MID, "rule-1")
    assert mail_push.is_mail(key) and mail_push.parse_key(key) == MID
    assert mail_push.parse_key("mail:nope:rule") is None
    assert not mail_push.is_mail(interrupt_push.dedupe_key(MID))


class TestTheMessage:
    def _build(self, hide: bool) -> push_message.PushMessage:
        return push_message.build_mail(
            message_id=MID, url=f"/email?email={MID}&account=acc", sender="Priya  Shah",
            subject="Lot 7\nis late", org_name="Acme", hide_details=hide, org_id=ORG)

    def test_it_names_the_sender_and_the_subject_and_opens_the_mail(self):
        m = self._build(False)
        assert (m.title, m.body) == ("Priya Shah", "Lot 7 is late · Acme")
        assert m.url == f"/email?email={MID}&account=acc&org={ORG}"
        m.payload()  # the sender accepts the url

    def test_hidden_details_keep_the_mail_off_the_lock_screen(self):
        m = self._build(True)
        assert (m.title, m.body) == (push_message.HIDDEN_MAIL_TITLE, "Acme")


@pytest.mark.parametrize(("whatsapp", "push", "label", "want"), [
    (False, True, None, "push"), (False, True, "urgent", "push"),
    (True, True, None, "push"), (True, True, "urgent", "urgent"),
    (True, False, "push", "normal"), (True, False, None, None),
])
def test_the_generator_picks_a_channel_that_the_member_has(whatsapp, push, label, want):
    spec = {"name": "Bank", "actions": [{"type": "NOTIFY_ME", "label": label}]}
    [got] = rules._fit_notify_me([spec], whatsapp=whatsapp, push=push)
    assert got["actions"] == [{"type": "NOTIFY_ME", "label": want}]


def test_the_generator_drops_it_when_no_channel_is_there():
    spec = {"name": "Bank", "actions": [{"type": "NOTIFY_ME", "label": "push"}]}
    assert rules._fit_notify_me([spec], whatsapp=False, push=False) == []


def _own(answer: bool) -> Any:
    async def own_mailbox(org: str, member: str, account_id: str) -> bool:
        assert (org, member, account_id) == (ORG, "me@org.test", ACC)
        return answer
    return own_mailbox


def _user() -> Any:
    from types import SimpleNamespace

    return SimpleNamespace(organization_id=ORG, email="me@org.test")


def _channels(monkeypatch: Any, whatsapp: tuple[bool, bool], push: tuple[bool, bool],
              actions: list[dict[str, Any]], own: bool = True, says_yes: bool = True) -> list[dict[str, Any]]:
    """The channels of the member, and a generator that answers *actions*."""
    asked: list[dict[str, Any]] = []

    async def wa(org: str, member: str) -> tuple[bool, bool]:
        return whatsapp

    async def web(org: str, member: str) -> tuple[bool, bool]:
        return push

    async def llm(prompt: str, **kw: Any) -> list[dict[str, Any]]:
        assert kw.pop("today")
        asked.append(kw)
        return [{"name": "Bank", "actions": actions}]

    async def yes(org: str, member: str) -> bool:
        return says_yes

    monkeypatch.setattr(requests, "reach_status", wa)
    monkeypatch.setattr(requests, "may_nudge", yes)
    monkeypatch.setattr(mail_push, "status", web)
    monkeypatch.setattr(mail_push, "own_mailbox", _own(own))
    monkeypatch.setattr(rules, "_llm_generate_rules", llm)
    return asked


@pytest.mark.parametrize(("whatsapp", "push", "offered"), [
    ((True, True), (True, False), {"notify_me": True, "push": False}),
    ((True, False), (True, True), {"notify_me": False, "push": True}),
    ((True, True), (True, True), {"notify_me": True, "push": True}),
], ids=["whatsapp-only", "push-only", "both"])
async def test_the_generator_is_offered_only_a_channel_that_can_deliver(
        monkeypatch, whatsapp, push, offered):
    asked = _channels(monkeypatch, whatsapp, push, [{"type": "NOTIFY_ME"}])
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert asked == [offered] and len(specs) == 1 and error is None


@pytest.mark.parametrize(("whatsapp", "push", "word"), [
    ((False, False), (True, False), "Turn on notifications"),
    ((True, False), (False, False), "Link WhatsApp"),
])
async def test_a_notify_rule_that_cannot_ring_is_not_saved_in_silence(
        monkeypatch, whatsapp, push, word):
    _channels(monkeypatch, whatsapp, push, [{"type": "NOTIFY_ME"}])
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert specs == [] and "Nothing was saved" in error and word in error


async def test_a_linked_phone_with_no_yes_saves_no_whatsapp_rule(monkeypatch):
    """WN-1: the loop never sends a rule message with no yes, so no rule is saved
    that never rings. The error names the step. A push still carries the rule."""
    _channels(monkeypatch, (True, True), (False, False), [{"type": "NOTIFY_ME"}],
              says_yes=False)
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert specs == [] and "Nothing was saved" in error and "Send START" in error
    asked = _channels(monkeypatch, (True, True), (True, True), [{"type": "NOTIFY_ME"}],
                      says_yes=False)
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert asked == [{"notify_me": False, "push": True}] and len(specs) == 1


@pytest.mark.parametrize("says_yes", [True, False])
async def test_the_rules_ui_reads_the_yes(monkeypatch, says_yes):
    from types import SimpleNamespace

    _channels(monkeypatch, (True, True), (False, False), [], says_yes=says_yes)
    me = SimpleNamespace(organization_id=ORG, email="me@org.test")
    got = await rules.notify_channels(None, me)  # type: ignore[arg-type]
    assert (got["linked"], got["whatsapp_needs_yes"]) == (says_yes, not says_yes)


async def test_a_rule_with_no_notify_still_saves_with_no_channel(monkeypatch):
    _channels(monkeypatch, (False, False), (True, False), [{"type": "STAR"}])
    specs, error = await rules._generate_for(_user(), "star it", ACC)
    assert len(specs) == 1 and error is None


@pytest.mark.parametrize("yes", [True, False])
async def test_the_rules_ui_reads_both_channels_of_the_session_member(monkeypatch, yes):
    from types import SimpleNamespace

    async def whatsapp(org: str, member: str) -> tuple[bool, bool]:
        return True, True

    async def push(org: str, member: str) -> tuple[bool, bool]:
        assert (org, member) == (ORG, "me@org.test")
        return True, True

    monkeypatch.setattr(requests, "reach_status", whatsapp)
    monkeypatch.setattr(requests, "may_nudge", AsyncMock(return_value=yes))
    monkeypatch.setattr(mail_push, "status", push)
    me = SimpleNamespace(organization_id=ORG, email="me@org.test")
    for mine in (True, False):
        monkeypatch.setattr(mail_push, "own_mailbox", _own(mine))
        monkeypatch.setattr(rules, "_tenant_session", contextlib.nullcontext)
        monkeypatch.setattr(rules, "auto_run_on", AsyncMock(return_value=False))
        got = await rules.notify_channels(ACC, me)  # type: ignore[arg-type]
        assert got == {"available": mine, "linked": mine and yes,
                       "whatsapp_needs_yes": mine and not yes,
                       "own_mailbox": mine, "auto_run": not mine,
                       "push_available": mine, "push_device": mine}


@pytest.mark.parametrize("yes", [True, False])
async def test_a_shared_mailbox_names_the_mailbox_and_not_the_yes(monkeypatch, yes):
    """Task 7046 and WN-1 together: START does not help in a shared mailbox."""
    _channels(monkeypatch, (True, True), (False, False), [{"type": "NOTIFY_ME"}],
              own=False, says_yes=yes)
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert specs == [] and "shared mailbox" in error and "START" not in error


async def test_a_shared_mailbox_saves_no_rule_that_can_never_ring(monkeypatch):
    asked = _channels(monkeypatch, (False, False), (True, True), [{"type": "NOTIFY_ME"}], own=False)
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert asked == [{"notify_me": False, "push": True}]
    assert specs == [] and "shared mailbox" in error


@pytest.mark.parametrize("push", [(True, True), (False, False)], ids=["push-on", "push-off"])
async def test_a_shared_mailbox_never_falls_back_to_whatsapp(monkeypatch, push):
    """Task 7046: a linked WhatsApp does not make a shared mailbox tell."""
    asked = _channels(monkeypatch, (True, True), push, [{"type": "NOTIFY_ME"}], own=False)
    specs, error = await rules._generate_for(_user(), "notify me", ACC)
    assert asked == [{"notify_me": False, "push": True}]
    assert specs == [] and "shared mailbox" in error
