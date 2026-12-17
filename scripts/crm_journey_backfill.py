#!/usr/bin/env python3
"""Give each lead and deal of one organization its entry row (CRX 4a-b, task 6058).

Spec: ``project-docs/specs/crm_complete.md`` §7, "4a-b. H1b". The runbook is
``docs/crm_journey_backfill.md``. ⚠️ A run on a live organization is an owner
act.

    uv run python scripts/crm_journey_backfill.py --list                        # the ids
    uv run python scripts/crm_journey_backfill.py --org <uuid>                  # dry run
    uv run python scripts/crm_journey_backfill.py --org <uuid> --apply
    uv run python scripts/crm_journey_backfill.py --org <uuid> --undo           # dry run
    uv run python scripts/crm_journey_backfill.py --org <uuid> --undo --apply

One organization a run. Without ``--apply`` it changes nothing. A second run
writes nothing. The work is ``gateway.routes.crm.journey_backfill``, inside the
tenant session of the organization. This file opens no session of its own.

It prints counts and the names of the organization, its pipelines and stages,
never a record. Report the counts in the
same message as the run (CLAUDE.md §3a rule 2).

Exit codes: 0 done, 1 a database fault stopped the run, 2 the run is refused.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from typing import Any

NAME = "crm_journey_backfill"


async def run(org: str, *, apply: bool, undo: bool = False, batch: int, pause_s: float) -> int:
    """Run the backfill, or with *undo* take it back. The exit code."""
    from gateway.routes.crm import journey_backfill as job
    from sqlalchemy.exc import SQLAlchemyError

    print(f"{NAME}: {'undo, ' if undo else ''}{'apply' if apply else 'dry run'}", flush=True)
    report = job.Report()
    try:
        if undo:
            report = await job.undo(org, apply=apply)
            print(f"Organization: {report.organization}\n"
                  f"Entry rows {'removed' if apply else 'to remove'}: {report.removed}")
        else:
            report = await job.run(
                org, apply=apply, batch=batch, pause_s=pause_s, report=report,
                progress=lambda line: print(line, flush=True))
            print("\n".join(job.lines(report, apply=apply)))
    except job.Refused as exc:
        print(f"{NAME}: stopped. {exc}{_kept(report, apply)}", file=sys.stderr)
        return 2
    except (SQLAlchemyError, OSError) as exc:  # OSError: no connection, or a timeout
        # The text of the fault can hold a value of a record, so it stays out.
        print(f"{NAME}: stopped by a database fault ({type(exc).__name__}).{_kept(report, apply)} "
              "Run the same command again.", file=sys.stderr)
        return 1
    if not apply:
        print("Nothing changed. Add --apply to make the change.")
    return 0


def _kept(report: Any, apply: bool) -> str:
    """What a stopped run wrote before it stopped, as a sentence, or nothing."""
    if not apply or not report.total:
        return ""
    return f" It wrote {report.total} entry rows, and it keeps them."


async def list_organizations() -> int:
    """Print the id and the name of each organization. The exit code."""
    from gateway.routes.crm import journey_backfill as job
    from sqlalchemy.exc import SQLAlchemyError

    try:
        rows = await job.organizations()
    except (SQLAlchemyError, OSError) as exc:
        print(f"{NAME}: stopped by a database fault ({type(exc).__name__}).", file=sys.stderr)
        return 1
    print("\n".join(f"{row.id}  {row.display_name} ({row.slug})" for row in rows))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--org", help="the organization id (a UUID)")
    which.add_argument("--list", action="store_true", help="print the id of each organization")
    ap.add_argument("--apply", action="store_true",
                    help="make the change. Without it, the run only counts.")
    ap.add_argument("--undo", action="store_true",
                    help="remove the entry rows that this command wrote")
    ap.add_argument("--batch", type=int, default=200, help="records in one transaction")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds between batches")
    args = ap.parse_args(argv)
    if args.list:
        return asyncio.run(list_organizations())
    try:
        org = str(uuid.UUID(args.org))
    except ValueError:
        print(f"{NAME}: --org must be a UUID", file=sys.stderr)
        return 2
    if args.batch < 1 or args.pause < 0:
        print(f"{NAME}: --batch must be 1 or more, and --pause 0 or more", file=sys.stderr)
        return 2
    return asyncio.run(run(org, apply=args.apply, undo=args.undo,
                           batch=args.batch, pause_s=args.pause))


if __name__ == "__main__":
    sys.exit(main())
