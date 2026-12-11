#!/usr/bin/env python3
"""Add the inline files of IMAP mail that is stored already (task 6040).

The import lists an inline file since task 6040. A mail from before has no
row for one. The sync adds them by itself (``transport/imap_inline_files``).
This script does it at once for ONE mailbox, newest first, with the same scan.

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

#: The counts that the last line prints.
_COUNTS = ("read", "with_files", "files", "other_mail", "moved", "no_file", "too_large",
           "faults")


async def run(
    org: str, account: str, *, days: int, mails: int, before: datetime, apply: bool,
    pause_s: float = 0.0,
) -> dict[str, Any]:
    """The counts of one run. ``next`` is the date that the next run goes on
    before, or None when no mail is left. ``stopped`` is true when the faults
    stopped the run, and ``first_fault`` is the date of the newest mail that had
    one. The sync runs the same scan (``transport/imap_inline_files``)."""
    from gateway.routes.email.transport import imap_inline_files as files

    try:
        got = await files.scan(
            org, account, files.Place(before, files.START.id), days=days, mails=mails,
            apply=apply, max_faults=MAX_FAULTS, pause_s=pause_s)
    except files.SignInFailed:
        raise SystemExit("The sign-in of this mailbox failed. Nothing ran.") from None
    # A microsecond more takes each mail of the same second again, and a mail
    # that is done costs little.
    at = got.last_faults or (None if got.done else got.place.at)
    return {**{name: got.counts[name] for name in _COUNTS},
            "next": at and at + timedelta(microseconds=1),
            "stopped": got.stopped, "first_fault": got.first_fault}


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
