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
import dataclasses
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


def test_each_keyed_form_names_its_identifier() -> None:
    """A form whose count is for each identifier names the identifier SQL, so
    the review can read which identifier joined a row. A KG-20 form counts
    for each source, so it names none."""
    for f in graph.RESOLVE_FORMS + graph.KEY_FORMS + graph.CONNECTION_FORMS:
        if not f.ambiguous:
            continue
        if f.relation in graph.SETS_BY_TARGET_KIND:
            assert not f.identifiers and not f.candidates, f
        else:
            assert f.identifiers and f.candidates, f
            # The form writes from the same identifiers and candidates.
            assert f.identifiers in f.select and f.candidates in f.select, f
    keyed = graph.KEY_FORMS[0]
    assert keyed.shared_min == graph.SHARED_KEY_MIN
    assert f"c.n < {graph.SHARED_KEY_MIN}" in graph._keys_sql(keyed)


def test_a_set_is_the_candidates_of_one_identifier() -> None:
    """One mail from alice@ to bob@: four rows at 0.5, two sets."""
    rows = [
        _e("ap", "email", "m1", "participant", "person", "pa"),
        _e("ac", "email", "m1", "participant", "contact", "ca"),
        _e("bp", "email", "m1", "participant", "person", "pb"),
        _e("bc", "email", "m1", "participant", "contact", "cb"),
        _e("x", "email", "m1", "participant", "person", "gone"),
        _e("k1", "connection_record", "k:1", "books_customer", "contact", "c1"),
        _e("k2", "connection_record", "k:1", "books_customer", "contact", "c2"),
        _e("k3", "connection_record", "k:1", "books_customer", "company", "co1"),
    ]
    keys = {"ap": frozenset({"alice"}), "ac": frozenset({"alice"}),
            "bp": frozenset({"bob"}), "bc": frozenset({"bob"}), "x": frozenset(),
            "k1": frozenset({"source:contact"}), "k2": frozenset({"source:contact"}),
            "k3": frozenset({"source:company"})}
    groups = [[e.id for e in g] for g in graph.group_rows(rows, keys)]
    # The row whose identifier is gone is in no set.
    assert groups == [["ap", "ac"], ["bp", "bc"], ["k1", "k2"], ["k3"]]
    # A row that two keys join links their sets.
    keys["bp"] = frozenset({"alice", "bob"})
    assert [[e.id for e in g] for g in graph.group_rows(rows[:4], keys)] == [
        ["ap", "ac", "bp", "bc"]]


def test_a_kept_row_shows_in_its_set() -> None:
    kept = dataclasses.replace(
        _e("ap", "email", "m1", "participant", "person", "pa", conf=1.0,
           prov="EXTRACTED"), kept=True)
    new = _e("an", "email", "m1", "participant", "contact", "cn")
    done = dataclasses.replace(
        _e("bp", "email", "m1", "participant", "person", "pb", conf=1.0,
           prov="EXTRACTED"), kept=True)
    keys = {"ap": frozenset({"alice"}), "an": frozenset({"alice"}),
            "bp": frozenset({"bob"})}
    sets = graph.review_sets_of([kept, new, done], keys)
    # Bob's set holds only its kept row, so it is no set to review.
    assert [[c.id for c in s.candidates] for s in sets] == [["ap", "an"]]
    assert sets[0].confidence == 0.5
    assert graph_review.set_dict(sets[0])["candidates"][0]["kept"] is True


def test_only_an_identifier_row_unconfirms() -> None:
    assert ("email", "participant", "person") in graph.IDENTIFIER_ENDS
    assert ("connection_record", "books_customer", "company") in graph.IDENTIFIER_ENDS
    assert ("deal", "deal_company", "company") not in graph.IDENTIFIER_ENDS
    assert graph.CONFIRM_MARK == "confirm:"


@pytest.fixture
def sealed(monkeypatch: pytest.MonkeyPatch) -> None:
    """A master key for the cursor seal (``connections.store.seal_value``)."""
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "acb_master_key", "kg23a-cursor-master-key-for-tests",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)


OTHER_ORG = "22222222-2222-2222-2222-222222222222"


def test_the_cursor_is_sealed_and_bound_to_the_org(sealed: None) -> None:
    """The last source of a page is often hidden, so the cursor must not show
    it. A base64 of JSON would (second Opus review, KG-23a)."""
    import base64

    cur = graph_review.encode_cursor(("email", "m1-private-mail"), ORG)
    padded = cur + "=" * (-len(cur) % 4)
    for text_form in (cur, base64.urlsafe_b64decode(padded).decode("latin-1")):
        assert "m1-private-mail" not in text_form and "email" not in text_form
    assert graph_review.decode_cursor(cur, ORG) == ("email", "m1-private-mail")
    assert graph_review.decode_cursor(None, ORG) is None
    legacy = base64.urlsafe_b64encode(b'["email","m1"]').decode().rstrip("=")
    for bad in ("%%%", cur[:-3] + "x", "WzFd", legacy):
        with pytest.raises(HTTPException) as refused:
            graph_review.decode_cursor(bad, ORG)
        assert refused.value.status_code == 400
    with pytest.raises(HTTPException) as other:
        graph_review.decode_cursor(cur, OTHER_ORG)
    assert other.value.status_code == 400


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


def _source_set(i: int) -> graph.ReviewSet:
    """The set of source ``m<i>``: one candidate ``p<i>``, edge id ``e<i>``."""
    return graph.ReviewSet(source_kind="email", source_id=f"m{i:03d}",
                           relation="participant", confidence=0.5,
                           candidates=(_e(f"e{i}", "email", f"m{i:03d}", "participant",
                                          "person", f"p{i}"),))


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, sealed: None) -> dict[str, Any]:
    """Knowledge on, the review flag on, and fakes for the session, the graph
    and the open check. ``w["opened"]`` holds the refs that open, and
    ``w["sources"]`` the number of sources, one set each."""
    settings = get_settings()
    monkeypatch.setattr(settings, "knowledge_enabled", True, raising=False)
    monkeypatch.setattr(settings, "knowledge_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "graph_review_orgs", "*", raising=False)
    w: dict[str, Any] = {"opened": set(), "calls": [], "sources": 0, "pages": 0}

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
        return graph.EdgeSet(edge=kept, resolver=True, siblings=(other,)) \
            if eid == EDGE else None

    async def review_page(_db: Any, _user: Any, *, after: Any = None) -> graph.ReviewPage:
        w["pages"] += 1
        every = [("email", f"m{i:03d}") for i in range(w["sources"])]
        rest = [x for x in every if after is None or x > tuple(after)]
        page = rest[:graph.REVIEW_PAGE_SOURCES]
        return graph.ReviewPage(
            sources=tuple(page),
            sets={x: [_source_set(int(x[1][1:]))] for x in page},
            rows=len(page), end=len(page) < graph.REVIEW_PAGE_SOURCES)

    async def confirm_edge(_db: Any, _user: Any, eid: str, *, siblings: Any = None) -> Any:
        w["calls"].append(("confirm", eid, tuple(siblings)))
        if "raise" in w:
            raise w["raise"]
        return w.get("confirm", graph.ReviewAct(edge_id=eid, changed=tuple(siblings)))

    async def unconfirm_edge(_db: Any, _user: Any, eid: str) -> Any:
        return w.get("unconfirm")

    async def remove_edge(_db: Any, _user: Any, eid: str) -> bool:
        return True

    async def restore_edge(_db: Any, _user: Any, eid: str) -> bool:
        return False

    for name, fn in (("edge_set", edge_set), ("review_page", review_page),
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


def test_a_hidden_set_gives_no_row_and_no_count(world: dict[str, Any]) -> None:
    client = _client(_user(MANAGE))
    world["sources"] = 3
    world["opened"] = {"email:m001", "person:p1"}
    got = client.get("/knowledge/graph/review").json()
    assert got == {"sets": [{"source": {"kind": "email", "id": "m001"},
                             "relation": "participant", "confidence": 0.5,
                             "suggestion": None,
                             "candidates": [{"edge_id": "e1", "kind": "person", "id": "p1",
                                             "kept": False, "score": 0.5}]}],
                   "count": 1, "more": False, "next": None}


def test_hidden_sets_first_never_fill_the_read(world: dict[str, Any]) -> None:
    """Three pages of hidden sources come first. The read pages on to the
    visible sets, and the cursor gives the rest without a repeat."""
    client = _client(_user(MANAGE))
    world["sources"] = 3 * graph.REVIEW_PAGE_SOURCES + 10
    first = 3 * graph.REVIEW_PAGE_SOURCES
    world["opened"] = {r for i in range(first, world["sources"])
                       for r in (f"email:m{i:03d}", f"person:p{i}")}
    got = client.get("/knowledge/graph/review?limit=4").json()
    assert [x["source"]["id"] for x in got["sets"]] == [f"m{i:03d}" for i in range(first, first + 4)]
    assert got["count"] == 4 and got["more"] is True and got["next"]
    seen = [x["source"]["id"] for x in got["sets"]]
    while got["next"]:
        got = client.get(f"/knowledge/graph/review?limit=4&after={got['next']}").json()
        seen += [x["source"]["id"] for x in got["sets"]]
    assert seen == [f"m{i:03d}" for i in range(first, world["sources"])]
    assert client.get("/knowledge/graph/review?after=%25%25").status_code == 400


def test_the_scan_stops_at_its_bound_and_gives_a_cursor(world: dict[str, Any],
                                                        monkeypatch) -> None:
    client = _client(_user(MANAGE))
    world["sources"] = 4 * graph.REVIEW_PAGE_SOURCES
    monkeypatch.setattr(graph, "MAX_REVIEW_SCAN", 2 * graph.REVIEW_PAGE_SOURCES)
    got = client.get("/knowledge/graph/review").json()
    assert got["sets"] == [] and got["more"] is True and world["pages"] == 2
    last = f"m{2 * graph.REVIEW_PAGE_SOURCES - 1:03d}"
    assert last not in got["next"]
    assert graph_review.decode_cursor(got["next"], ORG) == ("email", last)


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


def test_a_deadlock_answers_409(world: dict[str, Any]) -> None:
    from sqlalchemy.exc import DBAPIError

    class Deadlock(Exception):
        sqlstate = "40P01"

    client = _client(_user(MANAGE))
    world["opened"] = {"email:m1", "person:p1", "contact:c1"}
    world["raise"] = DBAPIError("SELECT ... FOR UPDATE", {}, Deadlock())
    got = client.post(f"/knowledge/graph/edges/{EDGE}/confirm")
    assert got.status_code == 409 and got.headers["retry-after"] == "1"
    world["raise"] = DBAPIError("UPDATE", {}, ValueError("other"))
    assert client.post(f"/knowledge/graph/edges/{EDGE}/confirm").status_code == 500
