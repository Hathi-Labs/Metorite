#!/usr/bin/env python3
"""Read the Zoho stage history of one organization (CRX 1b, task 5884).

Spec: ``project-docs/specs/crm_complete.md`` §4, "1b". The runbook is
``docs/crm_zoho_history.md``. ⚠️ A run on a live organization is an owner act.
Each run but ``--plan`` and ``--undo`` calls the live Zoho account.

    uv run python scripts/crm_zoho_history.py --org <uuid> --plan        # calls nobody
    uv run python scripts/crm_zoho_history.py --org <uuid>               # dry run
    uv run python scripts/crm_zoho_history.py --org <uuid> --apply --record <file>
    uv run python scripts/crm_zoho_history.py --org <uuid> --undo --record <file> [--apply]
    uv run python scripts/crm_zoho_history.py --org <uuid> --mirror [--plan | --apply | --undo]

``--mirror`` is the job of an organization that keeps Zoho (CRX 7a, task 6145):
200 deals a run, and the next run goes on. It spends the API credits of the
customer, so the owner opens it with ``CRM_MIRROR_HISTORY_ORGS``.

One organization a run. Without ``--apply`` it changes nothing. A second run
writes nothing. The work is ``gateway.routes.crm.zoho_history``. This file
opens no session of its own. It prints counts, stage names and the id of the
last deal, never a token.

Exit codes: 0 done, 1 a database or file fault stopped the run, 2 the run is
refused, 3 Zoho stopped the run.
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import uuid
from typing import Any

NAME = "crm_zoho_history"


async def run(args: argparse.Namespace, org: str) -> int:
    """Run the read, or its undo. The exit code."""
    from gateway.routes.crm import zoho_history as job
    from sqlalchemy.exc import SQLAlchemyError

    part = {"history": args.only != "links", "links": args.only != "history"}
    report = job.Report()
    record: Any = None
    try:
        if args.undo:
            return await _undo(job, args, org)
        if args.mirror:
            return await _mirror(job, args, org, report)
        counted = await job.plan(org, after=args.after, batch=args.batch)
        print(f"{NAME}: {'apply' if args.apply else 'plan' if args.plan else 'dry run'}\n"
              f"Organization: {counted.organization}\n"
              f"Deals from Zoho to read: {counted.deals}\n"
              f"Calls to Zoho that a full run needs: about {counted.need}. "
              f"The limit of one run is {args.max_calls}.", flush=True)
        if args.plan:
            return 0
        if args.apply and part["links"]:
            # The ids of records, so only the operator reads the file.
            record = os.fdopen(os.open(
                args.record, os.O_APPEND | os.O_CREAT | os.O_WRONLY, 0o600), "a",
                encoding="utf-8")
        source = await job.open_source(
            org, server_account=args.server_account, max_calls=args.max_calls)
        await job.run(org, source, apply=args.apply, after=args.after, batch=args.batch,
                      pause_s=args.pause, record=record, report=report,
                      progress=lambda line: print(line, flush=True), **part)
    except job.Refused as exc:
        print(f"{NAME}: stopped. {exc}", file=sys.stderr)
        return 2
    except job.Stopped as exc:
        print("\n".join(job.lines(report, apply=args.apply, **part)
                        if not args.mirror else _mirror_lines(job, report, args)))
        print(f"{NAME}: stopped, because {exc}.{_next(report, args)}", file=sys.stderr)
        return 3
    except (SQLAlchemyError, OSError) as exc:
        # The text of the fault can hold a value of a record, so it stays out.
        print(f"{NAME}: stopped by a fault ({type(exc).__name__}).{_next(report, args)}",
              file=sys.stderr)
        return 1
    finally:
        if record is not None:
            record.close()
    print("\n".join(job.lines(report, apply=args.apply, **part)))
    if not args.apply:
        print("Nothing changed. Add --apply and --record to make the change.")
    if report.counts[job.FAILED]:
        print(f"{NAME}: Zoho did not answer for {report.counts[job.FAILED]} deals. "
              "Run the same command again, without --after.", file=sys.stderr)
        return 3
    return 0


async def _mirror(job: Any, args: argparse.Namespace, org: str, report: Any) -> int:
    counted = await job.plan_mirror(org, restart=args.restart, batch=args.batch)
    print(f"{NAME}: {'apply' if args.apply else 'plan' if args.plan else 'dry run'} of a mirror\n"
          f"Organization: {counted.organization}\n"
          f"Deals from Zoho to read: {counted.deals}, at most {job.MIRROR_DEALS} in this run\n"
          f"Calls to Zoho of this run: about {counted.need}\n"
          f"{job.SEEN}: {counted.counts[job.SEEN]}", flush=True)
    if args.plan:
        return 0
    source = await job.open_source(org, max_calls=args.max_calls, mirror=True)
    await job.run_mirror(org, source, apply=args.apply, restart=args.restart,
                         batch=args.batch, pause_s=args.pause, report=report,
                         progress=lambda line: print(line, flush=True))
    print("\n".join(_mirror_lines(job, report, args)))
    if not args.apply:
        print("Nothing changed. Add --apply to make the change.")
    elif report.history_done:
        print("Each deal was read. To read the skipped ones again, use --restart.")
    else:
        print("Run the same command again for the next deals, without --restart.")
    return 0


def _mirror_lines(job: Any, report: Any, args: argparse.Namespace) -> list[str]:
    return job.lines(report, apply=args.apply, links=False, mirror=True)


async def _undo(job: Any, args: argparse.Namespace, org: str) -> int:
    record = None
    if args.record:
        with open(args.record, encoding="utf-8") as f:
            record = f.read().splitlines()
    report = await job.undo(org, apply=args.apply, record=record, mirror=args.mirror)
    done = "removed" if args.apply else "to remove"
    print(f"{NAME}: undo, {'apply' if args.apply else 'dry run'}\n"
          f"Organization: {report.organization}")
    for key in (job.ROWS, job.LINK_LEAD, job.LINK_DEAL):
        print(f"{key} {done}: {report.counts[key]}")
    if record is None and not args.mirror:
        print("The links stay. Add --record to take them back too.")
    return 0


def _next(report: Any, args: argparse.Namespace) -> str:
    """What to type to go on. What the run wrote stays, so all is safe."""
    if args.mirror:
        return " What it wrote stays. Run the same command again, without --restart."
    if args.only != "links" and not report.history_done:
        after = report.after or (args.after if int(args.after.replace("-", ""), 16) else "")
        if after:
            return f" What it wrote stays. Run the same command again with --after {after}"
        return " Run the same command again."
    return " What it wrote stays. Run the same command again with --only links"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, help="the organization id (a UUID)")
    ap.add_argument("--plan", action="store_true", help="count the calls, and call nobody")
    ap.add_argument("--apply", action="store_true",
                    help="make the change. Without it, the run only reads.")
    ap.add_argument("--undo", action="store_true", help="take back what this command wrote")
    ap.add_argument("--record", help="the file that keeps each link, for the undo")
    ap.add_argument("--server-account", action="store_true",
                    help="sign in with the Zoho account of this server")
    ap.add_argument("--mirror", action="store_true",
                    help="the organization keeps Zoho: read the next 200 deals")
    ap.add_argument("--restart", action="store_true",
                    help="with --mirror: start again at the first deal")
    ap.add_argument("--only", choices=("history", "links"), help="do one part of the work")
    ap.add_argument("--after", default=str(uuid.UUID(int=0)), help="start after this deal")
    ap.add_argument("--max-calls", type=int, default=1000, help="calls to Zoho in one run")
    ap.add_argument("--batch", type=int, default=50, help="deals in one step, at most 100")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds between steps")
    args = ap.parse_args(argv)
    try:
        org, args.after = str(uuid.UUID(args.org)), str(uuid.UUID(args.after))
    except ValueError:
        print(f"{NAME}: --org and --after must be a UUID", file=sys.stderr)
        return 2
    if not 1 <= args.batch <= 100 or args.pause < 0 or args.max_calls < 1:
        print(f"{NAME}: --batch must be 1 to 100, --pause 0 or more, --max-calls 1 or more",
              file=sys.stderr)
        return 2
    if args.mirror and (args.server_account or args.only or args.record
                        or args.after != str(uuid.UUID(int=0))):
        print(f"{NAME}: --mirror does not go with --server-account, --only, --record "
              "or --after", file=sys.stderr)
        return 2
    if args.apply and not args.mirror and not args.undo and args.only != "history" and not args.record:
        print(f"{NAME}: --apply needs --record <file>. The undo needs that file.",
              file=sys.stderr)
        return 2
    if args.plan and (args.apply or args.undo):
        print(f"{NAME}: --plan goes alone", file=sys.stderr)
        return 2
    # The HTTP client logs each address, and an address holds the id of a deal.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    return asyncio.run(run(args, org))


if __name__ == "__main__":
    sys.exit(main())
