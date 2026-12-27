"""R8 — task 6214, the bits table and the BITS read on a REAL Postgres.

``email_embedding_bits`` holds the binary-quantized copy of each mail vector.
With ``MAIL_SEARCH_BITS_ORGS`` on, the vector read of a large scope computes the
Hamming distance of each copy, in place of the HNSW index. Each read here runs
as the non-privileged app role, under FORCE RLS. The embedder is a FAKE.

* (a) The trigger: an embed writes the bits, a new vector changes them, and the
  same vector writes nothing. A mailbox with no organization stops no embed.
* (b) The bits go with the embedding, and with the mail.
* (c) A tenant reads and writes no row of another tenant.
* (d) The window: old mail that is nearer never hides the mail of a dated
  search, and each mail of the date comes back in its order.
* (e) The answer is the exact top 10 of a seeded corpus, undated and dated.
* (f) The Sent read of a draft takes the same path.
* (g) The backfill fills each missing row once, for the named org only.
* (h) The plan reads no vector index, and the settings leave the sort on.

The three suites of the vector read run each of their cases on this path too
(the ``bits`` case of their ``path`` fixture).

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import pathlib
import random
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from email_ingestion.email_embeddings import PendingEmbeddings, write_embeddings
from gateway.routes.email.transport import search as email_search
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.unit._tenant_ladder import (
    exec_ladder_files,
    product_policies,
    tenant_engine_scope,
)
from tests.unit.test_company_search_fusion_r8 import DIM, _Embedder, _purge, _seed, _user, _vec
from tests.unit.test_company_search_vector_read_r8 import _add_mail, _ask, _nodes
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

ROOT = pathlib.Path(__file__).resolve().parents[2]
TAG = uuid.uuid4().hex[:6]
OWNER_A = f"owner-a-{TAG}@bits6214.test"
OWNER_B = f"owner-b-{TAG}@bits6214.test"
QUERY = [1.0, 1.0, 1.0, 1.0] + [0.0] * (DIM - 4)

#: Whether each row of the mailbox equals the bits of its vector, by mail.
_SAME = ("SELECT ee.message_id, b.bits = binary_quantize(ee.embedding)::bit(1536) AS same,"
         " b.organization_id = a.organization_id AND b.account_id = ee.account_id AS scoped"
         " FROM email_embeddings ee JOIN email_accounts a ON a.id = ee.account_id"
         " LEFT JOIN email_embedding_bits b ON b.message_id = ee.message_id"
         " WHERE ee.account_id = CAST(:a AS uuid)")


def _migration() -> str:
    """The path of the migration, found by its content, never by its number."""
    found = [p for p in (ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if "CREATE TABLE IF NOT EXISTS email_embedding_bits"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return str(found[0])


def _script() -> Any:
    path = ROOT / "scripts" / "backfill_email_embedding_bits.py"
    spec = importlib.util.spec_from_file_location("backfill_email_embedding_bits", path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def bits_on(monkeypatch) -> None:
    """The flags on for every org, and each scope is large enough."""
    for name in ("mail_search_vector_orgs", "mail_sent_vector_orgs", "mail_search_bits_orgs"):
        monkeypatch.setattr(get_settings(), name, "*", raising=False)
    monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)


@pytest.fixture
def reads(monkeypatch) -> list[bool]:
    """One entry for each BITS read: True with a window, False with none."""
    seen: list[bool] = []
    real = email_search.vector_bits_sql

    def spy(where_sql: str, owned_sql: str, *, windowed: bool, **kw: Any) -> str:
        seen.append(windowed)
        return real(where_sql, owned_sql, windowed=windowed, **kw)

    monkeypatch.setattr(email_search, "vector_bits_sql", spy)
    return seen


@pytest.fixture
async def world(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    p = promoted
    mine, _ = _seed(p.admin_engine, p.org_a, OWNER_A, "No vector", None)
    theirs, _ = _seed(p.admin_engine, p.org_b, OWNER_B, "No vector", None)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield {"p": p, "mine": mine, "theirs": theirs}
    finally:
        release_tenant(token)
        _purge(p.admin_engine, [mine, theirs])


def _rows(admin: Any, sql: str, **params: Any) -> list[Any]:
    with admin.connect() as c:
        return list(c.execute(text(sql), params).fetchall())


def _bits_of(admin: Any, acct: str) -> int:
    return _rows(admin, "SELECT count(*) AS n FROM email_embedding_bits"
                 " WHERE account_id = CAST(:a AS uuid)", a=acct)[0].n


# ── The trigger ─────────────────────────────────────────────────────────────


async def test_an_embed_of_the_app_role_writes_the_bits(world) -> None:
    """The first embed, a new vector and the same vector, through the one
    writer of the embed job."""
    p, acct = world["p"], world["mine"]
    msg = str(_rows(p.admin_engine, "SELECT id FROM email_messages WHERE account_id ="
                    " CAST(:a AS uuid)", a=acct)[0].id)
    pending = PendingEmbeddings(model="m", message_ids=(msg,), hashes=("h",), texts=("t",))
    bind_tenant(p.org_a)
    stamp = ("SELECT xmin::text AS x, bits::text AS bits FROM email_embedding_bits"
             " WHERE message_id = CAST(:m AS uuid)")
    seen = []
    for vector in (QUERY, QUERY, [-1.0, 1.0] + [0.0] * (DIM - 2)):
        async with tenant_session() as db:
            assert await write_embeddings(db, acct, pending, [vector]) == 1
        assert [(r.same, r.scoped) for r in _rows(p.admin_engine, _SAME, a=acct)] == [
            (True, True)]
        seen.append(_rows(p.admin_engine, stamp, m=msg)[0])
    assert seen[0].bits.startswith("11110")
    assert seen[1].x == seen[0].x, "the same bits wrote a new row version"
    assert seen[2].bits.startswith("010")


async def test_a_move_to_another_mailbox_moves_the_bits(world) -> None:
    p = world["p"]
    second, _ = _seed(p.admin_engine, p.org_a, OWNER_A, "Second", None)
    try:
        msg = _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 0)
        with p.admin_engine.begin() as c:
            c.execute(text("UPDATE email_embeddings SET account_id = CAST(:s AS uuid)"
                           " WHERE message_id = CAST(:m AS uuid)"), {"s": second, "m": msg})
        assert (_bits_of(p.admin_engine, world["mine"]), _bits_of(p.admin_engine, second)) == (
            0, 1)
    finally:
        _purge(p.admin_engine, [second, world["mine"]])


async def test_a_mailbox_with_no_organization_stops_no_embed(world) -> None:
    """The numbered ladder lets ``email_accounts.organization_id`` be NULL. The
    promoted base does not, so the test opens it and rolls back."""
    p = world["p"]
    with p.admin_engine.connect() as c:
        c.execute(text("ALTER TABLE email_accounts ALTER COLUMN organization_id DROP NOT NULL"))
        c.execute(text("UPDATE email_accounts SET organization_id = NULL"
                       " WHERE id = CAST(:a AS uuid)"), {"a": world["mine"]})
        c.execute(text(
            "INSERT INTO email_embeddings (message_id, account_id, embedding, model,"
            " content_hash, organization_id) SELECT id, account_id, CAST(:v AS vector), 'm',"
            " 'h', CAST(:o AS uuid) FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
            {"v": _vec(1.0), "o": p.org_a, "a": world["mine"]})
        counts = c.execute(text(
            "SELECT (SELECT count(*) FROM email_embeddings WHERE account_id = CAST(:a AS uuid)),"
            " (SELECT count(*) FROM email_embedding_bits WHERE account_id = CAST(:a AS uuid))"),
            {"a": world["mine"]}).one()
        c.rollback()
    assert tuple(counts) == (1, 0)


@pytest.mark.parametrize("table", ["email_messages", "email_embeddings"])
async def test_the_bits_go_with_the_mail_and_with_the_embedding(world, table) -> None:
    """``persist._DROP_OTHER_MAIL`` deletes the embedding and keeps the mail."""
    p, acct = world["p"], world["mine"]
    gone = _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0), 0)
    _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0), 0)
    key = "id" if table == "email_messages" else "message_id"
    bind_tenant(p.org_a)
    async with tenant_session() as db:
        await db.execute(text(f"DELETE FROM {table} WHERE {key} = CAST(:m AS uuid)"),
                         {"m": gone})
    assert _bits_of(p.admin_engine, acct) == 1
    kept = _rows(p.admin_engine, "SELECT id FROM email_messages WHERE id = CAST(:m AS uuid)",
                 m=gone)
    assert bool(kept) is (table == "email_embeddings")


def test_a_second_run_of_the_migration_changes_nothing(promoted) -> None:  # noqa: F811
    shape = ("SELECT (SELECT count(*) FROM pg_trigger"
             " WHERE tgrelid = 'email_embeddings'::regclass AND NOT tgisinternal) AS triggers,"
             " (SELECT relrowsecurity AND relforcerowsecurity FROM pg_class WHERE oid ="
             " 'email_embedding_bits'::regclass) AS forced")
    before = _rows(promoted.admin_engine, shape)
    assert before[0].forced and before[0].triggers >= 1
    with promoted.admin_engine.begin() as c:
        exec_ladder_files(c, [_migration()])
    with promoted.admin_engine.connect() as c:
        assert product_policies(c, "email_embedding_bits") == [
            "email_embedding_bits_tenant_isolation"]
    assert _rows(promoted.admin_engine, shape) == before


# ── The tenant ──────────────────────────────────────────────────────────────


async def test_a_tenant_reaches_no_row_of_another(world) -> None:
    p = world["p"]
    mine = _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 0)
    theirs = _add_mail(p.admin_engine, p.org_b, world["theirs"], _vec(1.0), 0)
    bind_tenant(p.org_a)
    async with tenant_session() as db:
        got = (await db.execute(text(
            "SELECT message_id FROM email_embedding_bits"))).scalars().all()
        assert {str(i) for i in got} == {mine}
        cut = await db.execute(text(
            "DELETE FROM email_embedding_bits WHERE message_id = CAST(:m AS uuid)"),
            {"m": theirs})
        assert cut.rowcount == 0
    with pytest.raises(DBAPIError, match="row-level security"):
        async with tenant_session() as db:
            await db.execute(text(
                "UPDATE email_embedding_bits SET organization_id = CAST(:o AS uuid)"),
                {"o": p.org_b})
    assert _bits_of(p.admin_engine, world["theirs"]) == 1


# ── The window ──────────────────────────────────────────────────────────────


async def test_a_dated_search_reads_past_the_nearer_old_mail(
        world, monkeypatch, reads) -> None:
    """40 old mails equal the query, and 3 recent ones are farther. The window
    of 41 holds one recent mail at most, and the search gives all 3 in order."""
    p, acct = world["p"], world["mine"]
    for _ in range(40):
        _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0, 1.0, 1.0, 1.0), 400)
    recent = [_add_mail(p.admin_engine, p.org_a, acct, v, 1)
              for v in (_vec(1.0, 1.0, 1.0), _vec(1.0, 1.0), _vec(1.0))]
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 41)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 5)
    after = (datetime.now(UTC) - timedelta(days=7)).isoformat()
    got = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY), after=after)
    assert [r["id"] for r in got] == recent
    assert reads == [True, False]
    # With no date the window fills the pool, so one read is enough.
    reads.clear()
    got = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
    assert len(got) == 5 and not {r["id"] for r in got} & set(recent)
    assert reads == [True]


async def test_the_trash_of_a_mailbox_hides_no_mail(world, monkeypatch, reads) -> None:
    """The undated count holds the trash too. The INDEX path could give few
    hits on such a mailbox (step 4 of the flip of task 6027)."""
    p, acct = world["p"], world["mine"]
    for _ in range(12):
        _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0, 1.0, 1.0, 1.0), 0)
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_messages SET folder = 'trash'"
                       " WHERE account_id = CAST(:a AS uuid)"), {"a": acct})
    kept = _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0), 0)
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 5)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 5)
    got = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
    assert [r["id"] for r in got] == [kept] and reads == [True, False]


async def test_a_scope_with_vectors_and_no_bits_is_a_failed_read(world) -> None:
    """Before the backfill, the read must not read as "no such mail"."""
    p = world["p"]
    _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 0)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_embedding_bits"))
    with pytest.raises(email_search.VectorScanShort):
        await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))


@pytest.mark.parametrize("slow_read", [1, 2], ids=["window", "no-window"])
async def test_the_two_reads_end_at_the_one_limit(world, monkeypatch, slow_read) -> None:
    p = world["p"]
    for _ in range(6):
        _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 400)
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 5)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 5)
    monkeypatch.setattr(email_search, "VECTOR_STATEMENT_MS", 400)
    real, calls = email_search.vector_bits_sql, []

    def slow(where_sql: str, owned_sql: str, **kw: Any) -> str:
        calls.append(1)
        sql = real(where_sql, owned_sql, **kw)
        if len(calls) != slow_read:
            return sql
        return (f"SELECT * FROM ({sql}) AS slow"
                " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

    monkeypatch.setattr(email_search, "vector_bits_sql", slow)
    after = (datetime.now(UTC) - timedelta(days=500)).isoformat()
    if slow_read == 2:  # a date that holds no mail with a vector fills no pool
        monkeypatch.setattr(email_search, "vector_scope_size", _one)
        after = (datetime.now(UTC) - timedelta(days=7)).isoformat()
    began = time.monotonic()
    with pytest.raises(TimeoutError):
        await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY), after=after)
    assert time.monotonic() - began < 3.0 and len(calls) == slow_read


async def test_a_slow_second_read_keeps_the_rows_of_the_first(world, monkeypatch) -> None:
    """The window holds fewer than the least pool, but it fills the answer."""
    p = world["p"]
    for _ in range(30):
        _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 0)
    monkeypatch.setattr(email_search, "VECTOR_BITS_MIN", 40)
    monkeypatch.setattr(email_search, "VECTOR_STATEMENT_MS", 1000)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 40)
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 20)
    real, calls = email_search.vector_bits_sql, []

    def slow(where_sql: str, owned_sql: str, **kw: Any) -> str:
        calls.append(kw["windowed"])
        sql = real(where_sql, owned_sql, **kw)
        if kw["windowed"]:
            return sql
        return (f"SELECT * FROM ({sql}) AS slow"
                " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

    monkeypatch.setattr(email_search, "vector_bits_sql", slow)
    real_rows, after_read = email_search._bits_rows, []

    async def then_read_again(db: Any, *args: Any) -> list[Any]:
        rows = await real_rows(db, *args)
        # With no savepoint the transaction is aborted here, and this fails.
        after_read.append((await db.execute(text("SELECT 1"))).scalar())
        return rows

    monkeypatch.setattr(email_search, "_bits_rows", then_read_again)
    hits = await _ask(_user(OWNER_A, p.org_a), _Embedder(QUERY))
    assert calls == [True, False] and hits and after_read == [1]


async def _one(*_a: Any, **_kw: Any) -> int:
    return 1


# ── The same answer as the exact read ───────────────────────────────────────


def _corpus(admin: Any, org: str, acct: str, n: int, seed: int) -> list[list[float]]:
    """*n* mails, one a day, with vectors around 12 centres. It returns 6
    query vectors near those centres."""
    rng = random.Random(seed)
    centres = [[rng.gauss(0, 1) for _ in range(DIM)] for _ in range(12)]

    def near(centre: list[float], spread: float) -> list[float]:
        return [x + rng.gauss(0, spread) for x in centre]

    rows = []
    for i in range(n):
        vector = near(centres[i % 12], rng.uniform(0.3, 1.2))
        rows.append({"id": str(uuid.uuid4()), "p": f"{TAG}-c-{i}", "a": acct, "o": org, "d": i,
                     "v": "[" + ",".join(f"{x:.4f}" for x in vector) + "]"})
    with admin.begin() as c:
        c.execute(text(
            "INSERT INTO email_messages (id, account_id, provider_message_id, folder,"
            " from_address, to_addresses, subject, body_text, received_at, organization_id)"
            " VALUES (CAST(:id AS uuid), CAST(:a AS uuid), :p, 'inbox', '{}'::jsonb,"
            " '[]'::jsonb, 'S', 'b', now() - make_interval(days => :d), CAST(:o AS uuid))"),
            rows)
        c.execute(text(
            "INSERT INTO email_embeddings (message_id, account_id, embedding, model,"
            " content_hash, organization_id) VALUES (CAST(:id AS uuid), CAST(:a AS uuid),"
            " CAST(:v AS vector), 'm', 'h', CAST(:o AS uuid))"), rows)
    return [near(c, 0.5) for c in centres[:6]]


async def test_the_top_ten_is_the_top_ten_of_the_exact_read(
        world, monkeypatch, reads) -> None:
    p, acct = world["p"], world["mine"]
    queries = _corpus(p.admin_engine, p.org_a, acct, 700, 6214)
    _corpus(p.admin_engine, p.org_b, world["theirs"], 60, 6214)
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 300)
    narrow = (datetime.now(UTC) - timedelta(days=60)).isoformat()
    user = _user(OWNER_A, p.org_a)
    for after, want_reads in ((None, [True]), (narrow, [True, False])):
        for query in queries:
            reads.clear()
            got = [r["id"] for r in await _ask(user, _Embedder(query), k=10, after=after)]
            assert reads == want_reads
            with monkeypatch.context() as m:
                m.setattr(email_search, "VECTOR_EXACT_MAX", 10_000)
                exact = [r["id"] for r in await _ask(user, _Embedder(query), k=10, after=after)]
            assert len(got) >= 5 and got == exact, after


async def test_the_sent_read_of_a_draft_takes_the_same_path(world, monkeypatch, reads) -> None:
    """20 received mails are nearer than the 2 Sent ones."""
    p, acct = world["p"], world["mine"]
    for _ in range(20):
        _add_mail(p.admin_engine, p.org_a, acct, _vec(1.0, 1.0, 1.0, 1.0), 0)
    sent = [_add_mail(p.admin_engine, p.org_a, acct, v, 0)
            for v in (_vec(1.0, 1.0, 1.0), _vec(1.0))]
    with p.admin_engine.begin() as c:
        for i, msg in enumerate(sent):
            c.execute(text("UPDATE email_messages SET folder = 'Sent', body_text = :b"
                           " WHERE id = CAST(:m AS uuid)"), {"b": f"sent {i}", "m": msg})
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 10)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 5)
    bind_tenant(p.org_a)
    async with tenant_session() as db:
        rows = await email_search.nearest_sent(db, acct, QUERY)
        assert (await db.execute(text("SELECT current_setting('jit')"))).scalar() == (
            await db.execute(text("SELECT reset_val FROM pg_settings WHERE name = 'jit'"))
        ).scalar(), "a LOCAL setting outlived the read"
    assert [r.body_text for r in rows] == ["sent 0", "sent 1"]
    assert reads == [True, False]


# ── The backfill ────────────────────────────────────────────────────────────


async def test_the_backfill_fills_each_missing_row_once(world, capsys) -> None:
    p, mod = world["p"], _script()
    for i in range(5):
        _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0, float(i - 2)), 0)
    for _ in range(3):
        _add_mail(p.admin_engine, p.org_b, world["theirs"], _vec(1.0), 0)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_embedding_bits"))
    orgs = [p.org_a, p.org_b]
    clear_tenant()
    assert await mod._count(orgs) == {"vectors": 8, "missing": 8}
    assert _bits_of(p.admin_engine, world["mine"]) == 0, "the count wrote a row"
    # One org only, in batches of 2.
    assert await mod._run([p.org_a], 2, 0) == {"batches": 3, "filled": 5}
    assert await mod._count(orgs) == {"vectors": 8, "missing": 3}
    assert await mod._run(orgs, 2, 0) == {"batches": 2, "filled": 3}
    assert await mod._count(orgs) == {"vectors": 8, "missing": 0}
    assert await mod._run(orgs, 2, 0) == {"batches": 0, "filled": 0}
    for acct in (world["mine"], world["theirs"]):
        assert {(r.same, r.scoped) for r in _rows(p.admin_engine, _SAME, a=acct)} == {
            (True, True)}
    out = capsys.readouterr().out
    assert f"{p.org_a}: vectors=5 missing=0" in out


async def test_the_backfill_never_waits_for_an_embed(world) -> None:
    """An embed that has not committed holds one old vector. A run fills the
    other one and does not wait, and the trigger fills the first."""
    p, mod, acct = world["p"], _script(), world["mine"]
    held, other = (_add_mail(p.admin_engine, p.org_a, acct, _vec(1.0), 0) for _ in range(2))
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM email_embedding_bits"))
    clear_tenant()
    with p.admin_engine.begin() as c:
        c.execute(text("UPDATE email_embeddings SET embedding = CAST(:v AS vector)"
                       " WHERE message_id = CAST(:m AS uuid)"), {"v": _vec(1.0, 1.0), "m": held})
        got = await asyncio.wait_for(mod._run([p.org_a], 10, 0), 20)
    assert got["filled"] == 1
    assert (await mod._count([p.org_a]))["missing"] == 0
    assert {str(r.message_id) for r in _rows(p.admin_engine, _SAME, a=acct) if r.same} == {
        held, other}


# ── The plan ────────────────────────────────────────────────────────────────


async def test_the_read_uses_no_vector_index_and_keeps_the_sort_on(world) -> None:
    p = world["p"]
    _add_mail(p.admin_engine, p.org_a, world["mine"], _vec(1.0), 0)
    bind_tenant(p.org_a)
    async with tenant_session() as db:
        where_sql, owned, params = await email_search.vector_scope(db, OWNER_A, None)
        params.update(qvec=_vec(1.0), limit=5, pool=5, window=10)
        await db.execute(text(email_search._VECTOR_BITS_SQL), {"ms": "4000"})
        assert (await db.execute(text("SELECT current_setting('enable_sort')"))).scalar() == "on"
        for windowed in (True, False):
            sql = email_search.vector_bits_sql(where_sql, owned, windowed=windowed)
            raw = (await db.execute(text("EXPLAIN (FORMAT JSON) " + sql), params)).scalar()
            nodes = _nodes((json.loads(raw) if isinstance(raw, str) else raw)[0]["Plan"])
            names = {n.get("Index Name") for n in nodes}
            assert not {n for n in names if n and ("hnsw" in n or n.endswith("_vec"))}, names
            assert "email_embedding_bits" in {n.get("Relation Name") for n in nodes}
