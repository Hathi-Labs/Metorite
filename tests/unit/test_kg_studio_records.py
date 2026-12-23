"""WS-STU BRAIN-7: the Studio records in the graph, with no database.

Spec: ``project-docs/specs/ai_studio.md`` §14 BRAIN-7 and
``knowledge_graph.md`` §4.1. The R8 suite is ``test_kg_studio_records_r8.py``.

Fences (R7):

* ``brain7-switch``: ``GRAPH_STUDIO_ORGS`` is off by default, and off, the
  sweep runs the same forms as before and the open reader reads nothing.
* ``brain7-one-form-each-target``: one form for each core target, each an
  identifier form of the one writer.
* ``brain7-live-evidence``: a ``studio_relation`` link shows only while the
  record, as the member reads it, names the other end.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import edge_vocabulary as vocab
from acb_common import get_settings
from acb_common import studio_fields as sf
from acb_common.settings import Settings
from gateway.kb_entities import graph, visibility
from gateway.routes.studio import invoke
from gateway.studio import graph_records

ORG = "11111111-1111-4111-8111-111111111111"
A, B = str(uuid.uuid4()), str(uuid.uuid4())


@pytest.mark.parametrize(("listed", "on"), [("", False), (ORG, True), ("*", True), ("x", False)])
def test_the_switch(monkeypatch: Any, listed: str, on: bool) -> None:
    monkeypatch.setattr(get_settings(), "graph_studio_orgs", listed, raising=False)
    monkeypatch.setattr(get_settings(), "graph_keys_orgs", "", raising=False)
    assert graph.studio_allowed(ORG) is on
    assert not graph.studio_allowed(None)
    forms = graph.sweep_forms(ORG)
    assert forms == (graph.SWEEP_FORMS + graph.STUDIO_FORMS if on else graph.SWEEP_FORMS)
    assert Settings.model_fields["graph_studio_orgs"].default == ""


def test_off_the_open_reader_opens_no_session(monkeypatch: Any) -> None:
    def never(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("no session may open")

    monkeypatch.setattr(get_settings(), "graph_studio_orgs", "", raising=False)
    monkeypatch.setattr(graph_records, "_tenant_session", never)
    user = SimpleNamespace(organization_id=ORG, email="ana@x.test")
    assert asyncio.run(graph_records.open_records(user, [A])) == []


def test_one_form_for_each_core_target() -> None:
    rel = vocab.RELATIONS["studio_relation"]
    kinds = [f.target_kind for f in graph.STUDIO_FORMS]
    assert sorted(kinds) == sorted(rel.targets) == sorted(
        sf.core_record_kind(t) for t in sf.CORE_RELATION_TARGETS)
    for form in graph.STUDIO_FORMS:
        assert graph.check_form(form) is rel
        assert form.identifier and not form.ambiguous and form.source_kind == "studio_record"
        assert "f.organization_id = CAST(:org AS uuid)" in form.select
        # The form reads the id of a relation and no other value of a record.
        assert form.select.count("r.data") == form.select.count("r.data -> f.key")
    # The kind of each target is the kind that the door gives it.
    assert {t: sf.core_record_kind(t) for t in sf.CORE_RELATION_TARGETS} == {
        t: kind for t, (_key, kind) in invoke.CORE_NAME_SOURCES.items()}


def _link(relation: str, node: str, other: str) -> graph.Neighbour:
    nk, ni = node.split(":")
    ok, oi = other.split(":")
    return graph.Neighbour(nk, ni, ok, oi, relation, "EXTRACTED", 1.0, 1)


def test_a_studio_link_needs_the_record_to_name_the_other_end() -> None:
    rec, firm = f"studio_record:{A}", f"company:{B}"
    opened = {rec, firm}
    for link in (_link("studio_relation", firm, rec), _link("studio_relation", rec, firm)):
        assert visibility.shown_links([link], opened) == []
        assert visibility.shown_links([link], opened, {rec: {f"company:{A}"}}) == []
        # The evidence of the other end counts for nothing.
        assert visibility.shown_links([link], opened, {firm: {rec}}) == []
        assert visibility.shown_links([link], opened, {rec: {firm}}) == [link]
        assert visibility.shown_links([link], {firm}, {rec: {firm}}) == []
    # A page that links a Studio record holds the evidence itself.
    page = _link("links_to", f"page:{B}", rec)
    assert visibility.shown_links([page], {f"page:{B}", rec}) == [page]


def test_core_refs_reads_what_the_reader_got() -> None:
    fields = [sf.parse_field_spec(s) for s in (
        {"key": "customer", "type": "relation", "to": "crm.account"},
        {"key": "people", "type": "relation", "to": "crm.contact", "many": True},
        {"key": "job", "type": "relation", "to": "task"},
        {"key": "title", "type": "text"})]
    data = {"customer": {"id": A.upper()}, "people": [{"id": B}, {"id": "no uuid"}, None],
            "job": {"id": A}, "title": {"id": B}}
    assert sf.core_refs(fields, data, {"claim"}) == {
        f"company:{A}", f"contact:{B}", f"task:{A}"}
    assert sf.core_refs(fields, data, {"claim", "task"}) == {f"company:{A}", f"contact:{B}"}
    assert sf.core_refs(fields, {}, set()) == frozenset()
    # SHARE-2c-1: a sensitive field names nothing, also when the data holds its value.
    for level in ("personal", "restricted"):
        raised = [dataclasses.replace(f, sensitivity=level) for f in fields]
        assert sf.core_refs(raised, data, {"claim"}) == frozenset()


def test_a_review_route_never_shows_a_studio_edge(monkeypatch: Any) -> None:
    """The manager opens both ends, and that proves nothing about the field."""
    from contextlib import asynccontextmanager

    from fastapi import HTTPException
    from gateway.routes.knowledge import graph_review as review

    @asynccontextmanager
    async def session() -> Any:
        yield object()

    async def all_open(_user: Any, refs: Any, **_k: Any) -> set[str]:
        return set(refs)

    async def found(_db: Any, _user: Any, _eid: str) -> Any:
        edge = SimpleNamespace(relation=relation[0])
        return SimpleNamespace(edge=edge, refs=(f"studio_record:{A}", f"company:{B}"))

    relation = ["studio_relation"]
    monkeypatch.setattr(review.core, "_tenant_session", session)
    monkeypatch.setattr(review.graph, "edge_set", found)
    monkeypatch.setattr(review.visibility, "open_refs", all_open)
    with pytest.raises(HTTPException) as refused:
        asyncio.run(review._opened_set(SimpleNamespace(), A))
    assert refused.value.status_code == 404
    relation[0] = "books_customer"
    assert asyncio.run(review._opened_set(SimpleNamespace(), A)).edge.relation == "books_customer"


def test_the_studio_forms_stop_before_the_worker_does() -> None:
    limit = graph.worker.HANDLER_TIMEOUT
    assert graph.studio_budget(0, 0) == graph.STUDIO_SWEEP_MAX_S
    assert graph.studio_budget(10, graph.STUDIO_SWEEP_MAX_S) == 0
    assert graph.studio_budget(limit - graph.STUDIO_MARGIN_S - 1, 0) == 1
    assert graph.studio_budget(limit, 0) < graph.STUDIO_MIN_S


def test_a_studio_hit_of_the_words_is_the_same_record_as_the_graph_node() -> None:
    from gateway.retrieval import find

    words = SimpleNamespace(kind="studio", id=f"{B}/claim/{A}")
    assert f"studio_record:{A}" in find.same_refs(words)
    assert find.same_refs(SimpleNamespace(kind="deal", id=A)) == (f"deal:{A}",)
