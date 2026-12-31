#!/usr/bin/env python3
"""Join the stored IMAP mail of one org into its conversations (task 5648).

Spec: ``project-docs/specs/email_app_master_plan.md`` §25.3, D-EM-76. The
IMAP parse gave each mail its own Message-ID as its thread, so a reply never
joined its parent. New mail takes the thread of its conversation when
``EMAIL_IMAP_THREADING_ORGS`` lists the org. This script repairs the mail that
is already stored.

For each IMAP mailbox of the org, in two steps:

1. **Read the headers.** It reads ``Message-ID``, ``In-Reply-To`` and
   ``References`` of each stored mail with ``thread_refs`` NULL, with
   ``BODY.PEEK``, so each mail stays unread. It writes ``thread_refs``. A mail
   whose answer is missing or names another Message-ID gets an empty array.
   ``--max-mails`` bounds one run, and a second run goes on at the next NULL
   row. No database session is open during an IMAP call.
2. **Join the threads.** When a mailbox has no NULL row left, it joins each
   mail to its references and moves each row whose thread changes, with the
   status row, the AI draft, the assignment and the task origins (§25.4).
   When two old threads join, the newest side row moves, and each other one
   is deleted. ``--backup`` keeps a copy of each deleted row. The dry run
   counts them (``side_rows_deleted``).

Run it a second time after the first ``--apply``. Mail that the sync stored
during the run took the thread of before, and the second run joins it.

What it never does: it runs no rule, it calls no model, it writes no label at
the server, and it prints no address and no subject. It refuses an org that
``EMAIL_IMAP_THREADING_ORGS`` does not list, because a re-sync with the flag
off writes the threads of before back. The flag is one-way after this job.

The default is a dry run. It reads nothing from the server and keeps
nothing: it writes the join in a savepoint and rolls it back, so it holds the
row locks of a mailbox for a few seconds. It prints what a run would read and, for a mailbox with every header
read, what the join would move::

    uv run python scripts/rethread_imap_mail.py --org <uuid>
    uv run python scripts/rethread_imap_mail.py --org <uuid> --apply --backup rethread.jsonl
    uv run python scripts/rethread_imap_mail.py --org <uuid> --apply --backup rethread.jsonl --max-mails 20000

Run it on the box with ``DATABASE_URL`` of the tenant database. A second run
with no new mail changes nothing. Report the counts in the same message as the
run (CLAUDE.md §3a rule 2).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
from typing import Any

_MAILBOXES = """
SELECT a.id FROM email_accounts a
 WHERE a.provider = 'imap'
 ORDER BY a.created_at, a.id
"""

#: The mails per IMAP FETCH.
BATCH = 200


class MailboxUnreachable(Exception):
    """One mailbox cannot be read now. The run skips it and goes on."""


async def _fetch(org: str, aid: str, pids: list[str]) -> dict[str, Any]:
    """The headers of *pids*, with no database session open in the call."""
    from acb_common.db import tenant_session
    from gateway.routes.email.core import _provider_for_account_any

    async with tenant_session(org) as db:
        provider, _store, _addr = await _provider_for_account_any(db, aid)
    try:
        if await provider.authenticate() is False:
            raise MailboxUnreachable("the IMAP login was refused")
        return await provider.fetch_thread_headers(pids)
    finally:
        close = getattr(provider, "close_open_connection", None)
        if close is not None:
            await close()


async def run_mailbox(org: str, aid: str, *, apply: bool, max_mails: int,
                      fetch: Any = _fetch, keep: Any = None) -> dict[str, Any]:
    """Read the headers of up to *max_mails* mails of one mailbox, then join
    its threads when no NULL row is left. *fetch* is the header read, so a
    test can stand in for the server."""
    from acb_common.db import acting_as, tenant_session
    from email_ingestion import imap_threads

    out: dict[str, Any] = {"read": 0, "with_refs": 0, "no_answer": 0}
    async with tenant_session(org) as db:
        out["unread"] = await imap_threads.count_unread(db, aid)
    while apply and out["read"] < max_mails:
        async with tenant_session(org) as db:
            batch = await imap_threads.unread_batch(
                db, aid, min(BATCH, max_mails - out["read"]))
        if not batch:
            break
        got = await fetch(org, aid, [pid for pid, _ in batch])
        async with tenant_session(org) as db:
            refs, missing = await imap_threads.store_refs(db, aid, batch, got)
        out["with_refs"] += refs
        out["no_answer"] += missing
        out["read"] += len(batch)
    async with acting_as("system:email"), tenant_session(org) as db:
        out["unread_after"] = await imap_threads.count_unread(db, aid)
        if out["unread_after"]:
            out["join"] = "waits for the headers"
        else:
            out.update(await imap_threads.join_threads(
                db, aid, apply=apply, keep=keep))
            out["join"] = "done" if apply else "planned"
    return out


class BackupWriteError(OSError):
    """The copy of the deleted side rows could not be written. The join of
    that mailbox rolls back, and the whole run stops: every other mailbox
    would write to the same file (task 5648, merge with main 2026-12-17)."""


def _keeper(fh: Any) -> Any:
    """A writer of the deleted side rows to the open file *fh*, one JSON
    object a line. The join calls it BEFORE its commit, and it syncs the
    file to disk, so a row is never deleted without its copy (review P2)."""
    def keep(rows: list[str]) -> None:
        if fh is None or not rows:
            return
        try:
            for row in rows:
                fh.write(row + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        except OSError as exc:
            raise BackupWriteError(f"the backup copy was not written: {exc}") from exc
    return keep


async def run_org(org: str, *, apply: bool, max_mails: int,
                  fetch: Any = _fetch, backup: Any = None) -> dict[str, Any]:
    """Each IMAP mailbox of *org*. Refuses an org outside the flag.
    *backup* is an open file for the deleted side rows. A mailbox that cannot
    sign in or answer is skipped with an error line, so one dead mailbox does
    not stop the repair of the others (review P2, 2026-12-10). Its rows stay
    NULL, so the next run reads them again."""
    from acb_common.db import tenant_session
    from email_ingestion.imap_threads import imap_threading_on
    from sqlalchemy import text

    if not imap_threading_on(org):
        return {"org": org, "refused": "EMAIL_IMAP_THREADING_ORGS does not list the org",
                "lines": []}
    async with tenant_session(org) as db:
        aids = [str(r.id) for r in (await db.execute(text(_MAILBOXES))).fetchall()]
    lines = []
    left = max_mails
    for aid in aids:
        try:
            got = await run_mailbox(org, aid, apply=apply, max_mails=left,
                                    fetch=fetch, keep=_keeper(backup))
        except BackupWriteError:
            raise  # the file is shared by every mailbox, so the run stops
        except Exception as exc:  # noqa: BLE001 - one mailbox, never the run
            # The cause goes on the line, and the run ends with code 3, so a
            # skip is never read as a clean run (re-review P2, 2026-12-10).
            lines.append(f"{aid} org={org} error={type(exc).__name__} "
                         f"skipped=1 cause={str(exc)[:200]!r}")
            continue
        left = max(0, left - got["read"])
        lines.append(f"{aid} org={org} " + " ".join(
            f"{k}={v}" for k, v in got.items()))
    return {"org": org, "mailboxes": len(aids), "lines": lines}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="one organization id")
    ap.add_argument("--apply", action="store_true",
                    help="read the headers and write (the default is a dry run)")
    ap.add_argument("--max-mails", type=int, default=100_000,
                    help="the most headers that one run reads")
    ap.add_argument("--backup",
                    help="a file that keeps each side row the join deletes "
                         "(JSON lines). Required with --apply")
    args = ap.parse_args(argv)
    if args.apply and not args.backup:
        print("Pass --backup <file> with --apply.")
        return 2
    # The file opens before any write, so a path that cannot take a write
    # stops the run before the first join (review P2).
    with contextlib.ExitStack() as stack:
        fh = (stack.enter_context(open(args.backup, "a", encoding="utf-8"))
              if args.apply else None)
        got = asyncio.run(run_org(args.org, apply=args.apply,
                                  max_mails=args.max_mails, backup=fh))
    if got.get("refused"):
        print(f"REFUSED: {got['refused']}")
        return 2
    for line in got["lines"]:
        print(line, flush=True)
    mode = "APPLY" if args.apply else "DRY RUN (nothing read or written, send --apply)"
    print(f"{mode}: mailboxes={got['mailboxes']}")
    skipped = sum(" skipped=1 " in line for line in got["lines"])
    if skipped:
        print(f"SKIPPED: {skipped} mailbox(es), see their error lines; run again")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
