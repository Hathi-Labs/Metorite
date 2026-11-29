"""R8 — KG-23a (task 4178): the graph review on a real database.

Spec: ``project-docs/specs/knowledge_graph.md`` §4.2, §4.4, §8, §13.5 and the
KG-23a row of §9. Code: ``gateway/kb_entities/graph.py`` (the review half)
and ``gateway/routes/knowledge/graph_review.py``. The checks with no
database are in ``test_kg_link_confirm.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS). The sweep of KG-5 and the
pass of KG-20 write each AMBIGUOUS row, so no row here is hand made:

1. a manager confirms one candidate of a set. It reads EXTRACTED 1.0 with
   the manager's address, and each other candidate reads removed. The next
   ``sweep_org`` and ``write_connection_edges`` leave every row the same;
2. an unconfirm restores the set, and the next sweep keeps it;
3. a removed edge that a manager restores returns, and the next sweep keeps
   it. A candidate that a confirm removed does not restore alone;
4. through the real router: an org off ``GRAPH_REVIEW_ORGS`` gets 404, a
   member without ``knowledge:manage`` gets 403, and a set with one end
   hidden from the manager gives no row, no count and 404 on each act;
5. org B reads and writes no set of org A;
6. one mail from alice@ to bob@ gives two sets. A confirm of alice's
   candidate leaves bob's rows live, and bob's set confirms on its own. A
   new candidate of a confirmed identifier shows with the kept row, and its
   confirm refuses;
8. two confirms of one set at once: one wins, the other answers 409, and
   none answers 500;
7. the read pages by a cursor: with one source to a page, a hidden set that
   comes first never stops the read, and each visible set shows once.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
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
    _add_member,
    _address,
    _assert_non_priv,
    _call,
    _calls_at_once,
    _in_tenant,
    _ok,
    _principal,
    _set_crm_access,
    ns,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
HOST = f"kg23-{TAG}.test"
EMAIL = "feature:email"


def _seed(c: Any, org: str, owner: str) -> dict[str, str]:
    """One org: a set of three for ``dup@`` whose person is alumni, so the
    manager cannot open it, and a set of two for ``q@`` that opens."""
    ids: dict[str, str] = {}
    for key, name, address, status in (("p", "Dup", "dup", "alumni"),
                                       ("q", "Que", "q", "active")):
        ids[key] = str(c.execute(text(
            "INSERT INTO people (name, email, status, organization_id) VALUES "
            "(:n, :e, :s, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"{name} {TAG}", "e": f"{address}@{HOST}", "s": status, "o": org},
        ).scalar_one())
    for key, address in (("c1", "dup"), ("c2", "DUP"), ("d", "Q")):
        ids[key] = str(c.execute(text(
            "INSERT INTO crm_contacts (first_name, email, organization_id) VALUES "
            "(:n, :e, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"kg23-{key}-{TAG}", "e": f"{address}@{HOST}", "o": org}).scalar_one())
    account = str(c.execute(text(
        "INSERT INTO email_accounts (user_id, provider, email_address, "
        "credentials_encrypted, in_all_inboxes, organization_id) VALUES (:u, "
        "'microsoft', :m, 'x', true, CAST(:o AS uuid)) RETURNING id"),
        {"u": owner, "m": f"box-{uuid.uuid4().hex[:8]}@kg23.test", "o": org}).scalar_one())
    ids["account"] = account
    for key, sender in (("e", f"dup@{HOST}"), ("e2", f"q@{HOST}")):
        ids[key] = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, subject, body_text, received_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :pm, 'inbox', CAST(:f AS jsonb), "
            "'[]'::jsonb, 'Hi', 'body', now(), CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "pm": uuid.uuid4().hex, "o": org,
             "f": json.dumps({"email": sender, "name": "x"})}).scalar_one())
    return ids


@pytest.fixture
def world(ns, monkeypatch):  # noqa: F811 — a fixture
    """Both orgs seeded, the sweep and the review on, CRM open to everyone."""
    from acb_common import get_settings

    settings = get_settings()
    for name in ("graph_sweep_orgs", "graph_review_orgs"):
        monkeypatch.setattr(settings, name, "*", raising=False)
    w: dict[str, Any] = {}
    for side, org in (("a", ns.org_a), ("b", ns.org_b)):
        manager = _address(f"manager-{side}")
        _add_member(ns, org, manager)
        _set_crm_access(ns, org, "everyone", [])
        with ns.admin_engine.begin() as c:
            w[side] = _seed(c, org, manager)
        w[f"manager_{side}"] = _principal(manager, org, CAPABILITY, CRM, PEOPLE, EMAIL)
    ns.w = w
    yield ns
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE page_id IS NULL"))
        for side in ("a", "b"):
            s = w[side]
            c.execute(text("DELETE FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
                      {"a": s["account"]})
            c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                      {"a": s["account"]})
            c.execute(text("DELETE FROM crm_contacts WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"i": [s["c1"], s["c2"], s["d"]]})
            c.execute(text("DELETE FROM people WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"i": [s["p"], s["q"]]})


async def _sweep(p: Any, org: str) -> Any:
    from gateway.kb_entities import graph

    return await _in_tenant(p, org, lambda db: graph.sweep_org(db, org))


def _keys(s: dict[str, str]) -> list[tuple[str, str, str]]:
    """One Books customer of the pass of KG-20, at the address of the set."""
    return [(f"conn-{TAG}:{s['e']}", "address", f"dup@{HOST}")]


async def _connections(p: Any, org: str, s: dict[str, str]) -> Any:
    from gateway.kb_entities import graph

    return await _in_tenant(p, org, lambda db: graph.write_connection_edges(db, org, _keys(s)))


def _rows(p: Any, org: str) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Every graph row of the review relations of *org*, by (source, relation,
    target), with each column that a review act or a writer may change."""
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text AS id, source_id, relation, target_id, provenance, "
            "confidence, created_by, removed_at IS NOT NULL AS removed, removed_by "
            "FROM kb_links WHERE organization_id = CAST(:o AS uuid) AND page_id IS NULL "
            "AND relation IN ('participant', 'books_customer')"), {"o": org}).fetchall()
    return {(r.source_id, r.relation, r.target_id): {
        "id": r.id, "provenance": r.provenance, "confidence": round(float(r.confidence), 4),
        "created_by": r.created_by, "removed": r.removed, "removed_by": r.removed_by,
    } for r in rows}


THIRD, HALF = round(1 / 3, 4), 0.5


# ── 1. Confirm, and both writers leave the rows ─────────────────────────────

async def test_confirm_keeps_one_and_both_writers_leave_the_rows(world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _sweep(world, org)
    await _connections(world, org, s)
    rows = _rows(world, org)
    kept = rows[(s["e"], "participant", s["p"])]
    for t in ("p", "c1", "c2"):
        assert rows[(s["e"], "participant", s[t])]["provenance"] == "AMBIGUOUS"
        assert rows[(s["e"], "participant", s[t])]["confidence"] == THIRD
    conn = f"conn-{TAG}:{s['e']}"
    # The pass counts the person too, so each contact row reads 1/3.
    assert rows[(conn, "books_customer", s["c1"])]["confidence"] == THIRD

    done = await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, kept["id"]))
    assert done is not None and len(done.changed) == 2
    book = rows[(conn, "books_customer", s["c1"])]
    booked = await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, book["id"]))
    assert booked is not None and len(booked.changed) == 1

    after = _rows(world, org)
    me = admin.email.lower()
    assert after[(s["e"], "participant", s["p"])] | {"id": None} == {
        "id": None, "provenance": "EXTRACTED", "confidence": 1.0, "created_by": me,
        "removed": False, "removed_by": None}
    for t in ("c1", "c2"):
        gone = after[(s["e"], "participant", s[t])]
        assert gone["removed"] and gone["removed_by"] == graph.CONFIRM_MARK + kept["id"]
        assert gone["provenance"] == "AMBIGUOUS" and gone["confidence"] == THIRD
    assert after[(conn, "books_customer", s["c1"])]["created_by"] == me
    assert after[(conn, "books_customer", s["c2"])]["removed_by"] == \
        graph.CONFIRM_MARK + book["id"]
    # The other set of the org is not touched.
    assert after[(s["e2"], "participant", s["q"])] == rows[(s["e2"], "participant", s["q"])]

    # The next sweep and the next pass change no row of either set.
    await _sweep(world, org)
    await _connections(world, org, s)
    assert _rows(world, org) == after
    # A second confirm of the kept row, and a confirm of a removed row, refuse.
    for eid in (kept["id"], after[(s["e"], "participant", s["c1"])]["id"]):
        assert await _in_tenant(world, org, lambda db, e=eid: graph.confirm_edge(db, admin, e)) \
            is None
    assert _rows(world, org) == after


# ── 2. Unconfirm restores the set ───────────────────────────────────────────

async def test_unconfirm_restores_the_set(world) -> None:
    from fastapi import HTTPException
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _sweep(world, org)
    before = _rows(world, org)
    kept = before[(s["e"], "participant", s["p"])]["id"]
    # A row that no confirm kept does not unconfirm.
    assert await _in_tenant(world, org, lambda db: graph.unconfirm_edge(db, admin, kept)) is None

    await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, kept))
    member = _principal(_address("member"), org, CRM, PEOPLE)
    with pytest.raises(HTTPException) as refused:
        await _in_tenant(world, org, lambda db: graph.unconfirm_edge(db, member, kept))
    assert refused.value.status_code == 403

    back = await _in_tenant(world, org, lambda db: graph.unconfirm_edge(db, admin, kept))
    assert back is not None and len(back.changed) == 2
    assert _rows(world, org) == before
    await _sweep(world, org)
    assert _rows(world, org) == before


# ── 3. Remove and restore ───────────────────────────────────────────────────

async def test_a_restored_edge_returns_and_the_sweep_keeps_it(world) -> None:
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _sweep(world, org)
    before = _rows(world, org)
    edge = before[(s["e2"], "participant", s["d"])]["id"]
    assert await _in_tenant(world, org, lambda db: graph.remove_edge(db, admin, edge))
    await _sweep(world, org)
    assert _rows(world, org)[(s["e2"], "participant", s["d"])]["removed"]

    assert await _in_tenant(world, org, lambda db: graph.restore_edge(db, admin, edge))
    assert not await _in_tenant(world, org, lambda db: graph.restore_edge(db, admin, edge))
    await _sweep(world, org)
    assert _rows(world, org) == before

    # A candidate that a confirm removed comes back only by the unconfirm.
    kept = before[(s["e"], "participant", s["p"])]["id"]
    await _in_tenant(world, org, lambda db: graph.confirm_edge(db, admin, kept))
    sibling = before[(s["e"], "participant", s["c1"])]["id"]
    assert not await _in_tenant(world, org, lambda db: graph.restore_edge(db, admin, sibling))
    assert _rows(world, org)[(s["e"], "participant", s["c1"])]["removed"]


# ── 4. The routes ───────────────────────────────────────────────────────────

async def test_the_routes_gate_and_open_every_end(world, monkeypatch) -> None:
    from acb_common import get_settings

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _sweep(world, org)
    rows = _rows(world, org)
    open_set = {rows[(s["e2"], "participant", s[t])]["id"]: t for t in ("q", "d")}
    q_edge = rows[(s["e2"], "participant", s["q"])]["id"]
    d_edge = rows[(s["e2"], "participant", s["d"])]["id"]
    hidden = rows[(s["e"], "participant", s["c1"])]["id"]

    monkeypatch.setattr(get_settings(), "graph_review_orgs", "", raising=False)
    assert (await _call(world, admin, "GET", "/knowledge/graph/review")).status_code == 404
    off = await _call(world, admin, "POST", f"/knowledge/graph/edges/{q_edge}/confirm")
    assert off.status_code == 404
    monkeypatch.setattr(get_settings(), "graph_review_orgs", org, raising=False)
    member = _principal(_address("member"), org, CRM, PEOPLE, EMAIL)
    assert (await _call(world, member, "GET", "/knowledge/graph/review")).status_code == 403
    no = await _call(world, member, "POST", f"/knowledge/graph/edges/{q_edge}/confirm")
    assert no.status_code == 403

    # The set of dup@ has an alumni person, so it gives no row and no count.
    got = await _ok(world, admin, "GET", "/knowledge/graph/review")
    mine = [x for x in got["sets"] if x["source"]["id"] in (s["e"], s["e2"])]
    assert [x["source"]["id"] for x in mine] == [s["e2"]]
    assert {c["edge_id"] for c in mine[0]["candidates"]} == set(open_set)
    assert mine[0]["relation"] == "participant" and mine[0]["confidence"] == HALF
    assert got["count"] == len(got["sets"])
    assert s["p"] not in json.dumps(got) and "Que" not in json.dumps(got)
    for act in ("confirm", "remove", "restore", "unconfirm"):
        response = await _call(world, admin, "POST", f"/knowledge/graph/edges/{hidden}/{act}")
        assert response.status_code == 404, act

    confirmed = await _ok(world, admin, "POST", f"/knowledge/graph/edges/{q_edge}/confirm")
    assert confirmed == {"edge_id": q_edge, "removed": [d_edge]}
    after = await _ok(world, admin, "GET", "/knowledge/graph/review")
    assert s["e2"] not in [x["source"]["id"] for x in after["sets"]]
    assert after["count"] == got["count"] - 1
    again = await _call(world, admin, "POST", f"/knowledge/graph/edges/{q_edge}/confirm")
    assert again.status_code == 409
    undone = await _ok(world, admin, "POST", f"/knowledge/graph/edges/{q_edge}/unconfirm")
    assert undone == {"edge_id": q_edge, "restored": [d_edge]}
    assert _rows(world, org) == rows

    await _ok(world, admin, "POST", f"/knowledge/graph/edges/{d_edge}/remove")
    assert _rows(world, org)[(s["e2"], "participant", s["d"])]["removed"]
    await _ok(world, admin, "POST", f"/knowledge/graph/edges/{d_edge}/restore")
    assert _rows(world, org) == rows


# ── 5. Org B reads and writes no set of org A ───────────────────────────────

async def test_org_b_reads_and_writes_no_set_of_org_a(world) -> None:
    from gateway.kb_entities import graph

    a, b = world.org_a, world.org_b
    s, admin_b = world.w["a"], world.w["manager_b"]
    await _sweep(world, a)
    await _sweep(world, b)
    rows_a, rows_b = _rows(world, a), _rows(world, b)
    ids_a = {r["id"] for r in rows_a.values()}
    edge_a = rows_a[(s["e2"], "participant", s["q"])]["id"]

    page = await _in_tenant(world, b, lambda db: graph.review_page(db, admin_b, sources=1000))
    assert page.sources and all(src[1] not in (s["e"], s["e2"]) for src in page.sources)
    assert not ids_a & {c.id for sets in page.sets.values() for x in sets for c in x.candidates}
    assert await _in_tenant(world, b, lambda db: graph.edge_set(db, admin_b, edge_a)) is None
    assert await _in_tenant(world, b, lambda db: graph.confirm_edge(db, admin_b, edge_a)) is None
    assert await _in_tenant(world, b, lambda db: graph.unconfirm_edge(db, admin_b, edge_a)) is None
    assert not await _in_tenant(world, b, lambda db: graph.remove_edge(db, admin_b, edge_a))
    assert not await _in_tenant(world, b, lambda db: graph.restore_edge(db, admin_b, edge_a))
    got = await _ok(world, admin_b, "GET", "/knowledge/graph/review")
    assert not ids_a & {c["edge_id"] for x in got["sets"] for c in x["candidates"]}
    for act in ("confirm", "unconfirm", "remove", "restore"):
        response = await _call(world, admin_b, "POST", f"/knowledge/graph/edges/{edge_a}/{act}")
        assert response.status_code == 404, act
    assert _rows(world, a) == rows_a and _rows(world, b) == rows_b


# ── 6. Two identifiers of one source are two sets ───────────────────────────

def _mail(p: Any, org: str, account: str, sender: str, to: list[str]) -> str:
    with p.admin_engine.begin() as c:
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, subject, body_text, received_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :pm, 'inbox', CAST(:f AS jsonb), "
            "CAST(:t AS jsonb), 'Hi', 'body', now(), CAST(:o AS uuid)) RETURNING id"),
            {"a": account, "pm": uuid.uuid4().hex, "o": org,
             "f": json.dumps({"email": sender, "name": "x"}),
             "t": json.dumps([{"email": t, "name": "y"} for t in to])}).scalar_one())


def _holder(p: Any, org: str, table: str, address: str) -> str:
    with p.admin_engine.begin() as c:
        if table == "people":
            return str(c.execute(text(
                "INSERT INTO people (name, email, status, organization_id) VALUES "
                "(:n, :e, 'active', CAST(:o AS uuid)) RETURNING id"),
                {"n": f"kg23 {address}", "e": address, "o": org}).scalar_one())
        return str(c.execute(text(
            "INSERT INTO crm_contacts (first_name, email, organization_id) VALUES "
            "(:n, :e, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"kg23 {address}", "e": address, "o": org}).scalar_one())


async def test_two_identifiers_of_one_source_are_two_sets(world) -> None:
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    alice, bob = f"alice@{HOST}", f"bob@{HOST}"
    ids = {"ap": _holder(world, org, "people", alice),
           "ac": _holder(world, org, "crm_contacts", alice),
           "bp": _holder(world, org, "people", bob),
           "bc": _holder(world, org, "crm_contacts", bob)}
    mail = _mail(world, org, s["account"], alice, [bob])
    await _sweep(world, org)
    rows = _rows(world, org)
    edge = {k: rows[(mail, "participant", v)] for k, v in ids.items()}
    assert {(e["provenance"], e["confidence"]) for e in edge.values()} == {("AMBIGUOUS", HALF)}

    done = await _in_tenant(world, org,
                            lambda db: graph.confirm_edge(db, admin, edge["ap"]["id"]))
    assert done is not None and done.changed == (edge["ac"]["id"],)
    after = _rows(world, org)
    for k in ("bp", "bc"):
        assert after[(mail, "participant", ids[k])] == edge[k], "bob's rows must stay live"
    assert after[(mail, "participant", ids["ac"])]["removed"]

    # Bob's set confirms on its own, and touches nothing of alice's.
    bob_done = await _in_tenant(world, org,
                                lambda db: graph.confirm_edge(db, admin, edge["bc"]["id"]))
    assert bob_done is not None and bob_done.changed == (edge["bp"]["id"],)
    final = _rows(world, org)
    assert final[(mail, "participant", ids["ap"])]["created_by"] == admin.email.lower()
    assert final[(mail, "participant", ids["bc"])]["created_by"] == admin.email.lower()
    got = await _ok(world, admin, "GET", "/knowledge/graph/review?limit=200")
    assert mail not in [x["source"]["id"] for x in got["sets"]]

    # A new candidate of alice's address shows with the kept row, and its
    # confirm refuses: it never becomes a second EXTRACTED link.
    late = _holder(world, org, "crm_contacts", alice)
    ids["late"] = late
    await _sweep(world, org)
    new = _rows(world, org)[(mail, "participant", late)]
    assert new["provenance"] == "AMBIGUOUS" and not new["removed"]
    got = await _ok(world, admin, "GET", "/knowledge/graph/review?limit=200")
    (shown,) = [x for x in got["sets"] if x["source"]["id"] == mail]
    assert {(c["edge_id"], c["kept"]) for c in shown["candidates"]} == {
        (edge["ap"]["id"], True), (new["id"], False)}
    refused = await _call(world, admin, "POST", f"/knowledge/graph/edges/{new['id']}/confirm")
    assert refused.status_code == 409
    assert await _in_tenant(world, org,
                            lambda db: graph.confirm_edge(db, admin, new["id"])) is None
    assert _rows(world, org)[(mail, "participant", late)] == new

    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE id = CAST(:m AS uuid)"), {"m": mail})
        c.execute(text("DELETE FROM crm_contacts WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": [ids["ac"], ids["bc"], late]})
        c.execute(text("DELETE FROM people WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": [ids["ap"], ids["bp"]]})


# ── 7. The read pages by a cursor ───────────────────────────────────────────

async def test_the_read_pages_past_hidden_sets(world, monkeypatch) -> None:
    from gateway.kb_entities import graph

    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    # Three more mails from dup@, whose set is hidden (an alumni person). Their
    # ids sort first, so the hidden sources fill the first pages.
    hidden = [f"00000000-0000-4000-8000-{TAG}000{i}" for i in range(3)]
    with world.admin_engine.begin() as c:
        for mid in hidden:
            c.execute(text(
                "INSERT INTO email_messages (id, account_id, provider_message_id, folder, "
                "from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:m AS uuid), CAST(:a AS uuid), :pm, 'inbox', "
                "CAST(:f AS jsonb), '[]'::jsonb, 'Hi', 'body', now(), CAST(:o AS uuid))"),
                {"m": mid, "a": s["account"], "pm": uuid.uuid4().hex, "o": org,
                 "f": json.dumps({"email": f"dup@{HOST}", "name": "x"})})
    await _sweep(world, org)
    with world.admin_engine.connect() as c:
        first = c.execute(text(
            "SELECT source_id FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND provenance = 'AMBIGUOUS' AND removed_at IS NULL "
            "ORDER BY source_kind, source_id LIMIT 1"), {"o": org}).scalar_one()
    assert first == hidden[0], "the hidden sources must come first"
    # One source to a page, so each hidden source fills a page on its own.
    monkeypatch.setattr(graph, "REVIEW_PAGE_SOURCES", 1)
    import acb_llm.key_store as key_store
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "acb_master_key", "kg23a-r8-cursor-master-key",
                        raising=False)
    monkeypatch.setattr(key_store, "_store", None)
    seen: list[str] = []
    got = await _ok(world, admin, "GET", "/knowledge/graph/review?limit=1")
    pages = 1
    seen += [x["source"]["id"] for x in got["sets"]]
    while got["next"]:
        # The cursor is sealed: no hidden source id reads in it.
        assert not any(h in got["next"] for h in hidden)
        got = await _ok(world, admin, "GET", f"/knowledge/graph/review?limit=1&after={got['next']}")
        seen += [x["source"]["id"] for x in got["sets"]]
        pages += 1
        assert pages < 50
    assert s["e2"] in seen and s["e"] not in seen
    assert not set(hidden) & set(seen)
    assert len(seen) == len(set(seen))
    with world.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": hidden})


# ── 8. Two confirms of one set at once ──────────────────────────────────────

async def test_two_confirms_at_once_give_one_win_and_one_409(world) -> None:
    org, s, admin = world.org_a, world.w["a"], world.w["manager_a"]
    await _sweep(world, org)
    rows = _rows(world, org)
    q = rows[(s["e2"], "participant", s["q"])]["id"]
    d = rows[(s["e2"], "participant", s["d"])]["id"]
    got = await _calls_at_once(world, admin, [
        ("POST", f"/knowledge/graph/edges/{q}/confirm", None),
        ("POST", f"/knowledge/graph/edges/{d}/confirm", None)])
    assert sorted(r.status_code for r in got) == [200, 409], [r.text for r in got]
    after = _rows(world, org)
    states = {after[(s["e2"], "participant", s[t])]["removed"] for t in ("q", "d")}
    assert states == {True, False}
