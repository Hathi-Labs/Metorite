"""Run the Aroh manufacturing demo seed: Kaveri Precision Industries.

    uv run python -m scripts.demo_seed.aroh_mfg.run [--local] [--only <mod>] [--reset-only]

Steps: the guard, the context, the foundation (the organization and its
members), then each slice module in a fixed order: ``reset(ctx)``, then
``seed(ctx)``. Last, ``verify(ctx)`` of each, and the counts. A slice module
that does not exist yet prints ``skip <name>``. Any error exits non-zero.

The foundation is here. It writes the organization (fixed id ``world.ORG_ID``)
through ``provision_organization``, the OWNER's membership and the members.
It never moves the OWNER out of another organization.
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from types import ModuleType
from typing import Any

from . import guard, world
from .ctx import Ctx, dsn_from, sid

#: The slice modules, in seed order. A slice never edits this list.
MODULES: tuple[str, ...] = (
    "people", "work", "email", "crm", "knowledge", "approvals", "chat",
    "team_chats", "whatsapp", "artifacts", "studio",
)

PACKAGE = __package__ or "scripts.demo_seed.aroh_mfg"


class FoundationError(RuntimeError):
    """The foundation refused to write, or its result is wrong."""


# ── Slice modules ────────────────────────────────────────────────────────

def load_modules(names: Sequence[str],
                 importer: Callable[[str], ModuleType] = importlib.import_module,
                 out: Callable[[str], None] = print) -> list[tuple[str, ModuleType]]:
    """Import each slice module. Skip one that does not exist.

    Only a missing module ITSELF is a skip. A module that exists and fails to
    import (a missing dependency, a syntax error) raises.
    """
    loaded = []
    for name in names:
        full = f"{PACKAGE}.{name}"
        try:
            mod = importer(full)
        except ModuleNotFoundError as exc:
            if exc.name not in (full, name):
                raise
            out(f"skip {name}")
            continue
        loaded.append((name, mod))
    return loaded


# ── The foundation ───────────────────────────────────────────────────────

def _held_elsewhere(conn: Any, emails: Sequence[str]) -> dict[str, list[str]]:
    """For each address that another organization holds: the slugs of those orgs.

    Two reads. ``org_membership`` joined to ``user_identity`` is RLS-exempt, so
    one read sees every organization. ``app_user`` is FORCE-RLS'd, so the
    second read binds each other organization in turn, then binds Kaveri back.
    """
    org = str(world.ORG_ID)
    keys = [e.lower() for e in emails]
    held: dict[str, set[str]] = {}
    for email, slug in conn.execute(
        "SELECT lower(ui.email), o.slug FROM user_identity ui "
        "JOIN org_membership m ON m.user_id = ui.id "
        "JOIN organization o ON o.id = m.organization_id "
        "WHERE lower(ui.email) = ANY(%s) AND m.organization_id <> %s "
        "AND m.status <> 'removed'",
        (keys, org),
    ).fetchall():
        held.setdefault(email, set()).add(slug)
    others = conn.execute(
        "SELECT id::text, slug FROM organization WHERE id <> %s", (org,)
    ).fetchall()
    try:
        for oid, slug in others:
            conn.execute("SELECT set_config('app.tenant_id', %s, false)", (oid,))
            for (email,) in conn.execute(
                "SELECT lower(email) FROM app_user WHERE lower(email) = ANY(%s) "
                "AND organization_id = %s", (keys, oid),
            ).fetchall():
                held.setdefault(email, set()).add(slug)
    finally:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (org,))
    return {e: sorted(v) for e, v in held.items()}


def _owner_elsewhere(conn: Any) -> list[str]:
    """The slugs of the other organizations that hold the OWNER."""
    return _held_elsewhere(conn, [world.OWNER.email]).get(world.OWNER.email.lower(), [])


def _members_elsewhere(conn: Any) -> None:
    """Raise when another organization holds a PEOPLE address. Writes nothing."""
    held = _held_elsewhere(conn, [p.email for p in world.PEOPLE])
    if held:
        first = sorted(held)[0]
        raise FoundationError(
            f"member {first} already belongs to org {', '.join(held[first])}; "
            f"not moving {len(held)} member(s)")


def _bridge_role(conn: Any, user_id: Any, ident: Any) -> None:
    """Set user_role.user_identity_id where it is NULL, as provisioning.py's
    identity mirror does, so the role leg finds the roles after IDENTITY_CUTOVER."""
    conn.execute(
        "UPDATE user_role SET user_identity_id = %s "
        "WHERE user_id = %s AND user_identity_id IS NULL",
        (ident, user_id),
    )


def _identity(conn: Any, email: str, name: str, key: str, rename: bool) -> Any:
    """The user_identity id for an address. A new row takes the sid() id."""
    action = "UPDATE SET display_name = EXCLUDED.display_name" if rename else "NOTHING"
    conn.execute(
        "INSERT INTO user_identity (id, email, display_name) VALUES (%s, %s, %s) "
        f"ON CONFLICT (lower(email)) DO {action}",
        (sid("identity", key), email, name),
    )
    return conn.execute(
        "SELECT id FROM user_identity WHERE lower(email) = lower(%s)", (email,)
    ).fetchone()[0]


def ensure_org(ctx: Ctx) -> bool:
    """Make the organization and the OWNER's membership. True when it was new.

    The OWNER check comes BEFORE any write. When he belongs to another
    organization, this raises and writes nothing.
    """
    conn = ctx.conn
    c = world.COMPANY
    elsewhere = _owner_elsewhere(conn)
    if elsewhere:
        raise FoundationError(
            f"owner already belongs to org {', '.join(elsewhere)}; not moving him")
    _members_elsewhere(conn)

    row = conn.execute(
        "SELECT id::text FROM organization WHERE slug = %s", (c.slug,)
    ).fetchone()
    if row and row[0] != str(c.org_id):
        raise FoundationError(
            f"org {c.slug!r} exists with id {row[0]}, not the fixed id {c.org_id}")
    # Only an ACTIVE owner row counts. A removed or suspended one goes back
    # through provisioning, which sets it active again.
    has_owner = bool(row) and bool(conn.execute(
        "SELECT 1 FROM app_user WHERE lower(email) = lower(%s) AND organization_id = %s "
        "AND status = 'active'",
        (world.OWNER.email, str(c.org_id)),
    ).fetchone())
    created = not row
    if not has_owner:
        with conn.transaction():
            if created:
                # The fixed id first, so provision_organization (ON CONFLICT
                # (slug) DO NOTHING) adopts it. Flags name this id (S7).
                conn.execute(
                    "INSERT INTO organization (id, slug, display_name, domain) "
                    "VALUES (%s, %s, %s, %s)",
                    (str(c.org_id), c.slug, c.name, c.domain),
                )
            try:
                conn.execute(
                    "SELECT provision_organization(%s, %s, %s, %s)::text",
                    (c.slug, c.name, world.OWNER.email, c.domain),
                )
            except Exception as exc:
                if getattr(exc, "sqlstate", None) == "P1001":
                    raise FoundationError(
                        "owner already belongs to another org; not moving him"
                    ) from exc
                raise
    ctx.bind()
    ident = _identity(conn, world.OWNER.email, world.OWNER.name, "owner", rename=False)
    owner = conn.execute(
        "UPDATE app_user SET display_name = %s, status = 'active' "
        "WHERE lower(email) = lower(%s) AND organization_id = %s RETURNING id",
        (world.OWNER.name, world.OWNER.email, str(c.org_id)),
    ).fetchone()
    if not owner:
        raise FoundationError("provisioning made no owner row in the org")
    _bridge_role(conn, owner[0], ident)
    # With IDENTITY_CUTOVER on, the gateway finds the org through this row.
    conn.execute(
        "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
        "VALUES (%s, %s, 'active', now()) "
        "ON CONFLICT (organization_id, user_id) DO UPDATE SET status = 'active'",
        (str(c.org_id), ident),
    )
    return created


def seed_members(ctx: Ctx) -> int:
    """Upsert every PEOPLE entry as an active member. Returns the count."""
    conn = ctx.conn
    org = str(world.ORG_ID)
    member_role = conn.execute(
        "SELECT id FROM org_role WHERE organization_id = %s AND slug = 'member'",
        (org,),
    ).fetchone()
    if not member_role:
        raise FoundationError("the org has no 'member' role: provisioning failed")
    member_role = member_role[0]
    _members_elsewhere(conn)
    for p in world.PEOPLE:
        existing = conn.execute(
            "SELECT id, organization_id::text FROM app_user WHERE lower(email) = lower(%s)",
            (p.email,),
        ).fetchone()
        if existing and existing[1] != org:
            raise FoundationError(
                f"member {p.email} already belongs to org {existing[1]}; not moving them")
        ident = _identity(conn, p.email, p.name, p.key, rename=True)
        if existing:
            user_id = existing[0]
            conn.execute(
                "UPDATE app_user SET display_name = %s, status = 'active' WHERE id = %s",
                (p.name, user_id),
            )
        else:
            user_id = conn.execute(
                "INSERT INTO app_user (id, email, display_name, role, organization_id, "
                "status, joined_at) VALUES (%s, %s, %s, 'employee', %s, 'active', now()) "
                "RETURNING id",
                (sid("app_user", p.key), p.email, p.name, org),
            ).fetchone()[0]
        conn.execute(
            "INSERT INTO user_role (user_id, role_id, assigned_by, user_identity_id) "
            "VALUES (%s, %s, 'aroh-demo-seed', %s) ON CONFLICT DO NOTHING",
            (user_id, member_role, ident),
        )
        _bridge_role(conn, user_id, ident)
        conn.execute(
            "INSERT INTO org_membership (organization_id, user_id, status, joined_at) "
            "VALUES (%s, %s, 'active', now()) "
            "ON CONFLICT (organization_id, user_id) DO UPDATE SET status = 'active'",
            (org, ident),
        )
    return len(world.PEOPLE)


def owner_memberships(conn: Any) -> list[str]:
    """The organization ids of the OWNER's ACTIVE memberships (RLS-exempt read)."""
    return [r[0] for r in conn.execute(
        "SELECT m.organization_id::text FROM user_identity ui "
        "JOIN org_membership m ON m.user_id = ui.id "
        "WHERE lower(ui.email) = lower(%s) AND m.status = 'active'",
        (world.OWNER.email,),
    ).fetchall()]


def verify_foundation(ctx: Ctx) -> dict[str, int]:
    conn = ctx.conn
    org = str(world.ORG_ID)
    emails = [world.OWNER.email.lower(), *(p.email.lower() for p in world.PEOPLE)]
    # Only the seeded members count. A member someone adds in the app on the
    # test stack must not fail a rerun.
    members = conn.execute(
        "SELECT count(*) FROM org_membership m JOIN user_identity ui ON ui.id = m.user_id "
        "WHERE m.organization_id = %s AND m.status = 'active' "
        "AND lower(ui.email) = ANY(%s)", (org, emails),
    ).fetchone()[0]
    mine = owner_memberships(conn)
    if mine != [org]:
        raise FoundationError(
            f"the owner must have exactly ONE active membership, in {org}; has {mine}")
    owner_active = conn.execute(
        "SELECT count(*) FROM app_user WHERE lower(email) = lower(%s) "
        "AND organization_id = %s AND status = 'active'",
        (world.OWNER.email, org),
    ).fetchone()[0]
    if owner_active != 1:
        raise FoundationError("the owner's app_user row in the org is not active")
    want = len(emails)
    if members != want:
        raise FoundationError(f"{members} seeded members are active, want {want}")
    return {"members": members, "owner_memberships": len(mine)}


def seed_foundation(ctx: Ctx) -> dict[str, int]:
    ensure_org(ctx)
    seed_members(ctx)
    return verify_foundation(ctx)


# ── The OWNER of the production path (S11) ──────────────────────────────

OWNER_ENV = "AROH_DEMO_OWNER_EMAIL"
_ADDRESS = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def use_prod_owner(env: Mapping[str, str]) -> None:
    """On the production path, the OWNER is the address of ``AROH_DEMO_OWNER_EMAIL``.

    deploy.sh step 8e sets it from AROH_DEMO_PROD_OWNER of gcp.prod.conf (through
    the metadata key aroh-demo-prod-owner). The production path refuses with no
    address. The test path keeps ``world.OWNER`` and refuses the variable. The
    owner-elsewhere stop of ``ensure_org`` binds the address that is used.
    """
    email = env.get(OWNER_ENV, "")
    if not guard.is_prod(env):
        if OWNER_ENV in env:
            raise guard.GuardRefused(f"{OWNER_ENV} is only for the production path")
        return
    if not email:
        raise guard.GuardRefused(f"{OWNER_ENV} is not set on the production path")
    if not _ADDRESS.fullmatch(email):
        raise guard.GuardRefused(f"{OWNER_ENV} is not an address")
    world.use_owner_email(email)


# ── Entry point ──────────────────────────────────────────────────────────

def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Seed the Kaveri demo company.")
    p.add_argument("--local", action="store_true",
                   help="allow a scripts/dev_up.sh stack (no AROH_DEMO_STACK)")
    p.add_argument("--only", choices=MODULES, action="append",
                   help="run only this slice module (repeatable)")
    p.add_argument("--reset-only", action="store_true",
                   help="run reset(ctx) of each slice module, then stop")
    return p.parse_args(argv)


def run(args: argparse.Namespace, env: Mapping[str, str],
        open_conn: Callable[[str], Any] | None = None,
        importer: Callable[[str], ModuleType] = importlib.import_module,
        health: Callable[[str], Mapping[str, Any]] = guard.fetch_health,
        ctx_factory: Callable[..., Ctx] = Ctx.open) -> dict[str, dict[str, int]]:
    """The whole run. Returns the counts of each step. Raises on any error."""
    guard.check_env(env, args.local, health)
    if open_conn is None:
        import psycopg

        def open_conn(dsn: str) -> Any:
            return psycopg.connect(dsn, autocommit=True)

    use_prod_owner(env)
    conn = open_conn(dsn_from(env))
    guard.check_db(conn, guard.is_prod(env))
    ctx = ctx_factory(env=env, conn=conn)
    counts: dict[str, dict[str, int]] = {}
    try:
        names = args.only or MODULES
        modules = load_modules(names, importer)
        if args.reset_only:
            for name, mod in reversed(modules):
                print(f"reset {name}")
                mod.reset(ctx)
            return counts
        print("foundation:")
        counts["foundation"] = seed_foundation(ctx)
        for name, mod in modules:
            print(f"{name}:")
            mod.reset(ctx)
            mod.seed(ctx)
        for name, mod in modules:
            counts[name] = dict(mod.verify(ctx))
    finally:
        ctx.close()
    return counts


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        counts = run(args, os.environ)
    except Exception as exc:
        print(f"FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    for name, c in counts.items():
        print(f"{name}: {c}")
    print("done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
