"""The one mean of a number measure (WS-DATA DATA-3e, task 6340).

Spec: ``project-docs/specs/datasets.md`` §17.2, row DATA-3e.

**One home.** The dataset answer (``gateway/datasets/query._average``) and
the Salesforce mirror answer (``gateway/crm_sync/salesforce_mirror_read._mean``)
divide a sum by its count here. Neither one keeps a copy of the division or
the rounding. Each store counts a value as a number by
``jsonb_casts.number_of`` with ``source=True``, so the sum and the count that
reach :func:`mean_text` follow one number rule too.

It lives beside ``jsonb_casts.py`` and not in it, because that module imports
nothing (``test_data_query_compile.test_1_the_casts_module_is_pure``).

Fence: ``tests/unit/test_data3e_one_number_rule.py``.
"""

from __future__ import annotations

from decimal import Context, Decimal
from typing import Any

#: The places of a mean.
MEAN_PLACES = Decimal("0.000001")

#: The context of a mean. The default context has 28 digits, so a mean of
#: 1e22 or more raises on ``quantize``. A Postgres numeric is exact, and so
#: is this. A mean past 1,000 digits raises ``decimal.InvalidOperation``.
_EXACT = Context(prec=1000)


def mean_text(total: Any, count: Any) -> str | None:
    """*total* divided by *count*, rounded half to even at
    :data:`MEAN_PLACES`, as exact text with no exponent and no trailing
    zero. None when *total* is None, or *count* is 0 or None.

    A mean that rounds to zero from below reads ``-0``. Both stores gave that
    text before DATA-3e, so it stays."""
    if total is None or not count:
        return None
    whole = total if isinstance(total, Decimal) else Decimal(str(total))
    mean = _EXACT.divide(whole, Decimal(int(count))).quantize(MEAN_PLACES, context=_EXACT)
    return format(mean.normalize(_EXACT), "f")


__all__ = ["MEAN_PLACES", "mean_text"]
