"""R8 — exact identifiers to records on a real database (WS-KG KG-5).

Spec: ``project-docs/specs/knowledge_graph.md`` §3.3, §4.1 (``participant``,
``domain_company`` and the address half of ``attendee``), §4.2, §4.3, §4.4
and the KG-5 and KG-31b rows of §9. Code: ``gateway/kb_entities/graph.py``.
The checks with no database are in ``tests/unit/test_kg_links_writer.py``.

Against a REAL Postgres with the phase-4 promotion, as the NON-privileged
role (no superuser, no BYPASSRLS):

1. the exact case: one address, one contact phone or one website host with
   one candidate gives an EXTRACTED row at 1.0. The sweep makes no entity
   and no alias for the company (KG-31b). ``WWW.Client`` matches ``client``;
2. the ambiguous case: two candidates give one AMBIGUOUS row for each, at
   0.5, and never a guess. A host that two companies share gives no row;
3. the free-mail and site cases: a free-mail sender, a linkedin.com or a
   github.com website and a company address (not a website) map to no
   company;
4. privacy: a phone on ``people`` (a private field) gives no edge, and it
   does not make a contact match AMBIGUOUS;
5. the rows follow the data: EXTRACTED turns AMBIGUOUS and back, a stale row
   goes, a removed row stays removed, and a sweep with no change changes 0
   rows. The edge goes when two companies share the host;
6. each one-company host that sends mail gets its edge and no entity, also a
   host longer than an alias may be. A company that moves its website loses
   the old edge, and the company that takes the host gets it;
7. tenant isolation: org B holds the same addresses, and no sweep reads or
   writes across the orgs;
8. KG-21, behind ``GRAPH_KEYS_ORGS``: a national contact phone links the
   E.164 ``wa_id`` of a sender under the org's own calling code. Two
   candidates give AMBIGUOUS, a number that ``SHARED_KEY_MIN`` contacts hold
   links nothing, two calling codes give no default, and the flag off writes
   what KG-5 wrote;
9. KG-21, the tax id half: a GSTIN of a Zoho Books customer and the same
   GSTIN in the certified tax id field of a CRM company (SEM-22) link them
   with a ``books_customer`` row of ids only. Two companies give AMBIGUOUS,
   a GSTIN that ``SHARED_KEY_MIN`` companies hold links nothing, and a junk
   value is no candidate. A domain and a GSTIN that name two companies give
   AMBIGUOUS. A removed row stays removed. A changed or removed certified
   field, and each switch off, move or delete the tax id rows. Org B links
   nothing of org A.

Mutation: drop the ``c.n <`` limit of the company form of
``graph.CONNECTION_FORMS`` and the shared case fails. Count the companies of
one key, not of one customer, and the domain case fails. Read ``custom`` with no check of the certified field, and
the changed field case fails.
"""

from __future__ import annotations

import itertools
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
from tests.unit.test_kb_pages_r8 import (  # noqa: F401
    CAPABILITY,
    _address,
    _app_dsn,
    _assert_non_priv,
    _principal,
    ns,
)

# ⚠️ Every test here needs the real database. Without this gate the suite
# ERRORS where no ladder URL is set (the deploy run), and the deploy stops.
pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
ACME = f"acme-{TAG}.test"          # the domain of the people of the org
CLIENT = f"client-{TAG}.test"      # one CRM company
SHARED = f"shared-{TAG}.test"      # two CRM companies
MAILONLY = f"mailonly-{TAG}.test"  # a company address, and no website
PHONE = "+91 98765 " + str(10000 + int(TAG[:4], 16) % 89999)
WA_ID = "".join(ch for ch in PHONE if ch.isdigit())


def _id() -> str:
    return str(uuid.uuid4())


def _mail(c: Any, org: str, account: str, mid: str, sender: str, to: list[str]) -> None:
    c.execute(text(
        "INSERT INTO email_messages (id, account_id, provider_message_id, "
        "from_address, to_addresses, organization_id) VALUES (CAST(:m AS uuid), "
        "CAST(:a AS uuid), :pm, CAST(:f AS jsonb), CAST(:t AS jsonb), CAST(:o AS uuid))"),
        {"m": mid, "a": account, "pm": f"pm-{mid}", "o": org,
         "f": json.dumps({"email": sender, "name": "x"}),
         "t": json.dumps([{"email": a, "name": "y"} for a in to])})


def _seed_org(c: Any, org: str, who: str) -> dict[str, str]:
    """The same addresses, phone and hosts in each org, as the owner role."""
    ids = {k: _id() for k in (
        "ravi", "dup_person", "free_person", "meera", "dup_contact",
        "client", "shared1", "shared2", "freemail_co", "linked_co", "mailonly_co",
        "github_co", "account", "e1", "e2", "e3", "e4", "e5", "e6", "wa_account", "chat", "wa1",
        "meeting")}
    p = {**ids, "o": org, "me": who, "tag": TAG, "acme": ACME, "client_d": CLIENT,
         "shared": SHARED, "shared2_site": f"http://www.{SHARED}:8080/", "mailonly": MAILONLY, "phone": PHONE, "wa_id": WA_ID}
    stmts = (
        # Ravi's phone is a private field. It equals Meera's mobile.
        "INSERT INTO people (id, name, email, phone, source, organization_id) VALUES "
        "(CAST(:ravi AS uuid), 'Ravi', 'ravi@' || :acme, :phone, 'kg5', CAST(:o AS uuid))",
        "INSERT INTO people (id, name, email, source, organization_id) VALUES "
        "(CAST(:dup_person AS uuid), 'Dup', 'dup@' || :shared, 'kg5', CAST(:o AS uuid))",
        "INSERT INTO people (id, name, email, source, organization_id) VALUES "
        "(CAST(:free_person AS uuid), 'Free', 'free-' || :tag || '@gmail.com', 'kg5', "
        "CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:client AS uuid), 'Client', 'HTTPS://WWW.' || upper(:client_d) || '/about', "
        "CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:shared1 AS uuid), 'Shared one', :shared, CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:shared2 AS uuid), 'Shared two', :shared2_site, CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:freemail_co AS uuid), 'Free mail Co', 'http://gmail.com', CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:linked_co AS uuid), 'Linked Co', 'https://www.linkedin.com/company/x', "
        "CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
        "(CAST(:github_co AS uuid), 'Git Co', 'https://github.com/acme', CAST(:o AS uuid))",
        "INSERT INTO crm_companies (id, name, email, organization_id) VALUES "
        "(CAST(:mailonly_co AS uuid), 'Mail only', 'info@' || :mailonly, CAST(:o AS uuid))",
        "INSERT INTO crm_contacts (id, first_name, email, mobile, company_id, "
        "organization_id) VALUES (CAST(:meera AS uuid), 'Meera', 'Meera@' || :client_d, "
        ":phone, CAST(:client AS uuid), CAST(:o AS uuid))",
        "INSERT INTO crm_contacts (id, first_name, email, organization_id) VALUES "
        "(CAST(:dup_contact AS uuid), 'Dup', 'DUP@' || :shared, CAST(:o AS uuid))",
        "INSERT INTO email_accounts (id, user_id, provider, email_address, "
        "credentials_encrypted, organization_id) VALUES (CAST(:account AS uuid), :me, "
        "'imap', :me, 'x', CAST(:o AS uuid))",
        "INSERT INTO wa_accounts (id, user_id, phone_number, phone_number_id, "
        "credentials_encrypted, organization_id) VALUES (CAST(:wa_account AS uuid), :me, "
        "'+10000' || :tag, 'pn-' || :wa_account, 'x', CAST(:o AS uuid))",
        "INSERT INTO wa_chats (id, account_id, wa_chat_id, organization_id) VALUES "
        "(CAST(:chat AS uuid), CAST(:wa_account AS uuid), :wa_id, CAST(:o AS uuid))",
        "INSERT INTO wa_messages (id, account_id, chat_id, wa_message_id, sender, "
        "organization_id) VALUES (CAST(:wa1 AS uuid), CAST(:wa_account AS uuid), "
        "CAST(:chat AS uuid), 'wamid-' || :wa1, jsonb_build_object('wa_id', "
        "CAST(:wa_id AS text), 'name', 'Meera'), CAST(:o AS uuid))",
        "INSERT INTO meeting (id, platform, start_at, attendees, organization_id) VALUES "
        "(CAST(:meeting AS uuid), 'meet', now(), jsonb_build_array(jsonb_build_object("
        "'email', ' RAVI@' || :acme || ' ', 'name', 'Ravi')), CAST(:o AS uuid))",
    )
    for sql in stmts:
        c.execute(text(sql), p)
    acct = ids["account"]
    # E1: Meera of the client writes to Ravi. One candidate for each.
    _mail(c, org, acct, ids["e1"], f"meera@{CLIENT}", [f"Ravi@{ACME}"])
    # E2: an address that a person and a contact both hold, at a host that
    # two companies share.
    _mail(c, org, acct, ids["e2"], f"Dup@{SHARED}", [])
    # E3: a free-mail sender. A person holds the address, and a company names
    # the domain, which never counts.
    _mail(c, org, acct, ids["e3"], f"free-{TAG}@gmail.com", [])
    # E4: a sender at linkedin.com, which a company names as its website.
    _mail(c, org, acct, ids["e4"], f"li-{TAG}@linkedin.com", [])
    # E5: a sender at a domain that only a company address holds.
    _mail(c, org, acct, ids["e5"], f"x@{MAILONLY}", [])
    # E6: a sender at github.com, which a company names as its website.
    _mail(c, org, acct, ids["e6"], f"notify-{TAG}@github.com", [])
    return ids


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811 — a fixture
    with promoted.admin_engine.begin() as c:
        a = _seed_org(c, promoted.org_a, f"kg5-a-{TAG}@kg5-r8.test")
        b = _seed_org(c, promoted.org_b, f"kg5-b-{TAG}@kg5-r8.test")
    return {"a": a, "b": b}


@pytest.fixture
def kg(ns, seeded, monkeypatch):  # noqa: F811 — a fixture
    """The switch on for every org. Each test starts with no graph row and no
    entity."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "graph_sweep_orgs", "*", raising=False)
    ns.seeded = seeded
    yield ns
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE page_id IS NULL"))
        c.execute(text("DELETE FROM kb_entities WHERE ref_table = 'crm_companies'"))


def _admin(p: Any, sql: str, params: dict[str, Any]) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(sql), params)


async def _in_org(p: Any, org: str, fn: Any) -> Any:
    """Run ``fn(db)`` in ``tenant_session(org)``, as the app role."""
    from acb_common.db import clear_tenant, release_tenant, tenant_session

    from tests.unit._tenant_ladder import tenant_engine_scope

    scope = clear_tenant()
    try:
        async with tenant_engine_scope(_app_dsn(p)), tenant_session(org) as db:
            return await fn(db)
    finally:
        release_tenant(scope)


async def _sweep(p: Any, org: str) -> Any:
    from gateway.kb_entities import graph

    return await _in_org(p, org, lambda db: graph.sweep_org(db, org))


_KG5 = ("participant", "domain_company", "attendee")


def _rows(p: Any, org: str, *, with_removed: bool = False
          ) -> dict[tuple[str, ...], tuple[str, float]]:
    """The KG-5 rows of *org*: the key to (provenance, confidence)."""
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT source_kind, source_id, relation, target_kind, target_id, "
            "provenance, confidence, page_id IS NULL AS no_page, created_by "
            "FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND relation = ANY(:r) AND (:w OR removed_at IS NULL)"),
            {"o": org, "r": list(_KG5), "w": with_removed}).fetchall()
    assert all(r.no_page and r.created_by == "system:identifier" for r in rows)
    return {(r.source_kind, r.source_id, r.relation, r.target_kind, r.target_id):
            (r.provenance, round(float(r.confidence), 4)) for r in rows}


ONE, HALF = ("EXTRACTED", 1.0), ("AMBIGUOUS", 0.5)


def _expected(s: dict[str, str]) -> dict[tuple[str, ...], tuple[str, float]]:
    return {
        # The exact case. `WWW.CLIENT-…/about` is the host `client-…`.
        ("email", s["e1"], "participant", "contact", s["meera"]): ONE,
        ("email", s["e1"], "participant", "person", s["ravi"]): ONE,
        ("email", s["e1"], "domain_company", "company", s["client"]): ONE,
        ("meeting", s["meeting"], "attendee", "person", s["ravi"]): ONE,
        # Meera's mobile, and never Ravi's private phone: one candidate.
        ("whatsapp", s["wa1"], "participant", "contact", s["meera"]): ONE,
        # The ambiguous case: a person and a contact. The shared host gives
        # no `domain_company` row at all.
        ("email", s["e2"], "participant", "person", s["dup_person"]): HALF,
        ("email", s["e2"], "participant", "contact", s["dup_contact"]): HALF,
        # The free-mail case: the address maps to its person, the domain to
        # no company. E4 (linkedin.com) and E5 (a company address) give none.
        ("email", s["e3"], "participant", "person", s["free_person"]): ONE,
    }


def _aliases(p: Any, org: str) -> dict[str, list[str]]:
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT ref_id::text AS ref, aliases FROM kb_entities "
            "WHERE organization_id = CAST(:o AS uuid) AND ref_table = 'crm_companies'"),
            {"o": org}).fetchall()
    return {r.ref: sorted(r.aliases) for r in rows}


@_DB_GATE
async def test_the_exact_ambiguous_free_mail_and_site_cases(kg, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a = kg.seeded["a"]
    result = await _sweep(kg, kg.org_a)
    got = _rows(kg, kg.org_a)
    assert got == _expected(a)
    assert result.written["participant"] == 6
    assert result.written["domain_company"] == 1
    assert not any(k[4] in {a["shared1"], a["shared2"], a["freemail_co"], a["linked_co"],
                            a["mailonly_co"], a["github_co"]} for k in got)
    assert not any(k[1] in {a["e4"], a["e5"], a["e6"]} for k in got)
    # The private phone of Ravi gives no WhatsApp edge to a person.
    assert not any(k[0] == "whatsapp" and k[3] == "person" for k in got)
    # KG-31b: the sweep makes no entity and writes no alias, also for the
    # one-company host. The edge above holds the match.
    assert _aliases(kg, kg.org_a) == {}


@_DB_GATE
async def test_the_rows_follow_the_data_and_a_removed_row_stays(kg) -> None:
    from gateway.kb_entities import graph

    a, o = kg.seeded["a"], kg.org_a
    meera_key = ("email", a["e1"], "participant", "contact", a["meera"])
    first = await _sweep(kg, o)
    assert first.changes > 0
    quiet = await _sweep(kg, o)
    assert quiet.changes == 0, quiet  # no insert, no update, no delete

    twin, other = _id(), _id()
    try:
        # A second contact with Meera's address: EXTRACTED turns AMBIGUOUS.
        _admin(kg, "INSERT INTO crm_contacts (id, first_name, email, organization_id) "
               "VALUES (CAST(:i AS uuid), 'Twin', :e, CAST(:o AS uuid))",
               {"i": twin, "e": f"meera@{CLIENT}", "o": o})
        r = await _sweep(kg, o)
        rows = _rows(kg, o)
        assert rows[meera_key] == HALF
        assert rows[("email", a["e1"], "participant", "contact", twin)] == HALF
        assert (r.updated["participant"], r.written["participant"]) == (1, 1)

        # It goes away: AMBIGUOUS turns EXTRACTED, and its stale row goes.
        _admin(kg, "DELETE FROM crm_contacts WHERE id = CAST(:i AS uuid)", {"i": twin})
        r = await _sweep(kg, o)
        assert _rows(kg, o) == _expected(a)
        assert (r.updated["participant"], r.deleted["participant"]) == (1, 1)

        # Ravi's address changes: his two address rows are stale and go.
        _admin(kg, "UPDATE people SET email = :e WHERE id = CAST(:i AS uuid)",
               {"e": f"ravi-new@{ACME}", "i": a["ravi"]})
        r = await _sweep(kg, o)
        rows = _rows(kg, o)
        assert ("email", a["e1"], "participant", "person", a["ravi"]) not in rows
        assert ("meeting", a["meeting"], "attendee", "person", a["ravi"]) not in rows
        assert (r.deleted["participant"], r.deleted["attendee"]) == (1, 1)
        _admin(kg, "UPDATE people SET email = :e WHERE id = CAST(:i AS uuid)",
               {"e": f"ravi@{ACME}", "i": a["ravi"]})
        await _sweep(kg, o)

        # An admin removes the free-mail edge. A second candidate appears and
        # goes again: the removed row keeps its removal and its values.
        admin = _principal(_address("admin"), o, CAPABILITY)
        edges = await _in_org(kg, o, lambda db: graph.read_edges(db, admin, "email", a["e3"]))
        (target,) = [e for e in edges if e.target_id == a["free_person"]]
        assert await _in_org(kg, o, lambda db: graph.remove_edge(db, admin, target.id))
        free_key = ("email", a["e3"], "participant", "person", a["free_person"])
        _admin(kg, "INSERT INTO crm_contacts (id, first_name, email, organization_id) "
               "VALUES (CAST(:i AS uuid), 'Other', :e, CAST(:o AS uuid))",
               {"i": other, "e": f"free-{TAG}@gmail.com", "o": o})
        await _sweep(kg, o)
        assert _rows(kg, o, with_removed=True)[free_key] == ONE
        assert free_key not in _rows(kg, o)
        _admin(kg, "DELETE FROM crm_contacts WHERE id = CAST(:i AS uuid)", {"i": other})
        await _sweep(kg, o)
        with kg.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT removed_at IS NOT NULL AS gone, provenance, (SELECT count(*) "
                "FROM kb_links k WHERE k.organization_id = l.organization_id "
                "AND k.source_id = l.source_id AND k.relation = l.relation "
                "AND k.target_id = l.target_id) AS n "
                "FROM kb_links l WHERE l.id = CAST(:i AS uuid)"), {"i": target.id}).one()
        assert row.gone and row.provenance == "EXTRACTED" and row.n == 1
        assert (await _sweep(kg, o)).changes == 0
    finally:
        _admin(kg, "DELETE FROM crm_contacts WHERE id = ANY(CAST(:i AS uuid[]))",
               {"i": [twin, other]})
        _admin(kg, "UPDATE people SET email = :e WHERE id = CAST(:i AS uuid)",
               {"e": f"ravi@{ACME}", "i": a["ravi"]})


@_DB_GATE
async def test_a_host_that_turns_shared_loses_its_edge(kg) -> None:
    a, o = kg.seeded["a"], kg.org_a
    domain_key = ("email", a["e1"], "domain_company", "company", a["client"])
    await _sweep(kg, o)
    assert _aliases(kg, o) == {}  # KG-31b: no entity, no alias
    try:
        _admin(kg, "UPDATE crm_companies SET website = :w WHERE id = CAST(:i AS uuid)",
               {"w": f"https://{CLIENT}", "i": a["shared1"]})
        # The client host is shared now. The shared host has one company
        # left, so E2 names it.
        r = await _sweep(kg, o)
        rows = _rows(kg, o)
        assert domain_key not in rows
        assert rows[("email", a["e2"], "domain_company", "company", a["shared2"])] == ONE
        assert r.deleted["domain_company"] == 1
        assert _aliases(kg, o) == {}
    finally:
        _admin(kg, "UPDATE crm_companies SET website = :w WHERE id = CAST(:i AS uuid)",
               {"w": SHARED, "i": a["shared1"]})
    r = await _sweep(kg, o)
    assert _rows(kg, o) == _expected(a)
    assert (r.written["domain_company"], r.deleted["domain_company"]) == (1, 1)
    assert _aliases(kg, o) == {}


@_DB_GATE
async def test_each_one_company_host_gets_its_edge_and_no_entity(kg) -> None:
    a, o = kg.seeded["a"], kg.org_a
    extra = {f"b{i}-{TAG}.test": (_id(), _id()) for i in (1, 2)}
    try:
        with kg.admin_engine.begin() as c:
            for host, (company, mail) in extra.items():
                c.execute(text(
                    "INSERT INTO crm_companies (id, name, website, organization_id) "
                    "VALUES (CAST(:i AS uuid), :h, :h, CAST(:o AS uuid))"),
                    {"i": company, "h": host, "o": o})
                _mail(c, o, a["account"], mail, f"x@{host}", [])
        # Three one-company hosts send mail. Each gets its edge, and the
        # sweep makes no entity for any of them (KG-31b).
        first = await _sweep(kg, o)
        assert first.written["domain_company"] == 3
        rows = _rows(kg, o)
        for _host, (company, mail) in extra.items():
            assert rows[("email", mail, "domain_company", "company", company)] == ONE
        assert _aliases(kg, o) == {}
        assert (await _sweep(kg, o)).changes == 0
    finally:
        with kg.admin_engine.begin() as c:
            for _host, (company, mail) in extra.items():
                c.execute(text("DELETE FROM email_messages WHERE id = CAST(:i AS uuid)"),
                          {"i": mail})
                c.execute(text("DELETE FROM crm_companies WHERE id = CAST(:i AS uuid)"),
                          {"i": company})


@_DB_GATE
async def test_org_b_reads_and_writes_nothing_of_org_a(kg) -> None:
    from gateway.kb_entities import graph

    a, b = kg.seeded["a"], kg.seeded["b"]
    # Both orgs hold the same addresses. Each sweep finds its own records,
    # with one candidate each, so no candidate of the other org counts.
    await _sweep(kg, kg.org_a)
    await _sweep(kg, kg.org_b)
    rows_a, rows_b = _rows(kg, kg.org_a), _rows(kg, kg.org_b)
    assert rows_a == _expected(a)
    assert rows_b == _expected(b)
    ids_a, ids_b = set(a.values()), set(b.values())
    assert all({k[1], k[4]} <= ids_a for k in rows_a)
    assert all({k[1], k[4]} <= ids_b for k in rows_b)
    assert _aliases(kg, kg.org_a) == {} and _aliases(kg, kg.org_b) == {}

    # A sweep in the session of B that names org A changes nothing of A.
    before_a = _rows(kg, kg.org_a)
    wrote = await _in_org(kg, kg.org_b, lambda db: graph.sweep_org(db, kg.org_a))
    assert wrote.changes == 0
    assert _rows(kg, kg.org_a) == before_a and _rows(kg, kg.org_b) == rows_b

    with kg.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE page_id IS NULL"))
        c.execute(text("DELETE FROM kb_entities WHERE ref_table = 'crm_companies'"))
    wrote = await _in_org(kg, kg.org_b, lambda db: graph.sweep_org(db, kg.org_a))
    assert wrote.changes == 0
    assert _rows(kg, kg.org_a) == {} and _rows(kg, kg.org_b) == {}
    assert _aliases(kg, kg.org_a) == {} and _aliases(kg, kg.org_b) == {}


LONG = f"{'a' * 60}.{'b' * 55}-{TAG}.test"  # 130 characters: longer than an alias


@_DB_GATE
async def test_a_host_longer_than_an_alias_gets_its_edge_and_no_entity(kg) -> None:
    assert len(LONG) == 130
    a, o = kg.seeded["a"], kg.org_a
    long_co = "00000000-0000-4000-8000-" + uuid.uuid4().hex[:12]
    extra_host, extra_co = f"b9-{TAG}.test", _id()
    mails = [_id(), _id()]
    try:
        with kg.admin_engine.begin() as c:
            for company, host, mail in ((long_co, LONG, mails[0]),
                                        (extra_co, extra_host, mails[1])):
                c.execute(text(
                    "INSERT INTO crm_companies (id, name, website, organization_id) "
                    "VALUES (CAST(:i AS uuid), 'Batch', :h, CAST(:o AS uuid))"),
                    {"i": company, "h": host, "o": o})
                _mail(c, o, a["account"], mail, f"x@{host}", [])
        await _sweep(kg, o)
        rows = _rows(kg, o)
        assert rows[("email", mails[0], "domain_company", "company", long_co)] == ONE
        assert rows[("email", mails[1], "domain_company", "company", extra_co)] == ONE
        assert _aliases(kg, o) == {}  # KG-31b: no entity, no alias
    finally:
        with kg.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"i": mails})
            c.execute(text("DELETE FROM crm_companies WHERE id = ANY(CAST(:i AS uuid[]))"),
                      {"i": [long_co, extra_co]})


@_DB_GATE
async def test_a_company_that_moves_its_website_loses_the_old_edge(
        kg, monkeypatch) -> None:
    from acb_common import get_settings
    from gateway.kb_entities import resolver

    a, o = kg.seeded["a"], kg.org_a
    moved = f"client-{TAG}.io"
    taker, mail = _id(), _id()
    settings = get_settings()
    monkeypatch.setattr(settings, "crm_enabled", True, raising=False)
    monkeypatch.setattr(settings, "crm_orgs", "*", raising=False)
    await _sweep(kg, o)
    assert _aliases(kg, o) == {}  # KG-31b: no entity, no alias
    try:
        # The client moves to a new host, and another company takes the old.
        with kg.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_companies SET website = :w "
                           "WHERE id = CAST(:i AS uuid)"),
                      {"w": f"https://{moved}", "i": a["client"]})
            c.execute(text(
                "INSERT INTO crm_companies (id, name, website, organization_id) "
                "VALUES (CAST(:i AS uuid), 'Taker', :w, CAST(:o AS uuid))"),
                {"i": taker, "w": CLIENT, "o": o})
            _mail(c, o, a["account"], mail, f"hello@{moved}", [])
        r = await _sweep(kg, o)
        rows = _rows(kg, o)
        assert ("email", a["e1"], "domain_company", "company", a["client"]) not in rows
        assert rows[("email", a["e1"], "domain_company", "company", taker)] == ONE
        assert rows[("email", mail, "domain_company", "company", a["client"])] == ONE
        assert (r.written["domain_company"], r.deleted["domain_company"]) == (2, 1)
        assert _aliases(kg, o) == {}  # KG-31b: no entity, no alias
        member = _principal(_address("crm"), o, "feature:crm", "admin:access:manage")
        # KG-31b: no alias exists, so no member resolves the old host.
        hits = await _in_org(kg, o, lambda db: resolver.resolve_alias(
            db, member, CLIENT, "customer"))
        assert hits == []
        assert (await _sweep(kg, o)).changes == 0
    finally:
        with kg.admin_engine.begin() as c:
            c.execute(text("DELETE FROM email_messages WHERE id = CAST(:i AS uuid)"),
                      {"i": mail})
            c.execute(text("DELETE FROM crm_companies WHERE id = CAST(:i AS uuid)"),
                      {"i": taker})
            c.execute(text("UPDATE crm_companies SET website = :w "
                           "WHERE id = CAST(:i AS uuid)"),
                      {"w": f"HTTPS://WWW.{CLIENT.upper()}/about", "i": a["client"]})


# ── KG-21: the phone in E.164 form, behind GRAPH_KEYS_ORGS ──────────────────
#
# The org's own WhatsApp number gives the default calling code. A national
# contact phone then meets the E.164 `wa_id` of a sender. A number that
# `SHARED_KEY_MIN` contacts hold links nothing. With the org off the flag,
# the sweep writes what KG-5 wrote.

#: The org's own WhatsApp number in each org: an Indian number.
OWN_NUMBER = "+91 80123 44420"
#: A national number with 10 digits, unique to this run.
NAT = "7" + f"{int(TAG, 16) % 10**9:09d}"
#: A number that many contacts share, unique to this run.
SHARED_NAT = "6" + f"{int(TAG, 16) % 10**9:09d}"


def _national(nsn: str) -> str:
    """*nsn* as a member writes it at home: a trunk 0 and a space."""
    return f"0{nsn[:5]} {nsn[5:]}"


def _wa_message(c: Any, org: str, s: dict[str, str], mid: str, wa_id: str) -> None:
    c.execute(text(
        "INSERT INTO wa_messages (id, account_id, chat_id, wa_message_id, sender, "
        "organization_id) VALUES (CAST(:m AS uuid), CAST(:a AS uuid), CAST(:c AS uuid), "
        "'wamid-' || :m, jsonb_build_object('wa_id', CAST(:w AS text), 'name', 'X'), "
        "CAST(:o AS uuid))"),
        {"m": mid, "a": s["wa_account"], "c": s["chat"], "w": wa_id, "o": org})


def _contact(c: Any, org: str, cid: str, *, phone: str | None = None,
             mobile: str | None = None) -> None:
    c.execute(text(
        "INSERT INTO crm_contacts (id, first_name, phone, mobile, organization_id) "
        "VALUES (CAST(:i AS uuid), 'Key', :p, :m, CAST(:o AS uuid))"),
        {"i": cid, "p": phone, "m": mobile, "o": org})


@pytest.fixture
def keyed(kg, monkeypatch):
    """Each org's WhatsApp account holds an Indian number. The test sets
    `graph_keys_orgs` itself. It removes each row it adds."""
    made: dict[str, list[str]] = {"contacts": [], "messages": [], "accounts": []}
    with kg.admin_engine.begin() as c:
        before = {o: c.execute(text(
            "SELECT phone_number FROM wa_accounts WHERE id = CAST(:i AS uuid)"),
            {"i": kg.seeded[k]["wa_account"]}).scalar_one()
            for k, o in (("a", kg.org_a), ("b", kg.org_b))}
        for k in ("a", "b"):
            c.execute(text("UPDATE wa_accounts SET phone_number = :n "
                           "WHERE id = CAST(:i AS uuid)"),
                      {"n": OWN_NUMBER, "i": kg.seeded[k]["wa_account"]})
    kg.made = made
    yield kg
    with kg.admin_engine.begin() as c:
        c.execute(text("DELETE FROM wa_messages WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": made["messages"]})
        c.execute(text("DELETE FROM crm_contacts WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": made["contacts"]})
        c.execute(text("DELETE FROM wa_accounts WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": made["accounts"]})
        for k, o in (("a", kg.org_a), ("b", kg.org_b)):
            c.execute(text("UPDATE wa_accounts SET phone_number = :n "
                           "WHERE id = CAST(:i AS uuid)"),
                      {"n": before[o], "i": kg.seeded[k]["wa_account"]})


def _keys(monkeypatch: Any, value: str) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "graph_keys_orgs", value, raising=False)


@_DB_GATE
async def test_kg21_a_national_phone_links_the_e164_whatsapp_sender(
        keyed, monkeypatch) -> None:
    from gateway.kb_entities import graph

    kg = keyed
    a, b = kg.seeded["a"], kg.seeded["b"]
    nat_a, nat_b, twin, wa2 = _id(), _id(), _id(), _id()
    kg.made["contacts"] += [nat_a, nat_b, twin]
    kg.made["messages"].append(wa2)
    with kg.admin_engine.begin() as c:
        # Both orgs hold the national number. Only org A has the message.
        _contact(c, kg.org_a, nat_a, phone=_national(NAT))
        _contact(c, kg.org_b, nat_b, phone=_national(NAT))
        _wa_message(c, kg.org_a, a, wa2, "91" + NAT)
    wa2_key = ("whatsapp", wa2, "participant", "contact", nat_a)

    # The flag off: the sweep writes what KG-5 wrote, and no KG-21 row.
    _keys(monkeypatch, "")
    await _sweep(kg, kg.org_a)
    assert _rows(kg, kg.org_a) == _expected(a)

    # The flag on: the national number meets the E.164 `wa_id`. The contact
    # of org B is no second candidate.
    _keys(monkeypatch, "*")
    r = await _sweep(kg, kg.org_a)
    assert _rows(kg, kg.org_a) == _expected(a) | {wa2_key: ONE}
    assert r.written["participant"] == 1
    assert (await _sweep(kg, kg.org_a)).changes == 0

    # Org B links nothing of org A, and holds only its own ids.
    await _sweep(kg, kg.org_b)
    rows_b = _rows(kg, kg.org_b)
    assert rows_b == _expected(b)
    ids_b = set(b.values()) | {nat_b}
    assert all({k[1], k[4]} <= ids_b for k in rows_b)
    wrote = await _in_org(kg, kg.org_b, lambda db: graph.sweep_org(db, kg.org_a))
    assert wrote.changes == 0

    # A second contact with the number in E.164 form: two candidates.
    with kg.admin_engine.begin() as c:
        _contact(c, kg.org_a, twin, mobile="+91 " + NAT)
    await _sweep(kg, kg.org_a)
    rows = _rows(kg, kg.org_a)
    assert rows[wa2_key] == HALF
    assert rows[("whatsapp", wa2, "participant", "contact", twin)] == HALF

    # The flag off again: the KG-5 form owns the rows. The national match
    # goes, and the digits of the twin still match, now with one candidate.
    _keys(monkeypatch, "")
    r = await _sweep(kg, kg.org_a)
    assert _rows(kg, kg.org_a) == _expected(a) | {
        ("whatsapp", wa2, "participant", "contact", twin): ONE}
    assert (r.deleted["participant"], r.updated["participant"]) == (1, 1)


@_DB_GATE
async def test_kg21_a_shared_number_links_nothing(keyed, monkeypatch) -> None:
    from gateway.kb_entities import graph

    kg = keyed
    a, o = kg.seeded["a"], kg.org_a
    wa3 = _id()
    held = [_id() for _ in range(graph.SHARED_KEY_MIN)]
    kg.made["contacts"] += held
    kg.made["messages"].append(wa3)
    _keys(monkeypatch, "*")
    with kg.admin_engine.begin() as c:
        _wa_message(c, o, a, wa3, "91" + SHARED_NAT)
        # One fewer than the limit, in three forms of one number.
        forms = (_national(SHARED_NAT), SHARED_NAT, "+91" + SHARED_NAT, "0091 " + SHARED_NAT)
        for cid, phone in zip(held[:-1], itertools.cycle(forms), strict=False):
            _contact(c, o, cid, phone=phone)
    await _sweep(kg, o)
    rows = _rows(kg, o)
    share = ("AMBIGUOUS", round(1 / (graph.SHARED_KEY_MIN - 1), 4))
    assert {k: v for k, v in rows.items() if k[1] == wa3} == {
        ("whatsapp", wa3, "participant", "contact", cid): share for cid in held[:-1]}

    # The limit: the number links nothing, and the rows of before go.
    with kg.admin_engine.begin() as c:
        _contact(c, o, held[-1], mobile=_national(SHARED_NAT))
    r = await _sweep(kg, o)
    assert not any(k[1] == wa3 for k in _rows(kg, o))
    assert r.deleted["participant"] == graph.SHARED_KEY_MIN - 1
    assert _rows(kg, o) == _expected(a)


@_DB_GATE
async def test_kg21_two_calling_codes_give_no_default(keyed, monkeypatch) -> None:
    kg = keyed
    a, o = kg.seeded["a"], kg.org_a
    nat, plus, wa2, account = _id(), _id(), _id(), _id()
    kg.made["contacts"] += [nat]
    kg.made["messages"].append(wa2)
    kg.made["accounts"].append(account)
    _keys(monkeypatch, "*")
    with kg.admin_engine.begin() as c:
        # A second WhatsApp number of the org, in the US.
        c.execute(text(
            "INSERT INTO wa_accounts (id, user_id, phone_number, phone_number_id, "
            "credentials_encrypted, organization_id) VALUES (CAST(:i AS uuid), :u, "
            "'+1 415 555 0100', 'pn-' || :i, 'x', CAST(:o AS uuid))"),
            {"i": account, "u": f"kg21-{TAG}@kg5-r8.test", "o": o})
        _contact(c, o, nat, phone=_national(NAT))
        _wa_message(c, o, a, wa2, "91" + NAT)
    await _sweep(kg, o)
    assert _rows(kg, o) == _expected(a)
    # A number in E.164 form still links with no default.
    kg.made["contacts"].append(plus)
    with kg.admin_engine.begin() as c:
        _contact(c, o, plus, phone="+91 " + NAT)
    await _sweep(kg, o)
    assert _rows(kg, o) == _expected(a) | {
        ("whatsapp", wa2, "participant", "contact", plus): ONE}


#: A Singapore number with 10 digits, unique to this run.
SG = "659" + f"{int(TAG, 16) % 10**7:07d}"


@_DB_GATE
async def test_kg21_a_foreign_number_with_no_plus_keeps_its_kg5_link(
        keyed, monkeypatch) -> None:
    """The org is Indian (91, 10 digits). A Singapore contact stored as
    `65 9123 4567`, with no +, has the national length too. It gives both
    keys, so the KG-5 link to the Singapore sender never drops."""
    kg = keyed
    a, o = kg.seeded["a"], kg.org_a
    sg, wa4 = _id(), _id()
    kg.made["contacts"].append(sg)
    kg.made["messages"].append(wa4)
    with kg.admin_engine.begin() as c:
        _contact(c, o, sg, phone=f"{SG[:2]} {SG[2:6]} {SG[6:]}")
        _wa_message(c, o, a, wa4, SG)
    key = ("whatsapp", wa4, "participant", "contact", sg)

    _keys(monkeypatch, "")
    await _sweep(kg, o)
    assert _rows(kg, o) == _expected(a) | {key: ONE}

    # The flag on: the same row stays, with no update and no delete.
    _keys(monkeypatch, "*")
    r = await _sweep(kg, o)
    assert _rows(kg, o) == _expected(a) | {key: ONE}
    assert r.changes == 0, r


# ── KG-21, the tax id half: a GSTIN of a Books customer meets the certified
#    tax id field of a CRM company (SEM-22) ─────────────────────────────────
#
# The pass of KG-20 holds the keys of a Books customer in memory only, so
# these tests call its writer, `graph.write_connection_edges`, in the tenant
# session of the org, as the pass does. The certified read and the company
# read are real, as the non-privileged role.

#: The certified field: its key is unique to this run.
TAX_FIELD = f"GSTIN_{TAG}"
#: The connection id of the source ends. No row of it needs to exist.
CONN = str(uuid.uuid4())


def _gst(seed: int, state: str = "27") -> str:
    """A valid GSTIN, unique to this run, with a PAN from *seed*."""
    from gateway.kb_entities import graph

    n = (int(TAG, 16) + seed * 7919) % 10**6
    letters = "".join("ABCDEFGHJKLMNPRSTUVW"[(n // 20**i) % 20] for i in range(4)) + "Z"
    head = f"{state}{letters}{n % 9000 + 1000:04d}F1Z"
    return head + graph.gstin_check(head)


def _restate(key: str, state: str) -> str:
    """*key* with another state code: the same PAN, so the same entity."""
    from gateway.kb_entities import graph

    head = state + key[2:14]
    return head + graph.gstin_check(head)


G1, G2 = _gst(1), _gst(2)
#: G1 as a member types it in the CRM: lower case, spaces and a label.
G1_TYPED = f"GSTIN: {G1[:2]} {G1[2:7].lower()} {G1[7:11]} {G1[11:]}"


def _src(record: str) -> str:
    return f"{CONN}:{record}"


def _certify(c: Any, org: str, field: str | None) -> None:
    """The admin answer of SEM-22 in the questions row, or no answer."""
    from gateway.crm_sync.terms import TAX_ID_QUESTION

    answers = {TAX_ID_QUESTION: {"field": field}} if field else {}
    c.execute(text(
        "INSERT INTO crm_sync_cursors (organization_id, module, last_status, cursor_state) "
        "VALUES (CAST(:o AS uuid), 'zoho:questions', 'ok', CAST(:s AS jsonb)) "
        "ON CONFLICT (organization_id, module) DO UPDATE SET cursor_state = CAST(:s AS jsonb)"),
        {"o": org, "s": json.dumps({"term_answers": answers})})


def _tax_company(c: Any, org: str, cid: str, value: Any, field: str = TAX_FIELD) -> None:
    c.execute(text(
        "INSERT INTO crm_companies (id, name, custom, organization_id) VALUES "
        "(CAST(:i AS uuid), 'Tax Co', CAST(:c AS jsonb), CAST(:o AS uuid))"),
        {"i": cid, "c": json.dumps({field: value}), "o": org})


@pytest.fixture
def taxed(kg, monkeypatch):
    """The keys switch and the SEM-22 switches on. In each org: a text field
    certified as `tax_id`, and one company that holds G1 in it. The test
    adds more companies in `made`, and the fixture removes them."""
    from acb_common import get_settings

    settings = get_settings()
    for name, value in {"crm_enabled": True, "crm_orgs": "*", "crm_catalogue_orgs": "*",
                        "crm_questions_orgs": "*", "crm_tax_id_term_orgs": "*",
                        "graph_keys_orgs": "*"}.items():
        monkeypatch.setattr(settings, name, value, raising=False)
    kg.tax = {"a": _id(), "b": _id()}
    kg.made = []
    with kg.admin_engine.begin() as c:
        for k, org in (("a", kg.org_a), ("b", kg.org_b)):
            for key in (TAX_FIELD, TAX_FIELD + "_new"):
                c.execute(text(
                    "INSERT INTO crm_field_defs (organization_id, entity, key, label, type, "
                    "source, provider_api_name, position) VALUES (CAST(:o AS uuid), "
                    "'company', :k, 'GSTIN', 'text', 'zoho', :k, 0)"), {"o": org, "k": key})
            _certify(c, org, TAX_FIELD)
            _tax_company(c, org, kg.tax[k], G1_TYPED)
    yield kg
    with kg.admin_engine.begin() as c:
        c.execute(text("DELETE FROM kb_links WHERE relation = 'books_customer'"))
        c.execute(text("DELETE FROM crm_companies WHERE id = ANY(CAST(:i AS uuid[]))"),
                  {"i": [*kg.tax.values(), *kg.made]})
        for org in (kg.org_a, kg.org_b):
            c.execute(text("DELETE FROM crm_field_defs WHERE organization_id = CAST(:o AS uuid) "
                           "AND key LIKE :k"), {"o": org, "k": f"{TAX_FIELD}%"})
            c.execute(text("DELETE FROM crm_sync_cursors WHERE organization_id = "
                           "CAST(:o AS uuid) AND module = 'zoho:questions'"), {"o": org})


async def _books(p: Any, org: str, triples: list[tuple[str, str, str]]) -> Any:
    from gateway.kb_entities import graph

    return await _in_org(p, org, lambda db: graph.write_connection_edges(db, org, triples))


def _book_rows(p: Any, org: str, *, with_removed: bool = False
               ) -> dict[tuple[str, str, str], tuple[str, float]]:
    """The `books_customer` rows of *org* to a company: (source, target) to
    (provenance, confidence). Each row holds ids only."""
    from gateway.kb_entities import graph

    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT * FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND relation = 'books_customer' AND target_kind = 'company' "
            "AND (:w OR removed_at IS NULL)"), {"o": org, "w": with_removed}).fetchall()
    out = {}
    for r in rows:
        m = r._mapping
        assert m["source_kind"] == "connection_record" and m["page_id"] is None
        assert m["label"] is None and m["created_by"] == graph.RESOLVER
        blob = json.dumps({k: str(v) for k, v in m.items()}).upper()
        assert G1 not in blob and G2 not in blob, "no row holds a tax id"
        out[(m["source_id"], m["target_id"], "removed" if m["removed_at"] else "")] = (
            m["provenance"], round(float(m["confidence"]), 4))
    return out


def _live(src: str, target: str) -> tuple[str, str, str]:
    return (src, target, "")


@_DB_GATE
async def test_kg21_a_gstin_links_a_books_customer_to_its_crm_company(
        taxed, app_engine, monkeypatch) -> None:  # noqa: F811
    from gateway.kb_entities import graph

    _assert_non_priv(app_engine)
    kg = taxed
    a_co, b_co = kg.tax["a"], kg.tax["b"]
    # Non-vacuity: the real SEM-22 read gives the certified field, and the
    # company read gives the GSTIN that the member typed, normalised.
    assert await _in_org(kg, kg.org_a, lambda db: graph.company_tax_keys(db, kg.org_a)) == [
        (a_co, G1)]
    books = [(_src("9100001"), "tax_id", G1)]

    # The keys switch off: the tax id meets nothing.
    _keys(monkeypatch, "")
    assert await _in_org(kg, kg.org_a, lambda db: graph.company_tax_keys(db, kg.org_a)) == []
    await _books(kg, kg.org_a, books)
    assert _book_rows(kg, kg.org_a) == {}

    # On: one EXTRACTED row at 1.0, with ids only. The company of org B that
    # holds the same GSTIN is no second candidate.
    _keys(monkeypatch, "*")
    r = await _books(kg, kg.org_a, books)
    assert _book_rows(kg, kg.org_a) == {_live(_src("9100001"), a_co): ONE}
    assert r.written["books_customer:company"] == 1
    again = await _books(kg, kg.org_a, books)
    assert again.changes == 0, again

    # Org B links its own company only. A write in the session of B that
    # names org A changes nothing of org A.
    await _books(kg, kg.org_b, books)
    assert _book_rows(kg, kg.org_b) == {_live(_src("9100001"), b_co): ONE}
    before = _book_rows(kg, kg.org_a)
    wrote = await _in_org(kg, kg.org_b, lambda db: graph.write_connection_edges(
        db, kg.org_a, [(_src("9100002"), "tax_id", G1)]))
    assert wrote.changes == 0
    assert _book_rows(kg, kg.org_a) == before


@_DB_GATE
async def test_kg21_two_companies_are_ambiguous_and_a_shared_gstin_links_nothing(
        taxed) -> None:
    from gateway.kb_entities import graph

    kg = taxed
    o, a_co = kg.org_a, kg.tax["a"]
    books = [(_src("9200001"), "tax_id", G1)]
    twin = _id()
    kg.made.append(twin)
    with kg.admin_engine.begin() as c:
        # The same GSTIN in a list with a second id of the same PAN.
        _tax_company(c, o, twin, f"{G1}, {_restate(G1, '29')}")
    await _books(kg, o, books)
    assert _book_rows(kg, o) == {_live(_src("9200001"), a_co): HALF,
                                 _live(_src("9200001"), twin): HALF}

    # SHARED_KEY_MIN companies hold the GSTIN: it links nothing, and the
    # rows of before go.
    more = [_id() for _ in range(graph.SHARED_KEY_MIN - 2)]
    kg.made.extend(more)
    with kg.admin_engine.begin() as c:
        for cid in more:
            _tax_company(c, o, cid, G1.lower())
    r = await _books(kg, o, books)
    assert _book_rows(kg, o) == {}
    assert r.deleted["books_customer:company"] == 2


@_DB_GATE
async def test_kg21_a_junk_value_is_no_candidate(taxed) -> None:
    """A placeholder or a malformed id in the CRM field is no candidate, so
    it never makes a true match AMBIGUOUS, and a Books id never meets it."""
    kg = taxed
    o, a_co = kg.org_a, kg.tax["a"]
    junk = {_id(): v for v in ("NA", "URD", "Unregistered", "0" * 15, G1[:14] + "?",
                               G1 + "1", f"{G1}, {G2}")}
    junk[_id()] = 27  # a number, not a string
    kg.made.extend(junk)
    with kg.admin_engine.begin() as c:
        for cid, value in junk.items():
            _tax_company(c, o, cid, value)
    await _books(kg, o, [(_src("9300001"), "tax_id", G1), (_src("9300002"), "tax_id", G2)])
    assert _book_rows(kg, o) == {_live(_src("9300001"), a_co): ONE}


@_DB_GATE
async def test_kg21_a_domain_and_a_gstin_that_name_two_companies_are_ambiguous(
        taxed) -> None:
    """One count for each customer over both kinds of key: never two rows
    at 1.0 from one customer."""
    kg = taxed
    o, a = kg.org_a, kg.seeded["a"]
    src = _src("9400001")
    await _books(kg, o, [(src, "domain", CLIENT), (src, "tax_id", G1)])
    assert _book_rows(kg, o) == {_live(src, a["client"]): HALF,
                                 _live(src, kg.tax["a"]): HALF}
    # The client holds the GSTIN too: one company, by both keys, at 1.0.
    with kg.admin_engine.begin() as c:
        c.execute(text("UPDATE crm_companies SET custom = CAST(:c AS jsonb) "
                       "WHERE id = CAST(:i AS uuid)"),
                  {"c": json.dumps({TAX_FIELD: G1}), "i": a["client"]})
        c.execute(text("UPDATE crm_companies SET custom = '{}'::jsonb "
                       "WHERE id = CAST(:i AS uuid)"), {"i": kg.tax["a"]})
    try:
        await _books(kg, o, [(src, "domain", CLIENT), (src, "tax_id", G1)])
        assert _book_rows(kg, o) == {_live(src, a["client"]): ONE}
    finally:
        with kg.admin_engine.begin() as c:
            c.execute(text("UPDATE crm_companies SET custom = '{}'::jsonb "
                           "WHERE id = CAST(:i AS uuid)"), {"i": a["client"]})


@_DB_GATE
async def test_kg21_a_removed_edge_stays_and_a_changed_field_moves_the_links(
        taxed, monkeypatch) -> None:
    kg = taxed
    o, a_co = kg.org_a, kg.tax["a"]
    s1, s2 = _src("9500001"), _src("9500002")
    books = [(s1, "tax_id", G1), (s2, "tax_id", G1)]
    await _books(kg, o, books)
    assert _book_rows(kg, o) == {_live(s1, a_co): ONE, _live(s2, a_co): ONE}

    # A member removes the edge of s1 (§4.4). The next pass never writes it
    # again, and never changes it.
    with kg.admin_engine.begin() as c:
        c.execute(text(
            "UPDATE kb_links SET removed_at = now(), removed_by = 'admin@x.test' "
            "WHERE organization_id = CAST(:o AS uuid) AND relation = 'books_customer' "
            "AND source_id = :s"), {"o": o, "s": s1})
    await _books(kg, o, books)
    assert _book_rows(kg, o, with_removed=True) == {
        (s1, a_co, "removed"): ONE, _live(s2, a_co): ONE}

    # The admin certifies another field, which holds G2. The G1 link of s2
    # goes. G2 links where a Books customer holds it. The removed row stays.
    with kg.admin_engine.begin() as c:
        _certify(c, o, TAX_FIELD + "_new")
        c.execute(text("UPDATE crm_companies SET custom = custom || CAST(:c AS jsonb) "
                       "WHERE id = CAST(:i AS uuid)"),
                  {"c": json.dumps({TAX_FIELD + "_new": G2}), "i": a_co})
    r = await _books(kg, o, [*books, (_src("9500003"), "tax_id", G2)])
    assert _book_rows(kg, o, with_removed=True) == {
        (s1, a_co, "removed"): ONE, _live(_src("9500003"), a_co): ONE}
    assert r.deleted["books_customer:company"] == 1

    # "None of these": no certified field. Every tax id row goes, except the
    # removed one.
    with kg.admin_engine.begin() as c:
        _certify(c, o, None)
    await _books(kg, o, [*books, (_src("9500003"), "tax_id", G2)])
    assert _book_rows(kg, o, with_removed=True) == {(s1, a_co, "removed"): ONE}

    # The SEM-22 switch off gives the same: no certified field.
    with kg.admin_engine.begin() as c:
        _certify(c, o, TAX_FIELD)
    await _books(kg, o, books)
    assert _live(s2, a_co) in _book_rows(kg, o)
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "crm_tax_id_term_orgs", "", raising=False)
    await _books(kg, o, books)
    assert _book_rows(kg, o, with_removed=True) == {(s1, a_co, "removed"): ONE}
