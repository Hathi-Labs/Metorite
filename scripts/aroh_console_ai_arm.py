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

Three commands:

``check-key``
    Read a deployment token on stdin. Print ``live`` when it is a live key of
    the named box with every named capability and no extra ``provision``,
    else ``absent``. It prints nothing of the token.

``retire``
    Read the token of a key that a new key replaced. Revoke it when it is a
    live key of the named box. Print ``retired`` or ``kept``.

``mirror``
    Read the org key of the box on stdin. Every named tenant organization
    (``--key-org`` and each ``--slug-org``) joins the ONE Console organization
    of that org key, so that organization pays as it did before the arm. A
    member of a ``--slug-org`` joins as a plain ``member`` only. Then
    prove each member resolves to exactly that organization, with AI. Print
    one ``AROH-CC-AI`` line for each tenant organization, then ``armed`` or
    ``held: <reason>`` as the last line. The writes: a placement where none
    exists, a membership where none exists, and a RAISE of a membership to
    the tenant's facts (``invited`` to ``active``, a lower role to a higher
    one). It never lowers a role or a status, never touches a suspended or
    removed membership, never moves a placement, makes no organization, and
    writes no credit and no seat. It holds on an app box.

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
    raised: int = 0

    def line(self) -> str:
        return (
            f"AROH-CC-AI tenant={self.tenant_org} console_org={self.console_org or 'none'} "
            f"placement={self.placement} members={self.members} added={self.added} "
            f"resolved={self.resolved} raised={self.raised}"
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
    need, have = set(capabilities), set(caps or [])
    # A key with provision that this box did not ask for counts as absent, so
    # the box mints a key with exactly the asked set (review of task 5999).
    # Task 6336: the Aroh box now asks for provision on purpose. The signup
    # mirrors the new org, and CUSTOMER_CONSOLE_SIGNUP_STARTS_SUSPENDED=true
    # in the Console env starts it suspended, so it gets no AI until an
    # operator resumes it. A box that does not ask for provision keeps a
    # narrow key.
    return need <= have and not ({"provision"} & (have - need))


def retire_key(conn: Connection, *, token: str, deployment_label: str) -> bool:
    """Revoke *token* when it is a live key of this box. True when revoked."""
    from customer_console import store
    from customer_console.keys import is_deployment_key

    parsed = _split(token)
    if parsed is None or not is_deployment_key(parsed[0]):
        return False
    dep = store.deployment_by_label(conn, label=deployment_label)
    found = store.resolve_deployment_key(conn, prefix=parsed[0])
    if dep is None or found is None or str(found[0]) != dep:
        return False
    return store.revoke_deployment_key(conn, prefix=parsed[0])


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


#: The rank of a Console role. The mirror only ever raises a role.
_RANK_SQL = "CASE {col} WHEN 'owner' THEN 2 WHEN 'admin' THEN 1 ELSE 0 END"

#: Insert a membership, or RAISE an existing one to the tenant's facts:
#: ``invited`` to ``active``, and a lower role to a higher one. It never lowers
#: a role or a status, and it never touches a ``suspended`` or ``removed`` row,
#: because those are an operator's acts.
_UPSERT_SQL = f"""
INSERT INTO org_membership AS m
    (organization_id, user_identity_id, role, status, joined_at)
VALUES (CAST(:org AS uuid), CAST(:identity AS uuid), :role, :status,
        CASE WHEN :status = 'active' THEN now() END)
ON CONFLICT (organization_id, user_identity_id) DO UPDATE SET
    status = CASE WHEN m.status = 'invited' AND EXCLUDED.status = 'active'
                  THEN 'active' ELSE m.status END,
    joined_at = CASE WHEN m.status = 'invited' AND EXCLUDED.status = 'active'
                     THEN coalesce(m.joined_at, now()) ELSE m.joined_at END,
    role = CASE WHEN {_RANK_SQL.format(col='EXCLUDED.role')} > {_RANK_SQL.format(col='m.role')}
                THEN EXCLUDED.role ELSE m.role END
WHERE m.status IN ('active', 'invited')
  AND ((m.status = 'invited' AND EXCLUDED.status = 'active')
       OR {_RANK_SQL.format(col='EXCLUDED.role')} > {_RANK_SQL.format(col='m.role')})
RETURNING (xmax = 0) AS inserted
"""


#: A member of a guest org (the Kaveri demo) joins the paying org as a plain
#: member, and an existing row is never changed.
_GUEST_INSERT_SQL = """
INSERT INTO org_membership (organization_id, user_identity_id, role, status, joined_at)
VALUES (CAST(:org AS uuid), CAST(:identity AS uuid), 'member', :status,
        CASE WHEN :status = 'active' THEN now() END)
ON CONFLICT (organization_id, user_identity_id) DO NOTHING
RETURNING true AS inserted
"""


def add_memberships(conn: Connection, *, org_id: str, members: Iterable[TenantMember],
                    guest: bool = False) -> tuple[int, int]:
    """Add a membership for each member that has none, and raise the rest.

    Returns ``(added, raised)``. A raise follows the tenant: an invited member
    who became active, or a member who became an admin (review of task 5999).

    With *guest*, the members come from another tenant org (the Kaveri demo)
    and the Console org is Dewin's. 🔴 Then each new row is a plain ``member``
    and no row is raised, so a Kaveri owner never becomes an owner or a seat
    admin of the paying org (second review of task 5999).
    """
    from customer_console import store

    added = raised = 0
    for m in members:
        identity = store.ensure_identity(conn, email=m.email)
        row = conn.execute(
            text(_GUEST_INSERT_SQL if guest else _UPSERT_SQL),
            {"org": org_id, "identity": identity, "role": m.role, "status": m.status},
        ).first()
        if row is None:
            continue
        if row[0]:
            added += 1
        else:
            raised += 1
    return added, raised


def resolved_count(conn: Connection, *, deployment_id: str, org_id: str,
                   members: Iterable[TenantMember]) -> int:
    """How many members resolve to exactly *org_id*, with AI allowed.

    The predicate is the Router's own read (``store.deployment_visible_orgs``)
    and its own lifecycle gate (``lifecycle.capabilities_of``) for a box with
    no app. ``mirror`` holds on an app box, where the Router reads app seats.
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


# ── The commands ────────────────────────────────────────────────────────────


def mirror(console: Engine, tenant: Engine, *, deployment_label: str,
           key_org: str | None, slug_orgs: list[str], org_key: str,
           out: TextIO) -> bool:
    """Mirror and prove. True when every named org is proven."""
    from customer_console import store

    held: list[str] = []
    with console.begin() as cc:
        dep = store.deployment_by_label(cc, label=deployment_label)
        app = store.deployment_app(cc, deployment_id=dep) if dep else None
    if dep is None:
        print(f"held: no Console deployment {deployment_label}", file=out)
        return False
    if app is not None:
        # The Router reads app seats on an app box, not this proof.
        print(f"held: {deployment_label} is an app box", file=out)
        return False
    if not key_org:
        print("held: no tenant organization of the org key is named", file=out)
        return False

    # 🔴 Every named org joins the ONE Console org of the org key (review of
    # task 5999). Before the arm, the Kaveri demo spent through the org key, so
    # that org paid. A Console org of its own would start with no credits and
    # answer 402 once a tier is priced, and this tool never moves credits.
    jobs: list[tuple[str, str]] = [("key", key_org)]
    jobs.extend(("slug", o) for o in slug_orgs if o != key_org)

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
                console_org = org_of_org_key(cc, org_key)
                placement = ensure_placed(cc, org_id=console_org, deployment_id=dep)
                added, raised = add_memberships(cc, org_id=console_org, members=members,
                                                guest=kind == "slug")
                resolved = resolved_count(
                    cc, deployment_id=dep, org_id=console_org, members=members
                )
        except Held as exc:
            held.append(str(exc))
            print(OrgResult(org, None, "held", len(members), 0, 0).line(), file=out)
            continue
        print(OrgResult(org, console_org, placement, len(members), added, resolved,
                        raised).line(), file=out)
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
    r = sub.add_parser("retire")
    r.add_argument("--deployment-label", required=True)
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
    if args.command == "retire":
        with console.begin() as cc:
            gone = retire_key(cc, token=secret_in, deployment_label=args.deployment_label)
        print("retired" if gone else "kept", file=out)
        return 0
    tenant = tenant or _tenant_engine()
    mirror(console, tenant, deployment_label=args.deployment_label, key_org=args.key_org,
           slug_orgs=args.slug_org, org_key=secret_in, out=out)
    return 0


if __name__ == "__main__":  # pragma: no cover - the shell entry point
    sys.exit(main())
