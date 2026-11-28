"""KG-7 (task 792, D-FIND-3, ``knowledge_graph.md`` §9.1): the card mode of
``resolve_name``. One sure record, and the records that link to it in every
app, in one call. Hermetic: the apps are fakes. The real reads, and that a
hidden record never shows on a card, are in ``test_find_stored_edges_r8.py``.

The claims, each written so that a wrong build fails it:

* **Only with the flag.** With ``GRAPH_SEARCH_ORGS`` empty, ``card=true``
  changes nothing, byte for byte, and no related step runs.
* **One sure record only.** The card comes for the verdicts ``one`` and
  ``partial``, and for a kind that rung 4 follows. Else ``card`` is None, and
  the tool says to ask which record.
* **No trace.** The card holds the ref of the record and the related records
  that the step opened as the member. No alias and no name of its own.
* **One tool.** The card form keeps the name ``resolve_name``, the cap of its
  description, and the orchestrator gives it only to an org of the flag.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from acb_common import get_settings
from acb_skills import company_search_tools as cst
from gateway.retrieval import company, names
from gateway.retrieval.sources import Hit

from tests.unit.test_company_search_sources import ALL, member
from tests.unit.test_resolve_name_tool import PERSON, apps  # noqa: F401


def ask(name: str, card: bool = False) -> dict[str, Any]:
    return asyncio.run(names.resolve_names(name=name, kinds=None, card="true" if card else "",
                                           user=member(*ALL)))


@pytest.fixture()
def spy(monkeypatch) -> list[tuple[str, list[str]]]:
    calls: list[tuple[str, list[str]]] = []

    async def related(user: Any, anchor: Hit, words: list[str]) -> tuple[list[Hit], bool, bool]:
        calls.append((f"{anchor.kind}:{anchor.id}", words))
        return [Hit(app="tasks", kind="task", id="t-1", title="Ship the unit", hint="Task · Ops",
                    href="/projects?task=t-1", matched_by="related", from_=f"person:{anchor.id}",
                    edge="task_of", covers=0, of=1)], True, False

    monkeypatch.setattr(company, "card_related", related)
    return calls


def graph_on(monkeypatch, value: str = "*") -> None:
    monkeypatch.setattr(get_settings(), "graph_search_orgs", value, raising=False)


class TestOnlyWithTheFlag:
    def test_off_card_changes_nothing(self, apps, spy, monkeypatch):  # noqa: F811
        graph_on(monkeypatch, "")
        assert json.dumps(ask("Gitanjali Rao", card=True), sort_keys=True) == json.dumps(
            ask("Gitanjali Rao"), sort_keys=True)
        assert spy == []

    def test_on_without_card_changes_nothing(self, apps, spy, monkeypatch):  # noqa: F811
        graph_on(monkeypatch)
        assert "card" not in ask("Gitanjali Rao")
        assert spy == []


class TestOneSureRecord:
    def test_one_person_gets_a_card(self, apps, spy, monkeypatch):  # noqa: F811
        graph_on(monkeypatch)
        answer = ask("Gitanjali Rao", card=True)
        assert answer["verdict"] == "one"
        assert answer["card"]["of"] == f"person:{PERSON}"
        assert [h["id"] for h in answer["card"]["related"]] == ["t-1"]
        assert spy == [(f"person:{PERSON}", ["gitanjali", "rao"])]
        assert set(answer["card"]) == {"of", "related", "loaded"}
        assert answer["card"]["loaded"] is True

    def test_several_records_get_no_card(self, apps, spy, monkeypatch):  # noqa: F811
        graph_on(monkeypatch)
        answer = ask("Sharat Satyanarayana", card=True)
        assert answer["verdict"] != "one"
        assert answer["card"] == {"of": None, "reason": "verdict"} and spy == []

    def test_a_failed_step_gives_an_empty_card(self, apps, monkeypatch):  # noqa: F811
        graph_on(monkeypatch)

        async def boom(*_a: Any, **_k: Any) -> list[Hit]:
            raise RuntimeError("down")

        monkeypatch.setattr(company, "card_related", boom)
        assert ask("Gitanjali Rao", card=True)["card"] == {
            "of": f"person:{PERSON}", "related": [], "loaded": False}

    def test_a_kind_with_no_card_says_so(self, apps, spy, monkeypatch):  # noqa: F811
        """Review P1: a saved name or a member is one sure record with no
        card. The card says the kind, never "ask which"."""
        graph_on(monkeypatch)
        answer = {"verdict": "one", "rows": [
            {"app": "profile", "kind": "alias", "id": "a@x.test", "name": "Boss",
             "href": "", "match": "alias"}]}
        card = asyncio.run(names.card_of(member(*ALL), answer, "Boss"))
        assert card == {"of": None, "reason": "kind"} and spy == []

    def test_only_an_exact_row_anchors_a_card(self, apps, spy, monkeypatch):  # noqa: F811
        """A near row never anchors a card, even beside an exact row of a
        kind with no card (verifier gap)."""
        graph_on(monkeypatch)
        answer = {"verdict": "one", "rows": [
            {"app": "profile", "kind": "alias", "id": "a@x.test", "name": "Boss",
             "href": "", "match": "alias"},
            {"app": "crm", "kind": "contact", "id": "c-9", "name": "Bos",
             "href": "/crm", "match": "near"}]}
        card = asyncio.run(names.card_of(member(*ALL), answer, "Boss"))
        assert card == {"of": None, "reason": "kind"} and spy == []

    def test_card_maybe_is_no_card_and_no_422(self, apps, spy, monkeypatch):  # noqa: F811
        """Review P2: `card` is plain text, so FastAPI checks nothing first."""
        graph_on(monkeypatch)
        answer = asyncio.run(names.resolve_names(
            name="Gitanjali Rao", kinds=None, card="maybe", user=member(*ALL)))
        assert "card" not in answer and spy == []


class TestTheText:
    def test_the_card_prints_its_block_and_the_bracket(self, apps, spy, monkeypatch):  # noqa: F811
        graph_on(monkeypatch)
        text = cst.format_card(ask("Gitanjali Rao", card=True))
        lines = text.splitlines()
        at = lines.index(cst.CARD_HEADER)
        assert lines[at + 1] == "Linked: 1 task."
        assert lines[at + 2].startswith("- «Ship the unit»")
        assert lines[at + 2].endswith(f"[related: a task of person:{PERSON[:8]}…]")

    def test_no_card_tells_the_model_to_ask(self):
        def text(card: Any) -> str:
            return cst.format_card({"verdict": "one", "rows": [], "card": card})

        assert text({"of": None, "reason": "verdict"}).endswith(cst.CARD_NONE)
        assert text({"of": None, "reason": "kind"}).endswith(cst.CARD_KIND)
        assert text(None).endswith(cst.CARD_OFF)
        assert text({"of": "person:x", "related": [], "loaded": True}).endswith(cst.CARD_EMPTY)

    def test_a_card_that_did_not_load_never_says_nothing_links(self):
        """Review P1 (FIND-4): a failed or late step gives the partial line,
        with or without records, and never the empty line."""
        hit = {"kind": "task", "id": "t-1", "title": "T", "hint": "Task", "href": "/",
               "from": "person:p-1", "edge": "task_of", "matched_by": "related"}
        for related in ([], [hit]):
            got = cst.format_card({"verdict": "one", "rows": [], "card": {
                "of": "person:p-1", "related": related, "loaded": False}})
            assert got.endswith(cst.CARD_PARTIAL) and cst.CARD_EMPTY not in got


class TestOneTool:
    def test_the_card_form_keeps_the_name_and_the_cap(self):
        fn = cst.resolve_name_card
        assert fn.__name__ == "resolve_name"
        assert len(fn.__doc__ or "") <= 1082
        assert fn.__tool_risk__ == cst.resolve_name.__tool_risk__

    def test_card_on_reads_the_one_reader(self, monkeypatch):
        graph_on(monkeypatch, "")
        assert cst.card_on("org-1") is False
        graph_on(monkeypatch, "org-1")
        assert cst.card_on("org-1") is True and cst.card_on("org-2") is False

    def test_the_orchestrator_gives_the_card_form_only_with_the_flag(self):
        from pathlib import Path

        src = (Path(__file__).resolve().parents[2]
               / "apps/services/orchestrator/orchestrator/agents.py").read_text(encoding="utf-8")
        assert "resolve_name_card if card_on(organization_id) else resolve_name" in src


class TestTheRealStep:
    def test_card_related_runs_rung_four_on_the_one_record(self, monkeypatch, recency):  # noqa: F811
        """The real step on the fake graph of FIND-3: a deal's live links and
        a stored task, more than the 3 of the search, and a closed record never."""
        from tests.unit.test_find_stored_edges import Stored, _setup

        recency(True)
        g = _setup(monkeypatch, Stored())
        graph_on(monkeypatch)
        g.edges = [("deal", "d-1", "task", "t-1"), ("deal", "d-1", "task", "t-2")]
        g.closed.add("task:t-2")
        anchor = Hit(app="crm", kind="deal", id="d-1", title="", hint="", href="")
        got, loaded, _cut = asyncio.run(company.card_related(member(*ALL), anchor, ["neuropeak"]))
        assert loaded is True
        ids = [h.id for h in got]
        assert "t-1" in ids and "t-2" not in ids
        assert len(ids) > company.RELATED_PER_HIT
        # The cap of the card (R7): many stored edges give at most CARD_PER_HIT.
        from tests.unit import test_find_stored_edges as fse

        for n in range(40):
            monkeypatch.setitem(fse.TASKS, f"t-x{n}", f"Task {n}")
        g.edges = [("deal", "d-1", "task", f"t-x{n}") for n in range(40)]
        many, _loaded, many_cut = asyncio.run(company.card_related(member(*ALL), anchor, ["neuropeak"]))
        assert len(many) == company.CARD_PER_HIT == 12
        assert many_cut is True
        assert all(h.from_ == "deal:d-1" for h in got)


    def test_a_failed_edge_read_marks_the_card_not_loaded(self, monkeypatch, recency):  # noqa: F811
        """KG-7 delta review: a stored read that fails at once must not read as
        a full answer."""
        from gateway.kb_entities import graph

        from tests.unit.test_find_stored_edges import Stored, _setup

        recency(True)
        _setup(monkeypatch, Stored())
        graph_on(monkeypatch)

        async def boom(*_a: Any, **_k: Any) -> list[Any]:
            raise RuntimeError("db down")

        monkeypatch.setattr(graph, "neighbour_edges", boom)
        anchor = Hit(app="crm", kind="deal", id="d-1", title="", hint="", href="")
        _got, loaded, _cut = asyncio.run(company.card_related(member(*ALL), anchor, ["neuropeak"]))
        assert loaded is False



class TestTheOrderAndTheCap:
    """metorite-78 review: newest first, a count for each kind, a cap for each
    kind and an "N more" line, so a big customer does not flood the turn."""

    def test_newest_first_and_a_cap_for_each_kind(self):
        def hit(kind: str, n: int) -> Hit:
            return Hit(app="x", kind=kind, id=f"{kind}-{n}", title="", hint="", href="",
                       stamp=f"2026-11-{10 + n:02d}T00:00:00+00:00")

        hits = [hit("email", n) for n in range(6)] + [hit("deal", 9), hit("task", 1)]
        kept, more = names.card_order(hits)
        assert [h.id for h in kept][:2] == ["deal-9", "email-5"]
        assert sum(1 for h in kept if h.kind == "email") == names.CARD_PER_KIND
        assert more == {"email": 6 - names.CARD_PER_KIND}

    def test_the_text_counts_each_kind_and_names_the_rest(self):
        hit = {"kind": "email", "id": "e-1", "title": "T", "hint": "Email", "href": "/",
               "from": "company:c-1", "edge": "mail_domain", "matched_by": "related"}
        text = cst.format_card({"verdict": "one", "rows": [], "card": {
            "of": "company:c-1", "related": [hit, {**hit, "id": "e-2"}],
            "loaded": True, "more": {"email": 3}}})
        assert "Linked: 5 emails." in text
        assert "3 emails more, not shown. Use search_company to list them." in text


class TestPublicMailDomains:
    """metorite-78 review: the domain link never uses a public mail domain. A
    company whose website is gmail.com links no mail by domain."""

    @pytest.mark.parametrize("host", ["gmail.com", "outlook.com", "yahoo.com",
                                      "hotmail.com", "icloud.com"])
    def test_a_public_mail_domain_is_never_a_domain_key(self, host):
        from gateway.routes.email.mailbox_identity import CONSUMER_DOMAINS
        from gateway.routes.email.transport.search import _clean_keys

        assert host in CONSUMER_DOMAINS
        addrs, hosts = _clean_keys([], [host, "acme-robotics.test"])
        assert hosts == ["acme-robotics.test"] and addrs == []



def test_a_card_at_its_cap_says_that_more_may_exist():
    """Opus review P2: the step stops at CARD_PER_HIT, so the counts are a floor."""
    hit = {"kind": "email", "id": "e-1", "title": "T", "hint": "Email", "href": "/",
           "from": "company:c-1", "edge": "mail_domain", "matched_by": "related"}
    text = cst.format_card({"verdict": "one", "rows": [], "card": {
        "of": "company:c-1", "related": [hit], "loaded": True, "cut": True}})
    assert "Linked, at least: 1 email. More may exist." in text
    plain = cst.format_card({"verdict": "one", "rows": [], "card": {
        "of": "company:c-1", "related": [hit], "loaded": True}})
    assert "Linked: 1 email." in plain and "More may exist" not in plain


def test_the_route_marks_a_card_at_its_cap(apps, monkeypatch):  # noqa: F811
    graph_on(monkeypatch)

    async def full(user: Any, anchor: Hit, words: list[str]) -> tuple[list[Hit], bool, bool]:
        return [Hit(app="tasks", kind="task", id=f"t-{n}", title="", hint="", href="")
                for n in range(3)], True, True

    monkeypatch.setattr(company, "card_related", full)
    assert ask("Gitanjali Rao", card=True)["card"]["cut"] is True



def test_the_token_budget_cut_marks_the_card(monkeypatch, recency):  # noqa: F811
    """Verifier P2: long snippets fill the token budget before the cap. The
    card then has fewer than 12 records and still says that more may exist."""
    from tests.unit import test_find_stored_edges as fse
    from tests.unit.test_find_stored_edges import Stored, _setup

    recency(True)
    g = _setup(monkeypatch, Stored())
    graph_on(monkeypatch)
    monkeypatch.setattr(company, "RELATED_TOKENS", 100)
    for n in range(6):
        monkeypatch.setitem(fse.TASKS, f"t-y{n}", f"Task {n} " + "x" * 200)
    g.edges = [("deal", "d-1", "task", f"t-y{n}") for n in range(6)]
    anchor = Hit(app="crm", kind="deal", id="d-1", title="", hint="", href="")
    got, _loaded, cut = asyncio.run(company.card_related(member(*ALL), anchor, ["neuropeak"]))
    assert len(got) < company.CARD_PER_HIT and cut is True


from tests.unit.test_company_search_recency import recency  # noqa: E402, F401
