#!/usr/bin/env python3
"""Give each mailbox with no rules its preset rules, one time (task 5636).

Spec: ``project-docs/specs/email_app_master_plan.md`` §12.3.13.7. Owner
2026-12-08: "Have the default rules run by default." The sync hook seeds a
mailbox at its next new mail when ``EMAIL_DEFAULT_RULES_ORGS`` lists the org.
This script does the same seed now, so a quiet mailbox does not wait.

What it does, for each mailbox of each org:

- It prints the mailbox id, the org, the provider, the rule count, the seed
  mark and what Auto-run reads (``rules.auto_run_on``).
- With ``--apply`` it calls ``rules.seed_presets_once`` for each mailbox with
  zero rules and no seed mark, in one ``tenant_session(org)`` for each
  mailbox. That is the one seeder and the one writer of the mark.

What it never does:

- It runs no rule, and it never starts "Process past emails". The automatic
  run acts on mail that arrives after the first rule, and never on history
  mail (``runner._NEW_MAIL_ONLY``, ``import_window.history_sql``).
- It never touches a mailbox that has a rule, or one that has the mark. A
  mailbox with a rule run in its log and no rule now gets the mark only
  (``rules.ran_rules_before``, which leaves out the Email Cleaner rows). The
  dry run prints "would mark only" for it.
- It skips an org that ``EMAIL_DEFAULT_RULES_ORGS`` does not list. So the
  seed and the Auto-run read agree, and an org outside the flag gets no rule.
- It prints no address and no mail text.

The default is a dry run, which writes nothing::

    uv run python scripts/seed_default_email_rules.py --all
    uv run python scripts/seed_default_email_rules.py --all --apply
    uv run python scripts/seed_default_email_rules.py --org <uuid> --apply

Run it on the box with ``DATABASE_URL`` of the tenant database. A second run
changes nothing. Report the counts in the same message as the run (CLAUDE.md
§3a rule 2).
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any

#: The mailboxes of the bound org, with their rule count and seed mark.
_MAILBOXES = """
SELECT a.id, a.provider, a.organization_id, a.preset_rules_seeded_at,
       (SELECT count(*) FROM email_rules r WHERE r.account_id = a.id) AS rules
  FROM email_accounts a
 ORDER BY a.created_at, a.id
"""


def _orgs(all_orgs: bool, org: str | None) -> list[str]:
    from acb_graph import get_session
    from sqlalchemy import text

    if org:
        return [org]
    if not all_orgs:
        return []
    with get_session() as s:
        rows = s.execute(text("SELECT id FROM organization ORDER BY created_at")).fetchall()
    return [str(r[0]) for r in rows]


async def run_org(org: str, *, apply: bool) -> dict[str, Any]:
    """Plan, and with *apply* do, the seed for one org. Returns the counts
    and one line for each mailbox."""
    from acb_common.db import tenant_session
    from gateway.routes.email.automation.rules import (
        auto_run_on,
        default_rules_on,
        ran_rules_before,
        seed_presets_once,
    )
    from sqlalchemy import text

    flag = default_rules_on(org)
    out: dict[str, Any] = {"org": org, "flag": flag, "mailboxes": 0,
                           "seeded": 0, "skipped": 0, "lines": []}
    async with tenant_session(org) as db:
        rows = (await db.execute(text(_MAILBOXES))).fetchall()
        reads = {str(r.id): await auto_run_on(db, str(r.id)) for r in rows}
        # The dry run reads what the seed reads (task 5759), so "would seed"
        # names only a mailbox that the seed gives rules.
        ran = {str(r.id): await ran_rules_before(db, str(r.id)) for r in rows
               if int(r.rules) == 0 and r.preset_rules_seeded_at is None}
    for r in rows:
        aid = str(r.id)
        out["mailboxes"] += 1
        wants = int(r.rules) == 0 and r.preset_rules_seeded_at is None
        if not wants:
            act = "has rules" if int(r.rules) else "seeded before"
        elif not flag:
            act = "flag off"
        elif not apply:
            act = "would mark only" if ran.get(aid) else "would seed"
        else:
            async with tenant_session(org) as db:
                installed = await seed_presets_once(db, aid)
            act = (f"seeded {len(installed)}" if installed
                   else "marked only" if installed is not None else "raced")
        if act.startswith("seeded "):
            out["seeded"] += 1
        elif act != "would seed":
            out["skipped"] += 1
        out["lines"].append(
            f"{aid} org={org} provider={r.provider or '-'} rules={int(r.rules)} "
            f"auto_run={'on' if reads.get(aid) else 'off'} -> {act}")
    return out


async def _run(orgs: list[str], apply: bool) -> int:
    total = {"mailboxes": 0, "seeded": 0, "skipped": 0}
    for org in orgs:
        got = await run_org(org, apply=apply)
        for line in got["lines"]:
            print(line, flush=True)
        for k in total:
            total[k] += got[k]
    mode = "APPLY" if apply else "DRY RUN (nothing written, send --apply)"
    print(f"{mode}: " + " ".join(f"{k}={v}" for k, v in total.items()))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", help="one organization id")
    ap.add_argument("--all", action="store_true", help="every organization")
    ap.add_argument("--apply", action="store_true",
                    help="write the seed (the default is a dry run)")
    args = ap.parse_args(argv)
    orgs = _orgs(args.all, args.org)
    if not orgs:
        print("Pass --org <uuid> or --all.")
        return 2
    return asyncio.run(_run(orgs, args.apply))


if __name__ == "__main__":
    sys.exit(main())
