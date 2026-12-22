"""The parts of the email needs read and its card as they were BEFORE APR-3.

APR-3 (task 6426, ``email_app_master_plan.md`` §26.4) gave four parts a
path for the approval mark. With ``EMAIL_APPROVAL_ASK_ORGS`` off, ``GET
/shell/feed`` and ``GET /shell/needs`` must give the answer of before, byte
for byte (§26.7 APR-3 item 4). So these copies are the base code of
``d05ad6b0a1``, and the fences run the builders once with them and once
with the code of today:

* ``test_email_digest.py::TestTheApprovalReadIsDark`` compares the statement,
  the parameters and the rows of :func:`old_needs_reply_threads`.
* ``test_shell_feed.py::TestTheApprovalMarkIsDark`` compares the feed and
  the needs answers, with :func:`old_email`, :func:`old_thread_signal`,
  :func:`old_why` and :func:`old_weight` in place.

Each name that the old code read from its module is read from that module
here, at the call, so a test can patch it in one place. Do not edit the
bodies: they are the record of what main gave. :func:`old_why` keeps only
the ``needs_reply`` branch of before. APR-3 changed no other branch, so each
other kind goes to the ``why`` of today.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from acb_auth.roles import UserContext
from gateway.routes.email import digest as d
from gateway.routes.shell import feed as f
from gateway.routes.shell import feed_rank as fr
from gateway.routes.shell import needs as n


async def old_needs_reply_threads(
    user: UserContext, account_id: str, limit: int,
) -> list[dict[str, Any]]:
    async with d._tenant_session() as db:
        await d._assert_account_owner(db, account_id, user.email or "anonymous", level="read")
        return await d._digest_thread_list(
            db, account_id, "NEEDS_REPLY", limit, with_time=True)


async def old_email(user: UserContext) -> n.Found:
    from gateway.routes.email.digest import needs_reply_count, needs_reply_threads
    from gateway.routes.email.transport.accounts import feed_mailboxes

    # The light read: the ids and the pool flag, and no unread count.
    accounts = await feed_mailboxes(user)
    out: list[n.Item] = []
    #: The last message of each thread, by row id: the state fingerprint
    #: reads it (``my_day_feed.md`` §6.8 item 1).
    last_message: dict[str, str] = {}
    asked = failed = 0
    total = 0
    capped = False
    for row in accounts:
        if not n._in_all_inboxes(row):
            continue  # D-EM-30, see the module note
        account_id = str(row["id"])
        asked += 1
        try:
            threads = await asyncio.wait_for(
                needs_reply_threads(user, account_id, n.PER_APP), n.MAILBOX_TIMEOUT_S,
            )
        except Exception as exc:
            # This mailbox only. The type only, for the reason in shell_needs.
            failed += 1
            n.logger.warning(
                "shell.needs mailbox failed",
                extra={"provider": "email", "error": type(exc).__name__},
            )
            continue
        shown = [t for t in threads if t.get("message_id")]
        if len(threads) >= n.PER_APP:
            # The list reached the cap. The digest's own count says the real
            # number, through one indexed COUNT on this mailbox.
            try:
                total += max(len(shown), await asyncio.wait_for(
                    needs_reply_count(user, account_id), n.MAILBOX_TIMEOUT_S,
                ))
            except Exception as exc:
                capped = True
                total += len(shown)
                n.logger.warning(
                    "shell.needs mailbox count failed",
                    extra={"provider": "email", "error": type(exc).__name__},
                )
        else:
            total += len(shown)
        for thread in threads:
            if not thread.get("message_id"):
                continue  # nothing to open
            who = thread.get("who") or ""
            last_message[f"email:{account_id}:{thread['thread_id']}"] = str(
                thread["message_id"])
            out.append(n._item(
                id=f"email:{account_id}:{thread['thread_id']}", app="email",
                kind="needs_reply", title=thread.get("subject") or "(no subject)",
                detail=f"From {who}" if who else None,
                href=n._email_href(str(thread["message_id"]), account_id),
                at=thread.get("last_message_at"),
            ))
    if asked and failed == asked:
        raise RuntimeError("every mailbox failed")
    rows = n._sort(out)[:n.PER_APP]

    def signals() -> list[n.Signal]:
        return [old_thread_signal(row, last_message.get(row["id"])) for row in rows]

    # A mailbox that failed costs its rows, so the total can only be a floor.
    return n.Found(rows, max(total, len(rows)), capped=capped or failed > 0,
                   signals=signals)


def old_thread_signal(row: n.Item, message_id: str | None = None) -> n.Signal:
    _, account_id, thread_id = row["id"].split(":", 2)
    detail = row.get("detail") or ""
    who = detail[len("From "):] if detail.startswith("From ") else None
    return n.Signal(
        signal_id=row["id"], app="email", kind="needs_reply",
        entity={"type": "thread", "id": thread_id, "label": row["title"]},
        title=row["title"],
        facts={"who": who, "waiting_since": row.get("at"), "account": account_id,
               "message_id": message_id},
        href=row["href"], acts=(n.link("open-thread", "Open thread", row["href"]),),
        at=row.get("at"),
    )


def old_why(kind: str, facts: dict[str, Any], at: Any, now: datetime, tz: ZoneInfo,
            today: date, *, today_why: Any) -> tuple[str, str]:
    """The ``needs_reply`` branch of before. Each other kind goes to
    *today_why*, the ``feed.why`` of today, which APR-3 did not change."""
    if kind == "needs_reply":
        if f._instant(at) is None:
            return "waiting", "It waits for your reply."
        return "asked", f"Asked {f._when(at, tz, today)} at {f._clock(at, tz)}."
    return today_why(kind, facts, at, now, tz, today)


def old_weight(facts: dict[str, Any], kinds: Iterable[str] = ()) -> int:
    cell = facts.get("priority")
    level = fr.LEVEL_BY_CELL[cell] * fr.WEIGHT_STEP if cell in fr.CELL_META else 0
    return level + (fr.PROMISE_WEIGHT if "promise_due" in kinds else 0)
