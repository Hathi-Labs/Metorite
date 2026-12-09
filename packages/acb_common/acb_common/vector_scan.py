"""The ONE setup of a pgvector ANN read with a filter after it (FS-5a, task 5851).

**The defect.** Under FORCE ROW LEVEL SECURITY, Postgres runs the tenant
policy AFTER the vector index scan. The other filters of a read (an account, a
folder, a visibility clause) run after it too. With ``ivfflat.probes = 1`` an
ivfflat scan reads one list, and an HNSW scan reads about ``hnsw.ef_search``
rows. When most of those rows belong to another tenant or another mailbox, the
filters remove them and the LIMIT is not met. Production on 2026-12-09: one
list of ``email_embeddings`` held about 1,500 vectors, and an org with 480 of
151,376 vectors found about 5 of its own rows there.

**The cure.** :func:`set_iterative_scan` turns on the iterative scan of
pgvector 0.8 (production has 0.8.2). The scan then reads more lists, or more of
the graph, until the filtered LIMIT is met or a bound stops it. Each ANN read
calls it in its own transaction, right before the ANN statement.

**The order.** ``relaxed_order`` can give the rows slightly out of order. So
each caller sorts the rows again by distance.

**The bounds.** ``ivfflat.max_probes`` and ``hnsw.max_scan_tuples`` stop a scan
whose filter keeps fewer rows than the LIMIT. A read that owns its transaction
can also pass ``statement_ms``.

**One statement, and it never fails.** The statement is one ``DO`` block. Each
setting has its own exception block, so a server that does not know a name
(pgvector below 0.8, or no pgvector) keeps the other settings. The caller's
transaction stays usable. On a new connection pgvector is not loaded yet.
``set_config`` then makes a placeholder, and pgvector takes its value when it
loads.

Each value is ``LOCAL`` (``set_config(..., true)``) and ends with the
transaction. ⚠️ ``statement_ms`` lasts to the end of the transaction too, so
pass it only when the transaction holds no slow statement after the ANN read.

The R8 measurement of the numbers is in ``docs/rls_and_indexes.md`` ("A
vector index serves the app role, but the tenant filter runs after it").

Fences: ``tests/unit/test_vector_scan.py`` (the statement, and the source scan
of every ``<=>`` read), ``tests/unit/test_vector_scan_r8.py`` (R8).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

#: The lists of the first ivfflat batch. pgvector's start value is the square
#: root of ``lists``, and ``email_embeddings`` and ``wa_message_embeddings``
#: have ``lists = 100``. An iterative scan reads the next batch of this size.
IVFFLAT_PROBES = 10

#: The most lists that one ivfflat scan reads, of 100. A filter that keeps
#: fewer rows than the LIMIT makes the scan read this many lists, on each call.
#: R8: 40 lists found 10 of 10 rows for a scope of 1 % of the table, and 20
#: lists found 9.1 to 9.5.
IVFFLAT_MAX_PROBES = 40

#: The candidate list of an HNSW scan. R8, 5,050 random vectors: the recall of
#: the top 10 of a large scope was 0.29 at 40 and 0.59 at 100, for 1.8 times
#: the time.
HNSW_EF_SEARCH = 100

#: The most rows that one HNSW iterative scan reads (pgvector's default).
HNSW_MAX_SCAN_TUPLES = 20000

#: The settings, in the order that the statement sets them.
SETTINGS: tuple[tuple[str, str], ...] = (
    ("ivfflat.iterative_scan", "relaxed_order"),
    ("ivfflat.probes", str(IVFFLAT_PROBES)),
    ("ivfflat.max_probes", str(IVFFLAT_MAX_PROBES)),
    ("hnsw.iterative_scan", "relaxed_order"),
    ("hnsw.ef_search", str(HNSW_EF_SEARCH)),
    ("hnsw.max_scan_tuples", str(HNSW_MAX_SCAN_TUPLES)),
)

#: A name and a value go into the SQL text as literals, so each one must
#: match these. Only this module and its tests give them.
_NAME = re.compile(r"[a-z_]+\.[a-z_]+|statement_timeout")
_VALUE = re.compile(r"[a-z0-9_]+")


def scan_sql(settings: Sequence[tuple[str, str]] = SETTINGS) -> str:
    """The ``DO`` block that sets each of *settings* LOCAL.

    Each ``set_config`` runs in its own exception block. A name that the
    server does not know fails alone, and the block goes on. A ``DO`` block
    takes no bind, so a name or a value that is not a plain word raises
    ``ValueError`` here, before any SQL.
    """
    parts = []
    for name, value in settings:
        if not _NAME.fullmatch(name) or not _VALUE.fullmatch(value):
            raise ValueError(f"not a plain setting: {name!r} = {value!r}")
        parts.append(
            f"BEGIN PERFORM set_config('{name}', '{value}', true); "
            "EXCEPTION WHEN OTHERS THEN NULL; END;")
    return "DO $vector_scan$ BEGIN " + " ".join(parts) + " END $vector_scan$"


#: The statement of :func:`set_iterative_scan` with no statement limit.
SCAN_SQL = scan_sql()


async def set_iterative_scan(db: Any, *, statement_ms: int | None = None) -> None:
    """Set the iterative scan for the ANN read that comes next in *db*.

    *db* is the session of the read. Call this in the same transaction, right
    before the ANN statement. It sends one statement and reads no result.
    *statement_ms* adds a LOCAL ``statement_timeout`` (see the module text).
    """
    # Here, not at the top: acb_common imports no SQLAlchemy when it loads.
    from sqlalchemy import text

    sql = SCAN_SQL
    if statement_ms is not None:
        if int(statement_ms) < 1:
            raise ValueError("statement_ms must be 1 or more")
        sql = scan_sql((*SETTINGS, ("statement_timeout", str(int(statement_ms)))))
    await db.execute(text(sql))


__all__ = [
    "HNSW_EF_SEARCH",
    "HNSW_MAX_SCAN_TUPLES",
    "IVFFLAT_MAX_PROBES",
    "IVFFLAT_PROBES",
    "SCAN_SQL",
    "SETTINGS",
    "scan_sql",
    "set_iterative_scan",
]
