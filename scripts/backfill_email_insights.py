#!/usr/bin/env python3
"""Backfill the Insights facts of stored mail, history included (task 5644).

Spec: ``project-docs/specs/email_app_master_plan.md`` §13.6 and §13.9.2
(EM-T14b-2), D-EM-76 and ``work_plan.md`` D261 (owner 2026-12-08: "facts on
history and on by default"). The hook of the sync loop reads the backlog only
under 50 % of the daily calls, so a large mailbox would take months. This
script reads the whole stored mailbox of the orgs that you name, with a HARD
cap on the model calls.

It runs the ONE job, ``insights_job.run_batch``, for each mailbox of each org,
as the mailbox owner (``as_mailbox_owner``), so the screen names the proven
owner and ``llm_slot`` counts each call. Each step of a batch opens its own
``tenant_session``, and no session is open during a model call (task 5595).
Facts go through ``write_facts`` only.

**The gate.** A run needs ``EMAIL_INSIGHTS`` on for the org and the screen
feature ``email.insights_screen`` in ``on`` (``insights_job.job_ready``). Else
it refuses with exit 2 and calls nothing. ``--estimate`` needs no flag: it
reads counts only and calls no model.

**The cap.** ``--max-calls`` is required for a run. It counts each screen
request and each extraction call of the whole run, over every org and
mailbox. A batch never starts a mail that could pass the cap. The run skips
the job's own daily stop, because this cap replaces it. ⚠️ In the budget
mode ``enforce``, ``llm_slot`` still stops each mailbox at
``EMAIL_LLM_DAILY_CALLS``, and the run then spends that mailbox's live
budget of the day (rules, triage, drafts). Run it in ``log``, the
production mode (§13.6), or at a quiet hour.

**The mail with no text yet (task 6692).** The job reads a mail when its text
or its HTML is there. After 14 days it reads the files alone. The sync loop
fetches the text, and this script does not. So ``waiting_text`` counts the mail
that waits, and ``no_text`` counts the mail with nothing to read after 14 days.
The estimate of the cost leaves both out, and the run ends. When mail waits,
the last line says to run the script again.

**The mail with a late file (task 6695).** A file row can come after the job read
its mail. A run reads that file too. ``late`` is the count of such mail, and it is
a part of ``rows`` and of ``candidates``.

**A mailbox with Insights off.** A run reads none of its mail. The estimate
counts it all the same, because the owner reads the cost before the opt-in. So
the keys ``off_*`` name its part of the numbers, and the last lines leave it out.

    uv run python scripts/backfill_email_insights.py --estimate --org <uuid>
    uv run python scripts/backfill_email_insights.py --org <uuid> --max-calls 2000
    uv run python scripts/backfill_email_insights.py --org <uuid> --max-calls 500 --batch 10 --pause 1

It prints counts only, never mail text, a subject, a sender or an amount.
Report the counts in the same message as the run (CLAUDE.md §3a rule 2).
Fence: ``tests/unit/test_email_insights_backfill_r8.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any

DEFAULT_BATCH = 10
#: Batches in a row that make no progress, after which one mailbox stops.
MAX_IDLE_IN_A_ROW = 3
#: §13.6: the share of the screened mail that passes the finance screen. An
#: assumption until the eval with a model measures it.
PASS_RATE = 0.15
#: §13.6: about USD 0.0001 for each screen request on ``tier-decide``.
SCREEN_USD = 0.0001
#: An assumption for one ``tier-fast`` call: about 2,500 tokens in and 400
#: out for a body, more for a file. Check it against the rate card.
FAST_USD = 0.001


async def _account_ids(org: str) -> list[str]:
    from gateway.db import tenant_session
    from sqlalchemy import text

    async with tenant_session(org) as db:
        rows = (await db.execute(text(
            "SELECT id FROM email_accounts ORDER BY created_at, id"))).fetchall()
    return [str(r.id) for r in rows]


def _cost(candidates: int, files: int, late: int = 0) -> dict[str, Any]:
    """The calls and the USD of a backlog, by §13.6. *late* is the part of
    *candidates* with a late file, and no call reads its body again (MIQ-9i)."""
    screen = candidates
    passed = (candidates - late) * PASS_RATE
    extract = round(passed + (files * PASS_RATE))
    return {
        "screen_calls": screen,
        "extraction_calls": extract,
        "usd_estimate": round(screen * SCREEN_USD + extract * FAST_USD, 2),
    }


async def _is_on(db: Any, acct: str) -> bool:
    """True when a run reads the mail of this mailbox: Insights is on there."""
    from gateway.routes.email.automation.insights_job import _OPT_IN_SQL

    row = (await db.execute(_OPT_IN_SQL, {"aid": acct})).fetchone()
    return bool(row is not None and row.on_)


async def _estimate(orgs: list[str]) -> dict[str, Any]:
    from gateway.db import tenant_session
    from gateway.routes.email.automation.insights_job import count_pending

    total = {"rows": 0, "skipped": 0, "waiting_text": 0, "no_text": 0,
             "candidates": 0, "files": 0, "late": 0}
    # The part of the numbers above that no run reads.
    parts = ("waiting_text", "no_text", "candidates")
    total |= {"off_mailboxes": 0, **{f"off_{k}": 0 for k in parts}}
    for org in orgs:
        got = dict.fromkeys(total, 0)
        for acct in await _account_ids(org):
            async with tenant_session(org) as db:
                pending = await count_pending(db, acct)
                on = await _is_on(db, acct)
            for k in ("rows", "skipped", *parts, "files", "late"):
                got[k] += getattr(pending, k)
            if not on:
                got["off_mailboxes"] += 1
                for k in parts:
                    got[f"off_{k}"] += getattr(pending, k)
        got.update(_cost(got["candidates"], got["files"], got["late"]))
        print(f"{org}: " + " ".join(f"{k}={v}" for k, v in got.items()), flush=True)
        for k in total:
            total[k] += got[k]
    total.update(_cost(total["candidates"], total["files"], total["late"]))
    return total


async def _count_left(org: str, acct: str, got: dict[str, int]) -> None:
    """Add the mail of one mailbox that a run left, because its text is not
    there. A mailbox with Insights off adds nothing, because no later run reads
    it. The run can end before it opens a mailbox, so this asks the database."""
    from gateway.db import tenant_session
    from gateway.routes.email.automation.insights_job import count_pending

    async with tenant_session(org) as db:
        if not await _is_on(db, acct):
            return
        pending = await count_pending(db, acct)
    got["waiting_text"] += pending.waiting_text
    got["no_text"] += pending.no_text


def _last_lines(total: dict[str, Any]) -> None:
    """The end of an estimate and of a run. The lines about mail with no text
    hold only the mailboxes that a run reads."""
    if off := total.get("off_mailboxes", 0):
        print(f"Of these, {off} mailbox(es) have Insights off, with "
              f"{total['off_candidates']} candidate(s). No run reads them.")
    if faulted := total.get("faulted", 0):
        print(f"{faulted} mailbox(es) stopped on a database fault before the end. "
              "Look for the log line email.insights.choice_unread. Run this script again.")
    lost = total["no_text"] - total.get("off_no_text", 0)
    waiting = total["waiting_text"] - total.get("off_waiting_text", 0)
    if lost:
        print(f"{lost} mail(s) have no text and no file to read after 14 days, "
              "so Insights could not read them.")
    if waiting:
        print(f"{waiting} mail(s) wait for their text, and nothing read them. "
              "Run this script again when the sync has fetched the text.")


def _ready(org: str) -> bool:
    from acb_common.db import bind_tenant, release_tenant
    from gateway.routes.email.automation.insights_job import job_ready

    token = bind_tenant(org)
    try:
        return job_ready()
    finally:
        release_tenant(token)


async def _run_mailbox(acct: str, *, batch: int, pause_s: float, budget: int,
                       got: dict[str, int]) -> int:
    """Run batches of one mailbox until it is done, idle, or the cap is near.
    Returns the calls it made."""
    from gateway.routes.email.automation.insights_job import run_batch
    from gateway.routes.email.scheduler_hooks import as_mailbox_owner

    used = idle = 0
    # A row that a batch found busy (a file it could not fetch, a model that
    # did not answer) is not read again in this run. A later run tries it.
    busy: set[str] = set()
    while idle < MAX_IDLE_IN_A_ROW and budget - used > 0:
        stats = await as_mailbox_owner(run_batch)(
            acct, limit=batch, backlog=True, max_calls=budget - used,
            daily_cap=False, skip_ids=frozenset(busy))
        busy |= stats.busy_ids
        used += stats.calls
        got["batches"] += 1
        got["read"] += stats.read
        got["calls"] += stats.calls
        got["facts"] += stats.facts
        got["skipped"] += sum(stats.skipped.values())
        got["failed"] += stats.failed
        got["busy"] += stats.busy
        if stats.read == 0 or stats.stopped in (
                "opted_out", "budget", "max_calls", "choice_unread"):
            if stats.stopped == "max_calls":
                got["capped"] += 1
            if stats.stopped == "choice_unread":
                got["faulted"] += 1
            return used
        idle = idle + 1 if stats.read == stats.busy else 0
        if pause_s > 0:
            await asyncio.sleep(pause_s)
    return used


async def _run(orgs: list[str], batch: int, pause_s: float, max_calls: int) -> dict[str, int]:
    from acb_common.db import bind_tenant, release_tenant

    keys = ("batches", "read", "calls", "facts", "skipped", "failed", "busy", "capped",
            "faulted", "waiting_text", "no_text")
    total = dict.fromkeys(keys, 0)
    for org in orgs:
        got = dict.fromkeys(keys, 0)
        token = bind_tenant(org)
        try:
            for acct in await _account_ids(org):
                left = max_calls - total["calls"] - got["calls"]
                if left > 0:
                    await _run_mailbox(acct, batch=batch, pause_s=pause_s,
                                       budget=left, got=got)
                await _count_left(org, acct, got)
        finally:
            release_tenant(token)
        print(f"{org}: " + " ".join(f"{k}={v}" for k, v in got.items()), flush=True)
        for k in keys:
            total[k] += got[k]
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", action="append", default=[], help="an organization id (repeat)")
    ap.add_argument("--batch", type=int, default=DEFAULT_BATCH, help="messages in one batch")
    ap.add_argument("--pause", type=float, default=1.0, help="seconds between batches")
    ap.add_argument("--max-calls", type=int, default=None,
                    help="the hard cap on model calls of the whole run (required for a run)")
    ap.add_argument("--estimate", action="store_true",
                    help="print rows, screen calls, extraction calls and USD. Calls no model")
    args = ap.parse_args(argv)
    if not args.org:
        print("Pass --org <uuid> (repeat it for more orgs).")
        return 2
    if not 1 <= args.batch <= 50:
        print("--batch must be 1 to 50.")
        return 2
    if args.estimate:
        total = asyncio.run(_estimate(args.org))
        print("total: " + " ".join(f"{k}={v}" for k, v in total.items()))
        _last_lines(total)
        return 0
    if args.max_calls is None or args.max_calls < 1:
        print("A run needs --max-calls N (1 or more). Run --estimate first.")
        return 2
    closed = [org for org in args.org if not _ready(org)]
    if closed:
        print(f"Refused: EMAIL_INSIGHTS or the screen mode is off for {len(closed)} org(s). "
              "Nothing ran.")
        return 2
    total = asyncio.run(_run(args.org, args.batch, args.pause, args.max_calls))
    print("total: " + " ".join(f"{k}={v}" for k, v in total.items()))
    _last_lines(total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
