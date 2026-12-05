"""The sample figures of a field (WS-SEM SEM-18, task 4184).

Spec: ``project-docs/specs/semantic_model.md`` §10.9 and the SEM-18 fences
of §14. Code: ``gateway/connections/profiler.py`` (``pattern_word``,
``_Figures``, the record hashes and the drop order of ``_write``) and
``gateway/crm_sync/catalogue.py`` (``FIGURE_KEYS``, ``PATTERN_WORDS``,
``LENGTH_WORDS``, ``SAMPLE_FLOOR``, ``has_money_mark`` and the new rows of
``shape_only``).

Hermetic. The fake seams of ``test_connection_profiler.py`` take the place
of the network, the database and ``acb_llm.decide``. No test makes a
network call or a model call. A fake logger records each log line of the
run, in ``profiler``, ``profiler_decide``, ``mcp_tools``, ``map_pipeline``
and ``decide_features``.

**The mutations (R7).** Each ran on 2026-12-01 and was restored. Each
turned its named test red, except where the line says so.

* Count a record with no key as filled, or round a share with ``int(x *
  100) / 100``: ``test_a_fixture_with_known_values_gives_the_right_figures``.
* Drop one null case of ``_is_null``: its row of
  ``test_null_an_absent_key_and_empty_text_are_null``.
* Put the test of ``number`` after ``code``: the row of ``Rs.400`` of
  ``test_each_value_maps_to_one_pattern_word``.
* Count UTF-8 bytes, or count before the strip:
  ``test_a_length_counts_code_points_after_the_strip``.
* Drop the digit rule: the ``5 lakh`` row of
  ``test_an_amount_or_a_phone_in_text_gives_no_length``. The ``number``
  and ``code`` rows have two guards: the digit rule and the words of
  ``LENGTH_WORDS``. Each single drop keeps them green. A drop of both
  turns them red.
* Drop the check of ``_SECRET_WORDS`` on the field key:
  ``test_a_field_that_names_a_secret_gets_fill_only``.
* Set ``SAMPLE_FLOOR`` to 4: ``test_an_entity_under_the_floor_has_no_figure``.
  Drop the distinct count of a length: ``test_a_length_needs_five_distinct_values``.
  Write each ``distinct``: ``test_a_distinct_count_under_five_is_not_written``.
* Drop the set of record hashes: ``test_one_record_from_two_reads_counts_once``
  and ``test_the_figures_merge_over_the_reads_of_one_entity``.
* Task 4573 (2026-12-05). Hash the whole record and not its ``id``: both
  rows of ``test_one_id_in_two_forms_counts_once``. Keep the JSON type of
  the id: ``test_one_id_in_two_json_types_counts_once``. Drop the fail-safe of
  ``_Entity.sample``: ``test_two_reads_with_no_id_give_no_figure``. Write
  ``records`` again: ``test_a_source_over_fifty_records_shows_no_count``.
* Keep a fourth word, or keep a share unrounded:
  ``test_patterns_hold_three_words_at_most_rounded_to_two_places``.
* Add the shortest value to a field item:
  ``test_no_value_of_the_fixture_reaches_the_body``.
* Put ``fill`` into ``_Shape.reduced``: ``test_the_figures_stay_out_of_the_hash``.
* Copy the whole field item into the state:
  ``test_no_figure_reaches_the_decide_state``.
* Drop the fallback of step 1: ``test_a_body_too_big_with_figures_saves_it_without_them``.
* Give each drop the cause ``size``: ``test_a_bad_figure_drops_the_figures_with_cause_shape``.
* Drop the ai items before the figures: ``test_the_figures_go_before_the_ai_items``.
* Count the figures before the write: ``test_profile_figures_is_zero_with_no_saved_row``.
* Shape a result before the check of its size:
  ``test_the_caps_of_section_4_2_hold_with_figures``.
* Copy ``_MONEY`` into ``profiler.py``, or drop a key from ``FIGURE_KEYS``:
  ``test_the_gateway_defines_the_pattern_words_once``.
* Keep the figures in step 4:
  ``test_new_items_over_the_cap_keep_the_copied_items_and_no_figure``.
* Save the last fallback without its figures:
  ``test_no_item_fits_saves_the_code_body_with_its_figures``.
* Log ``fill`` or ``distinct``: ``test_no_log_event_of_the_run_holds_a_figure_key``.
* The repair round of 2026-12-01. Put back the old backtracking
  ``_NUMBER_LIKE``, or the email regex: ``test_a_crafted_text_costs_linear_time``.
  Read the digit rule with ``\\d`` only: the numeral rows of
  ``test_an_amount_or_a_phone_in_text_gives_no_length``. Drop the leading
  sign of the new ``_NUMBER_LIKE``:
  ``test_number_like_keeps_each_answer_of_the_old_pattern``.
"""

from __future__ import annotations

import ast
import asyncio
import copy
import itertools
import json
import re
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.connections import profiler, semantic_model
from gateway.crm_sync import catalogue as cat
from gateway.crm_sync.catalogue import FIGURE_KEYS, shape_only

from tests.unit.test_connection_profiler import (  # noqa: F401 (the fixtures)
    CID,
    ORG,
    PAYER,
    _answer,
    _big_code_body,
    _letters,
    _seed,
    _sized_writer,
    _tool,
    dw,
    pw,
)

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"

#: A key that the record leaves out: the record has no key for the field.
ABSENT = object()

EMAILS = ["ana@ex.io", "bo@ex.io", "cara@ex.io", "dev@ex.io", "eli@ex.io", "fay@ex.io",
          "gus@ex.io", "hana@ex.io", None, "   "]
CITIES = ["Pune", "Delhi", "Goa", "Agra", "Surat", "Pune", "Delhi", "Ravi Kumar", ABSENT,
          ABSENT]
#: Ten distinct texts of the field ``api_token``. Plain words, so no scan
#: of secrets reads them as a key.
TOKENS = [f"plain word {_letters(i)}" for i in range(10)]
#: A distinct planted text in each record (§14 "No value").
PLANTED = [f"Planted Note {_letters(i).upper()}{_letters(i + 3)}" for i in range(10)]


def _record(i: int, **fields: Any) -> dict[str, Any]:
    return {k: v for k, v in fields.items() if v is not ABSENT}


def _fixture(*, note: bool = False) -> list[dict[str, Any]]:
    """The pinned fixture of §10.9: one entity of 10 records."""
    out = []
    for i in range(10):
        rec = _record(i, email=EMAILS[i], ref=f"INV-{i + 1:04d}", city=CITIES[i],
                      due="₹ 5,000", qty=i + 1, paid=i % 2 == 0, api_token=TOKENS[i])
        if note:
            rec["note"] = PLANTED[i]
        out.append(rec)
    return out


def _result(records: Any) -> dict[str, Any]:
    """A result of *records*, as a text item of JSON."""
    return {"content": [{"type": "text", "text": json.dumps(records)}]}


def _shape(*reads: tuple[str, Any]) -> dict[str, Any]:
    """The body of a ``_Shape`` that took each (tool, data) read."""
    shape = profiler._Shape()
    for tool, data in reads:
        shape.add(tool, {"content": [{"type": "json", "data": data}]})
    return shape.body()


def _items(body: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
    """The first entity item and the field items of *body*, by field key."""
    code = body["code"]
    return code["entities"][0], {f["key"]: f for f in code["fields"]}


def _figures(item: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in item.items() if k in FIGURE_KEYS}


class _Logs:
    """A fake logger: each call records the event and its fields."""

    def __init__(self) -> None:
        self.lines: list[dict[str, Any]] = []

    def __getattr__(self, level: str) -> Any:
        def _line(event: Any, *args: Any, **fields: Any) -> None:
            self.lines.append({"event": event, **fields})
        return _line

    def named(self, event: str) -> list[dict[str, Any]]:
        return [line for line in self.lines if line["event"] == event]


@pytest.fixture
def logs(monkeypatch: pytest.MonkeyPatch) -> _Logs:
    from gateway import decide_features
    from gateway.connections import mcp_tools, profiler_decide
    from gateway.crm_sync import map_pipeline

    rec = _Logs()
    for module in (profiler, profiler_decide, mcp_tools, map_pipeline, decide_features):
        monkeypatch.setattr(module, "_log", rec)
    return rec


def _run(w: SimpleNamespace) -> profiler.Profile:
    return asyncio.run(profiler.profile(ORG, CID, lister=w.lister, caller=w.caller))


def _write(body: dict[str, Any]) -> profiler.Profile:
    reads = SimpleNamespace(calls=1, left_out=0)
    return asyncio.run(profiler._write(ORG, CID, body, "ab" * 32, reads, PAYER))


DROPPED = "connections.profiler.figures_dropped"


@pytest.fixture
def fw(pw: SimpleNamespace) -> SimpleNamespace:  # noqa: F811 (a fixture)
    """The world of ``pw`` of ``test_connection_profiler.py``."""
    return pw


@pytest.fixture
def fd(dw: SimpleNamespace) -> SimpleNamespace:  # noqa: F811 (a fixture)
    """The world of ``dw``: ``pw`` with the decide step open."""
    return dw


# ── The figures (§10.9) ─────────────────────────────────────────────────────


def test_a_fixture_with_known_values_gives_the_right_figures(fw) -> None:
    fw.tools = [_tool("contacts")]
    fw.answers["contacts"] = _result(_fixture())
    out = _run(fw)
    assert out.outcome == profiler.SAVED and out.figures == 7
    body = fw.saved[0]["body"]
    assert shape_only(body) is None
    entity, fields = _items(body)
    assert entity["sample"] == 10
    assert {k: _figures(f) for k, f in fields.items()} == {
        "email": {"fill": 0.8, "distinct": 8, "patterns": [{"word": "email", "share": 1.0}],
                  "len_min": 8, "len_max": 10},
        "ref": {"fill": 1.0, "distinct": 10, "patterns": [{"word": "code", "share": 1.0}]},
        "city": {"fill": 0.8, "distinct": 6, "patterns": [{"word": "word", "share": 0.88},
                                                         {"word": "text", "share": 0.12}],
                 "len_min": 3, "len_max": 10},
        "due": {"fill": 1.0, "patterns": [{"word": "number", "share": 1.0}]},
        "qty": {"fill": 1.0, "distinct": 10, "patterns": [{"word": "number", "share": 1.0}]},
        "paid": {"fill": 1.0, "patterns": [{"word": "boolean", "share": 1.0}]},
        "api_token": {"fill": 1.0},
    }


@pytest.mark.parametrize("empty", [None, ABSENT, "", "   "],
                         ids=["null", "absent", "empty", "spaces"])
def test_null_an_absent_key_and_empty_text_are_null(empty: Any) -> None:
    records = [_record(i, id=i, x=f"Word{_letters(i)}" if i < 6 else empty) for i in range(10)]
    _entity, fields = _items(_shape(("rows", records)))
    assert fields["x"]["fill"] == 0.6


@pytest.mark.parametrize(("value", "word"), [
    (True, "boolean"), (0, "number"), (2.5, "number"), ([1], "list"), ({"a": 1}, "object"),
    ("2024-01-15", "date"), ("2024-01-15T10:00:00Z", "date"), ("₹ 5,000", "number"),
    ("Rs.400", "number"), ("98765-43210", "number"), ("1,200", "number"),
    ("ana@ex.io", "email"), ("https://ex.io/a?b=1", "web_link"), ("HTTP://EX.IO", "web_link"),
    ("INV-0012", "code"), ("12.5k", "code"), ("USD-5000", "code"), ("Pune", "word"),
    ("  Pune  ", "word"), ("Łódź", "word"), ("Ravi Kumar", "text"), ("5 lakh", "text"),
    ("N/A", "text"), ("yes", "word"),
])
def test_each_value_maps_to_one_pattern_word(value: Any, word: str) -> None:
    assert profiler.pattern_word(value) == word
    assert word in cat.PATTERN_WORDS


def test_a_length_counts_code_points_after_the_strip() -> None:
    names = ["  Zoë", "Müller", "José ", "Łódź", "  Ålesund  "]
    records = [{"id": i, "town": n} for i, n in enumerate(names)]
    _entity, fields = _items(_shape(("rows", records)))
    assert (fields["town"]["len_min"], fields["town"]["len_max"]) == (3, 7)


@pytest.mark.parametrize("values", [
    [f"₹ {n},000" for n in range(5, 11)],
    [f"98765-4321{n}" for n in range(6)],
    [f"{n}.5k" for n in range(10, 16)],
    [f"USD-{n}000" for n in range(5, 11)],
    [f"{n} lakh" for n in range(5, 11)],
    [f"{n},000 only" for n in range(5, 11)],
    [f"Item{c}" for c in "①②③④⑤⑥"],
    [f"Note{c}" for c in "⁴⁵⁶⁷⁸⁹"],
    [f"Act {c}" for c in "ⅦⅧⅨⅩⅪⅫ"],
    [f"{c}千" for c in "一二三四五六"],
    [f"{c} lakh" for c in "٣٤٥٦٧٨"],
], ids=["rupees", "phone", "k", "usd", "lakh", "only", "circled", "superscript", "roman",
        "cjk", "arabic_indic"])
def test_an_amount_or_a_phone_in_text_gives_no_length(values: list[str]) -> None:
    """The digit rule reads any numeric character (``str.isnumeric``), not
    only a decimal digit. So a circled, a superscript, a Roman or a CJK
    numeral gives no length either."""
    records = [{"id": i, "money": v} for i, v in enumerate(values)]
    _entity, fields = _items(_shape(("rows", records)))
    assert fields["money"]["distinct"] == len(values) >= 5
    assert "len_min" not in fields["money"] and "len_max" not in fields["money"]


#: The pattern of ``catalogue.number_like`` before SEM-18. It backtracks,
#: so the proof below runs it on short texts only.
_OLD_NUMBER_LIKE = re.compile(r"[+\-]?[\d.,:/\- ]*\d[\d.,:/\- ]*")
#: The email pattern of §10.9 that ``profiler._is_email`` reads.
_OLD_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _texts(alphabet: str, longest: int) -> Iterator[str]:
    for size in range(longest + 1):
        for chars in itertools.product(alphabet, repeat=size):
            yield "".join(chars)


def test_number_like_keeps_each_answer_of_the_old_pattern() -> None:
    """``number_like`` is shared with the CRM side, so its new linear
    pattern gives the answer of the old one for each text over a closed
    alphabet up to 5 characters, and for a table of real cases."""
    table = ["1", "-1", "+1", "+-1", "--1", "1-", "+", "-", "", " ", "1,200.50", "₹ 5,000",
             "2024-01-15", "12:30", "1/2", "98765-43210", " 7 ", "٣", "1a", "a1", "+ 1",
             "1 2 3", "..1..", "Rs.400", "12.5k", "1" * 40 + "x"]
    for text in [*table, *_texts("1+-., :/a٣", 5)]:
        old = _OLD_NUMBER_LIKE.fullmatch(text.strip()) is not None
        assert cat.number_like(text) is old, text


def test_the_email_test_keeps_each_answer_of_the_pattern() -> None:
    table = ["ana@ex.io", "a@b.c", "@b.c", "a@.c", "a@b.", "a@bc", "a@b..c", "a@@b.c",
             "a b@c.d", "a@b.c\n", "ana@ex.io.in", "a@.b.c", "a@b.c."]
    for text in [*table, *_texts("a@. \t", 6)]:
        assert profiler._is_email(text) is (_OLD_EMAIL.fullmatch(text) is not None), text


def test_a_crafted_text_costs_linear_time() -> None:
    """A source can send texts that make a backtracking pattern slow, on
    the event loop. Fifteen crafted texts of 4000 characters took about
    1.2 s with the old patterns of ``number_like`` and the email test.
    Each check now reads a text in linear time. Mutations: put back the
    old ``_NUMBER_LIKE``, or the email regex, and this fails. The bound is
    loose, so a slow runner does not fail it."""
    crafted = (["1" * 3999 + "x"] * 8) + (["a@" + "." * 3990 + "x y"] * 7)
    records = [{"id": i, "v": v + str(i)} for i, v in enumerate(crafted)]
    shape = profiler._Shape()
    start = time.perf_counter()
    shape.add("rows", {"content": [{"type": "json", "data": records}]})
    for text in crafted:
        profiler.pattern_word(text)
    assert time.perf_counter() - start < 0.4


@pytest.mark.parametrize("key", ["api_token", "Password", "website_url", "hourly_rate"])
def test_a_field_that_names_a_secret_gets_fill_only(key: str) -> None:
    records = [{"id": i, key: TOKENS[i]} for i in range(10)]
    body = _shape(("rows", records))
    _entity, fields = _items(body)
    assert _figures(fields[key]) == {"fill": 1.0}
    assert shape_only(body) is None


def test_an_entity_under_the_floor_has_no_figure() -> None:
    records = [{"id": i, "city": c} for i, c in enumerate(["Pune", "Delhi", "Goa", "Agra"])]
    body = _shape(("rows", records))
    entity, fields = _items(body)
    assert "sample" not in entity and "records" not in entity
    assert all(_figures(f) == {} for f in fields.values())


def test_a_field_under_the_floor_has_fill_only() -> None:
    records = [_record(i, id=i, city=CITIES[i] if i < 4 else None) for i in range(10)]
    entity, fields = _items(_shape(("rows", records)))
    assert entity["sample"] == 10 and _figures(fields["city"]) == {"fill": 0.4}


@pytest.mark.parametrize("values", [["Pune"] * 10, ["yes", "no"] * 5], ids=["one", "two"])
def test_a_length_needs_five_distinct_values(values: list[str]) -> None:
    records = [{"id": i, "answer": v} for i, v in enumerate(values)]
    _entity, fields = _items(_shape(("rows", records)))
    figures = _figures(fields["answer"])
    assert figures["fill"] == 1.0 and "patterns" in figures
    assert not {"distinct", "len_min", "len_max"} & set(figures)


def test_a_distinct_count_under_five_is_not_written() -> None:
    records = [{"id": i, "city": ["Pune", "Delhi", "Goa", "Agra"][i % 4]} for i in range(10)]
    _entity, fields = _items(_shape(("rows", records)))
    assert "distinct" not in fields["city"] and fields["city"]["fill"] == 1.0


# ── The merge of reads (§10.9 "One entity over several reads") ─────────────


def _rec(i: int) -> dict[str, Any]:
    return {"id": i, "city": ["Pune", "Delhi", "Goa", "Agra", "Surat", "Indore", "Kochi"][i]}


def _keyed_tool() -> dict[str, Any]:
    return _tool("records", schema={"type": "object", "required": ["module"],
                                    "properties": {"module": {"type": "string"}}})


def test_one_record_from_two_reads_counts_once(fw) -> None:
    recs = [_rec(i) for i in range(6)]
    fw.tools = [_tool("modules"), _keyed_tool()]
    fw.answers["modules"] = _result({"invoices": recs, "bills": [{"id": 1}]})
    fw.answers["records"] = lambda args: _result(recs if args["module"] == "invoices"
                                                 else [{"id": 1}])
    assert _run(fw).outcome == profiler.SAVED
    entities = {e["key"]: e for e in fw.saved[0]["body"]["code"]["entities"]}
    assert entities["invoices"]["sample"] == 6


@pytest.mark.parametrize("ids", [3, 6])
def test_one_id_in_two_forms_counts_once(ids: int) -> None:
    """Task 4573: read A gives each record as ``{id, name}``, and read B
    gives the same records as ``{id, name, amount}``. Each id counts once,
    and the first form wins. 3 ids stay under the floor, so no figure."""
    names = ["Ana", "Bo", "Cara", "Dev", "Eli", "Fay"]
    short = [{"id": i, "name": names[i]} for i in range(ids)]
    long = [{"id": i, "name": names[i], "amount": 10 * i + 1} for i in range(ids)]
    entity, fields = _items(_shape(("invoices", short), ("invoices", long)))
    if ids == 3:
        assert "sample" not in entity
        assert all(_figures(f) == {} for f in fields.values())
    else:
        assert entity["sample"] == 6 and fields["name"]["fill"] == 1.0
        # A field that only the later form holds reads low: a lower bound.
        assert fields["amount"]["fill"] == 0.0
    assert "records" not in entity


@pytest.mark.parametrize("ids", [3, 6])
@pytest.mark.parametrize("other", [str, float], ids=["int_and_text", "int_and_float"])
def test_one_id_in_two_json_types_counts_once(ids: int, other: Any) -> None:
    """Task 4573: read A gives the ids as integers, and read B gives the
    same ids as text or as an integral float. Each id counts once."""
    names = ["Ana", "Bo", "Cara", "Dev", "Eli", "Fay"]
    short = [{"id": i, "name": names[i]} for i in range(ids)]
    long = [{"id": other(i), "name": names[i], "amount": 10 * i + 1} for i in range(ids)]
    entity, fields = _items(_shape(("invoices", short), ("invoices", long)))
    if ids == 3:
        assert "sample" not in entity
        assert all(_figures(f) == {} for f in fields.values())
    else:
        assert entity["sample"] == 6


def test_the_id_text_is_canonical() -> None:
    rid = profiler._record_id
    assert rid({"id": 7}) == rid({"id": "7"}) == rid({"id": 7.0}) == rid({"id": " 7 "}) == "7"
    assert rid({"id": 1.5}) == rid({"id": "1.5"}) == "1.5"
    assert rid({"id": float("nan")}) is None and rid({"id": float("inf")}) is None
    assert rid({"id": True}) is None and rid({"id": None}) is None and rid({"id": " "}) is None
    # Only the exact key ``id`` counts.
    assert rid({"ID": 7}) is None and rid({"Id": 7}) is None and rid({"_id": 7}) is None


def test_two_reads_with_no_id_give_no_figure() -> None:
    """Task 4573: two reads fill one entity, and no record holds an id. The
    run cannot tell one record in two forms, so it writes no figure."""
    short = [{"name": n} for n in ["Ana", "Bo", "Cara", "Dev", "Eli", "Fay"]]
    long = [{"name": n, "city": "Pune"} for n in ["Ana", "Bo", "Cara", "Dev", "Eli", "Fay"]]
    entity, fields = _items(_shape(("invoices", short), ("invoices", long)))
    assert "sample" not in entity
    assert all(_figures(f) == {} for f in fields.values())


def test_one_read_with_no_id_keeps_the_whole_record_rule() -> None:
    """An entity of one read keeps the rule of the whole record."""
    rows = [{"name": n} for n in ["Ana", "Bo", "Cara", "Dev", "Eli", "Ana"]]
    entity, _fields = _items(_shape(("invoices", rows)))
    assert entity["sample"] == 5


def test_a_source_over_fifty_records_shows_no_count(fw) -> None:
    """Task 4573: a source of 120 records gives a list of 50. No item of a
    new body holds ``records``, so nothing reads as the count of the source."""
    fw.tools = [_tool("invoices")]
    fw.answers["invoices"] = _result([{"id": i, "name": f"n{_letters(i)}"}
                                      for i in range(120)])
    assert _run(fw).outcome == profiler.SAVED
    body = fw.saved[0]["body"]
    [entity] = body["code"]["entities"]
    assert "records" not in entity and entity["sample"] == 50
    assert all("records" not in f for f in body["code"]["fields"])
    assert shape_only(body) is None


@pytest.mark.parametrize("case", ["tool_and_keyed", "dash_and_underscore"])
def test_the_figures_merge_over_the_reads_of_one_entity(fw, case) -> None:
    """Three reads give ids 0-2, 2-4 and 4-6 to one entity: 7 distinct
    records. Or the tools ``list-invoices`` and ``list_invoices`` give ids
    0-3 and 3-6. The figures read the union."""
    if case == "tool_and_keyed":
        fw.tools = [_tool("invoices"), _tool("modules"), _keyed_tool()]
        fw.answers["invoices"] = _result([_rec(i) for i in range(3)])
        fw.answers["modules"] = _result({"invoices": [_rec(i) for i in range(2, 5)],
                                         "bills": [{"id": 1}]})
        fw.answers["records"] = lambda args: _result(
            [_rec(i) for i in range(4, 7)] if args["module"] == "invoices" else [{"id": 1}])
        key = "invoices"
    else:
        fw.tools = [_tool("list-invoices"), _tool("list_invoices")]
        fw.answers["list-invoices"] = _result([_rec(i) for i in range(4)])
        fw.answers["list_invoices"] = _result([_rec(i) for i in range(3, 7)])
        key = "list_invoices"
    assert _run(fw).outcome == profiler.SAVED
    body = fw.saved[0]["body"]
    entity = next(e for e in body["code"]["entities"] if e["key"] == key)
    city = next(f for f in body["code"]["fields"] if f["entity"] == key and f["key"] == "city")
    assert entity["sample"] == 7 and city["distinct"] == 7 and city["fill"] == 1.0


def test_patterns_hold_three_words_at_most_rounded_to_two_places() -> None:
    values = ["Pune", "Delhi", "Goa", "Ravi Kumar", "New Delhi", "INV-0001", "ana@ex.io"]
    records = [{"id": i, "mixed": v} for i, v in enumerate(values)]
    _entity, fields = _items(_shape(("rows", records)))
    assert fields["mixed"]["patterns"] == [
        {"word": "word", "share": 0.43}, {"word": "text", "share": 0.29},
        {"word": "email", "share": 0.14}]


# ── No value, no hash, no model (§10.9) ─────────────────────────────────────


def test_no_value_of_the_fixture_reaches_the_body(fw, logs) -> None:
    fw.tools = [_tool("contacts")]
    fw.answers["contacts"] = _result(_fixture(note=True))
    out = _run(fw)
    assert out.outcome == profiler.SAVED and out.figures == 8
    seen = json.dumps([fw.saved[0]["body"], repr(out), logs.lines], ensure_ascii=False)
    texts = [*PLANTED, *[e for e in EMAILS if e and e.strip()], *[c for c in CITIES if c
             is not ABSENT], *TOKENS, "INV-0001", "5,000"]
    for value in texts:
        assert value not in seen, value


def test_the_figures_stay_out_of_the_hash(fw) -> None:
    fw.tools = [_tool("contacts")]
    fw.answers["contacts"] = _result(_fixture())
    first = _run(fw)
    other = _fixture()
    other[2]["email"] = None
    other[3]["city"] = "Bengaluru Rural"
    fw.answers["contacts"] = _result(other)
    second = _run(fw)
    assert first.outcome == profiler.SAVED and second.shape_hash == first.shape_hash
    assert second.outcome == profiler.SAME and len(fw.saved) == 1


def test_no_figure_reaches_the_decide_state(fd) -> None:
    fd.tools = [_tool("contacts")]
    fd.answers["contacts"] = _result(_fixture())
    out = _run(fd)
    assert out.outcome == profiler.SAVED and out.requests == 1 and out.figures == 7
    [call] = fd.decides
    state = call["state"]
    assert all(set(f) == {"key", "type"} for f in state["fields"].values())
    text = json.dumps(state)
    for key in FIGURE_KEYS:
        assert key not in text


# ── The size of the body and the drop order (§10.9) ─────────────────────────

_CAP = semantic_model.BODY_BYTES_MAX
_FIGURES = {"fill": 1.0, "distinct": 50, "patterns": [{"word": "number", "share": 1.0}]}


def _figure_body(target: int, figured: int | None = None,
                 figures: dict[str, Any] | None = None) -> dict[str, Any]:
    """A code body that passes ``shape_only``, grown until its jsonb text is
    past *target*. The first *figured* entities (each one when None) hold
    figures: ``sample`` 50, and *figures* on the field (by default
    ``fill``, ``distinct`` and ``patterns``)."""
    entities: list[dict[str, Any]] = []
    fields: list[dict[str, Any]] = []
    body = {"v": 1, "code": {"entities": entities, "fields": fields}, "ai": {}, "admin": {}}
    i = 0
    while semantic_model.body_bytes(body) <= target:
        key = f"e{_letters(i)}"
        # An old body: ``records`` keeps the size of each item (task 4573).
        entity: dict[str, Any] = {"key": key, "label": "L" * 80, "records": 3}
        field: dict[str, Any] = {"entity": key, "key": "amount_due", "type": "number",
                                 "label": "F" * 80}
        if figured is None or i < figured:
            entity["sample"] = 50
            field.update(copy.deepcopy(_FIGURES if figures is None else figures))
        entities.append(entity)
        fields.append(field)
        i += 1
    assert shape_only(body) is None
    return body


def _fits(body: dict[str, Any]) -> bool:
    return profiler._fits(body)


def _has_figures(body: dict[str, Any]) -> bool:
    return profiler._without_figures(body) != body


def test_a_body_too_big_with_figures_saves_it_without_them(fw, monkeypatch, logs) -> None:
    _sized_writer(fw, monkeypatch)
    plain = _big_code_body(_CAP - 40000)
    body = copy.deepcopy(plain)
    for entity in body["code"]["entities"]:
        entity["sample"] = 50
    for field in body["code"]["fields"]:
        field.update(copy.deepcopy(_FIGURES))
    assert shape_only(body) is None and semantic_model.body_bytes(body) > _CAP
    out = _write(body)
    assert out.outcome == profiler.SAVED and out.figures == 0
    assert fw.saved[0]["body"]["code"] == plain["code"]
    assert logs.named(DROPPED) == [{"event": DROPPED, "cause": "size",
                                    "fields": len(plain["code"]["fields"])}]


def test_a_bad_figure_drops_the_figures_with_cause_shape(fw, monkeypatch, logs) -> None:
    monkeypatch.setattr(profiler, "pattern_word", lambda value: "rocket")
    fw.tools = [_tool("contacts")]
    fw.answers["contacts"] = _result(_fixture())
    out = _run(fw)
    assert out.outcome == profiler.SAVED and out.figures == 0
    body = fw.saved[0]["body"]
    assert not _has_figures(body) and shape_only(body) is None
    assert logs.named(DROPPED) == [{"event": DROPPED, "cause": "shape", "fields": 7}]


def test_the_figures_go_before_the_ai_items(fd, monkeypatch, logs) -> None:
    """The code body with figures fits, and with the ``ai`` items of the
    fake decide it does not. The run saves the ``ai`` items with no figure."""
    _sized_writer(fd, monkeypatch)
    body = _figure_body(_CAP - 700)
    assert _fits(body)
    fd.script = {"purpose": _answer("deal")}
    out = _write(body)
    assert out.outcome == profiler.SAVED and out.decide == "run_cap" and out.requests >= 1
    saved = fd.saved[0]["body"]
    assert len(saved["ai"]["entities"]) == out.requests
    assert not _has_figures(saved) and out.figures == 0
    assert [line["cause"] for line in logs.named(DROPPED)] == ["size"]
    assert logs.named("connections.profiler.ai_dropped") == []


def test_new_items_over_the_cap_keep_the_copied_items_and_no_figure(
        fd, monkeypatch, logs) -> None:
    """Step 4. The copied items fit with the code body without figures. The
    new items fit neither with nor without the figures. The run saves the
    copied items and no figure."""
    _sized_writer(fd, monkeypatch)
    body = _figure_body(_CAP - 700, figured=3)
    first = body["code"]["entities"][0]["key"]
    stored = {**body, "code": {
        "entities": [{k: v for k, v in body["code"]["entities"][0].items()}],
        "fields": [f for f in body["code"]["fields"] if f["entity"] == first]},
        "ai": {"entities": [{"key": first, "purpose": "invoice", "text": "stored"}]}}
    _seed(fd, "cd" * 32, made_by="ai", body=stored)
    fd.script = {"purpose": _answer("deal")}
    out = _write(body)
    assert out.outcome == profiler.SAVED and out.decide == profiler.AI_DROPPED
    assert out.requests >= 1
    [saved] = fd.saved
    assert saved["body"]["ai"] == {"entities": [{
        "key": first, "purpose": "invoice", "text": cat.PURPOSE_MEANINGS["invoice"]}]}
    assert not _has_figures(saved["body"]) and out.figures == 0
    # The body with its figures and the copied items fits too, so a run that
    # keeps the figures in step 4 saves them, and this case fails.
    assert _fits({**body, "ai": saved["body"]["ai"]})
    assert [line["cause"] for line in logs.named(DROPPED)] == ["size"]


def test_no_item_fits_saves_the_code_body_with_its_figures(fd, monkeypatch, logs) -> None:
    """The last fallback. The copied items fit neither with nor without the
    figures. The run saves the code body of step 1 with its figures and an
    empty ``ai`` section, and logs no ``figures_dropped``."""
    _sized_writer(fd, monkeypatch)
    body = _figure_body(_CAP - 10000, figures={"fill": 1.0})
    keys = [e["key"] for e in body["code"]["entities"]]
    stored = {**body, "ai": {"entities": [{"key": k, "purpose": "invoice", "text": "stored"}
                                          for k in keys]}}
    _seed(fd, "cd" * 32, made_by="ai", body=stored)
    copied = profiler._ai_of(body, *profiler._reuse(body, stored, ask_kept=False)[:2])
    plain = profiler._without_figures(body)
    assert _fits(body) and not _fits({**plain, "ai": copied})
    out = _write(body)
    assert out.outcome == profiler.SAVED and out.requests == 0
    [saved] = fd.saved
    assert saved["body"] == body and out.figures == len(keys) > 0
    assert logs.named(DROPPED) == []


@pytest.mark.parametrize("case", ["same", "refused"])
def test_profile_figures_is_zero_with_no_saved_row(fw, monkeypatch, case) -> None:
    fw.tools = [_tool("contacts")]
    fw.answers["contacts"] = _result(_fixture())
    if case == "same":
        assert _run(fw).figures == 7
        out = _run(fw)
        assert out.outcome == profiler.SAME
    else:
        async def _refuse(*args: Any, **kw: Any) -> int:
            raise semantic_model.ModelRefused("too_big")

        monkeypatch.setattr(semantic_model, "save_draft", _refuse)
        out = _run(fw)
        assert out.outcome == "refused:model:too_big"
    assert out.figures == 0


def test_the_caps_of_section_4_2_hold_with_figures(fw) -> None:
    """A result over 64 KB gives no shape and no figure, and the plan stays
    cut to 20 calls."""
    names = [f"read_{_letters(i)}" for i in range(24)]
    fw.tools = [_tool("big"), *[_tool(n) for n in names]]
    fw.answers["big"] = _result([{"id": i, "note": "x" * 2000} for i in range(50)])
    for n in names:
        fw.answers[n] = _result(_fixture())
    out = _run(fw)
    assert out.outcome == profiler.SAVED and out.calls == profiler.MAX_CALLS
    assert out.left_out == 6 and out.figures == 7 * 19
    keys = [e["key"] for e in fw.saved[0]["body"]["code"]["entities"]]
    assert "big" not in keys and len(keys) == 19


# ── One copy and the log (§10.9, §14) ───────────────────────────────────────


def _defined(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
    return names


def test_the_gateway_defines_the_pattern_words_once() -> None:
    """``PATTERN_WORDS``, ``LENGTH_WORDS``, ``SAMPLE_FLOOR``, ``FIGURE_KEYS``,
    ``_MONEY`` and ``has_money_mark`` live in ``crm_sync/catalogue.py`` only.
    No module of ``connections/`` keeps a ``_SECRET_WORDS``, and the profiler
    reads the one list. ``routes/workflows/park.py`` keeps another list of
    another name rule, so the gateway-wide scan leaves that name out."""
    names = {"PATTERN_WORDS", "LENGTH_WORDS", "SAMPLE_FLOOR", "FIGURE_KEYS", "_MONEY",
             "has_money_mark"}
    found: dict[str, list[str]] = {}
    for path in _GATEWAY.rglob("*.py"):
        for name in _defined(path) & names:
            found.setdefault(name, []).append(str(path.relative_to(_GATEWAY)))
    assert found == {name: ["crm_sync/catalogue.py"] for name in names}
    for path in (_GATEWAY / "connections").rglob("*.py"):
        assert "_SECRET_WORDS" not in _defined(path), path.name
    assert profiler._SECRET_WORDS is cat._SECRET_WORDS
    six = {"sample", "fill", "distinct", "len_min", "len_max", "patterns"}
    assert set(cat.FIGURE_KEYS) == six
    words = ("boolean", "number", "date", "email", "web_link", "code", "word", "text", "list",
             "object")
    assert tuple(cat.PATTERN_WORDS) == words
    assert set(cat.LENGTH_WORDS) == {"email", "web_link", "word", "text"}
    assert cat.SAMPLE_FLOOR == 5


def test_no_log_event_of_the_run_holds_a_figure_key(fd, monkeypatch, logs) -> None:
    """A run with figures, a run whose figures drop, and a run of the size
    steps. No log line holds a key of ``FIGURE_KEYS``, and the event of a
    drop holds exactly its cause and one count."""
    fd.tools = [_tool("contacts")]
    fd.answers["contacts"] = _result(_fixture())
    assert _run(fd).figures == 7
    _sized_writer(fd, monkeypatch)
    fd.script = {"purpose": _answer("deal")}
    _write(_figure_body(_CAP - 700))
    monkeypatch.setattr(profiler, "pattern_word", lambda value: "rocket")
    fd.answers["contacts"] = _result([{**r, "extra": 1} for r in _fixture()])
    _run(fd)
    assert len(logs.named(DROPPED)) == 2 and logs.lines
    for line in logs.lines:
        assert not FIGURE_KEYS & set(line), line
    for line in logs.named(DROPPED):
        assert set(line) == {"event", "cause", "fields"}
