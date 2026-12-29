"""Who loses or changes their sign-in when the landing goes on (SGN-1, task 6614).

Spec: ``project-docs/specs/signin_and_joining.md`` §4.8. An operator runs this
on a box BEFORE the first flip of ``SIGNIN_LANDING_ENABLED`` there. The person
who decides the flip reads each line. It writes nothing: both databases are
read in READ ONLY transactions, and it calls no Console route.

🔴 It never calls ``POST /registry/resolve``. That door takes a seat and
activates an invited member. This reads the same tables through the Console's
own functions (``store.deployment_visible_orgs``, ``store.seat_rows``,
``lifecycle.capabilities_of``), so it holds no second copy of a rule.

One line for each finding:

``UNWIRED``           the gateway has no Console address or no deployment key,
                      so the landing refuses every person of the box
``ORG-REFUSED``       the Console refuses the sign-in of the whole company
``ORG-NOT-LISTED``    this box has no Console org for the company
``WAITS``             the member has no seat, and the free seats do not cover
                      each unseated member. The sign-in order decides, so each
                      unseated member is listed with both counts
``NOT-LISTED``        the Console lists the member in no company of this box
``MEMBER-REFUSED``    the Console refuses the member for the state of the org
``CONSOLE-INACTIVE``  the Console membership is removed or suspended, and the
                      member holds no seat. The landing refuses the member
``OTHER-ORG``         the Console lists the member in another company
``MANY-ORGS``         the Console lists the member in more than one company
``ORG``               the Console state of each company, and the end of its
                      trial. The first sign-in after a flip copies both to the
                      tenant database, and the admins then see the banner
``INVITED``           how many invited members become active at their next sign-in
``CLEAN`` or ``FINDINGS n``   the last line

⚠️ The lines hold the addresses of members. Keep the output on the box, and do
not paste it into a log or a public place.

``--counts`` prints no address, no name and no slug (task 6733). The ops channel
of the Aroh box runs this form (``deploy/gcp/ops_report.sh``), because project
viewers read its output. The lines are:

``ORG id=<org> state= trial_ends_on=``   the Console state of the company
``MEMBERS id=<org> status= rows=``   the rows of each status
``SEATS id=<org> tier= unseated= free=``   the seats that a sign-in would take
``COUNT id=<org> type=<finding> n=``  how many lines the full report gives. An
                      ORG-* finding is one line for the whole company
``UNWIRED``           the finding of the same name
``NOT-CHECKED``       what CLEAN does not say: if the Microsoft tokens carry
                      ``xms_edov``, and who holds an open session (no table
                      records one)

An app box (``deployment.app`` is set) stops the report. Its resolve takes no
seat and gives no 409, so these findings would be false.

Env: ``CUSTOMER_CONSOLE_DATABASE_URL`` for the Console. For the tenant database,
``POSTGRES_DB`` with the libpq names, as ``aroh_console_ai_arm.py`` reads it.
``GATEWAY_OPERATOR_ORG_ALIASES`` must hold the value of the gateway.

Usage::

    python scripts/signin_landing_report.py --deployment-label <label>

Fence: ``tests/unit/test_signin_landing_r8.py`` (R8).
"""
from __future__ import annotations

import argparse
import io
import os
import sys
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from typing import TextIO

from acb_auth.console_resolve import is_wired
from acb_auth.org_aliases import console_org_aliases
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

_TENANT_ORGS_SQL = "SELECT id::text AS id, slug FROM organization ORDER BY slug"

#: ``app_user`` forces RLS, so the caller binds the org first.
_MEMBERS_SQL = """
SELECT lower(email) AS email, status
  FROM app_user
 WHERE organization_id = CAST(:org AS uuid)
   AND status IN ('active', 'invited')
   AND email IS NOT NULL AND email <> ''
 ORDER BY lower(email)
"""

#: ``--counts`` only.
_STATUS_SQL = """
SELECT status, count(*)
  FROM app_user
 WHERE organization_id = CAST(:org AS uuid)
 GROUP BY status
 ORDER BY status
"""

_CONSOLE_ORG_SQL = """
SELECT o.id::text AS id, o.status, p.deployment_id::text AS deployment_id,
       s.trial_ends_at
  FROM organization o
  LEFT JOIN org_subscription s ON s.organization_id = o.id
  LEFT JOIN org_placement p ON p.organization_id = o.id
 WHERE o.slug = :slug
"""


@contextmanager
def _read_only(engine: Engine) -> Iterator[Connection]:
    """One transaction that the server itself keeps from writing."""
    with engine.begin() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        yield conn


def _tenant_plane(tenant: Engine) -> list[tuple[str, str, list[tuple[str, str]]]]:
    """``(org id, slug, [(email, status)])`` for each tenant org."""
    with _read_only(tenant) as conn:
        orgs = [(str(r[0]), str(r[1])) for r in conn.execute(text(_TENANT_ORGS_SQL))]
    out = []
    for org, slug in orgs:
        with _read_only(tenant) as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :org, true)"), {"org": org})
            members = [(str(r[0]), str(r[1])) for r in conn.execute(text(_MEMBERS_SQL), {"org": org})]
        out.append((org, slug, members))
    return out


class Tally:
    """The findings of one run as counts. It holds no address and no slug."""

    def __init__(self) -> None:
        self.orgs: list[tuple[str, str, str]] = []
        self.findings: Counter[tuple[str, str]] = Counter()
        self.seats: list[tuple[str, str, int, int]] = []


def report_counts(console: Engine, tenant: Engine, *, deployment_label: str, out: TextIO) -> int:
    """``report`` with no address, no name and no slug in the output."""
    tally = Tally()
    full = io.StringIO()  # holds addresses, and it is never printed
    found = report(console, tenant, deployment_label=deployment_label, out=full, tally=tally)
    if found < 0:
        # The BOX line and the STOPPED line. Neither one names a person.
        print(full.getvalue(), end="", file=out)
        return found
    print(full.getvalue().split("\n", 1)[0], file=out)
    with _read_only(tenant) as conn:
        orgs = [str(r[0]) for r in conn.execute(text(_TENANT_ORGS_SQL))]
    for org, state, ends in tally.orgs:
        print(f"ORG id={org} state={state} trial_ends_on={ends}", file=out)
    for org in orgs:
        with _read_only(tenant) as conn:
            conn.execute(text("SELECT set_config('app.tenant_id', :org, true)"), {"org": org})
            for status, rows in conn.execute(text(_STATUS_SQL), {"org": org}):
                print(f"MEMBERS id={org} status={status} rows={rows}", file=out)
    for org, tier, people, free in tally.seats:
        print(f"SEATS id={org} tier={tier} unseated={people} free={free}", file=out)
    for (org, kind), n in sorted(tally.findings.items()):
        print(f"COUNT id={org} type={kind} n={n}" if org else kind, file=out)
    print("NOT-CHECKED microsoft-proof open-sessions", file=out)
    print(f"FINDINGS {found}" if found else "CLEAN", file=out)
    return found


def report(console: Engine, tenant: Engine, *, deployment_label: str, out: TextIO,
           tally: Tally | None = None) -> int:
    """Print each finding. Returns how many, or -1 when the report cannot run.

    *tally* takes the same findings as counts, with no address.
    """
    from customer_console import store
    from customer_console.lifecycle import capabilities_of

    tally = tally or Tally()
    aliases = console_org_aliases()
    slug_of = {org: slug for slug, org in aliases.items()}
    found = 0

    def say(org: str, line: str) -> None:
        nonlocal found
        found += 1
        tally.findings[(org, line.split(" ", 1)[0])] += 1
        print(line, file=out)

    with _read_only(console) as cc:
        dep = store.deployment_by_label(cc, label=deployment_label)
        if dep is None:
            print(f"STOPPED no Console deployment {deployment_label}", file=out)
            return -1
        app = store.deployment_app(cc, deployment_id=dep)
        print(f"BOX deployment={deployment_label} app={app or 'none'} aliases={len(aliases)}",
              file=out)
        if app is not None:
            print("STOPPED this is an app box, and its resolve takes no seat", file=out)
            return -1
        if not is_wired():
            say("", "UNWIRED the gateway of this box has no Console address or no "
                    "deployment key, so the landing refuses every person")

        for org, slug, members in _tenant_plane(tenant):
            # An alias wins over the slug. A slug that an alias gives to
            # another tenant org is then not the Console org of this one.
            want = slug_of.get(org) or (slug if slug not in aliases else None)
            row = (
                cc.execute(text(_CONSOLE_ORG_SQL), {"slug": want}).mappings().first()
                if want else None
            )
            if row is None or row["deployment_id"] != dep:
                say(org, f"ORG-NOT-LISTED org={slug} id={org} members={len(members)}")
            elif not capabilities_of(str(row["status"])).can_sign_in:
                say(org, f"ORG-REFUSED org={slug} id={org} state={row['status']} members={len(members)}")

            if row is not None:
                print(f"ORG org={slug} console_org={want} state={row['status']} "
                      f"trial_ends_at={row['trial_ends_at'] or 'none'}", file=out)
                tally.orgs.append((org, str(row["status"]), str(row["trial_ends_at"] or "none")[:10]))

            unseated: dict[str, list[str]] = {}  # by the tier that the sign-in takes
            for email, _status in members:
                kind, detail = _member(cc, dep, email, row["id"] if row else None, want)
                if kind == "UNSEATED":
                    unseated.setdefault(detail, []).append(email)
                elif kind:
                    say(org, f"{kind} org={slug} member={email}{detail}")

            if unseated and row is not None:
                for line in _waits(cc, str(row["id"]), slug, unseated, org, tally):
                    say(org, line)
            invited = sum(1 for _, status in members if status == "invited")
            if invited:
                print(f"INVITED org={slug} count={invited}", file=out)

    print(f"FINDINGS {found}" if found else "CLEAN", file=out)
    return found


def _waits(cc: Connection, org_id: str, slug: str, unseated: dict[str, list[str]],
           tenant_org: str, tally: Tally) -> list[str]:
    """One line for each person of a tier that has fewer free seats than people."""
    from customer_console import store
    from customer_console.seats import seat_counts

    lines = []
    for tier, people in unseated.items():
        grants, assigned = store.seat_rows(cc, org_id=org_id, plan_slug=tier)
        free = seat_counts(tier, grants, assigned).available
        tally.seats.append((tenant_org, tier, len(people), free))
        if len(people) > free:
            lines += [f"WAITS org={slug} member={email} tier={tier} "
                      f"unseated={len(people)} free_seats={free}" for email in people]
    return lines


def _member(cc: Connection, dep: str, email: str, console_org: str | None,
            works_in: str | None) -> tuple[str, str]:
    """``(finding, detail)`` for one member. An empty finding opens the company.

    *works_in* is the slug that the landing sends for the person (task 7079)."""
    from customer_console import store
    from customer_console.lifecycle import capabilities_of

    visible = store.deployment_visible_orgs(
        cc, deployment_id=dep, email=email, works_in=works_in)
    if not visible:
        return "NOT-LISTED", ""
    open_orgs = [o for o in visible if capabilities_of(o["status"]).can_sign_in]
    if not open_orgs:
        return "MEMBER-REFUSED", f" state={visible[0]['status']}"
    if len(open_orgs) > 1:
        return "MANY-ORGS", " console_orgs=" + ",".join(str(o["slug"]) for o in open_orgs)
    if open_orgs[0]["organization_id"] != console_org:
        return "OTHER-ORG", f" console_org={open_orgs[0]['slug']}"
    return _seat_finding(cc, open_orgs[0])


def _seat_finding(cc: Connection, org: dict) -> tuple[str, str]:
    """The finding for a member of an open org that has no seat, or an empty one.

    The rules are the ones of ``_resolve_for_deployment`` and of the landing. A
    state of the org that locks seats refuses nobody. A paused or removed
    Console membership gets no seat, and the landing then refuses.
    The detail of ``UNSEATED`` is the seat tier that the sign-in would take.
    """
    from customer_console import store
    from customer_console.lifecycle import capabilities_of
    from customer_console.main import (
        _SEATLESS_MEMBERSHIP_STATUSES,
        _holds_seat_tier,
        _member_seat_tier,
    )

    if not capabilities_of(org["status"]).can_write_seats:
        return "", ""
    who = {"org_id": org["organization_id"], "identity_id": org["identity_id"]}
    if _holds_seat_tier(cc, **who):
        return "", ""
    status = store.membership_status(cc, **who)
    if status in _SEATLESS_MEMBERSHIP_STATUSES:
        return "CONSOLE-INACTIVE", f" console_membership={status}"
    return "UNSEATED", _member_seat_tier(cc, **who)


def _engine(url: str) -> Engine:
    return create_engine(url, future=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="signin_landing_report")
    ap.add_argument("--deployment-label", required=True)
    ap.add_argument("--counts", action="store_true", help="counts only, with no address")
    args = ap.parse_args(argv)
    console_url = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
    tenant_db = os.environ.get("POSTGRES_DB", "").strip()
    if not console_url:
        raise SystemExit("CUSTOMER_CONSOLE_DATABASE_URL is not set")
    if not tenant_db:
        raise SystemExit("POSTGRES_DB is not set")
    found = (report_counts if args.counts else report)(
        _engine(console_url), _engine(f"postgresql+psycopg:///{tenant_db}"),
        deployment_label=args.deployment_label, out=sys.stdout,
    )
    return 2 if found < 0 else 0


if __name__ == "__main__":  # pragma: no cover - the shell entry point
    sys.exit(main())
