"""SQL for the Customer Console. Fetches rows; decides nothing.

Every arithmetic and policy decision lives in :mod:`customer_console.seats` and
:mod:`customer_console.credits` as pure functions. This module's only job is to put
rows in and take rows out, so that "how many seats are free" has exactly one
implementation rather than one per caller.

⚠️ **R8 binds this file specifically.** Its subject is queries and predicates,
and hermetic fakes agree with whatever SQL they are handed — five live bugs
shipped green that way (an unencodable ``CAST(:param AS timestamptz)``; a fake
matching ``lower(col) = :param`` against NULL; a ``LEFT JOIN`` whose ``ON``
could not see its table). ``tests/unit/test_customer_console_sql.py`` runs all of it
against a real Postgres and skips loudly when none is configured.
"""

from __future__ import annotations

import json
import os
from collections.abc import Collection, Sequence
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console import lifecycle, usage_keys
from customer_console.credits import (
    LEDGER_REASON_ADJUSTMENT,
    LEDGER_REASON_DISCOUNT_REDEMPTION,
    LEDGER_REASON_GRANT,
    LEDGER_REASON_HOLD,
    LEDGER_REASON_MANUAL,
    LEDGER_REASON_PURCHASE,
    LEDGER_REASON_RELEASE,
    LEDGER_REASON_USAGE,
    quantize_credits,
)
from customer_console.operator_activity import BREAKGLASS_USE, STAMP_ACTIONS
from customer_console.operator_code import SETUP_WINDOW_HOURS

__all__ = [
    "activate_subscription",
    "active_owner_count",
    "active_plans",
    "add_credit",
    "add_deployment_key_capabilities",
    "app_connection_row",
    "app_deployment",
    "app_seat_holders",
    "app_usage",
    "app_visible_orgs",
    "apply_discount_to_order",
    "block_tier_change",
    "breakglass_uses",
    "cancel_tier_change",
    "capture_provider_refs",
    "count_redemptions",
    "create_order",
    "credit_deltas",
    "credit_ledger_rows",
    "credit_ref_row",
    "cross_org_summary",
    "current_placement",
    "deployment_app",
    "deployment_by_label",
    "deployment_key_capabilities",
    "deployment_row",
    "deployment_visible_orgs",
    "detach_provider",
    "due_tier_changes",
    "ensure_identity",
    "ensure_organization",
    "future_period_end",
    "grant_seats",
    "has_live_seat",
    "identity_id_for_email",
    "insert_deployment",
    "insert_sandbox_step",
    "issue_deployment_key",
    "issue_discount_code",
    "live_seat_tier",
    "lock_discount_capacity",
    "lock_membership",
    "lock_org_owners",
    "lock_seat_capacity",
    "lock_staff_list",
    "locked_balance",
    "make_owner",
    "membership_status",
    "operator_active_admin_count",
    "operator_active_super_admin_count",
    "operator_by_email",
    "operator_by_id",
    "operator_count",
    "operator_elevation_close",
    "operator_elevation_live",
    "operator_elevation_open",
    "operator_hold",
    "operator_insert",
    "operator_list",
    "operator_session_by_prefix",
    "operator_session_insert",
    "operator_session_revoke",
    "operator_session_touch",
    "operator_sessions_revoke_all",
    "operator_set_directory_subject",
    "operator_set_role",
    "operator_set_status",
    "order_by_provider_id",
    "order_for_update",
    "order_lines",
    "order_row",
    "orders_page",
    "org_app_row",
    "org_members",
    "place_organization",
    "plan_price",
    "priced_plan",
    "record_app_connection",
    "record_app_connection_result",
    "record_payment_event",
    "record_usage",
    "redemption_for_order",
    "release_seat",
    "remove_member",
    "rename_org",
    "resolve_deployment_key",
    "resolve_discount_code",
    "resolve_key",
    "revoke_deployment_key",
    "run_spend",
    "sandbox_step",
    "save_app_connection_settings",
    "schedule_tier_change",
    "scheduled_tier_change",
    "seat_grid_plans",
    "seat_label",
    "seat_rows",
    "seat_tier_names",
    "seat_tier_ranks",
    "set_deployment_app",
    "set_order_status",
    "set_provider_order_id",
    "spend_named_seat_tier",
    "tier_change_is_current",
    "try_assign_seat",
    "upsert_org_app",
    "usage_billed",
    "waiting_tier_changes",
    "write_redemption",
]


# ── Registry ────────────────────────────────────────────────────────────────


def ensure_organization(
    conn: Connection,
    *,
    slug: str,
    name: str,
    gstin: str | None = None,
    billing_state: str | None = None,
) -> str:
    """Create the organization, or return the existing one with that slug.

    ``ON CONFLICT … DO UPDATE`` rather than ``DO NOTHING`` so the statement
    always RETURNS a row — ``DO NOTHING`` returns nothing on conflict, which
    would make a resumed provisioning run look like a failure and is the classic
    way an "idempotent" upsert turns out not to be.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO organization (slug, name, gstin, billing_state)
            VALUES (:slug, :name, :gstin, :billing_state)
            ON CONFLICT (slug) DO UPDATE
                SET updated_at = now()
            RETURNING id
            """
        ),
        {"slug": slug, "name": name, "gstin": gstin, "billing_state": billing_state},
    ).first()
    assert row is not None  # guaranteed by DO UPDATE
    return str(row[0])


def rename_org(conn: Connection, *, org_id: str, name: str) -> dict[str, Any] | None:
    """Set ``organization.name`` and return the slug, the name and the old name.

    CP-8 "Rename an organization" (2026-10-27). The name is the only one the
    Console stores. The slug is never written here.

    Returns None when no row has this id. The sub-select reads the row as it
    was when the statement began, so ``previous_name`` is the name this call
    replaced. The caller has checked the name, so this decides nothing.
    """
    row = conn.execute(
        text(
            """
            UPDATE organization o SET name = :name, updated_at = now()
              FROM (SELECT id, name FROM organization WHERE id = :id) p
             WHERE o.id = p.id
            RETURNING o.slug, o.name, p.name AS previous_name
            """
        ),
        {"name": name, "id": org_id},
    ).mappings().first()
    return None if row is None else dict(row)


def lock_org_provision(conn: Connection, *, slug: str) -> None:
    """Serialise ``POST /orgs/provision`` for one slug (SGN-8, task 6621).

    Two creates of one slug at once each read "no organization" and "no live
    key", and then each one wrote. This lock makes the second one wait, and it
    then reads what the first one committed. Take it BEFORE the first read.
    It is the idiom of :func:`lock_seat_capacity`: transaction-scoped, so a
    409 path releases it too, and a hash collision costs a short wait only.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"org-provision:{slug}"},
    )


def org_for_provision(conn: Connection, *, slug: str) -> tuple[str, str] | None:
    """``(id, status)`` of the organization that holds *slug*, or None.

    ``FOR NO KEY UPDATE`` holds the row until the commit, so a lifecycle move
    to ``cancelled`` cannot land between this read and the writes behind it.
    It is the lock that the upsert of :func:`ensure_organization` takes, so a
    re-provision holds nothing that it did not hold before.
    """
    row = conn.execute(
        text("SELECT id, status FROM organization WHERE slug = :slug FOR NO KEY UPDATE"),
        {"slug": slug},
    ).first()
    return None if row is None else (str(row[0]), str(row[1]))


def provision_is_complete(
    conn: Connection, *, org_id: str, slug: str, deployment_id: str,
    owner_email: str, plan_slug: str,
) -> bool:
    """True when a provision of this org has nothing left to write (SGN-8).

    Complete means all five: it is placed on this deployment, this address
    holds the ``owner`` role, and the seat grant, the subscription and the run
    row exist. One missing row means that an earlier run stopped half way, and
    the caller then resumes it. The live key is not part of it, because only
    the operator arm mints one (:func:`has_live_key`).

    ⚠️ The grant has NO ``effective_from <= now()`` test, and that is a rule.
    ``now()`` is the START of the transaction. A create that began first and
    then waited on :func:`lock_org_provision` reads a grant from its own
    future. With the test it saw no grant and gave the seats twice (measured
    by ``test_two_creates_at_once_make_one_customer``).
    """
    return bool(
        conn.execute(
            text(
                """
                SELECT EXISTS (SELECT 1 FROM org_placement
                                WHERE organization_id = :org AND deployment_id = :dep)
                   AND EXISTS (SELECT 1 FROM org_membership m
                                 JOIN user_identity ui ON ui.id = m.user_identity_id
                                WHERE m.organization_id = :org AND m.role = 'owner'
                                  AND ui.email = :owner_email)
                   AND EXISTS (SELECT 1 FROM seat_grant
                                WHERE organization_id = :org AND plan_slug = :plan)
                   AND EXISTS (SELECT 1 FROM org_subscription WHERE organization_id = :org)
                   AND EXISTS (SELECT 1 FROM provisioning_run
                                WHERE idempotency_key = :key AND organization_id = :org
                                  AND status = 'complete')
                """
            ),
            {
                "org": org_id,
                "dep": deployment_id,
                "owner_email": owner_email,
                "plan": plan_slug,
                "key": f"provision:{slug}",
            },
        ).scalar_one()
    )


def ensure_identity(conn: Connection, *, email: str, display_name: str | None = None) -> str:
    """Create the global identity for a human, or return the existing one.

    ``email`` is CITEXT, so ``Ada@Corp.com`` and ``ada@corp.com`` are one
    identity. The tenant plane learned this the expensive way — migration 162
    had to retrofit ``lower(email)`` uniqueness onto ``app_user`` after
    duplicates already existed.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO user_identity (email, display_name)
            VALUES (:email, :display_name)
            ON CONFLICT (email) DO UPDATE
                SET display_name = COALESCE(user_identity.display_name,
                                            EXCLUDED.display_name)
            RETURNING id
            """
        ),
        {"email": email, "display_name": display_name},
    ).first()
    assert row is not None
    return str(row[0])


# ── Seats ───────────────────────────────────────────────────────────────────


def grant_seats(
    conn: Connection, *, org_id: str, plan_slug: str, quantity: int, reason: str | None = None
) -> None:
    """Record a seat purchase (or, with a negative quantity, a reduction)."""
    conn.execute(
        text(
            """
            INSERT INTO seat_grant
                (organization_id, plan_slug, quantity_purchased, reason)
            VALUES (:org, :plan, :qty, :reason)
            """
        ),
        {"org": org_id, "plan": plan_slug, "qty": quantity, "reason": reason},
    )


def seat_rows(
    conn: Connection, *, org_id: str, plan_slug: str, now: datetime | None = None
) -> tuple[list[int], int]:
    """Return ``(grant quantities in effect, live assignment count)``.

    The time filter is ``effective_from <= :now`` with ``:now`` supplied by the
    caller rather than ``now()`` inline, so a test can place a future-dated
    grant and prove it is not counted yet. A query that reads the database's
    clock cannot be tested for that without waiting.
    """
    params: dict[str, Any] = {"org": org_id, "plan": plan_slug, "now": now}
    grants = [
        int(r[0])
        for r in conn.execute(
            text(
                """
                SELECT quantity_purchased FROM seat_grant
                WHERE organization_id = :org AND plan_slug = :plan
                  AND effective_from <= COALESCE(:now, now())
                """
            ),
            params,
        )
    ]
    assigned = conn.execute(
        text(
            """
            SELECT count(*) FROM seat_assignment
            WHERE organization_id = :org AND plan_slug = :plan
              AND released_at IS NULL
            """
        ),
        {"org": org_id, "plan": plan_slug},
    ).scalar_one()
    return grants, int(assigned)


def lock_seat_capacity(conn: Connection, *, org_id: str, plan_slug: str) -> None:
    """Serialise the capacity decision for one ``(org, plan)`` pair.

    ⚠️ **Without this, the seat cap is check-then-insert and the check does not
    hold.** ``seat_rows`` reads at READ COMMITTED and
    :func:`customer_console.seats.decide_assignment` then decides on a snapshot
    that another transaction is free to invalidate before the INSERT lands. The
    partial unique index (``seat_assignment_live_uniq``) does **not** close it:
    that index enforces *one seat per person*, which is a different claim from
    *N seats per organization*. Two concurrent first sign-ins for two different
    people with one seat left therefore both saw ``available == 1`` and both
    inserted — measured on a real server, 10 races, before this lock existed.

    Transaction-scoped (``_xact_``), so it is released by COMMIT or ROLLBACK
    and there is no unlock call to forget on the 409 path. Taken **before** the
    count, not between the count and the insert: a lock acquired after the read
    protects nothing, because the stale number is already in hand.

    The key is ``hashtext(org:plan)``. A hash collision between two different
    pairs costs one needless serialisation and is otherwise harmless — the
    failure mode of this design is slowness, never an over-assignment.

    **Who takes it, stated honestly:** both arms of ``POST /registry/resolve``,
    via the single ``_allocate_member_seat`` path, and ``POST /billing/seats``
    (``main.py``) since task 6348, which closed the race that
    ``customer_console.md`` §6 CP-2b recorded.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"{org_id}:{plan_slug}"},
    )


def has_live_seat(conn: Connection, *, org_id: str, plan_slug: str, identity_id: str) -> bool:
    return bool(
        conn.execute(
            text(
                """
                SELECT 1 FROM seat_assignment
                WHERE organization_id = :org AND plan_slug = :plan
                  AND user_identity_id = :identity AND released_at IS NULL
                """
            ),
            {"org": org_id, "plan": plan_slug, "identity": identity_id},
        ).first()
    )


def holds_another_tier(conn: Connection, *, org_id: str, plan_slug: str, identity_id: str) -> bool:
    """True when ``plan_slug`` is a seat tier and the member holds a different one.

    Ask it BEFORE the cap. A full pool of one tier says nothing about a member
    who already holds a seat of another (PLN-1).
    """
    return bool(
        conn.execute(
            text(
                """
                SELECT 1 FROM seat_assignment a
                WHERE a.organization_id = :org AND a.user_identity_id = :identity
                  AND a.released_at IS NULL AND a.is_seat_tier
                  AND a.plan_slug <> :plan
                  AND EXISTS (SELECT 1 FROM seat_tier t WHERE t.plan_slug = :plan)
                """
            ),
            {"org": org_id, "plan": plan_slug, "identity": identity_id},
        ).first()
    )


def named_seat_tier(
    conn: Connection, *, org_id: str, identity_id: str, for_update: bool = False
) -> str | None:
    """The seat tier that the invite named (043), or None when nobody named one.

    It fetches and decides nothing. ``main._member_seat_tier`` picks the default.
    A person with no membership row reads None too, and so does a person who
    already spent the tier (:func:`spend_named_seat_tier`).

    ``for_update`` locks the row of a person with a named tier. The sign-in sends
    it, so it always locks the membership before the tier.
    """
    return conn.execute(
        text(
            "SELECT seat_tier FROM org_membership "
            "WHERE organization_id = :org AND user_identity_id = :i "
            "AND seat_tier IS NOT NULL" + (" FOR UPDATE" if for_update else "")
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one_or_none()


def spend_named_seat_tier(conn: Connection, *, org_id: str, identity_id: str) -> None:
    """Clear the named tier, because the person holds a seat now.

    The name of an invite counts for ONE seat. If it stayed, a released Pro seat
    would come back at the next sign-in, and a full Pro pool would refuse a member
    whom the admin had moved off Pro. From here the seat row says the tier.
    """
    conn.execute(
        text(
            "UPDATE org_membership SET seat_tier = NULL "
            "WHERE organization_id = :org AND user_identity_id = :i "
            "AND seat_tier IS NOT NULL"
        ),
        {"org": org_id, "i": identity_id},
    )


def seat_label(conn: Connection, *, plan_slug: str) -> str | None:
    """The name of a seat for a person to read: ``Standard``, not ``core``.

    ``seat_tier.display_name`` wins, because the catalog name of ``core`` is the
    name of a product. ``active`` is not in the WHERE clause: this names a seat
    that the org holds, and it sells nothing.
    """
    return conn.execute(
        text(
            """
            SELECT COALESCE(t.display_name, p.name)
            FROM plan_catalog p LEFT JOIN seat_tier t ON t.plan_slug = p.slug
            WHERE p.slug = :slug
            """
        ),
        {"slug": plan_slug},
    ).scalar_one_or_none()


def seat_grid_plans(conn: Connection) -> list[dict[str, Any]]:
    """The plans that a seat grid may show, in catalog order.

    Every active plan, and every seat tier even when it is inactive. An org can
    hold seats of a tier that is not on sale (PLN-2), and those seats count.

    ⚠️ Not :func:`active_plans`, which is what a customer may be SOLD. Not every
    inactive plan either: an app seat and the retired Center plans stay hidden.
    """
    rows = conn.execute(
        text(
            """
            SELECT p.slug, p.price_inr FROM plan_catalog p
            WHERE p.active
               OR EXISTS (SELECT 1 FROM seat_tier t WHERE t.plan_slug = p.slug)
            ORDER BY p.sort_order, p.slug
            """
        )
    )
    return [{"slug": r[0], "price_inr": r[1]} for r in rows]


def lock_membership(conn: Connection, *, org_id: str, identity_id: str) -> str | None:
    """Lock the membership row and return its status, or None when there is none.

    A tier change takes it before any tier lock (PLN-3). Two changes of one
    person then run one after the other.
    """
    return conn.execute(
        text(
            "SELECT status FROM org_membership "
            "WHERE organization_id = :org AND user_identity_id = :i FOR UPDATE"
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one_or_none()


def seat_tier_ranks(conn: Connection) -> dict[str, int]:
    """Each seat tier and its rank, the lowest first. ``active`` does not matter."""
    return {
        str(r[0]): int(r[1])
        for r in conn.execute(text("SELECT plan_slug, rank FROM seat_tier ORDER BY rank"))
    }


def seat_tier_names(conn: Connection) -> list[dict[str, Any]]:
    """Each seat tier with its name for a person to read, the lowest first."""
    return [
        dict(r)
        for r in conn.execute(
            text("SELECT plan_slug, display_name, rank FROM seat_tier ORDER BY rank")
        ).mappings()
    ]


def seat_tier_offers(conn: Connection) -> list[dict[str, Any]]:
    """EVERY seat tier, the lowest first, and whether the catalog sells it now.

    For the operator's seat count (PLN-5b). A pilot may hold a tier before it is
    on sale (``seat_plans.md`` §9.7), so the sales catalog is not the list.
    """
    return [
        dict(r)
        for r in conn.execute(
            text(
                "SELECT t.plan_slug, t.display_name, t.rank, p.active AS on_sale "
                "FROM seat_tier t JOIN plan_catalog p ON p.slug = t.plan_slug ORDER BY t.rank"
            )
        ).mappings()
    ]


def live_seat_tier(conn: Connection, *, org_id: str, identity_id: str) -> str | None:
    """The tier of the member's live seat, or None. Migration 042 allows only one."""
    return conn.execute(
        text(
            "SELECT plan_slug FROM seat_assignment "
            "WHERE organization_id = :org AND user_identity_id = :i "
            "AND released_at IS NULL AND is_seat_tier"
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one_or_none()


# ── A tier change that waits (044, PLN-3b) ──────────────────────────────────


def future_period_end(conn: Connection, *, org_id: str) -> datetime | None:
    """00:00 UTC of the end of the paid period, or None when it is not ahead.

    None covers a trial, an org with no subscription and a lapsed period. In
    each of them no paid time is left, so a downgrade applies at once.
    """
    return conn.execute(
        text(
            "SELECT ends_at FROM (SELECT current_period_end::timestamp AT TIME ZONE 'UTC' "
            "AS ends_at FROM org_subscription WHERE organization_id = :org) s "
            "WHERE ends_at > now()"
        ),
        {"org": org_id},
    ).scalar_one_or_none()


def schedule_tier_change(
    conn: Connection,
    *,
    org_id: str,
    identity_id: str,
    from_tier: str,
    to_tier: str,
    effective_at: datetime,
) -> datetime | None:
    """Put the change in the member's one slot. A later request replaces it.

    Returns the due time, or None when the same change already waits. That row
    then keeps its first due time.
    """
    return conn.execute(
        text(
            """
            INSERT INTO seat_tier_change AS c
                (organization_id, user_identity_id, from_tier, to_tier, effective_at, created_at)
            VALUES (:org, :i, :from_tier, :to_tier, :at, clock_timestamp())
            ON CONFLICT (organization_id, user_identity_id) DO UPDATE
                SET from_tier = EXCLUDED.from_tier, to_tier = EXCLUDED.to_tier,
                    effective_at = EXCLUDED.effective_at, blocked_at = NULL,
                    created_at = EXCLUDED.created_at
                WHERE (c.from_tier, c.to_tier) <> (EXCLUDED.from_tier, EXCLUDED.to_tier)
            RETURNING effective_at
            """
        ),
        {
            "org": org_id,
            "i": identity_id,
            "from_tier": from_tier,
            "to_tier": to_tier,
            "at": effective_at,
        },
    ).scalar_one_or_none()


def scheduled_tier_change(
    conn: Connection, *, org_id: str, identity_id: str, for_update: bool = False
) -> dict[str, Any] | None:
    """The change that waits for this member, or None. ``due`` compares with now()."""
    row = conn.execute(
        text(
            "SELECT from_tier, to_tier, effective_at, blocked_at, effective_at <= now() AS due "
            "FROM seat_tier_change WHERE organization_id = :org AND user_identity_id = :i"
            + (" FOR UPDATE" if for_update else "")
        ),
        {"org": org_id, "i": identity_id},
    ).mappings().first()
    return None if row is None else dict(row)


#: The one rule of a CURRENT change: it starts at the seat that the member holds
#: now, and that seat was there when the admin asked. ``tier_change_is_current``
#: says why.
_CURRENT_TIER_CHANGE = (
    "FROM seat_tier_change c JOIN seat_assignment a "
    "ON a.organization_id = c.organization_id "
    "AND a.user_identity_id = c.user_identity_id AND a.plan_slug = c.from_tier "
    "AND a.released_at IS NULL AND a.assigned_at <= c.created_at "
)


def tier_change_is_current(conn: Connection, *, org_id: str, identity_id: str) -> bool:
    """False when the member took the present seat AFTER the change was asked.

    A release drops the change, but the two can cross in one instant. The change
    then outlives its seat, and it must not lower a seat that came later.
    """
    return conn.execute(
        text(
            f"SELECT 1 {_CURRENT_TIER_CHANGE}"
            "WHERE c.organization_id = :org AND c.user_identity_id = :i"
        ),
        {"org": org_id, "i": identity_id},
    ).first() is not None


def waiting_tier_changes(conn: Connection, *, org_id: str) -> list[dict[str, Any]]:
    """Each change of the org that waits and is current, in ONE query (PLN-5a).

    A change that outlived its seat is left out. The sweep drops it later.
    """
    return [
        dict(r)
        for r in conn.execute(
            text(
                "SELECT u.email AS member_email, c.to_tier, t.display_name AS to_name, "
                f"c.effective_at, c.blocked_at IS NOT NULL AS blocked {_CURRENT_TIER_CHANGE}"
                "JOIN user_identity u ON u.id = c.user_identity_id "
                "JOIN seat_tier t ON t.plan_slug = c.to_tier "
                "WHERE c.organization_id = :org ORDER BY u.email"
            ),
            {"org": org_id},
        ).mappings()
    ]


def cancel_tier_change(conn: Connection, *, org_id: str, identity_id: str) -> str | None:
    """Drop the change that waits. Returns the tier it would have given, or None."""
    return conn.execute(
        text(
            "DELETE FROM seat_tier_change "
            "WHERE organization_id = :org AND user_identity_id = :i RETURNING to_tier"
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one_or_none()


def tier_change_asker(
    conn: Connection, *, org_id: str, email: str, from_tier: str, to_tier: str
) -> str | None:
    """Who asked for the change that waits, or None when no record names them.

    ``seat_tier_change`` holds no asker, so this reads the actor of the newest
    ``seat.tier_schedule`` record of the same move. Each waiting row wrote one in
    its own transaction. It matches ``detail``, because a record from before
    migration 047 has no target. The address is what the admin typed, so the
    case can differ.
    """
    return conn.execute(
        text(
            "SELECT actor FROM control_audit "
            "WHERE organization_id = :org AND action = 'seat.tier_schedule' "
            "AND lower(detail->>'email') = lower(:email) "
            "AND detail->>'from' = :from_tier AND detail->>'to' = :to_tier "
            "ORDER BY created_at DESC LIMIT 1"
        ),
        {"org": org_id, "email": email, "from_tier": from_tier, "to_tier": to_tier},
    ).scalar_one_or_none()


def block_tier_change(conn: Connection, *, org_id: str, identity_id: str) -> bool:
    """Mark that the lower tier was full at the due time. True the first time only."""
    return conn.execute(
        text(
            "UPDATE seat_tier_change SET blocked_at = now() WHERE organization_id = :org "
            "AND user_identity_id = :i AND blocked_at IS NULL"
        ),
        {"org": org_id, "i": identity_id},
    ).rowcount == 1


def due_tier_changes(conn: Connection) -> list[tuple[str, str, str]]:
    """``(org, identity, email)`` of each change whose time has come, oldest first.

    The changes that one org asked in one paid period share its end. There the
    member on the lowest tier goes first, because that move frees a seat for the
    next one. A change left from an older period goes before them.
    """
    return [
        (str(r[0]), str(r[1]), str(r[2]))
        for r in conn.execute(
            text(
                "SELECT c.organization_id, c.user_identity_id, u.email FROM seat_tier_change c "
                "JOIN user_identity u ON u.id = c.user_identity_id "
                "JOIN seat_tier t ON t.plan_slug = c.from_tier "
                "WHERE c.effective_at <= now() "
                "ORDER BY c.effective_at, c.organization_id, t.rank, c.created_at"
            )
        )
    ]


def try_assign_seat(
    conn: Connection, *, org_id: str, plan_slug: str, identity_id: str, source: str = "alacarte"
) -> bool:
    """Assign a seat. Returns False when nothing was written: the member holds
    this plan, or holds another seat tier (PLN-1). A door that must tell the two
    apart asks :func:`has_live_seat` first.

    ``ON CONFLICT DO NOTHING`` has no target on purpose. Two partial unique
    indexes can reject the insert: ``seat_assignment_live_uniq`` (the same plan
    twice) and ``seat_assignment_one_live_tier`` (a second seat tier, 042). That
    is what makes concurrent assignment safe: two requests for the same member
    race to INSERT, an index rejects the loser, and ``DO NOTHING`` turns the
    rejection into False instead of an integrity error surfacing as a 500.

    The caller must still consult :func:`customer_console.seats.decide_assignment`
    for the cap — this function enforces *uniqueness*, not *capacity*.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO seat_assignment
                (organization_id, plan_slug, user_identity_id, source)
            VALUES (:org, :plan, :identity, :source)
            ON CONFLICT DO NOTHING
            RETURNING id
            """
        ),
        {"org": org_id, "plan": plan_slug, "identity": identity_id, "source": source},
    ).first()
    return row is not None


def release_seat(conn: Connection, *, org_id: str, plan_slug: str, identity_id: str) -> bool:
    """Release a seat, freeing it immediately. Returns False if none was held.

    Sets ``released_at`` rather than deleting the row: who held which seat when
    is the audit trail behind an invoice, and the partial unique index means a
    released seat does not block the same member being re-assigned later.

    It first drops a scheduled tier change (044) that starts at this seat. Every
    writer takes that row before the seat row, so no two wait in a circle.
    """
    conn.execute(
        text(
            "DELETE FROM seat_tier_change WHERE organization_id = :org "
            "AND user_identity_id = :identity AND from_tier = :plan"
        ),
        {"org": org_id, "plan": plan_slug, "identity": identity_id},
    )
    row = conn.execute(
        text(
            """
            UPDATE seat_assignment SET released_at = now()
            WHERE organization_id = :org AND plan_slug = :plan
              AND user_identity_id = :identity AND released_at IS NULL
            RETURNING id
            """
        ),
        {"org": org_id, "plan": plan_slug, "identity": identity_id},
    ).first()
    return row is not None


def plan_price(conn: Connection, *, plan_slug: str) -> Decimal | None:
    return conn.execute(
        text("SELECT price_inr FROM plan_catalog WHERE slug = :slug AND active"),
        {"slug": plan_slug},
    ).scalar_one_or_none()


def active_plans(conn: Connection) -> list[dict[str, Any]]:
    """Every catalog row a customer may be sold, in the catalog's own order.

    ``active`` is in the WHERE clause for exactly :func:`priced_plan`'s reason
    and it is the same rule stated once more rather than a caller's option:
    `rnd` and `support` are seeded INACTIVE because their Centers do not exist
    yet, and a catalog READ that leaves the filter to its caller is a catalog
    read that eventually offers R&D Center for sale.

    The route converts ``price_inr`` with ``payments.paise()``, which raises on
    NULL — safe only because ``plan_catalog.price_inr`` is ``NOT NULL``. A
    migration that relaxes that constraint makes this read 500 catalog-wide.

    **Takes no organization, deliberately.** Prices are catalog data, the same
    for every customer (MT-2/SC-1a own per-org pricing and neither is built);
    a parameter this function does not have is a per-org price nobody can add
    here by accident.

    ``ORDER BY sort_order, slug`` — the tie-break is not decoration. Postgres
    is free to return equally-ranked rows in any order, and ``sort_order``
    carries no UNIQUE constraint and a ``DEFAULT 100``
    (``001_customer_console.sql``), so every row inserted without a rank ties
    with every other one. Ties are the default case rather than the exotic one,
    and without the tie-break two reads of an unchanged catalog can disagree
    about the ladder.

    Rupees out, exactly like :func:`plan_price` and :func:`priced_plan`: the
    ONE conversion to paise is ``payments.paise`` at the surface (§9.2), so
    this module never becomes a second place money changes denomination.
    """
    return [
        {"slug": r[0], "name": r[1], "kind": r[2], "price_inr": r[3], "sort_order": r[4]}
        for r in conn.execute(
            text(
                """
                SELECT slug, name, kind, price_inr, sort_order
                FROM plan_catalog
                WHERE active
                ORDER BY sort_order, slug
                """
            )
        )
    ]


# ── Credits and usage ───────────────────────────────────────────────────────


def credit_deltas(conn: Connection, *, org_id: str) -> list[Decimal]:
    """Every ledger delta for the org. Balance is their sum, never a column."""
    return [
        r[0]
        for r in conn.execute(
            text("SELECT delta FROM credit_ledger WHERE organization_id = :org"),
            {"org": org_id},
        )
    ]


def run_spend(conn: Connection, *, org_id: str, run_id: str) -> Decimal:
    """Credits already drawn by one agent run — the circuit breaker's input.

    Summed in Postgres rather than by pulling rows into Python: a runaway loop
    is exactly the case where the row count is large, and it is the case the
    query exists for.

    ``COALESCE`` because a run with no usage yet must be **0**, not ``None`` —
    an empty aggregate returning NULL would make the breaker's comparison raise
    on the first call of every run, i.e. on every run. Hermetic fakes are happy
    to return either, which is why this is asserted against a real server (R8).

    Matches the partial index ``usage_event_run_idx (organization_id, run_id)
    WHERE run_id IS NOT NULL`` from migration 003, so the check stays an index
    lookup on the hot path.
    """
    total = conn.execute(
        text(
            """
            SELECT COALESCE(SUM(billed_credits), 0) FROM usage_event
            WHERE organization_id = :org AND run_id = :run
            """
        ),
        {"org": org_id, "run": run_id},
    ).scalar_one()
    return Decimal(total)


def build_spend(conn: Connection, *, org_id: str, build_id: str) -> Decimal:
    """Credits already drawn by one Studio build — the build cap's input.

    STU-J3b-2a (``ai_studio_rows/J3b.md`` decision 6). The shape of
    :func:`run_spend`: ``COALESCE`` so a build with no usage is **0**, and a
    refused row adds 0 because it bills 0.

    🔴 **``org_id`` is the org that the credential resolved**
    (``Caller.organization_id``), never a header. Two orgs that send one
    build key never read each other's spend. R7: the mutation that drops
    ``organization_id = :org`` turns
    ``test_customer_console_router.py::TestTheBuildCap`` red (the org B case).

    Matches the partial index ``usage_event_build_idx (organization_id,
    build_id) WHERE build_id IS NOT NULL`` of the ``usage_build`` migration.
    """
    total = conn.execute(
        text(
            """
            SELECT COALESCE(SUM(billed_credits), 0) FROM usage_event
            WHERE organization_id = :org AND build_id = :build
            """
        ),
        {"org": org_id, "build": build_id},
    ).scalar_one()
    return Decimal(total)


#: Which lot a ledger reason opens when credits arrive.
#:
#: 🔴 **A reason absent from this map opens NO lot, and two absences are
#: deliberate.** `release` returns a reservation the customer already owned —
#: it is not new credits and a lot for it would double-count. `hold` is its
#: negative twin and never reaches this map at all.
#:
#: ⚠️ `manual` maps to `purchase` because it IS one: a paid term settled by
#: bank transfer. It keeps its own LEDGER word so a bank settlement stays
#: distinguishable from a processor capture, and that distinction lives in the
#: ledger where a dispute reads it. The LOT answers a different question —
#: did somebody pay for these — and the answer there is yes.
_LOT_SOURCE_FOR_REASON: dict[str, str] = {
    LEDGER_REASON_PURCHASE: "purchase",
    LEDGER_REASON_MANUAL: "purchase",
    LEDGER_REASON_DISCOUNT_REDEMPTION: "promo",
    LEDGER_REASON_GRANT: "grant",
    LEDGER_REASON_ADJUSTMENT: "grant",
}

#: Which reasons CONSUME credits, so a charge draws down the lots it spent.
#:
#: ⚠️ **`hold` is NOT here, and that is the whole distinction.** A hold is a
#: reservation: the credits are unavailable but they are not spent, and drawing
#: a lot down for one would consume value the customer may never use. Only the
#: settle spends.
_LOT_DRAWING_REASONS: frozenset[str] = frozenset({LEDGER_REASON_USAGE})


def add_credit(
    conn: Connection,
    *,
    org_id: str,
    delta: Decimal,
    reason: str,
    ref: str | None = None,
    price_paid_inr: Decimal | None = None,
) -> None:
    """Write ONE ledger row, and keep the lots in step with it.

    🔴 **No `expires_at`, and that is a DECISION rather than an omission.**
    Owner decision, 2026-09-21 (H-135): credits do not expire. The parameter
    used to be here and no caller ever passed it, so every lot on every box is
    NULL — while the operator console showed an "Expires" column and promised
    lots burn "soonest to expire first". That was a date we displayed and never
    acted on: `open_lots` has no expiry predicate, so an expired lot would have
    been drawn from, and drawn FIRST.

    Removing the parameter is what makes the unreachable path unreachable. The
    `credit_lot.expires_at` COLUMN stays — R6 forbids dropping one in place —
    and so does `open_lots`' ordering, which is correct and tested for the day
    somebody reverses the commercial decision. Nothing in production can set
    the value that would wake it.

    🔴 **The lot bookkeeping lives HERE, in the one ledger writer, and not at
    the three call sites that grant credits.** A future fourth site would
    otherwise arrive without lots and nobody would notice until a refund could
    not be computed. `credit_pricing.md` §6 says the lot explains the balance,
    and it can only do that if the two are written together.

    ⚠️ **The balance is still `SUM(delta)`.** Nothing here changes what an
    organization holds. A lot records what the credits COST, and
    `draw_from_lots` records which of them a charge spent.
    """
    lot_id: int | None = None
    if delta > 0:
        source = _LOT_SOURCE_FOR_REASON.get(reason)
        if source is not None:
            lot_id = add_credit_lot(
                conn,
                org_id=org_id,
                source=source,
                credits=delta,
                price_paid_inr=price_paid_inr,
            )
    elif delta < 0 and reason in _LOT_DRAWING_REASONS:
        drawn = draw_from_lots(conn, org_id=org_id, credits=-delta)
        # ⚠️ The FIRST lot the charge touched. A charge that spans several is
        # recorded fully in `credit_lot.credits_used`; this column names where
        # it started, so a human reading one ledger row has somewhere to look.
        lot_id = drawn[0]["lot_id"] if drawn else None
        record_draws(conn, org_id=org_id, charged=-delta, drawn=drawn)

    conn.execute(
        text(
            """
            INSERT INTO credit_ledger (organization_id, delta, reason, ref, lot_id)
            VALUES (:org, :delta, :reason, :ref, :lot_id)
            """
        ),
        {
            "org": org_id,
            "delta": delta,
            "reason": reason,
            "ref": ref,
            "lot_id": lot_id,
        },
    )


#: How far the open reserves of one company may go past its credits, all of its
#: running answers together. An agent starts at most 10 helpers at once, and a
#: chat reserves 25 to 75 credits. So 10 helpers run at any balance above zero.
#:
#: ⚠️ This bounds the RESERVES. The charge is the real price: a normal answer
#: costs 1 to 5 credits, and a very long one can cost more than its reserve.
LAST_CREDIT_OVERLAP = Decimal(800)

#: The most that ONE call reserves when its full reserve does not fit in what is
#: left. A call with a long document could reserve the whole overlap alone, and
#: each colleague then got a refusal with credits left. Only the call that uses
#: up what is left takes this. After it, a call needs its full reserve.
LAST_CREDIT_CALL = LAST_CREDIT_OVERLAP / 10


class HoldRefused(Exception):
    """The balance could not cover this reservation."""

    def __init__(self, needed: Decimal, balance: Decimal) -> None:
        super().__init__(f"needs {needed} credits, balance is {balance}")
        self.needed = needed
        self.balance = balance


def place_hold(
    conn: Connection,
    *,
    org_id: str,
    request_id: str,
    credits: Decimal,
    floor: Decimal = Decimal(0),
    to_last_credit: bool = False,
    whole: bool = False,
) -> bool:
    """Reserve credits before the provider is called. ATOMIC.

    🔴 **The lock is the whole point** (`credit_pricing.md` §5.3). Balance is
    ``SUM(delta)``, not a column, so there is nothing to update and nothing to
    contend on. Two calls arriving together therefore each read the same
    balance, each pass the check, and the organization goes negative by the
    size of the second one — under exactly the load where the gate matters.

    ``SELECT ... FOR UPDATE`` on the ORGANIZATION row serialises the pair. The
    second transaction blocks until the first commits, then reads a balance
    that already carries the first hold.

    ⚠️ **The organization row is the lock, not a balance row.** There is no
    balance row to lock, and inventing one would be a second source of truth
    for a number the ledger already defines — the exact mistake `balance_of`
    exists to prevent.

    ⚠️ **A zero hold writes NO row and answers True.** The card ships unpriced,
    so every hold is zero until somebody prices the slate. A zero-delta row is
    noise in the one table a customer reads during a dispute, and refusing on
    zero would take the product down.

    *to_last_credit* (task 7139): a call may start while any credit is left, not
    counting what the running answers reserve. The answers that run then may
    reserve up to :data:`LAST_CREDIT_OVERLAP` more than is left, all together.
    So a colleague's answer does not stop mine near the end, and a burst of
    calls on the last credit still has a bound. The FIRST call that does not fit in
    what is left reserves what is left, or :data:`LAST_CREDIT_CALL` when that is
    more. When the reserves already cover what is left, a call starts only when its
    full reserve fits in the overlap. So one large call can start near the end, and
    ten of them cannot.

    *whole*: never reserve a part, and use none of the overlap. A door that bills at
    most its reserve sends it (the sandbox), because a part there would be free use.
    One long step in the overlap would also stop each chat of the company.

    Returns True when the reservation is in place. Raises :class:`HoldRefused`
    when the balance cannot cover it.
    """
    if credits <= 0:
        return True

    balance = locked_balance(conn, org_id=org_id)
    if to_last_credit:
        room = balance + LAST_CREDIT_OVERLAP
        if settled_balance(conn, org_id=org_id) <= 0:
            raise HoldRefused(credits, balance)
        if balance > 0 and not whole:
            credits = min(credits, max(balance, LAST_CREDIT_CALL))
        elif credits > (balance if whole else room):
            raise HoldRefused(credits, balance)
    elif balance - credits < -floor:
        raise HoldRefused(credits, balance)

    # ⚠️ ON CONFLICT DO NOTHING, so a retried request re-reserves nothing.
    # `credit_ledger_reason_ref_unique` carries the idempotency already.
    conn.execute(
        text(
            """
            INSERT INTO credit_ledger (organization_id, delta, reason, ref)
            VALUES (CAST(:org AS uuid), :delta, :reason, :ref)
            ON CONFLICT (organization_id, reason, ref)
                WHERE ref IS NOT NULL DO NOTHING
            """
        ),
        {
            "org": org_id,
            "delta": -credits,
            "reason": LEDGER_REASON_HOLD,
            "ref": request_id,
        },
    )
    return True


def settled_balance(conn: Connection, *, org_id: str) -> Decimal:
    """The credits of one org with each open reserve given back (task 7139)."""
    return Decimal(conn.execute(
        text(
            "SELECT COALESCE(SUM(delta), 0) FROM credit_ledger "
            "WHERE organization_id = CAST(:org AS uuid) "
            "  AND reason NOT IN ('hold', 'release')"
        ),
        {"org": org_id},
    ).scalar_one())


def locked_balance(conn: Connection, *, org_id: str) -> Decimal:
    """The balance of one org, read under the lock of its organization row.

    🔴 The lock serialises every writer that checks a balance before it draws
    (:func:`place_hold`). Two of them that read the same balance with no lock
    could each pass the check, and the org would go negative.
    """
    # The lock. Nothing reads this row's contents — taking it IS the effect.
    conn.execute(
        text("SELECT id FROM organization WHERE id = CAST(:org AS uuid) FOR UPDATE"),
        {"org": org_id},
    )
    return Decimal(conn.execute(
        text(
            "SELECT COALESCE(SUM(delta), 0) FROM credit_ledger "
            "WHERE organization_id = CAST(:org AS uuid)"
        ),
        {"org": org_id},
    ).scalar_one())


class SandboxStep(NamedTuple):
    """One admitted sandbox step, as the admit wrote it (SBX-7a, migration 039)."""

    org_id: str
    deployment_id: str
    member: str
    run_id: str | None
    kind: str


def insert_sandbox_step(
    conn: Connection,
    *,
    request_id: str,
    org_id: str,
    deployment_id: str,
    member: str,
    run_id: str | None,
    kind: str,
    budget_s: int,
) -> None:
    """Write the row of one admitted sandbox step, in the admit's transaction.

    SBX-7a. 🔴 **The record trusts this row, and never its own caller.** The
    admit derived the org from the key and the proven member. The record then
    bills that org, for that run, and only for the same box and the same
    member. A suspend or a move of the member between the two calls cannot
    move the bill or make the step free.
    """
    conn.execute(
        text(
            """
            INSERT INTO sandbox_step
                (request_id, organization_id, deployment_id, member, run_id,
                 kind, budget_s)
            VALUES (:rid, CAST(:org AS uuid), CAST(:dep AS uuid), :member,
                    :run, :kind, :budget)
            """
        ),
        {"rid": request_id, "org": org_id, "dep": deployment_id,
         "member": member, "run": run_id, "kind": kind, "budget": budget_s},
    )


def sandbox_step(conn: Connection, *, request_id: str) -> SandboxStep | None:
    """The admitted step of *request_id*, or ``None``. The id is the key."""
    row = conn.execute(
        text(
            "SELECT organization_id::text AS org_id, "
            "       deployment_id::text AS deployment_id, member, run_id, kind "
            "FROM sandbox_step WHERE request_id = :rid"
        ),
        {"rid": request_id},
    ).first()
    if row is None:
        return None
    return SandboxStep(row.org_id, row.deployment_id, str(row.member),
                       row.run_id, row.kind)


def release_hold(conn: Connection, *, org_id: str, request_id: str) -> Decimal:
    """Give a reservation back. Idempotent. Returns what was released.

    ⚠️ **Reads the hold's OWN delta rather than being told the number.** A
    caller that passed the amount could pass a different one than it reserved,
    and the ledger would then carry a release that does not match its hold —
    a discrepancy nobody could explain and no constraint would catch.
    """
    held = conn.execute(
        text(
            "SELECT delta FROM credit_ledger "
            "WHERE organization_id = CAST(:org AS uuid) "
            "  AND reason = :reason AND ref = :ref"
        ),
        {"org": org_id, "reason": LEDGER_REASON_HOLD, "ref": request_id},
    ).scalar_one_or_none()
    if held is None or Decimal(held) == 0:
        return Decimal(0)

    won = conn.execute(
        text(
            """
            INSERT INTO credit_ledger (organization_id, delta, reason, ref)
            VALUES (CAST(:org AS uuid), :delta, :reason, :ref)
            ON CONFLICT (organization_id, reason, ref)
                WHERE ref IS NOT NULL DO NOTHING
            RETURNING id
            """
        ),
        {
            "org": org_id,
            # The hold is negative, so its inverse gives the reservation back.
            "delta": -Decimal(held),
            "reason": LEDGER_REASON_RELEASE,
            "ref": request_id,
        },
    ).first()
    # ⚠️ Zero when an earlier release closed the hold (SBX-7a). The unique
    # index makes a second release wait for the first one to commit, then do
    # nothing. So the answer says which caller gave the credits back, and the
    # sandbox record uses it to see a sweep that ran first.
    return -Decimal(held) if won is not None else Decimal(0)


#: The shape of a sandbox step's request id (SBX-7a), as a Postgres regex.
#: The sweeper gives such a hold its own, longer age.
SANDBOX_REF_PATTERN = "^sbx-(build|run|compute)-"


def sweep_orphan_holds(
    conn: Connection,
    *,
    older_than_seconds: int,
    sandbox_older_than_seconds: int | None = None,
) -> list[dict[str, Any]]:
    """Release every hold whose call never closed it. Returns what it freed.

    🔴 **A sandbox hold has its own age** (SBX-7a, D19.3). A sandbox step can
    wait for a container and then run for up to an hour, so it lives longer
    than any Router call. A hold freed while its step runs lets the org spend
    the same credits twice. So a hold whose ref matches
    :data:`SANDBOX_REF_PATTERN` waits ``sandbox_older_than_seconds``. ``None``
    means the same age as every other hold.

    🔴 **A crash between the hold and the settle strands credits**
    (`credit_pricing.md` §5.3 clause 6). The customer cannot spend them and
    nothing will ever reconcile them, because the request that reserved them
    is gone.

    ⚠️ **Every release here is logged LOUDLY by the caller**, and that is the
    point of returning the rows rather than a count. A swept hold means a
    request path died after reserving credits, and that is a defect report —
    a sweeper that quietly tidied up would hide the thing it proves.
    """
    rows = conn.execute(
        text(
            """
            SELECT h.organization_id::text AS org_id,
                   h.ref                   AS ref,
                   h.delta                 AS delta,
                   h.created_at            AS created_at
            FROM credit_ledger h
            WHERE h.reason = :hold
              AND h.ref IS NOT NULL
              AND h.created_at < now() - make_interval(secs => CASE
                  WHEN h.ref ~ :sbx_ref THEN :sbx_secs ELSE :secs END)
              -- Open means no partner row closed it. A settle alone is not
              -- enough: the release is what gives the reservation back.
              AND NOT EXISTS (
                  SELECT 1 FROM credit_ledger r
                  WHERE r.organization_id = h.organization_id
                    AND r.ref = h.ref
                    AND r.reason = :release
              )
            ORDER BY h.created_at
            """
        ),
        {
            "hold": LEDGER_REASON_HOLD,
            "release": LEDGER_REASON_RELEASE,
            "secs": older_than_seconds,
            "sbx_ref": SANDBOX_REF_PATTERN,
            "sbx_secs": (older_than_seconds if sandbox_older_than_seconds is None
                         else sandbox_older_than_seconds),
        },
    ).all()

    freed: list[dict[str, Any]] = []
    for r in rows:
        released = release_hold(conn, org_id=r.org_id, request_id=r.ref)
        if released:
            freed.append(
                {
                    "org_id": r.org_id,
                    "ref": r.ref,
                    "credits": released,
                    "held_since": r.created_at,
                }
            )
    return freed


#: Which lot burns first when two share an expiry.
#:
#: 🔴 **FREE before PAID, so a customer never loses money they spent.** A trial
#: grant and a purchased pack expiring the same day are not equivalent: burning
#: the paid one first means the free one expires unused, and the customer paid
#: for credits they never got to spend. Both rules here favour the customer,
#: deliberately — the alternative is a support conversation about credits that
#: vanished.
_LOT_FREE_FIRST = ("trial", "promo", "grant")


def open_lots(conn: Connection, *, org_id: str) -> list[Any]:
    """Every lot with credits left, in the order they must burn.

    **Soonest expiry first, then free before paid, then oldest first.**

    ⚠️ **`NULLS LAST` on the expiry, and it is load-bearing.** A lot that never
    expires must burn LAST, not first: burning it early lets a dated lot reach
    its expiry unused, which is the exact loss the ordering exists to avoid.
    A bare `ORDER BY expires_at` puts NULL first in Postgres and inverts the
    rule.
    """
    return list(
        conn.execute(
            text(
                """
                SELECT id, source, credits, credits_used, price_paid_inr,
                       expires_at,
                       (credits - credits_used - credits_retired) AS remaining
                FROM credit_lot
                WHERE organization_id = CAST(:org AS uuid)
                  -- A clean start takes credits out of a lot (migration 052).
                  AND credits_used + credits_retired < credits
                  -- Redundant for the result. The partial index of migration
                  -- 028 needs these exact words, and each charge runs this.
                  AND credits_used < credits
                ORDER BY expires_at ASC NULLS LAST,
                         (source = ANY(:free)) DESC,
                         id ASC
                """
            ),
            {"org": org_id, "free": list(_LOT_FREE_FIRST)},
        ).all()
    )


def draw_from_lots(conn: Connection, *, org_id: str, credits: Decimal) -> list[dict[str, Any]]:
    """Allocate a charge across lots, soonest-expiring first.

    Returns what each lot gave, as ``[{"lot_id": .., "credits": ..}, ..]``.

    ⚠️ **This UPDATES a projection and never the balance.** `SUM(delta)` on the
    ledger stays the authority for what an organization holds. `credits_used`
    exists so the NEXT draw knows which lot to reach for, and so a report can
    say what a lot cost.

    ⚠️ **A charge larger than every open lot draws them all and stops.** It
    does not raise and it does not invent a lot. The hold in §5 is what
    refuses an unaffordable call, and a second refusal here would fire on the
    ordinary case where lots simply have not been backfilled yet.
    """
    if credits <= 0:
        return []

    drawn: list[dict[str, Any]] = []
    left = credits
    for lot in open_lots(conn, org_id=org_id):
        if left <= 0:
            break
        take = min(left, Decimal(lot.remaining))
        if take <= 0:
            continue
        conn.execute(
            text("UPDATE credit_lot SET credits_used = credits_used + :take WHERE id = :id"),
            {"take": take, "id": lot.id},
        )
        drawn.append({"lot_id": lot.id, "credits": take, "source": lot.source})
        left -= take
    return drawn


def record_draws(
    conn: Connection,
    *,
    org_id: str,
    charged: Decimal,
    drawn: list[dict[str, Any]],
) -> None:
    """Write one `credit_draw` row per lot a charge spent (migration 036).

    🔴 **The credits no lot covered get a row too, with a NULL `lot_id`.** The
    balance went below zero to pay them. Without that row, the window read
    would count fewer charged credits than `usage_event` did, and the console
    could not tell an overdraft from a charge that predates this table.
    """
    if charged <= 0:
        return
    covered = sum((Decimal(d["credits"]) for d in drawn), Decimal(0))
    pairs = [(d["lot_id"], Decimal(d["credits"])) for d in drawn]
    if charged > covered:
        pairs.append((None, charged - covered))
    # ⚠️ Quantized to the ledger's 4 places, and a row that rounds to zero is
    # dropped. `/usage/record` passes `billed_credits` unrounded, and a
    # sub-quantum draw would round to 0.0000 in Postgres and trip the CHECK,
    # which would roll back the whole usage charge (review of PR #779).
    rows = [
        {"org": org_id, "lot": lot, "c": q}
        for lot, c in pairs
        if (q := quantize_credits(c)) > 0
    ]
    if not rows:
        return
    conn.execute(
        text(
            "INSERT INTO credit_draw (organization_id, lot_id, credits) "
            "VALUES (CAST(:org AS uuid), :lot, :c)"
        ),
        rows,
    )


#: Lot sources that are revenue when a customer spends them. Every other
#: source (trial, promo, grant, refund) was given, not sold.
LOT_PAID_SOURCES: tuple[str, ...] = ("purchase",)


def draws_by_org(
    conn: Connection,
    *,
    days: int,
    start: datetime | None = None,
    end: datetime | None = None,
    held_by: str | None = None,
    older: bool = True,
) -> dict[str, Any]:
    """Paid and free credits each organization SPENT in the window. Operator-only.

    Spec: `operator_console_money.md` §3. Returns
    ``{"since": <first draw ever, or None>, "rows": {slug: {...}}}``.

    Each row carries, as Decimals:

    - ``paid_credits``: drawn from a purchase lot.
    - ``paid_value_inr``: what those credits cost the customer, at the price
      that lot was SOLD at. Covers only priced purchase lots.
    - ``unpriced_paid_credits``: drawn from a purchase lot with no price on
      record (a manual grant typed without one). The console values them at
      the current credit price and says so.
    - ``free_credits``: drawn from a trial, promo, grant or refund lot.
    - ``unbacked_credits``: no lot covered them, so the balance went negative.

    And lifetime figures from `credit_lot`, which the console uses to estimate
    the part of a window that predates migration 036:
    ``life_paid_used``, ``life_paid_value_inr``, ``life_unpriced_paid_used``
    and ``life_free_used``. ⚠️ ``life_paid_value_inr`` covers only PRICED
    lots, so a per-credit average must divide by ``life_paid_used`` minus
    ``life_unpriced_paid_used``, or an unpriced grant drags it toward zero.

    ⚠️ **`since` is fleet-wide, not per organization.** It says when draws
    began to be recorded at all. A window that starts before it is partly
    estimated, for every customer alike. With *held_by* it is the first draw of
    the customers of that person, because the first draw of all is a fact about
    another customer.
    """
    window = conn.execute(
        text(
            f"""
            SELECT o.slug AS slug,
                   COALESCE(SUM(d.credits) FILTER
                       (WHERE l.source = ANY(:paid)), 0)        AS paid_credits,
                   COALESCE(SUM(d.credits * l.price_paid_inr / l.credits) FILTER
                       (WHERE l.source = ANY(:paid)
                          AND l.price_paid_inr IS NOT NULL), 0) AS paid_value_inr,
                   COALESCE(SUM(d.credits) FILTER
                       (WHERE l.source = ANY(:paid)
                          AND l.price_paid_inr IS NULL), 0)     AS unpriced_paid_credits,
                   COALESCE(SUM(d.credits) FILTER
                       (WHERE l.id IS NOT NULL
                          AND NOT (l.source = ANY(:paid))), 0)  AS free_credits,
                   COALESCE(SUM(d.credits) FILTER
                       (WHERE d.lot_id IS NULL), 0)             AS unbacked_credits
            FROM credit_draw d
            JOIN organization o ON o.id = d.organization_id
            LEFT JOIN credit_lot l ON l.id = d.lot_id
            WHERE d.created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND d.created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              AND {customers_held_sql('o.id', held_by)}
              AND {_since_start("d")}
            GROUP BY o.slug
            """
        ),
        {"days": days, "start": start, "end": end, "paid": list(LOT_PAID_SOURCES),
         "held_by": held_by, "older": older},
    ).all()
    lifetime = conn.execute(
        text(
            f"""
            SELECT o.slug AS slug,
                   COALESCE(SUM(l.credits_used) FILTER
                       (WHERE l.source = ANY(:paid)), 0)        AS paid_used,
                   COALESCE(SUM(l.credits_used * l.price_paid_inr / l.credits)
                       FILTER (WHERE l.source = ANY(:paid)
                                 AND l.price_paid_inr IS NOT NULL), 0)
                                                                AS paid_value_inr,
                   COALESCE(SUM(l.credits_used) FILTER
                       (WHERE l.source = ANY(:paid)
                          AND l.price_paid_inr IS NULL), 0)     AS unpriced_used,
                   COALESCE(SUM(l.credits_used) FILTER
                       (WHERE NOT (l.source = ANY(:paid))), 0)  AS free_used
            FROM credit_lot l
            JOIN organization o ON o.id = l.organization_id
            WHERE {customers_held_sql('o.id', held_by)}
            GROUP BY o.slug
            """
        ),
        {"paid": list(LOT_PAID_SOURCES), "held_by": held_by},
    ).all()
    since = conn.execute(
        text(
            "SELECT MIN(d.created_at) FROM credit_draw d "
            f"WHERE {customers_held_sql('d.organization_id', held_by)}"
        ),
        {"held_by": held_by},
    ).scalar_one_or_none()

    zero = Decimal(0)
    out: dict[str, dict[str, Decimal]] = {}

    def row(slug: str) -> dict[str, Decimal]:
        return out.setdefault(
            slug,
            {
                "paid_credits": zero,
                "paid_value_inr": zero,
                "unpriced_paid_credits": zero,
                "free_credits": zero,
                "unbacked_credits": zero,
                "life_paid_used": zero,
                "life_paid_value_inr": zero,
                "life_unpriced_paid_used": zero,
                "life_free_used": zero,
            },
        )

    for r in window:
        x = row(r.slug)
        x["paid_credits"] = Decimal(r.paid_credits)
        x["paid_value_inr"] = Decimal(r.paid_value_inr)
        x["unpriced_paid_credits"] = Decimal(r.unpriced_paid_credits)
        x["free_credits"] = Decimal(r.free_credits)
        x["unbacked_credits"] = Decimal(r.unbacked_credits)
    for r in lifetime:
        x = row(r.slug)
        x["life_paid_used"] = Decimal(r.paid_used)
        x["life_paid_value_inr"] = Decimal(r.paid_value_inr)
        x["life_unpriced_paid_used"] = Decimal(r.unpriced_used)
        x["life_free_used"] = Decimal(r.free_used)
    return {"since": since.isoformat() if since else None, "rows": out}


def add_credit_lot(
    conn: Connection,
    *,
    org_id: str,
    source: str,
    credits: Decimal,
    price_paid_inr: Decimal | None = None,
    expires_at: Any | None = None,
) -> int:
    """Record a lot. Returns its id.

    ⚠️ **Writes NO ledger row.** The caller writes the ledger, because the
    ledger is the balance and this table only explains it. Doing both here
    would let a lot exist that the balance does not reflect, which is the one
    inconsistency the "explains, never replaces" rule exists to forbid.
    """
    return int(
        conn.execute(
            text(
                """
                INSERT INTO credit_lot
                    (organization_id, source, credits, price_paid_inr, expires_at)
                VALUES (CAST(:org AS uuid), :source, :credits, :price, :expires)
                RETURNING id
                """
            ),
            {
                "org": org_id,
                "source": source,
                "credits": credits,
                "price": price_paid_inr,
                "expires": expires_at,
            },
        ).scalar_one()
    )


def restart_credits(
    conn: Connection,
    *,
    org_id: str,
    credits: Decimal,
    delta: Decimal,
    reason: str,
    ref: str,
) -> None:
    """Close every open lot, open one free lot, and write one ledger row.

    The clean start of a customer (``clean_start.py``, migration 052). After it,
    the balance and what is left in the lots are both ``credits``.

    🔴 **Not** :func:`add_credit`, because the lot and the ledger row differ here.
    A customer at -300 needs +5,300 to reach 5,000. A lot of 5,300 would hold 300
    credits that the balance does not have. And a negative adjustment closes no
    lot, so the lots would hold more than the balance.

    ⚠️ The credits that leave a lot go to ``credits_retired``. Nobody spent them,
    so ``credits_used`` stays and no draw is written. A draw would read as a
    charge on the money pages.

    ⚠️ The caller holds the row lock on the organization.
    """
    conn.execute(
        text(
            "UPDATE credit_lot SET credits_retired = credits - credits_used "
            "WHERE organization_id = CAST(:org AS uuid) "
            "AND credits_used + credits_retired < credits AND credits_used < credits"
        ),
        {"org": org_id},
    )
    lot_id = (
        add_credit_lot(conn, org_id=org_id, source="grant", credits=credits)
        if credits > 0
        else None
    )
    # A row of zero is noise in the table that a customer reads in a dispute.
    if delta:
        conn.execute(
            text(
                "INSERT INTO credit_ledger (organization_id, delta, reason, ref, lot_id) "
                "VALUES (CAST(:org AS uuid), :delta, :reason, :ref, :lot)"
            ),
            {"org": org_id, "delta": delta, "reason": reason, "ref": ref, "lot": lot_id},
        )


def counts_from(conn: Connection, *, org_id: str) -> datetime | None:
    """When the operator reads of this customer start, or None for the beginning."""
    return conn.execute(
        text("SELECT counts_from FROM organization WHERE id = CAST(:org AS uuid)"),
        {"org": org_id},
    ).scalar_one()


def _since_start(alias: str) -> str:
    """Keep the rows from the start date of their customer (migration 052).

    ``:older`` true keeps every row. Each read defaults to true, so a customer's
    own page never changes. The operator routes send false.

    ⚠️ The query joins ``organization o``. A subquery here ran once for each usage
    row, and it made the fleet reads ten times slower (400,000 rows, 2026-12-29).
    """
    return (
        f"(CAST(:older AS boolean) OR {alias}.created_at "
        ">= COALESCE(o.counts_from, '-infinity'::timestamptz))"
    )


def margin_by_tier(conn: Connection, *, days: int = 7) -> list[dict[str, Any]]:
    """What each tier actually earned, against the floor it was given.

    🔴 **Grouped by TIER and never by organization.** The question is whether a
    PRODUCT is priced right, and one customer's mix says nothing about that.
    An organization-shaped read would also inherit H-76's cap, which drops the
    quiet rows — and a tier nobody used much is exactly the one whose price
    nobody has checked.

    ⚠️ **The COSTED slice only.** `SUM` skips a NULL cost, so a ratio of
    all-calls credits over some-calls cost overstates the margin. `costed_calls`
    rides along so a reader can see how much of the tier this figure speaks
    for — the same rule `usage_by_org` already follows.

    🔴 **`measured_calls` says how much of that is a MEASUREMENT** (migration
    031). A costed call carries either a cost the vendor stated or one we
    derived from `model_profile`, and the second is only as fresh as the last
    time somebody edited that table. A margin built on stale prices is wrong in
    a direction nobody can see, so the count travels beside the figure rather
    than the two being averaged into one number that hides which it was.

    ⚠️ **A refusal is not a call and a metering fault is not revenue.** Both
    are excluded: a refusal billed nothing because we said no, and a fault
    billed nothing because we could not read the usage. Counting either as a
    zero-margin call would drag every tier's figure down for reasons that have
    nothing to do with its price.

    ⚠️ **LEFT JOIN from the catalog**, so a tier with no traffic appears with
    zeros rather than vanishing. A tier nobody called is a finding, not a gap.
    """
    return [
        {
            "tier": r.tier,
            "calls": int(r.calls),
            "costed_calls": int(r.costed_calls),
            "measured_calls": int(r.measured_calls),
            "credits": Decimal(r.credits),
            "cost_usd": Decimal(r.cost_usd),
            "margin_multiplier": r.margin_multiplier,
            "margin_floor": r.margin_floor,
        }
        for r in conn.execute(
            text(
                """
                SELECT t.slug AS tier,
                       COUNT(u.id) FILTER (
                           WHERE u.refusal_reason IS NULL
                             AND u.metering_fault IS NULL
                       ) AS calls,
                       COUNT(u.id) FILTER (
                           WHERE u.provider_cost_usd IS NOT NULL
                             AND u.refusal_reason IS NULL
                             AND u.metering_fault IS NULL
                       ) AS costed_calls,
                       -- Migration 031. Of the costed calls, how many carry a
                       -- cost the VENDOR stated rather than one we derived.
                       -- ⚠️ A subset of `costed_calls`, never of `calls`: an
                       -- uncosted call has no source to report.
                       COUNT(u.id) FILTER (
                           WHERE u.cost_source = 'vendor'
                             AND u.refusal_reason IS NULL
                             AND u.metering_fault IS NULL
                       ) AS measured_calls,
                       COALESCE(SUM(u.billed_credits) FILTER (
                           WHERE u.provider_cost_usd IS NOT NULL
                             AND u.refusal_reason IS NULL
                             AND u.metering_fault IS NULL
                       ), 0) AS credits,
                       COALESCE(SUM(u.provider_cost_usd) FILTER (
                           WHERE u.refusal_reason IS NULL
                             AND u.metering_fault IS NULL
                       ), 0) AS cost_usd,
                       m.margin_multiplier,
                       m.margin_floor
                FROM tier_catalog t
                LEFT JOIN usage_event u
                       ON u.tier = t.slug
                      AND u.created_at >= now() - make_interval(days => :days)
                -- The margin in force: newest row whose date has passed.
                -- ⚠️ DISTINCT ON in a subquery, because this table is
                -- INSERT-only and a bare join would return every past
                -- intention beside the current one.
                LEFT JOIN (
                    SELECT DISTINCT ON (tier) tier, margin_multiplier, margin_floor
                    FROM tier_margin
                    WHERE effective_from <= now()
                    ORDER BY tier, effective_from DESC
                ) m ON m.tier = t.slug
                GROUP BY t.slug, t.sort_order, m.margin_multiplier, m.margin_floor
                ORDER BY t.sort_order, t.slug
                """
            ),
            {"days": days},
        ).all()
    ]


def credit_ref_row(conn: Connection, *, org_id: str, reason: str, ref: str) -> Any:
    """The EARLIEST ledger row carrying this (reason, ref), or None.

    🔴 The manual-payment fence: an operator crediting a bank transfer types
    its reference, and typing the same reference twice is almost always the
    same transfer entered twice. The grant route refuses the second write
    and names this row, so the refusal carries its own evidence.

    Keyed on (reason, ref) rather than ref alone, deliberately — an
    `adjustment` correcting a `manual` row legitimately cites the SAME
    reference, and must not be blocked by it.
    """
    return conn.execute(
        text(
            "SELECT delta, created_at FROM credit_ledger "
            "WHERE organization_id = :org AND reason = :reason AND ref = :ref "
            "ORDER BY created_at LIMIT 1"
        ),
        {"org": org_id, "reason": reason, "ref": ref},
    ).first()


def credit_ledger_rows(conn: Connection, *, org_id: str, limit: int = 50) -> list[Any]:
    """The newest ledger rows, for the customer page's history panel.

    ⚠️ Deltas leave here as they are stored — the caller stringifies. This
    is the table a customer reads in a dispute, and the operator's view of
    it must be the rows, not a reformatting of them.
    """
    return list(
        conn.execute(
            text(
                "SELECT delta, reason, ref, created_at FROM credit_ledger "
                "WHERE organization_id = :org "
                "ORDER BY created_at DESC, id LIMIT :lim"
            ),
            {"org": org_id, "lim": limit},
        )
    )


def record_usage(
    conn: Connection, *, org_id: str, request_id: str, billed_credits: Decimal, **fields: Any
) -> bool:
    """Write one usage event and its ledger draw. Idempotent on ``request_id``.

    Returns True when this call was newly recorded, False when this
    ``(organization_id, request_id)`` pair had already been seen.

    **Idempotency is scoped per organization** (migration 003). It was globally
    unique on ``request_id`` alone, and verification demonstrated the
    consequence: org B posting an id org A had already used got
    ``recorded:false`` and its 500-credit charge silently vanished, while the
    boolean itself leaked whether another tenant had used that id.

    **The ledger write is conditional on the usage insert winning**, which is
    the whole point: a retried request that re-inserts nothing must also
    re-charge nothing. Doing these as two independent statements is how a
    customer gets billed twice for one completion — and a customer billed twice
    is a credibility event, not a rounding error.

    Both statements share the caller's transaction, so they commit or roll back
    together.

    ⚠️ **A REFUSAL comes through this same door** (migration 020, §8.1). Pass
    ``refusal_reason`` and the row records a wall the customer hit instead of a
    call that served. It needs no second writer: a refusal bills 0, and the
    ledger draw below is already conditional on a non-zero charge. A parallel
    insert would be a second seam for one table.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO usage_event
                (organization_id, request_id, billed_credits, user_email,
                 agent, module_slug, model, tier, prompt_tokens,
                 completion_tokens, cached_tokens, provider_cost_usd, run_id, client_ref,
                 task, quantity, unit, served_rank, byok_served, refusal_reason,
                 metering_fault, cache_convention, window_at_call, context_tier,
                 cost_source, build_id, member_proven)
            VALUES
                (:org, :request_id, :billed, :user_email, :agent, :module_slug,
                 :model, :tier, :prompt_tokens, :completion_tokens,
                 :cached_tokens, :provider_cost_usd, :run_id, :client_ref,
                 :task, :quantity, :unit, :served_rank, :byok_served,
                 :refusal_reason, :metering_fault, :cache_convention,
                 :window_at_call, :context_tier, :cost_source, :build_id,
                 :member_proven)
            ON CONFLICT (organization_id, request_id) DO NOTHING
            RETURNING id
            """
        ),
        {
            "org": org_id,
            "request_id": request_id,
            "billed": billed_credits,
            "user_email": fields.get("user_email"),
            "agent": fields.get("agent"),
            "module_slug": fields.get("module_slug"),
            "model": fields.get("model"),
            "tier": fields.get("tier"),
            "prompt_tokens": fields.get("prompt_tokens", 0),
            "completion_tokens": fields.get("completion_tokens", 0),
            "cached_tokens": fields.get("cached_tokens", 0),
            "provider_cost_usd": fields.get("provider_cost_usd"),
            # Migration 031. How `provider_cost_usd` was arrived at: 'vendor'
            # when the provider reported it, 'computed' when we derived it.
            # NULL from any caller that does not say, which is every caller
            # written before this column existed — an estimate must never
            # inherit the word 'vendor' by default.
            "cost_source": fields.get("cost_source"),
            "run_id": fields.get("run_id"),
            # STU-J3b-2a, the `usage_build` migration. The key of one Studio
            # build, which `build_spend` sums. NULL from a caller that sends
            # no `X-CC-Build`, which is each call outside a Studio turn.
            "build_id": fields.get("build_id"),
            # Migration 045 (PLN-6a). NULL from a caller that does not say, such
            # as `/usage/record`. NULL is "unknown" and never "proved".
            "member_proven": fields.get("member_proven"),
            "client_ref": fields.get("client_ref"),
            # CP-10 slice 2 columns. NULL on a row written before this
            # existed, and NULL from any caller that does not say — a
            # guessed unit must not look like a measured one.
            "task": fields.get("task"),
            "quantity": fields.get("quantity"),
            "unit": fields.get("unit"),
            # Migration 013. `served_rank` NULL from a caller that does not
            # say — the internal `/usage/record` route reports no chain, and
            # its rows must not claim rank-1 service nobody observed.
            "served_rank": fields.get("served_rank"),
            "byok_served": bool(fields.get("byok_served", False)),
            # Migration 020. NULL means the call SERVED, which is what every
            # row written before this column existed did. The database CHECK
            # holds the vocabulary closed, so a fourth slug fails here rather
            # than becoming a second name for one wall.
            "refusal_reason": fields.get("refusal_reason"),
            # ⚠️ NOT a refusal. The call SERVED and only our meter failed, so
            # the five counting reads that exclude `refusal_reason` must keep
            # counting this row (`credit_pricing.md` §3.2 clause 3).
            "metering_fault": fields.get("metering_fault"),
            "cache_convention": fields.get("cache_convention"),
            # Migration 024 — WHY the cost is what it is. NULL on a per-unit
            # job, which has neither dimension.
            "window_at_call": fields.get("window_at_call"),
            "context_tier": fields.get("context_tier"),
        },
    ).first()

    if row is None:
        return False

    if billed_credits:
        add_credit(
            conn,
            org_id=org_id,
            delta=-billed_credits,
            reason=LEDGER_REASON_USAGE,
            ref=request_id,
        )

    # 🔴 **The RELEASE, in the SAME transaction as the usage row and the
    # charge** (migration 027, `credit_pricing.md` §5). The hold reserved the
    # worst case; the line above charged the real number; this gives the
    # difference back.
    #
    # ⚠️ **One transaction, or a crash between the two leaves credits
    # stranded** — which is the exact state the sweeper exists to repair, and
    # the point of putting these together is that the sweeper should almost
    # never have anything to do. `record_usage` already runs inside the
    # caller's transaction, so this inherits that guarantee rather than
    # opening a second one.
    #
    # ⚠️ A call that reserved nothing releases nothing. `release_hold` reads
    # the hold's own delta and answers zero when there is no hold, so the
    # unpriced path — every path today — writes no extra row.
    release_hold(conn, org_id=org_id, request_id=request_id)
    return True


def usage_billed(conn: Connection, *, org_id: str, request_id: str) -> Decimal | None:
    """The credits one usage row billed, or ``None`` when no row exists.

    SBX-7a. A replayed sandbox record writes nothing, because
    :func:`record_usage` is idempotent on ``(organization_id, request_id)``.
    The door then answers the FIRST row's figure, so a retry of the gateway
    reads the same number the first try drew.

    Keyed on the org as well as the id, as migration 003 keys the uniqueness.
    A bare ``request_id`` read would tell one tenant what another one billed.
    """
    billed = conn.execute(
        text(
            "SELECT billed_credits FROM usage_event "
            "WHERE organization_id = CAST(:org AS uuid) AND request_id = :rid"
        ),
        {"org": org_id, "rid": request_id},
    ).scalar_one_or_none()
    return None if billed is None else Decimal(billed)


# ── Spend reads (CP-7 slice 1 · D66) ────────────────────────────────────────
#
# ⚠️ **NEITHER QUERY SELECTS `model`, AND THAT IS THE POINT.** D32.7 and D66
# say a customer never sees a model. These two functions are the surface that
# answers "what did we spend it on", so they are exactly where a model column
# would be added by somebody being helpful. `TestNoModelReachesTheCustomer`
# reads this module's AST and fails if `model` appears in either SELECT.
#
# ⚠️ **`user_email` is CALLER-SUPPLIED attribution (`X-CC-Member`), not a
# verified identity.** These are READS, so that is tolerable: an admin looking
# at a cost breakdown is not an authorisation decision. It is NOT tolerable for
# the per-member CAP, which is why the cap engine stays unwired — see H-73.

#: The window every spend read is measured over, in days. NAMED because a
#: figure whose window is unstated reads as authoritative and is not — the
#: same argument `my_billing`'s `windowDays` already makes.
SPEND_WINDOW_DAYS = 30

#: What a usage row is called when it carries no agent and no module. The
#: string is returned to the customer, so it is a word, not a NULL the browser
#: has to decide how to render.
UNATTRIBUTED_ACTIVITY = "unattributed"

#: A NAMED page size. `usage_event` is a table the customer grows by using the
#: product, so an unbounded `SELECT` here is the CP-9 §9.3(6) defect again.
SPEND_PAGE_SIZE = 100


def usage_by_activity(
    conn: Connection,
    *,
    org_id: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    member: str | None = None,
) -> list[dict[str, Any]]:
    """What this organization ran, and what it cost. **Never what it ran ON.**

    Grouped by activity — the agent, else the module, else
    :data:`UNATTRIBUTED_ACTIVITY`. That ordering is D66 (a)'s "the app, the
    agent or the run", narrowed to the two columns `usage_event` actually
    carries for it.

    Pass ``member`` to scope the answer to one person, which is D66 (a)'s own
    view. Leave it ``None`` for the whole organization.

    ⚠️ **`billed_credits` is 0 while the rate card is unpriced (H-42).** The
    call counts are real from the first routed call; the money is not. This
    function does not apologise for that, because `my_billing` reports the same
    zeros from the same rows and a second explanation here would be a second
    vocabulary for one fact.
    """
    total = conn.execute(
        text(
            """
            SELECT COALESCE(agent, module_slug, :unattributed) AS activity,
                   COUNT(*)                                    AS calls,
                   COALESCE(SUM(billed_credits), 0)            AS credits
            FROM usage_event
            WHERE organization_id = :org
              AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              -- 🔴 A REFUSAL IS NOT A CALL (migration 020, §8.1). Without
              -- this the call count inflates while the credit sum stays
              -- right, because a refusal bills 0 — so the two columns
              -- disagree and nothing on the page says why.
              AND refusal_reason IS NULL
              -- ⚠️ The CAST is load-bearing, not decoration. A bare
              -- `:member IS NULL` gives Postgres no type to infer and the
              -- statement fails to PREPARE with AmbiguousParameter — every
              -- call, not just the filtered one. CITEXT (not TEXT) because
              -- that is `user_email`'s own type, and casting to TEXT would
              -- silently reimpose case-sensitive matching on one side.
              AND (CAST(:member AS CITEXT) IS NULL
                   OR user_email = CAST(:member AS CITEXT))
            GROUP BY 1
            ORDER BY credits DESC, calls DESC, activity ASC
            LIMIT :lim
            """
        ),
        {
            "org": org_id,
            "days": days, "start": start, "end": end,
            "member": member,
            "unattributed": UNATTRIBUTED_ACTIVITY,
            "lim": SPEND_PAGE_SIZE,
        },
    )
    return [
        {"activity": r.activity, "calls": int(r.calls), "credits": Decimal(r.credits)}
        for r in total
    ]


def usage_by_member(
    conn: Connection,
    *,
    org_id: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    every_member: bool = False,
) -> list[dict[str, Any]]:
    """Per-member cost for one organization — D66 (b), the admin's read.

    ⚠️ **A read, and only a read.** It writes nothing and it decides nothing.
    The same numbers must not be turned into an enforcement decision without
    first fixing the identity they rest on (H-73).

    A row whose `user_email` is NULL is reported under
    :data:`UNATTRIBUTED_ACTIVITY` rather than dropped. Dropping it would make
    the per-member figures silently fail to add up to the organization total,
    and the admin would have no way to see that they did not.

    ``every_member`` (ORG-USAGE-1, ``launch_surface.md`` §12) drops the
    :data:`SPEND_PAGE_SIZE` cut, so the usage report gets one row for each
    person who spent. ``LIMIT NULL`` is ``LIMIT ALL`` in Postgres. One org and
    the window bound the rows, and the one caller always sends a window. The
    Billing page keeps its page of 100.
    """
    rows = conn.execute(
        text(
            """
            -- ⚠️ **GROUP BY the CITEXT column, never by its ::text cast.**
            -- The cast strips the case-insensitive collation, so
            -- `Alice@Corp.com` and `alice@corp.com` become two rows and one
            -- person's spend is split across both. Measured against a real
            -- server (R8) — this SELECT grouped by the cast in its first
            -- draft and every hermetic assertion still passed.
            --
            -- MIN() rather than a bare projection so the label is
            -- deterministic: within one CITEXT group Postgres is free to
            -- return whichever spelling it stored first.
            SELECT COALESCE(MIN(user_email::text), :unattributed) AS member,
                   COUNT(*)                                       AS calls,
                   COALESCE(SUM(billed_credits), 0)               AS credits
            FROM usage_event
            WHERE organization_id = :org
              AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              -- 🔴 A REFUSAL IS NOT A CALL (migration 020, §8.1). Same
              -- argument as `usage_by_activity`: the count inflates and the
              -- credits do not, so the admin reads two numbers that disagree.
              AND refusal_reason IS NULL
            GROUP BY user_email
            ORDER BY credits DESC, calls DESC, member ASC
            LIMIT CAST(:lim AS bigint)
            """
        ),
        {
            "org": org_id,
            "days": days, "start": start, "end": end,
            "unattributed": UNATTRIBUTED_ACTIVITY,
            "lim": None if every_member else SPEND_PAGE_SIZE,
        },
    )
    return [
        {"member": r.member, "calls": int(r.calls), "credits": Decimal(r.credits)} for r in rows
    ]


def usage_by_app(
    conn: Connection,
    *,
    org_id: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    member: str | None = None,
) -> list[dict[str, Any]]:
    """What each APP spent, and which agents inside it spent it. Usage slice 2.

    Returns one row per app, most expensive first, each carrying ``agents``:
    the same numbers split by agent. An app is ``usage_event.module_slug``,
    which the agents stamp from their own ``config.json`` (usage slice 1).

    🔴 **`usage_by_activity` could never show an app.** It groups by
    ``COALESCE(agent, module_slug)``, and every agent call names its agent, so
    the app column was unreachable. That was harmless while ``module_slug`` was
    always empty. It is not once slice 1 fills it in.

    Pass ``member`` for one person's own view, exactly as
    :func:`usage_by_activity` takes it.

    ⚠️ **Customer-facing, so credits only.** It must never select our cost,
    the model or the tier (D32.7, D66). ``test_customer_console_spend_reads.py``
    reads this function's SQL and fails if it does. The operator's cost comes
    from :func:`usage_cost_by`, joined on by the operator route.

    ⚠️ **Nothing is dropped for want of a name.** A call with no app or no
    agent is reported under :data:`UNATTRIBUTED_ACTIVITY`, so a gap in
    attribution is visible as a row. The list IS cut at
    :data:`SPEND_PAGE_SIZE` apps, like every sibling read, and the operator
    route reports the true count beside it.
    """
    rows = conn.execute(
        text(
            """
            SELECT COALESCE(module_slug, :unattributed) AS app,
                   COALESCE(agent, :unattributed)       AS agent,
                   COUNT(*)                             AS calls,
                   COALESCE(SUM(billed_credits), 0)     AS credits
            FROM usage_event
            WHERE organization_id = :org
              AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              -- 🔴 A REFUSAL IS NOT A CALL (migration 020, §8.1). The same
              -- filter `usage_by_activity` carries, for the same reason.
              AND refusal_reason IS NULL
              -- CITEXT, not TEXT: `usage_by_activity` records why.
              AND (CAST(:member AS CITEXT) IS NULL
                   OR user_email = CAST(:member AS CITEXT))
            GROUP BY 1, 2
            """
        ),
        {"org": org_id, "days": days, "start": start, "end": end, "member": member,
         "unattributed": UNATTRIBUTED_ACTIVITY},
    )
    apps: dict[str, dict[str, Any]] = {}
    for r in rows:
        entry = apps.setdefault(
            r.app, {"app": r.app, "calls": 0, "credits": Decimal(0), "agents": []})
        entry["calls"] += int(r.calls)
        entry["credits"] += Decimal(r.credits)
        entry["agents"].append(
            {"agent": r.agent, "calls": int(r.calls), "credits": Decimal(r.credits)})

    def _order(row: dict[str, Any], key: str) -> tuple[Any, ...]:
        # Most expensive first, then busiest, then by name so a tie is stable.
        return (-row["credits"], -row["calls"], row[key])

    out = sorted(apps.values(), key=lambda a: _order(a, "app"))
    for a in out:
        a["agents"].sort(key=lambda g: _order(g, "agent"))
    return out[:SPEND_PAGE_SIZE]


#: The dimensions :func:`usage_cost_by` may group by, and the SQL for each.
#: ⚠️ A FIXED MAP, never an interpolated column name. The key is the only
#: thing a caller chooses, and an unknown key is a KeyError, not SQL.
_COST_DIMENSIONS: dict[str, tuple[str, ...]] = {
    "app": ("COALESCE(module_slug, :unattributed)",),
    "member": ("COALESCE(MIN(user_email::text), :unattributed)",),
    "app_agent": (
        "COALESCE(module_slug, :unattributed)",
        "COALESCE(agent, :unattributed)",
    ),
}


def usage_cost_by(
    conn: Connection,
    *,
    org_id: str,
    by: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[Any, Decimal]:
    """What the VENDOR charged us, per app, per member or per app-and-agent.

    🔴 **OPERATOR ONLY.** This is our cost, and D66 keeps it off every
    customer screen. No customer route may call this, and
    ``test_usage_breakdown.py`` fails if a ``/my/`` route does. It is separate
    from :func:`usage_by_app` so the customer read never holds this column —
    the spend-reads fence reads that function's SQL for exactly this word.

    Returns ``{key: cost_usd}``. For ``app_agent`` the key is the pair
    ``(app, agent)``. The keys match :func:`usage_by_app` and
    :func:`usage_by_member` exactly, including :data:`UNATTRIBUTED_ACTIVITY`,
    so the operator route joins by key and never re-derives a grouping.

    ⚠️ **Member groups by the CITEXT column**, as :func:`usage_by_member` does,
    so one person's cost is never split across two spellings of their address.
    """
    exprs = _COST_DIMENSIONS[by]
    if by == "member":
        select_keys = exprs[0] + " AS k0"
        group = "user_email"
    else:
        select_keys = ", ".join(f"{e} AS k{i}" for i, e in enumerate(exprs))
        group = ", ".join(str(i + 1) for i in range(len(exprs)))
    rows = conn.execute(
        text(
            f"""
            SELECT {select_keys},
                   COALESCE(SUM(provider_cost_usd), 0) AS cost
            FROM usage_event
            WHERE organization_id = :org
              AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              AND refusal_reason IS NULL
            GROUP BY {group}
            """  # every fragment is a literal from _COST_DIMENSIONS
        ),
        {"org": org_id, "days": days, "start": start, "end": end, "unattributed": UNATTRIBUTED_ACTIVITY},
    )
    out: dict[Any, Decimal] = {}
    for r in rows:
        key = (r.k0, r.k1) if by == "app_agent" else r.k0
        out[key] = Decimal(r.cost)
    return out


# ── The calls of one customer, by tier and by vendor model (task 156) ───────

#: One served model call of a customer in a window. A refusal is no call, and a
#: step of the code sandbox (``credits.SANDBOX_TASK``) has no model.
_CALLS_WHERE = """
    organization_id = :org
      AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
      AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
      AND refusal_reason IS NULL
      AND task IS DISTINCT FROM 'sandbox'
"""


def usage_call_totals(
    conn: Connection,
    *,
    org_id: str,
    by: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[dict[str, Any]]:
    """The calls, the credits and our cost for each ``tier`` or each ``model``.

    🔴 **OPERATOR ONLY** (D66). ``test_usage_breakdown.py`` fails if a customer
    route calls it. A key of None is a call that recorded none, and it stays in
    the list, so the totals of the two lists agree.
    A cost of None is a group with no cost on record, and never a free one.
    """
    column = {"tier": "tier", "model": "model"}[by]
    return [
        {"key": r.key, "calls": int(r.calls), "credits": Decimal(r.credits),
         "cost": None if r.cost is None else Decimal(r.cost)}
        for r in conn.execute(
            text(
                f"""
                SELECT {column} AS key, COUNT(*) AS calls,
                       COALESCE(SUM(billed_credits), 0) AS credits,
                       SUM(provider_cost_usd) AS cost
                FROM usage_event
                WHERE {_CALLS_WHERE}
                GROUP BY 1
                ORDER BY 2 DESC, 1 NULLS LAST
                """  # both fragments are literals of this module
            ),
            {"org": org_id, "days": days, "start": start, "end": end},
        )
    ]


def usage_calls_page(
    conn: Connection,
    *,
    org_id: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    tier: str | None = None,
    model: str | None = None,
    before: str | None = None,
    limit: int = 50,
) -> list[Any]:
    """Single calls of one customer, the newest first. **OPERATOR ONLY** (D66).

    🔴 **It never selects the person.** An operator reads what a call cost and
    which model served it. Who made the call is not in this read. The app is a
    key of ``usage_keys``, so the name of a customer's own app does not leave.

    🔴 **The time is the HOUR, in India.** In a company of one person, the exact
    time of each call shows what that person did. So the page starts after the
    call *before*, an id, and no exact time leaves in a cursor.

    ``backup`` is true when an earlier model of the tier failed. ⚠️ A rank above
    1 alone does not say that (H-82, ``list_tiers``): an image call skips the
    models that read no images, and then its pair is bound to no tier.
    """
    return list(
        conn.execute(
            text(
                f"""
                SELECT id, tier, model, task, served_rank,
                       date_trunc('hour', created_at, :tz) AS hour,
                       (served_rank > 1 AND EXISTS (
                           SELECT 1 FROM tier_binding b
                           WHERE b.model IS NOT NULL
                             AND b.tier = usage_event.tier AND b.task = usage_event.task
                       )) AS backup,
                       CASE WHEN starts_with(module_slug, CAST(:app_prefix AS text))
                                 THEN CAST(:custom_app AS text)
                            WHEN module_slug = ANY(CAST(:modules AS text[]))
                                 THEN module_slug
                       END AS module,
                       billed_credits, provider_cost_usd, cost_source, byok_served,
                       prompt_tokens, completion_tokens, cached_tokens, quantity, unit
                FROM usage_event
                WHERE {_CALLS_WHERE}
                  AND (CAST(:tier AS text) IS NULL OR tier = :tier)
                  AND (CAST(:model AS text) IS NULL OR model = :model)
                  AND (CAST(:before AS uuid) IS NULL
                       OR (created_at, id) < (
                           SELECT p.created_at, p.id FROM usage_event p
                           WHERE p.id = CAST(:before AS uuid) AND p.organization_id = :org))
                ORDER BY created_at DESC, id DESC
                LIMIT :limit
                """  # the fragment is a literal of this module
            ),
            {
                "org": org_id, "days": days, "start": start, "end": end,
                "tier": tier, "model": model, "before": before, "limit": limit, "tz": RANGE_TZ,
                "app_prefix": usage_keys.APP_SLUG_PREFIX, "custom_app": usage_keys.CUSTOM_APP,
                "modules": sorted(usage_keys.MODULE_KEYS),
            },
        )
    )


# ── Aroh Usage, slice USG-1 (operator_usage_analytics.md) ───────────────────

#: The served AI rows of one customer, with no address of our own staff.
#: ``person`` is set only when that person started the AI. The rule is at
#: ``usage_keys.PERSON_FEATURES``. ``module`` is a key of ``usage_keys``, so the
#: free text of ``module_slug`` ends here.
_AI_ROWS = """
    SELECT u.created_at,
           (u.created_at AT TIME ZONE :tz)::date AS day,
           CASE WHEN u.member_proven
                 AND (starts_with(u.module_slug, CAST(:app_prefix AS text))
                      OR u.agent = ANY(CAST(:person_features AS text[]))
                      OR (btrim(u.agent) <> '' AND u.agent !~ CAST(:automatic AS text)))
                THEN u.user_email
           END AS person,
           CASE WHEN starts_with(u.module_slug, CAST(:app_prefix AS text))
                     THEN CAST(:custom_app AS text)
                WHEN u.module_slug = ANY(CAST(:modules AS text[]))
                     THEN u.module_slug
           END AS module
    FROM usage_event u
    WHERE u.organization_id = :org
      AND u.refusal_reason IS NULL
      AND u.created_at >= :start
      AND u.created_at < :end
      AND NOT EXISTS (SELECT 1 FROM operator o
                      WHERE CAST(o.email AS citext) = u.user_email)
"""


def ai_known_from(conn: Connection, *, org_id: str) -> date | None:
    """The first full India day after the last day with no recorded proof.

    None when each call says if its member was proved. Migration 045 added that
    word, so the day of its release holds both kinds and is not known.

    ⚠️ **NULL alone does not mark an old row.** ``POST /usage/record`` takes no
    proof and still writes NULL. So only a NULL up to the day of the first row
    that says it counts here, and a later one moves nothing.
    """
    last = conn.execute(
        text(
            """
            SELECT (u.created_at AT TIME ZONE :tz)::date
            FROM usage_event u
            WHERE u.organization_id = :org
              AND u.member_proven IS NULL
              AND u.created_at < COALESCE((
                    SELECT (((f.created_at AT TIME ZONE :tz)::date + 1)::timestamp
                            AT TIME ZONE :tz)
                    FROM usage_event f
                    WHERE f.organization_id = :org AND f.member_proven IS NOT NULL
                    ORDER BY f.created_at LIMIT 1
                  ), 'infinity')
            ORDER BY u.created_at DESC LIMIT 1
            """
        ),
        {"org": org_id, "tz": RANGE_TZ},
    ).scalar()
    return None if last is None else last + timedelta(days=1)


def ai_people(
    conn: Connection,
    *,
    org_id: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    older: bool = True,
) -> dict[str, Any]:
    """How many people of one customer started AI. **Counts only, operator-only.**

    ⚠️ **It returns no address.** A person is counted in SQL, by the CITEXT
    column, so two spellings of one address are one person.

    ⚠️ **Automatic work is not a person.** It counts in ``calls`` only, so a
    module can have calls and 0 people.

    ⚠️ **Each count starts at ``known_from``**, the calls too, when that day is
    inside its window. A window with no known day has None and no rows, never 0.

    With no ``start``, the window is the last ``days`` days in India, today
    included. ``people7`` and ``people30`` always end today.
    """
    tz = ZoneInfo(RANGE_TZ)
    today = datetime.now(tz).date()
    midnight = lambda d: datetime.combine(d, datetime.min.time(), tzinfo=tz)  # noqa: E731
    tomorrow = midnight(today + timedelta(days=1))
    known = ai_known_from(conn, org_id=org_id)
    # The start date of the customer (migration 052), always a midnight in India.
    begins = None if older else counts_from(conn, org_id=org_id)
    # With a call of today that has no proof, no window has a known day.
    known_today = known is None or known <= today

    def since(at: datetime) -> datetime:
        floors = [f for f in (None if known is None else midnight(known), begins) if f]
        return max([at, *floors])

    lo = since(start or tomorrow - timedelta(days=days))
    hi = end or tomorrow
    fixed = {
        "org": org_id, "tz": RANGE_TZ, "app_prefix": usage_keys.APP_SLUG_PREFIX,
        "automatic": usage_keys.AUTOMATIC_AGENT,
        "person_features": sorted(usage_keys.PERSON_FEATURES),
        "custom_app": usage_keys.CUSTOM_APP, "modules": sorted(usage_keys.MODULE_KEYS),
    }
    out: dict[str, Any] = {
        "people": None, "people7": None, "people30": None,
        "known_from": None if known is None else known.isoformat(),
        "counts_from": None if begins is None else begins.astimezone(tz).date().isoformat(),
        "days": [], "modules": [],
    }
    if not known_today or (begins is not None and begins >= tomorrow):
        return out
    recent = conn.execute(
        text(
            f"""
            SELECT COUNT(DISTINCT person) AS people30,
                   COUNT(DISTINCT person) FILTER (WHERE created_at >= :week) AS people7
            FROM ({_AI_ROWS}) ai
            """  # the fragment is a literal, and each value is a parameter
        ),
        {**fixed, "start": since(tomorrow - timedelta(days=30)), "end": tomorrow,
         "week": since(tomorrow - timedelta(days=7))},
    ).one()
    out.update(people7=int(recent.people7), people30=int(recent.people30))
    if lo >= hi:
        return out
    by_day: dict[Any, int] = {}
    for r in conn.execute(
        text(
            f"""
            SELECT GROUPING(day) AS no_day, GROUPING(module) AS no_module, day, module,
                   COUNT(DISTINCT person) AS people, COUNT(*) AS calls
            FROM ({_AI_ROWS}) ai
            GROUP BY GROUPING SETS ((), (day), (module))
            """  # the fragment is a literal, and each value is a parameter
        ),
        {**fixed, "start": lo, "end": hi},
    ):
        if not r.no_day:
            by_day[r.day] = int(r.people)
        elif r.no_module:
            out["people"] = int(r.people)
        else:
            out["modules"].append(
                {"module": r.module, "people": int(r.people), "calls": int(r.calls)})
    # The largest first, and Unknown last, because it is a gap and not a module.
    out["modules"].sort(key=lambda m: (
        m["module"] is None, -m["people"], -m["calls"], m["module"]))
    first = lo.astimezone(tz).date()
    # Each day has a row, so a chart never draws a line over a gap.
    out["days"] = [
        {"day": d.isoformat(), "people": by_day.get(d, 0)}
        for d in (first + timedelta(days=i)
                  for i in range((hi.astimezone(tz).date() - first).days))
    ]
    return out


# ── The tier words a customer may see (WS-31 slice 3) ───────────────────────
#
# Spec: `ai_metering_and_analytics.md` §8.4 clauses 3 and 5, and D-AI-1.
#
# 🔴 **The label is a display name the operator owns, and there is ONE source
# for it.** `tier_catalog` holds the words. A picker that types its own labels
# is a second source, and the two disagree the first time an operator edits
# one. The customer app reads this function instead.
#
# ⚠️ **`tier_catalog` is a PLATFORM table, not a tenant one.** The slate is the
# same product for every organization, so this read takes no `org_id` and holds
# no `organization_id` predicate. That is not an exemption a caller may copy:
# the route above it still authenticates the customer, and every read that
# touches a customer's OWN rows still scopes by the key.


def visible_tiers(conn: Connection) -> list[dict[str, Any]]:
    """The tiers a customer may pick, in the order the operator set.

    ⚠️ **Three kinds of fact stay behind, and D66 binds the list.** No model,
    no provider and no rate. A tier is the product and a model is supply, so a
    model name here would tell a customer what we buy, and it would let a
    picker save a raw model id (H-72). The price lives on the billing routes,
    which keeps one surface for money instead of two.

    A hidden tier is absent, and it is absent HERE rather than in the browser.
    A filter in the caller is a filter somebody removes.
    """
    rows = conn.execute(
        text(
            """
            SELECT slug, label, blurb
            FROM tier_catalog
            WHERE customer_visible
            ORDER BY sort_order, slug
            """
        )
    )
    return [{"slug": r.slug, "label": r.label, "blurb": r.blurb} for r in rows]


# ── Operator spend reads (WS-31) ────────────────────────────────────────────
#
# 🔴 **THESE TWO READ ACROSS EVERY TENANT, AND THAT IS THE POINT.** Every other
# read in this module is scoped by `organization_id` because R5 says so. These
# are the operator's "how are our customers using AI" question, which cannot be
# answered one tenant at a time, so the scoping happens at the CALLER — the
# route must be behind the operator role gate, never a customer session.
#
# ⚠️ If you are about to reuse one of these for a customer-facing surface, you
# want `usage_by_activity` / `usage_by_member` instead. They take an `org_id`
# and cannot leak. Reaching for these because they return more is how a tenant
# ends up reading another tenant's spend.

#: Longest window an operator may ask for in one query. A year of daily rows is
#: 365 points, which is already more than any chart reads usefully, and an
#: unbounded window lets one request scan the whole table.
USAGE_MAX_DAYS = 365

#: WS-50 slice 7: a chosen date range starts and ends at midnight in India,
#: where the business runs. The default "last N days" window keeps its UTC
#: day buckets, so no existing caller changes.
RANGE_TZ = "Asia/Kolkata"


#: The caller stopped a stream before the provider sent its usage (migration
#: 046, task 3638). Mostly normal traffic, and never an alarm. ⚠️ A report that counts
#: broken meters must leave it out and count it apart.
FAULT_CLIENT_LEFT = "client_left"

#: Every code that the CHECK `usage_event_metering_fault_known` admits. The
#: database is the fence. `test_customer_console_stream_left.py` fails when the
#: two lists disagree.
METERING_FAULTS = frozenset({"usage_partition", "usage_unreadable", FAULT_CLIENT_LEFT})


def unbilled_fleet_total(
    conn: Connection,
    *,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    held_by: str | None = None,
    older: bool = True,
) -> dict[str, int]:
    """Consumption we served and did not bill, over EVERY organization.

    🔴 **This read exists because computing it from the page would never
    fire.** `usage_by_org` sorts by credits descending and caps the page. An
    unbilled call bills ZERO by definition, so a leaking organization sorts
    LAST — and a leak is precisely what pushes it there. A banner fed by the
    page would therefore read "0 unbilled" while the leak ran, and the worse
    the leak got the more certainly it would hide.

    Measured 2026-09-05 on a scratch database: two organizations with a
    faulted call sat at position 5900-odd of 5988, one hundred rows past the
    cap. Same shape as H-76's silent-customer half, same fix — an uncapped
    read beside the paged one.

    ⚠️ **Counts organizations AND calls.** "One customer, 400 calls" is a
    broken integration and "400 customers, one call each" is a broken
    provider. One number cannot say which, and they need different people.

    ⚠️ **``client_left`` is a count of its own** (migration 046, task 3638). A
    caller who stops a stream is mostly normal traffic. In ``calls`` it would raise
    the operator's alarm for a broken provider each day.
    """
    row = conn.execute(
        text(
            f"""
            SELECT COUNT(DISTINCT organization_id) FILTER
                       (WHERE metering_fault <> :client_left) AS orgs,
                   COUNT(*) FILTER
                       (WHERE metering_fault <> :client_left) AS calls,
                   COALESCE(SUM(prompt_tokens + completion_tokens) FILTER
                       (WHERE metering_fault <> :client_left), 0) AS tokens,
                   COUNT(*) FILTER
                       (WHERE metering_fault = :client_left) AS client_left_calls
            FROM usage_event u
            JOIN organization o ON o.id = u.organization_id
            WHERE metering_fault IS NOT NULL
              AND u.created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND u.created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
              AND {customers_held_sql('u.organization_id', held_by)}
              AND {_since_start("u")}
            """
        ),
        {"days": days, "start": start, "end": end, "client_left": FAULT_CLIENT_LEFT,
         "held_by": held_by, "older": older},
    ).one()
    return {
        "orgs": int(row.orgs),
        "calls": int(row.calls),
        "tokens": int(row.tokens),
        "client_left_calls": int(row.client_left_calls),
    }


def last_seen_by_org(conn: Connection, *, held_by: str | None = None) -> dict[str, Any]:
    """Every organization's last AI call, UNCAPPED. slug -> timestamp.

    🔴 **This read exists because the silent-customer flag was computed over
    the capped page** (H-76's second half). The page sorts by spend and keeps
    the top rows, so the quiet-but-funded customer A3 exists to find was the
    exact row the cap removed — silently, above SPEND_PAGE_SIZE
    organizations. One aggregate over the whole table costs one index scan
    and cannot lose anybody.
    """
    rows = conn.execute(
        text(
            f"""
            SELECT o.slug, MAX(u.created_at) AS last_seen
            FROM organization o
            LEFT JOIN usage_event u ON u.organization_id = o.id
            WHERE {customers_held_sql('o.id', held_by)}
            GROUP BY o.slug
            """
        ),
        {"held_by": held_by},
    )
    return {r.slug: r.last_seen for r in rows}


def usage_by_org(
    conn: Connection,
    *,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int = SPEND_PAGE_SIZE,
    slug: str | None = None,
    held_by: str | None = None,
    older: bool = True,
) -> dict[str, Any]:
    """Per-organization AI usage over the window. **Operator-only.**

    ⚠️ **A LEFT JOIN, deliberately.** An organization with no usage must appear
    with zeros rather than vanish: "this customer has bought credits and used
    none" is the single most actionable row on the page, and an INNER JOIN
    silently hides exactly that customer.

    ⚠️ **Purged organizations are RETURNED, not filtered.** Their `usage_event`
    rows survive the purge as billing history, and dropping them here would
    make a past invoice unexplainable. The caller decides whether to show them
    — `partitionRoster` in the console already owns that rule, and a second
    copy of it in SQL would be a second vocabulary for one decision.

    🔴 **The page is CAPPED, and the cap fights the LEFT JOIN.** Rows sort by
    credits descending, so a zero-usage organization sorts LAST — and it is
    precisely the row the LEFT JOIN above exists to include. Past
    `SPEND_PAGE_SIZE` organizations the two rules cancel out and the most
    actionable customers fall off the end.

    Found on 2026-08-30 by running this against a scratch database holding 563
    organizations. It cannot be seen below the cap, so dev, CI and production
    (2 organizations) all agree it is fine.

    This returns `total` so the truncation is at least never SILENT, and the
    console says "100 of 563". The ordering itself is a design question and it
    is NOT settled here: an operator wants the biggest spenders *and* the quiet
    ones, which is two queries or one union, not one `ORDER BY`. HANDOFF H-76.

    ⚠️ **`limit` is a real parameter, not a test hook.** A paginated read owes
    its caller a page size. It exists because the alternative was a test that
    asserted a zero-usage organization appears in the DEFAULT page — which is
    the very thing the cap makes untrue, so the test passed or failed on
    whether the fixture's random slug sorted into the first hundred. A test
    that encodes the defect it is meant to catch is worse than no test.

    🔴 **`slug` narrows the read to ONE organization, and it is NOT a tenancy
    boundary** (HANDOFF H-83). It answers "give me this customer's row of the
    operator page" without asking for a page big enough to hold every other
    customer. That question used to be asked with a large `limit`, and a large
    `limit` is a bet on the size of the table: the bound was sized at 563
    organizations, the scratch database reached 25,959 by 2026-08-31, and the
    zero-usage block moved past the page. That count is a MEASUREMENT on that
    date and not the size today — a scratch database gets reset. A filter
    cannot expire that way.

    ⚠️ **Do NOT read `slug` as permission to serve this to a customer.** The
    section note above still binds — a customer-facing surface takes
    `usage_by_activity` or `usage_by_member`, which carry an `org_id` and
    cannot leak. This parameter narrows an operator read that is already behind
    the operator role gate. It never establishes one.
    """
    rows = conn.execute(
        text(
            f"""
            SELECT o.slug                                AS slug,
                   o.name                                AS name,
                   -- 🔴 **A FILTER clause, never a WHERE clause** (migration
                   -- 020, §8.1). A WHERE on the right-hand table turns the
                   -- LEFT JOIN below into an inner join, and the zero-usage
                   -- organization this read exists to show disappears. An ON
                   -- clause keeps the join and still hides the refusal from
                   -- `MAX(u.created_at)`, which makes a customer at a wall
                   -- read as SILENT to A3.
                   COUNT(u.id) FILTER
                       (WHERE k.kept AND u.refusal_reason IS NULL)  AS calls,
                   COALESCE(SUM(u.billed_credits) FILTER (WHERE k.kept), 0) AS credits,
                   -- The COSTED slice: SUM skips NULL cost rows, so a ratio
                   -- of all-calls credits over some-calls cost overstates
                   -- the margin. These two keep the numerator honest.
                   COUNT(u.id) FILTER
                       (WHERE k.kept AND u.provider_cost_usd IS NOT NULL)
                                                         AS costed_calls,
                   COALESCE(SUM(u.billed_credits) FILTER
                       (WHERE k.kept AND u.provider_cost_usd IS NOT NULL), 0)
                                                         AS costed_credits,
                   -- The same FILTER, for the same reason: a member who only
                   -- hit a wall this month made no call, and counting them
                   -- here would report activity nobody had.
                   COUNT(DISTINCT u.user_email) FILTER
                       (WHERE k.kept AND u.refusal_reason IS NULL) AS members,
                   -- 🔴 **A5's whole point, on the operator's page.** Without
                   -- this the refusal column is written and read by nobody:
                   -- a walled customer loses `silent` (their `last_seen`
                   -- moved) and gains NOTHING, so the wall makes them HARDER
                   -- to find than silence did. The inverted FILTER, over the
                   -- same window, so `calls` and `refusals` are comparable.
                   COUNT(u.id) FILTER
                       (WHERE k.kept AND u.refusal_reason IS NOT NULL) AS refusals,
                   -- 🔴 **Calls this customer RECEIVED and we did not bill**
                   -- (migrations 023 and 025). The meter failed, so we chose
                   -- to absorb the cost rather than send a number we could
                   -- not defend. That choice is only defensible while it is
                   -- rare, and until this column nothing measured whether it
                   -- was — the only trace was a log line.
                   --
                   -- ⚠️ NOT a refusal and NOT excluded from `calls`. The
                   -- customer holds their completion. What is missing is our
                   -- money, not their service.
                   --
                   -- ⚠️ `client_left` is counted apart (migration 046). A NULL
                   -- fault gives NULL here, so a metered call is never in it.
                   COUNT(u.id) FILTER
                       (WHERE k.kept AND u.metering_fault <> :client_left) AS unbilled_calls,
                   COUNT(u.id) FILTER
                       (WHERE k.kept AND u.metering_fault = :client_left)
                                                         AS client_left_calls,
                   -- The tokens those calls consumed, so the size of the leak
                   -- is legible rather than just its count. ⚠️ Zero on an
                   -- `usage_unreadable` row BY DEFINITION — we could not read
                   -- them — so a large count beside a small token total is
                   -- itself the signal that the shape, not the arithmetic, is
                   -- what broke.
                   COALESCE(SUM(u.prompt_tokens + u.completion_tokens) FILTER
                       (WHERE k.kept AND u.metering_fault <> :client_left), 0)
                                                         AS unbilled_tokens,
                   COALESCE(SUM(u.provider_cost_usd) FILTER (WHERE k.kept), 0) AS cost_usd,
                   -- ⚠️ `last_seen` takes NO filter, on purpose. A refusal
                   -- MUST move it — a customer at a wall is a customer who is
                   -- trying, and hiding that makes them read as silent.
                   -- The start date does not cut it either: a clean start made
                   -- each customer read as silent until their next call.
                   MAX(u.created_at)                     AS last_seen
            FROM organization o
            LEFT JOIN usage_event u
                   ON u.organization_id = o.id
                  AND u.created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND u.created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
            -- Kept by the start date (migration 052). It is in each FILTER and not
            -- in the join, because `last_seen` must see the older rows too.
            CROSS JOIN LATERAL (SELECT {_since_start("u")} AS kept) k
            -- 🔴 **A WHERE on `o`, and it does NOT undo the LEFT JOIN.** The
            -- rule this file repeats is about the RIGHT-hand table: a WHERE on
            -- `u` drops the rows the join exists to keep. `o.slug` is the LEFT
            -- side, so this narrows which organizations are considered and
            -- still returns the chosen one with zeros when it has no usage.
            -- ⚠️ The CAST is load-bearing, for the reason `usage_daily`
            -- records: a bare `:slug IS NULL` gives Postgres no type to infer
            -- and the statement fails to PREPARE with AmbiguousParameter, on
            -- every call including the unfiltered one.
            WHERE (CAST(:slug AS TEXT) IS NULL OR o.slug = CAST(:slug AS TEXT))
              AND {customers_held_sql('o.id', held_by)}
            GROUP BY o.id, o.slug, o.name
            ORDER BY credits DESC, calls DESC, o.slug ASC
            LIMIT :lim
            """
        ),
        {
            "days": days, "start": start, "end": end,
            "lim": max(1, int(limit)), "slug": slug,
            "client_left": FAULT_CLIENT_LEFT, "held_by": held_by, "older": older,
        },
    )
    out = [
        {
            "slug": r.slug,
            "name": r.name,
            "calls": int(r.calls),
            "credits": Decimal(r.credits),
            "costed_calls": int(r.costed_calls),
            "costed_credits": Decimal(r.costed_credits),
            "members": int(r.members),
            # A plain count, never money. It is how many times we said no.
            "refusals": int(r.refusals),
            # 🔴 What this customer used and we did not charge for. A count and
            # the tokens behind it — never an estimate of the money, because
            # estimating is the defect migration 023 exists to stop.
            "unbilled_calls": int(r.unbilled_calls),
            "unbilled_tokens": int(r.unbilled_tokens),
            # Streams the caller stopped before the usage arrived. No alarm.
            "client_left_calls": int(r.client_left_calls),
            "cost_usd": Decimal(r.cost_usd),
            "last_seen": r.last_seen.isoformat() if r.last_seen else None,
        }
        for r in rows
    ]
    # ⚠️ Counted separately, and cheaply — `count(*)` over `organization` reads
    # one small table. Counting the joined result would repeat the aggregate
    # for no extra truth.
    #
    # ⚠️ **The same filter, or the page lies about its own truncation.** A
    # filtered read returns one row, and a total taken over the whole table
    # would make `shown < total` — which the console renders as "1 of 25,959".
    total = conn.execute(
        text(
            "SELECT count(*) FROM organization o "
            "WHERE (CAST(:slug AS TEXT) IS NULL OR o.slug = CAST(:slug AS TEXT)) "
            f"AND {customers_held_sql('o.id', held_by)}"
        ),
        {"slug": slug, "held_by": held_by},
    ).scalar_one()
    return {"rows": out, "total": int(total), "shown": len(out)}


def usage_daily(
    conn: Connection,
    *,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
    org_id: str | None = None,
    held_by: str | None = None,
    older: bool = True,
) -> list[dict[str, Any]]:
    """AI usage per day. One series, two callers.

    Pass ``org_id`` for one organization — that is the customer-facing trend,
    and it is tenant-safe. Leave it ``None`` for the platform total, which is
    operator-only. ``held_by`` narrows that total to the customers of one person.

    🔴 **The gap fill is the whole function.** A series built by grouping
    `usage_event` alone returns only days that HAVE rows, and a chart drawing a
    straight line between two points a week apart reads as steady usage across
    a week that had none. `generate_series` emits every day in the window and
    the LEFT JOIN fills the rest with zeros.

    ⚠️ The `CAST(:org AS UUID)` is load-bearing for the same reason the CAST in
    `usage_by_activity` is: a bare ``:org IS NULL`` gives Postgres no type to
    infer and the statement fails to PREPARE with AmbiguousParameter — on every
    call, including the unfiltered one.
    """
    rows = conn.execute(
        text(
            f"""
            WITH span AS (
              -- WS-50 slice 7: a chosen range draws its own days, cut at
              -- midnight in :tz. With no range, the last :days days, as before.
              SELECT generate_series(
                       COALESCE(date_trunc('day', CAST(:start AS timestamptz) AT TIME ZONE :tz),
                                date_trunc('day', now() AT TIME ZONE :tz
                                                  - make_interval(days => :days - 1))),
                       COALESCE(date_trunc('day', (CAST(:end AS timestamptz) - interval '1 second')
                                                  AT TIME ZONE :tz),
                                date_trunc('day', now() AT TIME ZONE :tz)),
                       interval '1 day'
                     ) AS day
            )
            SELECT s.day::date                        AS day,
                   -- 🔴 **A FILTER clause, never a WHERE clause** (migration
                   -- 020, §8.1). The LEFT JOIN onto `generate_series` is the
                   -- whole gap fill: a WHERE on `u` drops every day that has
                   -- only refusals, and the chart draws a straight line
                   -- across it as if usage were steady.
                   COUNT(u.id) FILTER
                       (WHERE u.refusal_reason IS NULL) AS calls,
                   COALESCE(SUM(u.billed_credits), 0) AS credits
            FROM span s
            -- The inner pair keeps the empty days: the join to `span` is still LEFT.
            LEFT JOIN (usage_event u JOIN organization o ON o.id = u.organization_id)
                   ON date_trunc('day', u.created_at AT TIME ZONE :tz) = s.day
                  AND (CAST(:org AS UUID) IS NULL
                       OR u.organization_id = CAST(:org AS UUID))
                  AND {customers_held_sql('u.organization_id', held_by)}
                  AND {_since_start("u")}
            GROUP BY s.day
            ORDER BY s.day
            """
        ),
        {"days": days, "start": start, "end": end, "org": org_id, "held_by": held_by, "older": older,
         "tz": "UTC" if start is None else RANGE_TZ},
    )
    return [
        {"day": r.day.isoformat(), "calls": int(r.calls), "credits": Decimal(r.credits)}
        for r in rows
    ]


def recent_burn_by_org(
    conn: Connection, *, days: int, org_id: str | None = None, held_by: str | None = None
) -> dict[str, Decimal]:
    """Credits billed in the last *days*, by organization. For the low warning.

    With *org_id* it reads that organization only. An organization with no use
    in the window has no entry.
    """
    rows = conn.execute(
        text(
            "SELECT organization_id, SUM(billed_credits) AS burn "
            "FROM usage_event "
            "WHERE created_at >= now() - make_interval(days => :d) "
            "  AND (CAST(:o AS uuid) IS NULL OR organization_id = CAST(:o AS uuid)) "
            f"  AND {customers_held_sql('organization_id', held_by)} "
            "GROUP BY organization_id"
        ),
        {"d": days, "o": org_id, "held_by": held_by},
    )
    return {str(r.organization_id): Decimal(r.burn) for r in rows}


def open_holds_by_org(
    conn: Connection, *, org_id: str | None = None, held_by: str | None = None
) -> dict[str, Decimal]:
    """The credits that calls reserve now, by organization.

    The balance includes them. The low warning must not: during a long answer it
    would say "no credits" to a customer who has some.

    It reads the last 3 hours only. The sweeper closes each older reserve.
    """
    rows = conn.execute(
        text(
            "SELECT h.organization_id, -SUM(h.delta) AS held FROM credit_ledger h "
            "WHERE h.reason = 'hold' AND h.created_at > now() - interval '3 hours' "
            "  AND (CAST(:o AS uuid) IS NULL OR h.organization_id = CAST(:o AS uuid)) "
            "  AND NOT EXISTS (SELECT 1 FROM credit_ledger r "
            "      WHERE r.organization_id = h.organization_id "
            "        AND r.ref = h.ref AND r.reason = 'release') "
            f"  AND {customers_held_sql('h.organization_id', held_by)} "
            "GROUP BY h.organization_id"
        ),
        {"o": org_id, "held_by": held_by},
    )
    return {str(r.organization_id): Decimal(r.held) for r in rows}


def credit_balance_by_org(
    conn: Connection, *, settled: bool = False, held_by: str | None = None
) -> dict[str, Decimal]:
    """Credit balance for every organization, keyed by slug. **Operator-only.**

    ⚠️ **Summed from the ledger, never read from a column.** `credit_ledger` is
    the authority and `balance_of` already sums it for one organization. A
    stored balance column would be a second authority, and the two disagree the
    first time a write lands outside the path that maintains it.

    ⚠️ An organization with no ledger row returns 0, not a missing key. The
    caller renders every organization, and a `KeyError` inside a page that
    lists all of them is a blank page rather than a missing cell.

    🔴 **UNCAPPED, since 2026-08-30 — this carried `LIMIT 100` with no ORDER
    BY.** Above a hundred organizations, an ARBITRARY hundred had balances and
    every other org silently read 0: a funded, visible customer could render a
    zero balance, a None runway and no silent flag, differently on each
    request. Found by the H-76 test that crowds the page past its cap. A page
    may be capped; the FACTS a page is judged from may not.

    With ``settled``, each open reserve is given back (:func:`settled_balance`).
    """
    rows = conn.execute(
        text(
            f"""
            SELECT o.slug                       AS slug,
                   COALESCE(SUM(l.delta), 0)    AS balance
            FROM organization o
            LEFT JOIN credit_ledger l ON l.organization_id = o.id
              AND NOT (:settled AND l.reason IN ('hold', 'release'))
            WHERE {customers_held_sql('o.id', held_by)}
            GROUP BY o.id, o.slug
            """
        ),
        {"settled": settled, "held_by": held_by},
    )
    return {r.slug: Decimal(r.balance) for r in rows}


# ── Keys ────────────────────────────────────────────────────────────────────


def live_key_count_by_org(conn: Connection, *, held_by: str | None = None) -> dict[str, int]:
    """How many LIVE `cc_live_` keys each organization holds, keyed by slug.

    🔴 **Why the operator list needs this at all.** A customer's deployment
    presents its organization key to the Router on every AI call. Without one,
    nothing that deployment does can be served or billed — and until now
    nothing anywhere said so. `hathi-labs-llp` was provisioned and ran for
    weeks with zero keys, and the go-live rail could not report it because the
    catalog read carries no key facts. Measured 2026-09-21.

    ⚠️ **An organization with no key returns 0, not a missing entry.** The
    caller renders every organization, and a `KeyError` inside a page that
    lists all of them is a blank page rather than a missing cell — the same
    rule `credit_balance_by_org` states.

    ⚠️ **LIVE only.** A revoked key is not a key: it authenticates nothing, so
    counting it would report a deployment as armed when every call it makes
    is refused.

    ⚠️ **Uncapped.** This is a FACT a page is judged from, and H-76 records
    what a cap on one of those does — an arbitrary subset gets the truth and
    the rest silently read zero.
    """
    rows = conn.execute(
        text(
            f"""
            SELECT o.slug                AS slug,
                   COUNT(k.id)           AS live_keys
            FROM organization o
            LEFT JOIN llm_api_key k
                   ON k.organization_id = o.id
                  AND k.revoked_at IS NULL
            WHERE {customers_held_sql('o.id', held_by)}
            GROUP BY o.id, o.slug
            """
        ),
        {"held_by": held_by},
    )
    return {r.slug: int(r.live_keys) for r in rows}


def has_live_key(conn: Connection, *, org_id: str) -> bool:
    """Does this ONE organization hold an unrevoked key?

    The single-org form of :func:`live_key_count_by_org`, and the guard that
    makes provisioning's auto-mint idempotent. Provisioning is re-run by
    design — on a retrying signup form, on an operator correcting a name — and
    a mint with no guard would issue a fresh key on every one of those, leaving
    a pile of live credentials nobody asked for and nobody can tell apart.

    ⚠️ **LIVE only, for the reason its sibling states.** A revoked key
    authenticates nothing, so treating it as "already has one" would leave an
    organization permanently unable to be re-armed by a re-provision.

    ⚠️ **EXISTS, never a count.** The caller asks a yes/no question, and the
    planner can stop at the first row.
    """
    row = conn.execute(
        text(
            "SELECT 1 FROM llm_api_key "
            "WHERE organization_id = :org AND revoked_at IS NULL LIMIT 1"
        ),
        {"org": org_id},
    ).first()
    return row is not None


def issue_key(
    conn: Connection,
    *,
    org_id: str,
    prefix: str,
    key_hash: str,
    label: str | None = None,
    created_by: str | None = None,
) -> str:
    """Store a freshly minted key. The secret is never passed here — only its hash."""
    row = conn.execute(
        text(
            """
            INSERT INTO llm_api_key
                (organization_id, prefix, key_hash, label, created_by)
            VALUES (:org, :prefix, :hash, :label, :by)
            RETURNING id
            """
        ),
        {"org": org_id, "prefix": prefix, "hash": key_hash, "label": label, "by": created_by},
    ).first()
    assert row is not None
    return str(row[0])


def revoke_key(conn: Connection, *, org_id: str, prefix: str) -> dict[str, Any] | None:
    """Revoke a key. Scoped to the owning org so one customer's admin surface
    can never revoke another's key by guessing a prefix.

    Returns the ``label`` of the key that this call revoked, or None when no
    live key matched. A key can have no label, so read the None and not the
    label."""
    row = conn.execute(
        text(
            """
            UPDATE llm_api_key SET revoked_at = now()
            WHERE prefix = :prefix AND organization_id = :org
              AND revoked_at IS NULL
            RETURNING label
            """
        ),
        {"prefix": prefix, "org": org_id},
    ).mappings().first()
    return None if row is None else dict(row)


def list_keys(conn: Connection, *, org_id: str) -> list[dict[str, Any]]:
    """Keys for one org. Returns prefixes and metadata — **never** ``key_hash``.

    The hash is excluded at the SQL level rather than filtered afterwards: a
    column that is never selected cannot be leaked by a later caller that
    forgets to strip it before serialising.
    """
    return [
        {"prefix": r[0], "label": r[1], "created_at": r[2].isoformat(), "revoked": r[3] is not None}
        for r in conn.execute(
            text(
                "SELECT prefix, label, created_at, revoked_at FROM llm_api_key "
                "WHERE organization_id = :org ORDER BY created_at DESC"
            ),
            {"org": org_id},
        )
    ]


def issue_deployment_key(
    conn: Connection,
    *,
    deployment_id: str,
    prefix: str,
    key_hash: str,
    label: str | None = None,
    created_by: str | None = None,
    capabilities: list[str] | None = None,
) -> str:
    """Store a freshly minted **deployment** key. Only the hash is passed here.

    Mirrors :func:`issue_key` deliberately rather than generalising it: the two
    write different tables with different owners (an ``organization`` there, a
    ``deployment`` here), and a single function taking "which kind" would put
    that decision at every call site.

    ⚠️ CP-2b ships **no HTTP route that calls this** — no done-when specifies
    one, and issuing a real ``cc_depl_`` key into a live deployment is
    OWNER-GATE (§8 gate 7). It exists so fixtures and, later, an operator
    surface have one implementation of the write.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO deployment_key
                (deployment_id, prefix, key_hash, label, created_by,
                 capabilities)
            VALUES (:dep, :prefix, :hash, :label, :by,
                    COALESCE(CAST(:caps AS TEXT[]), '{resolve}'))
            RETURNING id
            """
        ),
        {
            "dep": deployment_id,
            "prefix": prefix,
            "hash": key_hash,
            "label": label,
            "by": created_by,
            "caps": capabilities,
        },
    ).first()
    assert row is not None
    return str(row[0])


def resolve_deployment_key(conn: Connection, *, prefix: str) -> tuple[str, str, list[str]] | None:
    """Look up a live deployment key → ``(deployment_id, key_hash, caps)``.

    ``revoked_at IS NULL`` is resolved here rather than left to the caller, for
    the same reason :func:`resolve_key` does it: "did you also check…" is
    exactly the step a second call site forgets.

    Deliberately **no join to `deployment`** and no status filter on it. A
    deployment's own ``status`` (``active|draining|retired``) is an operational
    fact about a box, and nothing in CP-2b decides what a ``draining`` box's
    key should do; inventing an answer here would make sign-in for a whole
    customer depend on a column no ticket has specified. The credential's own
    ``revoked_at`` is the revocation channel.
    """
    row = conn.execute(
        text(
            """
            SELECT deployment_id, key_hash, capabilities
            FROM deployment_key
            WHERE prefix = :prefix AND revoked_at IS NULL
            """
        ),
        {"prefix": prefix},
    ).first()
    return (str(row[0]), row[1], list(row[2])) if row else None


# ── Placement (WS-29 MT-1j slice 4 · D46.6) ─────────────────────────────────
#
# The three statements provisioning needs to put an organization on a box. They
# are separate rather than one "upsert the placement" helper because the
# decision between them is a REFUSAL, and a helper that both moved and refused
# would put that decision at every call site.


def deployment_by_label(conn: Connection, *, label: str) -> str | None:
    """The deployment carrying this ``label``, or ``None``.

    ``deployment.label`` is ``UNIQUE`` (``001_customer_console.sql:84``), which
    is what lets provisioning take a NAME from an operator instead of a UUID —
    and what makes "which box" something a human can say out loud during an
    incident.

    ⚠️ **There is no ``count(*) = 1`` fallback and there must never be one.**
    Inferring the deployment from "there is only one" would be a fourth copy of
    the sole-organization guess MT-1j exists to retire (``key_store.py:114-139``
    · ``model_config.py:40-48`` · ``acb_common/placement.py:46-50``), and it
    would silently mis-place every organization the day a second box exists.
    Forbidden by name — ``saas_multitenancy.md`` §11 MT-1j slice 4, D46.6
    adjudication item 3. ``None`` here is the caller's 404.
    """
    row = conn.execute(
        text("SELECT id FROM deployment WHERE label = :label"),
        {"label": label},
    ).first()
    return str(row[0]) if row else None


def current_placement(conn: Connection, *, org_id: str) -> str | None:
    """The deployment this organization is placed on now, or ``None``.

    Read *before* the write, because :func:`place_organization` conflicts to
    ``DO NOTHING``: without this read, re-provisioning under a different label
    would answer 200 while leaving the organization exactly where it was — the
    caller believing a move happened is worse than the refusal.
    """
    row = conn.execute(
        text("SELECT deployment_id FROM org_placement WHERE organization_id = :org"),
        {"org": org_id},
    ).first()
    return str(row[0]) if row else None


def org_owned_by_other(conn: Connection, *, org_id: str, owner_email: str) -> bool:
    """True iff the org already has an owner membership held by a DIFFERENT email.

    The deployment-key provision arm **creates only, it never joins** (WS-31
    CP-2c slice 1, R11). It may complete an org that has no owner yet — the
    crash-after-org-before-membership resume shape — and it may idempotently
    re-affirm the same owner, but it must REFUSE to write into an org already
    owned by someone else. Without that refusal a per-box ``provision`` key,
    driven in slice 2 by a user-supplied slug from an UNAUTHENTICATED signup
    form, makes its caller a co-owner of a stranger's organization; the refusal
    therefore lives at the CONSOLE door, not the gateway.

    The predicate keys on **ownership**, which resolves all three cases with one
    read: a slug with no owner is not a conflict (it may be completed), the same
    owner is not a conflict (idempotent retry), a different owner is. ``email``
    is ``CITEXT`` (``001_customer_console.sql:110``), so ``Ada@Corp.com`` cannot
    slip past a membership owned by ``ada@corp.com`` — the inequality is
    case-insensitive without a ``lower()`` on either side.

    Read-only: no engine site, no write, so a refusal on this path rolls back a
    transaction that has written nothing that will commit (R5(b)).
    """
    return bool(
        conn.execute(
            text(
                """
                SELECT EXISTS (
                    SELECT 1 FROM org_membership m
                    JOIN user_identity ui ON ui.id = m.user_identity_id
                    WHERE m.organization_id = :org
                      AND m.role = 'owner'
                      AND ui.email <> :owner_email
                )
                """
            ),
            {"org": org_id, "owner_email": owner_email},
        ).scalar_one()
    )


def org_has_only_other_owners(conn: Connection, *, org_id: str, owner_email: str) -> bool:
    """True when the org has an owner, and *owner_email* is not one of them.

    The question of the OPERATOR arm (SGN-8). :func:`org_owned_by_other` asks
    if ANY other person is an owner, and it stays the question of the
    deployment-key arm. An org with two owners (task 6438 "Make owner") is
    complete for each of them on the operator arm. ``email`` is ``CITEXT``.
    """
    return bool(
        conn.execute(
            text(
                """
                SELECT count(*) > 0 AND NOT bool_or(ui.email = :owner_email)
                  FROM org_membership m
                  JOIN user_identity ui ON ui.id = m.user_identity_id
                 WHERE m.organization_id = :org AND m.role = 'owner'
                """
            ),
            {"org": org_id, "owner_email": owner_email},
        ).scalar_one()
    )


def place_organization(conn: Connection, *, org_id: str, deployment_id: str) -> None:
    """Place an organization on a deployment. **Never moves one.**

    ``ON CONFLICT (organization_id) DO NOTHING``: a re-run is a no-op and
    ``moved_at`` is untouched, because a MOVE is a separate operator act with
    its own semantics (the fixture at ``test_customer_console_resolve.py:249``
    sketches them) owned by a future placement ticket — D46.6 adjudication item
    4. This function refuses nothing and moves nothing; deciding whether the
    row that is already there is the *right* one is :func:`current_placement`'s
    answer and the caller's decision.

    ``database_target`` is deliberately absent from the column list, so it
    lands NULL: day one every row resolves to the same target and the
    INDIRECTION is the point (``001_customer_console.sql:99-104``). A value
    arrives when a real need names one — stated, not forgotten.
    """
    conn.execute(
        text(
            """
            INSERT INTO org_placement (organization_id, deployment_id)
            VALUES (:org, :dep)
            ON CONFLICT (organization_id) DO NOTHING
            """
        ),
        {"org": org_id, "dep": deployment_id},
    )


#: A person who left one organization can start in another (task 7079). Off by
#: default. The Console reads it on each request.
REMOVED_ROW_YIELDS_FLAG = "CUSTOMER_CONSOLE_REMOVED_ROW_YIELDS"


def removed_row_yields() -> bool:
    """Can a ``removed`` row go beside the row that the box names? **Off** unless set."""
    said = os.environ.get(REMOVED_ROW_YIELDS_FLAG, "")
    return said.strip().lower() in ("1", "true", "yes", "on")


#: Task 7134. The switch of :func:`return_as_plain_member`. Off by default.
RETURN_AS_MEMBER_FLAG = "CUSTOMER_CONSOLE_RETURN_AS_MEMBER"


def return_as_member() -> bool:
    """Does a removed person come back with the role ``member``? **Off** unless set."""
    said = os.environ.get(RETURN_AS_MEMBER_FLAG, "")
    return said.strip().lower() in ("1", "true", "yes", "on")


def deployment_visible_orgs(
    conn: Connection, *, deployment_id: str, email: str, works_in: str | None = None
) -> list[dict[str, Any]]:
    """Every organization this deployment may see for this email.

    **The predicate IS the acceptance criterion** (CP-2b clause 4): a
    deployment key resolves an email *if and only if* that email holds a
    membership in an organization whose **current** ``org_placement.
    deployment_id`` equals the key's deployment. *Placement is the boundary,
    not the organization* — which is what makes the pooled case work rather
    than falsify it: re-place an org onto this deployment and the same key
    starts resolving it, with no key change.

    Three consequences worth stating, because each is a decision:

    * ``org_placement`` is joined, not left-joined. An organization with no
      placement row is placed **nowhere**, and nowhere is not here.
    * ``user_identity.email`` is ``CITEXT`` (001:110), so ``Ada@Corp.com`` and
      ``ada@corp.com`` are one person without a ``lower()`` on either side —
      and therefore without defeating the unique index. (The *tenant* plane's
      projection is plain ``TEXT`` with a ``lower(email)`` index and needs the
      opposite care; that half is CP-2b's deployment side, not this one.)
    * ``org_membership.status`` hides ONE thing: an invitation that the person
      never accepted, beside a better row of theirs (task 7052,
      :func:`lifecycle.drop_unaccepted`). Every other status stays visible,
      ``removed`` included. With :data:`REMOVED_ROW_YIELDS_FLAG` on, a
      ``removed`` row goes too, but only beside a better row that *works_in*
      names (task 7079). A caller passes ``X-CC-Session-Org`` as sent. With
      no name, the ``removed`` row stays and the doors answer 409. Clause 4 states the criterion as *holds a
      membership*, and clause 5 names no case "membership was removed".

    ``ORDER BY o.slug`` so the answer is stable: a caller comparing two
    responses, and a fence asserting a list, must not depend on the planner.
    """
    return lifecycle.drop_unaccepted([
        {
            "organization_id": str(r[0]),
            "slug": r[1],
            "status": r[2],
            #: `org_placement.database_target` is nullable with no default
            #: (001:104) — day one every row resolves to the same target and
            #: the INDIRECTION is the point. NULL is a legitimate answer and
            #: reaches the wire as `null`, never as an invented string.
            "placement": r[3],
            "identity_id": str(r[4]),
            #: When the free trial ends, or NULL. LEFT JOINed, because an
            #: organization with no subscription row is a real (if broken)
            #: state and must not vanish from a sign-in answer because of it.
            #: Sign-in carries it so the customer's own app can say "trial, N
            #: days left" without a second round trip to a billing door it is
            #: not entitled to reach (CP-2j).
            "trial_ends_at": r[5],
            "membership_status": r[6],
            "joined_at": r[7],
        }
        for r in conn.execute(
            text(
                """
                SELECT o.id, o.slug, o.status, p.database_target, ui.id,
                       s.trial_ends_at, m.status, m.joined_at
                FROM user_identity ui
                JOIN org_membership m ON m.user_identity_id = ui.id
                JOIN organization o ON o.id = m.organization_id
                JOIN org_placement p ON p.organization_id = o.id
                LEFT JOIN org_subscription s ON s.organization_id = o.id
                WHERE ui.email = :email AND p.deployment_id = :dep
                ORDER BY o.slug
                """
            ),
            {"email": email, "dep": deployment_id},
        )
    ], works_in=works_in if removed_row_yields() else None)


def has_membership_row(
    conn: Connection, *, deployment_id: str, email: str, slug: str
) -> bool:
    """Has this person ANY membership row in the org *slug* that this box serves?

    A Metorite box serves an org by its placement, and an app box by ``org_app``.

    Only :func:`auth.check_session_org` asks, after a mismatch. It reads the rows
    that :func:`lifecycle.drop_unaccepted` hides, the open invitation above all.
    """
    return conn.execute(
        text(
            """
            SELECT 1
              FROM user_identity ui
              JOIN org_membership m ON m.user_identity_id = ui.id
              JOIN organization o ON o.id = m.organization_id
             WHERE ui.email = :email AND o.slug = :slug
               AND (EXISTS (SELECT 1 FROM org_placement p
                            WHERE p.organization_id = o.id AND p.deployment_id = :dep)
                    OR EXISTS (SELECT 1 FROM org_app a
                               WHERE a.organization_id = o.id AND a.deployment_id = :dep))
             LIMIT 1
            """
        ),
        {"email": email, "dep": deployment_id, "slug": slug},
    ).first() is not None


def deployment_placed_orgs(conn: Connection, *, deployment_id: str) -> list[dict[str, Any]]:
    """Every organization PLACED on this deployment, with its owner.

    The sibling of :func:`deployment_visible_orgs`, and the difference is the
    whole point: that one is bounded by an EMAIL (placement ∩ membership, to
    answer *"may this person sign in"*), and this one is bounded by the
    DEPLOYMENT alone, to answer *"which customers am I supposed to be serving?"*

    ⚠️ **Why this exists.** The operator arm of ``POST /orgs/provision`` writes
    the Console plane only. Nothing ever wrote the TENANT plane for an
    operator-created customer, so its owner signed in, was admitted by the
    registry, and landed on *"No organization is linked to this email"* —
    ``/me/access`` reads the tenant plane, and there was no row there.
    ``deploy/hostinger/CUSTOMER_CONSOLE.md`` recorded the gap in prose (*"pure
    operator onboarding … is NOT wired"*) while the Operator Console shipped a
    button that did it anyway, under a success panel promising the owner could
    sign in immediately.

    This read is what lets the DEPLOYMENT close that gap for itself, and the
    direction is the reason it is a read rather than a call: this service makes
    no outbound request to any box, and ``operator_console/src/lib/console.ts``
    forbids the Operator Console from reaching a tenant deployment. So the box
    asks, and the box provisions — over the arrow that already exists.

    ``owner_email`` is the ``role = 'owner'`` membership, the same predicate
    :func:`org_owned_by_other` keys on, so there is no second owner grammar.
    LEFT JOINed on purpose: an organization created before its membership row
    (provision's own crash-resume shape) is a real state and must be REPORTED
    rather than hidden, because the caller needs to see it to know it is
    incomplete.

    ``ORDER BY o.slug`` so a caller comparing two answers, and a fence asserting
    a list, do not depend on the planner.

    ⚠️ **One row per organization, and the ACTIVE owner wins** (2026-10-15).
    Since the member-remove door hands ownership on (``make_owner``), an org
    can hold two ``role = 'owner'`` rows: the removed founder, who keeps the
    role on the removed row, and the active heir. ``DISTINCT ON (o.slug)``
    keeps one row, and the ``ORDER BY`` puts an active owner first, then the
    earliest join. A plain join would list the org twice.
    """
    return [
        {
            "slug": r[0],
            "display_name": r[1],
            "status": r[2],
            "owner_email": r[3],
            "gstin": r[4],
            "billing_state": r[5],
        }
        for r in conn.execute(
            text(
                """
                SELECT DISTINCT ON (o.slug)
                       o.slug, o.name, o.status, ui.email, o.gstin,
                       o.billing_state
                FROM organization o
                JOIN org_placement p ON p.organization_id = o.id
                LEFT JOIN org_membership m
                       ON m.organization_id = o.id AND m.role = 'owner'
                LEFT JOIN user_identity ui ON ui.id = m.user_identity_id
                WHERE p.deployment_id = :dep
                ORDER BY o.slug, (m.status = 'active') DESC NULLS LAST,
                         m.joined_at NULLS LAST
                """
            ),
            {"dep": deployment_id},
        )
    ]


# ── Apps (CP-APP, migration 038) ────────────────────────────────────────────
#
# An app (Aroh) runs on its own box. `deployment.app` names the app a box
# serves, and `org_app` says that an organization has the app on that box. An
# organization keeps its ONE `org_placement` row on its Metorite box, so the
# app box can never see it through `deployment_visible_orgs`. These reads are
# the app box's own, and only the doors that serve an app call them.


def deployment_app(conn: Connection, *, deployment_id: str) -> str | None:
    """The app this box serves, or ``None`` for a Metorite tenant box."""
    row = conn.execute(
        text("SELECT app FROM deployment WHERE id = :dep"),
        {"dep": deployment_id},
    ).first()
    return row[0] if row else None


def app_deployment(conn: Connection, *, app: str) -> dict[str, Any] | None:
    """The box that serves *app*, or ``None`` when no box is registered for it.

    This is a NAMED designation, never an inference: ``deployment.app`` is set
    by hand when the box is registered, and a unique partial index allows one
    box for each app. No ``count(*) = 1`` guess is made here (D46.6 item 3).
    """
    row = conn.execute(
        text("SELECT id, label, base_url FROM deployment WHERE app = :app"),
        {"app": app},
    ).first()
    if row is None:
        return None
    return {"id": str(row[0]), "label": row[1], "base_url": row[2]}


def deployment_row(conn: Connection, *, deployment_id: str) -> dict[str, Any] | None:
    """One deployment's label, base URL and app, or ``None``."""
    row = conn.execute(
        text("SELECT id, label, base_url, app FROM deployment WHERE id = :dep"),
        {"dep": deployment_id},
    ).first()
    if row is None:
        return None
    return {"id": str(row[0]), "label": row[1], "base_url": row[2], "app": row[3]}


def insert_deployment(conn: Connection, *, label: str, base_url: str) -> str:
    """Register a new box. Raises on a label that exists (``UNIQUE``)."""
    row = conn.execute(
        text(
            "INSERT INTO deployment (label, base_url) VALUES (:label, :url) "
            "RETURNING id"
        ),
        {"label": label, "url": base_url},
    ).first()
    assert row is not None
    return str(row[0])


def set_deployment_app(conn: Connection, *, deployment_id: str, app: str) -> None:
    """Name the app a box serves.

    The caller checks first that the box serves no OTHER app. A second box for
    the same app fails on ``deployment_app_uniq``, which is the refusal.
    """
    conn.execute(
        text("UPDATE deployment SET app = :app WHERE id = :dep"),
        {"app": app, "dep": deployment_id},
    )


def add_deployment_key_capabilities(
    conn: Connection, *, prefix: str, capabilities: list[str]
) -> tuple[list[str], list[str]] | None:
    """Add capabilities to one LIVE deployment key. Returns ``(old, new)``.

    ``None`` when no live key has this prefix. One statement locks the row and
    writes it, so ``old`` is the set that this call replaced. The set only grows here: a
    capability that is there stays, and the order of the stored array is kept,
    with each new one at the end.

    ⚠️ Growing a REAL key's set is OWNER-GATE (``customer_console.md`` §8
    gate 7). No HTTP route calls this. The operator CLI
    (:mod:`customer_console.deployment_keys`) is its one caller.
    """
    row = conn.execute(
        text(
            """
            WITH was AS (
                SELECT id, capabilities FROM deployment_key
                 WHERE prefix = :prefix AND revoked_at IS NULL
                   FOR UPDATE)
            UPDATE deployment_key k
               SET capabilities = was.capabilities || ARRAY(
                       SELECT c FROM unnest(CAST(:caps AS TEXT[])) AS c
                       WHERE NOT (c = ANY (was.capabilities)))
              FROM was
             WHERE k.id = was.id
            RETURNING was.capabilities, k.capabilities
            """
        ),
        {"prefix": prefix, "caps": capabilities},
    ).first()
    return (list(row[0]), list(row[1])) if row else None


def revoke_deployment_key(conn: Connection, *, prefix: str) -> bool:
    """Revoke one live deployment key. False when no live key has the prefix."""
    row = conn.execute(
        text(
            "UPDATE deployment_key SET revoked_at = now() "
            "WHERE prefix = :p AND revoked_at IS NULL RETURNING id"
        ),
        {"p": prefix},
    ).first()
    return row is not None


def deployment_key_capabilities(conn: Connection, *, prefix: str) -> list[str] | None:
    """The capability set of one LIVE deployment key, or ``None``."""
    row = conn.execute(
        text(
            "SELECT capabilities FROM deployment_key "
            "WHERE prefix = :p AND revoked_at IS NULL"
        ),
        {"p": prefix},
    ).first()
    return list(row[0]) if row else None


def app_connection_row(conn: Connection, *, app: str) -> dict[str, Any] | None:
    """How the Console reaches the hub of *app*, or ``None``.

    ⚠️ Carries ``operator_token_enc``, the ENCRYPTED hub token. The caller
    decrypts it only to make the call, and never puts either form on a wire.
    """
    row = conn.execute(
        text(
            """
            SELECT base_url, operator_token_enc, operator_token_last4, key_prefix,
                   connected_at, last_result, updated_by, updated_at
            FROM app_connection WHERE app = :app
            """
        ),
        {"app": app},
    ).first()
    if row is None:
        return None
    return {
        "base_url": row[0],
        "operator_token_enc": row[1],
        "operator_token_last4": row[2],
        "key_prefix": row[3],
        "connected_at": row[4],
        "last_result": row[5],
        "updated_by": row[6],
        "updated_at": row[7],
    }


def save_app_connection_settings(
    conn: Connection,
    *,
    app: str,
    base_url: str,
    operator_token_enc: str | None,
    operator_token_last4: str | None,
    actor: str,
) -> None:
    """Write the hub's base URL and, when given, its ENCRYPTED operator token.

    A ``None`` token keeps the stored one, so the operator can change the URL
    without pasting the token again.
    """
    conn.execute(
        text(
            """
            INSERT INTO app_connection
                (app, base_url, operator_token_enc, operator_token_last4, updated_by)
            VALUES (:app, :url, :enc, :last4, :actor)
            ON CONFLICT (app) DO UPDATE
                SET base_url = EXCLUDED.base_url,
                    operator_token_enc = COALESCE(EXCLUDED.operator_token_enc,
                                                  app_connection.operator_token_enc),
                    operator_token_last4 = COALESCE(EXCLUDED.operator_token_last4,
                                                    app_connection.operator_token_last4),
                    updated_by = EXCLUDED.updated_by,
                    updated_at = now()
            """
        ),
        {
            "app": app,
            "url": base_url,
            "enc": operator_token_enc,
            "last4": operator_token_last4,
            "actor": actor,
        },
    )


def record_app_connection(
    conn: Connection,
    *,
    app: str,
    key_prefix: str | None,
    connected: bool,
    result: dict[str, Any],
    actor: str,
) -> None:
    """Record what the last connect, rotate or disconnect did.

    ``connected`` False clears ``connected_at``. ``result`` holds public
    fields only (``app_hub.public_fields``), never a token or a key.
    """
    conn.execute(
        text(
            """
            UPDATE app_connection
               SET key_prefix = :prefix,
                   connected_at = CASE WHEN :connected THEN now() ELSE NULL END,
                   last_result = CAST(:result AS jsonb),
                   updated_by = :actor,
                   updated_at = now()
             WHERE app = :app
            """
        ),
        {
            "app": app,
            "prefix": key_prefix,
            "connected": connected,
            "result": json.dumps(result, default=str),
            "actor": actor,
        },
    )


def record_app_connection_result(
    conn: Connection, *, app: str, result: dict[str, Any], actor: str
) -> None:
    """Record a FAILED act: the result only. The key the hub holds is unchanged."""
    conn.execute(
        text(
            """
            UPDATE app_connection
               SET last_result = CAST(:result AS jsonb),
                   updated_by = :actor,
                   updated_at = now()
             WHERE app = :app
            """
        ),
        {"app": app, "result": json.dumps(result, default=str), "actor": actor},
    )


def org_app_row(conn: Connection, *, org_id: str, app: str) -> dict[str, Any] | None:
    """This organization's row for *app*, with its box, or ``None``."""
    row = conn.execute(
        text(
            """
            SELECT a.enabled, a.deployment_id, d.label, d.base_url,
                   a.updated_at, a.updated_by
            FROM org_app a
            JOIN deployment d ON d.id = a.deployment_id
            WHERE a.organization_id = :org AND a.app = :app
            """
        ),
        {"org": org_id, "app": app},
    ).first()
    if row is None:
        return None
    return {
        "enabled": bool(row[0]),
        "deployment_id": str(row[1]),
        "deployment_label": row[2],
        "deployment_base_url": row[3],
        "updated_at": row[4],
        "updated_by": row[5],
    }


def upsert_org_app(
    conn: Connection,
    *,
    org_id: str,
    app: str,
    deployment_id: str,
    enabled: bool,
    actor: str,
) -> None:
    """Turn *app* on or off for an organization.

    ⚠️ **The box is written on the FIRST insert only.** A conflict updates
    ``enabled`` and the stamps, never ``deployment_id``: a placement does not
    move as a side effect of a toggle (D46.6 item 4).
    """
    conn.execute(
        text(
            """
            INSERT INTO org_app
                (organization_id, app, deployment_id, enabled, updated_by)
            VALUES (:org, :app, :dep, :enabled, :actor)
            ON CONFLICT (organization_id, app) DO UPDATE
                SET enabled = EXCLUDED.enabled,
                    updated_by = EXCLUDED.updated_by,
                    updated_at = now()
            """
        ),
        {
            "org": org_id,
            "app": app,
            "dep": deployment_id,
            "enabled": enabled,
            "actor": actor,
        },
    )


def app_visible_orgs(
    conn: Connection, *, deployment_id: str, app: str, email: str
) -> list[dict[str, Any]]:
    """Every organization an APP box may see for this email.

    The app twin of :func:`deployment_visible_orgs`. The predicate is: the
    email holds a membership in an organization whose ``org_app`` row for this
    app names this box AND is enabled. The same row shape comes back, so a
    caller reads ``organization_id``, ``slug``, ``status`` and ``identity_id``
    the same way.

    ⚠️ **The membership status IS read here, unlike the Metorite read.** A
    Metorite box has its own gate for a removed member: the tenant plane
    refuses them. The app box has no tenant plane, so the Console is its only
    gate. A ``removed`` or ``suspended`` membership is invisible to the app.
    An unaccepted invitation beside an active membership is invisible too, by
    the rule of both reads (task 7052, :func:`lifecycle.drop_unaccepted`).
    """
    return lifecycle.drop_unaccepted([
        {
            "organization_id": str(r[0]),
            "slug": r[1],
            "status": r[2],
            #: An app box has no tenant database. The key stays on the row so
            #: the answer has the shape of the Metorite one.
            "placement": None,
            "identity_id": str(r[3]),
            "trial_ends_at": r[4],
            "membership_role": r[5],
            "membership_status": r[6],
            "joined_at": r[7],
        }
        for r in conn.execute(
            text(
                """
                SELECT o.id, o.slug, o.status, ui.id, s.trial_ends_at,
                       m.role, m.status, m.joined_at
                FROM user_identity ui
                JOIN org_membership m ON m.user_identity_id = ui.id
                JOIN organization o ON o.id = m.organization_id
                JOIN org_app a ON a.organization_id = o.id
                LEFT JOIN org_subscription s ON s.organization_id = o.id
                WHERE ui.email = :email
                  AND a.deployment_id = :dep
                  AND a.app = :app
                  AND a.enabled
                  AND m.status NOT IN ('removed', 'suspended')
                ORDER BY o.slug
                """
            ),
            {"email": email, "dep": deployment_id, "app": app},
        )
    ])


#: True when the person of the row `u` belongs to a company of the box of `u`.
#:
#: One predicate for the write, the read and the sweep of `unrouted_signin`. It
#: is wider than the two sign-in reads above, on purpose: a removed member and a
#: company with the app off did MATCH a customer, and they are not in this list.
#: It is not "holds a membership": a company on another box, or on none, is the
#: failed sign-in that the operator must see.
#:
#: ⚠️ Each kind of box has its own arm, as the two reads have. An app box never
#: reads `org_placement`, so a placement there does not help the person.
_MATCHED_SIGNIN = """
    EXISTS (
        SELECT 1
          FROM user_identity i
          JOIN org_membership m ON m.user_identity_id = i.id
          JOIN deployment b ON b.id = u.deployment_id
         WHERE i.email = u.email
           AND ((b.app IS NULL AND EXISTS (
                     SELECT 1 FROM org_placement p
                      WHERE p.organization_id = m.organization_id
                        AND p.deployment_id = b.id))
             OR EXISTS (
                     SELECT 1 FROM org_app a
                      WHERE a.organization_id = m.organization_id
                        AND a.deployment_id = b.id AND a.app = b.app)))
"""

#: How long an address of a person who is no customer stays (task 711). It
#: counts from the FIRST try, so a person who tries each day does not stay.
UNROUTED_SIGNIN_DAYS = 14
#: For each box. More is an attack or a fault, and nobody reads them all.
UNROUTED_SIGNIN_MAX_ROWS = 10_000


_OLD_SIGNIN = "unrouted_signin.first_seen_at <= now() - make_interval(days => :days)"


def unrouted_signin_note(conn: Connection, *, deployment_id: str, email: str) -> None:
    """Count one sign-in that found no customer. A matched person writes nothing.

    A row that is too old starts again: the sweep can be an hour behind.

    ⚠️ It waits 200 ms at most for a lock: a person waits for the answer. The
    caller holds a savepoint, so a failure here cannot end the sign-in.
    """
    conn.execute(text("SELECT set_config('lock_timeout', '200ms', true)"))
    conn.execute(
        text(
            f"""
            INSERT INTO unrouted_signin (deployment_id, email)
            SELECT u.deployment_id, u.email
              FROM (SELECT CAST(:dep AS uuid) AS deployment_id,
                           CAST(:email AS citext) AS email) u
             WHERE NOT {_MATCHED_SIGNIN}
            ON CONFLICT (deployment_id, email) DO UPDATE
               SET last_seen_at = now(),
                   attempts = CASE WHEN {_OLD_SIGNIN} THEN 1
                                   ELSE unrouted_signin.attempts + 1 END,
                   first_seen_at = CASE WHEN {_OLD_SIGNIN} THEN now()
                                        ELSE unrouted_signin.first_seen_at END
            """
        ),
        {"dep": deployment_id, "email": email, "days": UNROUTED_SIGNIN_DAYS},
    )


def unrouted_signin_list(conn: Connection, *, limit: int) -> list[dict[str, Any]]:
    """The sign-ins that found no customer, newest first."""
    return [
        dict(r)
        for r in conn.execute(
            text(
                f"""
                SELECT CAST(u.email AS text) AS email, d.label AS box,
                       u.first_seen_at, u.last_seen_at, u.attempts
                  FROM unrouted_signin u
                  JOIN deployment d ON d.id = u.deployment_id
                 WHERE u.first_seen_at > now() - make_interval(days => :days)
                   AND NOT {_MATCHED_SIGNIN}
                 ORDER BY u.last_seen_at DESC, u.email
                 LIMIT :limit
                """
            ),
            {"days": UNROUTED_SIGNIN_DAYS, "limit": limit},
        ).mappings()
    ]


def unrouted_signin_sweep(conn: Connection, *, max_rows: int = UNROUTED_SIGNIN_MAX_ROWS) -> int:
    """Delete the old rows, the matched rows and the rows above the cap.

    The cap is for each box, so the noise of one box deletes no row of another.
    """
    result = conn.execute(
        text(
            f"""
            DELETE FROM unrouted_signin u
             WHERE u.first_seen_at <= now() - make_interval(days => :days)
                OR {_MATCHED_SIGNIN}
                OR (u.deployment_id, u.email) IN (
                    SELECT deployment_id, email
                      FROM (SELECT deployment_id, email, row_number() OVER (
                                       PARTITION BY deployment_id
                                       ORDER BY last_seen_at DESC, email) AS place
                              FROM unrouted_signin) ranked
                     WHERE place > :max)
            """
        ),
        {"days": UNROUTED_SIGNIN_DAYS, "max": max_rows},
    )
    return int(result.rowcount or 0)


def app_seat_holders(conn: Connection, *, org_id: str, app: str) -> list[dict[str, Any]]:
    """Who holds a LIVE seat of *app* in this organization, oldest first."""
    return [
        {
            "email": r[0],
            "display_name": r[1],
            "assigned_at": r[2],
            "membership_status": r[3],
        }
        for r in conn.execute(
            text(
                """
                SELECT ui.email, ui.display_name, sa.assigned_at, m.status
                FROM seat_assignment sa
                JOIN user_identity ui ON ui.id = sa.user_identity_id
                LEFT JOIN org_membership m
                       ON m.organization_id = sa.organization_id
                      AND m.user_identity_id = sa.user_identity_id
                WHERE sa.organization_id = :org AND sa.plan_slug = :app
                  AND sa.released_at IS NULL
                ORDER BY sa.assigned_at, ui.email
                """
            ),
            {"org": org_id, "app": app},
        )
    ]


def app_usage(
    conn: Connection,
    *,
    org_id: str,
    app: str,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    """What one organization spent through *app*, in total and per member.

    **Operator only: it holds OUR cost.** A call belongs to the app when
    ``usage_event.agent`` is the app's name. The app box sends
    ``X-CC-Agent: aroh``, and the Router fills it in when the box leaves it
    out (:func:`customer_console.apps.app_attribution`).

    A refusal is not a call (migration 020), the rule every spend read keeps.
    Members are grouped by the CITEXT column, as :func:`usage_by_member` does,
    and cut at :data:`SPEND_PAGE_SIZE`. The totals come from their own query,
    so a cut list never makes a wrong total.
    """
    params: dict[str, Any] = {
        "org": org_id,
        "app": app,
        "days": days,
        "start": start,
        "end": end,
        "unattributed": UNATTRIBUTED_ACTIVITY,
        "lim": SPEND_PAGE_SIZE,
    }
    window = """
        organization_id = :org
        AND agent = :app
        AND created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
        AND created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
        AND refusal_reason IS NULL
    """
    total = conn.execute(
        text(
            f"""
            SELECT COUNT(*), COALESCE(SUM(billed_credits), 0),
                   COALESCE(SUM(provider_cost_usd), 0)
            FROM usage_event WHERE {window}
            """  # `window` is a literal above, never input
        ),
        params,
    ).one()
    members = conn.execute(
        text(
            f"""
            SELECT COALESCE(MIN(user_email::text), :unattributed) AS member,
                   COUNT(*)                                       AS calls,
                   COALESCE(SUM(billed_credits), 0)               AS credits,
                   COALESCE(SUM(provider_cost_usd), 0)            AS cost
            FROM usage_event WHERE {window}
            GROUP BY user_email
            ORDER BY credits DESC, calls DESC, member ASC
            LIMIT :lim
            """  # `window` is a literal above, never input
        ),
        params,
    )
    return {
        "calls": int(total[0]),
        "credits": Decimal(total[1]),
        "cost_usd": Decimal(total[2]),
        "members": [
            {
                "member": r.member,
                "calls": int(r.calls),
                "credits": Decimal(r.credits),
                "cost_usd": Decimal(r.cost),
            }
            for r in members
        ],
    }


def return_as_plain_member(
    conn: Connection, *, org_id: str, identity_id: str
) -> str | None:
    """Give a ``removed`` membership the role ``member`` before it is invited again.

    Task 7134. A removed person comes back as a plain member, as after a new
    invitation. Returns the role that this call replaced. Returns None when it
    wrote nothing: the switch is off, the row is not ``removed``, or the role is
    ``member`` already. Call it before :func:`add_invited_member`, in the same
    transaction. An operator can make the person an owner again
    (``POST /registry/members/make-owner``).
    """
    if not return_as_member():
        return None
    who = {"org": org_id, "i": identity_id}
    # The lock names no status. It waits for an open write of the same row, and
    # then it reads the status that the invitation will find.
    row = conn.execute(
        text(
            "SELECT status, role FROM org_membership "
            "WHERE organization_id = :org AND user_identity_id = :i FOR UPDATE"
        ),
        who,
    ).first()
    if row is None or row[0] != "removed" or row[1] == "member":
        return None
    conn.execute(
        text(
            "UPDATE org_membership SET role = 'member' "
            "WHERE organization_id = :org AND user_identity_id = :i"
        ),
        who,
    )
    return str(row[1])


def add_invited_member(
    conn: Connection,
    *,
    org_id: str,
    identity_id: str,
    seat_tier: str | None = None,
    reinstate: bool = True,
) -> tuple[bool, str]:
    """Create an ``invited`` membership, or put a ``removed`` one back to ``invited``.

    CP-2f / D50.2 — the ONLY member-add writer besides ``provision``'s founder
    INSERT, and the reason an invited colleague can be seen by ``GET /me/members``
    and given a seat before they have ever signed in.

    Returns ``(created, status_now)``.

    **Create, or reinstate a ``removed`` row — the tenant plane's rule.** The
    conflict arm rewrites exactly ONE status: ``removed`` goes back to
    ``invited``. An ``active`` member is never demoted, a ``suspended`` one is
    never un-suspended, and an ``invited`` one stays as it is. The arm names the
    status it rewrites in its own ``WHERE`` and never negates, the
    ``_PROVISION_MEMBER_SQL`` idiom (``gateway/routes/admin/_common.py``).

    ⚠️ **Why a removed row is reinstated (review round 1, P1-a, 2026-10-15).**
    This door was create-only until then. But the tenant upsert already moves
    ``removed`` to ``invited`` on a re-invite. So after a remove and a
    re-invite, the tenant plane said ``invited`` and the registry said
    ``removed`` for good. The person signed in, the resolve wrote no seat for a
    ``removed`` membership, and they worked with no seat and no bill. Repeated,
    that is a seat-cap bypass. Now the re-invited row is ``invited``, the first
    sign-in activates it through :func:`activate_invited_member`, and the seat
    is allocated as for anybody else. The row keeps its ``role`` here. The door
    calls :func:`return_as_plain_member` first (task 7134).

    The caller is told which happened (``created``) and what the row says now
    (``status_now``), so a re-invite is legible rather than a silent 200. A
    reinstatement answers ``(False, 'invited')``.

    **``role`` is not a parameter and never will be one.** It takes the column
    default ``member`` (``001_customer_console.sql:121-124``). ``org_membership.
    role`` is registry/billing vocabulary (D12); the tenant's permission
    vocabulary is ``org_role``, and mapping one onto the other here would mint the
    second grant vocabulary root ``CLAUDE.md`` §5 forbids by name — as well as
    letting a customer admin create registry admins through an invite.

    **``seat_tier``** (PLN-2) is the tier that the first sign-in takes, once. None
    means that nobody named one. A reinstatement writes it again, so an old
    invite to a higher tier never comes back. No HTTP door sends it yet: PLN-4
    adds that field, with a gate on who may name a paid seat.

    **``reinstate``** (SGN-4b) is False for a join by domain. The conflict arm
    then rewrites nothing at all, so a ``removed`` person stays ``removed``. An
    admin who invites a person decides to take that person back. Nobody decides
    that in a join.

    ⚠️ **This writes no seat.** A membership row is not a seat: the seat burn
    stays at first resolve (D19.3 / D32.5, ``main._allocate_member_seat``).
    """
    row = conn.execute(
        text(
            """
            INSERT INTO org_membership
                (organization_id, user_identity_id, status, seat_tier)
            VALUES (:org, :i, 'invited', :tier)
            ON CONFLICT (organization_id, user_identity_id) DO UPDATE
                SET status = 'invited', seat_tier = EXCLUDED.seat_tier
                WHERE org_membership.status = 'removed'
                  AND CAST(:reinstate AS boolean)
            RETURNING status, (xmax = 0) AS inserted
            """
        ),
        {"org": org_id, "i": identity_id, "tier": seat_tier, "reinstate": reinstate},
    ).first()
    if row is not None:
        # `xmax = 0` is true for a row this statement INSERTED and false for
        # one its conflict arm UPDATED, which is the reinstatement.
        return bool(row[1]), str(row[0])

    # The conflict path that rewrote nothing (`active`, `suspended` or
    # `invited`, and `removed` when `reinstate` is False). Re-read rather than
    # assume: what the row says now is exactly the thing the caller could not
    # know, and inventing 'invited' here would report a demotion that did not
    # happen.
    existing = conn.execute(
        text(
            "SELECT status FROM org_membership "
            "WHERE organization_id = :org AND user_identity_id = :i"
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one()
    return False, str(existing)


def activate_invited_member(conn: Connection, *, org_id: str, identity_id: str) -> bool:
    """Promote an ``invited`` membership to ``active``. Returns whether it moved.

    D50.3 — *"first sign-in auto-activates an invited member"*, driven from the
    DEPLOYMENT arm of ``POST /registry/resolve``, and from the APP arm
    (``_resolve_for_app``) only when ``CUSTOMER_CONSOLE_APP_RESOLVE_ACTIVATES_INVITED``
    is on (Aroh, task 6395). Nothing else calls it.

    ⚠️ **The guard is the ``AND status = 'invited'`` in this statement's own
    ``WHERE``**, not an ``if`` beside the call. That is deliberate and it is the
    whole safety argument: the natural implementation (*"anything that is not
    active → activate"*) silently un-suspends people, which
    ``colleague_onboarding.md`` §6 predicted in as many words before this existed.
    Written as a predicate on the UPDATE, ``suspended``, ``removed`` and already-
    ``active`` rows are untouched by construction, and a later edit that widens it
    has to widen the SQL — which is where the fence is looking.

    ``joined_at`` is stamped ``COALESCE(joined_at, now())``, the same rule the
    tenant plane's activation uses, so a returning member keeps their first join
    date.
    """
    row = conn.execute(
        text(
            """
            UPDATE org_membership
               SET status = 'active',
                   joined_at = COALESCE(joined_at, now())
             WHERE organization_id = :org
               AND user_identity_id = :i
               AND status = 'invited'
            RETURNING user_identity_id
            """
        ),
        {"org": org_id, "i": identity_id},
    ).first()
    return row is not None


def membership_status(conn: Connection, *, org_id: str, identity_id: str) -> str | None:
    """The ``org_membership.status`` of one person in one organization, or None.

    None means that the organization holds no membership row for this identity.
    It does not mean a status. The caller decides what each value permits.
    """
    row = conn.execute(
        text(
            "SELECT status FROM org_membership "
            "WHERE organization_id = :org AND user_identity_id = :i"
        ),
        {"org": org_id, "i": identity_id},
    ).first()
    return None if row is None else str(row[0])


def _untagged_sql(address: str) -> str:
    """SQL for *address* in lower case and without its plus tag.

    An address that starts with ``+`` has nothing before the tag. It stays
    whole, or it would match every other address of that kind.
    """
    return (
        f"CASE WHEN {address} LIKE '+%' THEN lower({address}) "
        f"ELSE regexp_replace(lower({address}), '[+][^@]*@', '@') END"
    )


#: The operands are the two literals here, never request input.
_BARRED_BY_BASE_ADDRESS_SQL = f"""
    SELECT m.status
      FROM org_membership m
      JOIN user_identity ui ON ui.id = m.user_identity_id
     WHERE m.organization_id = :org
       AND m.status IN ('removed', 'suspended')
       AND {_untagged_sql("CAST(ui.email AS text)")}
         = {_untagged_sql("CAST(:email AS text)")}
     ORDER BY m.status
     LIMIT 1
"""


def barred_status_by_base_address(conn: Connection, *, org_id: str, email: str) -> str | None:
    """``removed`` or ``suspended`` when this org took out the same mailbox (SGN-4b).

    ``ada+1@x`` and ``ada@x`` are one mailbox, so a plus tag must not get round
    a removal. After a purge the tenant plane holds no row, and this registry is
    the only record. The primary key of ``org_membership`` starts with the org,
    so the read stays inside the rows of one org.
    """
    row = conn.execute(
        text(_BARRED_BY_BASE_ADDRESS_SQL), {"org": org_id, "email": email}
    ).first()
    return None if row is None else str(row[0])


def identity_id_for_email(conn: Connection, *, email: str) -> str | None:
    """The global identity for this address, or None. It never mints one.

    The read half of :func:`ensure_identity`. A door that must not create a
    person calls this one. ``user_identity.email`` is CITEXT (001:110), so the
    match ignores case without a ``lower()``.
    """
    row = conn.execute(
        text("SELECT id FROM user_identity WHERE email = :email"),
        {"email": email},
    ).first()
    return None if row is None else str(row[0])


def remove_member(
    conn: Connection, *, org_id: str, identity_id: str
) -> tuple[str, list[str]]:
    """Set one membership to ``removed`` and release every live seat it holds.

    Returns ``(previous_status, released_plans)``. ``released_plans`` lists
    the plan slugs, sorted, whose seat this call released. The caller must
    first make sure that the membership exists.

    Both writes run on the caller's connection, so they share one transaction.
    A removed member who still holds a seat would keep the seat counted
    against the cap. A released seat with a member still ``active`` would let
    the next sign-in burn a new one. So the two writes go together, or neither
    goes.

    The seat UPDATE sets ``released_at`` and deletes nothing, as
    :func:`release_seat` does. Who held which seat, and when, is the audit
    trail behind an invoice. It releases the seats of EVERY plan, the Core seat
    included, because a removed person holds no seat of any kind.

    ``FOR UPDATE`` on the membership read serialises two removals of one
    person, so ``previous_status`` is the status that this call replaced.
    """
    previous = conn.execute(
        text(
            """
            SELECT status FROM org_membership
             WHERE organization_id = :org AND user_identity_id = :i
             FOR UPDATE
            """
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one()
    conn.execute(
        text(
            """
            UPDATE org_membership SET status = 'removed'
             WHERE organization_id = :org AND user_identity_id = :i
            """
        ),
        {"org": org_id, "i": identity_id},
    )
    cancel_tier_change(conn, org_id=org_id, identity_id=identity_id)
    released = conn.execute(
        text(
            """
            UPDATE seat_assignment SET released_at = now()
             WHERE organization_id = :org AND user_identity_id = :i
               AND released_at IS NULL
            RETURNING plan_slug
            """
        ),
        {"org": org_id, "i": identity_id},
    ).scalars().all()
    return str(previous), sorted(str(p) for p in released)


def lock_org_owners(conn: Connection, *, org_id: str) -> None:
    """Serialise the member-remove door for one organization (review P2).

    The door reads two owner counts, then may promote an heir and remove the
    target. At READ COMMITTED two removals at once both read the counts
    before either writes. A removes the founder while B removes A, or two
    co-owners are removed together. Both pass, and the org ends with no
    active registry owner.

    The :func:`lock_org_activation` idiom, one door along. It is an ADVISORY
    lock and not ``FOR UPDATE`` on the owner rows, for two reasons. A
    ``FOR UPDATE`` locks only the rows that are ``owner`` when it reads, and
    the hand-on promotes a row that is not one yet. And an org with no owner
    row locks nothing at all. One per-org key covers every case.

    The caller takes it as the first statement after the org is known, BEFORE
    the counts. Transaction-scoped, so COMMIT or ROLLBACK releases it. The key
    ``owners:<org_id>`` is namespaced away from the seat, discount and
    activation keys in ``hashtext``'s one keyspace.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"owners:{org_id}"},
    )


def make_owner(conn: Connection, *, org_id: str, identity_id: str) -> str | None:
    """Set one membership's registry ``role`` to ``owner``.

    The only writer of ``owner`` besides ``provision``'s founder INSERT. It has two
    callers. The member-remove door hands ownership on when it removes the
    last active owner (P1-b, the owner's decision of 2026-10-15). The operator
    door ``POST /registry/members/make-owner`` (task 6438) adds an owner and
    demotes nobody. Each caller decides who becomes owner, checks the
    membership status and takes :func:`lock_org_owners` first. This function
    only writes.

    It returns the role that this call replaced, and None when the row was
    already ``owner`` or does not exist. The ``role <> 'owner'`` guard is in
    the WHERE, so a repeat writes nothing and the caller can skip its audit
    row. It touches one row and never another owner.
    """
    return conn.execute(
        text(
            """
            WITH was AS (
                SELECT organization_id, user_identity_id, role FROM org_membership
                 WHERE organization_id = :org AND user_identity_id = :i
                   AND role <> 'owner'
                   FOR UPDATE)
            UPDATE org_membership m SET role = 'owner'
              FROM was
             WHERE m.organization_id = was.organization_id
               AND m.user_identity_id = was.user_identity_id
            RETURNING was.role
            """
        ),
        {"org": org_id, "i": identity_id},
    ).scalar_one_or_none()


def active_owner_count(
    conn: Connection, *, org_id: str, excluding_identity_id: str | None = None
) -> int:
    """How many ACTIVE registry owners the organization holds.

    The registry names an owner by ``org_membership.role = 'owner'``, the same
    predicate :func:`deployment_placed_orgs` and :func:`org_owned_by_other`
    use. ``excluding_identity_id`` leaves one person out, so the caller can ask
    whether an owner would remain after that person goes.
    """
    sql = (
        "SELECT count(*) FROM org_membership "
        "WHERE organization_id = :org AND role = 'owner' AND status = 'active'"
    )
    params: dict[str, Any] = {"org": org_id}
    if excluding_identity_id is not None:
        sql += " AND user_identity_id <> :i"
        params["i"] = excluding_identity_id
    return int(conn.execute(text(sql), params).scalar_one())


def org_members(conn: Connection, *, org_id: str) -> list[dict[str, Any]]:
    """Every membership row in one organization: ``email · role · status``.

    The ONE per-org roster read (§6 item (i), done-when 20). It composes the
    established ``org_membership ⋈ user_identity`` join idiom — the SAME join
    :func:`org_owned_by_other` (654-660) and :func:`deployment_visible_orgs`
    (743-749) already use, ``ON ui.id = m.user_identity_id`` — into one helper,
    rather than a second membership-query pattern. It exists as a new helper
    because none of the existing membership reads returns a per-org roster: they
    are single-member-by-identity, by-email-across-orgs, or an owner ``EXISTS``.

    ``email`` is ``CITEXT`` (``001_customer_console.sql:110``); ``role`` and
    ``status`` are the CHECK-constrained membership vocabularies (001:121-131).
    **This module decides nothing** (§1): every membership row is returned with
    its ``status`` on the wire — no ``status`` filter, no per-member policy — so
    the surface, not the read, chooses which statuses to render, exactly as
    :func:`deployment_visible_orgs` records for *not* consulting ``status``.

    ``ORDER BY ui.email`` so the answer is stable — a caller comparing two
    responses, and a fence asserting a list, must not depend on the planner,
    exactly as :func:`deployment_visible_orgs` orders by ``o.slug``.
    """
    return [
        {"email": r[0], "role": r[1], "status": r[2]}
        for r in conn.execute(
            text(
                """
                SELECT ui.email, m.role, m.status
                FROM org_membership m
                JOIN user_identity ui ON ui.id = m.user_identity_id
                WHERE m.organization_id = :org
                ORDER BY ui.email
                """
            ),
            {"org": org_id},
        )
    ]


def live_seats_by_email(conn: Connection, *, org_id: str) -> dict[str, list[str]]:
    """Every LIVE seat in one organization, keyed by the holder's email.

    The read `org_members`'s docstring records as DEFERRED (§6 item (i)),
    undeferred by **D49** — `launch_surface.md` LS-7 needs *Unassigned* to be a
    first-class state on the seat surface, and a member with no row in
    `seat_assignment` is exactly what that means. Without this, "who has no
    seat" is unanswerable from the customer's own credential.

    **One query for the whole org, folded in memory — never one per member.**
    A roster of forty members would otherwise be forty round trips behind one
    HTTP read, and the N+1 would arrive as a slow page long after the change
    that caused it.

    `released_at IS NULL` is the live predicate the whole seat vocabulary uses
    (`has_live_seat`, `seat_rows`, `try_assign_seat`'s partial unique index).
    Stated once here rather than left to the caller for the reason
    :func:`active_plans` gives about `active`: a filter a caller may forget is a
    filter that eventually reports released seats as held.

    The key is the **email**, not the identity id: the caller is the customer's
    own surface, an internal `user_identity` id is not theirs to hold
    (`MemberView`'s stated absences), and email is what the roster is already
    keyed by. `CITEXT` makes the join case-insensitive on the database side;
    the returned key is whatever case the identity row stores, which is the same
    string :func:`org_members` returns — so the two reads zip without
    normalization.

    Plans are ordered so the answer is stable for a caller comparing two
    responses, the reason :func:`deployment_visible_orgs` orders by slug.
    """
    out: dict[str, list[str]] = {}
    for email, plan_slug in conn.execute(
        text(
            """
            SELECT ui.email, sa.plan_slug
            FROM seat_assignment sa
            JOIN user_identity ui ON ui.id = sa.user_identity_id
            WHERE sa.organization_id = :org AND sa.released_at IS NULL
            ORDER BY ui.email, sa.plan_slug
            """
        ),
        {"org": org_id},
    ):
        out.setdefault(email, []).append(plan_slug)
    return out


# ── Operator Console: the cross-org read (§4.1a / CP-8) ─────────────────────


def cross_org_summary(conn: Connection, *, held_by: str | None = None) -> list[dict[str, Any]]:
    """Every organization with the numbers the Operator Console renders (§4.1a).

    The ONE cross-org read behind CP-8's customer list: per company, its
    lifecycle and subscription status, trial expiry, credit balance, and the raw
    seat rows the surface folds through the ONE seat vocabulary. It is the
    cross-org twin of :func:`billing_summary`'s per-org read — the Operator
    door's *list* where ``billing_summary`` is its *detail* — and it decides
    nothing: it returns rows for the caller (``main._org_list``) to fold through
    :func:`customer_console.seats.seat_counts` and :func:`payments.paise`, so the
    list's per-plan counts and money cannot drift from every other surface's.

    ⚠️ **Cross-tenant BY DESIGN, and reachable only under the Operator scheme.**
    This is the one read that spans organizations (``saas_multitenancy.md``
    §0.9.2); it carries no ``organization_id`` filter because its whole job is to
    answer "which customers exist and how are they doing" — the question no
    single tenant deployment can answer and no customer credential may ask.
    ``held_by`` narrows each statement to the customers of one staff person.

    **Bounded queries, never N+1.** Four statements regardless of how many
    organizations exist: the org/subscription/balance join, the effective seat
    grants, the live assignment counts, and the plans of a seat grid. A per-org loop
    that called :func:`billing_summary`'s helpers would issue O(orgs * plans)
    round trips on a staff surface that lists every customer.

    * ``credit_balance`` is ``SUM(delta)`` grouped by org — the SAME sum
      :func:`credit_deltas` + :func:`customer_console.credits.balance_of`
      compute one org at a time, never a cached balance column (which destroys
      the audit trail §3.3 keeps). Orgs with no ledger row read ``0``.
    * ``grants`` is the list of signed ``quantity_purchased`` whose
      ``effective_from`` has passed — exactly :func:`seat_rows`' list, so a
      future-dated grant is not counted and a reduction stays a negative row;
      ``assigned`` is the live-assignment count. Both are handed to
      :func:`seat_counts` by the caller, unfolded here, so ``available``'s
      zero-clamp and ``oversubscribed`` remain that module's alone.
    * a plan the org holds neither a grant nor a live assignment on is
      **skipped**, not emitted as a zero row — the same rule :func:`_seat_grid`
      makes, so "never bought" and "bought zero" are not made to look alike.

    Two statuses ride together because they legitimately diverge:
    ``status`` is ``organization.status`` (the §4.1d lifecycle the suspend/resume
    act moves) and ``subscription_status`` is ``org_subscription.status`` (the
    billing truth a manual activation sets without touching the lifecycle). MRR
    is the caller's, computed from the seat rows against the active subscription.

    ``ORDER BY o.created_at, o.slug`` so two reads of an unchanged database agree
    and a fence can assert a list — ``created_at`` carries no UNIQUE constraint,
    so the ``slug`` tie-break is not decoration (``active_plans`` makes the same
    argument for its own ordering).
    """
    orgs = (
        conn.execute(
            text(
                f"""
            SELECT o.id, o.slug, o.name, o.status, o.export_until,
                   o.created_at, o.counts_from,
                   s.status AS sub_status, s.trial_ends_at, s.provider,
                   s.current_period_end,
                   COALESCE(c.balance, 0) AS credit_balance
            FROM organization o
            LEFT JOIN org_subscription s ON s.organization_id = o.id
            LEFT JOIN (
                SELECT organization_id, SUM(delta) AS balance
                FROM credit_ledger
                GROUP BY organization_id
            ) c ON c.organization_id = o.id
            WHERE {customers_held_sql('o.id', held_by)}
            ORDER BY o.created_at, o.slug
            """
            ),
            {"held_by": held_by},
        )
        .mappings()
        .all()
    )

    grants: dict[tuple[str, str], list[int]] = {}
    for r in conn.execute(
        text(
            f"""
            SELECT organization_id, plan_slug, quantity_purchased
            FROM seat_grant g
            WHERE effective_from <= now()
              AND {customers_held_sql('g.organization_id', held_by)}
            """
        ),
        {"held_by": held_by},
    ):
        grants.setdefault((str(r[0]), r[1]), []).append(int(r[2]))

    assigned: dict[tuple[str, str], int] = {}
    for r in conn.execute(
        text(
            f"""
            SELECT organization_id, plan_slug, count(*)
            FROM seat_assignment a
            WHERE released_at IS NULL
              AND {customers_held_sql('a.organization_id', held_by)}
            GROUP BY organization_id, plan_slug
            """
        ),
        {"held_by": held_by},
    ):
        assigned[(str(r[0]), r[1])] = int(r[2])

    plans = seat_grid_plans(conn)  # the same plans as the grid of one org

    summary: list[dict[str, Any]] = []
    for o in orgs:
        org_id = str(o["id"])
        seats = []
        for plan in plans:
            slug = plan["slug"]
            g = grants.get((org_id, slug), [])
            a = assigned.get((org_id, slug), 0)
            if not g and not a:
                continue  # never bought, never assigned — not worth a row
            seats.append(
                {
                    "plan_slug": slug,
                    "grants": g,
                    "assigned": a,
                    "price_inr": plan["price_inr"],
                }
            )
        summary.append(
            {
                "id": org_id,
                "slug": o["slug"],
                "name": o["name"],
                "status": o["status"],
                "export_until": o["export_until"],
                "subscription_status": o["sub_status"],
                "provider": o["provider"],
                "trial_ends_at": o["trial_ends_at"],
                "current_period_end": o["current_period_end"],
                "credit_balance": o["credit_balance"],
                "counts_from": o["counts_from"],
                "seats": seats,
            }
        )
    return summary


# ── Orders, events and discounts (CP-9 · SC-4g) ─────────────────────────────
#
# ⚠️ Every money value crossing this boundary is an INT of PAISE. Nothing here
# multiplies, discounts or taxes — that is `payments.py`'s job, in pure
# functions a test can run without a database. This module puts the integers in
# and takes them out.


def priced_plan(conn: Connection, *, plan_slug: str) -> dict[str, Any] | None:
    """A catalog row a checkout may sell, or ``None``.

    ``active`` is in the WHERE clause, not left to the caller: 9.1's rule is
    that the checkout cannot sell a thing the catalog does not price, and
    `rnd`/`support` are seeded INACTIVE precisely because their Centers do not
    exist yet. A caller that had to remember the filter is a caller that
    eventually sells R&D Center.
    """
    row = conn.execute(
        text("SELECT slug, kind, price_inr FROM plan_catalog WHERE slug = :slug AND active"),
        {"slug": plan_slug},
    ).first()
    return {"slug": row[0], "kind": row[1], "price_inr": row[2]} if row else None


def create_order(
    conn: Connection,
    *,
    org_id: str,
    provider: str,
    gross_paise: int,
    discount_paise: int,
    taxable_paise: int,
    gst_paise: int,
    total_paise: int,
    gst_split: str,
    customer_gstin: str | None,
    place_of_supply: str | None,
    expires_in_minutes: int,
    lines: list[dict[str, Any]],
) -> str:
    """Write the order and its lines. **Writes nothing else, by design.**

    No entitlement, no seat, no ledger row, no subscription change — which is
    exactly what makes this reachable with the customer's own read-mostly
    organization key (CP-9 §9.3(2)). If this function ever grows a second
    table, the transitive fence
    ``test_no_org_key_route_writes_an_entitlement_or_ledger_row`` goes red, and
    that is the intended outcome rather than an obstacle.

    ``expires_at`` is computed by the DATABASE (``make_interval``), not by the
    app process: the two clocks differ by a measured fraction of a second, and
    an expiry the app believes in but the database does not is a bug that only
    appears near the boundary.
    """
    order_id = str(
        conn.execute(
            text(
                """
            INSERT INTO payment_order
                (organization_id, provider, gross_paise, discount_paise,
                 taxable_paise, gst_paise, total_paise, gst_split,
                 customer_gstin, place_of_supply, expires_at)
            VALUES
                (:org, :provider, :gross, :discount, :taxable, :gst, :total,
                 :split, :gstin, :pos,
                 now() + make_interval(mins => :ttl))
            RETURNING id
            """
            ),
            {
                "org": org_id,
                "provider": provider,
                "gross": gross_paise,
                "discount": discount_paise,
                "taxable": taxable_paise,
                "gst": gst_paise,
                "total": total_paise,
                "split": gst_split,
                "gstin": customer_gstin,
                "pos": place_of_supply,
                "ttl": expires_in_minutes,
            },
        ).scalar_one()
    )

    for line in lines:
        conn.execute(
            text(
                """
                INSERT INTO payment_order_line
                    (order_id, plan_slug, quantity, unit_price_paise)
                VALUES (:order, :plan, :qty, :unit)
                """
            ),
            {
                "order": order_id,
                "plan": line["plan_slug"],
                "qty": line["quantity"],
                "unit": line["unit_price_paise"],
            },
        )
    return order_id


def set_provider_order_id(conn: Connection, *, order_id: str, provider_order_id: str) -> None:
    """Record the provider's id for an order we just created there."""
    conn.execute(
        text("UPDATE payment_order SET provider_order_id = :p WHERE id = :i"),
        {"p": provider_order_id, "i": order_id},
    )


def detach_provider(conn: Connection, *, order_id: str) -> None:
    """Make an order the Rs 0 path's own: ``provider='none'``, no provider id.

    SC-4g (iv)'s recorded shape for a 100 percent redemption. The provider
    order created when the intent was still priced is left to expire at the
    provider — the harmless orphan — and this row stops pointing at it, so
    nothing later mistakes an unpaid provider order for the reference of a
    completed purchase.
    """
    conn.execute(
        text(
            "UPDATE payment_order SET provider = 'none', "
            "       provider_order_id = NULL WHERE id = :i"
        ),
        {"i": order_id},
    )


#: Columns every order read returns. Named once so the two reads
#: (`order_row`/`order_for_update` and `orders_page`) cannot drift into
#: answering different questions — and so `provider_order_id` is absent from
#: the *wire* by being absent from the view model, not by being filtered later.
_ORDER_COLUMNS = """
    id, organization_id, status, provider, provider_order_id,
    gross_paise, discount_paise, taxable_paise, gst_paise, total_paise,
    gst_split, customer_gstin, place_of_supply,
    expires_at, created_at, terminal_at,
    (expires_at <= now()) AS expired
"""


def _order_dict(row: Any) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "organization_id": str(row.organization_id),
        "status": row.status,
        "provider": row.provider,
        "provider_order_id": row.provider_order_id,
        "gross_paise": int(row.gross_paise),
        "discount_paise": int(row.discount_paise),
        "taxable_paise": int(row.taxable_paise),
        "gst_paise": int(row.gst_paise),
        "total_paise": int(row.total_paise),
        "gst_split": row.gst_split,
        "customer_gstin": row.customer_gstin,
        "place_of_supply": row.place_of_supply,
        "expires_at": row.expires_at,
        "created_at": row.created_at,
        "terminal_at": row.terminal_at,
        # Evaluated by the DATABASE's clock, never by the app's. The two differ
        # by a measured fraction of a second on our own containers, and an
        # expiry decided on the wrong clock is a decision nobody can reproduce.
        "expired": bool(row.expired),
    }


def order_row(conn: Connection, *, order_id: str, org_id: str) -> dict[str, Any] | None:
    """One order, **scoped to the owning organization** (CP-9 §9.3(7)).

    ``organization_id`` is part of the predicate rather than something the
    caller checks afterwards. A foreign order and a missing one therefore
    return the same ``None`` here, which is what lets the route answer one
    byte-identical 404 for both — a 403-for-foreign / 404-for-unknown split is
    a membership oracle over other tenants' order ids.
    """
    row = conn.execute(
        text(
            f"SELECT {_ORDER_COLUMNS} FROM payment_order WHERE id = :id AND organization_id = :org"
        ),
        {"id": order_id, "org": org_id},
    ).first()
    return _order_dict(row) if row else None


def order_for_update(
    conn: Connection, *, order_id: str, org_id: str | None = None
) -> dict[str, Any] | None:
    """One order, **row-locked** for the duration of the transaction.

    ``FOR UPDATE`` is the concurrency half of the money guard: two capture
    events for one order arriving at once are serialised here, so the second
    reads the state the first COMMITTED (``captured``) rather than the state it
    started from. Without it both transactions would see `created`, both would
    pass the terminal check, and both would grant.

    ``org_id`` is optional because the webhook has no organization to scope to
    — it resolves an order from a provider identifier, and the authority it
    carries is a verified signature rather than a key.
    """
    scope = " AND organization_id = :org" if org_id is not None else ""
    row = conn.execute(
        text(f"SELECT {_ORDER_COLUMNS} FROM payment_order WHERE id = :id{scope} FOR UPDATE"),
        {"id": order_id, "org": org_id} if org_id is not None else {"id": order_id},
    ).first()
    return _order_dict(row) if row else None


def order_by_provider_id(conn: Connection, *, provider_order_id: str) -> dict[str, Any] | None:
    """The order a webhook is about, row-locked. ``None`` when we do not know it."""
    row = conn.execute(
        text(f"SELECT {_ORDER_COLUMNS} FROM payment_order WHERE provider_order_id = :p FOR UPDATE"),
        {"p": provider_order_id},
    ).first()
    return _order_dict(row) if row else None


def orders_page(
    conn: Connection,
    *,
    org_id: str,
    limit: int,
    status: str | None = None,
    cursor: str | None = None,
) -> list[dict[str, Any]]:
    """One page of an organization's orders, newest first.

    Keyset pagination on ``(created_at, id)`` rather than OFFSET: a customer
    can grow this table without limit (9.3(6)'s named residual), and OFFSET on
    a growing table both slows down and skips rows when a new one lands
    mid-scan. The cursor is itself org-scoped in the sub-select, so a cursor
    from another tenant's order selects nothing rather than paging into it.
    """
    clauses = ["organization_id = :org"]
    params: dict[str, Any] = {"org": org_id, "limit": limit}
    if status is not None:
        clauses.append("status = :status")
        params["status"] = status
    if cursor is not None:
        clauses.append(
            "(created_at, id) < (SELECT created_at, id FROM payment_order "
            " WHERE id = :cursor AND organization_id = :org)"
        )
        params["cursor"] = cursor
    rows = conn.execute(
        text(
            f"SELECT {_ORDER_COLUMNS} FROM payment_order "
            f"WHERE {' AND '.join(clauses)} "
            "ORDER BY created_at DESC, id DESC LIMIT :limit"
        ),
        params,
    ).all()
    return [_order_dict(r) for r in rows]


def order_lines(conn: Connection, *, order_id: str) -> list[dict[str, Any]]:
    """The order's lines, with the catalog ``kind`` joined in.

    ``kind`` rides along because fulfilment branches on it (a pack writes the
    ledger, a package writes a seat grant) and a second query per line would
    make that branch N round trips.
    """
    return [
        {"plan_slug": r[0], "quantity": int(r[1]), "unit_price_paise": int(r[2]), "kind": r[3]}
        for r in conn.execute(
            text(
                "SELECT l.plan_slug, l.quantity, l.unit_price_paise, p.kind "
                "FROM payment_order_line l "
                "JOIN plan_catalog p ON p.slug = l.plan_slug "
                "WHERE l.order_id = :o ORDER BY l.plan_slug"
            ),
            {"o": order_id},
        )
    ]


def set_order_status(conn: Connection, *, order_id: str, status: str, terminal: bool) -> None:
    """Write a state the caller has already checked against the graph.

    ``terminal`` is passed in rather than derived here, so the terminal set
    lives in exactly one place (``payments.ORDER_TERMINAL_STATES``) and this
    module keeps its promise to decide nothing. ``terminal_at`` is stamped by
    the database's clock for the same reason ``expired`` is read from it.
    """
    conn.execute(
        text(
            "UPDATE payment_order SET status = :s, "
            "       terminal_at = CASE WHEN :terminal THEN now() "
            "                          ELSE terminal_at END "
            "WHERE id = :i"
        ),
        {"s": status, "i": order_id, "terminal": terminal},
    )


def lock_org_activation(conn: Connection, *, org_id: str) -> None:
    """Serialise the manual-activation double-grant guard for one organization.

    The seat cap's idiom (:func:`lock_seat_capacity`) one plane along:
    ``POST /billing/subscriptions/activate`` reads ``org_subscription.status``
    and refuses ``active`` with a 409, then — for a ``trial``/no-row org —
    appends paid seats and credits. At READ COMMITTED that check-then-append
    does not hold: two concurrent activations of the SAME fresh org both read
    status≠``active``, both pass the guard, and because ``grant_seats`` /
    ``add_credit`` are conflict-free INSERTs, **both grant** — a 5-seat/250-credit
    transfer mints 10 seats/500 credits. The 409 only protects the SEQUENTIAL
    repeat, and ``FOR UPDATE`` cannot help because a fresh org has no
    ``org_subscription`` row to lock — which is why this is an advisory lock.

    ``POST /credits/grant`` takes it too (task 6972), so the old and the new
    balance in its record hold each grant before it. So does ``POST
    /orgs/clean-start`` (task 7048). Only these three operator routes take it, and
    each one takes it before any other lock. No customer request waits on it.

    Taken as the FIRST statement of the route's transaction, **before** the
    status read: a lock acquired after the read protects nothing, because the
    stale status is already in hand. Transaction-scoped (``_xact_``), so it is
    released by COMMIT or ROLLBACK and there is no unlock to forget on the 409
    path.

    The key is PER-ORG (``activation:<org_id>``) so activations of *different*
    orgs never serialise, and namespaced so it cannot collide with the seat
    lock's ``<org>:<plan>`` space or the discount lock's ``discount:<id>`` space
    in ``hashtext``'s single keyspace. A hash collision costs one needless
    serialisation and is otherwise harmless — the failure mode is slowness,
    never a double grant.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"activation:{org_id}"},
    )


def activate_subscription(
    conn: Connection,
    *,
    org_id: str,
    term_months: int,
    provider: str | None,
    provider_customer_id: str | None,
    provider_subscription_id: str | None,
) -> None:
    """Start (or renew) the purchased term.

    ⚠️ ``provider`` is ``'razorpay'`` or **NULL**, never ``'none'``:
    ``org_subscription.provider`` is ``CHECK (provider IN ('razorpay',
    'manual'))`` and ``'none'`` — which is legitimate on
    ``payment_order.provider`` — violates it. NULL is the honest record of "no
    provider was involved", and it is the ONE difference between the Rs 0 and
    paid paths that the equivalence fence asserts rather than excludes.

    The period is computed by the database so both paths read one clock.

    ⚠️ This writes ``org_subscription.status``, which is a different column
    from ``organization.status`` and is deliberately the only one fulfilment
    touches: a suspended organization that pays holds an active paid term and
    is still suspended until an operator posts the transition (done-when 16).
    The two rows disagreeing is the *expected* intermediate state, and CP-8's
    queue is what renders it.
    """
    conn.execute(
        text(
            """
            INSERT INTO org_subscription
                (organization_id, status, current_period_start,
                 current_period_end, provider, provider_customer_id,
                 provider_subscription_id)
            VALUES
                (:org, 'active', now()::date,
                 (now() + make_interval(months => :months))::date,
                 :provider, :customer, :subscription)
            ON CONFLICT (organization_id) DO UPDATE SET
                status = 'active',
                current_period_start = EXCLUDED.current_period_start,
                current_period_end = EXCLUDED.current_period_end,
                provider = EXCLUDED.provider,
                provider_customer_id = EXCLUDED.provider_customer_id,
                provider_subscription_id = EXCLUDED.provider_subscription_id,
                updated_at = now()
            """
        ),
        {
            "org": org_id,
            "months": term_months,
            "provider": provider,
            "customer": provider_customer_id,
            "subscription": provider_subscription_id,
        },
    )


def record_payment_event(
    conn: Connection,
    *,
    provider_event_id: str,
    order_id: str | None,
    kind: str,
    body: str,
) -> bool:
    """Record one verified delivery. **False when we have seen this id before.**

    ``ON CONFLICT DO NOTHING`` on the primary key is TRANSPORT dedup and only
    that: it makes the same delivery, delivered twice, a no-op. It does not and
    cannot stop a double grant, because one capture arrives as two events with
    two different ids — that is the terminal-state rule's job.

    In the SAME transaction as the fulfilment it guards, so a fulfilment that
    rolls back takes its receipt with it and the provider's retry is evaluated
    afresh rather than deduped into silence.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO payment_event
                (provider_event_id, order_id, kind, body)
            VALUES (:eid, :order, :kind, CAST(:body AS jsonb))
            ON CONFLICT (provider_event_id) DO NOTHING
            RETURNING provider_event_id
            """
        ),
        {"eid": provider_event_id, "order": order_id, "kind": kind, "body": body},
    ).first()
    return row is not None


def capture_provider_refs(conn: Connection, *, order_id: str) -> dict[str, Any]:
    """Provider identifiers from the newest capture event for this order.

    Read from ``payment_event.body`` rather than carried through the call
    chain: the event is already recorded in this transaction, and a parameter
    threaded through :func:`payments.fulfil` would have to be optional for the
    Rs 0 path — an optional parameter that must be present on one path and
    absent on the other is a second signature wearing one name.
    """
    row = conn.execute(
        text(
            """
            SELECT body #>> '{payload,payment,entity,customer_id}',
                   body #>> '{payload,payment,entity,id}'
            FROM payment_event
            WHERE order_id = :o AND kind IN ('payment.captured', 'order.paid')
            ORDER BY received_at DESC
            LIMIT 1
            """
        ),
        {"o": order_id},
    ).first()
    return {"customer_id": row[0], "payment_id": row[1]} if row else {}


# ── Discount codes (SC-4g) ──────────────────────────────────────────────────


def issue_discount_code(
    conn: Connection,
    *,
    prefix: str,
    code_hash: str,
    label: str,
    kind: str,
    org_id: str | None = None,
    percent_bp: int | None = None,
    amount_paise: int | None = None,
    max_redemptions: int = 1,
    expires_at: datetime | None = None,
    created_by: str = "operator",
) -> str:
    """Store a freshly minted code. The secret is never passed here.

    Mirrors :func:`issue_key` and :func:`issue_deployment_key` deliberately
    rather than generalising the three: they write different tables with
    different owners and different lifetimes, and one function taking "which
    kind" would put that decision at every call site.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO discount_code
                (prefix, code_hash, label, organization_id, kind, percent_bp,
                 amount_paise, max_redemptions, expires_at, created_by)
            VALUES (:prefix, :hash, :label, :org, :kind, :bp, :amount,
                    :max, :expires, :by)
            RETURNING id
            """
        ),
        {
            "prefix": prefix,
            "hash": code_hash,
            "label": label,
            "org": org_id,
            "kind": kind,
            "bp": percent_bp,
            "amount": amount_paise,
            "max": max_redemptions,
            "expires": expires_at,
            "by": created_by,
        },
    ).first()
    assert row is not None
    return str(row[0])


def resolve_discount_code(conn: Connection, *, prefix: str) -> dict[str, Any] | None:
    """Look up a code by its clear prefix. Returns the row, judges nothing.

    ⚠️ Deliberately **no** filtering on ``expires_at``/``revoked_at`` here,
    unlike :func:`resolve_key`'s ``revoked_at IS NULL``. The difference is the
    acceptance criterion: SC-4g done-when 4 requires ``expired`` and
    ``revoked`` to be told apart *for a code this organization may see*, so a
    query that folded them into "not found" would make the partition
    unimplementable. The route decides; this returns the facts.

    ``expired`` is evaluated against the DATABASE clock for the same reason
    every other clock question here is.
    """
    row = conn.execute(
        text(
            """
            SELECT id, prefix, code_hash, label, organization_id, kind,
                   percent_bp, amount_paise, max_redemptions,
                   (expires_at IS NOT NULL AND expires_at <= now()) AS expired,
                   (revoked_at IS NOT NULL) AS revoked
            FROM discount_code WHERE prefix = :prefix
            """
        ),
        {"prefix": prefix},
    ).first()
    if row is None:
        return None
    return {
        "id": str(row.id),
        "prefix": row.prefix,
        "code_hash": row.code_hash,
        "label": row.label,
        "organization_id": (str(row.organization_id) if row.organization_id else None),
        "kind": row.kind,
        "percent_bp": row.percent_bp,
        "amount_paise": (int(row.amount_paise) if row.amount_paise is not None else None),
        "max_redemptions": int(row.max_redemptions),
        "expired": bool(row.expired),
        "revoked": bool(row.revoked),
    }


def lock_discount_capacity(conn: Connection, *, code_id: str) -> None:
    """Serialise the redemption-count decision for one code.

    The seat cap's idiom, one table along (``lock_seat_capacity``, and its
    docstring carries the measurement: 10 races, both winners, on a real
    server). Without it ``max_redemptions`` is check-then-insert across two
    DIFFERENT orders, which ``UNIQUE (discount_code_id, order_id)`` does not
    cover — that index stops one order redeeming one code twice, which is a
    different claim from N redemptions in total.

    Transaction-scoped, so there is no unlock to forget on the refusal path.
    The key is namespaced (``discount:<id>``) so it cannot collide with the
    seat lock's ``<org>:<plan>`` space in ``hashtext``'s single keyspace.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"discount:{code_id}"},
    )


def count_redemptions(conn: Connection, *, code_id: str) -> int:
    """``COUNT(discount_redemption)``, never a mutable ``times_used`` column.

    The same append-only argument ``credit_ledger`` makes: the count and the
    evidence for it are the same rows, so they cannot disagree.
    """
    return int(
        conn.execute(
            text("SELECT count(*) FROM discount_redemption WHERE discount_code_id = :c"),
            {"c": code_id},
        ).scalar_one()
    )


def write_redemption(
    conn: Connection,
    *,
    code_id: str,
    org_id: str,
    order_id: str,
    gross_paise: int,
    discount_paise: int,
    net_paise: int,
) -> str | None:
    """Record a redemption. **None when this order already redeemed this code.**

    ``ON CONFLICT DO NOTHING`` on ``(discount_code_id, order_id)`` is what
    makes re-submitting the same code against the same order redeem *once*
    (done-when 5) — enforced by the index rather than by a prior SELECT, so a
    concurrent double-submit loses at the database instead of racing past a
    check.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO discount_redemption
                (discount_code_id, organization_id, order_id, gross_paise,
                 discount_paise, net_paise)
            VALUES (:code, :org, :order, :gross, :discount, :net)
            ON CONFLICT (discount_code_id, order_id) DO NOTHING
            RETURNING id
            """
        ),
        {
            "code": code_id,
            "org": org_id,
            "order": order_id,
            "gross": gross_paise,
            "discount": discount_paise,
            "net": net_paise,
        },
    ).first()
    return str(row[0]) if row else None


def redemption_for_order(conn: Connection, *, order_id: str) -> dict[str, Any] | None:
    """The redemption applied to this order, with the code's PREFIX only.

    ``code_hash`` is excluded at the SQL level rather than filtered afterwards,
    exactly as :func:`list_keys` excludes it: a column that is never selected
    cannot be leaked by a later caller that forgets to strip it.
    """
    row = conn.execute(
        text(
            "SELECT r.id, c.prefix, r.discount_paise "
            "FROM discount_redemption r "
            "JOIN discount_code c ON c.id = r.discount_code_id "
            "WHERE r.order_id = :o ORDER BY r.created_at LIMIT 1"
        ),
        {"o": order_id},
    ).first()
    return (
        {"id": str(row[0]), "code_prefix": row[1], "discount_paise": int(row[2])} if row else None
    )


def apply_discount_to_order(
    conn: Connection,
    *,
    order_id: str,
    discount_paise: int,
    taxable_paise: int,
    gst_paise: int,
    total_paise: int,
) -> None:
    """Write the recomputed money columns. The arithmetic happened in Python.

    All four move together in one statement, because the table's CHECK
    constraints relate them (``taxable = gross - discount``,
    ``total = taxable + gst``) — a partial update would be rejected by the
    database, which is the intended design rather than an inconvenience.
    """
    conn.execute(
        text(
            "UPDATE payment_order SET discount_paise = :d, "
            "       taxable_paise = :t, gst_paise = :g, total_paise = :total "
            "WHERE id = :i"
        ),
        {
            "d": discount_paise,
            "t": taxable_paise,
            "g": gst_paise,
            "total": total_paise,
            "i": order_id,
        },
    )


def resolve_key(conn: Connection, *, prefix: str) -> tuple[str, str, str] | None:
    """Look up a live key. Returns ``(organization_id, key_hash, org_status)``.

    Indexed lookup on the prefix, then a constant-time hash comparison by the
    caller. Two conditions are resolved in SQL rather than left to callers,
    because "did you also check…" is exactly the step a second call site
    forgets:

    * ``revoked_at IS NULL`` — a revoked key resolves to nothing.
    * the owning organization's ``status`` is returned, so the caller can
      refuse a cancelled or suspended customer. Verification found a cancelled
      organization still metering happily against a live key (F4); returning
      the status here is what lets that be a one-line check rather than a
      second query every caller must remember.
    """
    row = conn.execute(
        text(
            """
            SELECT k.organization_id, k.key_hash, o.status
            FROM llm_api_key k
            JOIN organization o ON o.id = k.organization_id
            WHERE k.prefix = :prefix AND k.revoked_at IS NULL
            """
        ),
        {"prefix": prefix},
    ).first()
    return (str(row[0]), row[1], row[2]) if row else None


# ── Operator registry (CP-12a) ──────────────────────────────────────────────
#
# Spec: operator_identity_and_access.md §4 · §6.1 · D64.
#
# SQL only. Whether a row means "admitted" is decided in
# `customer_console.operators`, which holds no queries for the same reason
# this module holds no policy.


def operator_by_email(conn: Connection, email: str) -> dict[str, Any] | None:
    """The registry row for *email*, or ``None``.

    ``lower(email) = :email`` with a lower-cased parameter, because the
    directory's casing is a display choice and an operator must not be
    locked out by it. ⚠️ R8 is why this is not a hermetic test: a fake once
    matched ``lower(col) = :param`` against NULL and shipped green.
    """
    row = (
        conn.execute(
            text(
                """
            SELECT id, email, role, status, directory_subject, allowed_methods
              FROM operator
             WHERE lower(email) = :email
            """
            ),
            {"email": (email or "").strip().lower()},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_count(conn: Connection) -> int:
    """How many operators exist, in ANY status.

    Any status, not just ``active`` — this is the predicate the one-time
    bootstrap turns on, and counting only the active ones would let a
    registry whose single admin was deactivated be bootstrapped a second
    time. That is the back door the bootstrap must not become.
    """
    row = conn.execute(text("SELECT count(*) FROM operator")).first()
    return int(row[0]) if row else 0


def operator_active_admin_count(conn: Connection) -> int:
    """How many ``active`` admins exist — the last-admin guard's input.

    It counts no super admin. :func:`operator_active_super_admin_count` does.
    """
    row = conn.execute(
        text("SELECT count(*) FROM operator WHERE role = 'admin' AND status = 'active'")
    ).first()
    return int(row[0]) if row else 0


def operator_active_super_admin_count(conn: Connection) -> int:
    """How many ``active`` super admins exist (D277)."""
    return int(
        conn.execute(
            text("SELECT count(*) FROM operator WHERE role = 'super_admin' AND status = 'active'")
        ).scalar_one()
    )


def lock_staff_list(conn: Connection) -> None:
    """Make each staff write wait for the one before it (OPC-ID-9a, task 7017).

    The guards of the staff list COUNT rows, and no row lock covers a count.
    So two admins who demote each other at once would both pass.

    ⚠️ **The order, for each writer of an ``operator`` row:** this lock first,
    then the row ``FOR NO KEY UPDATE``, then the sessions. The write of a scope
    goes on with the customers (:func:`lock_customers`) and then the links. Read the writer and the old
    role AFTER this lock. It ends with the transaction, and it takes no other
    lock. A sign-in takes it only for the first row of an empty list.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": "operator:staff-list"},
    )


def operator_insert(
    conn: Connection,
    *,
    email: str,
    role: str,
    added_by: str | None = None,
) -> str:
    """Add one operator. Returns the new id.

    ``ON CONFLICT DO NOTHING`` plus a re-read, so adding somebody who is
    already there is not an error and not a duplicate. The caller that
    cares about which one happened compares the returned id.

    ⚠️ **A NEW row opens the set-up window**, also on a box whose passkey
    sign-in is off (``operator_passkey_signin.md`` §3.1). The window is data of
    the person. A row that was there opens nothing.
    """
    normalised = (email or "").strip().lower()
    row = conn.execute(
        text(
            """
            INSERT INTO operator (email, role, added_by, setup_opened_at, setup_open_until)
            VALUES (:email, :role, CAST(:added_by AS UUID), statement_timestamp(),
                    statement_timestamp() + make_interval(hours => :window))
            ON CONFLICT (email) DO NOTHING
            RETURNING id
            """
        ),
        {
            "email": normalised,
            "role": role,
            "added_by": added_by,
            "window": SETUP_WINDOW_HOURS,
        },
    ).first()
    if row is not None:
        return str(row[0])
    existing = conn.execute(
        text("SELECT id FROM operator WHERE lower(email) = :email"),
        {"email": normalised},
    ).first()
    assert existing is not None  # DO NOTHING fired, so the row is there
    return str(existing[0])


def operator_set_directory_subject(conn: Connection, *, operator_id: str, subject: str) -> None:
    """Record the Entra object id learned on a successful sign-in.

    ``WHERE directory_subject IS NULL`` so the FIRST sign-in writes it and
    later ones do not. A subject that silently changed would mean a
    different directory principal now answers to this row, and that is a
    thing to notice rather than to overwrite.
    """
    conn.execute(
        text(
            """
            UPDATE operator
               SET directory_subject = :subject, updated_at = now()
             WHERE id = CAST(:id AS UUID)
               AND directory_subject IS NULL
            """
        ),
        {"id": operator_id, "subject": subject},
    )


# ── Operator sessions (CP-12b) ──────────────────────────────────────────────


def operator_session_insert(
    conn: Connection,
    *,
    operator_id: str,
    prefix: str,
    key_hash: str,
    expires_at: datetime,
    ip: str | None = None,
    user_agent: str | None = None,
    auth_method: str | None = None,
    passkey_id: str | None = None,
) -> str:
    """Store a freshly minted session. Only the HASH is passed here.

    *auth_method* is ``passkey`` or ``setup``, and *passkey_id* names the passkey.
    A session of the old route has neither, and
    :func:`operator_sessions.verify` refuses it on a box with the passkey sign-in.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO operator_session
                (operator_id, prefix, key_hash, expires_at, ip, user_agent,
                 auth_method, passkey_id)
            VALUES (CAST(:op AS UUID), :prefix, :hash, :expires,
                    CAST(:ip AS INET), :ua, :method, CAST(:passkey AS UUID))
            RETURNING id
            """
        ),
        {
            "op": operator_id,
            "prefix": prefix,
            "hash": key_hash,
            "expires": expires_at,
            "ip": ip,
            "ua": user_agent,
            "method": auth_method,
            "passkey": passkey_id,
        },
    ).first()
    assert row is not None
    return str(row[0])


_SESSION_AND_PERSON = """
            SELECT s.id, s.operator_id, s.key_hash, s.expires_at,
                   s.last_seen_at, s.revoked_at, s.issued_at, s.auth_method,
                   o.email, o.role, o.status
              FROM operator_session s
              JOIN operator o ON o.id = s.operator_id"""


def operator_session_by_prefix(conn: Connection, prefix: str) -> dict[str, Any] | None:
    """The session AND the operator behind it, in one read.

    ⚠️ The JOIN is the point. A session is only as good as the person, so
    ``status`` and ``role`` come back on every request rather than being
    trusted from sign-in time. That is what lets a deactivation take effect
    at once instead of whenever the session happened to expire.
    """
    row = conn.execute(
        text(f"{_SESSION_AND_PERSON} WHERE s.prefix = :prefix"), {"prefix": prefix}
    ).mappings().first()
    return dict(row) if row else None


def operator_session_by_id(conn: Connection, session_id: str) -> dict[str, Any] | None:
    """The same row, for a call that the door let in and that then waited for a lock."""
    row = conn.execute(
        text(f"{_SESSION_AND_PERSON} WHERE s.id = CAST(:id AS UUID)"), {"id": session_id}
    ).mappings().first()
    return dict(row) if row else None


def operator_session_touch(conn: Connection, session_id: str, *, idle: timedelta) -> int:
    """Admit one call of a session, and push its idle clock forward. Returns 1, or 0
    when the session is not live now. The caller refuses on 0.

    The session is live while each fact holds at this write: it is not revoked, it is
    before ``expires_at``, its last call is less than *idle* ago, and its person is
    ``active``. These are the facts of ``operator_sessions.verify_again`` that a write
    can change. No statement writes ``key_hash`` or ``auth_method`` again.

    ⚠️ **Two statements, in this order.** The first statement takes the session row.
    The second judges both tables. Keep both.

    ``clock_timestamp()`` and never ``now()``: it is the real time.

    ⚠️ Deliberately NOT called on a rejected request. Touching on refusal
    would let an attacker holding a revoked or expired token keep the row
    warm, which is the opposite of what the idle clock is for.

    ⚠️ **Two things protect this, and only one of them is obvious.** The
    ordering in ``auth._staff_session`` is the first. The second is that
    the refusal raises out of a ``get_engine().begin()`` block, so a touch
    written into the ``except`` arm would be ROLLED BACK and never land.
    Measured while mutation-testing CP-12b: a mutation that added the touch
    inside the ``except`` survived for exactly that reason, and only a
    version that opened its OWN transaction was caught. Do not read the
    surviving mutation as a missing fence — read it as a second guard.
    """
    conn.execute(
        text("SELECT 1 FROM operator_session WHERE id = CAST(:id AS UUID) FOR NO KEY UPDATE"),
        {"id": session_id},
    )
    return conn.execute(
        text(
            """
            UPDATE operator_session AS s
               SET last_seen_at = clock_timestamp()
              FROM operator o
             WHERE s.id = CAST(:id AS UUID)
               AND s.revoked_at IS NULL
               AND s.expires_at > clock_timestamp()
               AND s.last_seen_at + CAST(:idle AS INTERVAL) > clock_timestamp()
               AND o.id = s.operator_id
               AND o.status = 'active'
            """
        ),
        {"id": session_id, "idle": idle},
    ).rowcount


def operator_hold(conn: Connection, operator_id: str) -> None:
    """Lock this ``operator`` row until the transaction ends. One holder at a time.
    It stops no foreign key."""
    conn.execute(
        text("SELECT 1 FROM operator WHERE id = CAST(:id AS UUID) FOR NO KEY UPDATE"),
        {"id": operator_id},
    )


def operator_session_revoke(conn: Connection, session_id: str) -> None:
    """Sign out one session.

    ``WHERE revoked_at IS NULL`` so a second sign-out cannot move the
    timestamp — when a session was revoked is an audit fact.
    """
    conn.execute(
        text(
            "UPDATE operator_session SET revoked_at = now() "
            "WHERE id = CAST(:id AS UUID) AND revoked_at IS NULL"
        ),
        {"id": session_id},
    )


def operator_sessions_revoke_all(conn: Connection, operator_id: str) -> int:
    """Revoke EVERY live session for one operator. Returns how many.

    This is the fix for spec §2's F5 — *"removing one person means changing
    the secret for everybody"*. The caller runs it in the SAME transaction
    that suspends or deactivates the operator, so there is no window in
    which the row says `deactivated` and a session still works.
    """
    result = conn.execute(
        text(
            "UPDATE operator_session SET revoked_at = now() "
            "WHERE operator_id = CAST(:op AS UUID) AND revoked_at IS NULL"
        ),
        {"op": operator_id},
    )
    return int(result.rowcount or 0)


# ── Operator administration (CP-12d) ────────────────────────────────────────


#: Did the person of the row ``o`` sign in one time or more? A sign-in of the
#: directory writes ``directory_subject``. A sign-in with a code makes a passkey in
#: the same act, so a person with a LIVE passkey did it too (OPC-PK-2a-i).
_HAS_SIGNED_IN = (
    "(o.directory_subject IS NOT NULL OR EXISTS (SELECT 1 FROM operator_passkey p "
    "WHERE p.operator_id = o.id AND p.removed_at IS NULL)) AS has_signed_in"
)


def operator_by_id(
    conn: Connection, operator_id: str, *, for_update: bool = False
) -> dict[str, Any] | None:
    """One registry row by id, or ``None``. ``for_update`` holds the row until
    the commit, so no other writer changes the role between a read and a write."""
    row = (
        conn.execute(
            text(
                "SELECT o.id, o.email, o.role, o.status, o.directory_subject, o.created_at, "
                f"o.customer_scope, o.named_usage, {_HAS_SIGNED_IN} "
                "FROM operator o WHERE o.id = CAST(:id AS UUID)"
                + (" FOR NO KEY UPDATE OF o" if for_update else "")
            ),
            {"id": operator_id},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_list(conn: Connection) -> list[dict[str, Any]]:
    """Every operator, active first, then by email. ``passkeys`` counts the live
    ones, and ``setup_open_until`` has a value only while the window is open.

    No pagination. This table holds a handful of people by design — the
    moment it does not, DEF-3's directory sync is the answer rather than a
    page cursor over our own staff.
    """
    rows = (
        conn.execute(
            text(
                f"""
            SELECT o.id, o.email, o.role, o.status, o.created_at, {_HAS_SIGNED_IN},
                   (SELECT count(*) FROM operator_session s
                     WHERE s.operator_id = o.id
                       AND s.revoked_at IS NULL
                       AND s.expires_at > now()) AS live_sessions,
                   (SELECT count(*) FROM operator_passkey k
                     WHERE k.operator_id = o.id AND k.removed_at IS NULL) AS passkeys,
                   CASE WHEN o.setup_open_until > now() THEN o.setup_open_until
                   END AS setup_open_until
              FROM operator o
             ORDER BY (o.status = 'active') DESC, o.email
            """
            )
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def operator_set_role(conn: Connection, *, operator_id: str, role: str) -> None:
    """Change one operator's role."""
    conn.execute(
        text("UPDATE operator SET role = :role, updated_at = now() WHERE id = CAST(:id AS UUID)"),
        {"id": operator_id, "role": role},
    )


def operator_set_status(conn: Connection, *, operator_id: str, status: str) -> None:
    """Change one operator's status.

    ⚠️ The caller stops the person (:func:`operator_passkey_stop_all`). Doing it
    here would hide a security step inside a setter, and a future caller that
    wanted only the status change would silently get both — or, worse, would write its own status
    update and get neither.
    """
    conn.execute(
        text(
            "UPDATE operator SET status = :status, updated_at = now() WHERE id = CAST(:id AS UUID)"
        ),
        {"id": operator_id, "status": status},
    )


# ── The sign-in with a code by mail (OPC-PK-1b) ─────────────────────────────
#
# Spec: operator_passkey_signin.md §3.4, §4.1, §6.1 and §10. The rules are in
# `customer_console.operator_code`, which calls each function here.
#
# 🔴 **One lock order for each route.** Take only what you need, in this order:
#
#   1. the address lock (`operator_signin_lock`). Only the two code routes.
#   2. the staff list (`lock_staff_list`). Each staff write takes it, and of the
#      sign-in routes only the one that makes the FIRST row.
#   3. the `operator` row.
#   4. the sessions, 5. the passkeys, 6. the codes, 7. the tickets,
#   8. the challenges.
#
# ⚠️ **A second chain starts at the same row** (OPC-ID-9b, task 7018): the
# `operator` row, the customers by id (`lock_customers`), the links. No route goes
# down both chains. One that must do so takes 4 to 8 first, and then the customers.
# The record is the last write of each chain.
#
# ⚠️ **The same statements for each address.** A stranger's row takes the same
# reads and the same writes as a staff row, so the time shows nobody who is
# staff. That is why some functions take a `None` id and then change no row. Do
# not skip a call for a stranger.
#
# `clock_timestamp()` and never `now()`: a route can wait for a lock, and
# `now()` is the time before the wait.


def operator_signin_lock(conn: Connection, address_hash: str) -> None:
    """One route at a time for one address, until the transaction ends.

    It makes a count and the write after it one act. A new address has no row
    to lock, so it is an advisory lock, as :func:`lock_org_provision`.
    """
    conn.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"operator-signin:{address_hash}"},
    )


def operator_lock_by_email(conn: Connection, email: str) -> dict[str, Any] | None:
    """The staff row of *email*, LOCKED until the commit, or ``None``.

    A sign-in that races a deactivation then ends before it, or sees it. The
    form of the lock is the one of :func:`operator_by_id`: no code changes ``id``
    or ``email``, so a child row, such as a session, does not wait.
    """
    return _operator_lock(conn, "lower(email) = :who", email)


def operator_lock_by_id(conn: Connection, operator_id: str | None) -> dict[str, Any] | None:
    """The same row and the same lock, for a route that knows the person from a
    ticket, a session or a passkey. ``None`` runs the statement and finds nobody."""
    return _operator_lock(conn, "id = CAST(:who AS UUID)", operator_id)


def _operator_lock(conn: Connection, where: str, who: str | None) -> dict[str, Any] | None:
    row = (
        conn.execute(
            text(
                f"""
            SELECT id, email, role, status, setup_opened_at,
                   COALESCE(setup_open_until > clock_timestamp(), FALSE) AS window_open,
                   passkey_user_handle
              FROM operator
             WHERE {where}
               FOR NO KEY UPDATE
            """
            ),
            {"who": who},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_code_sends(conn: Connection, address_hash: str, *, window_s: int) -> int:
    """The sends of one address in the window. A ``try`` row is not a send."""
    return int(
        conn.execute(
            text(
                """
            SELECT count(*) FROM operator_signin_code
             WHERE address_hash = :address AND kind = 'send'
               AND created_at > clock_timestamp() - make_interval(secs => :window)
            """
            ),
            {"address": address_hash, "window": window_s},
        ).scalar_one()
    )


def operator_code_insert(
    conn: Connection,
    *,
    kind: str,
    address_hash: str,
    operator_id: str | None,
    salt: str,
    code_hash: str,
    flow_hash: str,
    life_s: int,
    tries: int = 0,
) -> None:
    """One row for a send, or for a try on a dead code (``tries=1``)."""
    conn.execute(
        text(
            """
            INSERT INTO operator_signin_code
                (kind, address_hash, operator_id, salt, code_hash, flow_hash,
                 expires_at, tries, last_try_at)
            VALUES (:kind, :address, CAST(:op AS UUID), :salt, :hash, :flow,
                    clock_timestamp() + make_interval(secs => :life), :tries,
                    CASE WHEN :tries > 0 THEN clock_timestamp() END)
            """
        ),
        {
            "kind": kind,
            "address": address_hash,
            "op": operator_id,
            "salt": salt,
            "hash": code_hash,
            "flow": flow_hash,
            "life": life_s,
            "tries": tries,
        },
    )


def operator_code_of_flow(
    conn: Connection, address_hash: str, *, flow_hash: str, window_s: int
) -> dict[str, Any] | None:
    """The newest send of this address with this flow id, or ``None``."""
    row = (
        conn.execute(
            text(
                """
            SELECT id, salt, code_hash, created_at,
                   (consumed_at IS NULL AND expires_at > clock_timestamp()) AS live
              FROM operator_signin_code
             WHERE address_hash = :address AND kind = 'send' AND flow_hash = :flow
               AND created_at > clock_timestamp() - make_interval(secs => :window)
             ORDER BY created_at DESC, id DESC
             LIMIT 1
            """
            ),
            {"address": address_hash, "flow": flow_hash, "window": window_s},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_code_tries(
    conn: Connection,
    address_hash: str,
    *,
    window_s: int,
    total_window_s: int,
    opened_at: datetime | None,
) -> tuple[int, int]:
    """The tries of one address: in the short window, and since the start.

    The start is *opened_at*, the opening of the set-up window. With ``None``
    it is *total_window_s* back.
    """
    row = conn.execute(
        text(
            """
            SELECT COALESCE(sum(tries) FILTER (
                       WHERE last_try_at > clock_timestamp()
                                           - make_interval(secs => :window)), 0),
                   COALESCE(sum(tries) FILTER (
                       WHERE last_try_at >= COALESCE(
                           CAST(:opened AS TIMESTAMPTZ),
                           clock_timestamp() - make_interval(secs => :total))), 0)
              FROM operator_signin_code
             WHERE address_hash = :address
            """
        ),
        {
            "address": address_hash,
            "window": window_s,
            "total": total_window_s,
            "opened": opened_at,
        },
    ).one()
    return int(row[0]), int(row[1])


def operator_code_charge(conn: Connection, code_id: str) -> None:
    """Count one try on the row of a live code."""
    conn.execute(
        text(
            "UPDATE operator_signin_code SET tries = tries + 1, "
            "last_try_at = clock_timestamp() WHERE id = CAST(:id AS UUID)"
        ),
        {"id": code_id},
    )


def operator_code_use(conn: Connection, code_id: str) -> bool:
    """Use a code, one time. ``False`` when it was used or ended before.

    It takes the charge of this try back, because a correct code is no guess.
    """
    row = conn.execute(
        text(
            """
            UPDATE operator_signin_code
               SET consumed_at = clock_timestamp(), tries = tries - 1
             WHERE id = CAST(:id AS UUID) AND consumed_at IS NULL
               AND expires_at > clock_timestamp()
            RETURNING id
            """
        ),
        {"id": code_id},
    ).first()
    return row is not None


def operator_codes_end(conn: Connection, address_hash: str, *, when: bool = True) -> None:
    """End each open code of one address, when *when* is true."""
    conn.execute(
        text(
            "UPDATE operator_signin_code SET consumed_at = clock_timestamp() "
            "WHERE address_hash = :address AND consumed_at IS NULL "
            "AND CAST(:when AS BOOLEAN)"
        ),
        {"address": address_hash, "when": when},
    )


def operator_window_close(
    conn: Connection, operator_id: str | None, *, when: bool = True
) -> None:
    """Close the set-up window of one person, when *when* is true."""
    conn.execute(
        text(
            "UPDATE operator SET setup_open_until = NULL, updated_at = now() "
            "WHERE id = CAST(:id AS UUID) AND setup_open_until IS NOT NULL "
            "AND CAST(:when AS BOOLEAN)"
        ),
        {"id": operator_id, "when": when},
    )


def operator_window_open(conn: Connection, operator_id: str) -> datetime:
    """Open the set-up window of one person. Returns its end. It starts a new count
    of tries."""
    return conn.execute(
        text(
            """
            UPDATE operator
               SET setup_opened_at = statement_timestamp(),
                   setup_open_until = statement_timestamp() + make_interval(hours => :hours),
                   updated_at = now()
             WHERE id = CAST(:id AS UUID)
            RETURNING setup_open_until
            """
        ),
        {"id": operator_id, "hours": SETUP_WINDOW_HOURS},
    ).scalar_one()


def operator_signin_stop(
    conn: Connection, operator_id: str, *, address_hash: str | None = None
) -> None:
    """End each open code and each open ticket of one person.

    *address_hash* also ends a code that the address got before it had a row: the
    code of the first admin has no ``operator_id``. ``None`` is for a box with no
    code secret. ``operator_code.check`` refuses such a code too, by its time.

    The caller holds the ``operator`` row. A first passkey ends only these two. A
    staff write that stops a person calls :func:`operator_passkey_stop_all`.
    """
    conn.execute(
        text(
            "UPDATE operator_signin_code SET consumed_at = clock_timestamp() "
            "WHERE (operator_id = CAST(:id AS UUID) OR address_hash = CAST(:address AS TEXT)) "
            "AND consumed_at IS NULL"
        ),
        {"id": operator_id, "address": address_hash},
    )
    conn.execute(
        text(
            "UPDATE operator_setup_ticket SET consumed_at = clock_timestamp() "
            "WHERE operator_id = CAST(:id AS UUID) AND consumed_at IS NULL"
        ),
        {"id": operator_id},
    )


def operator_ticket_insert(
    conn: Connection, *, operator_id: str, prefix: str, key_hash: str, life_s: int
) -> datetime:
    """Store a set-up ticket. Returns its end. Only the HASH comes here."""
    return conn.execute(
        text(
            """
            INSERT INTO operator_setup_ticket (operator_id, prefix, key_hash, expires_at)
            VALUES (CAST(:op AS UUID), :prefix, :hash,
                    clock_timestamp() + make_interval(secs => :life))
            RETURNING expires_at
            """
        ),
        {"op": operator_id, "prefix": prefix, "hash": key_hash, "life": life_s},
    ).scalar_one()


def operator_signin_sweep(
    conn: Connection, *, code_days: int, ticket_hours: int, rows: int
) -> None:
    """Delete the oldest old codes and tickets, at most *rows* of each table."""
    _sweep_old(conn, "operator_signin_code", hours=24 * code_days, rows=rows)
    _sweep_old(conn, "operator_setup_ticket", hours=ticket_hours, rows=rows)


def operator_challenge_sweep(conn: Connection, *, hours: int, rows: int) -> None:
    """The same for the challenges of WebAuthn."""
    _sweep_old(conn, "operator_webauthn_challenge", hours=hours, rows=rows)


def _sweep_old(conn: Connection, table: str, *, hours: int, rows: int) -> None:
    """Delete at most *rows* rows of *table* that are older than *hours*. ``SKIP
    LOCKED``, so it waits for no route.

    ⚠️ Keep the ``MATERIALIZED`` list. As ``id IN (SELECT ...)`` the planner can
    run the subquery again for each row, and each run skips the locked rows and
    finds *rows* more.
    """
    conn.execute(
        text(
            f"""
            WITH old AS MATERIALIZED (
                SELECT id FROM {table}
                 WHERE created_at < clock_timestamp() - make_interval(hours => :hours)
                 ORDER BY created_at
                 LIMIT :rows
                   FOR UPDATE SKIP LOCKED)
            DELETE FROM {table} AS t USING old WHERE t.id = old.id
            """
        ),
        {"hours": hours, "rows": rows},
    )


# ── The passkeys and the challenges (OPC-PK-2a-i) ───────────────────────────
#
# Spec: operator_passkey_signin.md §3.4, §4.1 and §6.2. The rules are in
# `customer_console.operator_passkey`, and the lock order is the one above.
#
# An INSERT takes no lock that another route waits for: nobody sees the new row.
# So a session can come after the passkey that made it.


def operator_ticket_by_prefix(conn: Connection, prefix: str) -> dict[str, Any] | None:
    """A set-up ticket and its person. ``live`` is false when it was used, was
    ended or is too old. The caller checks the secret half."""
    row = (
        conn.execute(
            text(
                """
            SELECT t.operator_id, t.key_hash, o.email,
                   (t.consumed_at IS NULL AND t.expires_at > clock_timestamp()) AS live
              FROM operator_setup_ticket t
              JOIN operator o ON o.id = t.operator_id
             WHERE t.prefix = :prefix
            """
            ),
            {"prefix": prefix},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_user_handle(conn: Connection, operator_id: str, *, new: bytes) -> bytes:
    """The WebAuthn user id of one person. The first call keeps *new*."""
    return bytes(
        conn.execute(
            text(
                "UPDATE operator SET passkey_user_handle = COALESCE(passkey_user_handle, :new) "
                "WHERE id = CAST(:id AS UUID) RETURNING passkey_user_handle"
            ),
            {"id": operator_id, "new": new},
        ).scalar_one()
    )


def operator_passkeys_live(conn: Connection, operator_id: str | None) -> list[dict[str, Any]]:
    """The live passkeys of one person. ``None`` runs the same statement for a
    stranger, and finds none.

    ⚠️ A statement of its own, AFTER the lock of the staff row. A subquery in the
    statement that waits for the lock reads the list of before the wait.
    """
    return [
        dict(row)
        for row in conn.execute(
            text(
                "SELECT id, credential_id, transports, label, created_at, last_used_at "
                "FROM operator_passkey "
                "WHERE operator_id = CAST(:id AS UUID) AND removed_at IS NULL "
                "ORDER BY created_at, id"
            ),
            {"id": operator_id},
        ).mappings()
    ]


def operator_passkey_insert(
    conn: Connection,
    *,
    operator_id: str,
    credential_id: bytes,
    public_key: bytes,
    sign_count: int,
    transports: list[str],
    aaguid: str,
    backup_eligible: bool,
    backup_state: bool,
    label: str,
) -> dict[str, Any] | None:
    """Store one passkey. ``None`` when the credential id is there already, for
    each person and also on a removed row."""
    row = (
        conn.execute(
            text(
                """
            INSERT INTO operator_passkey
                (operator_id, credential_id, public_key, sign_count, transports, aaguid,
                 backup_eligible, backup_state, label)
            VALUES (CAST(:op AS UUID), :credential, :key, :count, CAST(:transports AS TEXT[]),
                    CAST(:aaguid AS UUID), :eligible, :state, :label)
            ON CONFLICT (credential_id) DO NOTHING
            RETURNING id, label, created_at, last_used_at
            """
            ),
            {
                "op": operator_id,
                "credential": credential_id,
                "key": public_key,
                "count": sign_count,
                "transports": transports,
                "aaguid": aaguid,
                "eligible": backup_eligible,
                "state": backup_state,
                "label": label,
            },
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_passkey_owner(conn: Connection, credential_id: bytes) -> dict[str, Any] | None:
    """Whose passkey is this? A read with NO lock, so that the caller can lock the
    person first. A removed passkey has an owner too, for the record."""
    row = (
        conn.execute(
            text(
                "SELECT id, operator_id FROM operator_passkey WHERE credential_id = :credential"
            ),
            {"credential": credential_id},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_passkey_lock(conn: Connection, passkey_id: str | None) -> dict[str, Any] | None:
    """The LIVE passkey, locked until the commit, or ``None``. Two sign-ins with
    one passkey then compare the counter one after the other."""
    row = (
        conn.execute(
            text(
                "SELECT id, public_key, sign_count FROM operator_passkey "
                "WHERE id = CAST(:id AS UUID) AND removed_at IS NULL FOR NO KEY UPDATE"
            ),
            {"id": passkey_id},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_passkey_used(
    conn: Connection, passkey_id: str, *, sign_count: int, backup_state: bool
) -> None:
    """Keep what the library read in a correct answer."""
    conn.execute(
        text(
            "UPDATE operator_passkey SET sign_count = :count, backup_state = :state, "
            "last_used_at = clock_timestamp() WHERE id = CAST(:id AS UUID)"
        ),
        {"id": passkey_id, "count": sign_count, "state": backup_state},
    )


def operator_passkey_remove(
    conn: Connection, operator_id: str, *, only: str | None, removed_by: str | None
) -> int:
    """Remove the live passkeys of one person, or *only* one of them. Returns how
    many. The rows stay for the record. *removed_by* is ``None`` for the shared key.
    """
    result = conn.execute(
        text(
            "UPDATE operator_passkey SET removed_at = clock_timestamp(), "
            "removed_by = CAST(:by AS UUID) "
            "WHERE operator_id = CAST(:op AS UUID) AND removed_at IS NULL "
            "AND (CAST(:only AS UUID) IS NULL OR id = CAST(:only AS UUID))"
        ),
        {"op": operator_id, "only": only, "by": removed_by},
    )
    return int(result.rowcount or 0)


def operator_passkey_sessions_end(conn: Connection, operator_id: str, passkey_id: str) -> int:
    """End the live sessions that one passkey made. Returns how many."""
    result = conn.execute(
        text(
            "UPDATE operator_session SET revoked_at = now() "
            "WHERE operator_id = CAST(:op AS UUID) AND passkey_id = CAST(:passkey AS UUID) "
            "AND revoked_at IS NULL"
        ),
        {"op": operator_id, "passkey": passkey_id},
    )
    return int(result.rowcount or 0)


def operator_passkey_stop_all(
    conn: Connection, operator_id: str, *, address_hash: str | None, removed_by: str | None
) -> tuple[int, int]:
    """Take EACH way in from one person: the sessions, the passkeys, the codes, the
    tickets and the challenges. Returns the sessions ended and the passkeys removed.

    A reset, a deactivation and a reactivation call it, in the transaction that holds
    the ``operator`` row. ⚠️ The order of these calls is the one lock order.
    """
    sessions = operator_sessions_revoke_all(conn, operator_id)
    passkeys = operator_passkey_remove(conn, operator_id, only=None, removed_by=removed_by)
    operator_signin_stop(conn, operator_id, address_hash=address_hash)
    operator_challenges_end(conn, operator_id)
    return sessions, passkeys


def operator_challenge_insert(
    conn: Connection,
    *,
    purpose: str,
    flow_hash: str,
    challenge: bytes,
    operator_id: str | None,
    life_s: int,
) -> None:
    """Store one challenge. *operator_id* is ``None`` for a sign-in."""
    conn.execute(
        text(
            """
            INSERT INTO operator_webauthn_challenge
                (purpose, flow_hash, challenge, operator_id, expires_at)
            VALUES (:purpose, :flow, :challenge, CAST(:op AS UUID),
                    clock_timestamp() + make_interval(secs => :life))
            """
        ),
        {
            "purpose": purpose,
            "flow": flow_hash,
            "challenge": challenge,
            "op": operator_id,
            "life": life_s,
        },
    )


def operator_challenge_open(conn: Connection, *, purpose: str, flow_hash: str) -> bytes | None:
    """The open challenge of one flow, or ``None``. It does not use it.

    For ``register`` only. The caller holds the staff row, so nobody else uses the
    challenge, and the caller ends it LAST, in the lock order.
    """
    row = conn.execute(
        text(
            """
            SELECT challenge FROM operator_webauthn_challenge
             WHERE flow_hash = :flow AND purpose = :purpose AND consumed_at IS NULL
               AND expires_at > clock_timestamp()
             ORDER BY created_at DESC, id DESC
             LIMIT 1
            """
        ),
        {"flow": flow_hash, "purpose": purpose},
    ).first()
    return bytes(row[0]) if row else None


def operator_challenge_use(conn: Connection, *, purpose: str, flow_hash: str) -> bytes | None:
    """Use the open challenge of one flow, one time, or return ``None``.

    One statement, so two calls at the same time cannot both get it.
    """
    row = conn.execute(
        text(
            """
            UPDATE operator_webauthn_challenge SET consumed_at = clock_timestamp()
             WHERE flow_hash = :flow AND purpose = :purpose AND consumed_at IS NULL
               AND expires_at > clock_timestamp()
            RETURNING challenge
            """
        ),
        {"flow": flow_hash, "purpose": purpose},
    ).first()
    return bytes(row[0]) if row else None


def operator_challenges_end(
    conn: Connection, operator_id: str, *, flow_hash: str | None = None
) -> None:
    """End the open challenges of one person, or only those of one flow."""
    conn.execute(
        text(
            "UPDATE operator_webauthn_challenge SET consumed_at = clock_timestamp() "
            "WHERE operator_id = CAST(:id AS UUID) AND consumed_at IS NULL "
            "AND (CAST(:flow AS TEXT) IS NULL OR flow_hash = :flow)"
        ),
        {"id": operator_id, "flow": flow_hash},
    )


# ── Operator elevation (CP-12e) ─────────────────────────────────────────────


# ── The customers of a person (OPC-ID-9b, task 7018) ────────────────────────
#
# Spec: ``operator_signin_and_record.md`` §11.4.



def _link_sql(person: str, customer: str) -> str:
    """Is the customer given to the person?

    ⚠️ *customer* stays OUTSIDE the sub-select. Inside it, a bare ``organization_id``
    is the column of the link table, and the test is then true for each row. This form
    also reads the links one time: with 300,000 hidden rows of ``control_audit``,
    30 ms against 150 ms for ``EXISTS``.
    """
    return (
        f"{customer} = ANY(ARRAY(SELECT held_link.organization_id "
        f"FROM operator_customer held_link WHERE held_link.operator_id = {person}))"
    )


#: Does the person *op* hold the customer *o*? One text for each reader.
_IN_SCOPE_SQL = f"(op.customer_scope = 'all' OR {_link_sql('op.id', 'o.id')})"


def customers_held_sql(customer: str, held_by: str | None) -> str:
    """🔴 The ONE filter of each list and each total: the rows of the customers of
    *held_by*. Part B of §11.4.

    *customer* is the column with the id of the customer. A NULL there is no customer
    of anybody. None for *held_by* means that no filter binds. Bind ``:held_by``.

    ⚠️ Put it in EACH statement of a list, also in the one that counts. Never filter
    in Python: a page, a count or an order that saw the other rows gives them away.
    """
    return "TRUE" if held_by is None else _link_sql("CAST(:held_by AS UUID)", customer)


#: Own acts that name no customer in the row, and hold the ids of customers in the detail.
_ACTS_THAT_HOLD_CUSTOMERS = ("operator.scope",)


def acts_visible_sql(row: str, held_by: str | None) -> str:
    """Which rows of ``control_audit`` (alias *row*) the person *held_by* reads.

    A row of an own customer, whoever acted. Or the OWN act that names no customer.
    Each other row is hidden, also an own act on a customer outside the scope.

    ⚠️ The own refused row is shown only with the mark ``no_name_read``
    (``main._refused_customer``). With no mark the person typed a name, and the row is
    hidden for a real name and for a free name alike.
    """
    if held_by is None:
        return "TRUE"
    return (
        f"({customers_held_sql(f'{row}.organization_id', held_by)} OR ("
        f"{row}.organization_id IS NULL "
        f"AND {row}.actor = (SELECT me.email FROM operator me WHERE me.id = CAST(:held_by AS UUID)) "
        f"AND COALESCE({row}.actor_kind, 'staff') = 'staff' "
        f"AND {row}.action <> ALL(:hold_customers) "
        f"AND ({row}.action <> 'refused' OR {row}.detail->>'no_name_read' = 'true')))"
    )


def acts_visible_params(held_by: str | None) -> dict[str, Any]:
    """The values of :func:`acts_visible_sql`."""
    if held_by is None:
        return {}
    return {
        "held_by": held_by,
        "hold_customers": list(_ACTS_THAT_HOLD_CUSTOMERS),
    }


def organization_in_scope(
    conn: Connection, *, slug: str, operator_id: str | None
) -> dict[str, Any] | None:
    """The customer of *slug*, and ``in_scope`` for this person. ONE statement, so
    no change can come between the two answers.

    ``None`` for *operator_id* means that no scope binds: the flag is off, or the
    call has the shared key. A person whose row is gone holds nothing.
    """
    if operator_id is None:
        sql = "SELECT id, TRUE AS in_scope FROM organization WHERE slug = :slug"
    else:
        sql = (
            f"SELECT o.id, COALESCE((SELECT {_IN_SCOPE_SQL} FROM operator op "
            "WHERE op.id = CAST(:op AS UUID)), FALSE) AS in_scope "
            "FROM organization o WHERE o.slug = :slug"
        )
    row = conn.execute(text(sql), {"slug": slug, "op": operator_id}).mappings().first()
    return dict(row) if row else None


def operator_customer_scope(conn: Connection, operator_id: str) -> str | None:
    """``all`` or ``assigned``, or ``None`` when no such person exists."""
    return conn.execute(
        text("SELECT customer_scope FROM operator WHERE id = CAST(:id AS UUID)"),
        {"id": operator_id},
    ).scalar()


def operator_customers(conn: Connection, operator_id: str) -> list[dict[str, Any]]:
    """The customers that this person was given, by name. Empty with ``all``."""
    rows = conn.execute(
        text(
            "SELECT o.id, o.slug, o.name FROM operator_customer c "
            "JOIN organization o ON o.id = c.organization_id "
            "WHERE c.operator_id = CAST(:id AS UUID) ORDER BY o.name, o.slug"
        ),
        {"id": operator_id},
    ).mappings()
    return [dict(r) for r in rows]


def lock_customers(conn: Connection, slugs: Collection[str]) -> list[dict[str, Any]]:
    """The customers of *slugs*, held ``FOR SHARE`` until the commit.

    Two holders pass each other. The purge of a customer does not: it takes the
    same row ``FOR NO KEY UPDATE`` before its deletes. ``FOR KEY SHARE`` lets it pass. ⚠️ The order of the id is the
    order of the locks. A slug that a purge took away during the wait is no longer
    in the answer, because Postgres reads the row again after the lock.
    """
    rows = conn.execute(
        text(
            "SELECT id, slug FROM organization WHERE slug = ANY(CAST(:slugs AS text[])) "
            "ORDER BY id FOR SHARE"
        ),
        {"slugs": sorted(slugs)},
    ).mappings()
    return [dict(r) for r in rows]


def operator_set_scope(
    conn: Connection,
    *,
    operator_id: str,
    scope: str,
    organization_ids: Collection[str],
    added_by: str | None,
) -> None:
    """Write the scope and make the links equal to *organization_ids*.

    ⚠️ The caller holds the staff list, the row of the person and each customer.
    A link that stays keeps the person who added it.
    """
    ids = sorted(organization_ids)
    conn.execute(
        text(
            "UPDATE operator SET customer_scope = :scope, updated_at = now() "
            "WHERE id = CAST(:id AS UUID)"
        ),
        {"id": operator_id, "scope": scope},
    )
    conn.execute(
        text(
            "DELETE FROM operator_customer WHERE operator_id = CAST(:id AS UUID) "
            "AND organization_id <> ALL(CAST(:ids AS uuid[]))"
        ),
        {"id": operator_id, "ids": ids},
    )
    conn.execute(
        text(
            "INSERT INTO operator_customer (operator_id, organization_id, added_by) "
            "SELECT CAST(:id AS UUID), o, CAST(:by AS UUID) "
            "FROM unnest(CAST(:ids AS uuid[])) AS o ON CONFLICT DO NOTHING"
        ),
        {"id": operator_id, "ids": ids, "by": added_by},
    )


def operator_set_named_usage(conn: Connection, *, operator_id: str, allowed: bool) -> None:
    """Give or take the right to read the named use of a customer."""
    conn.execute(
        text(
            "UPDATE operator SET named_usage = :allowed, updated_at = now() "
            "WHERE id = CAST(:id AS UUID)"
        ),
        {"id": operator_id, "allowed": allowed},
    )


def operator_named_usage(
    conn: Connection, *, operator_id: str, organization_id: str
) -> dict[str, Any] | None:
    """What ``operators.named_usage_allowed`` judges, in one read."""
    row = conn.execute(
        text(
            f"SELECT op.role, op.status, op.named_usage, {_IN_SCOPE_SQL} AS in_scope "
            "FROM operator op JOIN organization o ON o.id = CAST(:org AS UUID) "
            "WHERE op.id = CAST(:id AS UUID)"
        ),
        {"id": operator_id, "org": organization_id},
    ).mappings().first()
    return dict(row) if row else None


def operator_elevation_open(
    conn: Connection,
    *,
    operator_id: str,
    reason: str,
    reference: str | None,
    expires_at: datetime,
) -> str:
    """Open one elevation window. Returns its id."""
    row = conn.execute(
        text(
            """
            INSERT INTO operator_elevation
                (operator_id, reason, reference, expires_at)
            VALUES (CAST(:op AS UUID), :reason, :ref, :expires)
            RETURNING id
            """
        ),
        {"op": operator_id, "reason": reason, "ref": reference, "expires": expires_at},
    ).first()
    assert row is not None
    return str(row[0])


def operator_elevation_live(conn: Connection, operator_id: str) -> dict[str, Any] | None:
    """The newest window that is neither revoked nor expired, or ``None``.

    ⚠️ The expiry is filtered in SQL with `now()` AND re-checked in
    `operator_elevation.check_window`. That is not redundant: the SQL keeps
    the read cheap, and the Python check is what a reviewer can see, so
    neither one is the only thing standing between a stale row and a purge.
    """
    row = (
        conn.execute(
            text(
                """
            SELECT id, reason, reference, granted_at, expires_at
              FROM operator_elevation
             WHERE operator_id = CAST(:op AS UUID)
               AND revoked_at IS NULL
               AND expires_at > now()
             ORDER BY expires_at DESC
             LIMIT 1
            """
            ),
            {"op": operator_id},
        )
        .mappings()
        .first()
    )
    return dict(row) if row else None


def operator_elevation_close(conn: Connection, operator_id: str) -> int:
    """Close every live window for one operator. Returns how many."""
    result = conn.execute(
        text(
            "UPDATE operator_elevation SET revoked_at = now() "
            "WHERE operator_id = CAST(:op AS UUID) AND revoked_at IS NULL"
        ),
        {"op": operator_id},
    )
    return int(result.rowcount or 0)


# ── CP-12f: reading the audit trail across every company ───────────────────


def activity_page(
    conn: Connection,
    *,
    limit: int,
    cursor_created_at: datetime | None = None,
    cursor_id: str | None = None,
    actor: str | None = None,
    action: str | None = None,
    org_slug: str | None = None,
    held_by: str | None = None,
    target_kind: str | None = None,
    target_id: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> list[dict[str, Any]]:
    """One page of ``control_audit``, newest first, across ALL organizations.

    Spec: ``operator_identity_and_access.md`` §8.1 done-whens 25-26.

    ⚠️ **LEFT JOIN, and it is load-bearing.** ``control_audit.organization_id``
    is NULLABLE and two classes of row rely on that:

    * every ``operator.*`` action — adding a colleague names no company;
    * every row of a PURGED organization, because the column is
      ``ON DELETE SET NULL`` so the history survives the customer (D63, and
      done-when 19).

    An INNER JOIN would compile, pass a casual read, and silently hide exactly
    the rows an investigation needs. ``test_operator_activity.py`` pins both.

    ⚠️ **Ordering: ``(created_at DESC, id DESC)``, a strict TOTAL order.**
    ``created_at`` alone is not unique — one request can write several rows and
    ``now()`` gives them all the transaction-start stamp — so paging on it
    alone would repeat or drop rows at a page boundary. The ``id`` tiebreak is
    what makes the keyset exact. Read :data:`~customer_console.operator_
    activity.CURSOR_IS_EPHEMERAL` before changing this: the ordering carries a
    known and measured limitation (H-7).

    ⚠️ **The uses of the shared key are left out** unless *action* names them
    (:data:`~customer_console.operator_activity.BREAKGLASS_USE`), or
    *target_kind* is ``route``, the kind of their target.
    :func:`breakglass_uses` counts them.

    ⚠️ *held_by* filters BEFORE the limit. So a page is short only at the end, and
    the cursor comes from a row that the person reads.
    """
    rows = (
        conn.execute(
            text(
                f"""
            SELECT a.id,
                   a.actor,
                   a.action,
                   a.detail,
                   a.created_at,
                   a.target_kind,
                   a.target_id,
                   o.slug AS org_slug,
                   o.name AS org_name
              FROM control_audit a
              LEFT JOIN organization o ON o.id = a.organization_id
             WHERE (CAST(:actor AS TEXT) IS NULL OR a.actor = CAST(:actor AS TEXT))
               AND (CAST(:action AS TEXT) IS NULL
                    OR a.action = CAST(:action AS TEXT))
               AND (CAST(:action AS TEXT) IS NOT NULL OR a.action <> :hidden
                    OR CAST(:target_kind AS TEXT) = 'route')
               AND (CAST(:org_slug AS TEXT) IS NULL
                    OR o.slug = CAST(:org_slug AS TEXT))
               AND (CAST(:target_kind AS TEXT) IS NULL
                    OR a.target_kind = CAST(:target_kind AS TEXT))
               AND (CAST(:target_id AS TEXT) IS NULL
                    OR a.target_id = CAST(:target_id AS TEXT))
               AND (CAST(:since AS TIMESTAMPTZ) IS NULL
                    OR a.created_at >= CAST(:since AS TIMESTAMPTZ))
               AND (CAST(:until AS TIMESTAMPTZ) IS NULL
                    OR a.created_at < CAST(:until AS TIMESTAMPTZ))
               AND (CAST(:cursor_ts AS TIMESTAMPTZ) IS NULL
                    OR (a.created_at, a.id)
                       < (CAST(:cursor_ts AS TIMESTAMPTZ),
                          CAST(:cursor_id AS UUID)))
               AND {acts_visible_sql('a', held_by)}
             ORDER BY a.created_at DESC, a.id DESC
             LIMIT :limit
            """
            ),
            {
                "actor": actor,
                "action": action,
                "hidden": BREAKGLASS_USE,
                "org_slug": org_slug,
                "target_kind": target_kind,
                "target_id": target_id,
                "since": since,
                "until": until,
                "cursor_ts": cursor_created_at,
                "cursor_id": cursor_id,
                "limit": limit,
                **acts_visible_params(held_by),
            },
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def last_changes(
    conn: Connection, *, targets: Sequence[tuple[str, str]], held_by: str | None = None
) -> list[dict[str, Any]]:
    """The newest CHANGE of each target, from ``control_audit_target_idx``.

    Spec: ``operator_signin_and_record.md`` §6. A target with no record gives no
    row. Four rows look like a change and are none, so the read passes over them:

    * an act that :data:`~customer_console.operator_activity.STAMP_ACTIONS`
      does not name for that kind: a refusal, a try call, a sign-in;
    * a write that found the same values (``changed`` is false);
    * a revoke that found nothing to revoke (``revoked`` is false or 0);
    * a rename to the same name.

    ⚠️ **The own vendor key of one customer is no change of OUR key.** Both rows
    hold the same target, so only the empty ``organization_id`` tells them apart.

    ⚠️ *held_by* filters INSIDE the read of each target, as in :func:`activity_page`.
    A filter after it would lose the newest row that the person may read.
    """
    if not targets:
        return []
    acts = [(k, a) for k in sorted({k for k, _ in targets}) for a in sorted(STAMP_ACTIONS[k])]
    rows = conn.execute(
        text(
            f"""
            SELECT t.kind AS target_kind, t.id AS target_id,
                   last.actor, last.actor_kind, last.action, last.created_at
              FROM unnest(CAST(:kinds AS TEXT[]), CAST(:ids AS TEXT[])) AS t(kind, id)
             CROSS JOIN LATERAL (
                   SELECT a.actor, a.actor_kind, a.action, a.created_at
                     FROM control_audit a
                    WHERE a.target_kind = t.kind
                      AND a.target_id = t.id
                      AND (t.kind, a.action) IN (
                          SELECT * FROM unnest(CAST(:act_kinds AS TEXT[]),
                                               CAST(:acts AS TEXT[])))
                      AND (t.kind <> 'provider_key' OR a.organization_id IS NULL)
                      AND {acts_visible_sql('a', held_by)}
                      AND COALESCE(a.detail->>'changed', '') <> 'false'
                      AND COALESCE(a.detail->>'revoked', '') NOT IN ('false', '0')
                      AND (a.action <> 'org.rename'
                           OR a.detail->>'name' IS DISTINCT FROM a.detail->>'previous_name')
                    ORDER BY a.created_at DESC, a.id DESC
                    LIMIT 1
                   ) AS last
            """
        ),
        {
            "kinds": [k for k, _ in targets],
            "ids": [i for _, i in targets],
            "act_kinds": [k for k, _ in acts],
            "acts": [a for _, a in acts],
            **acts_visible_params(held_by),
        },
    ).mappings()
    return [dict(r) for r in rows]


def breakglass_uses(conn: Connection, *, days: int) -> int:
    """How many uses of the shared key the last *days* days hold.

    It counts the USE rows only. An act of the shared key writes its own row
    too, and a count of the actor would count that call two times.
    """
    return int(
        conn.execute(
            text(
                "SELECT count(*) FROM control_audit WHERE action = :use "
                "AND created_at > now() - make_interval(days => :days)"
            ),
            {"use": BREAKGLASS_USE, "days": days},
        ).scalar_one()
    )


def activity_actions(conn: Connection, *, held_by: str | None = None) -> list[str]:
    """Every ``action`` value that actually occurs, for a filter control.

    Read from the data rather than from a constant list, because the constant
    would be a second vocabulary to keep in step with the call sites. An action
    nobody has performed does not need a filter entry.
    """
    rows = conn.execute(
        text(
            "SELECT DISTINCT a.action FROM control_audit a "
            f"WHERE {acts_visible_sql('a', held_by)} ORDER BY a.action"
        ),
        acts_visible_params(held_by),
    ).all()
    return [r[0] for r in rows]


# ── CP-10 slice 1: the provider credential write path (H-40) ───────────────


def provider_credential_insert(
    conn: Connection,
    *,
    provider: str,
    secret_enc: str,
    api_base: str | None = None,
    label: str | None = None,
    organization_id: str | None = None,
) -> str:
    """Install one provider credential. **Only the ciphertext is passed here.**

    Spec: ``customer_console.md`` CP-10 slice 1.

    ⚠️ The plaintext never reaches this module. ``router.encrypt_secret`` is
    the one Fernet seam and the route calls it, so a reader of `store.py`
    cannot accidentally write a secret in the clear.

    ⚠️ **INSERT only, and there is deliberately no UPDATE sibling.** The spec
    forbids a mutable credential row, and `provider_keys.check_api_base`
    records the second reason: without an UPDATE path nobody can re-point an
    existing credential at a host they control and read a secret no route
    returns.
    """
    row = conn.execute(
        text(
            """
            INSERT INTO provider_credential
                (provider, organization_id, secret_enc, api_base, label)
            VALUES (:provider, CAST(:org AS uuid), :secret, :api_base, :label)
            RETURNING id
            """
        ),
        {
            "provider": provider,
            "org": organization_id,
            "secret": secret_enc,
            "api_base": api_base,
            "label": label,
        },
    ).first()
    assert row is not None
    return str(row[0])


def provider_credential_list(
    conn: Connection, *, include_revoked: bool = False, held_by: str | None = None
) -> list[dict[str, Any]]:
    """Every credential, as METADATA. **`secret_enc` is not selected.**

    ⚠️ That omission is the fence, and it is structural rather than a habit.
    A caller cannot leak what a query never fetched, so the plaintext cannot
    reach a response through this function however carelessly it is used.
    ``test_provider_keys.py`` asserts the column list at source level.

    With *held_by*, only the own keys of the customers of that person. The accounts
    of the platform name no customer, so they are not in it.
    """
    rows = (
        conn.execute(
            text(
                f"""
            SELECT c.id, c.provider, c.api_base, c.label,
                   c.created_at, c.revoked_at,
                   o.slug AS org_slug
              FROM provider_credential c
              LEFT JOIN organization o ON o.id = c.organization_id
             WHERE (:all_rows OR c.revoked_at IS NULL)
               AND {customers_held_sql('c.organization_id', held_by)}
             ORDER BY c.provider, c.organization_id NULLS FIRST,
                      c.created_at DESC
            """
            ),
            {"all_rows": include_revoked, "held_by": held_by},
        )
        .mappings()
        .all()
    )
    return [dict(r) for r in rows]


def provider_credential_revoke(
    conn: Connection, *, provider: str, organization_id: str | None = None
) -> list[dict[str, Any]]:
    """Revoke the LIVE credential for one provider. Returns the ``id`` and the
    ``label`` of each row that it revoked: one row, or none.

    ⚠️ Sets ``revoked_at`` rather than deleting the row. The spec names this
    as the one permitted mutation on this table, and the partial unique index
    is built for it: a revoked row stops blocking the live slot, so the next
    install succeeds without destroying the record that the old key existed.

    ⚠️ ``organization_id IS NOT DISTINCT FROM`` rather than ``=``. The platform
    account is the NULL row, and ``NULL = NULL`` is NULL, so an ``=`` here
    would silently revoke nothing and answer as though it had.
    """
    return [
        {"id": str(r[0]), "label": r[1]}
        for r in conn.execute(
            text(
                """
                UPDATE provider_credential
                   SET revoked_at = now()
                 WHERE provider = :provider
                   AND organization_id IS NOT DISTINCT FROM CAST(:org AS uuid)
                   AND revoked_at IS NULL
                RETURNING id, label
                """
            ),
            {"provider": provider, "org": organization_id},
        )
    ]


# ── MS-1: the reads that catalog health judges (§6A.18) ─────────────────────


def platform_credential_labels(conn: Connection) -> dict[str, str | None]:
    """The provider string and label of each live PLATFORM credential.

    🔴 **Platform rows only** (``organization_id IS NULL``). A BYOK key is a
    customer's, and the tier chains, the tries and the fix rule read platform
    keys only (§6A.18). The provider string comes back exactly as stored, so
    a key under ``sarvam.ai`` does not count as a key under ``sarvam``.

    ⚠️ ``secret_enc`` is not selected, as in :func:`provider_credential_list`.
    """
    rows = conn.execute(
        text(
            """
            SELECT provider, label
              FROM provider_credential
             WHERE organization_id IS NULL AND revoked_at IS NULL
             ORDER BY provider
            """
        )
    ).all()
    return {str(r[0]): r[1] for r in rows}


def in_force_chains(conn: Connection) -> dict[tuple[str, str], list[str]]:
    """Every ``(tier, task)`` chain in force, its models in rank order.

    The newest set whose ``effective_from`` has passed, as
    ``router.resolve_chain`` reads one chain. A tombstone set (H-178) gives
    no chain. A staged set (a future date) is not in force yet.
    """
    rows = conn.execute(
        text(
            """
            SELECT b.tier, b.task, b.model
              FROM tier_binding b
             WHERE b.model IS NOT NULL
               AND b.effective_from = (
                   SELECT max(x.effective_from) FROM tier_binding x
                    WHERE x.tier = b.tier AND x.task = b.task
                      AND x.effective_from <= statement_timestamp())
             ORDER BY b.tier, b.task, b.rank
            """
        )
    ).all()
    chains: dict[tuple[str, str], list[str]] = {}
    for tier, task, model in rows:
        chains.setdefault((str(tier), str(task)), []).append(str(model))
    return chains


def in_force_chain(conn: Connection, *, tier: str, task: str) -> list[str]:
    """One chain in force, its models in rank order. Empty when none.

    ⚠️ **``statement_timestamp()``, not ``now()``.** A fix reads the chain
    after it waits on the chain lock. ``now()`` is the start of the
    transaction, which is BEFORE the wait. A chain that another writer
    committed during the wait would then not be "in force" yet, and the fix
    would rewrite the old chain over it.
    """
    rows = conn.execute(
        text(
            """
            SELECT model FROM tier_binding
             WHERE tier = :tier AND task = :task AND model IS NOT NULL
               AND effective_from = (
                   SELECT max(effective_from) FROM tier_binding
                    WHERE tier = :tier AND task = :task
                      AND effective_from <= statement_timestamp())
             ORDER BY rank
            """
        ),
        {"tier": tier, "task": task},
    ).all()
    return [str(r[0]) for r in rows]


def capability_rows(conn: Connection) -> dict[tuple[str, str], tuple[str, bool]]:
    """Every ``model_capability`` row: ``(model, task) -> (invocation, streams)``."""
    rows = conn.execute(
        text("SELECT model, task, invocation, streams FROM model_capability")
    ).all()
    return {(str(r[0]), str(r[1])): (str(r[2]), bool(r[3])) for r in rows}


# ── MS-2: connect, adopt, Undo and the H6 fix (§6A.18) ──────────────────────


def byok_credential_counts(conn: Connection) -> dict[str, int]:
    """How many organizations hold a live key of their own, per provider string.

    🔴 The count only, never the organizations. The health list shows it
    beside a fix that drops a step those customers still use (§6A.18,
    "Deferred to MS-2"). ``secret_enc`` is not selected.
    """
    rows = conn.execute(
        text(
            """
            SELECT provider, count(DISTINCT organization_id)
              FROM provider_credential
             WHERE organization_id IS NOT NULL AND revoked_at IS NULL
             GROUP BY provider
            """
        )
    ).all()
    return {str(r[0]): int(r[1]) for r in rows}


def live_credential_id(
    conn: Connection, *, provider: str, organization_id: str | None = None, lock: bool = False
) -> str | None:
    """The id of the live credential for one provider and one scope, or None.

    ``lock`` takes the row lock, so the H6 fix can check that the row it
    read before the key check is still the live one. ``secret_enc`` is not
    selected.
    """
    row = conn.execute(
        text(
            "SELECT id FROM provider_credential "
            "WHERE provider = :provider "
            "  AND organization_id IS NOT DISTINCT FROM CAST(:org AS uuid) "
            "  AND revoked_at IS NULL"
            + (" FOR UPDATE" if lock else "")
        ),
        {"provider": provider, "org": organization_id},
    ).first()
    return None if row is None else str(row[0])


def newest_chain_date(conn: Connection, *, tier: str, task: str) -> datetime | None:
    """The ``effective_from`` of the newest set of one chain, staged ones too.

    Undo compares it with the date the adopt wrote. A later set, in force or
    staged for a future date, means the chain moved, and Undo answers 409.
    """
    return conn.execute(
        text(
            "SELECT max(effective_from) FROM tier_binding "
            "WHERE tier = :tier AND task = :task"
        ),
        {"tier": tier, "task": task},
    ).scalar()


def adopt_wrote_chain(conn: Connection, *, tier: str, task: str, at: datetime) -> bool:
    """Did an adopt write the set of one chain dated *at*? (PR 2818, P3a)

    Adopt's ``catalog.binding`` row carries ``via: adopt`` and the
    ``effective_from`` it wrote (``main._write_chain``, ``audit_date``). No
    other caller writes that date into the row. The match is on the instant,
    as ``timestamptz``, so the zone of the string does not matter. The rows
    are platform rows (``organization_id IS NULL``), because a chain has no
    org.
    """
    row = conn.execute(
        text(
            """
            SELECT 1 FROM control_audit
             WHERE action = 'catalog.binding'
               AND organization_id IS NULL
               AND detail->>'via' = 'adopt'
               AND detail->>'tier' = :tier
               AND detail->>'task' = :task
               -- The CASE casts an adopt row's date only. Postgres may test
               -- the other clauses in any order, and another action may hold
               -- a value that is not a timestamp under this key.
               AND CASE WHEN action = 'catalog.binding' AND detail->>'via' = 'adopt'
                        THEN CAST(detail->>'effective_from' AS timestamptz)
                   END = :at
             LIMIT 1
            """
        ),
        {"tier": tier, "task": task, "at": at},
    ).first()
    return row is not None


def chain_before(conn: Connection, *, tier: str, task: str, before: datetime) -> list[str]:
    """The models of the newest set dated before *before*, in rank order.

    Empty when that set is a tombstone, or when no set came before. Undo
    writes it back as a new set (§6A.5, insert only).
    """
    rows = conn.execute(
        text(
            """
            SELECT model FROM tier_binding
             WHERE tier = :tier AND task = :task AND model IS NOT NULL
               AND effective_from = (
                   SELECT max(effective_from) FROM tier_binding
                    WHERE tier = :tier AND task = :task
                      AND effective_from < :before)
             ORDER BY rank
            """
        ),
        {"tier": tier, "task": task, "before": before},
    ).all()
    return [str(r[0]) for r in rows]


def tiers_of_task(conn: Connection, task: str) -> list[str]:
    """The tiers that ``tier_catalog`` registers for one task, in board order."""
    rows = conn.execute(
        text("SELECT slug FROM tier_catalog WHERE task = :t ORDER BY sort_order, slug"),
        {"t": task},
    ).all()
    return [str(r[0]) for r in rows]


def tier_task(conn: Connection, tier: str) -> str | None:
    """The task ``tier_catalog`` registers for one tier, or None."""
    return conn.execute(
        text("SELECT task FROM tier_catalog WHERE slug = :s"), {"s": tier}
    ).scalar_one_or_none()


def spend_by_provider(
    conn: Connection,
    *,
    days: int = SPEND_WINDOW_DAYS,
    start: datetime | None = None,
    end: datetime | None = None,
) -> list[dict[str, Any]]:
    """What each VENDOR cost us over the window. **Operator-only.**

    🔴 **The other half of the money, and nothing showed it before.** Every
    other spend read in this module answers "what did a CUSTOMER use". This
    answers "what do WE owe", which is the number a margin is only meaningful
    against. `usage_by_org` groups by who consumed. This groups by who invoices
    us.

    ⚠️ **The vendor is the `model` prefix, which is how the Router resolves
    it.** `model.split('/', 1)[0]` is the vendor everywhere in this system
    (CP-4), so the same split answers here. A row whose model carries no slash
    is grouped under its whole name rather than dropped — an unattributed cost
    is still a cost, and hiding it would understate the bill.

    ⚠️ **`measured_usd` is the part a vendor actually STATED** (migration 031).
    The rest is our own arithmetic over `model_profile`, which is only as fresh
    as the last edit to it. Reconciling against an invoice uses the measured
    figure. The total is the estimate.

    ⚠️ **BYOK is excluded, and that is the point.** Those tokens ran on the
    customer's own vendor account (§3.4), so they appear on the customer's bill
    and never on ours. Counting them here would inflate what we owe.

    ⚠️ **A refusal is not a call and a metering fault is not a cost.** Both are
    excluded, for the reason `margin_by_tier` gives.
    """
    return [
        {
            "provider": r.provider,
            "calls": int(r.calls),
            "measured_calls": int(r.measured_calls),
            "cost_usd": Decimal(r.cost_usd),
            "measured_usd": Decimal(r.measured_usd),
        }
        for r in conn.execute(
            text(
                """
                SELECT split_part(u.model, '/', 1) AS provider,
                       COUNT(u.id) AS calls,
                       COUNT(u.id) FILTER (
                           WHERE u.cost_source = 'vendor'
                       ) AS measured_calls,
                       COALESCE(SUM(u.provider_cost_usd), 0) AS cost_usd,
                       COALESCE(SUM(u.provider_cost_usd) FILTER (
                           WHERE u.cost_source = 'vendor'
                       ), 0) AS measured_usd
                FROM usage_event u
                WHERE u.created_at >= COALESCE(CAST(:start AS timestamptz), now() - make_interval(days => :days))
              AND u.created_at < COALESCE(CAST(:end AS timestamptz), 'infinity'::timestamptz)
                  AND u.refusal_reason IS NULL
                  AND u.metering_fault IS NULL
                  AND u.byok_served = false
                  AND u.model IS NOT NULL
                  AND u.model <> ''
                GROUP BY split_part(u.model, '/', 1)
                ORDER BY COALESCE(SUM(u.provider_cost_usd), 0) DESC,
                         split_part(u.model, '/', 1)
                """
            ),
            {"days": days, "start": start, "end": end},
        )
    ]


# ── Provider health (migration 035) ─────────────────────────────────────────
#
# 🔴 Owner request, 2026-09-28: DeepSeek ran dry and all AI failed for two
# days with nobody told. `provider_balance.py` owns the rule and the probes.
# These are its statements, and the only ones that touch the two tables.
#
# ⚠️ **Neither table holds a secret.** `probe_error` takes a string from
# `provider_balance._ERRORS` and nothing else.


def provider_platform_names(conn: Connection) -> list[str]:
    """Every provider with a LIVE PLATFORM credential. Metadata only."""
    return [
        r[0]
        for r in conn.execute(
            text(
                """
                SELECT DISTINCT provider FROM provider_credential
                 WHERE organization_id IS NULL AND revoked_at IS NULL
                 ORDER BY provider
                """
            )
        )
    ]


def provider_health_save_probe(
    conn: Connection,
    *,
    provider: str,
    status: str,
    balance: Decimal | None,
    currency: str | None,
    available: bool | None,
    error: str | None,
    http_status: int | None,
) -> None:
    """Record one probe. A FAILED probe keeps the last good balance.

    ⚠️ Keeping it is the point. A vendor whose balance endpoint times out at
    03:00 still has the balance it had at 02:30, and blanking it would hide a
    low account behind a network blip. `funds_checked_at` says how old it is.

    ⚠️ The columns are `funds_left` / `funds_checked_at`, never `balance`.
    Migration 035 says why: a stored "balance" column is refused by the
    credit fence in `test_customer_console_credits.py`.
    """
    conn.execute(
        text(
            """
            INSERT INTO provider_health AS h (
                provider, funds_left, currency, available, funds_checked_at,
                probe_status, probe_error, probe_http, updated_at)
            VALUES (
                :provider,
                CASE WHEN :status = 'ok' THEN CAST(:funds AS numeric) END,
                CASE WHEN :status = 'ok' THEN CAST(:currency AS text) END,
                CASE WHEN :status = 'ok' THEN CAST(:available AS boolean) END,
                CASE WHEN :status <> 'failed' THEN now() END,
                :status, :error, :http, now())
            ON CONFLICT (provider) DO UPDATE SET
                funds_left = CASE WHEN EXCLUDED.probe_status = 'failed'
                                  THEN h.funds_left ELSE EXCLUDED.funds_left END,
                currency = CASE WHEN EXCLUDED.probe_status = 'failed'
                                THEN h.currency ELSE EXCLUDED.currency END,
                available = CASE WHEN EXCLUDED.probe_status = 'failed'
                                 THEN h.available ELSE EXCLUDED.available END,
                funds_checked_at = CASE WHEN EXCLUDED.probe_status = 'failed'
                                        THEN h.funds_checked_at
                                        ELSE EXCLUDED.funds_checked_at END,
                probe_status = EXCLUDED.probe_status,
                probe_error = EXCLUDED.probe_error,
                probe_http = EXCLUDED.probe_http,
                updated_at = now()
            """
        ),
        {
            "provider": provider,
            "status": status,
            "funds": str(balance) if balance is not None else None,
            "currency": currency,
            "available": available,
            "error": error,
            "http": http_status,
        },
    )


def provider_health_rows(conn: Connection) -> dict[str, dict[str, Any]]:
    """Every `provider_health` row, keyed by provider.

    Read back under the names the rule uses: `balance` and
    `balance_checked_at`. The alias is only a label on a read.
    """
    rows = (
        conn.execute(
            text(
                """
                SELECT provider, funds_left AS balance, currency, available,
                       funds_checked_at AS balance_checked_at,
                       probe_status, probe_error, probe_http, low_threshold,
                       alert_state, alert_changed_at, last_success_at, updated_at
                  FROM provider_health
                """
            )
        )
        .mappings()
        .all()
    )
    return {r["provider"]: dict(r) for r in rows}


def provider_health_note_success(conn: Connection, rows: dict[str, Any]) -> int:
    """Record the latest SERVED call per provider. Never moves time backwards.

    ``GREATEST`` because two workers flush in any order, and an older flush
    landing second must not un-clear an alarm the newer one cleared.
    """
    for provider, at in rows.items():
        conn.execute(
            text(
                """
                INSERT INTO provider_health (provider, last_success_at)
                VALUES (:p, :at)
                ON CONFLICT (provider) DO UPDATE
                   SET last_success_at = GREATEST(
                           provider_health.last_success_at, EXCLUDED.last_success_at)
                """
            ),
            {"p": provider, "at": at},
        )
    return len(rows)


def provider_refusal_insert(conn: Connection, rows: list[dict[str, Any]]) -> int:
    """Append drained refusal counts. Returns rows written."""
    for r in rows:
        conn.execute(
            text(
                """
                INSERT INTO provider_refusal (provider, status, refusals, first_at, last_at)
                VALUES (:provider, :status, :refusals, :first_at, :last_at)
                """
            ),
            r,
        )
    return len(rows)


def provider_refusal_summary(
    conn: Connection, *, hours: int = 24, recent_minutes: int = 60
) -> dict[str, dict[str, Any]]:
    """Per provider: the latest refusal per status, and counts, in the window.

    ``refusals`` counts 401/402/403/429 only. ``server_errors`` counts 5xx,
    which say the vendor is down rather than that OUR account is refusing.
    ``recent_by_status`` counts each status inside ``recent_minutes`` only,
    which is what the rule's repeat threshold for 403 and 429 reads.
    """
    out: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        text(
            """
            SELECT provider, status, SUM(refusals) AS n, MAX(last_at) AS last_at,
                   COALESCE(SUM(refusals) FILTER (
                       WHERE last_at >= now() - make_interval(mins => :recent)
                   ), 0) AS recent
              FROM provider_refusal
             WHERE last_at >= now() - make_interval(hours => :hours)
             GROUP BY provider, status
            """
        ),
        {"hours": hours, "recent": recent_minutes},
    ):
        slot = out.setdefault(
            r.provider,
            {"by_status": {}, "recent_by_status": {}, "refusals": 0, "server_errors": 0,
             "last_status": None, "last_at": None},
        )
        status = int(r.status)
        if status >= 500:
            slot["server_errors"] += int(r.n)
            continue
        slot["by_status"][status] = r.last_at
        slot["recent_by_status"][status] = int(r.recent)
        slot["refusals"] += int(r.n)
        if slot["last_at"] is None or r.last_at > slot["last_at"]:
            slot["last_at"] = r.last_at
            slot["last_status"] = status
    return out


def provider_refusal_prune(conn: Connection, *, days: int = 7) -> int:
    """Drop refusal rows older than any reader looks. Returns rows removed."""
    result = conn.execute(
        text("DELETE FROM provider_refusal WHERE last_at < now() - make_interval(days => :d)"),
        {"d": days},
    )
    return int(result.rowcount or 0)


def provider_health_set_alert(
    conn: Connection, *, provider: str, state: str
) -> tuple[bool, str | None]:
    """Compare-and-set the logged alert state. Returns ``(changed, previous)``.

    🔴 **Once per transition, across every worker.** The row lock makes two
    workers that reach the same new state agree: the first one changes it and
    logs, and the second one finds it already set and logs nothing.
    """
    conn.execute(
        text(
            "INSERT INTO provider_health (provider) VALUES (:p) "
            "ON CONFLICT (provider) DO NOTHING"
        ),
        {"p": provider},
    )
    prev = conn.execute(
        text("SELECT alert_state FROM provider_health WHERE provider = :p FOR UPDATE"),
        {"p": provider},
    ).scalar_one()
    if prev == state:
        return False, prev
    conn.execute(
        text(
            "UPDATE provider_health SET alert_state = :s, alert_changed_at = now() "
            "WHERE provider = :p"
        ),
        {"p": provider, "s": state},
    )
    return True, prev


def act_ticket_insert(conn: Connection, **row: Any) -> str:
    """Keep one new ticket (OPC-ID-6). Its id, which opens nothing."""
    return str(conn.execute(
        text(
            "INSERT INTO operator_ticket (prefix, key_hash, kind, operator_id, "
            "organization_id, act, target, value, label, expires_at) "
            "VALUES (:prefix, :key_hash, :kind, CAST(:operator_id AS UUID), "
            "CAST(:organization_id AS UUID), :act, :target, :value, :label, "
            "now() + :ttl) RETURNING id"
        ),
        row,
    ).scalar_one())


def act_ticket_by_prefix(conn: Connection, prefix: str) -> dict[str, Any] | None:
    """The ticket, and the person behind it as they are NOW.

    It locks the ticket until the commit, so two redeems of one ticket wait for
    each other. It does not lock the person.
    """
    row = conn.execute(
        text(
            "SELECT t.*, o.email AS operator_email, o.role AS operator_role, "
            "o.status AS operator_status, o.setup_opened_at AS operator_setup_opened_at "
            "FROM operator_ticket t "
            "LEFT JOIN operator o ON o.id = t.operator_id "
            "WHERE t.prefix = :p FOR UPDATE OF t"
        ),
        {"p": prefix},
    ).mappings().first()
    return dict(row) if row else None


def hold_organization(conn: Connection, organization_id: str, *, slug: str) -> bool:
    """Keep ``/orgs/purge`` out until this transaction ends. It waits for a purge
    that runs. False when that purge took the slug away."""
    return conn.execute(
        text(
            "SELECT 1 FROM organization WHERE id = CAST(:i AS UUID) AND slug = :s "
            "FOR KEY SHARE"
        ),
        {"i": organization_id, "s": slug},
    ).first() is not None


def act_ticket_use(conn: Connection, ticket_id: str, *, deployment_id: str) -> bool:
    """Use the ticket. False when it was used or closed, or its time is over."""
    return conn.execute(
        text(
            "UPDATE operator_ticket SET redeemed_at = now(), "
            "redeemed_by = CAST(:d AS UUID) WHERE id = CAST(:i AS UUID) "
            "AND redeemed_at IS NULL AND closed_at IS NULL "
            "AND expires_at > clock_timestamp()"
        ),
        {"i": ticket_id, "d": deployment_id},
    ).rowcount == 1


def act_ticket_for_close(
    conn: Connection, ticket_id: str, *, operator_id: str | None
) -> dict[str, Any] | None:
    """The ticket that THIS operator asked for, locked, or ``None``.

    ``None`` for *operator_id* is the shared key, and it closes only a ticket
    of the shared key. The customer comes first: the purge locks the customer
    and then deletes the tickets, so the other order would deadlock.
    """
    conn.execute(
        text(
            "SELECT 1 FROM organization WHERE id = (SELECT organization_id "
            "FROM operator_ticket WHERE id = CAST(:i AS UUID)) FOR KEY SHARE"
        ),
        {"i": ticket_id},
    )
    row = conn.execute(
        text(
            "SELECT * FROM operator_ticket WHERE id = CAST(:i AS UUID) "
            "AND operator_id IS NOT DISTINCT FROM CAST(:o AS UUID) "
            # After that time `act_ticket_sweep` takes the words of the record.
            # The real time, because a wait for the lock can cross that moment.
            "AND (closed_at IS NOT NULL "
            "OR expires_at > clock_timestamp() - interval '1 day') FOR UPDATE"
        ),
        {"i": ticket_id, "o": operator_id},
    ).mappings().first()
    return dict(row) if row else None


def act_ticket_close(conn: Connection, ticket_id: str, *, result: str) -> None:
    """Keep what came of the act. The caller holds the lock of the row.

    The address and the words that a person typed go. No redeem reads them after
    this, and the record holds the words with each API key taken out.
    """
    conn.execute(
        text(
            "UPDATE operator_ticket SET closed_at = now(), result = :r, "
            "target = '', value = '', label = '' WHERE id = CAST(:i AS UUID)"
        ),
        {"i": ticket_id, "r": result},
    )


def act_ticket_sweep(conn: Connection) -> None:
    """Take the address and the typed words out of a ticket that nobody closed.

    The Console has no scheduler, so each ask does it, one day after the expiry.
    It skips a locked row, so an ask never waits for another act.
    """
    conn.execute(text(
        # MATERIALIZED, as in `operator_signin_sweep`: the limit holds for the statement.
        "WITH old AS MATERIALIZED (SELECT id FROM operator_ticket "
        "WHERE expires_at <= now() - interval '1 day' "
        "AND (target <> '' OR value <> '' OR label <> '') LIMIT 200 FOR UPDATE SKIP LOCKED) "
        "UPDATE operator_ticket t SET target = '', value = '', label = '' "
        "FROM old WHERE t.id = old.id"
    ))


def organization_placed_here(
    conn: Connection, *, slug: str, deployment_id: str
) -> str | None:
    """The id of the organization, when it is placed on this deployment."""
    found = conn.execute(
        text(
            "SELECT o.id FROM organization o "
            "JOIN org_placement p ON p.organization_id = o.id "
            "WHERE o.slug = :s AND p.deployment_id = CAST(:d AS UUID)"
        ),
        {"s": slug, "d": deployment_id},
    ).scalar_one_or_none()
    return None if found is None else str(found)
