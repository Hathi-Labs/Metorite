"""R8 — task 6027, the two paths of the vector read on a REAL Postgres.

``semantic_messages`` reads ``email_embeddings`` under FORCE RLS, as the
non-privileged app role, with ``MAIL_SEARCH_VECTOR_ORGS`` on (autouse
fixture). A scope of at most ``VECTOR_EXACT_MAX`` vectors takes the EXACT
path. A larger one takes the INDEX path, over the binary-quantized HNSW index
of migration 733. Each test sets the limit, so a few rows take either path.
The embedder is a FAKE: no test here calls a model.

* (a) Each path finds the nearest mail, and drops the mail below the floor.
* (b) Each path never gives the mail of another org, though its vector is
  identical to the query.
* (c) Each path gives nothing to a member who does not own the mailbox.
* (d) The INDEX path keeps the mailbox scope inside its candidates. Member B
  of the same org holds more mail nearer to the query than the candidates,
  and member A still finds his own mail.
* (e) The path follows the count of vectors in the member's mailboxes.
* (f) A search with ``after`` on a large mailbox: many old mails are nearer
  than the one recent mail, and each path still returns the recent mail.
  The date filter runs inside the read, never after a cut.
* (g) The plan as the app role: the INDEX path reads the quantized index,
  and the EXACT path reads no vector index. The fence names the index only,
  because CI runs Postgres 16 and production runs 17.
* (h) The settings of the read are LOCAL: they end with its transaction.
* (i) With the flag off, the read of before runs.
* (j) Failure modes: with no index, the INDEX path still answers. A count or
  a read past its LOCAL statement limit ends at that limit as a
  ``TimeoutError``, and company search reads it as ``meaning: timed_out``
  (``test_company_search_meaning.py``).

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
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
DATED = f"dated-{TAG}@vr6027.test"
STRANGER = f"stranger-{TAG}@vr6027.test"
INDEX = "idx_email_embeddings_quantized_hnsw"
IVFFLAT = "idx_email_embeddings_vec"
QUERY = [1.0] + [0.0] * (DIM - 1)


async def _ask(user: Any, embed: _Embedder, k: int = 5,
               after: str | None = None) -> list[dict]:
    bind_tenant(user.organization_id)
    return await semantic_messages(user=user, words="the bill", k=k, received_after=after,
                                   embed=embed)


def _add_mail(admin: Any, org: str, acct: str, vector: str, days_ago: int) -> str:
    """One mail of the mailbox *acct*, received *days_ago* days ago, with *vector*."""
    with admin.begin() as c:
        msg = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, folder, "
            "from_address, to_addresses, subject, body_text, received_at, "
            "organization_id) VALUES (CAST(:a AS uuid), :p, 'inbox', "
            "'{\"name\": \"S\", \"email\": \"s@x.test\"}'::jsonb, '[]'::jsonb, 'Near', "
            "'body', now() - make_interval(days => :d), CAST(:o AS uuid)) RETURNING id"),
            {"a": acct, "p": f"{TAG}-{uuid.uuid4().hex[:8]}", "d": days_ago,
             "o": org}).scalar_one())
        c.execute(text(
            "INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
            "content_hash, organization_id) VALUES (CAST(:m AS uuid), "
            "CAST(:a AS uuid), CAST(:v AS vector), 'm', 'h', CAST(:o AS uuid))"),
            {"m": msg, "a": acct, "v": vector, "o": org})
    return msg


def _seed_many(admin: Any, org: str, owner: str, vector: str, n: int,
               days_ago: int = 0) -> str:
    """One mailbox of *owner* with *n* mails, each with *vector*, received
    *days_ago* days ago. The mailbox also holds one mail of now with no
    vector, which no vector read can give."""
    acct, _msg = _seed(admin, org, owner, "No vector", None)
    for _ in range(n):
        _add_mail(admin, org, acct, vector, days_ago)
    return acct


@pytest.fixture(autouse=True)
def vector_on(monkeypatch) -> None:
    """``MAIL_SEARCH_VECTOR_ORGS`` on for every org. A test turns it off."""
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*", raising=False)


@pytest.fixture(params=["exact", "index", "bits"])
def path(request, monkeypatch) -> str:
    """Each test runs on each path. The INDEX path takes any scope, and the
    BITS path (task 6214) takes its place with ``MAIL_SEARCH_BITS_ORGS`` on."""
    from acb_common import get_settings

    if request.param != "exact":
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    if request.param == "bits":
        monkeypatch.setattr(get_settings(), "mail_search_bits_orgs", "*", raising=False)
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


@pytest.mark.parametrize("limit", [5, 0], ids=["exact", "index"])
async def test_a_dated_search_on_a_large_mailbox_returns_the_recent_match(
        world, monkeypatch, limit) -> None:
    """30 old mails equal the query, so each is nearer than the one recent
    mail, and they are more than the 5 candidates. With ``after`` the read
    returns the recent mail. The mailbox holds 31 vectors, more than the
    limit, so the path follows the count of the dated scope: 1 is at most
    the EXACT limit of 5, and more than the limit of 0."""
    p = world["p"]
    query = [1.0, 1.0] + [0.0] * (DIM - 2)
    acct = _seed_many(p.admin_engine, p.org_a, DATED, _vec(1.0, 1.0), 30, days_ago=400)
    recent = _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0), days_ago=1)
    try:
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", limit)
        monkeypatch.setattr(email_search, "VECTOR_CANDIDATES", 5)
        after = (datetime.now(UTC) - timedelta(days=7)).isoformat()
        rows = await _ask(_user(DATED, p.org_a), _Embedder(query), after=after)
        assert [r["id"] for r in rows] == [recent]
        assert rows[0]["sim"] == pytest.approx(2 ** -0.5, abs=1e-4)
        # With no date the old mail is nearer and fills the answer.
        rows = await _ask(_user(DATED, p.org_a), _Embedder(query))
        assert len(rows) == 5 and recent not in {r["id"] for r in rows}
    finally:
        _purge(p.admin_engine, [acct])


async def test_with_the_flag_off_the_read_of_before_runs(world, monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "", raising=False)
    called: list[bool] = []
    real = email_search.vector_read_sql

    def spy(where_sql: str, owned_sql: str, *, indexed: bool) -> str:
        called.append(indexed)
        return real(where_sql, owned_sql, indexed=indexed)

    monkeypatch.setattr(email_search, "vector_read_sql", spy)
    rows = await _ask(_user(OWNER_A, world["p"].org_a), _Embedder(QUERY))
    assert [r["id"] for r in rows] == [world["near"][1]]
    assert called == []


async def test_with_no_index_the_index_path_still_answers(world, monkeypatch) -> None:
    """Migration 733 not applied, or its build failed: the INDEX path sorts
    the scope, which is slow on a large mailbox and fine on this one. It is
    no 500, and the answer is right."""
    p = world["p"]
    monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    with p.admin_engine.begin() as c:
        c.execute(text(f"DROP INDEX IF EXISTS {INDEX}"))
    try:
        rows = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
        assert [r["id"] for r in rows] == [world["near"][1]]
        nodes = await _plan(p.org_a, OWNER_A, indexed=True)
        assert not any(n.get("Index Name") == INDEX for n in nodes)
    finally:
        with p.admin_engine.begin() as c:
            c.execute(text(
                f"CREATE INDEX IF NOT EXISTS {INDEX} ON email_embeddings USING hnsw "
                "((binary_quantize(embedding)::bit(1536)) bit_hamming_ops)"))


async def test_a_read_past_its_limit_ends_at_the_limit(world, monkeypatch) -> None:
    """A read that would take 5 s ends at the LOCAL statement limit, as a
    ``TimeoutError`` over the database error, so company search reads it as
    ``timed_out``. It never holds past the limit."""
    from sqlalchemy.exc import DBAPIError

    monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    monkeypatch.setattr(email_search, "VECTOR_STATEMENT_MS", 300)
    real = email_search.vector_read_sql

    def slow(where_sql: str, owned_sql: str, *, indexed: bool) -> str:
        return (f"SELECT * FROM ({real(where_sql, owned_sql, indexed=indexed)}) AS slow"
                " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

    monkeypatch.setattr(email_search, "vector_read_sql", slow)
    began = time.monotonic()
    with pytest.raises(TimeoutError) as caught:
        await _ask(_user(OWNER_A, world["p"].org_a), _Embedder(QUERY))
    assert time.monotonic() - began < 3.0
    cause = caught.value.__cause__
    assert isinstance(cause, DBAPIError)
    assert "statement timeout" in str(cause.orig).lower() or "cancel" in str(cause.orig).lower()


async def test_a_count_past_its_limit_ends_at_the_limit(world, monkeypatch) -> None:
    """The counts run in their own session, with their own LOCAL limit
    (review of 2026-12-12). A count that would take 5 s ends at it, as a
    ``TimeoutError``, and calls no embed."""
    from sqlalchemy.exc import DBAPIError

    monkeypatch.setattr(email_search, "VECTOR_COUNT_MS", 300)
    real = email_search.vector_count_sql

    def slow(owned_sql: str, where_sql: str | None = None) -> str:
        return (f"SELECT * FROM ({real(owned_sql, where_sql)}) AS slow"
                " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

    monkeypatch.setattr(email_search, "vector_count_sql", slow)
    embed = _Embedder(QUERY)
    began = time.monotonic()
    with pytest.raises(TimeoutError) as caught:
        await _ask(_user(OWNER_A, world["p"].org_a), embed)
    assert time.monotonic() - began < 3.0
    assert isinstance(caught.value.__cause__, DBAPIError)
    assert embed.calls == 0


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
            " current_setting('hnsw.ef_search'), current_setting('hnsw.iterative_scan'),"
            " current_setting('hnsw.max_scan_tuples')"
        ))).one()
    assert tuple(inside) == (str(email_search.VECTOR_STATEMENT_MS), "off", "off",
                             str(email_search.VECTOR_EF_SEARCH), "relaxed_order",
                             str(email_search.VECTOR_MAX_SCAN))
    async with tenant_session() as db:
        after = (await db.execute(text("SELECT current_setting('enable_sort')"))).scalar()
    assert after == "on"
