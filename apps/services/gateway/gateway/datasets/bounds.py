"""The bounds of the dataset store (WS-DATA DATA-2a, ``datasets.md`` §11.2).

§11.2 is the one home of each number in the spec, and this module is its one
home in the code. No other module copies a number of this list. It imports
nothing of the gateway, so each later slice (the fetch, the query, the file)
can read it.

The owner asked for high limits (2026-12-06): a set holds at least 100,000
rows. §11.2 says 200,000 rows for a fetch, so a set holds 200,000.

The life of a set is the setting ``DATASET_TTL_HOURS`` (§5.4), read by
:func:`set_life`. Fence: ``tests/unit/test_datasets_store.py``.
"""

from __future__ import annotations

from datetime import timedelta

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
    "MAX_BYTES_PER_ORG",
    "MAX_BYTES_PER_SET",
    "MAX_LIVE_SETS_PER_MEMBER",
    "MAX_ROWS_PER_READ",
    "MAX_ROWS_PER_SET",
    "ROWS_PER_STATEMENT",
    "SWEEP_BATCH_ROWS",
    "set_life",
]
