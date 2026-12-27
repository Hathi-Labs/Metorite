#!/usr/bin/env python3
"""Fill the bits of each old mail vector (Metorite task 6214).

Spec: ``project-docs/specs/find_engine.md`` §3.2, "The bits table". The
migration that adds ``email_embedding_bits`` also adds a trigger that fills it
for each new or changed vector. A vector from before that migration has no row
until this script makes it. The read behind ``MAIL_SEARCH_BITS_ORGS`` finds no
mail that has no row, so run this script to ``missing=0`` before a flip.

For each organization it takes one mailbox at a time, in batches. Each batch is
one short transaction through ``tenant_session(org)``, so row level security
binds it. It calls no model, because the bits come from the stored vector. A
run skips a vector that another session writes at that moment, so read the
count after it. A second run writes 0 rows. A stopped run keeps its batches.

    uv run python scripts/backfill_email_embedding_bits.py --count --all
    uv run python scripts/backfill_email_embedding_bits.py --org <uuid>
    uv run python scripts/backfill_email_embedding_bits.py --all --batch 500 --pause 0.5

``--count`` (or ``--estimate``) prints ``vectors`` and ``missing`` of each
organization, and writes nothing. ``missing`` counts each vector that the
organization can read, also one whose mailbox the run cannot find.

Run it on the box with ``DATABASE_URL`` of the tenant database. It prints
counts only, never a row. Report the counts in the same message as the run
(CLAUDE.md §3a rule 2). Fence: ``tests/unit/test_email_embedding_bits_r8.py``.
"""
from __future__ import annotations

import argparse
import asyncio
import sys

DEFAULT_BATCH = 1000

_NO_ID = "00000000-0000-0000-0000-000000000000"

#: One batch, in the order of the key. The row takes the organization of the
#: mailbox, as the trigger does. The lock holds each vector against a delete
#: until the commit, so the foreign key cannot fail. ``SKIP LOCKED`` leaves out
#: a vector that an embed writes now: its trigger writes that row. So a batch
#: never waits for an embed, and the two cannot deadlock. ``ON CONFLICT DO
#: NOTHING`` keeps the row of the trigger, which is never older.
_FILL_SQL = """
WITH todo AS (
    SELECT ee.message_id, ee.account_id, ee.embedding
      FROM email_embeddings ee
     WHERE ee.account_id = CAST(:aid AS uuid)
       AND ee.message_id > CAST(:last AS uuid)
       AND NOT EXISTS (SELECT 1 FROM email_embedding_bits b
                        WHERE b.message_id = ee.message_id)
     ORDER BY ee.message_id
     LIMIT :n
       FOR NO KEY UPDATE OF ee SKIP LOCKED
), filled AS (
    INSERT INTO email_embedding_bits (message_id, account_id, organization_id, bits)
    SELECT t.message_id, t.account_id, a.organization_id,
           binary_quantize(t.embedding)::bit(1536)
      FROM todo t
      JOIN email_accounts a ON a.id = t.account_id
     WHERE a.organization_id IS NOT NULL
    ON CONFLICT (message_id) DO NOTHING
    RETURNING message_id
)
SELECT (SELECT count(*) FROM todo) AS seen,
       (SELECT count(*) FROM filled) AS filled,
       (SELECT message_id FROM todo ORDER BY message_id DESC LIMIT 1) AS last
"""

_COUNT_SQL = """
SELECT count(*) AS vectors,
       count(*) FILTER (WHERE b.message_id IS NULL) AS missing
  FROM email_embeddings ee
  LEFT JOIN email_embedding_bits b ON b.message_id = ee.message_id
"""


def _orgs(all_orgs: bool, orgs: list[str]) -> list[str]:
    from acb_graph import get_session
    from sqlalchemy import text

    if orgs or not all_orgs:
        return orgs
    with get_session() as s:
        rows = s.execute(text("SELECT id FROM organization ORDER BY created_at")).fetchall()
    return [str(r[0]) for r in rows]


async def _account_ids(org: str) -> list[str]:
    from gateway.db import tenant_session
    from sqlalchemy import text

    async with tenant_session(org) as db:
        rows = (await db.execute(text(
            "SELECT id FROM email_accounts ORDER BY created_at, id"))).fetchall()
    return [str(r.id) for r in rows]


async def _count(orgs: list[str]) -> dict[str, int]:
    from gateway.db import tenant_session
    from sqlalchemy import text

    total = {"vectors": 0, "missing": 0}
    for org in orgs:
        async with tenant_session(org) as db:
            row = (await db.execute(text(_COUNT_SQL))).one()
        print(f"{org}: vectors={row.vectors} missing={row.missing}", flush=True)
        total["vectors"] += row.vectors
        total["missing"] += row.missing
    return total


async def _run(orgs: list[str], batch: int, pause_s: float) -> dict[str, int]:
    from gateway.db import tenant_session
    from sqlalchemy import text

    total = {"batches": 0, "filled": 0}
    for org in orgs:
        got = {"batches": 0, "filled": 0}
        for acct in await _account_ids(org):
            last = _NO_ID
            while True:
                async with tenant_session(org) as db:
                    row = (await db.execute(
                        text(_FILL_SQL), {"aid": acct, "last": last, "n": batch})).one()
                if not row.seen:
                    break
                last = str(row.last)
                got["batches"] += 1
                got["filled"] += row.filled
                if pause_s > 0:
                    await asyncio.sleep(pause_s)
        print(f"{org}: " + " ".join(f"{k}={v}" for k, v in got.items()), flush=True)
        for k, v in got.items():
            total[k] += v
    return total


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--org", action="append", default=[], help="an organization id (repeat)")
    ap.add_argument("--all", action="store_true", help="every organization")
    ap.add_argument("--batch", type=int, default=DEFAULT_BATCH,
                    help="vectors in one transaction")
    ap.add_argument("--pause", type=float, default=0.2, help="seconds between batches")
    ap.add_argument("--count", "--estimate", action="store_true", dest="count",
                    help="print the vectors and the missing rows. Writes nothing")
    args = ap.parse_args(argv)
    if args.batch < 1:
        print("--batch must be 1 or more.")
        return 2
    orgs = _orgs(args.all, args.org)
    if not orgs:
        print("Pass --org <uuid> (repeat it for more orgs) or --all.")
        return 2
    got = asyncio.run(_count(orgs) if args.count else _run(orgs, args.batch, args.pause))
    print("total: " + " ".join(f"{k}={v}" for k, v in got.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
