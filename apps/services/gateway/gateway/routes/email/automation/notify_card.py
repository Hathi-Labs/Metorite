"""Automation · the mails that the owner must know about (WN-5 PR 2, Metorite 7156).

Spec: ``email_app_master_plan.md`` §28.9. The one read behind the My Day kind
``email_notify`` (``routes/shell/feed.py`` ``_email_notify``). ``notify_flag``
asks the question and stores the answer. This module reads the answer back, and
writes nothing. Not a route: the feed calls it after its own ``feature:email``
check, and only while ``email.notify`` is ``on`` for the organization.

**The access is checked at the read, in the same statement.** The mailbox is
the member's own (``mailbox_access.private_predicate``), so a mailbox that
became shared after the answer gives no row, and so does a mailbox of another
member. The statement names the bound tenant beside RLS (R5). A mailbox that
the member keeps separate stays out, as in the other mail cards (D-EM-30).

**The card closes by the state of the mail** (:data:`_OPEN_SQL`). Nothing
stores "closed", so no job and no write can miss it.

**The cost.** One statement for all the mailboxes of the member. It walks
``idx_email_messages_unread``: the unread mails of one mailbox, over the last
:data:`MAX_AGE` only. The size of the mailbox does not matter.

Fences: ``tests/unit/test_email_notify_card.py`` and
``tests/unit/test_email_notify_card_r8.py``.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from gateway.routes.email.automation.identity import _member_mailboxes_from
from gateway.routes.email.core import IN_ALL_INBOXES_SQL, _bound_org, _tenant_session
from gateway.routes.email.mailbox_access import private_predicate
from sqlalchemy import text

#: The answers that give a card. ``none`` gives nothing.
CARD_ANSWERS: tuple[str, ...] = ("now", "brief")

#: How long a card lives. ``brief`` means "today", so a day is enough. A mail
#: that is older is in the inbox still, and it is no notice.
MAX_AGE = timedelta(hours=24)

#: The tests of an open notice, over the mail ``em``. Each one closes the card.
#:
#: 1. The mail is read, or it left the inbox.
#: 2. The conversation is snoozed. It comes back when the snooze ends.
#: 3. The thread is DONE.
#: 4. The owner's side sent a later message. A sent copy counts for an alias
#:    too. A draft is no message, and neither is a row in the trash. A discard
#:    moves a draft there, and the sync of Outlook can store it as a new row
#:    with no ``draft_kind``. So ``replyzero._draft_sql`` is too narrow here.
#: 5. The mail came, and was asked about, inside ``MAX_AGE``. The ask time
#:    bounds a mail whose own date is in the future.
#: 6. The cold check labelled the sender after the answer.
_OPEN_SQL = (
    "em.is_read = false AND LOWER(COALESCE(em.folder, '')) = 'inbox' "
    "AND (em.snoozed_until IS NULL OR em.snoozed_until <= :now) "
    "AND em.received_at > :since AND em.notify_asked_at > :since "
    "AND NOT EXISTS (SELECT 1 FROM email_thread_status ts "
    "WHERE ts.account_id = em.account_id AND ts.thread_id = em.thread_id "
    "AND ts.status = 'DONE') "
    "AND NOT EXISTS (SELECT 1 FROM email_messages own "
    "WHERE own.account_id = em.account_id AND own.thread_id = em.thread_id "
    "AND own.received_at > em.received_at "
    "AND LOWER(COALESCE(own.folder, '')) NOT IN ('drafts', 'draft', 'trash') "
    "AND (LOWER(COALESCE(own.folder, '')) = 'sent' "
    "OR LOWER(own.from_address->>'email') IN "
    f"(SELECT LOWER(o.email_address) {_member_mailboxes_from('em.account_id')}))) "
    "AND NOT EXISTS (SELECT 1 FROM email_cold_senders c "
    "WHERE c.account_id = em.account_id "
    "AND LOWER(c.from_email) = LOWER(em.from_address->>'email') "
    "AND c.status = 'AI_LABELED_COLD')"
)


def _notices_sql() -> str:
    """One row for each thread, its newest open notice. ``now`` comes first, so
    the limit never cuts it for a ``brief``."""
    return (
        "SELECT * FROM (SELECT DISTINCT ON (em.account_id, COALESCE(em.thread_id, em.id::text)) "
        "em.id::text AS message_id, em.account_id::text AS account_id, "
        "COALESCE(em.thread_id, em.id::text) AS thread_id, em.subject, "
        "COALESCE(NULLIF(em.from_address->>'name', ''), em.from_address->>'email') AS who, "
        "em.received_at, em.notify_asked_at AS asked_at, "
        "em.notify_answer AS answer, em.notify_reason AS reason "
        "FROM email_accounts ea JOIN email_messages em ON em.account_id = ea.id "
        f"WHERE {private_predicate('ea')} AND ea.organization_id = {_bound_org()} "
        f"AND ea.{IN_ALL_INBOXES_SQL} "
        f"AND em.notify_answer IN ({', '.join(repr(a) for a in CARD_ANSWERS)}) "
        f"AND {_OPEN_SQL} "
        "ORDER BY em.account_id, COALESCE(em.thread_id, em.id::text), "
        "em.received_at DESC NULLS LAST, em.id DESC) found "
        "ORDER BY (answer = 'now') DESC, received_at DESC NULLS LAST, message_id LIMIT :lim"
    )


async def open_notices(user: Any, limit: int, *, now: datetime) -> list[dict[str, Any]]:
    """The open notices of the member's own mailboxes, at most *limit*, ``now``
    before ``brief`` and the newest first. It raises on a database error, so
    the caller can tell a failed read from an empty one."""
    async with _tenant_session() as db:
        rows = (await db.execute(text(_notices_sql()), {
            "uid": user.email or "anonymous", "now": now, "since": now - MAX_AGE,
            "lim": limit,
        })).fetchall()
    return [dict(r._mapping) for r in rows]
