#!/usr/bin/env python3
"""LOG-4 and LOG-5: read the story of one task or project from the permanent change log.

Spec: ``project-docs/specs/project_management_app.md`` §3.8a.11. A row stays for
one year, also after the task or the project is gone.

    uv run python scripts/pm_change_log.py --org <uuid> --reason "..." --task <uuid>
    uv run python scripts/pm_change_log.py --org <uuid> --reason "..." --project <uuid>
    uv run python scripts/pm_change_log.py --org <uuid> --reason "..." --deleted 20

It only reads. It prints no private row unless you add ``--private``. A run on
production is OWNER-GATE, and on an organization of a customer the owner asks for
it first. Each run writes one line to the journal of the box before it reads. With
no journal, it reads nothing.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import os
import sys
import uuid
from typing import Any

#: The most rows that one run prints.
MOST = 2000
_COLUMNS = ("seq, at, entity, entity_id, entity_key, project_id, task_id, action, actor,"
            " on_behalf_of, channel, stamp, db_role, before, after, labels, cut, is_private")
# A login that skips row security reads private rows too, so each read says it.
_SHOWN = "(:private OR NOT is_private) AND organization_id = CAST(:org AS uuid)"
_ID = "CAST(:id AS uuid)"
#: What each choice reads. A task also gives each link that points at it. A project gives
#: its own parts, and each task that went with it.
READS = {
    "task": f"SELECT {_COLUMNS} FROM pm_change_log WHERE {_SHOWN} AND (task_id = {_ID}"
            " OR (entity = 'link' AND entity_key = CAST(CAST(:id AS uuid) AS text)))"
            " ORDER BY seq LIMIT :most",
    "project": f"SELECT {_COLUMNS} FROM pm_change_log WHERE {_SHOWN} AND ("
               f" (project_id = {_ID} AND entity IN"
               " ('project', 'grant', 'status', 'type', 'field', 'tag', 'repeat',"
               "  'authority', 'policy', 'guidance'))"
               " OR (action = 'delete' AND entity IN ('project', 'task') AND tx_id IN ("
               f"  SELECT d.tx_id FROM pm_change_log d WHERE d.project_id = {_ID}"
               "    AND d.organization_id = CAST(:org AS uuid)"
               "    AND (:private OR NOT d.is_private)"
               "    AND d.entity = 'project' AND d.action = 'delete')))"
               " ORDER BY seq LIMIT :most",
    "deleted": f"SELECT {_COLUMNS} FROM pm_change_log WHERE {_SHOWN} AND action = 'delete'"
               " AND entity IN ('project', 'task') ORDER BY at DESC, seq DESC LIMIT :most",
}


def journal(line: str) -> None:
    """Write *line* to the journal of the box. It raises when there is none."""
    import syslog

    if not os.path.exists("/dev/log"):
        raise OSError("this box has no journal at /dev/log")
    syslog.openlog("pm_change_log", 0, syslog.LOG_AUTH)
    syslog.syslog(syslog.LOG_NOTICE, line)


def audit_line(args: argparse.Namespace) -> str:
    """Who reads what, and why. It holds no text of a task."""
    login = os.environ.get("SUDO_USER") or getpass.getuser()
    target = {"task": args.task, "project": args.project}
    what = next((f"{k}={v}" for k, v in target.items() if v), f"deleted={args.deleted}")
    return json.dumps({"login": login, "org": str(args.org), "read": what,
                       "reason": args.reason, "private": args.private}, ensure_ascii=True)


async def read(org: str, choice: str, *, target: str | None, private: bool,
               most: int = MOST) -> list[Any]:
    from acb_common.db import tenant_session
    from sqlalchemy import text

    params: dict[str, Any] = {"org": org, "private": private, "most": most}
    if target:
        params["id"] = target
    async with tenant_session(org) as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        if private:
            await db.execute(text("SELECT set_config('app.change_log_all', 'on', true)"))
        return list((await db.execute(text(READS[choice]), params)).all())


def _plain(value: Any) -> str:
    """*value* on one line. A member wrote it, so a control character in it must not
    change the terminal, and a line break must not look like a row of the log."""
    return "".join(c if c.isprintable() else ascii(c)[1:-1] for c in str(value))


def _value(value: Any) -> str:
    return _plain(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False))


def show(row: Any) -> str:
    """One row as plain text."""
    labels = {k: _plain(v) for k, v in (row.labels or {}).items() if v}
    name = " ".join(filter(None, (labels.get("ref"), labels.get("title"))))
    where = f" in {labels['project']}" if labels.get("project") else ""
    who = _plain(row.actor) if row.actor else f"nobody known (database login {row.db_role})"
    if row.on_behalf_of:
        who += f" for {_plain(row.on_behalf_of)}"
    head = (f"{row.at:%Y-%m-%d %H:%M:%S %Z}  {row.action} {row.entity}"
            f"{' ' + _plain(row.entity_key) if row.entity_key else ''}: {name or row.entity_id}{where}"
            f"\n    by {who}, through {row.channel}{' [PRIVATE]' if row.is_private else ''}")
    before, after = row.before or {}, row.after or {}
    lines = []
    for key in sorted({*before, *after}):
        old, new = before.get(key), after.get(key)
        if row.before is None or row.after is None:
            if (old if row.after is None else new) not in (None, [], {}):
                lines.append(f"    {_plain(key)}: {_value(old if row.after is None else new)}")
        else:
            lines.append(f"    {_plain(key)}: {_value(old)} -> {_value(new)}")
    if row.cut:
        lines.append(f"    cut, with the full length: {_value(row.cut)}")
    return "\n".join([head, *lines])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", required=True, type=uuid.UUID, help="one organization id")
    ap.add_argument("--reason", required=True, help="why you read it. The journal keeps it")
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--task", type=uuid.UUID, help="the story of one task")
    what.add_argument("--project", type=uuid.UUID,
                      help="the story of one project, and each task that went with it")
    what.add_argument("--deleted", type=int, metavar="N", help="the newest N deletes")
    ap.add_argument("--private", action="store_true", help="print private rows too")
    args = ap.parse_args(argv)
    args.reason = " ".join(args.reason.split())[:500]
    if not args.reason:
        ap.error("--reason needs a text")
    if args.deleted is not None and not 1 <= args.deleted <= MOST:
        ap.error(f"--deleted takes 1 to {MOST}")
    try:
        journal(audit_line(args))
    except (ImportError, OSError) as exc:
        print(f"REFUSED: the journal did not take the line of this run ({exc}).")
        return 3
    choice = "task" if args.task else "project" if args.project else "deleted"
    most = args.deleted or MOST
    rows = asyncio.run(read(str(args.org), choice, target=str(args.task or args.project or ""),
                            private=args.private, most=most))
    print("\n\n".join(show(r) for r in rows) or "No row.")
    print(f"\n{len(rows)} rows." + (f" The list stops at {MOST}." if len(rows) == MOST else "")
          + ("" if args.private else " Private rows are not shown. Add --private to see them."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
