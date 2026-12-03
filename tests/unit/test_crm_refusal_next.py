"""A refused total gets ONE repair (WS-SEM SEM-4, task 3734).

Spec: ``project-docs/specs/semantic_model.md`` §5 step 10 and §10.2 row
SEM-4. Database-free, through the real ``crm_aggregate`` tool and the read
budget of a run, with a fake gateway.

1. The first refusal of a query keeps its "Next:" line, which asks one fix.
2. The second refusal of the same query says: tell the member, call no more.
   A 422 and a 404 count.
3. A total of the query that answers sets its count back.
4. Another entity or measure has its own count. A refusal that is no 422 or
   404 does not count, a hint of the gateway does not count, and another tool
   does not count.

The route half of the refusal words is in ``test_semantic_refusal_r8.py``.

Non-vacuity (each mutation was run once, and the named test went red):

* never pop ``reads.refused``: ``test_an_answered_total_sets_the_count_back``
  fails;
* count a refusal of any status: ``test_a_timeout_is_no_repair`` fails;
* count by the run, not the query:
  ``test_another_query_has_its_own_repair`` fails;
* drop the ``is_refusal`` check: ``test_a_hint_of_the_gateway_is_no_refusal``
  fails.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("httpx")

from acb_skills import crm_tools

from tests.unit.test_crm_answer_consistency import _no_note, run_holder  # noqa: F401


@pytest.fixture()
def gateway(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """``state["status"]`` is the status that the total refuses with, or None
    for an answer."""
    state: dict[str, Any] = {"status": 422, "code": None}

    async def _get(path: str, params: dict | None = None) -> Any:
        if path == "/crm/aggregate" and state["status"] is not None:
            raise crm_tools._GatewayError(
                f"CRM GET /crm/aggregate failed ({state['status']})", state["code"],
                detail="'Nope' is not a field of module:Invoices.",
                status=state["status"], route="/crm/aggregate")
        if path == "/crm/aggregate":
            return {"total": 10, "records": 1, "groups": []}
        return {}

    monkeypatch.setattr(crm_tools, "_get", _get)
    monkeypatch.setattr(crm_tools, "_short_note", _no_note)
    return state


async def _total() -> str:
    return await crm_tools.crm_aggregate("module:Invoices", measure="sum", field="Nope")


async def test_the_first_refusal_asks_for_one_fix(run_holder: Any, gateway: dict) -> None:
    out = await _total()
    assert out.startswith("Refused:"), out
    assert crm_tools.REPAIR_SPENT_NEXT not in out
    assert "call the tool once more" in out, out


async def test_the_second_refusal_in_a_row_stops_the_repair(
    run_holder: Any, gateway: dict,
) -> None:
    await _total()
    out = await _total()
    assert out.startswith("Refused:"), out
    assert out.endswith(crm_tools.REPAIR_SPENT_NEXT), out
    assert "call the tool once more" not in out, out
    # The words of the gateway stay, so the model can say what failed.
    assert "'Nope' is not a field of module:Invoices." in out, out
    assert (await _total()).endswith(crm_tools.REPAIR_SPENT_NEXT)


async def test_an_answered_total_sets_the_count_back(
    run_holder: Any, gateway: dict,
) -> None:
    await _total()
    gateway["status"] = None
    assert "Refused" not in await _total()
    gateway["status"] = 422
    assert crm_tools.REPAIR_SPENT_NEXT not in await _total()
    assert list(run_holder.reads.refused.values()) == [1]


async def test_another_query_has_its_own_repair(run_holder: Any, gateway: dict) -> None:
    await _total()
    await _total()
    other = await crm_tools.crm_aggregate("module:Orders", measure="sum", field="Nope")
    assert crm_tools.REPAIR_SPENT_NEXT not in other, other
    counted = await crm_tools.crm_aggregate("module:Invoices", measure="count")
    assert crm_tools.REPAIR_SPENT_NEXT not in counted, counted
    assert (await _total()).endswith(crm_tools.REPAIR_SPENT_NEXT)


async def test_a_missing_module_counts(run_holder: Any, gateway: dict) -> None:
    gateway["status"] = 404
    await _total()
    assert (await _total()).endswith(crm_tools.REPAIR_SPENT_NEXT)


async def test_a_hint_of_the_gateway_is_no_refusal(
    run_holder: Any, gateway: dict,
) -> None:
    """An overlay answer tells the model which module to call. It is no
    refusal, so it spends no repair and gets no stop line."""
    gateway["code"] = "overlay_filter"
    first, second = await _total(), await _total()
    assert not first.startswith("Refused:"), first
    assert crm_tools.REPAIR_SPENT_NEXT not in first + second
    assert run_holder.reads.refused == {}


async def test_a_timeout_is_no_repair(run_holder: Any, gateway: dict) -> None:
    gateway["status"] = 503
    await _total()
    await _total()
    assert run_holder.reads.refused == {}
    gateway["status"] = 422
    assert crm_tools.REPAIR_SPENT_NEXT not in await _total()


async def test_another_read_does_not_count(run_holder: Any, gateway: dict) -> None:
    await _total()
    await crm_tools.crm_list_fields("module:Invoices")
    assert list(run_holder.reads.refused.values()) == [1]


async def test_a_run_with_no_holder_keeps_the_gateway_words(gateway: dict) -> None:
    await _total()
    assert crm_tools.REPAIR_SPENT_NEXT not in await _total()
