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
import sys
from collections.abc import Callable, Mapping, Sequence
from types import ModuleType
from typing import Any

from . import guard, world
from .ctx import Ctx, dsn_from, sid

#: The slice modules, in seed order. A slice never edits this list.
MODULES: tuple[str, ...] = (
    "people", "work", "email", "crm", "knowledge", "approvals", "chat",
    "team_chats", "whatsapp", "artifacts",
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

def _owner_elsewhere(conn: Any) -> list[str]:
    """The slugs of the other organizations that hold the OWNER.

    Two reads. ``org_membership`` joined to ``user_identity`` is RLS-exempt, so
    one read sees every organization. ``app_user`` is FORCE-RLS'd, so the
    second read binds each other organization in turn, then binds Kaveri back.
    """
    email = world.OWNER.email
    org = str(world.ORG_ID)
    slugs = {r[0] for r in conn.execute(
        "SELECT o.slug FROM user_identity ui "
        "JOIN org_membership m ON m.user_id = ui.id "
        "JOIN organization o ON o.id = m.organization_id "
        "WHERE lower(ui.email) = lower(%s) AND m.organization_id <> %s "
        "AND m.status <> 'removed'",
        (email, org),
    ).fetchall()}
    others = conn.execute(
        "SELECT id::text, slug FROM organization WHERE id <> %s", (org,)
    ).fetchall()
    try:
        for oid, slug in others:
            conn.execute("SELECT set_config('app.tenant_id', %s, false)", (oid,))
            if conn.execute(
                "SELECT 1 FROM app_user WHERE lower(email) = lower(%s) "
                "AND organization_id = %s", (email, oid),
            ).fetchone():
                slugs.add(slug)
    finally:
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (org,))
    return sorted(slugs)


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

    row = conn.execute(
        "SELECT id::text FROM organization WHERE slug = %s", (c.slug,)
    ).fetchone()
    if row and row[0] != str(c.org_id):
        raise FoundationError(
            f"org {c.slug!r} exists with id {row[0]}, not the fixed id {c.org_id}")
    has_owner = bool(row) and bool(conn.execute(
        "SELECT 1 FROM app_user WHERE lower(email) = lower(%s) AND organization_id = %s",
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
    conn.execute(
        "UPDATE app_user SET display_name = %s WHERE lower(email) = lower(%s) "
        "AND organization_id = %s",
        (world.OWNER.name, world.OWNER.email, str(c.org_id)),
    )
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
    for p in world.PEOPLE:
        ident = _identity(conn, p.email, p.name, p.key, rename=True)
        existing = conn.execute(
            "SELECT id FROM app_user WHERE lower(email) = lower(%s)", (p.email,)
        ).fetchone()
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
    want = len(emails)
    if members != want:
        raise FoundationError(f"{members} seeded members are active, want {want}")
    return {"members": members, "owner_memberships": len(mine)}


def seed_foundation(ctx: Ctx) -> dict[str, int]:
    ensure_org(ctx)
    seed_members(ctx)
    return verify_foundation(ctx)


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

    conn = open_conn(dsn_from(env))
    guard.check_db(conn)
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
