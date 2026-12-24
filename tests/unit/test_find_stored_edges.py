"""CI-R1b (task 4171, ``knowledge_graph.md`` §9.1): the related step reads the
stored ``kb_links`` edges too. Hermetic: the apps and the edge read are fakes.
The real SQL and the privacy of each read are in ``test_find_stored_edges_r8.py``.

The claims, each written so that a wrong build fails it:

* **Only with the flag.** With ``GRAPH_SEARCH_ORGS`` empty, no edge is read,
  and the answer is the one of FIND-3, byte for byte.
* **Opened as the member.** A stored neighbour shows only when its app's
  ``open`` returns it. A closed one leaves the answer of a world with no edge.
* **One vocabulary.** A stored neighbour takes the record code of its kind, and
  the tool prints the words of that code.
* **A live link first.** A record that a live join and a stored edge both give
  shows once, with the live code. The stored ones take the places after.
* **Fails soft.** A failed edge read gives the live answer.
* **Verified.** With ``verified``, no page kind is asked for.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.edge_vocabulary import RECORD_WORDS
from acb_skills import company_search_tools as cst
from gateway.kb_entities import graph
from gateway.retrieval import find, sources
from gateway.retrieval.sources import Hit

from tests.unit.test_company_search_recency import recency  # noqa: F401
from tests.unit.test_find_related import Graph, _install, run

TASKS = {"t-1": "Ship the Snowflake unit", "t-2": "Private follow-up"}


class Stored(Graph):
    """The fake apps of FIND-3, a tasks ``open``, and a fake ``kb_links`` read."""

    def __init__(self) -> None:
        super().__init__()
        #: ``(node kind, node id, kind, id)`` of each stored edge.
        self.edges: list[tuple[str, str, str, str]] = []
        self.edge_calls: list[tuple[list[tuple[str, str]], list[str]]] = []
        self.fail = False

    def tasks_open(self):
        async def opened(user: Any, refs: list[str]) -> list[Hit]:
            self.open_calls.append(("tasks", list(refs)))
            return [Hit(app="tasks", kind="task", id=i, title=TASKS[i], hint="Task · Ops",
                        href=f"/projects?task={i}", stamp="2026-11-11T00:00:00+00:00")
                    for r in refs if (i := r.split(":", 1)[1]) in TASKS
                    and r not in self.closed]
        return opened

    async def neighbour_edges(self, user: Any, nodes: list[tuple[str, str]], *,
                              kinds: Any, per_node: int = 30) -> list[graph.Neighbour]:
        self.edge_calls.append((list(nodes), sorted(kinds)))
        if self.fail:
            raise RuntimeError("boom")
        return [graph.Neighbour(node_kind=nk, node_id=ni, kind=k, id=i, relation="origin",
                                provenance="EXTRACTED", confidence=1.0, order=n)
                for n, (nk, ni, k, i) in enumerate(self.edges, 1)
                if (nk, ni) in nodes and k in kinds]


def _setup(monkeypatch, g: Stored) -> Stored:
    _install(monkeypatch, g)
    monkeypatch.setitem(sources.REGISTRY, "tasks", dataclasses.replace(
        sources.REGISTRY["tasks"], open=g.tasks_open()))
    monkeypatch.setattr(graph, "neighbour_edges", g.neighbour_edges)
    settings = get_settings()
    monkeypatch.setattr(settings, "find_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_search_orgs", "", raising=False)
    return g


@pytest.fixture()
def world(monkeypatch, recency) -> Stored:  # noqa: F811
    recency(True)
    g = _setup(monkeypatch, Stored())
    g.edges = [("deal", "d-1", "task", "t-1")]
    return g


def graph_on(monkeypatch, value: str = "*") -> None:
    monkeypatch.setattr(get_settings(), "graph_search_orgs", value, raising=False)


def _related(answer: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {h["id"]: h for h in answer.get("related", [])}


class TestOnlyWithTheFlag:
    def test_off_reads_no_edge_and_the_answer_is_the_one_of_find3(
            self, world, monkeypatch):
        off = run("Neuropeak order")
        assert world.edge_calls == []
        world.edges = []
        graph_on(monkeypatch)
        none = run("Neuropeak order")
        assert json.dumps(off, sort_keys=True) == json.dumps(none, sort_keys=True)

    def test_another_org_on_the_list_reads_no_edge(self, world, monkeypatch):
        graph_on(monkeypatch, "not-this-org")
        run("Neuropeak order")
        assert world.edge_calls == []


class TestTheStoredNeighbour:
    def test_it_shows_with_the_code_of_its_kind(self, world, monkeypatch):
        graph_on(monkeypatch)
        monkeypatch.setattr("gateway.retrieval.company.RELATED_PER_HIT", 10)
        answer = run("Neuropeak order")
        task = _related(answer)["t-1"]
        assert (task["edge"], task["from"], task["matched_by"]) == (
            "task_of", "deal:d-1", "related")
        assert "via" not in task
        assert world.edge_calls[0][0] == [("deal", "d-1")]
        text = cst.format_answer(answer, dated=True)
        assert f"[related: {RECORD_WORDS['task_of']} of deal:d-1]" in text

    def test_the_live_links_keep_their_places(self, world, monkeypatch):
        live = [h["id"] for h in run("Neuropeak order")["related"]]
        graph_on(monkeypatch)
        monkeypatch.setattr("gateway.retrieval.company.RELATED_PER_HIT", 10)
        on = [h["id"] for h in run("Neuropeak order")["related"]]
        assert on[: len(live)] == live
        assert "t-1" in on[len(live):]

    def test_a_record_that_a_live_join_gives_shows_once_with_the_live_code(
            self, world, monkeypatch):
        graph_on(monkeypatch)
        world.edges = [("deal", "d-1", "lead", "l-1")]
        related = run("Neuropeak order")["related"]
        leads = [h for h in related if h["id"] == "l-1"]
        assert len(leads) == 1 and leads[0]["edge"] == "lead_of"

    def test_a_closed_neighbour_leaves_no_trace(self, world, monkeypatch):
        graph_on(monkeypatch)
        monkeypatch.setattr("gateway.retrieval.company.RELATED_PER_HIT", 10)
        world.edges = [("deal", "d-1", "task", "t-2")]
        world.closed.add("task:t-2")
        closed = run("Neuropeak order")
        world.edges, world.closed = [], set()
        none = run("Neuropeak order")
        assert json.dumps(closed, sort_keys=True) == json.dumps(none, sort_keys=True)
        assert "t-2" not in json.dumps(closed) and TASKS["t-2"] not in json.dumps(closed)

    def test_a_closed_neighbour_leaves_no_trace_in_explain(self, world, monkeypatch):
        """Review P1: the trace rows of explain must not show that a source
        ran an open for a hidden stored neighbour."""
        graph_on(monkeypatch)
        world.edges = [("deal", "d-1", "task", "t-2")]
        world.closed.add("task:t-2")
        closed = run("Neuropeak order", explain=True)
        world.edges, world.closed = [], set()
        none = run("Neuropeak order", explain=True)

        def bare(answer: dict[str, Any]) -> str:
            # The ms of each row is a time, so it differs run to run.
            text = json.dumps(answer, sort_keys=True)
            return __import__("re").sub(r'"ms": [0-9]+', '"ms": 0', text)

        assert bare(closed) == bare(none)

    def test_no_mail_kind_is_asked(self, world, monkeypatch):
        """Review P2: the live mail lanes read the member's own mail. Org-wide
        stored mail edges would fill the cap of a busy company."""
        graph_on(monkeypatch)
        run("Neuropeak order")
        assert "email" not in world.edge_calls[0][1]

    def test_only_kinds_that_a_source_opens_for_the_member_are_asked(
            self, world, monkeypatch):
        graph_on(monkeypatch)
        run("Neuropeak order")
        kinds = world.edge_calls[0][1]
        assert "task" in kinds and "entity" not in kinds and "meeting" not in kinds
        assert set(kinds) <= {k for s in sources.REGISTRY.values()
                              if s.open is not None for k in s.kinds}

    def test_a_failed_edge_read_gives_the_live_answer(self, world, monkeypatch):
        live = run("Neuropeak order")
        graph_on(monkeypatch)
        world.fail = True
        assert json.dumps(run("Neuropeak order"), sort_keys=True) == json.dumps(
            live, sort_keys=True)


class TestTheSorting:
    def test_add_stored_drops_a_chosen_ref_a_linked_record_and_a_bad_kind(self):
        links = {"deal:d-1": [("lead_of", "lead:l-1")], "deal:d-2": []}
        find.add_stored(["deal:d-1", "deal:d-2"], links, [
            ("deal:d-1", "lead:l-1"), ("deal:d-1", "deal:d-2"),
            ("deal:d-1", "nothing:x"), ("deal:d-9", "task:t-1"),
            ("deal:d-2", "task:t-1"), ("deal:d-2", "page:p-1"),
        ])
        assert links == {"deal:d-1": [("lead_of", "lead:l-1")],
                         "deal:d-2": [("task_of", "task:t-1"), ("page_of", "page:p-1")]}


def test_verified_asks_for_no_page(monkeypatch):
    from gateway.retrieval import company

    g = Stored()
    graph_on(monkeypatch)
    monkeypatch.setattr(graph, "neighbour_edges", g.neighbour_edges)
    user = __import__("tests.unit.test_company_search_sources", fromlist=["member"]).member(
        *__import__("tests.unit.test_company_search_sources", fromlist=["ALL"]).ALL)
    for key in ("knowledge", "tasks"):
        monkeypatch.setitem(sources.REGISTRY, key, dataclasses.replace(
            sources.REGISTRY[key], gate=None))

    async def go(verified: bool) -> list[str]:
        await company._stored_edges(user, ["deal:d-1"],
                                    asyncio.get_running_loop().time() + 5, verified=verified)
        return g.edge_calls[-1][1]

    assert "page" in asyncio.run(go(False))
    assert "page" not in asyncio.run(go(True))
