"""CAPS-4 (task 5431, the owner table of task 5428): the Salesforce mirror.

R7 fence of the values and their bounds:

* ``salesforce_mirror_read.MAX_LIMIT`` 50 to 1,000.
* ``mirror_tools.SPILLED_ANSWER_BYTES`` (1 MiB) is the answer cap only when
  the spill covers the run (``Binding.spill``, from
  ``_tool_injection.spill_covers`` at the attach). Else the cap stays
  ``MAX_ANSWER_BYTES`` (32 KiB), because that answer goes into the prompt.
  1 MiB fits the spill store (``MAX_STORED_CHARS``, 2,000,000 characters).
* ``sum_field``: Postgres adds one number field (R8 in
  ``test_mirror_chat_r8.py::test_caps4_a_sum_is_exact_and_server_side``).

Mutations (each one fails a test here):

- ``Binding.cap`` gives ``SPILLED_ANSWER_BYTES`` with no spill:
  ``test_an_answer_with_no_spill_keeps_32_kib``.
- ``attach`` builds the binding with no ``spill``:
  ``test_the_attach_reads_the_spill_rule``.
- ``count_answer`` drops ``rest_sum``: ``test_a_count_answer_holds_the_sums``.
- ``Binding.limit`` returns *asked* with no spill:
  ``test_with_no_spill_a_read_takes_at_most_50_records``.
- ``check_sum_field`` skips the percent or the currency check:
  ``test_a_percent_or_a_mixed_currency_sum_is_refused``.

Fix round 1: with no spill, a read takes at most ``INLINE_LIMIT`` (50)
records, in the schema and at the call. A ``percent`` field is never added.
A ``currency`` field on an object with ``CurrencyIsoCode`` is added only
when the count groups by that field.
"""
from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")
pytest.importorskip("gateway.crm_sync.salesforce_mirror_read", reason="gateway not installed")

from acb_common import jsonb_casts
from acb_skills import tool_result_spill
from gateway.crm_sync import salesforce_mirror_read as reader
from orchestrator import mirror_tools

_BLOCK = re.compile(r"<<<TOOL DATA ([0-9a-f]+)>>>\n(.*)\n<<<END TOOL DATA \1>>>", re.DOTALL)


def _body(answer: str) -> dict[str, Any]:
    found = _BLOCK.search(answer)
    assert found is not None, answer[:300]
    return json.loads(found.group(2))


def _page(n: int) -> Any:
    records = tuple({"Id": f"006{i:012d}", "Name": f"Opportunity {i}",
                     "Description": "x" * 900} for i in range(n))
    return reader.Page(object="Opportunity", as_of=None, fields=(), records=records,
                       afters=tuple(f"a{i}" for i in range(n)), more=False)


def test_the_values_are_pinned() -> None:
    assert reader.MAX_LIMIT == 1_000 and reader.check_limit(5_000) == 1_000
    assert (mirror_tools.MAX_ANSWER_BYTES, mirror_tools.SPILLED_ANSWER_BYTES) == (
        32 * 1024, 1024 * 1024)
    # The spill store keeps a whole spilled answer.
    assert mirror_tools.SPILLED_ANSWER_BYTES < tool_result_spill.MAX_STORED_CHARS


def test_an_answer_with_no_spill_keeps_32_kib() -> None:
    binding = mirror_tools.Binding(org="o", member="m", has=lambda _p: True)
    assert binding.cap == mirror_tools.MAX_ANSWER_BYTES
    text, held = mirror_tools.page_answer(_page(1_000), binding.cap)
    assert len(text.encode("utf-8")) <= 32 * 1024 and 0 < held < 1_000
    body = _body(text)
    assert body["more"] is True and body["after"] == f"a{held - 1}"


def test_a_spilled_answer_holds_1_000_records_under_1_mib() -> None:
    binding = mirror_tools.Binding(org="o", member="m", has=lambda _p: True, spill=True)
    assert binding.cap == mirror_tools.SPILLED_ANSWER_BYTES
    text, held = mirror_tools.page_answer(_page(1_000), binding.cap)
    assert held == 1_000 and len(text.encode("utf-8")) <= 1024 * 1024
    assert _body(text)["more"] is False


def test_a_count_answer_holds_the_sums() -> None:
    counted = reader.Counted(object="Opportunity", as_of=None, total=12,
                             group_by="StageName", groups=(("Won", 3), ("Lost", 3)), rest=6,
                             sum_field="Amount", sum="3450000", summed=12,
                             group_sums=("1050000", "525000"))
    body = _body(mirror_tools.count_answer(counted))
    assert (body["sum_field"], body["sum"], body["summed"]) == ("Amount", "3450000", 12)
    assert [g["sum"] for g in body["groups"]] == ["1050000", "525000"]
    assert body["rest_sum"] == "1875000" and body["rest"] == 6
    plain = reader.Counted(object="Opportunity", as_of=None, total=12)
    assert "sum" not in _body(mirror_tools.count_answer(plain))


def test_a_sum_of_a_text_field_is_refused() -> None:
    defs = [reader.Field("Amount", "Amount", "currency"), reader.Field("Name", "Name", "string")]
    assert reader.check_sum_field("Amount", defs) == ("Amount", reader.NO_CURRENCY_FIELD)
    assert reader.check_sum_field(None, defs) == (None, "")
    for bad in ("Name", "Nope", 5):
        with pytest.raises(reader.Refused):
            reader.check_sum_field(bad, defs)
    # DATA-3e: the sum reads a number by the one rule of jsonb_casts.
    shape = jsonb_casts.NUMBER_TEXT.strip("'")
    assert jsonb_casts.NUMBER_TEXT in reader._MEASURE
    assert re.fullmatch(shape, "1234.50") and not re.fullmatch(shape, "1e9")


def test_the_count_tool_takes_sum_field() -> None:
    binding = mirror_tools.Binding(org="o", member="m", has=lambda _p: True)
    tools = {t.name: t for t in mirror_tools.build_tools(binding)}
    read = tools[mirror_tools.READ_TOOL]
    count = tools[mirror_tools.COUNT_TOOL]
    schema = read.input_model if isinstance(read.input_model, dict) else read.parameters()
    assert schema["properties"]["limit"]["maximum"] == mirror_tools.INLINE_LIMIT == 50
    spilled = mirror_tools.build_tools(mirror_tools.Binding(
        org="o", member="m", has=lambda _p: True, spill=True))
    wide = {t.name: t for t in spilled}[mirror_tools.READ_TOOL]
    wide_schema = wide.input_model if isinstance(wide.input_model, dict) else wide.parameters()
    assert wide_schema["properties"]["limit"]["maximum"] == reader.MAX_LIMIT
    counted = count.input_model if isinstance(count.input_model, dict) else count.parameters()
    assert "sum_field" in counted["properties"]


async def test_the_attach_reads_the_spill_rule(monkeypatch) -> None:
    from agent_framework import Agent
    from orchestrator import _maf_mcp, _tool_injection

    built: list[Any] = []
    monkeypatch.setattr(mirror_tools, "flags_on", lambda _org: True)
    monkeypatch.setattr(mirror_tools, "_refuses_cards", lambda: False)

    async def _yes(_caller: Any) -> bool:
        return True

    monkeypatch.setattr(reader, "attachable", _yes)
    monkeypatch.setattr(_maf_mcp, "_names_held", lambda _agent: set())
    monkeypatch.setattr(mirror_tools, "build_tools", lambda b: built.append(b) or ())
    agent = Agent(client=object(), name="orchestrator", instructions="x")  # type: ignore[arg-type]
    agent.default_options = {"tools": []}
    for covered in (True, False):
        monkeypatch.setattr(_tool_injection, "spill_covers", lambda _a, c=covered: c)
        await mirror_tools.attach(agent, org="o", member="m", has=lambda _p: True)
        assert built[-1].spill is covered


def test_with_no_spill_a_read_takes_at_most_50_records(monkeypatch) -> None:
    seen: list[Any] = []

    async def _read(_caller: Any, _obj: Any, _filters: Any, _fields: Any, limit: Any,
                    _after: Any) -> Any:
        seen.append(limit)
        return _page(1)

    monkeypatch.setattr(reader, "read_records", _read)
    monkeypatch.setattr(mirror_tools, "_caller", lambda _b: object())
    for spill, asked, sent in ((False, 1_000, 50), (False, 20, 20), (True, 1_000, 1_000),
                               (False, "x", "x")):
        binding = mirror_tools.Binding(org="o", member="m", has=lambda _p: True, spill=spill)
        read = {t.name: t for t in mirror_tools.build_tools(binding)}[mirror_tools.READ_TOOL]
        asyncio.run(read.func(source="salesforce", object="Opportunity", limit=asked))
        assert seen[-1] == sent


def test_a_percent_or_a_mixed_currency_sum_is_refused() -> None:
    plain = [reader.Field("Amount", "Amount", "currency"),
             reader.Field("Probability", "Probability", "percent"),
             reader.Field("Quantity", "Quantity", "double")]
    multi = [*plain, reader.Field(reader.CURRENCY_FIELD, "Currency", "picklist")]
    with pytest.raises(reader.Refused) as percent:
        reader.check_sum_field("Probability", plain)
    assert percent.value.code == reader.SUM_PERCENT
    with pytest.raises(reader.Refused) as mixed:
        reader.check_sum_field("Amount", multi, "StageName")
    assert mixed.value.code == reader.MIXED_CURRENCY
    assert reader.check_sum_field("Amount", multi, reader.CURRENCY_FIELD) == (
        "Amount", reader.BY_CURRENCY)
    # A number field that is no currency adds with no note, also in that org.
    assert reader.check_sum_field("Quantity", multi) == ("Quantity", "")
    assert mirror_tools.refusal_text(reader.SUM_PERCENT) == mirror_tools.SUM_PERCENT_TEXT
    assert "more than one currency" in mirror_tools.refusal_text(reader.MIXED_CURRENCY)
    assert "Group by CurrencyIsoCode" in mirror_tools.MIXED_CURRENCY_TEXT


def test_a_count_answer_names_the_currency_note() -> None:
    for note, text in ((reader.NO_CURRENCY_FIELD, mirror_tools.NO_CURRENCY_NOTE),
                       (reader.BY_CURRENCY, mirror_tools.BY_CURRENCY_NOTE)):
        counted = reader.Counted(object="Opportunity", as_of=None, total=2,
                                 sum_field="Amount", sum="30", summed=2, sum_note=note)
        assert _body(mirror_tools.count_answer(counted))["sum_note"] == text
    # Fix round 2: grouped by currency, no whole sum and no rest_sum.
    by = reader.Counted(object="Opportunity", as_of=None, total=12,
                        group_by=reader.CURRENCY_FIELD, groups=(("INR", 8), ("USD", 3)),
                        rest=1, sum_field="Amount", sum="999", summed=12,
                        group_sums=("800", "150"), sum_note=reader.BY_CURRENCY)
    out = mirror_tools.count_answer(by)
    body = _body(out)
    assert "sum" not in body and "rest_sum" not in body and "999" not in out
    assert [(g["value"], g["sum"]) for g in body["groups"]] == [("INR", "800"), ("USD", "150")]
    bare = reader.Counted(object="Opportunity", as_of=None, total=2, sum_field="Quantity",
                          sum="3", summed=2)
    assert "sum_note" not in _body(mirror_tools.count_answer(bare))
