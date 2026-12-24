"""KG-31b (task 4273), R8: a member without mail access cannot tell a matched
company from an unmatched one.

Spec: ``project-docs/specs/knowledge_graph.md``, the KG-31b row of §9, and
owner decision D236.2 (existence is data). Until KG-31b the KG-5 sweep
(``graph._sync_domain_aliases``) called ``ensure_entity`` for a CRM company
only when org mail came from the host of its website, and it wrote the host
as an alias. The directory answers ``e.id``, so a member who cannot read
that mail saw a non-null id only on the companies that mail matched.

Against a REAL Postgres with the whole ladder, as the NON-privileged role,
through the real ``/knowledge`` router and the REAL sweep:

1. company M has the website host H, and mail from H is in a mailbox that
   the member cannot read. Company U has no mail. H is ASCII in one case and
   not ASCII in the other. The sweep writes the ``domain_company`` edge of M
   and no ``kb_entities`` row for M or U;
2. ``GET /knowledge/entities?type=customer`` gives the member the same shape
   for M and U: ``id`` None, ``aliases`` [] and ``page_id`` None. ``q`` with
   H matches neither, and ``resolve_alias`` of H gives nothing;
3. after a by-ref on M, a second sweep leaves the aliases of that row at [];
4. the migration ``kb_entities_company_alias_purge`` (found by content, R1)
   deletes a ``crm_companies`` entity with no page and clears the aliases of
   one with a page, in each org. It does not change a Knowledge product with
   a typed alias, and a second run changes 0 rows. It does the same as a role
   that row level security binds.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from sqlalchemy import create_engine, text

from tests.unit.test_h3_rls_promotion_rehearsal import _DB_GATE, app_engine, promoted  # noqa: F401
from tests.unit.test_kc_entities_r8 import (  # noqa: F401
    CRM,
    _add_member,
    _address,
    _assert_non_priv,
    _in_tenant,
    _listed,
    _ok,
    _principal,
    _set_crm_access,
    ns,
)
from tests.unit.test_kg_resolve_r8 import _mail, _sweep

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]

#: The website host of the matched company: ASCII, and not ASCII.
HOSTS = {
    "ascii": f"matched-{TAG}.test",
    "not_ascii": "пример-" + TAG + ".рф",
}

_ROOT = Path(__file__).resolve().parents[2]
#: The content that names the migration of KG-31b. Never its number (R1).
_MARK = "kb_entities_company_alias_purge"


def _migration() -> Path:
    found = [p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
             if f"DO ${_MARK}$" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _entities(p: Any, ref_ids: list[str]) -> dict[str, list[str]]:
    """``ref_id -> aliases`` of each ``crm_companies`` entity of *ref_ids*."""
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT ref_id::text AS ref, aliases FROM kb_entities "
            "WHERE ref_table = 'crm_companies' AND ref_id = ANY(CAST(:r AS uuid[]))"),
            {"r": ref_ids}).fetchall()
    return {r.ref: list(r.aliases) for r in rows}


def _domain_edges(p: Any, org: str, mail: str) -> list[str]:
    with p.admin_engine.connect() as c:
        return [r.target_id for r in c.execute(text(
            "SELECT target_id FROM kb_links WHERE organization_id = CAST(:o AS uuid) "
            "AND page_id IS NULL AND source_kind = 'email' AND source_id = :m "
            "AND relation = 'domain_company' AND target_kind = 'company' "
            "AND removed_at IS NULL"), {"o": org, "m": mail}).fetchall()]


@pytest.fixture(params=sorted(HOSTS))
def world(request, ns):  # noqa: F811 — a fixture
    """Org A: the matched company M with mail from its host in the mailbox of
    another member, the unmatched company U with no mail, and a member with
    CRM access who cannot read that mailbox."""
    host = HOSTS[request.param]
    o = ns.org_a
    owner, member = _address("owner"), _address("member")
    _add_member(ns, o, member)
    _set_crm_access(ns, o, "everyone", [])
    ids = {k: str(uuid.uuid4()) for k in ("m", "u", "account", "mail")}
    with ns.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_companies (id, name, website, organization_id) VALUES "
            "(CAST(:m AS uuid), :mn, :mw, CAST(:o AS uuid)), "
            "(CAST(:u AS uuid), :un, :uw, CAST(:o AS uuid))"),
            {"m": ids["m"], "mn": f"Mercury {TAG}", "mw": f"https://{host}/",
             "u": ids["u"], "un": f"Umbra {TAG}", "uw": f"https://unmatched-{TAG}.test/",
             "o": o})
        c.execute(text(
            "INSERT INTO email_accounts (id, user_id, provider, email_address, "
            "credentials_encrypted, organization_id) VALUES (CAST(:a AS uuid), :me, "
            "'imap', :me, 'x', CAST(:o AS uuid))"),
            {"a": ids["account"], "me": owner, "o": o})
        _mail(c, o, ids["account"], ids["mail"], f"x@{host}", [owner])
    yield {"host": host, "org": o, **ids,
           "member": _principal(member, o, CRM)}
    with ns.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_messages WHERE id = CAST(:i AS uuid)"),
                  {"i": ids["mail"]})
        c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:i AS uuid)"),
                  {"i": ids["account"]})


# ── 1 to 3. The sweep leaves no trace of the mail on a company ──────────────

async def test_a_member_cannot_tell_a_matched_company_from_an_unmatched_one(
        ns, world, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    from gateway.kb_entities import resolver

    w, o = world, world["org"]
    m, u, host, member = w["m"], w["u"], w["host"], w["member"]

    result = await _sweep(ns, o)
    assert result.written.get("domain_company") == 1, result
    # The edge of M holds the match, and the sweep made no entity at all.
    assert _domain_edges(ns, o, w["mail"]) == [m]
    assert _entities(ns, [m, u]) == {}

    rows = {r["ref_id"]: r for r in await _listed(ns, member, "customer")}
    assert {m, u} <= set(rows), "both customer rows must list"
    for ref in (m, u):
        assert (rows[ref]["id"], rows[ref]["aliases"], rows[ref]["page_id"]) == (None, [], None)
    assert set(rows[m]) == set(rows[u])
    assert {k: v for k, v in rows[m].items() if k not in ("ref_id", "name")} \
        == {k: v for k, v in rows[u].items() if k not in ("ref_id", "name")}

    # q with the host matches neither company, and the resolver finds nothing.
    found = [r["ref_id"] for r in await _listed(ns, member, "customer", host)]
    assert m not in found and u not in found
    assert await _in_tenant(ns, o, lambda db: resolver.resolve_alias(db, member, host)) == []
    assert await _in_tenant(ns, o, lambda db: resolver.resolve_alias(
        db, member, host, "customer")) == []

    # A by-ref makes the row of M on demand, with no alias. A second sweep
    # leaves its aliases empty and makes no row for U.
    made = await _ok(ns, member, "POST", "/knowledge/entities/by-ref",
                     {"type": "customer", "ref_id": m})
    assert made["id"] is not None and made["aliases"] == []
    again = await _sweep(ns, o)
    assert again.changes == 0, again
    assert _entities(ns, [m, u]) == {m: []}


# ── 4. The migration removes what the old sweep wrote ───────────────────────

def _space_and_page(c: Any, org: str) -> tuple[str, str]:
    space = c.execute(text(
        "INSERT INTO kb_spaces (organization_id, slug, name, kind) "
        "VALUES (CAST(:o AS uuid), :s, 'KG-31b', 'team') RETURNING id::text"),
        {"o": org, "s": f"kg31b-{uuid.uuid4().hex[:8]}"}).scalar()
    page = c.execute(text(
        "INSERT INTO kb_pages (organization_id, space_id, title, author_email) "
        "VALUES (CAST(:o AS uuid), CAST(:s AS uuid), 'Mercury', 'a@kg31b.test') "
        "RETURNING id::text"), {"o": org, "s": space}).scalar()
    return space, page


def _company_entity(c: Any, org: str, aliases: list[str], page: str | None) -> str:
    """An old sweep row: a CRM company and its entity, written as the owner."""
    company = str(uuid.uuid4())
    c.execute(text(
        "INSERT INTO crm_companies (id, name, organization_id) "
        "VALUES (CAST(:i AS uuid), :n, CAST(:o AS uuid))"),
        {"i": company, "n": f"Old {TAG}", "o": org})
    return c.execute(text(
        "INSERT INTO kb_entities (organization_id, type, ref_table, ref_id, aliases, "
        "page_id, updated_at) VALUES (CAST(:o AS uuid), 'customer', 'crm_companies', "
        "CAST(:r AS uuid), CAST(:a AS text[]), CAST(:p AS uuid), now() - interval '1 day') "
        "RETURNING id::text"),
        {"o": org, "r": company, "a": aliases, "p": page}).scalar()


def _snapshot(p: Any) -> dict[str, tuple[Any, ...]]:
    """Every entity row, with ``xmin``: an UPDATE of a row changes it."""
    with p.admin_engine.connect() as c:
        rows = c.execute(text(
            "SELECT id::text AS id, xmin::text AS x, aliases, page_id::text AS page, "
            "updated_at FROM kb_entities")).fetchall()
    return {r.id: (r.x, list(r.aliases), r.page, r.updated_at) for r in rows}


def _run(url: Any) -> list[str]:
    """Run the migration file verbatim on *url*, as psql does. Answers the
    NOTICE lines of the file."""
    notices: list[str] = []
    eng = create_engine(url, isolation_level="AUTOCOMMIT", future=True)
    try:
        with eng.connect() as conn:
            raw = conn.connection.dbapi_connection
            raw.add_notice_handler(lambda d: notices.append(str(d.message_primary)))
            with raw.cursor() as cur:
                cur.execute(_migration().read_text(encoding="utf-8"))
    finally:
        eng.dispose()
    return [n for n in notices if _MARK in n]


def test_the_migration_is_found_by_content_and_changes_data_only() -> None:
    body = _migration().read_text(encoding="utf-8")
    assert "SET LOCAL lock_timeout" in body
    assert body.count("BEGIN;") == 1 and body.count("COMMIT;") == 1
    sql = "\n".join(line for line in body.splitlines() if not line.lstrip().startswith("--"))
    for ddl in ("ALTER TABLE", "CREATE ", "DROP ", "INSERT INTO"):
        assert ddl not in sql, ddl


async def test_the_migration_clears_the_old_sweep_rows_and_runs_twice(
        ns, app_engine) -> None:  # noqa: F811
    _assert_non_priv(app_engine)
    a, b = ns.org_a, ns.org_b
    with ns.admin_engine.begin() as c:
        space, page = _space_and_page(c, a)
        bare_a = _company_entity(c, a, [f"old-{TAG}.test"], None)
        empty_b = _company_entity(c, b, [], None)
        paged = _company_entity(c, a, [f"paged-{TAG}.test", "Mercury Co"], page)
        product = c.execute(text(
            "INSERT INTO kb_entities (id, organization_id, type, ref_table, ref_id, name, "
            "aliases, space_id) SELECT g, CAST(:o AS uuid), 'product', 'kb_entities', g, "
            ":n, CAST(:al AS text[]), CAST(:s AS uuid) FROM gen_random_uuid() AS g "
            "RETURNING id::text"),
            {"o": a, "n": f"Penrose {TAG}", "al": ["PX-9", "px9.example"], "s": space}).scalar()
    before = _snapshot(ns)

    first = _run(ns.admin_engine.url)
    assert first == ["kb_entities_company_alias_purge: cleared 2 alias lists, "
                     "deleted 2 entities"], first
    after = _snapshot(ns)
    assert bare_a not in after and empty_b not in after, "a page-less company row stays"
    assert after[paged][1] == [] and after[paged][2] == page
    assert after[paged][3] > before[paged][3], "updated_at must move"
    assert after[product] == before[product], "a typed product alias changed"

    second = _run(ns.admin_engine.url)
    assert second == ["kb_entities_company_alias_purge: cleared 0 alias lists, "
                      "deleted 0 entities"], second
    assert _snapshot(ns) == after, "a second run changed a row"


async def test_the_migration_reaches_each_org_under_row_level_security(
        ns, app_engine) -> None:  # noqa: F811
    """The arm for a runner that row level security binds: the file binds
    each org in turn. The app role of this suite stands in for that runner."""
    _assert_non_priv(app_engine)
    a, b = ns.org_a, ns.org_b
    with ns.admin_engine.begin() as c:
        _space, page = _space_and_page(c, a)
        bare_b = _company_entity(c, b, [f"b-{TAG}.test"], None)
        paged_a = _company_entity(c, a, [f"a-{TAG}.test"], page)
    first = _run(ns.app_url)
    assert first == ["kb_entities_company_alias_purge: cleared 2 alias lists, "
                     "deleted 1 entities"], first
    after = _snapshot(ns)
    assert bare_b not in after
    assert after[paged_a][1] == [] and after[paged_a][2] == page
    assert _run(ns.app_url) == ["kb_entities_company_alias_purge: cleared 0 alias "
                                "lists, deleted 0 entities"]
    assert _snapshot(ns) == after
