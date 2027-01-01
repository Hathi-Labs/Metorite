"""The web push of an email rule: "Notify me" (task 6997).

Owner ask, 2026-12-28. Spec: ``project-docs/specs/proactive_reach.md`` §11.5.

The rule action ``NOTIFY_ME`` holds its choice in ``label``. ``normal`` and
``urgent`` go to WhatsApp (``reach/requests.py``). :data:`LABEL` (``push``)
goes here.

**No second send path.** :func:`plan` writes ONE planned ``web_push`` row
through ``outbox.plan_push``. The send phase of the reminder tick sends it
(``push_channel.send_planned``), so the push goes within about one tick.

**The kind and the key.** The outbox kind is ``interrupt``, so no migration is
needed. The key is ``mail:<message id>:<rule id>``, so a second run of one rule
on one mail sends no second push.

**Its own count.** A mail push and an agent question share the kind and never
the budget: ``outbox.pushes_counted`` counts the keys that start ``mail:``
apart. :data:`DAILY_CAP` holds the mail pushes of one member and one day.

**What the plan refuses.** Each refusal raises :class:`CannotNotify`, so the
History of the rule shows the reason: push is off, no device, quiet hours, an
old mail, a mailbox that the member does not own alone, or the daily cap. A
mail is old when it arrived more than ``INTERRUPT_TTL_S`` ago, so a manual run
or a reconnected mailbox never rings the phone for a backlog.

**What the send reads again.** The mail must still exist in a mailbox of the
member of the row. Else nothing goes, so a subject never reaches another
person. ``hide_push_details`` keeps the sender and the subject off the lock
screen. The outbox holds no subject.

**The gate** is ``push_channel.push_on`` (``WEB_PUSH_ENABLED`` and
``CALENDAR_REMINDERS``). ``PUSH_INTERRUPTS_ORGS`` does not count: it also opens
the push of each agent question, assignment and mention. Here the member asks
for the push with a rule of their own and turns it on for a device.

**Tenancy (R5).** The org is the bound tenant and the member is the owner of
the mailbox. Neither comes from request input.

Fences: ``tests/unit/test_mail_push.py`` and ``tests/unit/test_mail_push_r8.py``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from acb_common.db import current_tenant, tenant_session
from sqlalchemy import text

from gateway.reach import outbox, push_message, settings

KIND = push_message.INTERRUPT
#: The value of the action's ``label`` that asks for a web push.
LABEL = "push"
#: The fixed outbox body. No subject goes in the outbox.
BODY = "mail"
KEY_PREFIX = "mail:"
#: The most mail pushes of one member on one local date. A rule that matches
#: too much must not ring a phone all day.
DAILY_CAP = 30

OFF = "Notifications are not on for this mailbox owner yet"
NO_DEVICE = "Turn on notifications in My Profile, on the phone or browser that you use"
QUIET = "No notification was sent, because it is your quiet hours"
TURNED_OFF = "You turned off email notifications in Settings"
OLD = "No notification was sent, because the email arrived hours ago"
NOT_YOURS = "No notification was sent, because this is not your own mailbox"
CAPPED = f"No notification was sent, because you had {DAILY_CAP} email notifications today"

#: The mail, only while the member of the row owns its mailbox. ``user_id`` of
#: a shared mailbox is a record and gives no access (D-SM-3), so a shared one
#: never matches. RLS binds the tenant too.
_MAIL_SQL = (
    "SELECT em.id::text AS id, em.account_id::text AS account_id, em.subject, "
    "em.from_address, em.received_at FROM email_messages em "
    "JOIN email_accounts ea ON ea.id = em.account_id "
    "WHERE em.id = CAST(:id AS uuid) AND lower(ea.user_id) = lower(:m) "
    "AND ea.shared_since IS NULL "
    "AND em.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
)


#: True for a one-time rule (``email_app_master_plan.md`` §27.3).
_ONCE_SQL = "SELECT one_time FROM email_rules WHERE id = CAST(:r AS uuid)"


class CannotNotify(RuntimeError):
    """No push was planned. The text is for the History of the rule."""


def _now() -> datetime:
    """The clock of a plan. A test freezes it."""
    return datetime.now(UTC)


def dedupe_key(message_id: Any, rule_id: Any) -> str:
    return f"{KEY_PREFIX}{message_id}:{rule_id}"


def is_mail(key: str) -> bool:
    """True for the outbox key of a mail push."""
    return key.startswith(KEY_PREFIX)


#: True when a push must not ring: it waited for the morning, and its rule was
#: deleted or its mail is in the trash now. A rule that moves the mail there
#: itself still rings. A push that did not wait goes at once.
_DROPPED_SQL = (
    "SELECT EXISTS (SELECT 1 FROM reach_outbox o JOIN email_messages em "
    "ON em.id = CAST(:id AS uuid) WHERE o.dedupe_key = :k AND o.not_before IS NOT NULL "
    "AND (lower(em.folder) IN ('trash', 'deleteditems', 'junk', 'spam') AND NOT EXISTS ("
    "SELECT 1 FROM email_actions a WHERE a.rule_id = CAST(:r AS uuid) "
    "AND a.type IN ('TRASH', 'MARK_SPAM', 'MOVE_FOLDER')) "
    "OR NOT EXISTS (SELECT 1 FROM email_rules r WHERE r.id = CAST(:r AS uuid))) "
    "AND o.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid))"
)


def parse_key(key: str) -> str | None:
    """The message id of a mail push key, or None."""
    parts = key.split(":")
    if len(parts) != 3 or not is_mail(key):
        return None
    try:
        return str(uuid.UUID(parts[1]))
    except ValueError:
        return None


async def status(org: str | None, member: str | None) -> tuple[bool, bool]:
    """``(available, device)``: push may go to *member*, and the member has a
    device that takes it. The device is read only when push is available."""
    from gateway.push import store
    from gateway.reach import push_channel

    email = str(member or "").strip().lower()
    if not org or not email or not push_channel.push_on():
        return False, False
    return True, bool(await store.devices(org, email))


async def own_mailbox(org: str | None, member: str | None, account_id: str) -> bool:
    """True when *account_id* is the member's own mailbox, as :data:`_MAIL_SQL`
    asks. A rule of any other mailbox can never ring them, so none is offered."""
    email = str(member or "").strip().lower()
    if not org or not email:
        return False
    async with tenant_session(org) as db:
        return (await db.execute(text(
            "SELECT 1 FROM email_accounts WHERE id::text = lower(:a) "
            "AND lower(user_id) = :m AND shared_since IS NULL"
        ), {"a": account_id, "m": email})).scalar() is not None


async def plan(org: str, member: str, *, message_id: str, rule_id: str) -> str | None:
    """Plan the push of one mail for the owner of its mailbox. Answers the
    outbox id, or None when this rule already told the member about this mail.
    Raises :class:`CannotNotify` with the reason when no push can go."""
    from gateway.reach import push_channel
    from gateway.reminders.loop import member_day

    email = str(member or "").strip().lower()
    available, device = await status(org, email)
    if not available:
        raise CannotNotify(OFF)
    if not device:
        raise CannotNotify(NO_DEVICE)
    at = _now()
    async with tenant_session(org) as db:
        day, mine = await member_day(db, email), await settings.read(db, email)
        if not mine.app("needs_reply"):
            raise CannotNotify(TURNED_OFF)
        waits = None
        if push_channel.quiet_blocks(KIND, day, at, mine):
            if not (await db.execute(text(_ONCE_SQL), {"r": rule_id})).scalar():
                raise CannotNotify(QUIET)
            # A one-time rule rings once, so its push waits for the morning.
            waits = mine.quiet_ends(day, at) or day.at(
                day.feed_day(at) + timedelta(days=1), day.start_hour)
        mail = (await db.execute(text(_MAIL_SQL), {"id": message_id, "m": email})).first()
        if mail is None:
            raise CannotNotify(NOT_YOURS)
        if _is_old(mail.received_at, at):
            raise CannotNotify(OLD)
        key, local = dedupe_key(message_id, rule_id), day.feed_day(waits or at)
        if await outbox.mail_pushes_taken(db, email, local_date=local, key=key) >= DAILY_CAP:
            raise CannotNotify(CAPPED)
        return await outbox.plan_push(
            db, email, kind=KIND, signal_ids=[f"email:{message_id}"],
            key=key, body=BODY, local_date=local, not_before=waits)


def _is_old(received: Any, at: datetime) -> bool:
    """True when the mail arrived longer ago than a push lives. A mail with no
    time is never old."""
    if not isinstance(received, datetime):
        return False
    if received.tzinfo is None:
        received = received.replace(tzinfo=UTC)
    return (at - received).total_seconds() > push_message.INTERRUPT_TTL_S


def _sender(value: Any) -> str:
    """The name of the sender, or the address."""
    if isinstance(value, dict):
        return str(value.get("name") or value.get("email") or value.get("address") or "")
    return str(value or "")


async def read_facts(db: Any, row: outbox.PushRow) -> Any:
    """The claim read of one mail push. The caller checked the TTL, the quiet
    hours and the cap. Answers ``push_channel.Facts``."""
    from gateway.reach import push_channel
    from gateway.reach.push_channel import Facts, reader_of
    from gateway.routes.shell.needs import _email_href

    mid = parse_key(row.key)
    if mid is None:
        return Facts("bad_key")
    org = current_tenant()
    if not push_channel.push_on():
        return Facts("off")
    mail = (await db.execute(text(_MAIL_SQL), {"id": mid, "m": row.member})).first()
    if mail is None or (await db.execute(text(_DROPPED_SQL), {
            "r": row.key.split(":")[2], "id": mid, "k": row.key})).scalar():
        return Facts("gone")
    org_name, hide = await reader_of(db, row.member)
    message = push_message.build_mail(
        message_id=mail.id, url=_email_href(mail.id, mail.account_id),
        sender=_sender(mail.from_address), subject=mail.subject,
        org_name=org_name, hide_details=hide, org_id=org)
    return Facts(None, org_name=org_name, hide=hide, message=message)
