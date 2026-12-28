"""Task 6997, R8: an email rule sends a real web push to the mailbox owner.

Spec: ``project-docs/specs/proactive_reach.md`` §11.5. It runs on the world of
``test_reach_push`` and as the app role, so FORCE RLS binds.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import tenant_session
from gateway.reach import interrupt_push, mail_push, outbox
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
    """``world`` with the interrupt flag on and one mailbox of Alice."""
    monkeypatch.setattr(get_settings(), "push_interrupts_orgs", "*")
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


def _message(w: Any, subject: str = "Your statement") -> str:
    mid = str(uuid.uuid4())
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (id, account_id, provider_message_id, thread_id, "
            "folder, from_address, to_addresses, subject, received_at, organization_id) VALUES "
            "(CAST(:id AS uuid), CAST(:a AS uuid), :id, 't', 'inbox', "
            "CAST(:f AS jsonb), '[]'::jsonb, :s, now(), CAST(:o AS uuid))"),
            {"id": mid, "a": w.account, "s": subject, "o": w.p.org_b,
             "f": '{"name": "The Bank", "email": "bank@x.test"}'})
    return mid


def _plan(w: Any, monkeypatch: Any, mid: str, at: Any, member: str = ALICE,
          org: str | None = None) -> str | None:
    monkeypatch.setattr(mail_push, "_now", lambda: at)
    org = org or w.p.org_b
    return _in_org(w, org, lambda: mail_push.plan(org, member, message_id=mid, rule_id=RULE))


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
    _plan(mail, monkeypatch, _message(mail), _utc(10, 10), member, oid)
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
    for n in range(6):
        _plan(mail, monkeypatch, _message(mail, f"Mail {n}"), _utc(10, 10, n))
    _send(mail, mail.p.org_b, _utc(10, 10, 7))
    states = [(r.state, r.reason) for r in _rows(mail)]
    assert states.count(("sent", None)) == 5 and states.count(("skipped", "capped")) == 1

    async def questions() -> int:
        async with tenant_session(mail.p.org_b) as db:
            return await outbox.pushes_counted(
                db, ALICE.lower(), kind=interrupt_push.KIND, self_id=str(uuid.uuid4()),
                local_date=_utc(10, 10).date())
    assert _in_org(mail, mail.p.org_b, questions) == 0
