"""KG-31 (task 4215, ``knowledge_graph.md`` §13.5, D236.2): strict visibility
of what exists. Hermetic. The real reads are in
``test_kg_entity_visibility_r8.py``.

The claims, each written so that a wrong build fails it:

* **The reader fence (R7).** A module that reads ``kb_links``, or reads the
  aliases of ``kb_entities``, is in :data:`ALLOWED_READERS` with a reason.
  A new reader fails here until it goes through ``visibility.py`` and a
  reviewer adds it. A reader that left the list fails as stale.
* **The alias rule.** Every alias of a ``crm_companies`` entity hides and
  never matches, whatever its shape. No code writes one since KG-31b, so the
  rule fails closed. Any other alias shows.
* **The link rule.** ``shown_links`` keeps a link only when both ends opened,
  and drops every AMBIGUOUS and every removed row. ``visible_links`` opens the
  ends through the ``open`` of ``retrieval/sources.REGISTRY``.
* **The wiring.** Each directory row, the ``q`` match, the read by id, the
  409 of a create, the resolver and the related step of search go through
  the one rule. A create that races to a taken name it cannot see gets 404,
  and the body names nothing (KG-31b).
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import re
from pathlib import Path
from typing import Any

import pytest
from gateway.kb_entities import graph, registry, resolver, visibility
from gateway.retrieval import sources
from gateway.retrieval.sources import Hit

from tests.unit._word_check import may_hold

_ROOT = Path(__file__).resolve().parents[2]
_GATEWAY = _ROOT / "apps" / "services" / "gateway" / "gateway"
_SCANNED = (_ROOT / "apps", _ROOT / "packages")

_LINKS = re.compile(r"\bkb_links\b")
_ENTITIES = re.compile(r"\bkb_entities\b")
_ALIASES = re.compile(r"\baliases\b")

#: ``path under the repo -> reason``. Each module here reads ``kb_links``,
#: or the aliases of ``kb_entities``. Add one only with a reason a reviewer
#: can test: it writes, it reads ids only for a caller that opens each end
#: as the member, or it passes every alias through ``visibility.py``.
ALLOWED_READERS: dict[str, str] = {
    "apps/services/gateway/gateway/kb_entities/visibility.py": (
        "The rule home of KG-31. It holds the alias rule, its SQL twin and the "
        "link rule, and it reads no table itself."
    ),
    "apps/services/gateway/gateway/kb_entities/registry.py": (
        "The one writer of kb_entities and of its aliases (ensure_entity). "
        "Its integrity reads answer ids. directory_rows passes each alias through "
        "visibility.shown_aliases, and its q match through alias_shown_sql."
    ),
    "apps/services/gateway/gateway/kb_entities/resolver.py": (
        "It reads the aliases of directory rows only, and each one passes "
        "visibility.shown_aliases before it matches."
    ),
    "apps/services/gateway/gateway/kb_entities/graph.py": (
        "The sweep writes the graph rows, and no entity or alias (KG-31b). "
        "read_edges and neighbour_edges answer ids only, and the caller opens "
        "each end as the member. The related step of search calls "
        "visibility.shown_links as a second check. remove_edge needs "
        "knowledge:manage. The review of KG-23a (review_page, edge_set, the "
        "confirm and its undo) answers ids and needs knowledge:manage, and "
        "routes/knowledge/graph_review.py opens every end through "
        "visibility.open_refs first. That route module holds no SQL, so it "
        "is no reader here. THREAD_COUNTERPARTS_SQL (MIQ-9a) reads the edges "
        "of the mails of ONE mailbox and answers ids and the key of that mail. "
        "Its one caller writes them to email_thread_counterparts, which is as "
        "private as the mailbox, and it makes no entity."
    ),
    "apps/services/gateway/gateway/routes/knowledge/backlinks.py": (
        "The one writer of a page row of kb_links. Its read joins kb_pages "
        "under visible_pages_clause, so a hidden page never lists."
    ),
    "apps/services/gateway/gateway/routes/knowledge/core.py": (
        "read_links lists the links that one page the caller reads holds. "
        "The page text holds each link, and a page target lists only when "
        "visible_pages_clause passes it (knowledge_curation.md section 5.5)."
    ),
    "apps/services/gateway/gateway/routes/knowledge/proposal_expiry.py": (
        "It deletes the page rows of kb_links of an expired proposal page. "
        "A write, never a read for a member."
    ),
}


def _docstrings(tree: ast.AST) -> set[int]:
    out: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            first = node.body[0] if node.body else None
            if (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                    and isinstance(first.value.value, str)):
                out.add(id(first.value))
    return out


def reads(source: str) -> set[str]:
    """``{"links", "aliases"}``: what one module reads. Docstrings do not count.

    ``links``: a string literal names ``kb_links``. ``aliases``: the module
    names ``kb_entities`` in a literal, or imports ``gateway.kb_entities``,
    and a literal names ``aliases``.
    """
    if not may_hold(source, ("kb_links", "kb_entities")):
        return set()
    tree = ast.parse(source)
    docs = _docstrings(tree)
    literals = [n.value for n in ast.walk(tree)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and id(n) not in docs]
    imports = any(isinstance(n, ast.ImportFrom)
                  and (n.module or "").startswith("gateway.kb_entities")
                  for n in ast.walk(tree))
    out: set[str] = set()
    if any(_LINKS.search(s) for s in literals):
        out.add("links")
    if (imports or any(_ENTITIES.search(s) for s in literals)) \
            and any(_ALIASES.search(s) for s in literals):
        out.add("aliases")
    return out


def _readers() -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for base in _SCANNED:
        for path in sorted(base.rglob("*.py")):
            rel = path.relative_to(_ROOT).as_posix()
            if "node_modules" in path.parts or "/tests/" in f"/{rel}":
                continue
            try:
                got = reads(path.read_text(encoding="utf-8"))
            except (SyntaxError, UnicodeDecodeError):
                continue
            if got:
                found[rel] = got
    return found


# ── The reader fence ────────────────────────────────────────────────────────

def test_no_new_reader_of_aliases_or_links() -> None:
    new = sorted(set(_readers()) - set(ALLOWED_READERS))
    assert new == [], (
        f"{new} read kb_links or the aliases of kb_entities. Go through "
        "gateway/kb_entities/visibility.py, then list the module with a reason."
    )


def test_the_allowed_list_is_not_stale() -> None:
    stale = sorted(set(ALLOWED_READERS) - set(_readers()))
    assert stale == [], stale


def test_the_fence_flags_a_new_reader() -> None:
    assert reads('SQL = "SELECT target_id FROM kb_links"') == {"links"}
    assert reads('SQL = "SELECT e.aliases FROM kb_entities e"') == {"aliases"}
    assert reads('from gateway.kb_entities import registry\nX = row["aliases"]\n') \
        == {"aliases"}
    # A docstring is no read, and a word with no table is no read.
    assert reads('"""It reads kb_links."""\nX = 1\n') == set()
    assert reads('X = {"aliases": []}\n') == set()


# ── The alias rule ──────────────────────────────────────────────────────────

@pytest.mark.parametrize(("table", "alias", "shown"), [
    ("crm_companies", "acme.co.in", False),
    ("crm_companies", "ACME.com", False),
    ("crm_companies", "mail-1.acme.io", False),
    ("crm_companies", "J.P.Morgan", False),
    ("crm_companies", "Ácme.com", False),
    # EVERY alias of a customer entity hides, whatever its shape. No code
    # writes one since KG-31b, and the rule fails closed. A shape rule leaked
    # these (the Opus review of PR 3023 proved each through a real sweep): a
    # host that is not ASCII, a host with "_", a host with a trailing dot.
    ("crm_companies", "пример.рф", False),
    ("crm_companies", "कंपनी.भारत", False),
    ("crm_companies", "例え.jp", False),
    ("crm_companies", "acme_co.com", False),
    ("crm_companies", "acme.com.", False),
    ("crm_companies", "ACME-1", False),
    ("crm_companies", "the Penrose", False),
    (None, "the Penrose", True),
    ("kb_entities", "acme.co.in", True),
    ("kb_entities", "PX-1", True),
    ("pm_projects", "px.1", True),
    ("people", "the boss", True),
])
def test_the_alias_rule(table: str, alias: str, shown: bool) -> None:
    assert visibility.alias_shown(table, alias) is shown
    assert visibility.shown_aliases(table, [alias]) == ([alias] if shown else [])


def test_an_alias_that_is_no_string_never_shows() -> None:
    assert visibility.shown_aliases("kb_entities", [None, 3, "ok"]) == ["ok"]
    assert visibility.shown_aliases("kb_entities", None) == []


def test_the_sql_twin_names_the_table() -> None:
    assert visibility.SWEEP_ALIAS_TABLE == "crm_companies"
    sql = visibility.alias_shown_sql("e.ref_table", "ke_a.v")
    assert sql == "(e.ref_table IS DISTINCT FROM 'crm_companies')"
    assert not hasattr(visibility, "HOST_SHAPE"), "KG-31b deleted the host shape"


# ── The wiring ──────────────────────────────────────────────────────────────

def _src(module: Any, name: str) -> str:
    tree = ast.parse(Path(module.__file__).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            return ast.unparse(node)
    raise AssertionError(name)


def test_each_directory_row_and_the_q_match_pass_the_rule() -> None:
    assert "visibility.shown_aliases(" in _src(registry, "_row_dict")
    rows = _src(registry, "directory_rows")
    assert "visibility.alias_shown_sql('e.ref_table', 'ke_a.v')" in rows
    assert "unnest(e.aliases)" in rows


def test_a_row_dict_drops_the_host_alias() -> None:
    rule = registry.OwnerRule(type="customer", ref_table="crm_companies", source="",
                              where="", name="o.name", ref="o.id", params={})
    row = type("Row", (), {"entity_id": "e", "ref_id": "r", "name": "Acme",
                           "aliases": ["acme.com", "ACME-1"], "space_id": None,
                           "page_id": None})()
    # No alias of a customer entity shows, whatever its shape.
    assert registry._row_dict(rule, row)["aliases"] == []


def test_the_resolver_never_matches_a_hidden_alias() -> None:
    row = {"name": "Acme", "ref_table": "crm_companies", "aliases": ["acme.com", "ACME-1"]}
    assert not resolver.matches_query(row, resolver.fold("acme.com"))
    assert not resolver.matches_query(row, resolver.fold("acme-1"))
    assert resolver.matches_query(row, resolver.fold("acme"))  # the name still matches
    assert resolver._alias_hits([row], resolver.fold("acme.com")) == []
    mine = {"name": "X", "ref_table": "kb_entities", "aliases": ["acme.com"]}
    assert resolver._alias_hits([mine], resolver.fold("acme.com")) == [mine]


def test_the_routes_read_by_id_and_the_409_through_visible_entities() -> None:
    from gateway.routes.knowledge import entities

    assert "visibility.visible_entities(" in _src(entities, "get_entity")
    create = _src(entities, "create_entity")
    assert "visibility.visible_entities(" in create
    assert create.index("visible_entities(") < create.index("status_code=409")
    assert "core.not_found()" in create


def test_a_create_that_races_to_a_hidden_name_gets_404_and_no_body(monkeypatch) -> None:
    """KG-31b item 3. ``writable_space`` refuses a member who cannot read the
    space, so only a race reaches the 404 branch of ``create_entity``. Here
    ``visible_entities`` gives nothing for the taken name, as in that race:
    the answer is 404, with no ``entity`` key and no name in the body."""
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    import httpx
    from acb_auth import UserContext, UserRole, get_current_user
    from fastapi import FastAPI
    from gateway.routes.knowledge import core, entities, pages

    taken = "33333333-3333-4333-8333-333333333333"
    space = "44444444-4444-4444-8444-444444444444"
    name = "Secret Plan Zeta"
    seen: list[list[str]] = []

    @asynccontextmanager
    async def session() -> Any:
        yield object()

    async def writable(db: Any, user: Any, space_id: Any) -> Any:
        return SimpleNamespace(id=space_id)

    async def same_name(db: Any, kind: str, space_id: str, wanted: str) -> str:
        assert (kind, space_id, wanted) == ("product", space, name)
        return taken

    async def nothing_visible(db: Any, user: Any, ids: Any) -> dict[str, Any]:
        seen.append(list(ids))
        return {}

    async def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("a race to a taken name must make nothing")

    monkeypatch.setattr(core, "_tenant_session", session)
    monkeypatch.setattr(pages, "writable_space", writable)
    monkeypatch.setattr(registry, "same_name_entity", same_name)
    monkeypatch.setattr(visibility, "visible_entities", nothing_visible)
    monkeypatch.setattr(registry, "ensure_entity", never)

    user = UserContext(email="member@kg31b.test", role=UserRole.EMPLOYEE,
                       organization_id="55555555-5555-4555-8555-555555555555")
    app = FastAPI()
    app.add_api_route("/knowledge/entities", entities.create_entity,
                      methods=["POST"], status_code=201)
    app.dependency_overrides[get_current_user] = lambda: user

    async def post() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return await client.post("/knowledge/entities", json={
                "type": "product", "name": name, "space_id": space})

    response = asyncio.run(post())
    assert seen == [[taken]], "the branch was not reached"
    assert response.status_code == 404
    body = response.json()
    assert "entity" not in body
    assert name.lower() not in response.text.lower() and taken not in response.text


def test_the_related_step_keeps_a_stored_link_through_shown_links() -> None:
    from gateway.retrieval import company

    step = _src(company, "_related_step")
    assert "visibility.shown_links(" in step
    assert step.index("shown_links(") < step.index("find.only_opened(")


def test_visible_entities_composes_the_owner_rule(monkeypatch) -> None:
    asked: list[str] = []
    rows = {
        "11111111-1111-4111-8111-111111111111": {
            "id": "11111111-1111-4111-8111-111111111111", "type": "customer",
            "ref_table": "crm_companies", "ref_id": "r", "name": "Acme",
            "aliases": ["acme.com", "ACME-1"], "space_id": None, "page_id": None},
    }

    async def get_entity(db: Any, user: Any, eid: str) -> dict[str, Any] | None:
        asked.append(eid)
        return rows.get(eid)

    monkeypatch.setattr(registry, "get_entity", get_entity)
    hidden = "22222222-2222-4222-8222-222222222222"
    got = asyncio.run(visibility.visible_entities(
        None, object(), [*rows, hidden, "not-an-id", *rows]))
    assert list(got) == list(rows)
    assert got[next(iter(rows))]["aliases"] == []
    assert asked == [*rows, hidden]


# ── The link rule ───────────────────────────────────────────────────────────

def _n(kind: str, ident: str, provenance: str = "EXTRACTED") -> graph.Neighbour:
    return graph.Neighbour(node_kind="deal", node_id="d-1", kind=kind, id=ident,
                           relation="origin", provenance=provenance, confidence=1.0, order=1)


def _edge(target: str, *, provenance: str = "EXTRACTED", removed: bool = False) -> graph.Edge:
    return graph.Edge(id="x", source_kind="deal", source_id="d-1", relation="origin",
                      target_kind="task", target_id=target, provenance=provenance,
                      confidence=1.0, removed=removed)


def test_shown_links_keeps_both_ends_opened_only() -> None:
    links = [_n("task", "t-1"), _n("task", "t-2"), _n("task", "t-3", "AMBIGUOUS"),
             _n("task", "t-4", "INFERRED"), _n("task", "t-5", "GUESS")]
    opened = {"deal:d-1", "task:t-1", "task:t-3", "task:t-4", "task:t-5"}
    assert visibility.shown_links(links, opened) == [links[0], links[3]]
    # One hidden end: the anchor itself.
    assert visibility.shown_links(links, {"task:t-1"}) == []


def test_shown_links_reads_an_edge_and_drops_a_removed_one() -> None:
    links = [_edge("t-1"), _edge("t-2", removed=True), _edge("t-3", provenance="AMBIGUOUS")]
    opened = {"deal:d-1", "task:t-1", "task:t-2", "task:t-3"}
    assert visibility.shown_links(links, opened) == [links[0]]
    assert visibility.shown_links([("deal:d-1", "task:t-1")], opened) == []


def test_visible_links_opens_each_end_through_the_registry(monkeypatch) -> None:
    calls: list[list[str]] = []

    async def opened(user: Any, refs: list[str]) -> list[Hit]:
        calls.append(sorted(refs))
        return [Hit(app="tasks", kind="task", id=r.split(":", 1)[1], title="T", hint="",
                    href="") for r in refs if r != "task:t-2"]

    for key in list(sources.REGISTRY):
        monkeypatch.setitem(sources.REGISTRY, key, dataclasses.replace(
            sources.REGISTRY[key], open=None))
    monkeypatch.setitem(sources.REGISTRY, "tasks", dataclasses.replace(
        sources.REGISTRY["tasks"], open=opened, gate=None, kinds=("task",)))
    monkeypatch.setattr(sources.Source, "reaches", lambda self, user: True)
    links = [_n("task", "t-1"), _n("task", "t-2"), _n("task", "t-3", "AMBIGUOUS")]
    got = asyncio.run(visibility.visible_links(object(), links, opened=["deal:d-1"]))
    assert got == [links[0]]
    # The AMBIGUOUS end is never opened, and the known end is not asked again.
    assert calls == [["task:t-1", "task:t-2"]]
    # Without the anchor opened, nothing shows: no source opens a deal here.
    assert asyncio.run(visibility.visible_links(object(), links)) == []


def test_a_failing_open_hides_the_link(monkeypatch) -> None:
    async def boom(user: Any, refs: list[str]) -> list[Hit]:
        raise RuntimeError("down")

    for key in list(sources.REGISTRY):
        monkeypatch.setitem(sources.REGISTRY, key, dataclasses.replace(
            sources.REGISTRY[key], open=None))
    monkeypatch.setitem(sources.REGISTRY, "tasks", dataclasses.replace(
        sources.REGISTRY["tasks"], open=boom, gate=None, kinds=("task",)))
    monkeypatch.setattr(sources.Source, "reaches", lambda self, user: True)
    got = asyncio.run(visibility.visible_links(object(), [_n("task", "t-1")],
                                               opened=["deal:d-1"]))
    assert got == []
