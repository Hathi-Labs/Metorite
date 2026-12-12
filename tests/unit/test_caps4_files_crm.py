"""CAPS-4 (task 5431, the owner table of task 5428): the CRM raises.

R7 fence of three values and their bounds in ``acb_skills.crm_tools``:

* ``MAX_ROWS`` 50 to 500 for a tool with ``page_size``. A tool page of more
  than ``ROUTE_PAGE_MAX`` rows reads route pages of ``ROUTE_PAGE_MAX``, so the
  gateway keeps its own ``le=100``. A list that a tool pages itself, with no
  ``page_size``, keeps ``LIST_PAGE`` (50): a cut page there would hide rows
  that no later page reaches.
* ``AGGREGATE_BUDGET`` 8 to 50, and ``READ_BUDGET`` 20 to 200. Each call still
  ends at ``TOOL_CALL_SECONDS``.
* The bound: one answer holds at most ``answer_chars()`` characters, the
  spill size. A cut answer says so plainly in one CUT line.

Mutations (each one fails a test here):

- ``bounded_answer`` returns *text* whole: the 500-row answer passes the
  bound (``test_a_500_row_answer_stays_bounded_and_says_so``).
- ``_get_rows`` skips its ``skip`` slice: page 2 of 150 starts at row 100,
  not 150 (``test_a_page_past_one_route_page_reads_the_right_rows``).
- ``_read_tool`` drops ``_bounded``: the list tool answers whole
  (``test_the_read_tools_carry_the_bound``).
"""
from __future__ import annotations

import asyncio
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="agent_framework not installed")

from acb_skills import crm_tools as tools


def test_the_values_and_their_bounds_are_pinned() -> None:
    from acb_common.settings import tool_result_spill_chars

    assert (tools.MAX_ROWS, tools.AGGREGATE_BUDGET, tools.READ_BUDGET) == (500, 50, 200)
    assert (tools.ROUTE_PAGE_MAX, tools.GROUP_ROWS, tools.LIST_PAGE) == (100, 50, 50)
    assert tools.answer_chars() == 56000 and tool_result_spill_chars() == 60000
    assert tools.TOOL_CALL_SECONDS == 260.0


def test_the_route_page_is_the_gateway_s() -> None:
    core = pytest.importorskip("gateway.routes.crm.core")
    agg = pytest.importorskip("gateway.routes.crm.aggregate")
    assert tools.ROUTE_PAGE_MAX == core.MAX_PAGE_SIZE
    assert tools.GROUP_ROWS == agg.MAX_GROUPS


def _rows(n: int) -> list[dict[str, Any]]:
    return [{"id": f"0f8fad5b-d9cb-469f-a165-{i:012d}", "name": f"Deal number {i} of the year",
             "status_name": "Proposal sent", "organization_name": "Acme Furniture Private Limited",
             "amount": 150000 + i, "currency": "INR", "expected_close_date": "2026-12-31",
             "owner_email": "sales.owner@fracktal.example"} for i in range(n)]


def _gateway(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]],
             calls: list[dict[str, Any]]) -> None:
    async def _get(path: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
        params = dict(params or {})
        calls.append({"path": path, **params})
        if path == "/crm/mode":
            return {"mode": "native"}
        if path.startswith("/crm/") and "page" in params:
            size = int(params["page_size"])
            start = (int(params["page"]) - 1) * size
            return {"rows": rows[start:start + size], "total": len(rows)}
        return {}

    async def _note(_slugs: Any) -> str:
        return ""

    monkeypatch.setattr(tools, "_get", _get)
    monkeypatch.setattr(tools, "_short_note", _note)


def test_a_500_row_answer_stays_bounded_and_says_so(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []
    _gateway(monkeypatch, _rows(1200), calls)
    out = asyncio.run(tools.crm_list_records("deals", page_size=500))
    reads = [c for c in calls if c["path"] == "/crm/deals"]
    assert [c["page_size"] for c in reads] == [100] * 5
    assert len(out) <= tools.answer_chars()
    last = out.splitlines()[-1]
    assert last.startswith("CUT: one answer holds at most 56,000 characters")
    shown = sum(1 for line in out.splitlines() if line.startswith("- "))
    assert 0 < shown < 500
    assert f"first {shown} of the 500 rows of this page" in last
    assert "make_document with format spreadsheet" in last
    # The page line of the whole page is gone: its page=2 would skip rows.
    assert "page=2" not in out


def test_short_rows_fit_whole_and_name_the_next_page(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []
    _gateway(monkeypatch, [{"id": f"r{i}", "name": f"D{i}"} for i in range(1200)], calls)
    monkeypatch.setattr(tools, "answer_chars", lambda: 10**6)
    out = asyncio.run(tools.crm_list_records("deals", page_size=500))
    assert out.count("\n- ") == 500
    assert out.rstrip().endswith("Showing 1-500 of 1200. Call again with page=2 for the rest.")


def test_a_page_past_one_route_page_reads_the_right_rows(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []
    _gateway(monkeypatch, [{"id": f"r{i}", "name": f"D{i}"} for i in range(1200)], calls)
    data = asyncio.run(tools._get_rows("/crm/deals", {"q": None}, 2, 150))
    names = [r["name"] for r in data["rows"]]
    assert names[0] == "D150" and names[-1] == "D299" and len(names) == 150
    assert [c["page"] for c in calls] == [2, 3]
    assert data["total"] == 1200


def test_a_short_route_page_ends_the_read(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []
    _gateway(monkeypatch, [{"id": f"r{i}", "name": f"D{i}"} for i in range(130)], calls)
    data = asyncio.run(tools._get_rows("/crm/deals", {}, 1, 500))
    assert len(data["rows"]) == 130 and [c["page"] for c in calls] == [1, 2]


def test_a_cut_closes_an_open_frame_and_counts_lines() -> None:
    from acb_skills.untrusted import UntrustedFrame

    frame = UntrustedFrame.new()
    body = "\n".join(f"line {i} " + "x" * 80 for i in range(400))
    text = f"Notes:\n{frame.open_line('CRM NOTE')}\n{body}\n{frame.close_line('CRM NOTE')}"
    out = tools.bounded_answer(text, 5000)
    assert len(out) <= 5000
    assert frame.close_line("CRM NOTE") in out
    assert out.splitlines()[-1].startswith("CUT: one answer holds at most 5,000 characters")
    assert "lines" in out.splitlines()[-1]


def test_an_answer_under_the_bound_is_unchanged() -> None:
    assert tools.bounded_answer("Deals: 2 match.\n- a\n- b", 100) == "Deals: 2 match.\n- a\n- b"


def test_the_read_tools_carry_the_bound(monkeypatch) -> None:
    calls: list[dict[str, Any]] = []
    _gateway(monkeypatch, _rows(600), calls)
    monkeypatch.setattr(tools, "answer_chars", lambda: 3000)
    out = asyncio.run(tools.crm_list_records("deals", page_size=200))
    assert len(out) <= 3000 and out.splitlines()[-1].startswith("CUT:")


def test_the_budget_line_comes_at_the_raised_budget() -> None:
    reads = tools.RunReads()
    for _ in range(tools.AGGREGATE_BUDGET):
        assert reads.spend("crm_aggregate") is None
    assert (reads.spend("crm_aggregate") or "").startswith("BUDGET:")
    for _ in range(tools.READ_BUDGET - tools.AGGREGATE_BUDGET):
        assert reads.spend("crm_list_records") is None
    assert (reads.spend("crm_get_record") or "").startswith("BUDGET:")


def _is_bounded(fn: Any) -> bool:
    return getattr(fn, "__answer_bound__", False) is True


def test_only_a_tool_with_page_size_is_cut_by_characters() -> None:
    """Fix round 1: the CUT note names ``page_size``, so a tool with no
    ``page_size`` is never cut by characters. It keeps its whole answer
    under its page of :data:`LIST_PAGE` rows, as before CAPS-4.

    Mutation: let ``_bounded`` wrap every tool, and the tools with no
    ``page_size`` fail here."""
    for name in ("crm_list_records", "crm_list_module_records"):
        assert _is_bounded(getattr(tools, name)), name
    for name in ("crm_get_record", "crm_change_history", "crm_list_owners",
                 "crm_stage_dwell", "crm_list_fields", "crm_aggregate"):
        assert not _is_bounded(getattr(tools, name)), name

    async def _long() -> str:
        return "Changes:\n" + "\n".join(f"- change {i} " + "x" * 200 for i in range(500))

    assert tools._bounded(_long) is _long
    assert "page_size" in tools.CUT_ROWS_LINE


def test_a_first_row_over_the_bound_is_cut_and_marked() -> None:
    """Fix round 1: one row line over the bound keeps a cut of that row,
    with a mark, so the answer is never empty.

    Mutation: drop the cut of the first row, and the answer shows 0 rows."""
    text = "Deals: 2 match.\n- " + "y" * 20_000 + "\n- short"
    out = tools.bounded_answer(text, 5000)
    assert len(out) <= 5000
    lines = out.splitlines()
    assert lines[1].startswith("- yyy") and lines[1].endswith(tools.LINE_CUT_MARK)
    assert "first 1 of the 2 rows" in lines[-1]
    alone = tools.bounded_answer("z" * 20_000, 5000)
    assert len(alone) <= 5000 and alone.startswith("zzz") and tools.LINE_CUT_MARK in alone


def test_a_long_head_line_leaves_room_for_rows() -> None:
    """Fix round 2: a head line over half the room is cut with a whole mark,
    so rows still fit, and the CUT note starts a line of its own.

    Mutation: drop the half-room cut of the head lines, and the answer shows
    0 rows."""
    text = "Deals: 3 match. " + "h" * 30_000 + "\n" + "\n".join(f"- row {i}" for i in range(3))
    out = tools.bounded_answer(text, 5000)
    lines = out.splitlines()
    assert len(out) <= 5000 and lines[0].endswith(tools.LINE_CUT_MARK)
    assert lines[1:4] == ["- row 0", "- row 1", "- row 2"]
    assert lines[-1].startswith("CUT:") and "first 3 of the 3 rows" in lines[-1]


def test_head_lines_that_fill_the_bound_never_cut_the_mark() -> None:
    """Fix round 2: short head lines that leave no room for a row give no
    cut row, so no part of the mark runs into the CUT note. This is the known
    limit: the note says 0 rows plainly."""
    head = "\n".join("f" * 99 for _ in range(44))  # 4,400 characters
    text = head + "\n- " + "r" * 9_000 + "\n- short"
    out = tools.bounded_answer(text, 5000)
    lines = out.splitlines()
    assert len(out) <= 5000 and lines[-1].startswith("CUT: one answer holds")
    assert "first 0 of the 2 rows" in lines[-1]
    assert all(not line.startswith("- ") for line in lines[:-1])
    assert "[cut:" not in out or out.count(tools.LINE_CUT_MARK) == out.count("[cut:")
