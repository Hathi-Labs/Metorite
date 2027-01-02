"""The web push of an interrupt bell row (PUSH-ASK, task 4960).

Owner ask, 2026-12-02. Spec: ``calendar_events_reminders.md`` §10.5.

An agent question, a decision, an assignment and a mention each make a bell
row (``routes/projects/notifications.notify``). Their card kinds class as
``interrupt`` (``reach/classes.py``), but the interrupt channel of the Reach
loop is WhatsApp only. So before this module no web push went for them.

**Two steps, as a reminder push has.**

* :func:`plan_bell_push` — ``notify`` calls it for each bell row it writes, on
  the caller's own session, in the caller's transaction. It writes ONE planned
  ``web_push`` row through ``outbox.plan_push``. It opens no session and sends
  nothing. A failure runs in a SAVEPOINT, logs, and plans nothing: the bell
  row and the write that caused it stand.
* :func:`read_facts` — the claim of ``push_channel._send_one`` calls it, after
  ``push_channel._held_back`` passed. It reads the bell row and the task again
  on the claim's own session, and builds the message with the RE-9a builder
  (``push_message.build_interrupt``). There is no second send path:
  ``send_planned``, ``claim_push``, ``finish_push`` and ``push.sender`` carry
  the row. The send phase of the reminder tick sends it, so the push goes
  within one tick (60 s) of the bell row.

**Which bell kinds** (:data:`PUSHED`). A bell kind sends a push when its card
kind classes as ``interrupt`` in ``classes.REACH_CLASS``. The map
:data:`CARD_KIND` names the card kind of each bell kind. ``comment`` and
``nudge`` class lower, so they send nothing.

**One push for each bell row.** The key is ``interrupt:<pm_notifications
id>``, under the UNIQUE of ``(organization_id, dedupe_key)``, and
``plan_push`` inserts with ``ON CONFLICT DO NOTHING``. One question to two
members is two bell rows, and so two pushes. ``push.sender`` sends one row to
each device of the member.

**The class rules.** The outbox kind is ``interrupt``
(``push_message.INTERRUPT``). It is no ``urgent`` kind, so a plan in the
member's quiet hours writes no row, and a row that reaches the send in quiet
hours ends ``skipped`` with ``quiet``. The cap is the interrupt cap,
``reach.flags.daily_cap()``, on the local date of the plan
(``push_channel.cap_of``). The TTL is ``push_message.INTERRUPT_TTL_S``.

**What the send reads again.** A bell row that is gone, or read (the member
saw it, or the question closed and ``mark_rows_read`` marked it), sends
nothing. A member who no longer opens the task (``notifications.deliverable``,
the one predicate) gets no push, so a title never leaks.

**The gate.** ``push_channel.push_on()`` (``WEB_PUSH_ENABLED`` and
``CALENDAR_REMINDERS``, because the reminder tick sends the row) and
``push.flags.interrupts_allowed`` (``PUSH_INTERRUPTS_ORGS``, default empty) at
the plan and again at the send. With the flag off, nothing here runs a
statement.

**Tenancy (R5).** The org is the bound tenant of the caller's session
(``current_tenant``). The member is the bell row's recipient, which ``notify``
took from the task's audience, never from request input.

**The outbox holds no title.** ``body`` is the fixed text :data:`BODY`.

Fences: ``tests/unit/test_interrupt_push.py`` (the flag-off path and the pure
rules) and ``tests/unit/test_interrupt_push_r8.py`` (a real Postgres, FORCE
RLS, two orgs, a frozen clock).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from acb_common import get_logger
from acb_common.db import current_tenant
from sqlalchemy import text

from gateway.reach import classes, outbox, push_message, settings

_log = get_logger("reach.interrupt_push")

KIND = push_message.INTERRUPT
#: The fixed outbox body. No title goes in the outbox.
BODY = KIND

#: The card kind of ``classes.REACH_CLASS`` for each bell kind that can
#: interrupt. ``notification`` classes by its reason (``assigned`` and
#: ``mention`` interrupt).
CARD_KIND: dict[str, str] = {
    "agent_question": "agent_questions",
    "decision": "decision",
    "assigned": "notification",
    "mention": "notification",
}


def bell_class(bell_kind: str) -> str:
    """The reach class of a bell row of *bell_kind*, read from
    ``classes.reach_class``. A kind with no card kind is ``none``."""
    card = CARD_KIND.get(bell_kind)
    if card is None:
        return "none"
    facts = {"notification": bell_kind} if card == "notification" else {}
    return classes.reach_class({"kind": card, "facts": facts})


#: The bell kinds that send a web push: each one whose class is ``interrupt``.
PUSHED: frozenset[str] = frozenset(k for k in CARD_KIND if bell_class(k) == "interrupt")

#: The bell row and its task, for the member of the claimed row, in the bound
#: tenant. RLS binds it too.
_BELL_SQL = (
    "SELECT n.kind, n.task_id::text AS task_id, n.read_at, t.title "
    "FROM pm_notifications n JOIN pm_tasks t ON t.id = n.task_id "
    "WHERE n.id = CAST(:id AS uuid) AND lower(n.recipient) = lower(:m) "
    "AND n.organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)"
)


def _now() -> datetime:
    """The clock of a plan. A test freezes it."""
    return datetime.now(UTC)


def dedupe_key(notification_id: Any) -> str:
    """``interrupt:<pm_notifications id>``: one push for each bell row."""
    return f"interrupt:{notification_id}"


def parse_key(key: str) -> str | None:
    """The bell row id of a push key, or None."""
    parts = key.split(":")
    if len(parts) != 2 or parts[0] != "interrupt":
        return None
    try:
        return str(uuid.UUID(parts[1]))
    except ValueError:
        return None


def push_allowed(organization_id: str | None) -> bool:
    """The gate of both steps: push on, and ``PUSH_INTERRUPTS_ORGS`` holds the
    org. The flag comes first, so an org that is off reads no other switch."""
    from gateway.push import flags as push_flags
    from gateway.reach import push_channel

    return push_flags.interrupts_allowed(organization_id) and push_channel.push_on()


async def plan_bell_push(db: Any, *, member: str, bell_kind: str, notification_id: Any,
                         now: datetime | None = None) -> str | None:
    """Plan one web push of one bell row, on *db*, the caller's session of the
    bound tenant, in its transaction. Answers the outbox id, or None when
    nothing was planned: the kind does not interrupt, the gate is shut, the
    member is in quiet hours or turned the group off (WN-2), the row already has
    its push, or a fault."""
    if bell_kind not in PUSHED or not member or not notification_id:
        return None
    if not push_allowed(current_tenant()):
        return None
    from gateway.reach import push_channel
    from gateway.reminders.loop import member_day

    at = now or _now()
    try:
        async with db.begin_nested():
            day, mine = await member_day(db, member), await settings.read(db, member)
            if not mine.app(CARD_KIND[bell_kind]):
                _log.info("reach.interrupt_push.turned_off", kind=bell_kind)
                return None
            if push_channel.quiet_blocks(KIND, day, at, mine):
                _log.info("reach.interrupt_push.quiet", kind=bell_kind)
                return None
            return await outbox.plan_push(
                db, member, kind=KIND, signal_ids=[f"notifications:{notification_id}"],
                key=dedupe_key(notification_id), body=BODY, local_date=day.feed_day(at))
    except Exception as exc:  # the bell row and its write stand
        _log.warning("reach.interrupt_push.plan_failed", kind=bell_kind,
                     error=type(exc).__name__)
        return None


async def read_facts(db: Any, row: outbox.PushRow, now: datetime,
                     mine: settings.Settings = settings.DEFAULT) -> Any:
    """The claim read of one interrupt row, on the claim's own session. The
    caller checked the TTL, the quiet hours and the cap. Answers
    ``push_channel.Facts`` with the built message, or with a skip reason."""
    from gateway.push import flags as push_flags
    from gateway.reach.push_channel import Facts, reader_of
    from gateway.routes.projects.notifications import deliverable

    nid = parse_key(row.key)
    if nid is None:
        return Facts("bad_key")
    if not push_flags.interrupts_allowed(current_tenant()):
        return Facts("off")
    bell = (await db.execute(text(_BELL_SQL), {"id": nid, "m": row.member})).first()
    if bell is None:
        return Facts("gone")
    if bell.read_at is not None:
        return Facts("closed")
    if bell.kind not in PUSHED:
        return Facts("unknown_kind")
    if not mine.app(CARD_KIND[bell.kind]):
        return Facts("turned_off")
    if not await deliverable(db, [row.member], bell.task_id):
        return Facts("hidden")
    org_name, hide = await reader_of(db, row.member)
    message = push_message.build_interrupt(
        bell.kind, notification_id=nid, task_id=bell.task_id, task_title=bell.title,
        org_name=org_name, hide_details=hide, org_id=current_tenant())
    return Facts(None, org_name=org_name, hide=hide, message=message)
