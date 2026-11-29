"""KG-23a (task 4178, ``knowledge_graph.md`` §9): the graph review, hermetic.

The real reads and writes are in ``test_kg_link_confirm_r8.py``.

The claims, each written so that a wrong build fails it:

* **The set rule.** A candidate set is the AMBIGUOUS rows of one source, one
  relation and one confidence. A relation whose forms count each target
  kind apart also splits by target kind. The list of such relations is
  pinned to the forms, so a new form cannot drift from it.
* **The gates.** An org off ``GRAPH_REVIEW_ORGS`` gets 404 on each route.
  A member without ``knowledge:manage`` gets 403. A manager with no address
  cannot confirm, because the address marks the kept row.
* **Visibility (D236.2).** A set with one hidden end gives no row and no
  count. An act on a row with one hidden end answers 404. A confirm removes
  only the rows that the route opened.
"""

from __future__ import annotations

import contextlib
from typing import Any

import pytest

pytest.importorskip("gateway.routes.knowledge", reason="gateway not installed")

from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.kb_entities import graph
from gateway.routes import knowledge as kb_package
from gateway.routes.knowledge import graph_review

ORG = "11111111-1111-1111-1111-111111111111"
EDGE = "33333333-3333-3333-3333-333333333333"
OTHER_EDGE = "44444444-4444-4444-4444-444444444444"
MANAGE = "knowledge:manage"


def _user(*perms: str, email: str = "admin@kg23.test") -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE,
                       access=build_access(["feature:knowledge", *perms]),
                       organization_id=ORG)


def _e(eid: str, sk: str, sid: str, rel: str, tk: str, tid: str,
       conf: float = 0.5, prov: str = "AMBIGUOUS") -> graph.Edge:
    return graph.Edge(id=eid, source_kind=sk, source_id=sid, relation=rel,
                      target_kind=tk, target_id=tid, provenance=prov,
                      confidence=conf, removed=False)


# ── The set rule ────────────────────────────────────────────────────────────

def _shares_one_count(forms: list[graph.EdgeForm]) -> bool:
    """True when the forms differ only in the target kind they keep, so one
    count of candidates spans their target kinds (``_resolve_select``)."""
    shapes = {f.select.replace(f"c.tk = '{f.target_kind}'", "c.tk = ?") for f in forms}
    return len(shapes) == 1


def test_sets_by_target_kind_is_pinned_to_the_forms() -> None:
    groups: dict[tuple[str, str], list[graph.EdgeForm]] = {}
    for f in graph.RESOLVE_FORMS + graph.KEY_FORMS + graph.CONNECTION_FORMS:
        if f.ambiguous:
            groups.setdefault((f.relation, f.source_kind), []).append(f)
    split: set[str] = set()
    for (relation, _sk), forms in groups.items():
        kinds = {f.target_kind for f in forms}
        if len(kinds) > 1 and not _shares_one_count(forms):
            split.add(relation)
    assert split == set(graph.SETS_BY_TARGET_KIND)
    # The participant forms of an email count a person and a contact together.
    email = [f for f in graph.RESOLVE_FORMS
             if f.relation == "participant" and f.source_kind == "email"]
    assert {f.target_kind for f in email} == {"person", "contact"}
    assert _shares_one_count(email)


def test_a_set_is_one_source_relation_and_confidence() -> None:
    rows = [
        _e("1", "email", "m1", "participant", "person", "p1"),
        _e("2", "email", "m1", "participant", "contact", "c1"),
        _e("3", "email", "m1", "participant", "person", "p2", conf=1 / 3),
        _e("4", "email", "m2", "participant", "person", "p1"),
        _e("5", "connection_record", "k:1", "books_customer", "contact", "c1"),
        _e("6", "connection_record", "k:1", "books_customer", "company", "co1"),
    ]
    sets = graph.group_sets(rows)
    assert [[c.id for c in s.candidates] for s in sets] == [["1", "2"], ["3"], ["4"], ["5"], ["6"]]
    assert sets[0].refs == ("email:m1", "person:p1", "contact:c1")
    # A read that stopped at its limit leaves the last set out: it may miss a row.
    assert [[c.id for c in s.candidates] for s in graph.group_sets(rows, cut=True)][-1] == ["5"]


def test_only_an_identifier_row_unconfirms() -> None:
    assert ("email", "participant", "person") in graph.IDENTIFIER_ENDS
    assert ("connection_record", "books_customer", "company") in graph.IDENTIFIER_ENDS
    assert ("deal", "deal_company", "company") not in graph.IDENTIFIER_ENDS
    assert graph.CONFIRM_MARK == "confirm:"


def test_the_reader_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["graph_review_orgs"].default == ""
    monkeypatch.setattr(get_settings(), "graph_review_orgs", "", raising=False)
    assert not graph.review_allowed(ORG)
    monkeypatch.setattr(get_settings(), "graph_review_orgs", f" {ORG.upper()} ", raising=False)
    assert graph.review_allowed(ORG) and not graph.review_allowed(EDGE)
    monkeypatch.setattr(get_settings(), "graph_review_orgs", "*", raising=False)
    assert graph.review_allowed(EDGE) and not graph.review_allowed(None)


async def test_a_confirm_needs_a_manager_with_an_address() -> None:
    for user in (_user(), _user(MANAGE, email="")):
        for act in (graph.confirm_edge, graph.unconfirm_edge):
            with pytest.raises(HTTPException) as refused:
                await act(object(), user, EDGE)
            assert refused.value.status_code == 403
    with pytest.raises(HTTPException) as refused:
        await graph.restore_edge(object(), _user(), EDGE)
    assert refused.value.status_code == 403


# ── The routes ──────────────────────────────────────────────────────────────

ROUTES = [
    ("GET", "/knowledge/graph/review"),
    ("POST", f"/knowledge/graph/edges/{EDGE}/confirm"),
    ("POST", f"/knowledge/graph/edges/{EDGE}/unconfirm"),
    ("POST", f"/knowledge/graph/edges/{EDGE}/remove"),
    ("POST", f"/knowledge/graph/edges/{EDGE}/restore"),
]


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Knowledge on, the review flag on, and fakes for the session, the graph
    and the open check. ``w["opened"]`` holds the refs that open."""
    settings = get_settings()
    monkeypatch.setattr(settings, "knowledge_enabled", True, raising=False)
    monkeypatch.setattr(settings, "knowledge_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_review_orgs", "*", raising=False)
    w: dict[str, Any] = {"opened": set(), "calls": []}

    @contextlib.asynccontextmanager
    async def session(*_a: Any) -> Any:
        yield object()

    monkeypatch.setattr(graph_review.core, "_tenant_session", session)

    async def open_refs(_user: Any, refs: Any) -> set[str]:
        return {r for r in refs if r in w["opened"]}

    monkeypatch.setattr(graph_review.visibility, "open_refs", open_refs)

    kept = _e(EDGE, "email", "m1", "participant", "person", "p1")
    other = _e(OTHER_EDGE, "email", "m1", "participant", "contact", "c1")

    async def edge_set(_db: Any, _user: Any, eid: str) -> Any:
        return graph.EdgeSet(edge=kept, members=(kept, other)) if eid == EDGE else None

    async def review_sets(_db: Any, _user: Any) -> list[graph.ReviewSet]:
        return graph.group_sets([kept, other, _e("9", "email", "m2", "participant",
                                                  "person", "p9")])

    async def confirm_edge(_db: Any, _user: Any, eid: str, *, siblings: Any = None) -> Any:
        w["calls"].append(("confirm", eid, tuple(siblings)))
        return w.get("confirm", graph.ReviewAct(edge_id=eid, changed=tuple(siblings)))

    async def unconfirm_edge(_db: Any, _user: Any, eid: str) -> Any:
        return w.get("unconfirm")

    async def remove_edge(_db: Any, _user: Any, eid: str) -> bool:
        return True

    async def restore_edge(_db: Any, _user: Any, eid: str) -> bool:
        return False

    for name, fn in (("edge_set", edge_set), ("review_sets", review_sets),
                     ("confirm_edge", confirm_edge), ("unconfirm_edge", unconfirm_edge),
                     ("remove_edge", remove_edge), ("restore_edge", restore_edge)):
        monkeypatch.setattr(graph_review.graph, name, fn)
    return w


def _client(user: UserContext) -> TestClient:
    app = FastAPI()
    app.include_router(kb_package.router)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


def test_an_org_off_the_flag_gets_404(world: dict[str, Any], monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "graph_review_orgs", "", raising=False)
    client = _client(_user(MANAGE))
    assert {client.request(m, p).status_code for m, p in ROUTES} == {404}


def test_a_member_without_manage_gets_403(world: dict[str, Any]) -> None:
    client = _client(_user())
    assert {client.request(m, p).status_code for m, p in ROUTES} == {403}


def test_a_set_with_one_hidden_end_gives_no_row_and_no_count(world: dict[str, Any]) -> None:
    client = _client(_user(MANAGE))
    world["opened"] = {"email:m1", "person:p1", "email:m2", "person:p9"}
    got = client.get("/knowledge/graph/review").json()
    assert got == {"sets": [{"source": {"kind": "email", "id": "m2"},
                             "relation": "participant", "confidence": 0.5,
                             "candidates": [{"edge_id": "9", "kind": "person", "id": "p9"}]}],
                   "count": 1, "more": False}
    world["opened"] |= {"contact:c1"}
    got = client.get("/knowledge/graph/review?limit=1").json()
    assert got["count"] == 2 and got["more"] is True and len(got["sets"]) == 1
    assert "name" not in str(got)


def test_an_act_on_a_hidden_end_is_404_and_a_confirm_removes_what_opened(
        world: dict[str, Any]) -> None:
    client = _client(_user(MANAGE))
    world["opened"] = {"email:m1", "person:p1"}
    for m, p in ROUTES[1:]:
        assert client.request(m, p).status_code == 404, p
    assert world["calls"] == []
    world["opened"] |= {"contact:c1"}
    got = client.post(f"/knowledge/graph/edges/{EDGE}/confirm")
    assert got.status_code == 200
    assert got.json() == {"edge_id": EDGE, "removed": [OTHER_EDGE]}
    assert world["calls"] == [("confirm", EDGE, (OTHER_EDGE,))]
    # A row in no state for the act answers 409. A bad or unknown id is 404.
    world["confirm"] = None
    assert client.post(f"/knowledge/graph/edges/{EDGE}/confirm").status_code == 409
    assert client.post(f"/knowledge/graph/edges/{EDGE}/unconfirm").status_code == 409
    assert client.post(f"/knowledge/graph/edges/{EDGE}/restore").status_code == 409
    assert client.post(f"/knowledge/graph/edges/{EDGE}/remove").json() == {
        "edge_id": EDGE, "removed": True}
    assert client.post("/knowledge/graph/edges/nope/remove").status_code == 404
    assert client.post(f"/knowledge/graph/edges/{OTHER_EDGE}/remove").status_code == 404
