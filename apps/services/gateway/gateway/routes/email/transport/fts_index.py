"""Transport · the keyword index of mail (FS-5b, task 5873, D264).

A keyword read (``@@``) under FORCE RLS gets no index, because ``@@`` is not
LEAKPROOF. So one read tests each mail of the mailboxes in scope (0.5 s on 56k
mails on production, and more with each mailbox). Migration 670 adds ONE
SECURITY DEFINER function, ``email_search_ids``, and 671 adds the GIN index
``idx_email_messages_account_fts (account_id, fts)`` that it reads as its
owner. The owner allowed this one exception to ``docs/rls_and_indexes.md``
(D264).

**The flow.** :func:`candidate_ids` reads the mailboxes that the member may
read through the mailbox seam (``core._owned_accounts_sql``, level ``read``),
never from request input. It gives them and the tsquery of the read to the
function, which returns the ids of every match in those mailboxes, of the
bound tenant only. The caller then runs its OWN page SQL, unchanged, with one
more clause ``em.id = ANY(:fts_ids)`` (:data:`IDS_CLAUSE`). So FORCE RLS and
``mailbox_predicate`` check each row again, and every other filter of the
route (folder, labels, read state, sender, thread) stays where it was.

**The invariant.** The ids are a superset of the matches of the old read in
the same scope, or the caller takes the old read. The function returns at
most :data:`INDEX_CAP` ids, with no order and no rank, so its LIMIT stops the
heap reads at the cap. A list that reaches the cap may be cut, so
:func:`candidate_ids` returns None, and the route runs the old read (the FS-2
windows, or the scan). A failed call (no EXECUTE grant, a missing function,
a time limit) returns None too, inside a savepoint, so the session goes on.
The log line ``email.fts_index_failed`` names the SQLSTATE (42501: no
EXECUTE, 42883: no function).

**FS-2.** A full list of ids makes the windows of ``transport/windows.py``
needless: the page reads at most :data:`INDEX_CAP` rows by their primary key.
So a read that takes the index path runs no window, and its answer has no
``total_exact``: it is exact. A read that falls back keeps the windows.

Behind ``MAIL_SEARCH_INDEX_ORGS`` (default OFF). Off, no statement of this
module runs, and the routes send the SQL of before, byte for byte.
"""

from __future__ import annotations

from typing import Any

from acb_common import get_settings
from sqlalchemy import text

#: The most ids that one call returns. Migration 670 clamps ``p_limit`` to
#: the same number. Fence: ``tests/unit/test_email_search_ids_source.py``.
INDEX_CAP = 1000

#: The clause that the caller adds to its page SQL and its COUNT.
IDS_CLAUSE = "em.id = ANY(CAST(:fts_ids AS uuid[]))"

#: The call. The tsquery SQL of the caller goes in ``{tsquery}``, and it binds
#: its own parameters (``:query``, ``:q``, ``:pand``, ``:por``).
_CALL_SQL = (
    "SELECT id FROM email_search_ids("
    "CAST(:fts_accounts AS uuid[]), {tsquery}, CAST(:fts_cap AS integer), "
    "CAST(:fts_after AS timestamptz), CAST(:fts_before AS timestamptz))"
)


def index_allowed(organization_id: str | None) -> bool:
    """True when ``MAIL_SEARCH_INDEX_ORGS`` holds the org, or holds ``*``.

    Default OFF. The ONE reader of the flag. The org comes from the session,
    never from request input (R5). A SIGHUP reload applies a change
    (``docs/flag_reload.md``).
    """
    if not organization_id:
        return False
    raw = str(getattr(get_settings(), "mail_search_index_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or str(organization_id).strip().lower() in listed


def sqlstate_of(exc: BaseException) -> str | None:
    """The SQLSTATE of the driver error under a SQLAlchemy error, else None.

    SQLAlchemy keeps the driver error in ``orig``. psycopg and the asyncpg
    adapter name the code ``sqlstate``, and some adapters ``pgcode``. Each
    read is getattr-safe, so a non-database error gives None.
    """
    orig = getattr(exc, "orig", None)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code if isinstance(code, str) and code else None


async def candidate_ids(
    db: Any, *, uid: str, account_id: str | None, pooled_only: bool,
    tsquery_sql: str, params: dict[str, Any],
    received_after: Any = None, received_before: Any = None,
) -> list[str] | None:
    """The ids of every keyword match in the mailboxes of the read, or None.

    *uid* is the member's email, from the session. *account_id* and
    *pooled_only* give the scope of the route: the same arguments as its
    ``_account_scope`` or ``_mailbox_clause``. *tsquery_sql* is the tsquery of
    the route's match, and *params* holds its binds. The dates are the parsed
    bounds of the route, or None.

    None means "take the old read": the list reached :data:`INDEX_CAP`, or
    the call failed. An empty list means no match, so the page is empty.
    """
    from gateway.routes.email.core import _log, _owned_accounts_sql, _savepoint

    scope: dict[str, Any] = {"uid": uid}
    accounts_sql = _owned_accounts_sql(
        account_id, scope, pooled_only=pooled_only, level="read")
    try:
        async with _savepoint(db):
            accounts = [str(r[0]) for r in (
                await db.execute(text(accounts_sql), scope)).fetchall()]
            if not accounts:
                return []
            call = dict(params)
            call.update(fts_accounts=accounts, fts_cap=INDEX_CAP,
                        fts_after=received_after, fts_before=received_before)
            ids = [str(r[0]) for r in (await db.execute(
                text(_CALL_SQL.format(tsquery=tsquery_sql)), call)).fetchall()]
    except Exception as exc:  # the old read is the fallback
        _log.warning("email.fts_index_failed", error=type(exc).__name__,
                     sqlstate=sqlstate_of(exc))
        return None
    if len(ids) >= INDEX_CAP:
        _log.info("email.fts_index_cap", ids=len(ids))
        return None
    return ids


async def narrow_to_index(
    db: Any, where: list[str], params: dict[str, Any], *,
    organization_id: str | None, uid: str, account_id: str | None,
    pooled_only: bool, tsquery_sql: str | None,
    received_after: Any = None, received_before: Any = None,
) -> bool:
    """Put the read on the index path, when it may take it. True when it did.

    *tsquery_sql* None means the read has no keyword query. With the flag off
    for *organization_id*, or no query, it runs no statement and returns
    False. Else it asks :func:`candidate_ids`. A full list appends
    :data:`IDS_CLAUSE` LAST to *where* (the near retry of ``list_messages``
    rewrites a clause at a saved index) and binds ``:fts_ids``. None changes
    nothing, so the read stays the old one.
    """
    if not tsquery_sql or not index_allowed(organization_id):
        return False
    ids = await candidate_ids(
        db, uid=uid, account_id=account_id, pooled_only=pooled_only,
        tsquery_sql=tsquery_sql, params=params,
        received_after=received_after, received_before=received_before)
    if ids is None:
        return False
    where.append(IDS_CLAUSE)
    params["fts_ids"] = ids
    return True
