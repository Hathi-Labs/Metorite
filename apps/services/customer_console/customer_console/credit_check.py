"""Do the credit numbers of each customer agree? Read-only (task 7139).

Spec: ``operator_console_money.md`` §3c.

Four numbers say what a customer used and has: the usage rows (the usage page,
"We charged" and the customer's own page), the ledger (the balance), the lots
(paid or free) and the draws. One write makes them all, so a difference is a
defect. This module finds it, and it repairs nothing.

* ``charges``: a served call and its ledger row must hold the same credits, in
  both directions. The two share the ID of the request.
* ``lots``: the balance without the open holds must be what the lots still
  hold, less the credits that no lot covered. It counts from the last clean
  start, because that act closes the old lots.
* ``holds``: no reserve may be older than :data:`STALE_HOLD_MINUTES`.

⚠️ One SQL statement, so each number is of the same moment.

⚠️ A charge that waited for a clean start carries a time before it. Its draw is
then left out, and ``lots`` can show that one charge as a difference.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console.clean_start import ACTION as CLEAN_START
from customer_console.store import SANDBOX_REF_PATTERN

#: The sweeper gives a hold back after 30 minutes, and it runs each 10 minutes.
#: A sandbox step can run for an hour, so its hold lives longer.
STALE_HOLD_MINUTES = 45
STALE_SANDBOX_HOLD_MINUTES = 120

#: The check reads two full tables, so a slow one stops and never piles up.
CHECK_TIMEOUT = "20s"

#: The ledger holds 4 places, so a smaller difference is only rounding.
TOLERANCE = Decimal("0.0001")

_SQL = """
WITH started AS (
    SELECT organization_id AS org, max(created_at) AS at
    FROM control_audit WHERE action = :clean_start GROUP BY 1
),
charge AS (
    SELECT COALESCE(u.organization_id, l.organization_id) AS org,
           count(*) AS calls,
           sum(COALESCE(u.billed_credits, 0) + COALESCE(l.delta, 0)) AS diff
    FROM (SELECT * FROM usage_event WHERE billed_credits <> 0) u
    FULL JOIN (SELECT * FROM credit_ledger WHERE reason = 'usage') l
      ON l.organization_id = u.organization_id AND l.ref = u.request_id
    WHERE abs(COALESCE(u.billed_credits, 0) + COALESCE(l.delta, 0)) > :tolerance
    GROUP BY 1
),
ledger AS (
    SELECT l.organization_id AS org,
           sum(l.delta) AS balance,
           COALESCE(sum(l.delta) FILTER (WHERE l.reason IN ('hold', 'release')), 0) AS held,
           -- A correction downward. It closes no lot.
           COALESCE(sum(l.delta) FILTER (
               WHERE l.delta < 0 AND l.reason NOT IN ('hold', 'release', 'usage')
                 AND l.created_at > COALESCE(s.at, '-infinity')), 0) AS taken
    FROM credit_ledger l LEFT JOIN started s ON s.org = l.organization_id
    GROUP BY 1
),
lots AS (
    SELECT organization_id AS org, sum(credits - credits_used - credits_retired) AS remaining
    FROM credit_lot GROUP BY 1
),
uncovered AS (
    SELECT d.organization_id AS org, sum(d.credits) AS credits
    FROM credit_draw d LEFT JOIN started s ON s.org = d.organization_id
    WHERE d.lot_id IS NULL AND d.created_at > COALESCE(s.at, '-infinity')
    GROUP BY 1
),
stale AS (
    SELECT h.organization_id AS org, count(*) AS holds, -sum(h.delta) AS credits
    FROM credit_ledger h
    WHERE h.reason = 'hold'
      AND h.created_at < now() - make_interval(mins =>
          CASE WHEN h.ref ~ :sbx_ref THEN :sbx_stale ELSE :stale END)
      AND NOT EXISTS (
          SELECT 1 FROM credit_ledger r
          WHERE r.organization_id = h.organization_id
            AND r.reason = 'release' AND r.ref = h.ref)
    GROUP BY 1
)
SELECT o.slug,
       COALESCE(l.balance, 0) - COALESCE(l.held, 0) AS balance,
       COALESCE(c.calls, 0) AS charge_calls,
       COALESCE(c.diff, 0) AS charge_diff,
       (COALESCE(l.balance, 0) - COALESCE(l.held, 0))
         - (COALESCE(t.remaining, 0) - COALESCE(n.credits, 0) + COALESCE(l.taken, 0)) AS lot_diff,
       COALESCE(h.holds, 0) AS stale_holds,
       COALESCE(h.credits, 0) AS stale_credits
FROM organization o
LEFT JOIN ledger l ON l.org = o.id
LEFT JOIN charge c ON c.org = o.id
LEFT JOIN lots t ON t.org = o.id
LEFT JOIN uncovered n ON n.org = o.id
LEFT JOIN stale h ON h.org = o.id
ORDER BY o.slug
"""


def check_credits(conn: Connection) -> dict[str, Any]:
    """Each customer whose numbers do not agree. Empty ``differences`` is good."""
    conn.execute(text(f"SET LOCAL statement_timeout = '{CHECK_TIMEOUT}'"))
    rows = conn.execute(
        text(_SQL),
        {"clean_start": CLEAN_START, "tolerance": TOLERANCE, "stale": STALE_HOLD_MINUTES,
         "sbx_ref": SANDBOX_REF_PATTERN, "sbx_stale": STALE_SANDBOX_HOLD_MINUTES},
    ).all()
    found = []
    for r in rows:
        problems = []
        if r.charge_calls:
            problems.append({"check": "charges", "calls": int(r.charge_calls),
                             "credits": str(r.charge_diff)})
        if abs(Decimal(r.lot_diff)) > TOLERANCE:
            problems.append({"check": "lots", "credits": str(r.lot_diff)})
        if r.stale_holds:
            problems.append({"check": "holds", "calls": int(r.stale_holds),
                             "credits": str(r.stale_credits)})
        if problems:
            found.append({"slug": r.slug, "balance": str(r.balance), "problems": problems})
    return {"customers": len(rows), "differences": found}
