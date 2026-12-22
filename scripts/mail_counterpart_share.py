#!/usr/bin/env python3
"""The share of mail threads that link to a customer (WS-MIQ MIQ-9a, task 5663).

Spec: ``project-docs/specs/mail_intelligence.md`` §6.2. The owner sees this
number BEFORE the flip of ``EMAIL_THREAD_COUNTERPARTS_ORGS``, and the dark job
writes no row. So this script runs the resolve of the job, and it writes
nothing: each transaction is READ ONLY. It needs no flag.

The share is the linked threads divided by the threads that are not internal.
Each line also names the count of internal threads. A jump there can hide
customers, because the share leaves those threads out.

    uv run python scripts/mail_counterpart_share.py --org <uuid>
    uv run python scripts/mail_counterpart_share.py --org <uuid> --account <uuid>

It prints counts only: no address, no domain, no name and no id (R-MIQ-7). An
error prints its class only. The edges come from the graph sweep, so a run
before the sweep of the night shows a lower number.
Fence: ``tests/unit/test_mail_counterpart_link_r8.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from collections import Counter


async def run(org: str, account: str | None = None) -> list[dict[str, int]]:
    """The threads of each mailbox by outcome, in the order of the mailboxes."""
    from acb_common.db import bind_tenant, release_tenant
    from gateway.db import tenant_session
    from gateway.routes.email.automation import thread_counterparts as job
    from sqlalchemy import text

    out: list[dict[str, int]] = []
    token = bind_tenant(org)
    try:
        async with tenant_session(org) as db:
            await db.execute(text("SET TRANSACTION READ ONLY"))
            ids = [str(r.id) for r in (await db.execute(job._MAILBOXES_SQL)).fetchall()]
        for box in ids:
            if account and box != account.strip().lower():
                continue
            async with tenant_session(org) as db:
                await db.execute(text("SET TRANSACTION READ ONLY"))
                out.append(await job.measure(db, org, box))
    finally:
        release_tenant(token)
    return out


def line(name: str, outcomes: dict[str, int]) -> str:
    """One line of the report. Counts and the share only."""
    from gateway.routes.email.automation import thread_counterparts as job

    part = job.share(outcomes)
    return (f"{name}: threads={sum(outcomes.values())} "
            + " ".join(f"{k}={outcomes.get(k, 0)}" for k in job.OUTCOMES)
            + f" share={'n/a' if part is None else f'{part:.1%}'}"
            + f" (internal threads left out: {outcomes.get('internal', 0)})")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="the organization id")
    ap.add_argument("--account", default=None, help="the id of one mailbox")
    args = ap.parse_args(argv)
    try:
        boxes = asyncio.run(run(args.org, args.account))
    except Exception as exc:
        print(f"The run failed: {type(exc).__name__}")
        return 1
    total: Counter[str] = Counter()
    for i, outcomes in enumerate(boxes, 1):
        print(line(f"mailbox {i}", outcomes))
        total.update(outcomes)
    print(line("total", dict(total)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
