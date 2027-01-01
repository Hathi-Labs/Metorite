#!/usr/bin/env python3
"""Repair the app links that older CRM merges left on a deleted record (BRAIN-12c, task 7257).

Spec: ``project-docs/specs/ai_studio_rows/BRAIN-12.md``, "12c, the design". The runbook is
``docs/crm_merge_links_repair.md``. ⚠️ A run with ``--apply`` on a live organization is an
owner act. It writes customer data.

    uv run python scripts/crm_merge_links_repair.py --list                 # the ids
    uv run python scripts/crm_merge_links_repair.py --all                  # count, each one
    uv run python scripts/crm_merge_links_repair.py --org <uuid>           # count
    uv run python scripts/crm_merge_links_repair.py --org <uuid> --apply

Without ``--apply`` it changes nothing. A second run changes nothing. The work is
``gateway.routes.crm.merge_links_repair``, inside the tenant session of the organization.
This file opens no session of its own.

It prints counts and the names of the organizations, never a record. Report the counts in
the same message as the run (CLAUDE.md §3a rule 2).

Exit codes: 0 done, 1 a fault stopped the run or a merge stays for the next one, 2 the run is
refused.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from typing import Any

NAME = "crm_merge_links_repair"


def _fault(exc: BaseException, report: Any, *, apply: bool) -> int:
    # The text of the fault can hold a value of a record, so it stays out.
    kept = (f" It moved {report.total} app records, and it keeps them."
            if apply and report.total else "")
    print(f"{NAME}: stopped by a fault ({type(exc).__name__}).{kept} Run the same command again.",
          file=sys.stderr)
    return 1


async def run(org: str, *, apply: bool, pause_s: float) -> int:
    """Count the links of one organization, or with *apply* repair them. The exit code."""
    from gateway.routes.crm import merge_links_repair as job
    from sqlalchemy.exc import SQLAlchemyError

    print(f"{NAME}: {'apply' if apply else 'dry run'}", flush=True)
    report = job.Report()
    try:
        await job.run(org, apply=apply, pause_s=pause_s, report=report,
                      progress=lambda line: print(line, flush=True))
    except job.Refused as exc:
        kept = f" It moved {report.total} app records before that." if report.total else ""
        print(f"{NAME}: stopped. {exc}{kept}", file=sys.stderr)
        return 2
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        return _fault(exc, report, apply=apply)
    print("\n".join(job.lines(report, apply=apply)))
    if not apply:
        print("Nothing changed. Add --apply to make the change.")
    return 0 if report.whole else 1


async def count_all() -> int:
    """Count the links of each organization, one after the other. The exit code."""
    from gateway.routes.crm import merge_links_repair as job
    from sqlalchemy.exc import SQLAlchemyError

    print(f"{NAME}: dry run, each organization", flush=True)
    whole, seen, report = True, 0, job.Report()
    try:
        for row in await job.organizations():
            try:
                report = await job.run(str(row.id))
            except job.Refused:  # the organization went away since the list
                continue
            whole = whole and report.whole
            if report.total or not report.whole:
                seen += 1
                print("\n".join([f"\n{row.id}", *job.lines(report, apply=False)]), flush=True)
    except (SQLAlchemyError, OSError, RuntimeError) as exc:
        return _fault(exc, report, apply=False)
    print(f"\nOrganizations with app records to move: {seen}. Nothing changed.")
    return 0 if whole else 1


async def list_organizations() -> int:
    """Print the id and the name of each organization. The exit code."""
    from gateway.routes.crm import merge_links_repair as job
    from sqlalchemy.exc import SQLAlchemyError

    try:
        rows = await job.organizations()
    except (SQLAlchemyError, OSError) as exc:
        return _fault(exc, job.Report(), apply=False)
    print("\n".join(f"{row.id}  {row.display_name} ({row.slug})" for row in rows))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    which = ap.add_mutually_exclusive_group(required=True)
    which.add_argument("--org", help="the organization id (a UUID)")
    which.add_argument("--all", action="store_true", help="count for each organization")
    which.add_argument("--list", action="store_true", help="print the id of each organization")
    ap.add_argument("--apply", action="store_true",
                    help="make the change. Without it, the run only counts. Only with --org.")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds after each merge")
    args = ap.parse_args(argv)
    if args.apply and not args.org:
        print(f"{NAME}: --apply works on one organization. Give --org.", file=sys.stderr)
        return 2
    if args.list:
        return asyncio.run(list_organizations())
    if args.all:
        return asyncio.run(count_all())
    try:
        org = str(uuid.UUID(args.org))
    except ValueError:
        print(f"{NAME}: --org must be a UUID", file=sys.stderr)
        return 2
    if args.pause < 0:
        print(f"{NAME}: --pause must be 0 or more", file=sys.stderr)
        return 2
    return asyncio.run(run(org, apply=args.apply, pause_s=args.pause))


if __name__ == "__main__":
    sys.exit(main())
