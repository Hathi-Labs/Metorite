"""R8 — WS-KG KG-20: the Books customers as graph nodes, on a real database.

Spec: ``project-docs/specs/knowledge_graph.md`` §3.1a, §3.4, §4.1, §13.5 and
the KG-20 row of §9. ``api_connections.md`` §4.0, "Rules for the first caller
of ``org_read``". Code: ``gateway/kb_entities/graph_connections.py``,
``graph.write_connection_edges`` and the ``connections`` source of
``gateway/retrieval/sources.py``. The checks with no database are in
``test_kg_connection_nodes.py``.

Against a REAL Postgres with the whole ladder, as the NON-privileged role of
the phase-4 rehearsal (no superuser, no BYPASSRLS). The connection row, the
store, the credential, the tenant session and ``org_read`` are real. Only the
wire, the DNS lookup and Redis are fakes (``tests/unit/_api_call_fakes.py``),
so no socket opens and no real credential exists.

1. With the flag off, the pass writes nothing and sends no call.
2. A full pass writes ``books_customer`` rows of ids only: ``label`` NULL,
   ``created_by`` the resolver, no field value in any column. Two candidates
   give AMBIGUOUS rows. A key that five candidates hold gives no row.
3. A partial pass (the share stops it) deletes nothing.
4. A record gone from a full read loses its row.
5. A member with the grant sees the node through the related step of company
   search. A member without the grant sees no node and no count.
6. Org B reads no node of org A, with the ids of org A in hand.
7. Every call goes to the Books host, through the call door of ``org_read``.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from typing import Any
from urllib.parse import urlsplit

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.kb_entities.graph_connections", reason="gateway not installed")

from sqlalchemy import text

from tests.unit import _api_call_fakes as f
from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_api_connections_r8 import (  # noqa: F401
    _app_dsn,
    _assert_non_priv,
    _seed,
    ns,
    org_reads,
)
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
HOST = f"acme-{TAG}.example"
#: The field values of the Books answer. No row may hold one of them.
VALUES = (f"buyer@{HOST}", HOST, "Acme Buyer", "4600001", "Twin Buyer", f"twin@{HOST}",
          "+91 98765 43210", "Gone Buyer", f"gone@{HOST}")


def _contact(cid: str, name: str, **fields: Any) -> dict[str, Any]:
    return {"contact_id": cid, "contact_type": "customer", "contact_name": name,
            "company_name": name, **fields}


def _answer(contacts: list[dict[str, Any]], more: bool) -> Any:
    from gateway import outbound_guard

    body = json.dumps({"code": 0, "message": "success", "contacts": contacts,
                       "page_context": {"page": 1, "per_page": 19, "has_more_page": more}})
    return outbound_guard.Answer(status_code=200, body=body.encode())


@pytest.fixture
def world(ns, org_reads, monkeypatch):  # noqa: F811 — a fixture
    """The flags of the pass and of the search, and CRM rows in org A."""
    from acb_common import get_settings

    settings = get_settings()
    for name in ("graph_connection_orgs", "graph_sweep_orgs", "graph_search_orgs"):
        monkeypatch.setattr(settings, name, "*", raising=False)
    w: dict[str, Any] = {"org": ns.org_a, "org_b": ns.org_b}
    with ns.admin_engine.begin() as c:
        w["company"] = str(c.execute(text(
            "INSERT INTO crm_companies (name, website, organization_id) VALUES "
            "(:n, :w, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"Acme {TAG}", "w": f"https://www.{HOST}/", "o": ns.org_a}).scalar_one())
        w["contact"] = str(c.execute(text(
            "INSERT INTO crm_contacts (first_name, email, organization_id) VALUES "
            "(:n, :e, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"kg20-{TAG}", "e": f"Buyer@{HOST}", "o": ns.org_a}).scalar_one())
        # Two contacts with one address: AMBIGUOUS.
        w["twins"] = [str(c.execute(text(
            "INSERT INTO crm_contacts (first_name, email, organization_id) VALUES "
            "(:n, :e, CAST(:o AS uuid)) RETURNING id"),
            {"n": f"kg20-{TAG}", "e": f"twin@{HOST}", "o": ns.org_a}).scalar_one())
            for _ in range(2)]
        # Five contacts with one phone: a shared key links nothing.
        for _ in range(5):
            c.execute(text(
                "INSERT INTO crm_contacts (first_name, phone, organization_id) VALUES "
                "(:n, '+91 98765 43210', CAST(:o AS uuid))"),
                {"n": f"kg20-{TAG}", "o": ns.org_a})
    yield w
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE relation = 'books_customer'"))
        c.execute(text("DELETE FROM crm_contacts WHERE first_name = :n"), {"n": f"kg20-{TAG}"})
        c.execute(text("DELETE FROM crm_companies WHERE name = :n"), {"n": f"Acme {TAG}"})


async def _pass(p: Any, org: str) -> Any:
    from gateway.kb_entities import graph_connections

    async with tenant_engine_scope(_app_dsn(p)):
        return await graph_connections.run_pass(org)


def _rows(p: Any, org: str) -> list[dict[str, Any]]:
    with p.admin_engine.connect() as c:
        return [dict(r._mapping) for r in c.execute(text(
            "SELECT * FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND relation = 'books_customer' ORDER BY target_kind, target_id"), {"o": org})]


def _connection(p: Any, org: str) -> str:
    with p.admin_engine.connect() as c:
        return str(c.execute(text(
            "SELECT id FROM integration_connections WHERE organization_id = CAST(:o AS uuid) "
            "AND provider = 'api:zoho_books'"), {"o": org}).scalar_one())


FULL = [
    _contact("4600001", "Acme Buyer", email=f"buyer@{HOST}", phone="+91 98765 43210"),
    _contact("4600002", "Twin Buyer", email=f"twin@{HOST}"),
]


# ── The pass ─────────────────────────────────────────────────────────────────


async def test_the_flag_off_writes_nothing_and_calls_nothing(
        ns, world, app_engine, monkeypatch) -> None:  # noqa: F811
    from acb_common import get_settings

    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, f.credential())
    ns.wire.answer = [_answer(FULL, False)]
    monkeypatch.setattr(get_settings(), "graph_connection_orgs", "", raising=False)
    result = await _pass(ns, ns.org_a)
    assert result.stopped == "flag_off"
    assert ns.wire.sent == [] and _rows(ns, ns.org_a) == []


async def test_a_full_pass_writes_ids_only(ns, world, app_engine) -> None:  # noqa: F811
    from gateway.kb_entities import graph

    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, f.credential())
    cid = _connection(ns, ns.org_a)
    ns.wire.answer = [_answer(FULL[:1], True), _answer(FULL[1:], False)]
    result = await _pass(ns, ns.org_a)
    assert result.full and result.pages == 2 and result.records == 2
    rows = _rows(ns, ns.org_a)
    got = {(r["source_id"], r["target_kind"], r["target_id"], r["provenance"]) for r in rows}
    w = world
    assert got == {
        (f"{cid}:4600001", "company", w["company"], "EXTRACTED"),
        (f"{cid}:4600001", "contact", w["contact"], "EXTRACTED"),
        (f"{cid}:4600002", "company", w["company"], "EXTRACTED"),
        *((f"{cid}:4600002", "contact", t, "AMBIGUOUS") for t in w["twins"]),
    }, "the shared phone links none of its five contacts"
    for r in rows:
        assert r["source_kind"] == "connection_record" and r["page_id"] is None
        assert r["label"] is None and r["created_by"] == graph.RESOLVER
        blob = json.dumps({k: str(v) for k, v in r.items()}).lower()
        for value in VALUES:
            if value == "4600001":
                continue  # the record key is the id itself
            assert value.lower() not in blob, value
    # Every call went through the call door, to the Books host and path.
    assert len(ns.wire.sent) == 2
    for sent in ns.wire.sent:
        assert urlsplit(sent.url).path == "/books/v3/contacts" and sent.method == "GET"
    # A second full pass writes nothing new.
    ns.wire.answer = [_answer(FULL, False)]
    again = await _pass(ns, ns.org_a)
    assert again.full and sum(again.written.values()) == 0
    assert len(_rows(ns, ns.org_a)) == len(rows)


async def test_a_partial_pass_writes_nothing_and_a_full_one_deletes(
        ns, world, org_reads, monkeypatch) -> None:  # noqa: F811
    from gateway.connections import api_org_read

    await _seed(ns, ns.org_a, f.credential())
    cid = _connection(ns, ns.org_a)
    gone = _contact("4600009", "Gone Buyer", email=f"gone@{HOST}", website=HOST)
    ns.wire.answer = [_answer([*FULL, gone], False)]
    assert (await _pass(ns, ns.org_a)).full
    assert f"{cid}:4600009" in {r["source_id"] for r in _rows(ns, ns.org_a)}
    before = _rows(ns, ns.org_a)
    # A share of one call: page 2 meets `org_read_share`, so the pass is partial.
    org_reads.data.clear()
    monkeypatch.setattr(api_org_read, "org_read_share", lambda budget: 1)
    fresh = _contact("4600005", "Fresh Buyer", email=f"buyer@{HOST}")
    ns.wire.answer = [_answer([*FULL[:1], fresh], True), _answer(FULL[1:], False)]
    partial = await _pass(ns, ns.org_a)
    assert not partial.full and partial.stopped == "org_read_share"
    assert len(ns.wire.sent) == 2, "one call of the partial pass, none past the share"
    assert _rows(ns, ns.org_a) == before, "a partial pass writes and deletes nothing"
    assert f"{cid}:4600005" not in {r["source_id"] for r in _rows(ns, ns.org_a)}
    # A full read with no 4600009: its rows go, and the others stay.
    org_reads.data.clear()
    ns.wire.answer = [_answer(FULL, False)]
    full = await _pass(ns, ns.org_a)
    assert full.full and sum(full.deleted.values()) == 1
    after = {r["source_id"] for r in _rows(ns, ns.org_a)}
    assert f"{cid}:4600009" not in after and f"{cid}:4600001" in after


async def test_a_removed_row_is_never_written_again(ns, world) -> None:  # noqa: F811
    await _seed(ns, ns.org_a, f.credential())
    ns.wire.answer = [_answer(FULL[:1], False)]
    await _pass(ns, ns.org_a)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE kb_links SET removed_at = now(), removed_by = 'admin@x.test' "
            "WHERE relation = 'books_customer' AND target_kind = 'company'"))
    ns.wire.answer = [_answer(FULL[:1], False)]
    await _pass(ns, ns.org_a)
    company = [r for r in _rows(ns, ns.org_a) if r["target_kind"] == "company"]
    assert len(company) == 1 and company[0]["removed_at"] is not None


# ── Who sees a node ──────────────────────────────────────────────────────────


def _member(email: str, org: str, *perms: str) -> Any:
    from acb_auth import UserContext, UserRole, build_access

    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:crm", *perms]))


async def _related(p: Any, user: Any, company: str) -> list[Any]:
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway.retrieval import company as search
    from gateway.retrieval.sources import Hit

    anchor = Hit(app="crm", kind="company", id=company, title="", hint="", href="")
    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)):
            token = bind_tenant(user.organization_id)
            try:
                return await search._related_step(
                    user, [anchor], ["acme"], since=None,
                    until=asyncio.get_running_loop().time() + 60.0)
            finally:
                release_tenant(token)
    finally:
        release_tenant(scope)


async def test_only_a_member_with_the_grant_sees_the_node(
        ns, world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    await _seed(ns, ns.org_a, f.credential())
    cid = _connection(ns, ns.org_a)
    ns.wire.answer = [_answer(FULL[:1], False)]
    await _pass(ns, ns.org_a)
    ns.wire.sent.clear()
    granted = _member("granted@kg20.test", ns.org_a, *f.ADMIN_PERMS)
    got = await _related(ns, granted, world["company"])
    nodes = [h for h in got if h.kind == "connection_record"]
    assert [(h.id, h.title, h.app) for h in nodes] == [
        (f"{cid}:4600001", "A Zoho Books customer", "connections")]
    # The grant mark `admin` asks for `integrations:manage` too.
    no_manage = _member("member@kg20.test", ns.org_a, *f.MEMBER_PERMS)
    nobody = _member("nobody@kg20.test", ns.org_a)
    for user in (no_manage, nobody):
        got = await _related(ns, user, world["company"])
        assert not [h for h in got if h.kind == "connection_record"], user.email
        assert not [h for h in got if "connection" in json.dumps(h.__dict__, default=str)]
    assert ns.wire.sent == [], "the open reader reads no record of the outside API"


async def test_org_b_reads_no_node_of_org_a(ns, world) -> None:  # noqa: F811
    from gateway.kb_entities import graph_connections

    await _seed(ns, ns.org_a, f.credential())
    await _seed(ns, ns.org_b, f.credential(f.S_ACCESS_B, f.S_REFRESH_B, books_org=f.BOOKS_ORG_B))
    cid = _connection(ns, ns.org_a)
    ns.wire.answer = [_answer(FULL[:1], False)]
    await _pass(ns, ns.org_a)
    assert _rows(ns, ns.org_b) == []
    b = _member("granted-b@kg20.test", ns.org_b, *f.ADMIN_PERMS)
    assert not [h for h in await _related(ns, b, world["company"])
                if h.kind == "connection_record"]
    async with tenant_engine_scope(_app_dsn(ns)):
        assert await graph_connections.open_records(b, [f"{cid}:4600001"]) == []
        # Non-vacuity: a member of org A with the grant opens it.
        a = _member("granted@kg20.test", ns.org_a, *f.ADMIN_PERMS)
        assert await graph_connections.open_records(a, [f"{cid}:4600001"]) == [
            (f"{cid}:4600001", "zoho_books")]


async def test_the_page_cap_writes_nothing(ns, world, monkeypatch) -> None:  # noqa: F811
    """An org above the page cap gets no node until a cursor that spans
    nights lands (review of KG-20, P2)."""
    from gateway.kb_entities import graph_connections

    await _seed(ns, ns.org_a, f.credential())
    monkeypatch.setattr(graph_connections, "MAX_PAGES_PER_NIGHT", 1)
    ns.wire.answer = [_answer(FULL, True)]
    result = await _pass(ns, ns.org_a)
    assert not result.full and result.stopped == "page_cap"
    assert _rows(ns, ns.org_a) == []


# ── One count for each customer (review of KG-20, P1) ────────────────────────


async def test_one_customer_with_two_candidates_is_ambiguous_for_both(
        ns, world, app_engine) -> None:  # noqa: F811
    """With a default code (+91, ten digits), one national phone gives two
    keys. Case A: X holds `+91 91234 56780`, Y holds `9123456780`. Both meet
    the customer `9123456780`, so both rows are AMBIGUOUS, never Y at 1.0.
    Case B: `6591234567` meets an Indian contact by one key and a Singapore
    contact by the other. Both rows are AMBIGUOUS. Case C: an address meets
    one contact and the phone meets another. Both rows are AMBIGUOUS."""
    _assert_non_priv(app_engine)
    org = ns.org_a
    made: dict[str, str] = {}
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO wa_accounts (user_id, phone_number, phone_number_id, "
            "credentials_encrypted, organization_id) VALUES ('kg20@x.test', "
            "'+91 99887 76655', :pn, 'x', CAST(:o AS uuid))"),
            {"pn": f"pn-kg20-{TAG}", "o": org})
        for name, phone, email in (
                ("x", "+91 91234 56780", None), ("y", "9123456780", None),
                ("india", "+91 65912 34567", None), ("singapore", "+65 9123 4567", None),
                ("mail", None, f"mail@{HOST}"), ("phone", "+91 90000 11111", None)):
            made[name] = str(c.execute(text(
                "INSERT INTO crm_contacts (first_name, phone, email, organization_id) "
                "VALUES (:n, :p, :e, CAST(:o AS uuid)) RETURNING id"),
                {"n": f"kg20-{TAG}", "p": phone, "e": email, "o": org}).scalar_one())
    try:
        await _seed(ns, org, f.credential())
        cid = _connection(ns, org)
        ns.wire.answer = [_answer([
            _contact("4700001", "Case A", phone="9123456780"),
            _contact("4700002", "Case B", phone="6591234567"),
            _contact("4700003", "Case C", email=f"mail@{HOST}", mobile="+91 90000 11111"),
        ], False)]
        result = await _pass(ns, org)
        assert result.full
        got = {(r["source_id"], r["target_id"]): (r["provenance"], round(r["confidence"], 2))
               for r in _rows(ns, org) if r["target_kind"] == "contact"}
        amb = ("AMBIGUOUS", 0.5)
        assert got == {
            (f"{cid}:4700001", made["x"]): amb, (f"{cid}:4700001", made["y"]): amb,
            (f"{cid}:4700002", made["india"]): amb,
            (f"{cid}:4700002", made["singapore"]): amb,
            (f"{cid}:4700003", made["mail"]): amb, (f"{cid}:4700003", made["phone"]): amb,
        }
    finally:
        with ns.admin_engine.begin() as c:
            c.execute(text("DELETE FROM wa_accounts WHERE phone_number_id = :pn"),
                      {"pn": f"pn-kg20-{TAG}"})


# ── One pass a night (review of KG-20, P2) ───────────────────────────────────


async def test_a_restart_seeds_no_second_pass_on_one_day(
        ns, world, monkeypatch) -> None:  # noqa: F811
    """`queue.seen_key` reads a job of the day in ANY state on the real table.
    A done job still stops the seed after a restart empties the memory."""
    from datetime import UTC, datetime

    from gateway.kb_entities import graph_connections

    monkeypatch.setattr(graph_connections, "_SEEDED_DAY", {})
    night = datetime(2026, 11, 29, 21, 15, tzinfo=UTC)
    async with tenant_engine_scope(_app_dsn(ns)):
        await graph_connections.seed(ns.org_a, night)
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE jobs SET state = 'done', finished_at = now() WHERE kind = :k "
            "AND organization_id = CAST(:o AS uuid)"),
            {"k": graph_connections.CONNECTION_KIND, "o": ns.org_a})
    graph_connections._SEEDED_DAY.clear()
    async with tenant_engine_scope(_app_dsn(ns)):
        await graph_connections.seed(ns.org_a, night.replace(minute=45))
    with ns.admin_engine.begin() as c:
        rows = c.execute(text(
            "SELECT state FROM jobs WHERE kind = :k AND organization_id = CAST(:o AS uuid)"),
            {"k": graph_connections.CONNECTION_KIND, "o": ns.org_a}).all()
        c.execute(text("DELETE FROM jobs WHERE kind = :k"),
                  {"k": graph_connections.CONNECTION_KIND})
    assert [r[0] for r in rows] == ["done"]
