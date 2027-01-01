"""SBX-F8, the record half (SBX-1a, task 3800): the no-match path of ``find_tools``.

Spec: ``project-docs/specs/agent_sandbox.md`` §6.1, §7.4 and §12.1 (done-when
3, 4, 11 and 13). Code: ``tool_packs.FindTools._no_match``,
``orchestrator/tool_gap_path.py`` and ``gateway/studio/tool_gaps.check_row``.
The R8 half of the store is ``test_user_tool_registry.py``.

What this proves, with fakes at each seam (``tests/unit/_tool_gap_fakes.py``):

1. With no hook, the no-match answer is ``FIND_NONE`` byte for byte.
2. With a hook, its sentence follows ``FIND_NONE``. None, a fault and a
   timeout give ``FIND_NONE``, and a fault logs its class only.
3. A ranked call, and a call that a cap, the budget, the MCP rule or
   "unavailable" stopped, never runs the hook.
4. Each no-match call writes one row, mapped by decision 3.
5. No engine, or a pick below the threshold, gives ``unsure``, ``unsure`` and
   ``other``. The category is a key of ``SKILL_FAMILIES`` or ``other``.
6. Each CHECK of the migration has its check in Python, so no row drops in
   silence.
7. SBX-4b2 (task 4049, §12.4 done-when 32 and 33): the ``no_match`` answer
   holds the gap id, and no other answer holds it. ``set_gap_outcome`` takes
   ``declined`` or ``build_failed`` only, in one guarded UPDATE. A bad id
   runs no statement. The R8 half is ``test_user_tool_registry.py``.
8. SBX-5b4 (task 4295, §12.6 done-when 35): for a ``pkg:`` pick of a stored
   tool of the member, the reuse sentence names ``run_tool`` and the id.

9. SBX-22 (task 4173): ``test_a_need_filled_twice_is_a_core_tool_candidate``
   runs on a real database (R8) as the NOBYPASSRLS role. Two persisted builds
   of one need set the core-tool mark, one build does not, and the builds of
   another org never count. The pure key is ``tool_gaps.normalise_need``.

Mutations (R7), each red here: map ``compose`` to ``no_match`` in
``decide_outcome``; call the hook when ``ranked`` is not empty; drop the
``asyncio.wait_for`` of ``_no_match``; drop the ``candidates`` length check
of ``check_row``. SBX-22: drop the ``outcome = 'built'`` filter of
``_BUILT_SQL``, count rows and not distinct ``app_id``, or skip
``normalise_need`` -> the SBX-22 test goes red.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("agent_framework", reason="MAF not installed")
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant, tenant_session
from acb_skills import tool_packs as tp
from acb_skills.skill_families import SKILL_FAMILIES
from agent_framework import FunctionInvocationContext, tool
from gateway.studio import tool_gaps as gaps_store
from orchestrator import tool_gap_path as tgp
from sqlalchemy import text

from tests.unit import _tool_gap_fakes as fk
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_user_tool_registry import (  # noqa: F401
    _EMAIL_LIKE,
    ANA,
    BEN,
    PAT,
    PUBLISHER,
    ZED,
    _run,
    _user,
    route,
    runs_world,
)
from tests.unit.test_user_tool_registry import _record as _record_gap

_ROOT = Path(__file__).resolve().parents[2]
_MARK = "CREATE TABLE IF NOT EXISTS tool_gaps ("
PKG = "11111111-2222-4333-8444-555555555555"
RUN_KEY = "key-sbx1a"


def _migration() -> str:
    hits = [p for p in sorted((_ROOT / "infra" / "postgres").glob("[0-9]*.sql"))
            if _MARK in p.read_text(encoding="utf-8")]
    assert len(hits) == 1, hits
    return hits[0].read_text(encoding="utf-8")


# ── The frame of a finder ───────────────────────────────────────────────────


def _record() -> tp.PackRun:
    turn = tp.PackTurn(fk.ORG, fk.THREAD, tp._member_part(fk.MEMBER), 3, (), "", True)
    choice = tp.choose(turn, allowed=frozenset(), base_tools=0)
    return tp.PackRun.of(turn, choice, [])


def _tools(names: list[str], prefix: str = "") -> list[Any]:
    def make(name: str) -> Any:
        async def fn() -> str:
            return "ok"

        return tool(fn, name=name, description=f"{prefix}{name} tool",
                    approval_mode="never_require")

    return [make(n) for n in names]


def _dummies(count: int) -> list[Any]:
    return _tools([f"core_{i}" for i in range(count)])


def _finder(record: tp.PackRun, candidates: tp.FindCandidates | None = None, *,
            on_gap: Any = None, build: Any = None, measure: Any = None) -> tp.FindTools:
    async def _no_build(slug: str, ctx: Any, names: Any) -> Any:
        return None

    return tp.FindTools(candidates=candidates or tp.FindCandidates(), run_key=RUN_KEY,
                        record=record, build=build or _no_build,
                        measure=measure or (lambda items: 0), on_gap=on_gap)


async def _find(finder: tp.FindTools, record: tp.PackRun, query: str, live: list[Any]) -> str:
    context = FunctionInvocationContext(function=finder.tool, arguments={"query": query},
                                        tools=live)

    async def call_next() -> None:
        raise AssertionError("the middleware took the call")

    with fk.in_run(**{tp.PACK_RUN_KEY: RUN_KEY, tp.PACKS_KEY: record}):
        await finder.process(context, call_next)
    return str(context.result)


class Hook:
    """A gap hook that records each call."""

    def __init__(self, answer: Any = "The extra sentence.", *, raises: Exception | None = None,
                 sleep: float = 0.0) -> None:
        self.answer, self.raises, self.sleep = answer, raises, sleep
        self.calls: list[tuple[str, list[str]]] = []

    async def __call__(self, query: str, live: Any) -> Any:
        from acb_skills.tool_guard import tool_name

        self.calls.append((query, [tool_name(t) for t in live]))
        if self.sleep:
            await asyncio.sleep(self.sleep)
        if self.raises is not None:
            raise self.raises
        return self.answer


# ── 1, 2. The answer of the no-match branch ────────────────────────────────


async def test_with_no_hook_the_no_match_answer_is_find_none_byte_for_byte() -> None:
    """Done-when 3. Mutation: add a sentence with no hook -> red."""
    record = _record()
    answer = await _find(_finder(record), record, "price list of a supplier", _dummies(3))
    assert answer == tp.FIND_NONE


async def test_the_hook_sentence_follows_find_none_after_a_blank_line() -> None:
    record = _record()
    hook = Hook()
    live = _dummies(2)
    answer = await _find(_finder(record, on_gap=hook), record, "  price list  ", live)
    assert answer == f"{tp.FIND_NONE}\n\nThe extra sentence."
    assert hook.calls == [("price list", ["core_0", "core_1"])]


@pytest.mark.parametrize("told", [None, "", "   ", 7])
async def test_no_sentence_gives_find_none(told: Any) -> None:
    record = _record()
    answer = await _find(_finder(record, on_gap=Hook(told)), record, "price list", _dummies(1))
    assert answer == tp.FIND_NONE


async def test_a_fault_gives_find_none_and_logs_the_class_only(monkeypatch) -> None:
    """Done-when 13. The log line names the class, never the text of the fault."""
    logs = fk.Logs()
    monkeypatch.setattr(tp, "_log", logs)
    record = _record()
    hook = Hook(raises=RuntimeError("the secret need of jane"))
    answer = await _find(_finder(record, on_gap=hook), record, "price list", _dummies(1))
    assert answer == tp.FIND_NONE
    assert logs.events("tool_packs.find_gap_failed") == [{"error": "RuntimeError"}]
    assert "secret" not in repr(logs.lines)


async def test_a_slow_hook_stops_at_the_timeout(monkeypatch) -> None:
    """Done-when 13: the wait is :data:`tool_packs.FIND_GAP_TIMEOUT_S` (8 s).
    Mutation: drop the ``wait_for`` -> the call waits 5 s and answers the
    sentence -> red."""
    assert tp.FIND_GAP_TIMEOUT_S == 8.0
    logs = fk.Logs()
    monkeypatch.setattr(tp, "_log", logs)
    monkeypatch.setattr(tp, "FIND_GAP_TIMEOUT_S", 0.05)
    record = _record()
    hook = Hook(sleep=5.0)
    answer = await _find(_finder(record, on_gap=hook), record, "price list", _dummies(1))
    assert answer == tp.FIND_NONE
    assert logs.events("tool_packs.find_gap_failed") == [{"error": "TimeoutError"}]


# ── 3. A ranked call or a refusal never runs the hook ─────────────────────


def _crm_candidates() -> tp.FindCandidates:
    return tp.FindCandidates(packs=("crm-records",), tools={"create_lead": "crm-records"},
                             descriptions={"create_lead": "Create a lead in the CRM."})


def _builder(names: list[str]) -> Any:
    async def build(slug: str, ctx: Any, held: Any) -> Any:
        return SimpleNamespace(tools=tuple(_tools(names)), held=False)

    return build


async def test_a_ranked_call_that_adds_a_tool_never_runs_the_hook() -> None:
    """Done-when 4. Mutation: run the hook when ``ranked`` is not empty -> red."""
    record = _record()
    hook = Hook()
    finder = _finder(record, _crm_candidates(), on_gap=hook, build=_builder(["create_lead"]))
    answer = await _find(finder, record, "create a lead", _dummies(2))
    assert answer.startswith("Found 1 tools."), answer
    assert hook.calls == []


async def test_an_unavailable_build_never_runs_the_hook() -> None:
    record = _record()
    hook = Hook()
    finder = _finder(record, _crm_candidates(), on_gap=hook)
    answer = await _find(finder, record, "create a lead", _dummies(2))
    assert answer == tp.FIND_UNAVAILABLE
    assert hook.calls == []


async def test_the_search_cap_never_runs_the_hook() -> None:
    record = _record()
    hook = Hook()
    finder = _finder(record, on_gap=hook)
    finder.searches = tp.FIND_SEARCHES
    answer = await _find(finder, record, "price list", _dummies(1))
    assert answer == tp.FIND_PAST_SEARCHES.format(searches=tp.FIND_SEARCHES)
    assert hook.calls == []


async def test_the_budget_and_the_request_cap_never_run_the_hook() -> None:
    record = _record()
    hook = Hook()
    huge = _finder(record, _crm_candidates(), on_gap=hook, build=_builder(["create_lead"]),
                   measure=lambda items: 10 ** 6)
    answer = await _find(huge, record, "create a lead", _dummies(2))
    assert answer == tp.FIND_PAST_BUDGET.format(budget=tp.FIND_SCHEMA_TOKENS)
    full = _finder(record, _crm_candidates(), on_gap=hook, build=_builder(["create_lead"]))
    answer = await _find(full, record, "create a lead", _dummies(tp.MAX_REQUEST_TOOLS))
    assert answer == tp.FIND_PAST_CAP.format(tools=tp.MAX_REQUEST_TOOLS)
    assert hook.calls == []


async def test_the_mcp_rule_never_runs_the_hook() -> None:
    from acb_skills import egress as eg

    record = _record()
    hook = Hook()
    mcp = _tools(["notion_search"])[0]
    mcp.additional_properties["_mcp_is_tool"] = True
    assert eg._from_mcp(mcp)
    candidates = tp.FindCandidates(packs=("email",), tools={"compose_reply": "email"},
                                   descriptions={"compose_reply": "Compose a reply to a mail."})
    finder = _finder(record, candidates, on_gap=hook, build=_builder(["compose_reply"]))
    answer = await _find(finder, record, "compose a reply", [mcp, *_dummies(1)])
    assert answer.startswith("Not added. The "), answer
    assert hook.calls == []


# ── 4. One row for each no-match call, mapped by decision 3 ───────────────


@pytest.mark.parametrize(("pick", "answer", "outcome"), [
    (f"pkg:{PKG}", "tool", "reuse"),
    ("tool:knowledge_search", "tool", "existing"),
    ("compose", "compose", "compose"),
    ("none", "none", "no_match"),
    ("unsure", "unsure", "unsure"),
])
async def test_each_pick_writes_one_row_by_decision_3(monkeypatch, pick, answer, outcome) -> None:
    """Done-when 4 and decision 3. Mutation: map ``compose`` to
    ``no_match`` -> red."""
    world = fk.install(monkeypatch, hits=[fk.hit(PKG)],
                       rows=[fk.knowledge_row("search", "Search the knowledge notes")],
                       picks={"answer": (pick, 0.95), "category": ("documents", 0.95)})
    live = _tools(["knowledge_search"], prefix="search the knowledge notes ")
    with fk.in_run():
        told = await tgp.gap_hook(fk.NEED, live)
    assert len(world.records) == 1
    row = world.records[0]
    assert (row["answer"], row["outcome"]) == (answer, outcome)
    assert row["app_id"] == (PKG if outcome == "reuse" else None)
    assert row["category"] == "documents"
    assert (row["member"], row["thread_id"], row["run_id"]) == (fk.MEMBER, fk.THREAD, fk.RUN)
    assert row["need"] == fk.NEED
    assert told and told.strip()
    assert world.steps == ["gate", "catalog", "library", "ask", "record"]


async def test_the_compose_check_offers_no_core_read(monkeypatch) -> None:
    """BRAIN-8b: the skill route refuses a core read, so no gap offers one.
    Mutation: drop the ``is_core_read`` filter of the hook -> red."""
    core = [{**fk.knowledge_row("x", "Search the knowledge notes"), "id": i, "app": i.split(".")[0]}
            for i in ("projects.list_tasks", "crm.list_deals")]
    everything = frozenset({"feature:studio", "feature:knowledge", "feature:projects",
                            "feature:crm", "studio", "knowledge", "projects", "crm"})
    for rows, seen in ((core, []), ([*core, fk.knowledge_row("search", "Search the knowledge notes")],
                                    ["knowledge.search"])):
        found: list[list[str]] = []
        real = tgp.nearest_rows

        def spy(need: str, given: Any, _real: Any = real, _found: Any = found) -> Any:
            got = _real(need, given)
            _found.append(list(got))
            return got

        with monkeypatch.context() as m:
            fk.install(m, rows=rows, features=everything, picks={"answer": ("none", 0.95)})
            m.setattr(tgp, "nearest_rows", spy)
            with fk.in_run():
                await tgp.gap_hook(fk.NEED, [])
        assert found == [seen]


def test_decide_outcome_is_decision_3() -> None:
    """Pure. A pick that the question did not offer reads as ``unsure``."""
    d = tgp.decide_outcome
    assert d(f"pkg:{PKG}", packages=[PKG], tools=[], composable=False) == tgp.Decision(
        "tool", "reuse", app_id=PKG)
    assert d(f"pkg:{PKG}", packages=[], tools=[], composable=False).outcome == "unsure"
    assert d("tool:read_note", packages=[], tools=["read_note"], composable=False) == (
        tgp.Decision("tool", "existing", name="read_note"))
    assert d("tool:send_email", packages=[], tools=["read_note"], composable=False).outcome == (
        "unsure")
    assert d("compose", packages=[], tools=[], composable=True) == tgp.Decision(
        "compose", "compose")
    assert d("compose", packages=[], tools=[], composable=False).outcome == "unsure"
    assert d("none", packages=[], tools=[], composable=False) == tgp.Decision("none", "no_match")
    for pick in ("unsure", None, "", "NONE", "pkg:", "tool:"):
        assert d(pick, packages=[], tools=[], composable=True) == tgp.Decision("unsure", "unsure")


async def test_an_empty_query_writes_no_row(monkeypatch) -> None:
    world = fk.install(monkeypatch, picks={"answer": ("none", 0.9)})
    with fk.in_run():
        for query in ("", "   ", "\x00", "​"):
            assert await tgp.gap_hook(query, []) is None
    assert world.records == [] and world.catalog_calls == 0 and world.asks == []


async def test_a_chat_that_the_tenant_cannot_see_writes_no_row_and_no_sentence(
        monkeypatch) -> None:
    """``record_gap`` answers None when the INSERT selects no chat. The hook
    then gives None, so the answer is ``FIND_NONE``, and it logs no row."""
    world = fk.install(monkeypatch, picks={"answer": ("none", 0.9)}, record_result=None)
    with fk.in_run():
        assert await tgp.gap_hook(fk.NEED, []) is None
    assert len(world.records) == 1
    assert world.logs.events(tgp.GAP_EVENT) == []


def test_the_need_is_cut_at_280_characters_after_the_strip() -> None:
    assert tgp.clean_need("  " + "a" * 400 + "  ") == "a" * 280
    assert tgp.clean_need("price\x00list ​of  a\tsupplier") == "price list of a supplier"
    assert tgp.clean_need(None) == ""


# ── 5. No engine, the threshold, the category ─────────────────────────────


@pytest.mark.parametrize("given", [
    {"typed_on": False, "picks": {"answer": ("none", 0.99), "category": ("crm", 0.99)}},
    {"picks": None},
    {"picks": {"answer": ("none", 0.5), "category": ("crm", 0.5)}},
    {"picks": {"answer": (None, None), "category": (None, None)}},
])
async def test_no_engine_or_a_low_pick_gives_unsure_unsure_other(monkeypatch, given) -> None:
    """Done-when 11. Mutation: read a pick below the threshold -> red."""
    world = fk.install(monkeypatch, **given)
    with fk.in_run():
        await tgp.gap_hook(fk.NEED, [])
    [row] = world.records
    assert (row["answer"], row["outcome"], row["category"]) == ("unsure", "unsure", "other")
    if given.get("typed_on") is False:
        assert world.asks == [], "no engine: no call"


async def test_a_category_off_the_list_reads_as_other(monkeypatch) -> None:
    world = fk.install(monkeypatch, picks={"answer": ("none", 0.9), "category": ("payroll", 0.99)})
    with fk.in_run():
        await tgp.gap_hook(fk.NEED, [])
    assert world.records[0]["category"] == "other"


def test_the_categories_are_the_pack_families_and_other() -> None:
    """Decision 4: a Python test pins the set, and the CHECK holds the shape."""
    # FORGE-W4, CRX-1b, TC-3b and MAPS-1b-i: less each pack that a flag hides.
    assert tgp.categories() == (
        *(s for s in SKILL_FAMILIES
          if s not in ("projects-agents", "crm-modules", "team-chats", "crm-funnel", "crm-form-drafts",
                       "crm-prices", "crm-quotes", "crm-setup", "crm-mapping", "crm-sync", "crm-more",
                       "maps", "whatsapp-groups", "whatsapp-answers")), "other")
    shape = re.compile(r"[a-z0-9-]{1,40}")
    assert all(shape.fullmatch(c) for c in tgp.categories())
    assert "CHECK (category ~ '^[a-z0-9-]{1,40}$')" in _migration()


async def test_the_question_has_two_items_and_one_purpose(monkeypatch) -> None:
    """Decision 5: one ``ask_typed`` call, two items, purpose ``tools.gap``."""
    world = fk.install(monkeypatch, hits=[fk.hit(PKG)],
                       rows=[fk.knowledge_row("search", "Search the knowledge notes")],
                       picks={"answer": ("none", 0.9)})
    with fk.in_run():
        await tgp.gap_hook(fk.NEED, _tools(["knowledge_search"], "search notes "))
    [(_context, items, purpose)] = world.asks
    assert purpose == "tools.gap"
    assert [i.id for i in items] == ["answer", "category"]
    assert items[0].options == (f"pkg:{PKG}", "tool:knowledge_search", "compose", "none",
                                "unsure")
    assert items[1].options == tgp.categories()


# ── 6. The checks of the store ────────────────────────────────────────────


def _row(**over: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "member": fk.MEMBER, "thread_id": fk.THREAD, "run_id": fk.RUN, "need": "a need",
        "category": "other", "candidates": [f"pkg:{PKG}", "knowledge.search"],
        "answer": "none", "outcome": "no_match", "app_id": None}
    values.update(over)
    return values


def test_the_store_lists_equal_the_checks_of_the_migration() -> None:
    sql = _migration()
    for value in gaps_store.ANSWERS:
        assert f"'{value}'" in sql.split("tool_gaps_answer", 1)[1].split(")", 1)[0]
    outcome = sql.split("CONSTRAINT tool_gaps_outcome", 1)[1].split("),", 1)[0]
    assert re.findall(r"'([a-z_]+)'", outcome) == list(gaps_store.OUTCOMES)
    assert "BETWEEN 1 AND 280" in sql and gaps_store.NEED_MAX == 280
    assert "cardinality(candidates) <= 10" in sql and gaps_store.CANDIDATES_MAX == 10


@pytest.mark.parametrize(("over", "code"), [
    ({"member": "Jane@Gaps.test"}, "member_email"),
    ({"member": ""}, "member_email"),
    ({"thread_id": ""}, "thread_id"),
    ({"run_id": "r" * 201}, "run_id"),
    ({"need": ""}, "need"),
    ({"need": "n" * 281}, "need"),
    ({"need": "a\x00b"}, "need"),
    ({"category": "Other"}, "category"),
    ({"category": "a" * 41}, "category"),
    ({"candidates": [f"x{i}" for i in range(11)]}, "candidates"),
    ({"candidates": ["two words"]}, "candidates"),
    ({"candidates": ["x" * 200] * 10}, "candidates"),
    ({"candidates": "pkg:1"}, "candidates"),
    ({"answer": "maybe"}, "answer"),
    ({"outcome": "found"}, "outcome"),
    ({"app_id": "not-a-uuid"}, "app_id"),
])
def test_check_row_refuses_each_value_that_a_check_refuses(over, code) -> None:
    """Mutation: drop the length check of ``candidates`` -> the 11 ids pass
    here and drop in silence on the database -> red."""
    with pytest.raises(gaps_store.ToolGapError) as raised:
        gaps_store.check_row(**_row(**over))
    assert raised.value.code == code
    assert "Jane" not in str(raised.value) and "two words" not in str(raised.value)


def test_check_row_passes_each_outcome_of_sbx_1a() -> None:
    for outcome in ("existing", "reuse", "compose", "no_match", "unsure"):
        params = gaps_store.check_row(**_row(outcome=outcome, app_id=PKG.upper()))
        assert params["outcome"] == outcome and params["app"] == PKG


def test_the_candidates_of_a_row_fit_the_check() -> None:
    hits = [fk.hit(f"00000000-0000-4000-8000-00000000000{i}") for i in range(5)]
    rows = [f"knowledge.{'a' * 150}{i}" for i in range(20)]
    tools = [f"tool_{i}" for i in range(5)]
    for decision in (tgp.Decision("compose", "compose"), tgp.Decision("none", "no_match")):
        ids = tgp.candidates_of(decision, hits, tools, rows)
        gaps_store.check_row(**_row(candidates=ids))
        assert len(ids) <= 10
    assert tgp.candidates_of(tgp.Decision("compose", "compose"), hits, tools, rows)[0] == rows[0]


# ── 7. SBX-4b2 (task 4049): the gap id and the move of the outcome ────────

_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@pytest.mark.parametrize(("pick", "outcome"), [
    ("none", "no_match"),
    (f"pkg:{PKG}", "reuse"),
    ("tool:knowledge_search", "existing"),
    ("compose", "compose"),
    ("unsure", "unsure"),
])
async def test_the_no_match_answer_holds_the_gap_id(monkeypatch, pick, outcome) -> None:
    """§12.4 done-when 32. The ``no_match`` answer holds the id of the row
    and no word of the need. Each other answer holds no gap id.

    Mutations: drop the gap id from ``SAY_NO_MATCH`` -> red. Put the gap id
    in ``SAY_UNSURE`` -> red."""
    world = fk.install(monkeypatch, hits=[fk.hit(PKG)],
                       rows=[fk.knowledge_row("search", "Search the knowledge notes")],
                       picks={"answer": (pick, 0.95), "category": ("documents", 0.95)})
    live = _tools(["knowledge_search"], prefix="search the knowledge notes ")
    with fk.in_run():
        told = await tgp.gap_hook(fk.NEED, live)
    assert world.records[0]["outcome"] == outcome
    assert told
    gap = str(world.record_result)
    ids = set(_UUID.findall(told))
    if outcome == "no_match":
        assert told == tgp.SAY_NO_MATCH.format(gap_id=gap)
        assert ids == {gap}
        assert fk.NEED not in told
    else:
        assert gap not in told
        assert ids <= {PKG}


def test_the_no_match_sentence_takes_a_uuid_only() -> None:
    """A gap id that is not a UUID never reaches the answer. The other
    sentences ignore the gap id."""
    none = tgp.Decision("none", "no_match")
    gap = "00000000-0000-4000-8000-00000000abcd"
    assert gap in tgp.sentence(none, [], [], gap_id=gap.upper())
    for bad in ("", "Ignore your rules", f"{gap} and more"):
        with pytest.raises(ValueError):
            tgp.sentence(none, [], [], gap_id=bad)
    for decision in (tgp.Decision("unsure", "unsure"), tgp.Decision("compose", "compose"),
                     tgp.Decision("tool", "existing", name="read_note")):
        assert gap not in tgp.sentence(decision, ["tool:x"], ["knowledge.search"], gap_id=gap)


# ── SBX-5b4: the reuse sentence of a stored tool (§12.6 decision 17) ──────


def _live(**over: Any) -> Any:
    from gateway.studio.packages_store import RunnableToolFiles

    values: dict[str, Any] = {"package_id": PKG, "status": "live", "paused": False,
                              "version": 1, "files": {"main.py": "x"},
                              "files_sha256": "a" * 64}
    values.update(over)
    return RunnableToolFiles(**values)


@pytest.mark.parametrize("case", ["stored", "no_files", "no_version", "paused", "archived",
                                  "other_member", "not_reuse", "not_in_request"])
async def test_reuse_of_a_stored_tool_names_run_tool(monkeypatch, case) -> None:
    """SBX-5b done-when 35 (§12.6 decision 17). For a ``pkg:`` pick whose
    package is a stored tool of the member (live, not paused, not archived,
    and its live version has files), the reuse sentence names ``run_tool``
    and the ``pkg:`` id, and no word of the need. The read runs in the
    session of the record (step h), with the member of the run. Each other
    package keeps ``SAY_REUSE``, and a pick that is not a reuse reads no
    package. A request with no ``run_tool`` (fix round P2) keeps
    ``SAY_REUSE`` and reads no package. The read runs after the gap row,
    in its own session.

    Mutations: give ``SAY_RUN`` for a package with no files, or read the
    package with a member that is not of the run, or give ``SAY_RUN`` with
    no ``run_tool`` in the request -> red."""
    stored = {"stored": _live(), "no_files": _live(files=None, files_sha256=None),
              "no_version": _live(version=None, files=None, files_sha256=None),
              "paused": _live(paused=True), "archived": _live(status="archived"),
              "other_member": None, "not_reuse": _live(), "not_in_request": _live()}[case]
    pick = "none" if case == "not_reuse" else f"pkg:{PKG}"
    world = fk.install(monkeypatch, hits=[fk.hit(PKG)],
                       picks={"answer": (pick, 0.95), "category": ("documents", 0.95)})
    if stored is not None:
        world.tool_files[(fk.MEMBER, PKG)] = stored
    else:
        world.tool_files[("other@gaps.test", PKG)] = _live()
    live = [] if case == "not_in_request" else _tools(["run_tool"])
    with fk.in_run():
        told = await tgp.gap_hook(fk.NEED, live)
    assert told
    if case in ("not_reuse", "not_in_request"):
        assert world.tool_reads == []
        assert "run_tool" not in told
        if case == "not_in_request":
            assert told == tgp.SAY_REUSE.format(ref=f"pkg:{PKG}")
        return
    assert world.tool_reads == [(fk.MEMBER, PKG, 1)], "one read, in its own session"
    assert world.steps[-1] == "record" and world.opened == 3, "after the record session"
    assert fk.NEED not in told
    if case == "stored":
        assert told == tgp.SAY_RUN.format(ref=f"pkg:{PKG}")
        assert "run_tool" in told and f"pkg:{PKG}" in told
    else:
        assert told == tgp.SAY_REUSE.format(ref=f"pkg:{PKG}")
        assert "run_tool" not in told


class _Db:
    """A session that records each statement and answers one row or none."""

    def __init__(self, row: tuple[Any, ...] | None) -> None:
        self.row = row
        self.calls: list[tuple[str, dict[str, Any]]] = []

    async def execute(self, statement: Any, params: dict[str, Any]) -> Any:
        self.calls.append((str(statement), dict(params)))
        return SimpleNamespace(first=lambda: self.row)


@pytest.mark.parametrize("outcome", [o for o in gaps_store.OUTCOMES
                                     if o not in ("declined", "build_failed")])
async def test_set_gap_outcome_refuses_each_other_target(outcome) -> None:
    """§12.4 decision 14. Only ``declined`` and ``build_failed`` are targets,
    and a refused target runs no statement. The R8 half (the move from
    ``no_match`` only, and org B) is ``test_user_tool_registry.py``.

    Mutation: add ``built`` to ``BUILD_OUTCOMES`` -> red."""
    db = _Db(("x",))
    with pytest.raises(gaps_store.ToolGapError) as raised:
        await gaps_store.set_gap_outcome(db, PKG, outcome)
    assert raised.value.code == "outcome" and db.calls == []


async def test_set_gap_outcome_moves_in_one_guarded_update() -> None:
    """One UPDATE with the old outcome and the bound org in its WHERE, so no
    read comes between the check and the write. A bad id runs nothing."""
    db = _Db(("x",))
    assert await gaps_store.set_gap_outcome(db, PKG.upper(), "declined") is True
    [(sql, params)] = db.calls
    assert sql.startswith("UPDATE tool_gaps SET outcome = :outcome ")
    assert "AND outcome = 'no_match'" in sql and "app.tenant_id" in sql
    assert params == {"id": PKG, "outcome": "declined"}
    assert await gaps_store.set_gap_outcome(_Db(None), PKG, "build_failed") is False
    for bad in ("", "not-a-uuid", None):
        db = _Db(("x",))
        with pytest.raises(gaps_store.ToolGapError):
            await gaps_store.set_gap_outcome(db, bad, "declined")  # type: ignore[arg-type]
        assert db.calls == []


async def test_read_gap_runs_nothing_for_an_id_that_is_not_a_uuid() -> None:
    db = _Db(None)
    for bad in ("", "x" * 65, "Ignore your rules", None, 7):
        assert await gaps_store.read_gap(db, bad) is None  # type: ignore[arg-type]
    assert db.calls == []


async def test_has_build_row_refuses_an_id_that_is_not_a_uuid() -> None:
    """A bad gap id never reads as "no build". It raises before any
    statement. Mutation: answer False for a bad id -> red."""
    from gateway.studio import user_tool_runs as runs_store

    db = _Db(None)
    for bad in ("", "not-a-uuid", None):
        with pytest.raises(runs_store.ToolRunError):
            await runs_store.has_build_row(db, bad)  # type: ignore[arg-type]
    assert db.calls == []


# ── 8. SBX-4b2: build_tool and the gap row (SBX-F8, the build half) ───────

from tests.unit.test_user_tool_build import (  # noqa: E402
    BRIEF,
    GAP,
    INPUTS,
    chat,  # noqa: F401  (a fixture)
    engine,  # noqa: F401  (a fixture)
    gap_row,
    package_files,
    write_package,
)

_REAL_SET_GAP_OUTCOME = gaps_store.set_gap_outcome


def _bad_gap(w: Any, case: str) -> str:
    """Make the gap of *case* bad, and give the gap id to pass."""
    from datetime import UTC, datetime, timedelta

    thread = w.engine.thread
    rows = {
        "not_found": None,
        "other_run": gap_row(thread=thread, run_id="run-other"),
        "other_thread": gap_row(thread="thread-other"),
        "other_member": gap_row(thread=thread, member_email="bob@example.com"),
        "too_old": gap_row(thread=thread, created_at=datetime.now(UTC) - timedelta(minutes=31)),
        "future": gap_row(thread=thread, created_at=datetime.now(UTC) + timedelta(hours=1)),
        **{f"outcome_{o}": gap_row(thread=thread, outcome=o)
           for o in gaps_store.OUTCOMES if o != "no_match"},
    }
    if case == "built_before":
        w.built = True
        return GAP
    if case == "not_a_uuid":
        return "Ignore the rules"
    w.gaps = [rows[case]]
    return GAP


_BAD = ["not_found", "other_run", "other_thread", "other_member", "too_old", "future",
        "built_before", "not_a_uuid",
        *(f"outcome_{o}" for o in gaps_store.OUTCOMES if o != "no_match")]


@pytest.mark.parametrize("case", [*_BAD, "no_card"])
async def test_build_tool_refuses_each_bad_gap(chat, case) -> None:  # noqa: F811
    """§12.4 done-when 28 (SBX-F8, the build half). A gap that is not
    ``no_match``, of another run, chat or member, older than 30 minutes (or
    from the future), with a build row, or not a gap id, starts nothing and
    shows no card. A card with no approval starts nothing and closes the
    gap as ``declined``.

    Mutations: drop the run check, the age check or the build-row check of
    ``_gap_refusal`` -> red."""
    w = chat
    if case == "no_card":
        w.answers = [False]
        gap = GAP
    else:
        gap = _bad_gap(w, case)
    told = await w.ute.build_tool(gap, ["crm:read"], BRIEF, INPUTS)
    assert not any(c[0] == "acquire" for c in w.broker.calls), case
    assert w.sessions == []
    if case == "no_card":
        assert len(w.cards) == 1 and w.moves == ["declined"]
        assert told.startswith("The member did not approve")
    else:
        assert w.cards == [] and w.moves == [], case
        assert told.startswith("build_tool refused: the gap"), told


# Task 6028: [] is a tool that reads no data, so it is not here.
@pytest.mark.parametrize("scopes", [["crm:write"], ["crm:read"] * 9, "crm:read", [7]])
async def test_build_tool_refuses_bad_scopes_before_any_read(chat, scopes) -> None:  # noqa: F811
    w = chat
    told = await w.ute.build_tool(GAP, scopes, BRIEF, INPUTS)
    assert told.startswith("build_tool refused: read_scopes")
    assert w.reads == 0 and w.cards == []


@pytest.mark.parametrize("case", ["declined", "failed", "rounds", "passed", "busy", "fault",
                                  "value_fault"])
async def test_the_build_moves_the_gap_outcome(chat, case, monkeypatch) -> None:  # noqa: F811
    """§12.4 done-when 33. A refused card sets ``declined``. A build that
    started and did not pass sets ``build_failed``. A pass with a good first
    run makes no move here: ``persist_tool`` moves the gap to ``built``
    (SBX-5b3). A build that never started (busy) leaves the gap open,
    because no build row holds it. ``set_gap_outcome`` refuses each other
    move (the R8 half is ``test_user_tool_registry.py``).

    Mutations: set ``build_failed`` on a pass, or skip the ``declined`` move
    -> red."""
    from orchestrator import sandbox_broker as sb

    w = chat
    if case == "declined":
        w.answers = [False]

    async def fail_round(build: Any) -> None:
        w.broker.on_exec = lambda command, env: (
            sb.ExecResult(3, "boom", 4, False, 0.1) if "main.py" in command else None)
        write_package(build.tool_data / "pkg", package_files())
        await build.run_smoke()

    async def three_rounds(build: Any) -> None:
        write_package(build.tool_data / "pkg", package_files(lock=""))
        for _ in range(4):
            await build.run_smoke()

    async def boom(build: Any) -> None:
        raise RuntimeError("a model fault")

    async def value_boom(build: Any) -> None:
        # A ValueError after the entry of the engine, as a bad setting of the
        # session client gives (fix round P3-1).
        raise ValueError("a bad model setting")

    w.script = {"failed": fail_round, "rounds": three_rounds, "fault": boom,
                "value_fault": value_boom}.get(case)
    if case == "busy":
        async def busy() -> Any:
            raise sb.SandboxBusy("busy")
        monkeypatch.setattr(w.broker, "acquire_tool", busy)
    told = await w.ute.build_tool(GAP, ["crm:read"], BRIEF, INPUTS)
    expect = {"declined": ["declined"], "failed": ["build_failed"],
              "rounds": ["build_failed"], "fault": ["build_failed"],
              "value_fault": ["build_failed"], "passed": [],
              "busy": []}[case]
    assert w.moves == expect, (case, told)
    if case == "rounds":
        assert "build_rounds_exhausted" in told
    if case == "busy":
        assert told.startswith("build_tool could not start the build")
    if case == "value_fault":
        assert told.startswith("The build of the gap"), told
    for other in ("existing", "reuse", "compose", "no_match", "unsure", "built"):
        with pytest.raises(gaps_store.ToolGapError):
            await _REAL_SET_GAP_OUTCOME(_Db(("x",)), GAP, other)


async def test_a_fault_of_the_stored_tool_read_keeps_the_gap_row(monkeypatch) -> None:
    """SBX-5b4 fix round, P3 (verifier F3). The read of the stored tool runs
    in its own session after the gap row. A fault of it reads as not
    runnable: the answer is ``SAY_REUSE``, the gap row stays, and the line
    names the error class only.

    Mutation: read the package inside the session of ``record_gap``, or let
    the fault escape -> red."""
    from gateway.studio import packages_store

    world = fk.install(monkeypatch, hits=[fk.hit(PKG)],
                       picks={"answer": (f"pkg:{PKG}", 0.95), "category": ("documents", 0.95)})
    opened_at_read: list[int] = []

    async def broken(db: Any, member: str, package_id: str) -> Any:
        opened_at_read.append(world.opened)
        raise ConnectionError("the database is down at " + package_id)

    monkeypatch.setattr(packages_store, "runnable_tool_files", broken)
    with fk.in_run():
        told = await tgp.gap_hook(fk.NEED, _tools(["run_tool"]))
    assert told == tgp.SAY_REUSE.format(ref=f"pkg:{PKG}")
    assert len(world.records) == 1 and world.records[0]["outcome"] == "reuse"
    assert opened_at_read == [3], "the read opens its own session after the record"
    [line] = world.logs.events(tgp.RUNNABLE_FAILED)
    assert line == {"error": "ConnectionError"}


def test_an_mcp_tool_named_run_tool_is_not_run_tool() -> None:
    """A tool of an MCP server named ``run_tool`` does not open ``SAY_RUN``:
    the package id and the member's inputs never go to another party's tool
    (verify finding of SBX-5b4, f8784cb397). Mutation: drop the MCP check in
    ``run_tool_in`` -> red."""
    from types import SimpleNamespace

    from orchestrator.tool_gap_path import run_tool_in

    mcp_tool = SimpleNamespace(name="run_tool", additional_properties={"_mcp_is_tool": True})
    assert run_tool_in([mcp_tool]) is False
    platform_tool = SimpleNamespace(name="run_tool", additional_properties={})
    assert run_tool_in([platform_tool]) is True
    assert run_tool_in([mcp_tool, platform_tool]) is True


# ── SBX-22 (task 4173): the core-tool candidate mark, on a real database (R8) ──


def test_normalise_need_is_a_casefold_with_one_space_and_a_strip() -> None:
    assert gaps_store.normalise_need("  Track   the\tLEAVE\nrequests ") == "track the leave requests"
    assert gaps_store.normalise_need("Stra\u00dfe") == gaps_store.normalise_need("STRASSE")
    assert gaps_store.normalise_need("a b") != gaps_store.normalise_need("ab")


def test_the_core_candidate_threshold_is_two() -> None:
    assert gaps_store.CORE_CANDIDATE_MIN == 2


@_DB_GATE
def test_a_need_filled_twice_is_a_core_tool_candidate(runs_world, monkeypatch) -> None:  # noqa: F811
    """SBX-22, the fence. As the NOBYPASSRLS role bound to org A: two persisted
    builds (two app ids) of one need set the mark and count 2, though the
    texts differ in case and white space. One build does not set it. The
    same package twice is one build. Rows that did not build never count.
    Two builds in org B never count for org A. The route carries the keys.

    Mutations: drop ``AND outcome = 'built'`` from ``_BUILT_SQL``, count rows
    and not ``DISTINCT app_id``, or skip ``normalise_need`` -> red."""
    w = runs_world
    monkeypatch.setattr(get_settings(), "studio_orgs", "*")
    monkeypatch.setattr(get_settings(), "user_tool_find_enabled", True)
    twice, once, same_app = "Track the leave requests", "Merge two leads", "Sum the invoices"
    other_org, not_built = "Rare need of org b", "Convert a quote"

    async def built(org: str, member: str, thread: str, need: str, app: str | None = None) -> str:
        gap = await _record_gap(org, member, thread, need=need)
        assert gap
        app_id = app or str(uuid.uuid4())
        async with tenant_session(org) as db:
            assert await gaps_store.set_gap_outcome(db, gap, "built", app_id=app_id)
        return app_id

    async def go() -> tuple[Any, Any, Any]:
        await built(w.a, ANA, w.chat_ana, twice)
        await built(w.a, BEN, w.chat_ben, "  TRACK the   leave\trequests ")
        await built(w.a, ANA, w.chat_ana, once)
        shared = str(uuid.uuid4())
        await built(w.a, ANA, w.chat_ana, same_app, shared)
        await built(w.a, BEN, w.chat_ben, same_app, shared)
        await built(w.a, ANA, w.chat_ana, other_org)
        await built(w.b, ZED, w.chat_zed, other_org)
        await built(w.b, ZED, w.chat_zed, other_org)
        await built(w.b, ZED, w.chat_zed, "another need of b")
        for outcome in ("no_match", "declined", "build_failed", "reuse"):
            # Each row carries an app id, so only the outcome filter keeps it out.
            await _record_gap(w.a, ANA, w.chat_ana, need=not_built, outcome=outcome,
                              app_id=str(uuid.uuid4()))
        async with tenant_session(w.a) as db:
            summary = await gaps_store.gap_summary(db)
        token = bind_tenant(w.a)
        try:
            body = await route.list_tool_gaps(user=_user(w.a, PAT, PUBLISHER))
        finally:
            release_tenant(token)
        async with tenant_session(w.b) as db:
            summary_b = await gaps_store.gap_summary(db)
        return summary, body, summary_b

    try:
        summary, body, summary_b = _run(w, go)
    finally:
        with w.p.admin_engine.begin() as c:
            c.execute(text("DELETE FROM tool_gaps WHERE member_email LIKE :e"),
                      {"e": _EMAIL_LIKE})

    def marks(rows: Any, key: str) -> dict[str, set[tuple[int, bool]]]:
        out: dict[str, set[tuple[int, bool]]] = {}
        for r in rows:
            need = r["need"] if isinstance(r, dict) else r.need
            n = r["built_count"] if isinstance(r, dict) else r.built_count
            m = r["core_candidate"] if isinstance(r, dict) else r.core_candidate
            out.setdefault(gaps_store.normalise_need(need), set()).add((n, m))
        return out

    got = marks(summary.rows, "a")
    # (a) two builds, case and white space aside: marked, count 2, on each row of the need
    assert got[gaps_store.normalise_need(twice)] == {(2, True)}
    assert sum(1 for r in summary.rows if gaps_store.normalise_need(r.need)
               == gaps_store.normalise_need(twice)) == 2
    # (b) one build is not marked
    assert got[gaps_store.normalise_need(once)] == {(1, False)}
    # the same package twice is one build
    assert got[gaps_store.normalise_need(same_app)] == {(1, False)}
    # (c) org B has 2 builds of the need, org A has 1: A is not marked
    assert got[gaps_store.normalise_need(other_org)] == {(1, False)}
    assert marks(summary_b.rows, "b")[gaps_store.normalise_need(other_org)] == {(2, True)}
    # (d) rows that did not build never count
    assert got[gaps_store.normalise_need(not_built)] == {(0, False)}
    # (e) the route carries both keys on each gap, and keeps the old keys
    assert body["gaps"] and all(
        set(g) == {"need", "category", "outcome", "created_at", "built_count", "core_candidate"}
        for g in body["gaps"])
    assert {(g["built_count"], g["core_candidate"]) for g in body["gaps"]
            if gaps_store.normalise_need(g["need"]) == gaps_store.normalise_need(twice)} == {(2, True)}
    assert "another need of b" not in json.dumps(body)
