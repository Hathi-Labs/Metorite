"""R8 — task 6027, the two paths of the vector read on a REAL Postgres.

``semantic_messages`` reads ``email_embeddings`` under FORCE RLS, as the
non-privileged app role. A scope of at most ``VECTOR_EXACT_MAX`` vectors takes
the EXACT path. A larger one takes the INDEX path, over the binary-quantized
HNSW index of migration 731. Each test sets the limit, so a few rows take
either path. The embedder is a FAKE: no test here calls a model.

* (a) Each path finds the nearest mail, and drops the mail below the floor.
* (b) Each path never gives the mail of another org, though its vector is
  identical to the query.
* (c) Each path gives nothing to a member who does not own the mailbox.
* (d) The INDEX path keeps the mailbox scope inside its candidates. Member B
  of the same org holds more mail nearer to the query than the candidates,
  and member A still finds his own mail.
* (e) The path follows the count of vectors in the member's mailboxes.
* (f) The plan as the app role: the INDEX path reads the quantized index,
  and the EXACT path reads no vector index. The fence names the index only,
  because CI runs Postgres 16 and production runs 17.
* (g) The settings of the read are LOCAL: they end with its transaction.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from gateway.routes.email.transport import search as email_search
from gateway.routes.email.transport.search import semantic_messages
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_company_search_fusion_r8 import DIM, _Embedder, _purge, _seed, _user, _vec
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:6]
OWNER_A = f"owner-a-{TAG}@vr6027.test"
OWNER_B = f"owner-b-{TAG}@vr6027.test"
NEIGHBOUR = f"neighbour-{TAG}@vr6027.test"
STRANGER = f"stranger-{TAG}@vr6027.test"
INDEX = "idx_email_embeddings_quantized_hnsw"
IVFFLAT = "idx_email_embeddings_vec"
QUERY = [1.0] + [0.0] * (DIM - 1)


async def _ask(user: Any, embed: _Embedder, k: int = 5) -> list[dict]:
    bind_tenant(user.organization_id)
    return await semantic_messages(user=user, words="the bill", k=k, received_after=None,
                                   embed=embed)


def _seed_many(admin: Any, org: str, owner: str, vector: str, n: int) -> str:
    """One mailbox of *owner* with *n* mails, each with *vector*."""
    acct, _msg = _seed(admin, org, owner, "Near 0", vector)
    with admin.begin() as c:
        for i in range(1, n):
            msg = str(c.execute(text(
                "INSERT INTO email_messages (account_id, provider_message_id, folder, "
                "from_address, to_addresses, subject, body_text, received_at, "
                "organization_id) VALUES (CAST(:a AS uuid), :p, 'inbox', "
                "'{\"name\": \"S\", \"email\": \"s@x.test\"}'::jsonb, '[]'::jsonb, :s, "
                "'body', now(), CAST(:o AS uuid)) RETURNING id"),
                {"a": acct, "p": f"{TAG}-{uuid.uuid4().hex[:8]}", "s": f"Near {i}",
                 "o": org}).scalar_one())
            c.execute(text(
                "INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
                "content_hash, organization_id) VALUES (CAST(:m AS uuid), "
                "CAST(:a AS uuid), CAST(:v AS vector), 'm', 'h', CAST(:o AS uuid))"),
                {"m": msg, "a": acct, "v": vector, "o": org})
    return acct


@pytest.fixture(params=["exact", "index"])
def path(request, monkeypatch) -> str:
    """Each test runs on both paths. The INDEX path takes any scope."""
    if request.param == "index":
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    return request.param


@pytest.fixture
async def world(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    p = promoted
    near = _seed(p.admin_engine, p.org_a, OWNER_A, "Invoice March", _vec(1.0))
    far = _seed(p.admin_engine, p.org_a, OWNER_A, "Lunch menu", _vec(0.0, 1.0))
    theirs = _seed(p.admin_engine, p.org_b, OWNER_B, "Invoice March B", _vec(1.0))
    token = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield {"p": p, "near": near, "far": far, "theirs": theirs}
    finally:
        release_tenant(token)
        _purge(p.admin_engine, [near[0], far[0], theirs[0]])


async def test_each_path_finds_the_nearest_mail_and_drops_the_far_one(world, path) -> None:
    p = world["p"]
    rows = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
    assert [r["id"] for r in rows] == [world["near"][1]], path
    assert rows[0]["sim"] == pytest.approx(1.0)


async def test_each_path_never_gives_the_mail_of_another_org(world, path) -> None:
    p = world["p"]
    rows = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
    assert world["theirs"][1] not in {r["id"] for r in rows}, path
    rows_b = await _ask(_user(OWNER_B, p.org_b), _Embedder(QUERY))
    assert [r["id"] for r in rows_b] == [world["theirs"][1]], path


async def test_each_path_gives_nothing_to_a_member_who_does_not_own_the_mailbox(
        world, path) -> None:
    p = world["p"]
    assert await _ask(_user(STRANGER, p.org_a), _Embedder(QUERY)) == [], path


async def test_the_index_path_keeps_the_mailbox_scope_inside_its_candidates(
        world, monkeypatch) -> None:
    """Member B of the same org holds 12 mails equal to the query, so each is
    nearer in Hamming distance than A's mail, and they are more than the 5
    candidates. A still finds his own mail, and never B's."""
    p = world["p"]
    query = [1.0, 1.0] + [0.0] * (DIM - 2)
    theirs = _seed_many(p.admin_engine, p.org_a, NEIGHBOUR, _vec(1.0, 1.0), 12)
    try:
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
        monkeypatch.setattr(email_search, "VECTOR_CANDIDATES", 5)
        rows = await _ask(_user(OWNER_A, p.org_a), _Embedder(query))
        assert world["near"][1] in {r["id"] for r in rows}
        assert {r["id"] for r in rows} <= {world["near"][1], world["far"][1]}
        rows_b = await _ask(_user(NEIGHBOUR, p.org_a), _Embedder(query))
        assert len(rows_b) == 5
        assert not {world["near"][1], world["far"][1]} & {r["id"] for r in rows_b}
    finally:
        _purge(p.admin_engine, [theirs])


async def test_the_path_follows_the_count_of_vectors_in_the_mailboxes(
        world, monkeypatch) -> None:
    """OWNER_A holds 2 vectors. A limit of 2 reads exactly, a limit of 1
    reads the index."""
    p = world["p"]
    seen: list[bool] = []
    real = email_search.vector_read_sql

    def spy(where_sql: str, owned_sql: str, *, indexed: bool) -> str:
        seen.append(indexed)
        return real(where_sql, owned_sql, indexed=indexed)

    monkeypatch.setattr(email_search, "vector_read_sql", spy)
    for limit, indexed in ((2, False), (1, True)):
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", limit)
        rows = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
        assert [r["id"] for r in rows] == [world["near"][1]]
        assert seen[-1] is indexed, (limit, seen)


def _nodes(plan: dict) -> list[dict]:
    """Each node of an ``EXPLAIN (FORMAT JSON)`` plan, depth first."""
    out = [plan]
    for child in plan.get("Plans", []):
        out += _nodes(child)
    return out


async def _plan(org: str, owner: str, *, indexed: bool) -> list[dict]:
    """The plan of the read of *owner* as the app role, with the settings of
    the read, and the tenant bound as the gateway binds it."""
    bind_tenant(org)
    async with tenant_session() as db:
        where_sql, owned, params = await email_search.vector_scope(db, owner, None)
        await email_search.vector_settings(db, indexed=indexed)
        params.update(qvec=_vec(1.0), limit=5, pool=email_search.VECTOR_CANDIDATES)
        sql = email_search.vector_read_sql(where_sql, owned, indexed=indexed)
        raw = (await db.execute(text("EXPLAIN (FORMAT JSON) " + sql), params)).scalar()
    data = json.loads(raw) if isinstance(raw, str) else raw
    return _nodes(data[0]["Plan"])


async def test_the_index_path_reads_the_quantized_index_as_the_app_role(world) -> None:
    nodes = await _plan(world["p"].org_a, OWNER_A, indexed=True)
    names = [(n["Node Type"], n.get("Index Name")) for n in nodes]
    assert any(n.get("Index Name") == INDEX for n in nodes), names
    assert not any(n.get("Index Name") == IVFFLAT for n in nodes), names


async def test_the_exact_path_reads_no_vector_index(world) -> None:
    nodes = await _plan(world["p"].org_a, OWNER_A, indexed=False)
    names = [(n["Node Type"], n.get("Index Name")) for n in nodes]
    assert not any(n.get("Index Name") in (INDEX, IVFFLAT) for n in nodes), names


async def test_the_settings_of_the_read_end_with_its_transaction(world) -> None:
    bind_tenant(world["p"].org_a)
    async with tenant_session() as db:
        await email_search.vector_settings(db, indexed=True)
        inside = (await db.execute(text(
            "SELECT (SELECT setting FROM pg_settings WHERE name = 'statement_timeout'),"
            " current_setting('enable_sort'), current_setting('jit'),"
            " current_setting('hnsw.ef_search'), current_setting('hnsw.iterative_scan')"
        ))).one()
    assert tuple(inside) == (str(email_search.VECTOR_STATEMENT_MS), "off", "off",
                             str(email_search.VECTOR_EF_SEARCH), "relaxed_order")
    async with tenant_session() as db:
        after = (await db.execute(text("SELECT current_setting('enable_sort')"))).scalar()
    assert after == "on"
