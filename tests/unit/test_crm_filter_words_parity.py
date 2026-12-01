"""CRM-UI-1 (task 3705): the client table of the filter words mirrors the gateway.

Spec: ``project-docs/specs/crm_platform.md`` §21.3, the row CRM-UI-1,
acceptance 4.

``app/crm/lib/filterWords.ts`` holds ``CORE_WORDS_BY_TYPE``: the words that
each field type takes on a core list. The panel offers a word only when the
table names it. ``field_sql.core_words`` is the rule of the gateway. Two
hand-kept copies drift in silence: a word that the client offers and the
gateway refuses is a 422 that empties the list.

So this test READS the TypeScript, as ``test_crm_field_input_parity.py``
reads ``fieldLayout.ts``. It fails when the table differs from
``field_sql.core_words`` for any type, when a type of the studio has no row,
and when a limit differs from ``views.py``.

R7: this file is the fence that ``filterWords.ts`` names.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("gateway.routes.crm", reason="gateway not installed")

from gateway.routes.crm import field_sql, views
from gateway.routes.crm.field_studio import FIELD_TYPES

FILTER_WORDS_TS = (
    Path(__file__).resolve().parents[2]
    / "workbench" / "control_plane" / "src" / "app" / "crm" / "lib" / "filterWords.ts"
)


def _source() -> str:
    return FILTER_WORDS_TS.read_text(encoding="utf-8")


def _ts_table() -> dict[str, tuple[str, ...]]:
    """``CORE_WORDS_BY_TYPE`` → ``{type: (word, ...)}``. One row per line."""
    found = re.search(
        r"export const CORE_WORDS_BY_TYPE[^=]*=\s*\{(?P<body>.*?)\n\};", _source(), re.S,
    )
    assert found, "filterWords.ts has no CORE_WORDS_BY_TYPE literal"
    table: dict[str, tuple[str, ...]] = {}
    for line in found.group("body").splitlines():
        row = re.match(r"\s*(?P<type>\w+):\s*\[(?P<words>[^\]]*)\],?\s*$", line)
        if row:
            table[row.group("type")] = tuple(re.findall(r'"([^"]+)"', row.group("words")))
    return table


def _ts_list(name: str) -> tuple[str, ...]:
    found = re.search(rf"export const {name} = \[(?P<words>[^\]]*)\]", _source())
    assert found, f"filterWords.ts has no {name} literal"
    return tuple(re.findall(r'"([^"]+)"', found.group("words")))


def _ts_number(name: str) -> int:
    found = re.search(rf"export const {name} = (?P<value>\d+);", _source())
    assert found, f"filterWords.ts has no numeric {name}"
    return int(found.group("value"))


def test_the_words_are_the_core_words_of_the_gateway() -> None:
    assert _ts_list("CORE_WORDS") == field_sql.CORE_WORDS


def test_the_table_names_each_type_of_the_studio() -> None:
    assert sorted(_ts_table()) == sorted(FIELD_TYPES)


@pytest.mark.parametrize("kind", sorted(FIELD_TYPES))
def test_the_table_is_core_words_for_each_type(kind: str) -> None:
    ref = field_sql.FieldRef(key="k", type=kind, label="K")
    assert _ts_table()[kind] == field_sql.core_words(ref)


def test_the_limits_are_the_limits_of_a_saved_view() -> None:
    assert _ts_number("MAX_CUSTOM_WORDS") == views.MAX_CUSTOM_WORDS
    assert _ts_number("MAX_WORD_VALUE") == views.MAX_WORD_VALUE


def test_the_number_limit_is_the_limit_of_the_gateway() -> None:
    """The panel refuses a number that ``field_sql._decimal`` refuses, so no
    word of the panel is a 422 (verify round 1, P3)."""
    assert _ts_number("MAX_NUMBER_EXPONENT") == field_sql.MAX_EXPONENT


def _ts_record(name: str) -> dict[str, tuple[str, ...]]:
    """A literal ``{kind: [".word", ...]}`` or ``{type: "kind"}`` of filterWords.ts."""
    found = re.search(rf"const {name}[^=]*=\s*\{{(?P<body>.*?)\n\}};", _source(), re.S)
    assert found, f"filterWords.ts has no {name} literal"
    out: dict[str, tuple[str, ...]] = {}
    for line in found.group("body").splitlines():
        row = re.match(r"\s*(?P<key>\w+):\s*(?P<rest>.+?),?\s*$", line)
        if row:
            out[row.group("key")] = tuple(re.findall(r'"([^"]+)"', row.group("rest")))
    return out


def test_the_panel_offers_no_word_that_the_gateway_refuses() -> None:
    """The offered table may be smaller than ``core_words``, never larger.
    Each type of a kind takes each word that the panel offers for the kind."""
    offered = _ts_record("OFFERED_WORDS")
    kinds = _ts_record("KIND_OF_TYPE")
    assert offered and kinds
    for kind_type, (kind,) in kinds.items():
        ref = field_sql.FieldRef(key="k", type=kind_type, label="K")
        assert set(offered[kind]) <= set(field_sql.core_words(ref)), kind_type


def test_the_fence_reads_a_real_table() -> None:
    """A parse that finds nothing would pass every row above in silence."""
    table = _ts_table()
    assert len(table) == len(FIELD_TYPES)
    assert all(table.values())
