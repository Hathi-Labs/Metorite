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
their members first and then proves each one resolves. Every organization has
the same rules, so Kaveri has a Console org of its own (task 6350).

Three commands:

``check-key``
    Read a deployment token on stdin. Print ``live`` when it is a live key of
    the named box with every named capability and no extra ``provision``,
    else ``absent``. It prints nothing of the token.

``retire``
    Read the token of a key that a new key replaced. Revoke it when it is a
    live key of the named box. Print ``retired`` or ``kept``.

``mirror``
    Read the org key of the box on stdin. Each tenant organization maps to
    its OWN Console organization, as on Metorite. The key org (``--key-org``,
    Dewin) keeps the Console org of the org key. Each ``--slug-org`` (the
    Kaveri demo) maps to the Console org with its tenant slug, the join key of
    ``console_resolve._ORG_BY_SLUG_SQL``. When no such org exists, the tool
    makes it through the Console's own provision door
    (``customer_console.main.provision``, the deployment arm). That door
    writes the trial, the core seats and the starter credits once. Then each
    member mirrors with their own tenant role. Last, the tool deletes each row
    of a slug org member in the Console org of the key org, unless that person
    is also a key org member (Ishaan, task 6350). Then it proves that the
    members resolve to exactly one Console org, with AI. A member who also has
    a second Console org on this box is counted as ``skipped`` (task 7300), and
    the Router decides about that person at each call. The key org may have such
    members only when ``GATEWAY_OPERATOR_ORG_ALIASES`` pairs it with the Console
    org of the org key. Else each member must resolve. Only the key org decides about the key. A slug org that
    does not pass is named on a ``not-proven`` line, and the box still arms.
    Print one ``AROH-CC-AI``
    line for each tenant organization, then ``armed`` or ``held: <reason>``
    as the last line. The other writes: a placement where none exists, a
    membership where none exists, and a RAISE of a membership to the tenant's
    facts (``invited`` to ``active``, a lower role to a higher one). It never
    lowers a role or a status, never touches a suspended or removed
    membership, never moves a placement, and writes no credit and no seat
    outside the provision door. It holds on an app box.

Each value it prints is an id or a count. It prints no email and no token.

Env: ``CUSTOMER_CONSOLE_DATABASE_URL`` for the Console, and the libpq names
(``PGHOST``, ``PGUSER``, ``PGPASSWORD``, ``PGSSLMODE``, ``PGSSLROOTCERT``) with
``POSTGRES_DB`` for the tenant database, as ``deploy.sh`` step 8c reads it.
``GATEWAY_OPERATOR_ORG_ALIASES`` names the Console org of the key org.

Fence: ``tests/unit/test_aroh_console_ai_arm.py``.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass, replace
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
    deleted: int = 0
    skipped: int = 0

    def line(self) -> str:
        return (
            f"AROH-CC-AI tenant={self.tenant_org} console_org={self.console_org or 'none'} "
            f"placement={self.placement} members={self.members} added={self.added} "
            f"resolved={self.resolved} raised={self.raised} deleted={self.deleted} "
            f"skipped={self.skipped}"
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


def tenant_emails(conn: Connection, org: str) -> set[str]:
    """Every email of *org*, in any status. A row of one of them is never deleted."""
    _bind_tenant(conn, org)
    return {
        str(e) for (e,) in conn.execute(
            text("SELECT DISTINCT lower(email) FROM app_user "
                 "WHERE organization_id = CAST(:org AS uuid) AND email IS NOT NULL"),
            {"org": org},
        )
    }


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
    # Task 6336: the Aroh box asks for provision only while the key
    # aroh-self-signup is on, because then the signup mirrors each new org onto
    # the Console, as on Metorite. With sign-up off it keeps a narrow key.
    # Task 6975: door_redeem has the same rule, by the key aroh-operator-ticket.
    return need <= have and not ({"provision", "door_redeem"} & (have - need))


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


def add_memberships(conn: Connection, *, org_id: str,
                    members: Iterable[TenantMember]) -> tuple[int, int]:
    """Add a membership for each member that has none, and raise the rest.

    Returns ``(added, raised)``. A raise follows the tenant: an invited member
    who became active, or a member who became an admin (review of task 5999).
    """
    from customer_console import store

    added = raised = 0
    for m in members:
        identity = store.ensure_identity(conn, email=m.email)
        row = conn.execute(
            text(_UPSERT_SQL),
            {"org": org_id, "identity": identity, "role": m.role, "status": m.status},
        ).first()
        if row is None:
            continue
        if row[0]:
            added += 1
        else:
            raised += 1
    return added, raised


def console_org_by_slug(conn: Connection, slug: str) -> str | None:
    """The Console org with this slug, or ``None``. The slug is the join key of
    Metorite (``acb_auth.console_resolve._ORG_BY_SLUG_SQL``, spec §6(k))."""
    row = conn.execute(text("SELECT id FROM organization WHERE slug = :s"), {"s": slug}).first()
    return str(row[0]) if row else None


def provision_owner(members: Iterable[TenantMember]) -> str | None:
    """The owner for the provision door: the first owner by email, else the
    first admin by email. Active before invited. ``None`` when neither exists."""
    ranked = sorted(members, key=lambda m: (m.status != "active", m.email))
    for role in ("owner", "admin"):
        for m in ranked:
            if m.role == role:
                return m.email
    return None


def provision_console_org(*, deployment_id: str, slug: str, name: str,
                          members: list[TenantMember]) -> str:
    """Make the Console org of a tenant through the Console's own provision door.

    🔴 The SAME function that ``POST /orgs/provision`` runs for a self-signup
    on Metorite, in its deployment arm: it places the org on this box, grants
    the core seats once, writes the owner, the trial and the starter credits
    once. The box key has no ``provision`` capability (task 6336 owns that
    hold), so the tool calls the function in this process, as the deployment.
    The core seats are the count of the tenant's active and invited members.
    """
    from customer_console.auth import DeploymentCaller
    from customer_console.main import ProvisionRequest, provision
    from fastapi import HTTPException

    owner = provision_owner(members)
    if owner is None:
        raise Held(f"the tenant org {slug} has no owner and no admin to provision")
    caller = DeploymentCaller(deployment_id=deployment_id, key_prefix="aroh_console_ai_arm",
                              capabilities=frozenset({"provision"}))
    req = ProvisionRequest(slug=slug, name=name, owner_email=owner,
                           core_seats=max(1, len(members)))
    try:
        body = provision(req, caller, None)  # type: ignore[arg-type]
    except HTTPException as exc:
        raise Held(f"the Console refused to provision {slug}: HTTP {exc.status_code}") from exc
    except Exception as exc:
        # A validation or database error would otherwise end the tool with a
        # traceback and no verdict line. The arm still holds, but the line
        # names the cause (verifier note, task 6350).
        raise Held(f"the provision of {slug} failed: {type(exc).__name__}") from exc
    return str(body["organization_id"])


#: The rows of the slug org members in the Console org of the key org. 🔴 A
#: person who is also a key org member keeps the row, in any status.
_STALE_ROWS_SQL = """
SELECT m.user_identity_id
  FROM org_membership m
  JOIN user_identity ui ON ui.id = m.user_identity_id
 WHERE m.organization_id = CAST(:org AS uuid)
   AND lower(ui.email::text) = ANY(:drop)
   AND NOT (lower(ui.email::text) = ANY(:keep))
"""


def drop_slug_rows(conn: Connection, *, key_console_org: str, members: Iterable[TenantMember],
                   keep_emails: set[str]) -> int:
    """Delete the rows of slug org members in the Console org of the key org.

    Ishaan decided it (task 6350): one Console org for each tenant org. A
    ``removed`` row is not enough, because ``deployment_visible_orgs`` does
    not read the status. A live seat of such a row is released first, as
    ``store.remove_member`` does, so it does not count against the cap.
    Returns how many rows it deleted.
    """
    drop = sorted({m.email for m in members} - keep_emails)
    if not drop:
        return 0
    ids = [str(r[0]) for r in conn.execute(
        text(_STALE_ROWS_SQL),
        {"org": key_console_org, "drop": drop, "keep": sorted(keep_emails)},
    )]
    if not ids:
        return 0
    params = {"org": key_console_org, "ids": ids}
    conn.execute(text(
        "UPDATE seat_assignment SET released_at = now() "
        "WHERE organization_id = CAST(:org AS uuid) "
        "AND user_identity_id = ANY(CAST(:ids AS uuid[])) AND released_at IS NULL"), params)
    return conn.execute(text(
        "DELETE FROM org_membership WHERE organization_id = CAST(:org AS uuid) "
        "AND user_identity_id = ANY(CAST(:ids AS uuid[]))"), params).rowcount


def resolved_count(conn: Connection, *, deployment_id: str, org_id: str,
                   members: Iterable[TenantMember]) -> int:
    """How many members resolve to exactly *org_id*, with AI allowed."""
    return proof_counts(conn, deployment_id=deployment_id, org_id=org_id, members=members)[0]


def proof_counts(conn: Connection, *, deployment_id: str, org_id: str,
                 members: Iterable[TenantMember]) -> tuple[int, int]:
    """``(resolved, skipped)`` of the members, for *org_id*.

    **Resolved:** the member resolves to exactly *org_id*, with AI allowed. The
    predicate is the Router's own read (``store.deployment_visible_orgs``)
    and its own lifecycle gate (``lifecycle.capabilities_of``) for a box with
    no app. ``mirror`` holds on an app box, where the Router reads app seats.

    **Skipped** (task 7300): the member has a row in *org_id*, and also a second
    org on this box. That is a fact about one person, and not about the key. The
    Router and the landing decide about that person at each call. No member is
    skipped when *org_id* itself may not use AI.
    """
    from customer_console import store
    from customer_console.lifecycle import capabilities_of

    # The box sends the slug of the org of the person with each call.
    row = conn.execute(
        text("SELECT slug, status FROM organization WHERE id = CAST(:org AS uuid)"),
        {"org": org_id},
    ).first()
    if row is None:
        return 0, 0
    slug = str(row[0])
    org_has_ai = capabilities_of(str(row[1] or "trial")).can_use_ai
    ok = skipped = 0
    for m in members:
        visible = store.deployment_visible_orgs(
            conn, deployment_id=deployment_id, email=m.email, works_in=slug
        )
        if (
            len(visible) == 1
            and visible[0]["organization_id"] == org_id
            and capabilities_of(str(visible[0].get("status") or "trial")).can_use_ai
        ):
            ok += 1
        elif (
            org_has_ai
            and any(v["organization_id"] != org_id for v in visible)
            and store.has_membership_row(
                conn, deployment_id=deployment_id, email=m.email, slug=slug)
        ):
            skipped += 1
    return ok, skipped


def key_is_named(conn: Connection, *, console_org: str, tenant_org_id: str) -> bool:
    """True when ``GATEWAY_OPERATOR_ORG_ALIASES`` pairs the two orgs.

    It is the setting that the landing reads too. The proof does not trust equal
    slugs, because the Console can hold another company with that slug.
    """
    from acb_auth.org_aliases import console_org_aliases

    slug = conn.execute(
        text("SELECT slug FROM organization WHERE id = CAST(:org AS uuid)"), {"org": console_org}
    ).scalar_one_or_none()
    return console_org_aliases().get(str(slug)) == tenant_org_id


def _fault(res: OrgResult, *, named: bool) -> str | None:
    """Why the counts of an org do not prove it, or ``None`` when they do.

    🔴 A member is passed over only when *named* is true, so the setting of the
    box confirms the org. A wrong org key adds each member to a wrong org, and
    the counts alone cannot show that. With no such pair, each member must resolve.
    """
    if not res.members:
        return f"the tenant org {res.tenant_org} has no active member to prove"
    if res.resolved == res.members:
        return None
    if named and res.resolved and res.resolved + res.skipped == res.members:
        return None
    return (
        f"{res.members - res.resolved} of {res.members} members of {res.tenant_org} do not "
        f"resolve to exactly one Console org with AI ({res.skipped} have a second org)"
    )


def _mirror_key_org(console: Engine, *, org: str, dep: str, org_key: str,
                    members: list[TenantMember]) -> tuple[OrgResult, bool]:
    """Mirror and count the key org. Also: does the setting of the box name it?"""
    with console.begin() as cc:
        console_org = org_of_org_key(cc, org_key)
    with console.begin() as cc:
        named = key_is_named(cc, console_org=console_org, tenant_org_id=org)
    return _mirror_org(console, org=org, console_org=console_org, placement=None,
                       dep=dep, members=members), named


def _reason(org: str, exc: Exception) -> str:
    """The text of a ``Held``. Of any other error only the type name leaves."""
    return str(exc) if isinstance(exc, Held) else f"the job of {org} failed: {type(exc).__name__}"


def _clear_key_org(console: Engine, *, org_key: str, slug: str, members: list[TenantMember],
                   keep_emails: set[str]) -> int:
    """Take the members of a slug org out of the org of the key. Returns the count.

    🔴 It runs first, in its own transaction, and a failure HOLDS the box. A slug
    org that fails later holds nothing, so its members must not stay in the org
    of the key, which would then pay for them. The two orgs may not be one.
    """
    with console.begin() as cc:
        key_console_org = org_of_org_key(cc, org_key)
        if console_org_by_slug(cc, slug) == key_console_org:
            raise Held(f"the org key of the box is the key of {slug}")
        return drop_slug_rows(cc, key_console_org=key_console_org, members=members,
                              keep_emails=keep_emails)


def _mirror_slug_org(console: Engine, *, org: str, dep: str, facts: tuple[str, str],
                     members: list[TenantMember]) -> OrgResult:
    """Mirror and count a slug org. The provision door makes it when it is missing."""
    placement = None
    with console.begin() as cc:
        console_org = console_org_by_slug(cc, facts[0])
    if console_org is None:
        # Its own transaction, as on the door. A second run finds it.
        console_org = provision_console_org(
            deployment_id=dep, slug=facts[0], name=facts[1], members=members)
        placement = "provisioned"
    return _mirror_org(console, org=org, console_org=console_org, placement=placement,
                       dep=dep, members=members)


def _mirror_org(console: Engine, *, org: str, console_org: str, placement: str | None,
                dep: str, members: list[TenantMember]) -> OrgResult:
    """One transaction for each org: its writes and its proof."""
    with console.begin() as cc:
        now = ensure_placed(cc, org_id=console_org, deployment_id=dep)
        added, raised = add_memberships(cc, org_id=console_org, members=members)
        resolved, skipped = proof_counts(
            cc, deployment_id=dep, org_id=console_org, members=members
        )
    return OrgResult(org, console_org, placement or now, len(members), added, resolved,
                     raised, 0, skipped)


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

    # 🔴 Each tenant org maps to its OWN Console org, as on Metorite (Ishaan,
    # task 6350). The key org runs first, so the slug jobs know its emails.
    jobs: list[tuple[str, str]] = [("key", key_org)]
    jobs.extend(("slug", o) for o in slug_orgs if o != key_org)
    keep_emails: set[str] | None = None
    # What a slug org fails. The output names that org, and only the key org
    # decides about the key of the box (task 7300).
    apart: list[str] = []

    for kind, org in jobs:
        failed = held if kind == "key" else apart
        with tenant.begin() as tc:
            facts = tenant_org(tc, org)
            members = tenant_members(tc, org) if facts else []
            if facts and kind == "key":
                keep_emails = tenant_emails(tc, org)
        if facts is None:
            if kind == "key":
                held.append(f"the tenant org {org} of the org key is not in the database")
            print(OrgResult(org, None, "absent", 0, 0, 0).line(), file=out)
            continue
        deleted = 0
        try:
            if kind == "slug" and keep_emails is not None:
                deleted = _clear_key_org(console, org_key=org_key, slug=facts[0],
                                         members=members, keep_emails=keep_emails)
        except Exception as exc:
            held.append(_reason(org, exc))
            print(OrgResult(org, None, "held", len(members), 0, 0).line(), file=out)
            continue
        try:
            if kind == "key":
                res, named = _mirror_key_org(console, org=org, dep=dep, org_key=org_key,
                                             members=members)
            else:
                res, named = _mirror_slug_org(console, org=org, dep=dep, facts=facts,
                                              members=members), True
        except Exception as exc:
            failed.append(_reason(org, exc))
            print(OrgResult(org, None, "held", len(members), 0, 0, 0, deleted).line(), file=out)
            continue
        print(replace(res, deleted=deleted).line(), file=out)
        why_not = _fault(res, named=named)
        if why_not:
            failed.append(why_not)

    for why in apart:
        print(f"AROH-CC-AI not-proven: {why}", file=out)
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
