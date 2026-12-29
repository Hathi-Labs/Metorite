"""The clean start: put a customer on a free trial with a given balance.

Spec: ``operator_console_money.md`` §3a (OPC-8, task 7048).

🔴 **This is the only way from ``active`` back to ``trial``.** The graph of
:mod:`customer_console.lifecycle` still has no such edge, so ``POST
/orgs/lifecycle`` refuses it. A trial gives AI for free, so the move belongs to
one act with a reason, a preview and a record.

⚠️ **It deletes nothing.** Usage rows, ledger rows, draws, seats, people and keys
stay. It writes one ledger row, closes the old lots and opens one free lot.

Each function takes the caller's transaction, one for each customer.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from datetime import time as day_time
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console import store
from customer_console.audit import Actor, changes, write_audit
from customer_console.credits import (
    LEDGER_REASON_ADJUSTMENT,
    LEDGER_REASON_HOLD,
    LEDGER_REASON_RELEASE,
)

__all__ = ["ACTION", "FROM_STATES", "clean_start", "india_midnight", "trial_end"]

#: The ``control_audit`` action. Its ``run`` field is what makes a second run of
#: the same list change nothing.
ACTION = "org.clean_start"

#: The states that the act takes. ``suspended`` needs its own tick, because the
#: act gives AI back to that customer.
FROM_STATES = frozenset({"trial", "active", "past_due"})

_TZ = ZoneInfo(store.RANGE_TZ)


def india_midnight(day: date) -> datetime:
    """00:00 in India of *day*. The column takes no other time."""
    return datetime.combine(day, day_time.min, tzinfo=_TZ)


def trial_end(day: date) -> datetime:
    """The last second of *day* in India, so the trial holds that whole day."""
    return india_midnight(day + timedelta(days=1)) - timedelta(seconds=1)


_STATE = """
    SELECT o.status, o.counts_from,
           s.status AS subscription_status, s.trial_ends_at, s.provider,
           s.current_period_start, s.current_period_end,
           EXISTS (SELECT 1 FROM payment_order p
                   WHERE p.organization_id = o.id AND p.status = 'captured'
                     AND p.provider = 'razorpay') AS paid_online
    FROM organization o
    LEFT JOIN org_subscription s ON s.organization_id = o.id
    WHERE o.id = CAST(:org AS uuid)
"""


def _state(conn: Connection, org_id: str) -> dict[str, Any]:
    return dict(conn.execute(text(_STATE), {"org": org_id}).mappings().one())


def _held(conn: Connection, org_id: str) -> Decimal:
    """The credits that open holds reserve now, as a positive number."""
    return Decimal(
        conn.execute(
            text(
                """
                SELECT COALESCE(-SUM(h.delta), 0) FROM credit_ledger h
                WHERE h.organization_id = CAST(:org AS uuid) AND h.reason = :hold
                  AND NOT EXISTS (
                      SELECT 1 FROM credit_ledger r
                      WHERE r.organization_id = h.organization_id
                        AND r.ref = h.ref AND r.reason = :release)
                """
            ),
            {"org": org_id, "hold": LEDGER_REASON_HOLD, "release": LEDGER_REASON_RELEASE},
        ).scalar_one()
    )


def _balance(conn: Connection, org_id: str) -> Decimal:
    """The credits of the customer, with each open hold given back.

    ⚠️ A hold is not spent. A balance that counted it would grow past the target
    when the call ends and gives the hold back.
    """
    total = sum(store.credit_deltas(conn, org_id=org_id), Decimal(0))
    return total + _held(conn, org_id)


def _lots_left(conn: Connection, org_id: str) -> Decimal:
    return sum(
        (Decimal(lot.remaining) for lot in store.open_lots(conn, org_id=org_id)), Decimal(0)
    )


def _skip(state: dict[str, Any], *, include_suspended: bool, include_paid: bool) -> str | None:
    """Why this customer is left alone, as a closed word, or None."""
    if state["status"] == "suspended":
        if not include_suspended:
            return "suspended"
    elif state["status"] not in FROM_STATES:
        return "closed"
    # A captured online payment is real money. Nobody loses a plan that they
    # paid for because their name was on a list.
    if (state["paid_online"] or state["provider"] == "razorpay") and not include_paid:
        return "paid_online"
    return None


def _seen(state: dict[str, Any], balance: Decimal, lots: Decimal) -> dict[str, Any]:
    """The fields of the two sides, for the table and for the record."""
    return {
        "status": state["status"],
        "subscription_status": state["subscription_status"],
        "trial_ends_at": state["trial_ends_at"],
        "provider": state["provider"],
        "current_period_end": state["current_period_end"],
        "counts_from": state["counts_from"],
        "balance": balance,
        "lots_left": lots,
    }


def clean_start(
    conn: Connection,
    *,
    org_id: str,
    run: str,
    credits: Decimal,
    trial_ends_on: date,
    counts_from: date,
    reason: str,
    include_suspended: bool = False,
    include_paid: bool = False,
    dry_run: bool = True,
    actor: Actor,
) -> dict[str, Any]:
    """Start one customer again, or say what that would do.

    Returns ``{"outcome", "why", "before", "after"}``. ``outcome`` is ``would_change``,
    ``changed``, ``already_done`` or ``skipped``.

    🔴 **The locks come first, in the order that the other writers use.** The
    activation lock orders this act with a grant and a manual payment. The orders
    come next, because ``payments.fulfil`` locks its order first. Without them a
    capture and this act wait for each other. A capture that is open now ends
    first, and then this act sees the payment. The row
    lock on the organization then waits for each open charge, because a usage
    row names its organization by a foreign key. So the balance, the lots and
    the draws are of one moment. A dry run takes no lock and writes nothing.
    """
    if not dry_run:
        store.lock_org_activation(conn, org_id=org_id)
        conn.execute(
            text(
                "SELECT id FROM payment_order WHERE organization_id = CAST(:org AS uuid) "
                "ORDER BY id FOR UPDATE"
            ),
            {"org": org_id},
        ).all()
        store.locked_balance(conn, org_id=org_id)

    state = _state(conn, org_id)
    before = _seen(state, _balance(conn, org_id), _lots_left(conn, org_id))

    done = conn.execute(
        text(
            "SELECT 1 FROM control_audit WHERE organization_id = CAST(:org AS uuid) "
            "AND action = :action AND detail->>'run' = :run LIMIT 1"
        ),
        {"org": org_id, "action": ACTION, "run": run},
    ).first()
    if done is not None:
        return {"outcome": "already_done", "why": None, "before": before, "after": before}
    why = _skip(state, include_suspended=include_suspended, include_paid=include_paid)
    if why is not None:
        return {"outcome": "skipped", "why": why, "before": before, "after": before}

    if dry_run:
        after = {
            "status": "trial",
            "subscription_status": "trial",
            "trial_ends_at": trial_end(trial_ends_on),
            "provider": None,
            "current_period_end": None,
            "counts_from": india_midnight(counts_from),
            "balance": credits,
            "lots_left": credits,
        }
        return {"outcome": "would_change", "why": None, "before": before, "after": after}

    conn.execute(
        text(
            "UPDATE organization SET status = 'trial', counts_from = :start, "
            "updated_at = now() WHERE id = CAST(:org AS uuid)"
        ),
        {"org": org_id, "start": india_midnight(counts_from)},
    )
    # The paid period goes, so no Renews date and no seat money stay. An upsert,
    # because an old customer can have no subscription row.
    conn.execute(
        text(
            """
            INSERT INTO org_subscription (organization_id, status, trial_ends_at)
            VALUES (CAST(:org AS uuid), 'trial', :ends)
            ON CONFLICT (organization_id) DO UPDATE SET
                status = 'trial', trial_ends_at = EXCLUDED.trial_ends_at,
                current_period_start = NULL, current_period_end = NULL,
                provider = NULL, provider_customer_id = NULL,
                provider_subscription_id = NULL, updated_at = now()
            """
        ),
        {"org": org_id, "ends": trial_end(trial_ends_on)},
    )
    store.restart_credits(
        conn,
        org_id=org_id,
        credits=credits,
        delta=credits - before["balance"],
        reason=LEDGER_REASON_ADJUSTMENT,
        ref=f"clean-start:{run}",
    )
    after = _seen(_state(conn, org_id), _balance(conn, org_id), _lots_left(conn, org_id))
    write_audit(
        conn,
        org_id,
        ACTION,
        {"run": run, "reason": reason, **changes(before, after)},
        actor=actor,
        target_kind="org",
        target_id=org_id,
    )
    return {"outcome": "changed", "why": None, "before": before, "after": after}
