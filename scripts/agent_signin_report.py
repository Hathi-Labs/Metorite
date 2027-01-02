#!/usr/bin/env python3
"""How many agent sign-ins the rule for unused sign-ins would end (EA-20a, task 7332).

Spec: ``project-docs/specs/external_agent_access.md`` §10.10. The owner reads
these counts BEFORE the rule goes on. This script writes nothing. It reads the
list of organizations, and then each organization in READ ONLY transactions. It
needs no flag.

It reads the rule of the sweep (``agent_tokens.unused_signins_sql``), so it
holds no second copy of it. Its output has counts and organization ids only: no
address, no tool name, no computer name and no connection id. An error prints
its class only.

The log of the gateway code goes to stderr, and it can name the database host.
So send stderr away when you share the output.

Run it in the application folder, with the environment of the gateway::

    python scripts/agent_signin_report.py 2>/dev/null
    python scripts/agent_signin_report.py --org <uuid> 2>/dev/null

The lines:

``SETTINGS``  the lifetimes that this process reads, in seconds, and the switches
              that the sweep needs. When ``refresh_s`` is longer than ``idle_s``,
              a sign-in waits for the end of its refresh token, and the line ends
              with ``NOTE``
``ORG``       the sign-ins of one organization. ``live`` is all of them. ``keep``
              has nothing to do. ``notice`` gets its notice now, before the end.
              ``over`` is past the limit, and it gets its notice first too.
              ``held`` would be in ``notice`` or ``over``, and an open run keeps
              it. ``never_used`` counts the ones of ``notice`` and ``over`` that no
              tool ever used
``BOX``       the box tokens of one organization. The rule does not touch them.
              ``never_used_30d`` is the count for the decision on EA-20d
``SKIPPED``   the organizations that ``AGENT_ACCESS_ORGS`` leaves out. The sweep
              skips them too
``TOTAL``     the sums. ``would_end`` is ``notice`` and ``over``: the sign-ins that
              end when nobody uses them after the notice

Fence: ``tests/unit/test_agent_unused_signins_r8.py`` (R8).
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import sys
from collections import Counter
from collections.abc import Callable

STATES = ("live", "keep", "notice", "over", "held", "never_used")
BOX_KEYS = ("live", "never_used", "never_used_30d", "runner")

#: The box tokens of the bound organization. Nothing used the token: no stamp,
#: no run and no health report. The age counts from the newest token, because a
#: rotation makes a new one.
_BOX_SQL = """
SELECT count(*) AS live,
       count(*) FILTER (WHERE b.unused) AS never_used,
       count(*) FILTER (WHERE b.unused AND b.made_at <= now() - interval '30 days')
           AS never_used_30d,
       count(*) FILTER (WHERE b.runner) AS runner
  FROM (
    SELECT (c.last_used_at IS NULL
            AND NOT EXISTS (SELECT 1 FROM pm_agent_runs r
                             WHERE r.organization_id = c.organization_id
                               AND r.connection_id = c.id)
            AND NOT EXISTS (SELECT 1 FROM agent_box_health h
                             WHERE h.organization_id = c.organization_id
                               AND h.connection_id = c.id)) AS unused,
           GREATEST(c.created_at, (SELECT max(t.created_at) FROM agent_token t
                                    WHERE t.organization_id = c.organization_id
                                      AND t.connection_id = c.id)) AS made_at,
           CAST(:runner AS TEXT) = ANY(c.scopes) AS runner
      FROM agent_connection c
     WHERE c.organization_id = CAST(:org AS UUID)
       AND c.credential = 'box'
       AND c.revoked_at IS NULL
       AND c.expires_at > now()
  ) b
"""


async def signins(org: str) -> Counter[str]:
    """The counts of the sign-ins of one organization, by :data:`STATES`."""
    from acb_auth import agent_tokens
    from gateway.db import tenant_session
    from gateway.routes.projects import filters
    from sqlalchemy import text

    sql = text(agent_tokens.unused_signins_sql(filters.live_run_sql("r")))
    async with tenant_session(org) as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        rows = (await db.execute(sql, {
            "org": org, "never_s": agent_tokens.UNUSED_NEVER_S,
            "idle_s": agent_tokens.UNUSED_IDLE_S,
            "notice_s": agent_tokens.UNUSED_NOTICE_S})).fetchall()
    out: Counter[str] = Counter(live=len(rows))
    for row in rows:
        if row.state == "keep":
            out["keep"] += 1
        elif row.live_run:
            out["held"] += 1
        else:
            out[row.state] += 1
            out["never_used"] += bool(row.never_used)
    return out


async def boxes(org: str) -> Counter[str]:
    """The counts of the box tokens of one organization, by :data:`BOX_KEYS`."""
    from acb_auth import agent_oauth
    from gateway.db import tenant_session
    from sqlalchemy import text

    async with tenant_session(org) as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        row = (await db.execute(
            text(_BOX_SQL), {"org": org, "runner": agent_oauth.BOX_RUNNER})).one()
    return Counter({key: int(getattr(row, key)) for key in BOX_KEYS})


def settings_line() -> str:
    """The lifetimes and the switches that this process reads."""
    from acb_auth import agent_oauth, agent_tokens
    from acb_common import get_settings

    s = get_settings()

    def on(value: object) -> str:
        return "on" if value else "off"

    refresh = s.agent_refresh_token_ttl_s
    return (f"SETTINGS access_s={s.agent_access_token_ttl_s} refresh_s={refresh}"
            f" row_s={s.agent_connection_idle_ttl_s} idle_s={agent_tokens.UNUSED_IDLE_S}"
            f" never_s={agent_tokens.UNUSED_NEVER_S} notice_s={agent_tokens.UNUSED_NOTICE_S}"
            f" access={on(s.agent_access_enabled)} sweep={on(s.agent_run_sweep_enabled)}"
            f" runs={on(s.agent_runs_enabled)} box={on(agent_oauth.box_tokens_enabled())}"
            + (" NOTE refresh_s is longer than idle_s"
               if refresh > agent_tokens.UNUSED_IDLE_S else ""))


def _line(kind: str, keys: tuple[str, ...], counts: Counter[str], org: str = "") -> str:
    name = f"{kind} id={org}" if org else kind
    return " ".join([name, *(f"{key}={counts[key]}" for key in keys)])


async def report(say: Callable[[str], None], only: str | None = None) -> Counter[str]:
    """Print the lines through *say*. Returns the sums of the sign-ins."""
    from acb_auth import agent_oauth
    from gateway.agent_run_sweep import _organization_ids

    say(settings_line())
    total: Counter[str] = Counter()
    skipped = seen = 0
    for org in await _organization_ids():
        if only and org != only.strip().lower():
            continue
        seen += 1
        if not agent_oauth.org_allowed(org):
            skipped += 1
            continue
        mine, box = await signins(org), await boxes(org)
        total.update(mine)
        if mine["live"]:
            say(_line("ORG", STATES, mine, org))
        if box["live"]:
            say(_line("BOX", BOX_KEYS, box, org))
    if only and not seen:
        raise LookupError("no organization has this id")
    say(f"SKIPPED organizations={skipped}")
    say(_line("TOTAL", STATES, total) + f" would_end={total['notice'] + total['over']}")
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--org", default=None, help="the id of one organization")
    args = ap.parse_args(argv)
    out = sys.stdout

    def say(line: str) -> None:
        print(line, file=out)

    # The import of the gateway logs to stdout, and a failed login there names
    # the host and the user of the database.
    with contextlib.redirect_stdout(sys.stderr):
        try:
            asyncio.run(report(say, args.org))
        except Exception as exc:
            say(f"The run failed: {type(exc).__name__}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
