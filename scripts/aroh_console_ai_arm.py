"""Prove the deployment-key arm of the Router on an Aroh box (task 5999).

``deploy/gcp/cc_key.sh`` runs this file as ``acb`` on the VM. It never runs
on a person's machine against production.

**Why.** The gateway of an Aroh box reaches the AI Router with ONE credential.
The org key (``cc_live_``) names one Console organization, so every tenant of
the box bills that one organization (diff-review P1, task 5952). The
deployment key (``cc_depl_``) names the BOX. The Console then derives the
organization from placement and membership
(``customer_console.auth._caller_for_member``). So the arm works for a member
only when the Console holds:

* an organization that is placed on this box (``org_placement``), and
* a membership of that member's email in it (``org_membership``).

A member with neither gets a 403 from the Router. That is the rule for a
self-signup organization: no AI until an operator places it and enables it.
A member of Dewin or of the Kaveri demo must keep chat, so this tool mirrors
their members first and then proves each one resolves.

Two commands:

``check-key``
    Read a deployment token on stdin. Print ``live`` when it is a live key of
    the named box with every named capability, else ``absent``. It prints
    nothing of the token.

``mirror``
    Read the org key of the box on stdin (it may be empty). Mirror the named
    tenant organizations onto the Console, then prove each of their members
    resolves to exactly one organization that may use AI. Print one
    ``AROH-CC-AI`` line for each organization, then ``armed`` or
    ``held: <reason>`` as the last line. The writes only ADD rows: an
    organization (``--slug-org`` only), a placement where none exists, and a
    membership where none exists. It never changes or removes a row, never
    moves a placement, and writes no credit and no seat.

Each value it prints is an id or a count. It prints no email and no token.

Env: ``CUSTOMER_CONSOLE_DATABASE_URL`` for the Console, and the libpq names
(``PGHOST``, ``PGUSER``, ``PGPASSWORD``, ``PGSSLMODE``, ``PGSSLROOTCERT``) with
``POSTGRES_DB`` for the tenant database, as ``deploy.sh`` step 8c reads it.

Fence: ``tests/unit/test_aroh_console_ai_arm.py``.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TextIO

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

#: The tenant member states that are mirrored. ``invited`` is in, so a person
#: whom an admin invited can chat at the first sign-in.
_MIRRORED_STATES = ("active", "invited")

#: The members of one tenant organization, with the strongest role of each.
#: ``app_user`` and ``user_role`` force RLS, so the caller binds the org first.
_TENANT_MEMBERS_SQL = """
SELECT lower(u.email) AS email, u.status AS status,
       coalesce(bool_or(r.slug = 'owner'), false) AS is_owner,
       coalesce(bool_or(r.slug = 'admin'), false) AS is_admin
  FROM app_user u
  LEFT JOIN user_role ur ON ur.user_id = u.id
  LEFT JOIN org_role r ON r.id = ur.role_id
 WHERE u.organization_id = CAST(:org AS uuid)
   AND u.status IN ('active', 'invited')
   AND u.email IS NOT NULL AND u.email <> ''
 GROUP BY lower(u.email), u.status
 ORDER BY lower(u.email)
"""


class Held(Exception):
    """The arm must not go on. The message says why, with no email in it."""


@dataclass(frozen=True)
class TenantMember:
    email: str
    status: str
    role: str


@dataclass(frozen=True)
class OrgResult:
    tenant_org: str
    console_org: str | None
    placement: str
    members: int
    added: int
    resolved: int

    def line(self) -> str:
        return (
            f"AROH-CC-AI tenant={self.tenant_org} console_org={self.console_org or 'none'} "
            f"placement={self.placement} members={self.members} added={self.added} "
            f"resolved={self.resolved}"
        )


# ── The tenant plane (read only) ────────────────────────────────────────────


def _bind_tenant(conn: Connection, org: str) -> None:
    conn.execute(text("SELECT set_config('app.tenant_id', :org, true)"), {"org": org})


def tenant_org(conn: Connection, org: str) -> tuple[str, str] | None:
    """``(slug, display_name)`` of the tenant organization, or ``None``."""
    row = conn.execute(
        text("SELECT slug, display_name FROM organization WHERE id = CAST(:org AS uuid)"),
        {"org": org},
    ).first()
    return (str(row[0]), str(row[1] or row[0])) if row else None


def tenant_members(conn: Connection, org: str) -> list[TenantMember]:
    """The active and invited members of *org*, in the Console's role words."""
    _bind_tenant(conn, org)
    out: list[TenantMember] = []
    for email, status, is_owner, is_admin in conn.execute(
        text(_TENANT_MEMBERS_SQL), {"org": org}
    ):
        role = "owner" if is_owner else "admin" if is_admin else "member"
        out.append(TenantMember(email=str(email), status=str(status), role=role))
    return out


# ── The Console plane ───────────────────────────────────────────────────────


def _split(token: str) -> tuple[str, str] | None:
    from customer_console.keys import split_key

    return split_key(token.strip()) if token.strip() else None


def check_key(conn: Connection, *, token: str, deployment_label: str,
              capabilities: Iterable[str]) -> bool:
    """True when *token* is a live key of this box with every capability."""
    from customer_console import store
    from customer_console.keys import is_deployment_key, verify_secret

    parsed = _split(token)
    if parsed is None or not is_deployment_key(parsed[0]):
        return False
    prefix, secret = parsed
    dep = store.deployment_by_label(conn, label=deployment_label)
    found = store.resolve_deployment_key(conn, prefix=prefix)
    if dep is None or found is None:
        return False
    key_dep, key_hash, caps = found
    if str(key_dep) != dep or not verify_secret(secret, key_hash):
        return False
    return set(capabilities) <= set(caps or [])


def org_of_org_key(conn: Connection, token: str) -> str:
    """The Console organization that owns the org key *token*."""
    from customer_console import store
    from customer_console.keys import verify_secret

    parsed = _split(token)
    if parsed is None:
        raise Held("the org key of the box is missing, so the Dewin org is unknown")
    prefix, secret = parsed
    found = store.resolve_key(conn, prefix=prefix)
    if found is None or not verify_secret(secret, found[1]):
        raise Held("the org key of the box is not a live key of the Console")
    return str(found[0])


def ensure_placed(conn: Connection, *, org_id: str, deployment_id: str) -> str:
    """``present`` or ``new``. A placement on another box holds the arm."""
    from customer_console import store

    now = store.current_placement(conn, org_id=org_id)
    if now == deployment_id:
        return "present"
    if now is not None:
        # Never a move: a move is a separate operator act (D46.6 item 4).
        raise Held(f"the Console org {org_id} is placed on another deployment")
    store.place_organization(conn, org_id=org_id, deployment_id=deployment_id)
    return "new"


def add_memberships(conn: Connection, *, org_id: str,
                    members: Iterable[TenantMember]) -> int:
    """Add a membership for each member that has none. Never changes a row."""
    from customer_console import store

    added = 0
    for m in members:
        identity = store.ensure_identity(conn, email=m.email)
        row = conn.execute(
            text(
                """
                INSERT INTO org_membership
                    (organization_id, user_identity_id, role, status, joined_at)
                VALUES (CAST(:org AS uuid), CAST(:identity AS uuid), :role, :status,
                        CASE WHEN :status = 'active' THEN now() END)
                ON CONFLICT (organization_id, user_identity_id) DO NOTHING
                RETURNING organization_id
                """
            ),
            {"org": org_id, "identity": identity, "role": m.role, "status": m.status},
        ).first()
        added += row is not None
    return added


def resolved_count(conn: Connection, *, deployment_id: str, org_id: str,
                   members: Iterable[TenantMember]) -> int:
    """How many members resolve to exactly *org_id*, with AI allowed.

    The predicate is the Router's own read (``store.deployment_visible_orgs``)
    and its own lifecycle gate (``lifecycle.capabilities_of``), so this proof
    and the Router cannot disagree.
    """
    from customer_console import store
    from customer_console.lifecycle import capabilities_of

    ok = 0
    for m in members:
        visible = store.deployment_visible_orgs(
            conn, deployment_id=deployment_id, email=m.email
        )
        if (
            len(visible) == 1
            and visible[0]["organization_id"] == org_id
            and capabilities_of(str(visible[0].get("status") or "trial")).can_use_ai
        ):
            ok += 1
    return ok


def ensure_slug_org(conn: Connection, *, slug: str, name: str) -> str:
    """The Console org with the tenant's slug, made when it is missing."""
    from customer_console import store

    return store.ensure_organization(conn, slug=slug, name=name)


# ── The commands ────────────────────────────────────────────────────────────


def mirror(console: Engine, tenant: Engine, *, deployment_label: str,
           key_org: str | None, slug_orgs: list[str], org_key: str,
           out: TextIO) -> bool:
    """Mirror and prove. True when every named org is proven."""
    from customer_console import store

    held: list[str] = []
    with console.begin() as cc:
        dep = store.deployment_by_label(cc, label=deployment_label)
    if dep is None:
        print(f"held: no Console deployment {deployment_label}", file=out)
        return False

    jobs: list[tuple[str, str]] = []
    if key_org:
        jobs.append(("key", key_org))
    jobs.extend(("slug", o) for o in slug_orgs if o != key_org)
    if not jobs:
        print("held: no tenant organization is named for the deployment arm", file=out)
        return False

    for kind, org in jobs:
        with tenant.begin() as tc:
            facts = tenant_org(tc, org)
            members = tenant_members(tc, org) if facts else []
        if facts is None:
            if kind == "key":
                held.append(f"the tenant org {org} of the org key is not in the database")
            print(OrgResult(org, None, "absent", 0, 0, 0).line(), file=out)
            continue
        try:
            # One transaction for each org: its writes and its proof.
            with console.begin() as cc:
                if kind == "key":
                    console_org = org_of_org_key(cc, org_key)
                else:
                    console_org = ensure_slug_org(cc, slug=facts[0], name=facts[1])
                placement = ensure_placed(cc, org_id=console_org, deployment_id=dep)
                added = add_memberships(cc, org_id=console_org, members=members)
                resolved = resolved_count(
                    cc, deployment_id=dep, org_id=console_org, members=members
                )
        except Held as exc:
            held.append(str(exc))
            print(OrgResult(org, None, "held", len(members), 0, 0).line(), file=out)
            continue
        print(OrgResult(org, console_org, placement, len(members), added, resolved).line(),
              file=out)
        if not members:
            held.append(f"the tenant org {org} has no active member to prove")
        elif resolved != len(members):
            held.append(
                f"{len(members) - resolved} of {len(members)} members of {org} do not "
                "resolve to exactly one Console org with AI"
            )

    if held:
        print("held: " + "; ".join(held), file=out)
        return False
    print("armed", file=out)
    return True


def _tenant_engine() -> Engine:
    db = os.environ.get("POSTGRES_DB", "").strip()
    if not db:
        raise SystemExit("POSTGRES_DB is not set")
    # libpq reads PGHOST, PGUSER, PGPASSWORD, PGSSLMODE and PGSSLROOTCERT.
    return create_engine(f"postgresql+psycopg:///{db}", future=True)


def _console_engine() -> Engine:
    url = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()
    if not url:
        raise SystemExit("CUSTOMER_CONSOLE_DATABASE_URL is not set")
    return create_engine(url, future=True)


def _org_id(raw: str) -> str:
    v = raw.strip().lower()
    if not _UUID.match(v):
        raise argparse.ArgumentTypeError(f"{raw!r} is not an org id")
    return v


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="aroh_console_ai_arm")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check-key")
    c.add_argument("--deployment-label", required=True)
    c.add_argument("--capabilities", required=True)
    m = sub.add_parser("mirror")
    m.add_argument("--deployment-label", required=True)
    m.add_argument("--key-org", type=_org_id)
    m.add_argument("--slug-org", type=_org_id, action="append", default=[])
    return ap


def main(argv: list[str] | None = None, *, stdin: TextIO = sys.stdin,
         out: TextIO = sys.stdout, console: Engine | None = None,
         tenant: Engine | None = None) -> int:
    args = _parser().parse_args(argv)
    secret_in = stdin.read().strip()
    console = console or _console_engine()
    if args.command == "check-key":
        caps = [c.strip() for c in args.capabilities.split(",") if c.strip()]
        with console.begin() as cc:
            live = check_key(cc, token=secret_in, deployment_label=args.deployment_label,
                             capabilities=caps)
        print("live" if live else "absent", file=out)
        return 0
    tenant = tenant or _tenant_engine()
    mirror(console, tenant, deployment_label=args.deployment_label, key_org=args.key_org,
           slug_orgs=args.slug_org, org_key=secret_in, out=out)
    return 0


if __name__ == "__main__":  # pragma: no cover - the shell entry point
    sys.exit(main())
