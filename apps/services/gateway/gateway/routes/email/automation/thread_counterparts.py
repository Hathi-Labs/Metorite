"""The counterpart of each mail thread, and its customer (WS-MIQ MIQ-9a).

Spec: ``project-docs/specs/mail_intelligence.md`` §6.2. Migration 797.

This module is the one writer of ``email_thread_counterparts``: one row for
each thread of a mailbox, with the CRM company that the thread is about. The
resolve itself is ``kb_entities.graph.THREAD_COUNTERPARTS_SQL``, because only
``graph.py`` reads the graph. This module gives that statement the member's
side, and it writes what the statement answers.

**The job.** :data:`KIND` runs on the shared queue, one job for each mailbox
and UTC night. :func:`seed` enqueues it from :data:`HOUR_UTC`, after the sweep
of the graph (20:00) and the pass of KG-20 (21:00). It is a full reconcile in
ONE statement: it writes only the rows that differ, and it deletes the row of
a thread that is gone. So a new edge, a removed edge, a CRM merge and a
re-thread need no event hook, and a second pass changes nothing.

**The member's side.** The self set is ``identity.resolve_self``, and the
domains are the mailbox's own work domain and ``org_domains``. ⚠️ A free-mail
domain is never a domain of the organization here, although
``identity.sender_scope`` counts it: a member with a gmail.com mailbox would
else lose each customer who writes from gmail.com.

⚠️ **The rows are as private as the mail.** Row level security binds the
organization only. A read of this table needs ``mailbox_predicate``, and it
shows the name of a company only through ``visibility.open_refs``. The one reader
is ``automation/insights.py`` (MIQ-9b). This module
makes no entity: an entity that only mail made tells other members that the
mail exists (KG-31b).

⚠️ A log line and ``jobs.last_error`` hold counts and error classes only
(R-MIQ-7). The text of a SQL error can hold a bound address, so an error of a
run becomes :class:`ResolveFailed`.

Dark: ``EMAIL_THREAD_COUNTERPARTS_ORGS``. With the org off, the seed hook and
the job run no statement. Fences:
``tests/unit/test_mail_counterpart_link_r8.py`` and
``tests/unit/test_mail_intel_privacy_r8.py`` (R8).
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from acb_common.email_thread_counterparts_flag import email_thread_counterparts_on
from gateway.db import current_tenant
from gateway.jobs import queue, worker
from gateway.kb_entities.graph import THREAD_COUNTERPARTS_SQL
from gateway.routes.email.automation.identity import resolve_org_domains, resolve_self
from gateway.routes.email.core import _log, _tenant_session
from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS, work_domain
from sqlalchemy import text

__all__ = [
    "HOUR_UTC",
    "KIND",
    "OUTCOMES",
    "ResolveFailed",
    "Result",
    "measure",
    "reconcile",
    "register_jobs",
    "seed",
    "share",
]

KIND = "email.thread_counterparts"
#: The UTC hour from which :func:`seed` enqueues the jobs of the night: after
#: ``graph.SWEEP_HOUR_UTC`` and ``graph_connections.CONNECTION_HOUR_UTC``.
HOUR_UTC = 22

#: Each ``outcome`` of a row. The first three name a company.
OUTCOMES = ("contact", "domain", "connection", "ambiguous", "none", "internal")
LINKED = OUTCOMES[:3]


class ResolveFailed(Exception):
    """A run that failed. Its text is an error class, never the text of an
    error, so ``jobs.last_error`` holds no address."""


@dataclass
class Result:
    """What one pass over one mailbox did. Counts only."""

    #: The threads of today, by outcome.
    outcomes: dict[str, int] = field(default_factory=dict)
    written: int = 0
    deleted: int = 0

    @property
    def changes(self) -> int:
        return self.written + self.deleted


def share(outcomes: Mapping[str, int]) -> float | None:
    """The linked threads divided by the threads that are not internal, or
    None when each thread is internal (§6.2)."""
    outside = sum(n for k, n in outcomes.items() if k != "internal")
    return sum(outcomes.get(k, 0) for k in LINKED) / outside if outside else None


# ── The SQL ─────────────────────────────────────────────────────────────────

_MAILBOXES_SQL = text("SELECT id::text AS id FROM email_accounts ORDER BY created_at, id")

#: ⚠️ Keep it. Postgres multiplies the odds of the org by the odds of the
#: mailbox, so it can expect one mail where 56,000 are. It then joins two
#: lists of 35,000 threads row by row, and the run took more than 200 s with
#: no statistics. With hash joins it takes about 3 s, with or without them.
#: ``jit`` off: the first setting adds a huge number to the cost of the plan, so
#: Postgres would compile the whole statement. That took 3.3 s for a mailbox of
#: 30 mails, and the statement itself takes 2 ms (task 5747).
#: LOCAL: both settings end with the transaction.
_PLAN_SQL = text(
    "SELECT set_config('enable_nestloop', 'off', true), set_config('jit', 'off', true)")

_COUNT_SQL = text(
    f"SELECT w.outcome, count(*) AS n FROM ({THREAD_COUNTERPARTS_SQL}) AS w "
    "GROUP BY w.outcome")

_VALUES = "basis_message_id, counterpart_company_id, counterpart_key, outcome"


def _values(alias: str) -> str:
    return ", ".join(f"{alias}.{c}" for c in _VALUES.split(", "))


#: One pass. ``want`` is the answer of today. ``gone`` and ``put`` see the same
#: snapshot, and no thread is in both. ``put`` leaves out each row that is right
#: already, so a pass with no change writes and locks no row.
_RECONCILE_SQL = text(
    f"WITH want AS MATERIALIZED ({THREAD_COUNTERPARTS_SQL}), gone AS ("
    "DELETE FROM email_thread_counterparts t WHERE t.organization_id = CAST(:org AS uuid) "
    "AND t.account_id = CAST(:aid AS uuid) AND NOT EXISTS ("
    "SELECT 1 FROM want w WHERE w.thread_key = t.thread_key) RETURNING 1"
    "), put AS ("
    f"INSERT INTO email_thread_counterparts (organization_id, account_id, thread_key, {_VALUES}) "
    f"SELECT CAST(:org AS uuid), CAST(:aid AS uuid), w.thread_key, {_values('w')} FROM want w "
    "LEFT JOIN email_thread_counterparts t ON t.account_id = CAST(:aid AS uuid) "
    "AND t.organization_id = CAST(:org AS uuid) AND t.thread_key = w.thread_key "
    f"WHERE t.id IS NULL OR ({_values('t')}) IS DISTINCT FROM ({_values('w')}) "
    "ON CONFLICT (account_id, thread_key) DO UPDATE SET "
    + ", ".join(f"{c} = EXCLUDED.{c}" for c in _VALUES.split(", "))
    + ", resolved_at = now() RETURNING 1) "
    "SELECT w.outcome, count(*) AS n, (SELECT count(*) FROM put) AS written, "
    "(SELECT count(*) FROM gone) AS deleted FROM want w GROUP BY w.outcome "
    # A mailbox with no thread still answers the counts.
    "UNION ALL SELECT NULL, 0, (SELECT count(*) FROM put), (SELECT count(*) FROM gone)")


async def _params(db: Any, org: str, account_id: str) -> dict[str, Any] | None:
    """The binds of the resolve, or None when the mailbox is not visible."""
    me = await resolve_self(db, account_id)
    if not me.address:
        return None
    await db.execute(_PLAN_SQL)
    own = {*await resolve_org_domains(db, account_id), work_domain(me.address) or ""}
    return {"org": org, "aid": account_id, "self": sorted(me.self_addresses),
            "own": sorted(own - CONSUMER_DOMAINS - {""})}


async def measure(db: Any, org: str, account_id: str) -> dict[str, int]:
    """The threads of one mailbox by outcome. It writes nothing. *db* is a
    session bound to *org*. ``scripts/mail_counterpart_share.py`` calls it."""
    params = await _params(db, org, account_id)
    if params is None:
        return {}
    return {r.outcome: int(r.n) for r in (await db.execute(_COUNT_SQL, params)).fetchall()}


async def reconcile(db: Any, org: str, account_id: str) -> Result:
    """Bring the rows of one mailbox to the match of today. *db* is a session
    bound to *org*."""
    params = await _params(db, org, account_id)
    if params is None:
        return Result()
    rows = (await db.execute(_RECONCILE_SQL, params)).fetchall()
    return Result(outcomes={r.outcome: int(r.n) for r in rows if r.outcome is not None},
                  written=int(rows[0].written), deleted=int(rows[0].deleted))


# ── The job ─────────────────────────────────────────────────────────────────

#: The day that :func:`seed` last enqueued for each org.
_SEEDED_DAY: dict[str, str] = {}


async def counterparts_job(db: Any, payload: dict[str, Any]) -> None:
    """The ``session`` handler of :data:`KIND`. The worker binds the org. With
    the org off the switch, it runs no statement."""
    org = current_tenant()
    if not email_thread_counterparts_on(org):
        return
    account_id = str(payload.get("account_id") or "")
    if not account_id:
        return
    try:
        got = await reconcile(db, str(org), account_id)
    except Exception as exc:
        raise ResolveFailed(type(exc).__name__) from None
    _log.info("email.thread_counterparts.done", written=got.written, deleted=got.deleted,
              **{k: got.outcomes.get(k, 0) for k in OUTCOMES})


async def seed(org: str, now: datetime) -> None:
    """The ``worker.seed_hooks`` hook: one job for each mailbox and UTC night."""
    if not email_thread_counterparts_on(org):
        return
    at = now.astimezone(UTC)
    if at.hour < HOUR_UTC:
        return
    day = at.date().isoformat()
    if _SEEDED_DAY.get(org) == day:
        return
    async with _tenant_session(org) as db:
        for box in (await db.execute(_MAILBOXES_SQL)).fetchall():
            key = f"thread_counterparts:{box.id}:{day}"
            # The dedupe key holds a live job only. A restart empties
            # _SEEDED_DAY, so a job of this day in any state stops a second.
            if not await queue.seen_key(db, KIND, key):
                await queue.enqueue(db, KIND, {"account_id": box.id}, dedupe_key=key, now=now)
    _SEEDED_DAY[org] = day


def register_jobs(*, replace: bool = False) -> None:
    """Register the kind and the seed hook. Safe to call twice."""
    worker.register(KIND, counterparts_job, replace=replace, effect="own_rows")
    if seed not in worker.seed_hooks:
        worker.seed_hooks.append(seed)


register_jobs()
