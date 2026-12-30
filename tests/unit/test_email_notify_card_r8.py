"""WN-5 PR 2 (Metorite task 7156), R8: the read behind the notice card.

Spec: ``project-docs/specs/email_app_master_plan.md`` §28.9. The real statement
of ``notify_card.open_notices`` on a real Postgres with two organizations, as the
non-owner role under FORCE RLS. The mail is invented.

With no ``TENANT_LADDER_DATABASE_URL`` the suite skips, and a skip is no pass.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_notify_card_r8.py -v -rs
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from gateway.routes.email.automation import notify_card
from gateway.routes.shell import feed, needs
from sqlalchemy import event, text
from sqlalchemy.engine import Engine

from tests.unit.test_email_automation_tenancy import _seed_message
from tests.unit.test_email_decide_on import _as_app, _clean, _modes  # noqa: F401
from tests.unit.test_email_scheduler_tenancy import _assert_non_priv, _seed_account
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

SENDER = "dana@client.example"
ON = "email.notify=on"


class _Box:
    """One mailbox of one member."""

    def __init__(self, p: Any, org: str, owner: str | None = None) -> None:
        self.p, self.org = p, org
        self.owner = owner or f"owner-{uuid.uuid4().hex[:8]}@notify.test"
        self.user = SimpleNamespace(email=self.owner)
        self.acc = _seed_account(p.admin_engine, org=org, owner=self.owner)

    def sql(self, statement: str, **params: Any) -> Any:
        with self.p.admin_engine.begin() as c:
            return c.execute(text(statement), {"a": self.acc, "o": self.org, **params})

    def address(self) -> str:
        return self.sql("SELECT email_address FROM email_accounts "
                        "WHERE id = CAST(:a AS uuid) AND organization_id = CAST(:o AS uuid)"
                        ).scalar_one()

    def mail(self, *, answer: str | None = "now", ago: timedelta = timedelta(minutes=30),
             asked: timedelta | None = None, thread: str | None = "new", **kw: Any) -> str:
        """An unread mail with a stored answer. Returns its id."""
        tid = f"t-{uuid.uuid4().hex[:8]}" if thread == "new" else thread
        kw.setdefault("sender", SENDER)
        mid = _seed_message(self.p.admin_engine, org=self.org, account_id=self.acc,
                            received_at=datetime.now(UTC) - ago, thread_id=tid, **kw)
        self.sql("UPDATE email_messages SET is_read = false, notify_answer = CAST(:n AS text), "
                 "notify_reason = CASE WHEN CAST(:n AS text) IN ('now', 'brief') THEN 'money' END, "
                 "notify_asked_at = CASE WHEN CAST(:n AS text) IS NOT NULL "
                 "THEN CAST(:at AS timestamptz) END WHERE id = CAST(:m AS uuid)",
                 n=answer, m=mid, at=datetime.now(UTC) - (asked or ago))
        return mid

    def thread_of(self, mid: str) -> str:
        return self.sql("SELECT thread_id FROM email_messages WHERE id = CAST(:m AS uuid)",
                        m=mid).scalar_one()

    def status(self, mid: str, status: str) -> None:
        self.sql("INSERT INTO email_thread_status (account_id, thread_id, status, "
                 "last_message_id, last_message_at, organization_id) "
                 "SELECT account_id, thread_id, :s, id, received_at, organization_id "
                 "FROM email_messages WHERE id = CAST(:m AS uuid)", s=status, m=mid)

    async def open(self, user: Any = None, org: str | None = None) -> list[str]:
        async with _as_app(self.p, org or self.org):
            rows = await notify_card.open_notices(user or self.user, 16, now=datetime.now(UTC))
        return [r["message_id"] for r in rows]


@pytest.fixture
def world(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    return promoted


# ── The gate ────────────────────────────────────────────────────────────────


async def test_off_and_shadow_send_no_statement_and_on_gives_the_card(world, monkeypatch) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    seen: list[str] = []

    def watch(conn: Any, cursor: Any, statement: str, *rest: Any) -> None:
        seen.append(statement)

    async def run(modes: str) -> Any:
        _modes(monkeypatch, modes, "*")
        async with _as_app(world, world.org_b):
            event.listen(Engine, "before_cursor_execute", watch)
            try:
                return await feed._email_notify(box.user)
            finally:
                event.remove(Engine, "before_cursor_execute", watch)

    for modes in ("", "email.notify=off", "email.notify=shadow"):
        with pytest.raises(needs.SourceAbsent):
            await run(modes)
    assert seen == []
    [signal] = (await run(ON)).signals()
    assert signal.facts["message_id"] == mid and signal.kind == "email_notify"
    assert len([s for s in seen if "notify_answer" in s]) == 1


# ── One card ────────────────────────────────────────────────────────────────


async def test_needs_reply_on_the_same_thread_gives_one_card(world, monkeypatch) -> None:
    """Acceptance 5, with the REAL read of each source."""
    box = _Box(world, world.org_b)
    mid = box.mail()
    box.status(mid, "NEEDS_REPLY")
    _modes(monkeypatch, ON, "*")
    monkeypatch.setattr(needs, "MAILBOX_TIMEOUT_S", 30.0)
    async with _as_app(world, world.org_b):
        notices = (await feed._email_notify(box.user)).signals()
        replies = (await needs._email(box.user)).signals()
    assert len(notices) == len(replies) == 1
    for fact in ("message_id", "waiting_since", "account", "who"):
        assert notices[0].facts[fact] == replies[0].facts[fact], fact
    now = datetime.now(UTC)
    [card] = feed.build_cards([*notices, *replies], now, ZoneInfo("UTC"), now.date())
    assert (card["kind"], card["folded"]) == ("needs_reply", ["email_notify"])


async def test_one_card_for_a_thread_with_the_newest_mail(world) -> None:
    box = _Box(world, world.org_b)
    box.mail(thread="t-same", ago=timedelta(hours=3))
    new = box.mail(thread="t-same", ago=timedelta(hours=1), answer="brief")
    assert await box.open() == [new]


async def test_now_comes_first_and_the_limit_holds(world) -> None:
    box = _Box(world, world.org_b)
    late = box.mail(answer="brief", ago=timedelta(minutes=1))
    first = box.mail(answer="now", ago=timedelta(hours=5))
    assert await box.open() == [first, late]
    async with _as_app(world, world.org_b):
        rows = await notify_card.open_notices(box.user, 1, now=datetime.now(UTC))
    assert [r["message_id"] for r in rows] == [first]


async def test_a_mail_with_no_thread_gets_its_card(world) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail(thread=None)
    assert await box.open() == [mid]


# ── Each closing rule ───────────────────────────────────────────────────────

_CLOSE = {
    "read": "UPDATE email_messages SET is_read = true WHERE id = CAST(:m AS uuid)",
    "moved": "UPDATE email_messages SET folder = 'archive' WHERE id = CAST(:m AS uuid)",
    "snoozed": ("UPDATE email_messages SET snoozed_until = now() + interval '1 hour' "
                "WHERE id = CAST(:m AS uuid)"),
    "cold": ("INSERT INTO email_cold_senders (account_id, organization_id, from_email, status) "
             "VALUES (CAST(:a AS uuid), CAST(:o AS uuid), :who, 'AI_LABELED_COLD')"),
}


@pytest.mark.parametrize("rule", sorted(_CLOSE))
async def test_the_state_of_the_mail_closes_the_card(world, rule) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    assert await box.open() == [mid]
    box.sql(_CLOSE[rule], m=mid, who=SENDER)
    assert await box.open() == []


async def test_a_snooze_that_ended_gives_the_card_back(world) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    box.sql("UPDATE email_messages SET snoozed_until = now() - interval '1 minute' "
            "WHERE id = CAST(:m AS uuid)", m=mid)
    assert await box.open() == [mid]


@pytest.mark.parametrize(("status", "stays"), [
    ("DONE", False), ("NEEDS_REPLY", True), ("AWAITING", True), ("FYI", True)])
async def test_only_a_done_thread_closes_it(world, status, stays) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    box.status(mid, status)
    assert await box.open() == ([mid] if stays else [])


@pytest.mark.parametrize(("folder", "own", "ago", "stays"), [
    ("sent", True, timedelta(minutes=5), False),
    ("sent", False, timedelta(minutes=5), False),  # an alias of the owner
    ("inbox", True, timedelta(minutes=5), False),  # a copy of the owner's mail
    ("drafts", True, timedelta(minutes=5), True),  # nobody sent it
    ("inbox", False, timedelta(minutes=5), True),  # the other person wrote again
    ("sent", True, timedelta(hours=2), True),      # from before the mail
])
async def test_only_a_later_sent_message_of_my_side_closes_it(
    world, folder, own, ago, stays,
) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail()
    box.mail(answer=None, thread=box.thread_of(mid), ago=ago, folder=folder,
             sender=box.address() if own else "alias@other.example")
    assert await box.open() == ([mid] if stays else [])


@pytest.mark.parametrize("kind", ["reply", None])
async def test_a_discarded_draft_closes_nothing(world, kind) -> None:
    """A discard on Outlook and IMAP moves the draft to the trash, with my
    address and a later time. Nobody got it, so the mail still waits. The sync
    of Outlook can store it again with no ``draft_kind``."""
    box = _Box(world, world.org_b)
    mid = box.mail()
    gone = box.mail(answer=None, thread=box.thread_of(mid), ago=timedelta(minutes=5),
                    folder="trash", sender=box.address())
    box.sql("UPDATE email_messages SET draft_kind = CAST(:k AS text) "
            "WHERE id = CAST(:m AS uuid)", m=gone, k=kind)
    assert await box.open() == [mid]


async def test_the_answer_of_my_other_mailbox_closes_it(world) -> None:
    box = _Box(world, world.org_b)
    second = _Box(world, world.org_b, owner=box.owner)
    mid = box.mail()
    box.mail(answer=None, thread=box.thread_of(mid), ago=timedelta(minutes=1),
             sender=second.address())
    assert await box.open() == []


@pytest.mark.parametrize(("ago", "asked", "stays"), [
    (timedelta(hours=23), timedelta(hours=23), True),
    (timedelta(hours=25), timedelta(hours=1), False),
    (timedelta(hours=-48), timedelta(hours=25), False),  # its own date is in the future
])
async def test_the_age_closes_it(world, ago, asked, stays) -> None:
    box = _Box(world, world.org_b)
    mid = box.mail(ago=ago, asked=asked)
    assert await box.open() == ([mid] if stays else [])


@pytest.mark.parametrize("answer", ["none", None])
async def test_no_notice_gives_no_card(world, answer) -> None:
    box = _Box(world, world.org_b)
    box.mail(answer=answer)
    assert await box.open() == []


# ── Who sees it ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("flag", [False, True])
async def test_a_mailbox_shared_after_the_answer_shows_nobody_a_card(
    world, monkeypatch, flag,
) -> None:
    """Acceptance 7. A grant gives nobody the card, and the connector loses it."""
    from acb_common import get_settings

    box = _Box(world, world.org_b)
    mate = SimpleNamespace(email=f"mate-{uuid.uuid4().hex[:8]}@notify.test")
    mid = box.mail()
    assert await box.open() == [mid]
    box.sql("UPDATE email_accounts SET shared_since = now() WHERE id = CAST(:a AS uuid)")
    box.sql("INSERT INTO email_mailbox_grants (account_id, organization_id, subject, level, "
            "created_by) VALUES (CAST(:a AS uuid), CAST(:o AS uuid), 'org', 'manage', 'test')")
    monkeypatch.setattr(get_settings(), "email_shared_mailbox", flag)
    assert await box.open() == []
    assert await box.open(mate) == []


async def test_a_separate_mailbox_stays_out(world) -> None:
    box = _Box(world, world.org_b)
    box.mail()
    box.sql("UPDATE email_accounts SET in_all_inboxes = false WHERE id = CAST(:a AS uuid)")
    assert await box.open() == []


async def test_another_member_and_another_org_see_nothing(world) -> None:
    """The same person owns a mailbox in each organization. Each organization
    shows its own mail only."""
    here = _Box(world, world.org_b)
    mate = _Box(world, world.org_b)
    there = _Box(world, world.org_a, owner=here.owner)
    mine, theirs, far = here.mail(), mate.mail(), there.mail()
    assert await here.open() == [mine]
    assert await mate.open() == [theirs]
    assert await here.open(org=world.org_a) == [far]
    assert await mate.open(org=world.org_a) == []


# ── The cost ────────────────────────────────────────────────────────────────


def test_the_statement_walks_an_index_of_the_mailbox(world) -> None:
    """A mailbox with many mails. The rows of this test never commit."""
    box = _Box(world, world.org_b)
    now = datetime.now(UTC)
    with world.admin_engine.connect() as c:
        tx = c.begin()
        try:
            c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, thread_id, folder, "
                "from_address, to_addresses, subject, received_at, is_read, organization_id) "
                "SELECT CAST(:a AS uuid), 'pm-x-' || i, 'tx-' || i, 'inbox', "
                "'{\"email\": \"x@client.example\"}', '[]', 'x', now() - i * interval '10 minutes', "
                "i % 3 > 0, CAST(:o AS uuid) FROM generate_series(1, 6000) i"),
                {"a": box.acc, "o": box.org})
            c.execute(text("ANALYZE email_messages"))
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": box.org})
            plan = "\n".join(r[0] for r in c.execute(
                text("EXPLAIN " + notify_card._notices_sql()),
                {"uid": box.owner, "now": now, "since": now - notify_card.MAX_AGE, "lim": 16}))
        finally:
            tx.rollback()
    assert "idx_email_messages_unread" in plan, plan
    assert "Seq Scan on email_messages em" not in plan, plan
