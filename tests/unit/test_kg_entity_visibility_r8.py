"""R8 — KG-31 (task 4215): strict visibility of what exists, on a real database.

Spec: ``project-docs/specs/knowledge_graph.md`` §13.5 and the KG-31 row of
§9, owner decision D236.2. Code: ``gateway/kb_entities/visibility.py``, the
registry and the resolver it wires, ``routes/knowledge/entities.py`` and the
related step of ``gateway/retrieval/company.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS), through the real
``/knowledge`` router:

1. a member with CRM access does not see a host alias stored on the
   customer entity, in the list, the GET by id, by-ref, ``q`` and
   ``resolve_alias``. An admin UPDATE writes it, as a sweep before KG-31b
   did, because no code writes one now. The rule fails closed;
2. a member-typed alias on a Knowledge-owned entity still shows, even when
   it looks like a host;
3. a member who can open no owner row gets 404 on the GET and on by-ref,
   and no body names the entity. A create of a taken name in a space that
   the member cannot open gets 404 too, but ``writable_space`` gives it
   first. Only a race reaches the 404 of a hidden taken name, and the
   hermetic test of ``test_kg_entity_visibility.py`` covers it;
4. ``visible_links`` drops a link with one hidden end and every AMBIGUOUS
   row, and keeps the link whose two ends open. The Knowledge GET, the
   related step and the card give the same visible set for one member;
5. org B sees nothing of org A, with the ids of org A in hand.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import text

from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)
from tests.unit.test_kc_entities_r8 import (  # noqa: F401
    CAPABILITY,
    CRM,
    PEOPLE,
    _add_company,
    _add_member,
    _add_person,
    _address,
    _app_dsn,
    _assert_non_priv,
    _call,
    _ensure,
    _get_status,
    _in_tenant,
    _listed,
    _ok,
    _principal,
    _set_crm_access,
    ns,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
HOST = f"acme-{TAG}.test"


async def _add_sweep_alias(p: Any, org: str, entity_id: str, *aliases: str) -> int:
    """Append *aliases* with an admin UPDATE, as the sweep wrote them before
    KG-31b. No code writes an alias of a customer entity now, so the seed
    writes it as the owner role. Answers the number added."""
    with p.admin_engine.begin() as c:
        done = c.execute(text(
            "UPDATE kb_entities SET aliases = aliases || CAST(:a AS text[]) "
            "WHERE id = CAST(:i AS uuid) AND organization_id = CAST(:o AS uuid)"),
            {"a": list(aliases), "i": entity_id, "o": org})
    return len(aliases) if done.rowcount == 1 else 0


async def _as(p: Any, user: Any, fn: Any) -> Any:
    """Run ``fn()`` as a request of *user* runs: the tenant from the user."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant

    from tests.unit._tenant_ladder import tenant_engine_scope

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            token = bind_tenant(user.organization_id)
            try:
                return await fn()
            finally:
                release_tenant(token)
    finally:
        release_tenant(scope)


def _edge(p: Any, org: str, sk: str, sid: str, tk: str, tid: str,
          provenance: str = "EXTRACTED") -> None:
    confidence = 1.0 if provenance == "EXTRACTED" else 0.5
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO kb_links (organization_id, page_id, source_kind, source_id, "
            "relation, target_kind, target_id, provenance, confidence, created_by) "
            "VALUES (CAST(:o AS uuid), NULL, :sk, :sid, 'domain_company', :tk, :tid, "
            ":prov, :conf, 'system')"),
            {"o": org, "sk": sk, "sid": sid, "tk": tk, "tid": tid,
             "prov": provenance, "conf": confidence})


@pytest.fixture
async def customer(ns):  # noqa: F811 — a fixture
    """Org A: a customer with a typed alias and a sweep host alias, and two
    members, one of them outside the CRM group."""
    seller, outsider = _address("seller"), _address("outsider")
    seller_id = _add_member(ns, ns.org_a, seller)
    _add_member(ns, ns.org_a, outsider)
    from tests.unit.test_kc_entities_r8 import _add_group

    _add_group(ns, ns.org_a, f"sales{TAG}", [seller_id])
    _set_crm_access(ns, ns.org_a, "groups", [f"group:sales{TAG}"])
    company = _add_company(ns, ns.org_a, f"Acme {TAG}")
    eid = await _ensure(ns, ns.org_a, "crm_companies", company)
    assert eid is not None
    with ns.admin_engine.begin() as c:
        c.execute(text("UPDATE kb_entities SET aliases = ARRAY[:a] WHERE id = CAST(:i AS uuid)"),
                  {"a": f"ACME-{TAG}", "i": eid})
    assert await _add_sweep_alias(ns, ns.org_a, eid, HOST) == 1
    with ns.admin_engine.connect() as c:
        stored = c.execute(text("SELECT aliases FROM kb_entities WHERE id = CAST(:i AS uuid)"),
                           {"i": eid}).scalar()
    assert list(stored) == [f"ACME-{TAG}", HOST], "the seed must hold the host alias"
    return {
        "company": company, "eid": eid,
        "seller": _principal(seller, ns.org_a, CRM, PEOPLE),
        "outsider": _principal(outsider, ns.org_a, CRM, PEOPLE),
    }


# ── 1. The host alias never shows and never matches ─────────────────────────

async def test_a_crm_member_never_sees_the_host_alias(ns, customer, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    from gateway.kb_entities import resolver

    seller, eid = customer["seller"], customer["eid"]
    # EVERY alias of a customer entity hides, the dotted host and the plain
    # "ACME-<tag>" alike (the Opus review of PR 3023: a shape rule leaked
    # hosts that are not ASCII). No code writes one since KG-31b.
    want: list[str] = []
    listed = [r for r in await _listed(ns, seller, "customer") if r["id"] == eid]
    assert [r["aliases"] for r in listed] == [want]
    got = await _ok(ns, seller, "GET", f"/knowledge/entities/{eid}")
    assert got["aliases"] == want
    by_ref = await _ok(ns, seller, "POST", "/knowledge/entities/by-ref",
                       {"type": "customer", "ref_id": customer["company"]})
    assert by_ref["id"] == eid and by_ref["aliases"] == want
    everything = (await _ok(ns, seller, "GET", "/knowledge/entities"))["entities"]
    assert HOST not in str(everything)
    assert f"ACME-{TAG}" not in str(everything)

    # q never matches an alias of a customer entity, and still matches its name.
    assert await _listed(ns, seller, "customer", HOST) == []
    assert await _listed(ns, seller, "customer", f"acme-{TAG}.") == []
    assert eid in [r["id"] for r in await _listed(ns, seller, "customer", f"Acme {TAG}")]
    # resolve_alias never returns an alias of a customer entity either.
    assert await _in_tenant(ns, ns.org_a,
                            lambda db: resolver.resolve_alias(db, seller, HOST)) == []
    hits = await _in_tenant(ns, ns.org_a,
                            lambda db: resolver.resolve_alias(db, seller, f"acme-{TAG}"))
    assert eid not in [h["id"] for h in hits], "resolve_alias matched a hidden alias"


# ── 2. A member-typed alias on a Knowledge entity still shows ───────────────

async def test_a_typed_alias_on_a_knowledge_entity_shows(ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    space = (await _ok(ns, admin, "POST", "/knowledge/spaces",
                       {"name": f"Products {TAG}", "grants": []}, status=201))["id"]
    aliases = ["PX-1", "px1.example"]
    made = await _ok(ns, admin, "POST", "/knowledge/entities",
                     {"type": "product", "name": f"Penrose {TAG}", "space_id": space,
                      "aliases": aliases}, status=201)
    assert made["aliases"] == aliases
    assert (await _ok(ns, admin, "GET", f"/knowledge/entities/{made['id']}"))["aliases"] == aliases
    assert [r["id"] for r in await _listed(ns, admin, "product", "px1.example")] == [made["id"]]
    # The 409 of a taken name shows the entity to a caller who can see it.
    taken = await _call(ns, admin, "POST", "/knowledge/entities",
                        {"type": "product", "name": "px-1", "space_id": space})
    assert taken.status_code == 409
    assert taken.json()["entity"]["id"] == made["id"]
    assert taken.json()["entity"]["aliases"] == aliases


# ── 3. No owner row opens: 404, and no body names the entity ────────────────

async def test_no_owner_row_gives_404_and_no_body(ns, customer, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    eid = customer["eid"]
    outsider = customer["outsider"]
    response = await _call(ns, outsider, "GET", f"/knowledge/entities/{eid}")
    assert response.status_code == 404
    assert TAG not in response.text and eid not in response.text
    assert await _listed(ns, outsider, "customer", f"acme-{TAG}") == []
    refused = await _call(ns, outsider, "POST", "/knowledge/entities/by-ref",
                          {"type": "customer", "ref_id": customer["company"]})
    assert refused.status_code == 404 and TAG not in refused.text

    # A create of a taken name in a space the member cannot open: 404 with no
    # entity in the body, never a 409. writable_space gives this 404 first,
    # before the name check. Only a race reaches the 404 of the name check,
    # and test_kg_entity_visibility.py reaches it with no database.
    admin = _principal(_address("admin"), ns.org_a, CAPABILITY)
    space = (await _ok(ns, admin, "POST", "/knowledge/spaces",
                       {"name": f"Closed {TAG}", "grants": []}, status=201))["id"]
    product = await _ok(ns, admin, "POST", "/knowledge/entities",
                        {"type": "product", "name": f"Secret {TAG}", "space_id": space},
                        status=201)
    stranger = _principal(_address("stranger"), ns.org_a)
    again = await _call(ns, stranger, "POST", "/knowledge/entities",
                        {"type": "product", "name": f"Secret {TAG}", "space_id": space})
    assert again.status_code == 404
    assert product["id"] not in again.text and "entity" not in again.json()


# ── 4. visible_links, and one visible set across the readers ────────────────

async def test_visible_links_and_one_visible_set(ns, customer, app_engine, monkeypatch) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    from acb_common import get_settings
    from gateway.kb_entities import graph, visibility
    from gateway.retrieval import company as search
    from gateway.retrieval.sources import Hit

    monkeypatch.setattr(get_settings(), "graph_search_orgs", "*", raising=False)
    monkeypatch.setattr(search, "CARD_BUDGET_S", 120.0)
    acme = customer["company"]
    shown = _add_person(ns, ns.org_a, f"Shown {TAG}")
    gone = _add_person(ns, ns.org_a, f"Gone {TAG}", status="alumni")
    unsure = _add_person(ns, ns.org_a, f"Unsure {TAG}")
    _edge(ns, ns.org_a, "company", acme, "person", shown)
    _edge(ns, ns.org_a, "company", acme, "person", gone)
    _edge(ns, ns.org_a, "company", acme, "person", unsure, "AMBIGUOUS")

    seller = customer["seller"]
    edges = await _in_tenant(ns, ns.org_a,
                             lambda db: graph.read_edges(db, seller, "company", acme))
    assert len(edges) == 3, "the seed must hold three links"
    kept = await _as(ns, seller, lambda: visibility.visible_links(seller, edges))
    assert [e.target_id for e in kept] == [shown]

    # A member who cannot open the customer sees no link at all.
    outsider = customer["outsider"]
    assert await _as(ns, outsider, lambda: visibility.visible_links(outsider, edges)) == []

    # The Knowledge GET, the related step and the card agree for the seller.
    assert (await _ok(ns, seller, "GET", f"/knowledge/entities/{customer['eid']}"))["id"] \
        == customer["eid"]
    anchor = Hit(app="crm", kind="company", id=acme, title="", hint="", href="")

    async def step() -> list[Any]:
        return await search._related_step(
            seller, [anchor], ["acme"], since=None,
            until=asyncio.get_running_loop().time() + 120.0)

    related = await _as(ns, seller, step)
    card, _loaded, _cut = await _as(ns, seller, lambda: search.card_related(
        seller, anchor, ["acme"]))
    persons = {h.id for h in related if h.kind == "person"}
    assert persons == {shown}
    assert {h.id for h in card if h.kind == "person"} == persons
    assert {e.target_id for e in kept} == persons


# ── 5. Org B sees nothing of org A ──────────────────────────────────────────

async def test_org_b_sees_nothing_of_org_a(ns, customer, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    from gateway.kb_entities import graph, resolver, visibility

    acme, eid = customer["company"], customer["eid"]
    person = _add_person(ns, ns.org_a, f"Linked {TAG}")
    _edge(ns, ns.org_a, "company", acme, "person", person)
    _set_crm_access(ns, ns.org_b, "everyone", [])
    b = _principal(_address("b"), ns.org_b, CRM, PEOPLE, CAPABILITY)
    _add_member(ns, ns.org_b, b.email)

    response = await _call(ns, b, "GET", f"/knowledge/entities/{eid}")
    assert response.status_code == 404 and TAG not in response.text
    assert await _listed(ns, b, "customer", f"acme-{TAG}") == []
    assert await _listed(ns, b, "customer", HOST) == []
    assert await _in_tenant(ns, ns.org_b,
                            lambda db: resolver.resolve_alias(db, b, f"acme-{TAG}")) == []
    assert await _in_tenant(ns, ns.org_b,
                            lambda db: visibility.visible_entities(db, b, [eid])) == {}
    assert await _in_tenant(ns, ns.org_b,
                            lambda db: graph.read_edges(db, b, "company", acme)) == []
    # With the links of org A in hand, org B opens neither end.
    seller = customer["seller"]
    edges = await _in_tenant(ns, ns.org_a,
                             lambda db: graph.read_edges(db, seller, "company", acme))
    assert edges
    assert await _as(ns, b, lambda: visibility.visible_links(b, edges)) == []
