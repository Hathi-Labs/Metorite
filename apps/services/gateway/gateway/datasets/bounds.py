"""The bounds of the dataset store (WS-DATA DATA-2a, ``datasets.md`` §11.2).

§11.2 is the one home of each number in the spec, and this module is its one
home in the code. No other module copies a number of this list. It imports
nothing of the gateway (only the one grammar's ``MAX_GROUPS``), so each later slice (the fetch, the query, the file)
can read it.

The owner asked for high limits (2026-12-06): a set holds at least 100,000
rows. §11.2 says 200,000 rows for a fetch, so a set holds 200,000.

The life of a set is the setting ``DATASET_TTL_HOURS`` (§5.4), read by
:func:`set_life`. Fence: ``tests/unit/test_datasets_store.py``.
"""

from __future__ import annotations

from datetime import timedelta

from acb_common.studio_query import MAX_GROUPS as _GRAMMAR_MAX_GROUPS

#: The most rows of one set (§11.2, "A fetch"). The owner's floor is 100,000.
MAX_ROWS_PER_SET = 200_000

#: The most bytes of row JSON of one set (§11.2, "A fetch": 100 MB).
MAX_BYTES_PER_SET = 100 * 1000 * 1000

#: The most live sets of one member (§11.2, "Live sets"). Set 21 is refused.
MAX_LIVE_SETS_PER_MEMBER = 20

#: The most bytes of row JSON of the live sets of one org (§11.2: 1 GB).
MAX_BYTES_PER_ORG = 1000 * 1000 * 1000

#: The most rows that one read of the store gives. A reader pages with an
#: offset. It is not a bound of §11.2, because no row reaches the model.
MAX_ROWS_PER_READ = 5_000

#: The rows of one INSERT statement of an append. It keeps one parameter
#: small. It is not a bound of §11.2.
ROWS_PER_STATEMENT = 5_000

#: The rows that one statement of the sweep deletes (§5.4).
SWEEP_BATCH_ROWS = 50_000

#: The time cap of each statement of a query, in seconds (§11.2: 5 seconds).
QUERY_SECONDS = 5

#: The most rows of a list answer (§11.2: 20 rows).
MAX_LIST_ROWS = 20

#: The most rows of a table that binds a dataset query (DATA-2g, §7a). Only
#: the table caller of ``documents.make_document`` passes it to
#: ``query.run_query`` as ``list_cap``. The chat tool keeps
#: :data:`MAX_LIST_ROWS`.
MAX_TABLE_ROWS = 200

#: The most columns of a bound table (§7a): the column cap of a report table.
MAX_TABLE_COLUMNS = 6

#: A cell or a header of a bound table is cut at this many characters (§7a).
#: It was 200, and that cut real text in a PDF (task 7357).
MAX_TABLE_CELL_CHARS = 2000

#: The most groups of an aggregate answer (§6.3). The one grammar owns the
#: number, so this is the same name for the same value, never a copy.
MAX_GROUPS = _GRAMMAR_MAX_GROUPS

#: The limiter namespace of ``data_query`` in ``tenant_redis`` (§12, task
#: 5508). It is not the namespace of the fetch or of an API call, so a query
#: never spends from their counters.
QUERY_NAMESPACE = "data_query"

#: The most queries of one member in one minute (§11.2, task 5508). Each query
#: can hold a pool connection for up to :data:`QUERY_SECONDS`.
QUERY_MEMBER_PER_MINUTE = 60

#: The most queries of one org in one minute (task 5508). It is 10 members at
#: the member limit, so one member cannot use the whole org window.
QUERY_ORG_PER_MINUTE = 600

# ── The fetch (DATA-2b, §4.1 and §11.2) ─────────────────────────────────────

#: The most rows of one fetch (§11.2, "A fetch"). It is the bound of a set, so
#: the walk stops before the page that the set cannot hold.
FETCH_MAX_ROWS = MAX_ROWS_PER_SET

#: The longest fetch, in seconds (§11.2, "A fetch": 120 seconds). The chat
#: tool can only make it shorter.
FETCH_SECONDS = 120

#: The wire cap of one fetched page, in raw bytes (§11.2: 4 MiB). The fetch
#: asks the guard for this cap through ``max_bytes``. The 64 KiB cap of the
#: model-facing answer of ``api_read`` does not change.
FETCH_PAGE_WIRE_CAP = 4 * 1024 * 1024

#: The share of the daily budget of a connection that the fetches of one day
#: may spend: ``budget // FETCH_BUDGET_PART`` (§11.2: half of the budget).
FETCH_BUDGET_PART = 2

#: The most bytes of the data of one ``data_fetch`` answer, in UTF-8 (§11.2:
#: a hard 2 KiB). The fixed note and the marks of the one frame are outside it.
FETCH_ANSWER_BYTES = 2 * 1024

#: The most preview rows of one ``data_fetch`` answer (§11.2: 5 rows).
FETCH_PREVIEW_ROWS = 5


def set_life() -> timedelta:
    """The life of a set, from ``DATASET_TTL_HOURS`` (§5.4). A value below 1
    hour, or a value that is not a number, reads as 1 hour."""
    try:
        from acb_common import get_settings

        hours = int(get_settings().dataset_ttl_hours)
    except Exception:
        hours = 1
    return timedelta(hours=max(1, hours))


__all__ = [
    "FETCH_ANSWER_BYTES",
    "FETCH_BUDGET_PART",
    "FETCH_MAX_ROWS",
    "FETCH_PAGE_WIRE_CAP",
    "FETCH_PREVIEW_ROWS",
    "FETCH_SECONDS",
    "MAX_BYTES_PER_ORG",
    "MAX_BYTES_PER_SET",
    "MAX_GROUPS",
    "MAX_LIST_ROWS",
    "MAX_LIVE_SETS_PER_MEMBER",
    "MAX_ROWS_PER_READ",
    "MAX_ROWS_PER_SET",
    "MAX_TABLE_CELL_CHARS",
    "MAX_TABLE_COLUMNS",
    "MAX_TABLE_ROWS",
    "QUERY_MEMBER_PER_MINUTE",
    "QUERY_NAMESPACE",
    "QUERY_ORG_PER_MINUTE",
    "QUERY_SECONDS",
    "ROWS_PER_STATEMENT",
    "SWEEP_BATCH_ROWS",
    "set_life",
]
