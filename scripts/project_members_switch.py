#!/usr/bin/env python3
"""PJM-5: move one company from "everyone sees it" to project members, once.

Spec: ``project-docs/specs/one_projects_app.md`` §9g.4. Code:
``gateway.routes.projects.member_switch``.

    uv run python scripts/project_members_switch.py --org <uuid>
    uv run python scripts/project_members_switch.py --org <uuid> --apply --by <email>
    uv run python scripts/project_members_switch.py --org <uuid> --undo <run id> --by <email>

The first form is the dry run. It writes nothing. Put its list on the task, and
get the owner's yes. Then flip ``PROJECT_MEMBERS_ORGS`` for the company, and run
the second form in the same few minutes. ``--apply`` removes access at once, and
it refuses while the flag does not hold the company. The run and the flip are
OWNER-GATE. Report the counts and the run id in the same message as the run.
"""
from __future__ import annotations

import argparse
import asyncio
import sys
import uuid
from typing import Any


def _print_switch(got: dict[str, Any], *, apply: bool) -> None:
    did = "Added" if apply else "Would add"
    for p in got["projects"]:
        print(f"\n{p['project']} ({p['project_id']}){' [archived]' if p['archived'] else ''}")
        for a in p["adds"]:
            where = "" if a["project_id"] == p["project_id"] else f" on {a['project']}"
            act = "Raise" if a["was_member"] else did
            print(f"  {act}: {a['who']} as {a['role']}{where} ({', '.join(a['why'])})")
        for x in p["loses"]:
            mark = "  <-- changed a task in the last 90 days" if x["changed_a_task"] else ""
            print(f"  No longer sees it: {x['who']}{mark}")
        for x in p["waiting"]:
            print(f"  Not added, because the account is {x['status']}: {x['who']}, with open work")
        if p["no_admin"]:
            print("  WARNING: no project admin. Only an org admin can run this project.")
    if got["stale"]:
        print("\nOld roles that name a removed person or a group that is gone. They go:")
        for r in got["stale"]:
            print(f"  {r['subject']} ({r['role'] or 'member'}) on {r['project']}")
    if got["unknown"]:
        print("\nAddresses with no account. They stay. Remove them in Share if they are old:")
        for r in got["unknown"]:
            print(f"  {r['subject']} ({r['role'] or 'member'}) on {r['project']}")
    if got["channels"]:
        print("\nTeam channels that stop reading a project. Give the group the project in Share:")
        for r in got["channels"]:
            print(f"  {r['channel']}: {r['group']} on {r['project_id']}")
    if got["left_open"]:
        print("\nOpen projects under a personal or a sealed project. The run leaves them open:")
        for r in got["left_open"]:
            print(f"  {r['project']} ({r['project_id']})")
    adds = sum(len(p["adds"]) for p in got["projects"])
    loses = sum(len(p["loses"]) for p in got["projects"])
    print(f"\nprojects={len(got['projects'])} grants={adds} lost_sight={loses}"
          f" stale={len(got['stale'])}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, type=uuid.UUID, help="one organization id")
    ap.add_argument("--by", help="the email of the person who runs it")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="do it, once for each company")
    mode.add_argument("--undo", metavar="RUN_ID", type=uuid.UUID,
                      help="put back what one run changed")
    args = ap.parse_args(argv)
    if (args.apply or args.undo) and not args.by:
        print("Pass --by <email>. The undo record and the timeline name the person.")
        return 2
    from gateway.routes.projects.member_switch import SwitchRefused, switch_org, undo_switch

    try:
        if args.undo:
            got = asyncio.run(undo_switch(
                str(args.org), str(args.undo), ran_by=args.by.strip().lower()))
            print(f"open again={len(got['opened'])} undone={got['undone']} kept={len(got['kept'])}")
            for r in got["kept"]:
                print(f"  kept: {r['subject']} on {r['project_id']} (changed since the run, or it is the only way in)")
            return 0
        by = (args.by or "dry-run").strip().lower()
        got = asyncio.run(switch_org(str(args.org), ran_by=by, apply=args.apply))
    except SwitchRefused as exc:
        print(f"REFUSED: {exc}")
        return 3
    _print_switch(got, apply=args.apply)
    print(f"run id: {got['run_id']}" if args.apply else "Dry run. Nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
