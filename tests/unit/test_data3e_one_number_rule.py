"""DATA-3e (task 6340): one number rule and one mean for two stores.

Spec: ``project-docs/specs/datasets.md`` §17.2, row DATA-3e.

The Salesforce mirror reader (``gateway/crm_sync/salesforce_mirror_read.py``)
and the dataset compiler (``gateway/datasets/query.py``) read a jsonb value as
a number by ONE rule, ``acb_common.jsonb_casts.number_of`` with
``source=True``. Both divide a sum by its count with ONE helper,
``acb_common.exact_mean.mean_text``.

The rule of the dataset store won, because it is the safer one. It keeps a
code with a leading zero (``007``) and a 31-digit identifier out of a total.
The changed answers of CAPS-4 and DATA-3c are in :data:`CHANGED`. The R8 half
is ``test_mirror_chat_r8.test_data3e_the_mirror_reads_a_number_by_the_rule_of_the_dataset_store``.

Mutations, each red here:

- Put the old ``SUM_SHAPE`` regex back into ``_SUM_PART`` of the reader.
- Let ``datasets/query._average`` or the reader's ``_mean`` keep its own
  rounding (``ROUND_HALF_UP``, or 5 places).
- Let ``NUMBER_TEXT`` take a leading zero.
"""

from __future__ import annotations

import re
from decimal import Decimal
from pathlib import Path

import pytest
from acb_common import exact_mean, jsonb_casts
from gateway.crm_sync import salesforce_mirror_read as reader
from gateway.datasets import query as dq

_ROOT = Path(__file__).resolve().parents[2]
_READER = _ROOT / "apps/services/gateway/gateway/crm_sync/salesforce_mirror_read.py"

#: The pattern of the one rule, as Python reads it (no SQL quotes).
_PATTERN = re.compile(jsonb_casts.NUMBER_TEXT.strip("'"))

#: Each text whose answer changed in DATA-3e, as a JSON string value, with
#: True when the one rule reads it as a number now. CAPS-4 ``SUM_SHAPE`` read
#: each one the other way. A JSON number with more than 38 digits or more
#: than 20 places counts now too, because ``number_of`` takes each JSON
#: number (the R8 test proves that half on Postgres).
CHANGED = (
    ("007", False),
    ("-01.5", False),
    ("00", False),
    ("1" * 31, False),
    ("9" * 38, False),
    ("0." + "0" * 20 + "1", True),
    ("1." + "5" * 30, True),
)

#: Each text that both rules read the same way.
SAME = (
    ("0", True), ("-0", True), ("1234.50", True), ("-5", True), ("1" * 30, True),
    ("0." + "1" * 20, True), ("1e9", False), (" 5", False), (".5", False), ("5.", False),
    ("1." + "1" * 31, False), ("1" * 39, False), ("abc", False), ("", False),
)


def test_the_mirror_measure_is_the_dataset_cast() -> None:
    """The mirror's number IS ``jsonb_casts.number_of(source=True)``, in each
    sum and average statement, and the reader keeps no regex of its own."""
    shared = jsonb_casts.number_of("r.fields", "CAST(:sum_key AS text)", source=True)
    assert shared == reader._MEASURE
    assert jsonb_casts.NUMBER_TEXT in shared
    for sql, parts in ((reader._SUM_SQL, 2), (reader._GROUPS_SUM_SQL, 1),
                       (reader._GROUPS_AVERAGE_SQL, 2)):
        built = sql.format(where="")
        assert built.count(shared) == parts, sql
        assert built.count(" ~ ") == parts, "a second number pattern is in the statement"
    assert not hasattr(reader, "SUM_SHAPE")
    source = _READER.read_text(encoding="utf-8")
    assert "{1,38}" not in source and "sum_shape" not in source


@pytest.mark.parametrize(("value", "number"), CHANGED + SAME)
def test_the_one_rule_on_each_text(value: str, number: bool) -> None:
    """The pattern of the one rule on each changed text and each kept text."""
    assert bool(_PATTERN.fullmatch(value)) is number


#: (sum, count, the mean text). Negative, -0, a large value, 7 or more
#: places, and the half-to-even rounding of the sixth place.
MEANS = (
    (Decimal("3450000"), 12, "287500"),
    (Decimal("1"), 3, "0.333333"),
    (Decimal("2"), 3, "0.666667"),
    (Decimal("-5"), 2, "-2.5"),
    (Decimal("-1"), 3, "-0.333333"),
    (Decimal("-0.0000001"), 1, "-0"),
    (Decimal("0"), 4, "0"),
    (Decimal("9" * 38), 1, "9" * 38),
    (Decimal("1" + "0" * 40), 3, "3" * 40 + ".333333"),
    (Decimal("1234567.1234567"), 1, "1234567.123457"),
    (Decimal("0.0000005"), 1, "0"),
    (Decimal("0.0000015"), 1, "0.000002"),
    (Decimal("0.12345649"), 1, "0.123456"),
    (Decimal("0.000000000000000000000000001"), 1, "0"),
    (Decimal("10"), 4, "2.5"),
)


@pytest.mark.parametrize(("total", "count", "text"), MEANS)
def test_the_two_means_give_the_same_text(total: Decimal, count: int, text: str) -> None:
    assert exact_mean.mean_text(total, count) == text
    assert dq._average(total, count) == text
    assert reader._mean(total, count) == text


@pytest.mark.parametrize(("total", "count"), [(None, 0), (Decimal("0"), 0), (Decimal("5"), 0),
                                              (None, None), (None, 3)])
def test_no_mean_without_a_number(total: Decimal | None, count: int | None) -> None:
    assert exact_mean.mean_text(total, count) is None
    assert reader._mean(total, count) is None
    assert dq._average(total, count) is None


def test_both_helpers_call_the_one_mean() -> None:
    """No copy of the division or the rounding stays in either store."""
    for path in (_READER, _ROOT / "apps/services/gateway/gateway/datasets/query.py"):
        source = path.read_text(encoding="utf-8")
        assert "exact_mean.mean_text(" in source, path
        assert "0.000001" not in source, path
