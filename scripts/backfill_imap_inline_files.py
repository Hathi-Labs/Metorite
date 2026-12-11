#!/usr/bin/env python3
"""Add the inline files of IMAP mail that is stored already (task 6040).

The import lists an inline file since task 6040. A mail from before has no
row for one, and no sync reads it again. This script reads each mail of ONE
mailbox once more, newest first, and adds the rows of its inline files.

It calls no model, changes no mail, and leaves each mail unread. It is a dry
run unless you pass ``--apply``. Spec: ``email_app_master_plan.md`` §10.4.12.

The bounds: one mailbox, ``--days`` back, at most ``--max-mails`` mails, a
pause after each one, and a stop after 5 faults in a row, with exit 1. A mail
that moved is no fault. A mail whose Message-ID is not the stored one is left alone, because
a UID can name another mail. The last line says how to go on, and it skips no
mail that had a fault at the end.

    uv run python scripts/backfill_imap_inline_files.py --org <uuid> --account <uuid>
    uv run python scripts/backfill_imap_inline_files.py --org <uuid> --account <uuid> --apply

It prints counts only. Report them in the same message as the run (CLAUDE.md
§3a rule 2). Fence: ``test_email_imap_files.py`` (``TestTheBackfill``, R8).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

#: The faults in a row after which the run stops.
MAX_FAULTS = 5

_FLAG_SQL = (
    "UPDATE email_messages SET has_attachments = true"
    " WHERE id = CAST(:id AS uuid) AND has_attachments IS DISTINCT FROM true")


def _rows_sql() -> str:
    from gateway.routes.email.core import _STORED_MESSAGE_ID_EXPR

    return (
        f"SELECT id, provider_message_id, received_at, {_STORED_MESSAGE_ID_EXPR} AS message_id"
        " FROM email_messages"
        " WHERE account_id = CAST(:account AS uuid)"
        " AND received_at > now() - make_interval(days => :days)"
        " AND received_at < CAST(:before AS timestamptz)"
        " AND EXISTS (SELECT 1 FROM email_accounts ea"
        "  WHERE ea.id = email_messages.account_id AND ea.provider = 'imap')"
        " AND NOT EXISTS (SELECT 1 FROM email_attachments a"
        "  WHERE a.message_id = email_messages.id AND a.provider_part_id LIKE 'i%')"
        " ORDER BY received_at DESC, id LIMIT :mails")


async def run(
    org: str, account: str, *, days: int, mails: int, before: datetime, apply: bool,
    pause_s: float = 0.0,
) -> dict[str, Any]:
    """The counts of one run. ``next`` is the date that the next run goes on
    before, or None when no mail is left. ``stopped`` is true when the faults
    stopped the run, and ``first_fault`` is the date of the newest mail that had
    one."""
    from email_ingestion.providers.imap import _message_id_key
    from gateway.db import tenant_session
    from gateway.routes.email.core import _provider_for_account_any
    from gateway.routes.email.transport.messages import _insert_attachments
    from sqlalchemy import text

    got: dict[str, Any] = {
        "read": 0, "with_files": 0, "files": 0, "other_mail": 0, "moved": 0, "faults": 0,
        "next": None, "stopped": False, "first_fault": None}
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_rows_sql()), {
            "account": account, "days": days, "before": before, "mails": mails})).fetchall()
        if not rows:
            return got
        provider, _store, _owner = await _provider_for_account_any(db, account)
    faults: list[datetime] = []  # the dates of the faults in a row
    try:
        if not await provider.authenticate():
            raise SystemExit("The sign-in of this mailbox failed. Nothing ran.")
        for row in rows:
            try:
                mail = await provider.get_message(row.provider_message_id)
            except ValueError:  # the provider holds no mail at this id now
                got["moved"] += 1
                faults.clear()
                continue
            except Exception as exc:
                got["faults"] += 1
                faults.append(row.received_at)
                got["first_fault"] = got["first_fault"] or row.received_at
                print(f"fault: {type(exc).__name__}", flush=True)
                if len(faults) >= MAX_FAULTS:
                    got["stopped"] = True
                    break
                continue
            faults.clear()
            got["read"] += 1
            key = _message_id_key(mail.internet_message_id)
            if not key or key != _message_id_key(row.message_id):
                got["other_mail"] += 1
                continue
            files = [a for a in mail.attachments if str(a.provider_part_id).startswith("i")]
            if files:
                got["with_files"] += 1
                got["files"] += len(files)
            if files and apply:
                async with tenant_session(org) as db:
                    # Each file of the mail, so that an attachment finds its own
                    # old row first. An old row has no part id, and an inline
                    # file of the same name and size would take it.
                    await _insert_attachments(db, str(row.id), mail.attachments)
                    await db.execute(text(_FLAG_SQL), {"id": str(row.id)})
            await asyncio.sleep(pause_s)
        # The rows come newest first. A microsecond more takes each mail of the
        # same second again, and a mail that is done costs nothing.
        if faults:
            got["next"] = faults[0] + timedelta(microseconds=1)
        elif len(rows) >= mails:
            got["next"] = rows[-1].received_at + timedelta(microseconds=1)
    finally:
        await provider.close_open_connection()
    return got


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="the organization id")
    ap.add_argument("--account", required=True, help="the id of one IMAP mailbox")
    ap.add_argument("--days", type=int, default=100, help="how far back, 1 to 400")
    ap.add_argument("--max-mails", type=int, default=300, help="10 to 5000")
    ap.add_argument("--before", default="", help="only mail before this ISO date")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds after each mail")
    ap.add_argument("--apply", action="store_true", help="write the rows")
    args = ap.parse_args(argv)
    if not (1 <= args.days <= 400 and 10 <= args.max_mails <= 5000):
        print("--days must be 1 to 400, and --max-mails 10 to 5000.")
        return 2
    before = datetime.fromisoformat(args.before) if args.before else datetime.now(UTC)
    if before.tzinfo is None:
        before = before.replace(tzinfo=UTC)
    got = asyncio.run(run(
        args.org, args.account, days=args.days, mails=args.max_mails, before=before,
        apply=args.apply, pause_s=args.pause))
    after, stopped, fault = got.pop("next"), got.pop("stopped"), got.pop("first_fault")
    print(("applied: " if args.apply else "dry run: ")
          + " ".join(f"{k}={v}" for k, v in got.items()))
    if stopped:
        print(f"Stopped after {MAX_FAULTS} faults in a row. The mail server may be down.")
    elif fault is not None:
        print(f"To read the mails that had a fault: --before "
              f"{(fault + timedelta(microseconds=1)).isoformat()}")
    if after is not None:
        print(f"next: --before {after.isoformat()}")
    return 1 if stopped else 0


if __name__ == "__main__":
    sys.exit(main())
