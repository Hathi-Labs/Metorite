"""Task 6997, R8: an email rule sends a real web push to the mailbox owner.

Spec: ``project-docs/specs/proactive_reach.md`` §11.5. It runs on the world of
``test_reach_push`` and as the app role, so FORCE RLS binds.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.reach import interrupt_push, mail_push, outbox
from gateway.routes.email.automation import learning, mark_done, runner
from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_reach_push import (  # noqa: F401
    ALICE,
    BOB,
    CAROL,
    _in_org,
    _org_name,
    _outbox,
    _payloads,
    _send,
    _ticks,
    _utc,
    world,
)

pytestmark = _DB_GATE
RULE = "44444444-4444-4444-8444-444444444444"


@pytest.fixture
def mail(world, monkeypatch):  # noqa: F811
    """``world`` with one mailbox of Alice. The flag of the agent questions is
    off, because a rule of the member does not need it."""
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "")
    world.account = str(uuid.uuid4())
    with world.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            "credentials_encrypted, organization_id) VALUES (CAST(:id AS uuid), :u, "
            "'gmail', :u, 'x', CAST(:o AS uuid))"),
            {"id": world.account, "u": ALICE, "o": world.p.org_b})
    yield world
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
                  {"a": world.account})
        c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                  {"a": world.account})


def _message(w: Any, subject: str = "Your statement", at: Any = None) -> str:
    mid = str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (id, account_id, provider_message_id, thread_id, "
            "folder, from_address, to_addresses, subject, received_at, organization_id) VALUES "
            "(CAST(:id AS uuid), CAST(:a AS uuid), :id, 't', 'inbox', "
            "CAST(:f AS jsonb), '[]'::jsonb, :s, :at, CAST(:o AS uuid))"),
            {"id": mid, "a": w.account, "s": subject, "o": w.p.org_b,
             "at": at or _utc(10, 9),
             "f": '{"name": "The Bank", "email": "bank@x.test"}'})
    return mid


def _plan(w: Any, monkeypatch: Any, mid: str, at: Any, member: str = ALICE,
          org: str | None = None) -> str | None:
    monkeypatch.setattr(mail_push, "_now", lambda: at)
    org = org or w.p.org_b
    return _in_org(w, org, lambda: mail_push.plan(org, member, message_id=mid, rule_id=RULE))


def _force(w: Any, org: str, member: str, mid: str) -> None:
    """A planned row that skips the checks of ``mail_push.plan``."""
    async def go() -> None:
        async with tenant_session(org) as db:
            await outbox.plan_push(db, member.lower(), kind=mail_push.KIND, signal_ids=[],
                                   key=mail_push.dedupe_key(mid, RULE), body="mail",
                                   local_date=_utc(10, 10).date())
    _in_org(w, org, go)


def _rows(w: Any, member: str = ALICE) -> list[Any]:
    return [r for r in _outbox(w, member.lower()) if mail_push.is_mail(r.dedupe_key)]


def test_r8_the_owner_gets_one_push_that_opens_the_mail(mail, monkeypatch) -> None:
    mid = _message(mail)
    assert _plan(mail, monkeypatch, mid, _utc(10, 10))
    assert _plan(mail, monkeypatch, mid, _utc(10, 10)) is None  # a second run
    [row] = _rows(mail)
    assert (row.kind, row.state, row.body) == ("interrupt", "planned", "mail")
    _ticks(mail, _utc(10, 10, 1))
    assert _rows(mail)[0].state == "sent"
    [payload] = _payloads(mail, ALICE)
    assert payload["title"] == "The Bank"
    assert payload["body"] == f"Your statement · {_org_name(mail, mail.p.org_b)}"
    assert payload["url"] == f"/email?email={mid}&account={mail.account}&org={mail.p.org_b}"
    assert _payloads(mail, BOB) == []


@pytest.mark.parametrize(("member", "org"), [(BOB, "org_b"), (CAROL, "org_a")],
                         ids=["same-org", "other-org"])
def test_r8_a_member_who_does_not_own_the_mailbox_gets_nothing(
        mail, monkeypatch, member, org) -> None:
    oid = getattr(mail.p, org)
    mid = _message(mail)
    with pytest.raises(mail_push.CannotNotify, match="not your own mailbox"):
        _plan(mail, monkeypatch, mid, _utc(10, 10), member, oid)
    _force(mail, oid, member, mid)  # the send checks again
    _send(mail, oid, _utc(10, 10, 1))
    [row] = _rows(mail, member)
    assert (row.state, row.reason) == ("skipped", "gone")
    assert _payloads(mail, member) == []


def test_r8_quiet_hours_send_nothing_and_say_so(mail, monkeypatch) -> None:
    with pytest.raises(mail_push.CannotNotify, match="quiet hours"):
        _plan(mail, monkeypatch, _message(mail), _utc(10, 23))
    assert _rows(mail) == []


def test_r8_no_device_says_so(mail, monkeypatch) -> None:
    with mail.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM push_subscriptions WHERE lower(member_email) = lower(:m)"),
                  {"m": ALICE})
    with pytest.raises(mail_push.CannotNotify, match="Turn on notifications"):
        _plan(mail, monkeypatch, _message(mail), _utc(10, 10))


def test_r8_mail_and_agent_questions_never_share_a_budget(mail, monkeypatch) -> None:
    """The interrupt cap is 3 in the world. Five mails all go, and the count of
    the agent questions stays 0. The mail cap then holds the sixth."""
    monkeypatch.setattr(mail_push, "DAILY_CAP", 5)
    for n in range(5):
        _plan(mail, monkeypatch, _message(mail, f"Mail {n}"), _utc(10, 10, n))
    late = _message(mail, "Mail 5")
    with pytest.raises(mail_push.CannotNotify, match="email notifications today"):
        _plan(mail, monkeypatch, late, _utc(10, 10, 6))  # History says why
    _force(mail, mail.p.org_b, ALICE, late)  # the send holds the cap too
    _send(mail, mail.p.org_b, _utc(10, 10, 7))
    states = [(r.state, r.reason) for r in _rows(mail)]
    assert states.count(("sent", None)) == 5 and states.count(("skipped", "capped")) == 1

    async def questions() -> int:
        async with tenant_session(mail.p.org_b) as db:
            return await outbox.pushes_counted(
                db, ALICE.lower(), kind=interrupt_push.KIND, self_id=str(uuid.uuid4()),
                local_date=_utc(10, 10).date())
    assert _in_org(mail, mail.p.org_b, questions) == 0


def test_r8_an_old_mail_never_rings(mail, monkeypatch) -> None:
    """A manual run or a reconnected mailbox reads a backlog."""
    with pytest.raises(mail_push.CannotNotify, match="hours ago"):
        _plan(mail, monkeypatch, _message(mail, at=_utc(9, 10)), _utc(10, 10))
    assert _rows(mail) == []


def test_r8_a_shared_mailbox_never_rings_its_connector(mail, monkeypatch) -> None:
    mid = _message(mail)
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET shared_since = now() "
                       "WHERE id = CAST(:a AS uuid)"), {"a": mail.account})
    with pytest.raises(mail_push.CannotNotify, match="not your own mailbox"):
        _plan(mail, monkeypatch, mid, _utc(10, 10))
    _force(mail, mail.p.org_b, ALICE, mid)
    _send(mail, mail.p.org_b, _utc(10, 10, 1))
    assert [(r.state, r.reason) for r in _rows(mail)] == [("skipped", "gone")]


def test_r8_a_rule_that_tells_does_not_stop_the_learning(mail) -> None:
    _rule_row(mail, "Newsletter", "LABEL", "News")
    _rule_row(mail, "Tell me", "NOTIFY_ME", "push")
    with mail.p.admin_engine.begin() as c:
        ids = {r.name: str(r.id) for r in c.execute(text(
            "SELECT id, name FROM email_rules WHERE account_id = CAST(:a AS uuid)"),
            {"a": mail.account})}
    for _ in range(learning._AUTO_LEARN_MIN_CONSISTENT):
        mid = _message(mail)
        with mail.p.admin_engine.begin() as c:
            for name, rid in ids.items():
                c.execute(text(
                    "INSERT INTO email_executed_rules (account_id, rule_id, rule_name, message_id, "
                    "from_address, status, organization_id) VALUES (CAST(:a AS uuid), "
                    "CAST(:r AS uuid), :n, CAST(:m AS uuid), 'bank@x.test', 'APPLIED', "
                    "CAST(:o AS uuid))"),
                    {"a": mail.account, "r": rid, "n": name, "m": mid, "o": mail.p.org_b})

    async def ask(name: str) -> bool:
        async with tenant_session(mail.p.org_b) as db:
            return await learning._sender_consistent_for_rule(
                db, mail.account, "bank@x.test", ids[name])
    assert _in_org(mail, mail.p.org_b, lambda: ask("Newsletter"))
    assert not _in_org(mail, mail.p.org_b, lambda: ask("Tell me"))


def test_r8_only_the_members_own_mailbox_offers_the_push(mail) -> None:
    def own(member: str, org: str) -> bool:
        return _in_org(mail, org, lambda: mail_push.own_mailbox(org, member, mail.account))
    assert own(ALICE, mail.p.org_b)
    assert not own(BOB, mail.p.org_b) and not own(CAROL, mail.p.org_a)
    with mail.p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_accounts SET shared_since = now() "
                       "WHERE id = CAST(:a AS uuid)"), {"a": mail.account})
    assert not own(ALICE, mail.p.org_b)


def test_r8_the_evening_close_out_leaves_the_mail_pushes_out(mail, monkeypatch) -> None:
    _plan(mail, monkeypatch, _message(mail), _utc(10, 10))
    _send(mail, mail.p.org_b, _utc(10, 10, 1))
    assert _rows(mail)[0].state == "sent"
    got = _in_org(mail, mail.p.org_b, lambda: outbox.sent_rows(
        mail.p.org_b, ALICE.lower(), _utc(1, 0).replace(year=2000), _utc(28, 0)))
    assert not [r for r in got if any(s.startswith("email:") for s in r.signal_ids)]


def _rule_row(w: Any, name: str, action: str, label: str) -> None:
    rid = str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_rules (id, account_id, name, subject_pattern, enabled, automated, "
            "created_at, organization_id) VALUES (CAST(:r AS uuid), CAST(:a AS uuid), :n, "
            "'statement', true, true, now() - interval '900 days', CAST(:o AS uuid))"),
            {"r": rid, "a": w.account, "n": name, "o": w.p.org_b})
        c.execute(text(
            "INSERT INTO email_actions (rule_id, type, label, organization_id) VALUES "
            "(CAST(:r AS uuid), :t, :l, CAST(:o AS uuid))"),
            {"r": rid, "t": action, "l": label, "o": w.p.org_b})


@pytest.mark.parametrize("case", ["filed", "conversation", "held", "alone"])
def test_r8_the_rules_job_tells_beside_the_one_rule_that_files(mail, monkeypatch, case) -> None:
    """The whole automatic run, in the one-rule mode that each mailbox starts
    with. The rule that files the mail is first, so it wins the one place."""
    if case != "alone":
        _rule_row(mail, "Statements", "LABEL", "Bank")
    _rule_row(mail, "Tell me", "NOTIFY_ME", "push")
    mid = _message(mail)
    box = SimpleNamespace(provider=AsyncMock(), keep=AsyncMock())
    monkeypatch.setattr(runner, "_rules_job_mailbox", AsyncMock(return_value=box))
    monkeypatch.setattr(mail_push, "_now", lambda: _utc(10, 10))
    if case == "conversation":
        async def status_wins(db, aid, r, plan, matches, **kw):
            return [{**m, "suppressed": True} for m in matches]
        monkeypatch.setattr(runner, "resolve_classification", status_wins)
    if case == "held":
        monkeypatch.setattr(mark_done, "thread_is_held", AsyncMock(return_value=True))

    async def job() -> None:
        await runner._run_rules_job(mail.account, 10, False, ALICE)
    for _ in range(2):  # the second run finds the mail stamped
        _in_org(mail, mail.p.org_b, job)

    assert [r.state for r in _rows(mail)] == ([] if case == "held" else ["planned"])
    with mail.p.admin_engine.begin() as c:
        log = {r.rule_name: r.status for r in c.execute(text(
            "SELECT rule_name, status FROM email_executed_rules "
            "WHERE account_id = CAST(:a AS uuid)"), {"a": mail.account})}
        stamped = c.execute(text("SELECT rules_processed_at FROM email_messages "
                                 "WHERE id = CAST(:m AS uuid)"), {"m": mid}).scalar()
    assert stamped is not None
    assert log == {
        "filed": {"Statements": "APPLIED", "Tell me": "APPLIED"},
        "conversation": {"Statements": "SKIPPED", "Tell me": "APPLIED"},
        "held": {"Statements": "SKIPPED", "Tell me": "SKIPPED"},
        "alone": {"Tell me": "APPLIED"},
    }[case]


@pytest.mark.parametrize("shared", [False, True], ids=["own", "shared"])
def test_r8_whatsapp_follows_the_owner_rule_of_the_push(mail, monkeypatch, shared) -> None:
    """Task 7046. Before the fix, a shared mailbox recorded the request for the
    member who connected it, with the sender and the subject in the title."""
    from gateway.reach import requests

    monkeypatch.setattr(requests, "reach_status", AsyncMock(return_value=(True, True)))
    # The yes of WN-1. A yes does not open a shared mailbox.
    monkeypatch.setattr(requests, "may_nudge", AsyncMock(return_value=True))
    monkeypatch.setattr(runner, "_rules_job_mailbox", AsyncMock(
        return_value=SimpleNamespace(provider=AsyncMock(), keep=AsyncMock())))
    _rule_row(mail, "Tell me", "NOTIFY_ME", "urgent")
    mid = _message(mail)
    if shared:
        with mail.p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_accounts SET shared_since = now() "
                           "WHERE id = CAST(:a AS uuid)"), {"a": mail.account})
    _in_org(mail, mail.p.org_b, lambda: runner._run_rules_job(mail.account, 10, False, ALICE))
    with mail.p.admin_engine.begin() as c:
        told = [r.member_email for r in c.execute(text(
            "SELECT member_email FROM reach_requests WHERE entity_id = :m"), {"m": mid})]
        issues = c.execute(text(
            "SELECT to_jsonb(e)::text FROM email_executed_rules e "
            "WHERE message_id = CAST(:m AS uuid)"), {"m": mid}).scalar()
        c.execute(text("DELETE FROM reach_requests WHERE entity_id = :m"), {"m": mid})
    assert told == ([] if shared else [ALICE.lower()])
    assert (mail_push.NOT_YOURS in issues) is shared
