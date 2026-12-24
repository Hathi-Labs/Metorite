"""R8 — task 6178, the Sent read of a draft on a REAL Postgres.

``_read_sent_fewshot`` gives the drafter the Sent mail nearest to the mail
that it answers. With ``MAIL_SENT_VECTOR_ORGS`` on, it is the vector read of
company search (``transport.search.nearest_sent``). It runs as the
non-privileged app role, under FORCE RLS, on both paths.

* (a) Each path gives the nearest Sent mail first, and no other folder.
* (b) Each path leaves out the thread that the draft answers.
* (c) Each path stays in the one mailbox, and in the tenant. A second mailbox
  of the same member holds more mail nearer to the query than the candidates.
* (d) The path follows the count of Sent vectors, not of the whole mailbox.
* (e) The LOCAL settings end with the read, inside the caller's transaction.
* (f) A read past its limit gives "", and the caller's transaction goes on.
* (g) With the flag off, the read of before runs.
* (h) A write of the caller before the read commits, after a slow read too.
* (i) An INDEX scan that ends before it finds enough Sent mail gives the
  mails that it found, or "", and never the mail of another folder.
* (j) The plan of the INDEX path reads the quantized index, not the ivfflat.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import search as email_search
from sqlalchemy import text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_company_search_fusion_r8 import DIM, _purge, _seed, _vec
from tests.unit.test_company_search_vector_read_r8 import INDEX, IVFFLAT, _nodes
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:6]
MEMBER = f"member-{TAG}@sv6178.test"
OTHER = f"other-{TAG}@sv6178.test"
QUERY = [1.0, 1.0] + [0.0] * (DIM - 2)
#: Nearest to QUERY first.
NEAR, MIDDLE, FAR = _vec(1.0, 1.0), _vec(1.0, 0.5), _vec(1.0, -0.9)


def _mail(admin: Any, org: str, acct: str, body: str, vector: str,
          folder: str = "Sent", thread: str | None = None) -> None:
    with admin.begin() as c:
        msg = str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, thread_id, folder, "
            "from_address, to_addresses, subject, body_text, received_at, organization_id) "
            "VALUES (CAST(:a AS uuid), :p, :t, :f, "
            "'{\"name\": \"S\", \"email\": \"s@x.test\"}'::jsonb, '[]'::jsonb, 'S', :b, now(), "
            "CAST(:o AS uuid)) RETURNING id"),
            {"a": acct, "p": f"{TAG}-{uuid.uuid4().hex[:8]}", "t": thread, "f": folder,
             "b": body, "o": org}).scalar_one())
        c.execute(text(
            "INSERT INTO email_embeddings (message_id, account_id, embedding, model, "
            "content_hash, organization_id) VALUES (CAST(:m AS uuid), CAST(:a AS uuid), "
            "CAST(:v AS vector), 'm', 'h', CAST(:o AS uuid))"),
            {"m": msg, "a": acct, "v": vector, "o": org})


@pytest.fixture(autouse=True)
def vector_on(monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "mail_sent_vector_orgs", "*", raising=False)


@pytest.fixture(params=["exact", "index", "bits"])
def path(request, monkeypatch) -> str:
    """Each test runs on each path. The INDEX path takes any scope, and the
    BITS path (task 6214) takes its place with ``MAIL_SEARCH_BITS_ORGS`` on."""
    if request.param != "exact":
        monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    if request.param == "bits":
        monkeypatch.setattr(get_settings(), "mail_search_bits_orgs", "*", raising=False)
    return request.param


@pytest.fixture
async def world(promoted, app_engine):  # noqa: F811
    _assert_non_priv(app_engine)
    p = promoted
    admin = p.admin_engine
    mine, _ = _seed(admin, p.org_a, MEMBER, "No vector", None)
    second, _ = _seed(admin, p.org_a, MEMBER, "No vector", None)
    theirs, _ = _seed(admin, p.org_b, OTHER, "No vector", None)
    _mail(admin, p.org_a, mine, "far", FAR)
    _mail(admin, p.org_a, mine, "near", NEAR, thread="t-now")
    _mail(admin, p.org_a, mine, "middle", MIDDLE, thread="t-old")
    _mail(admin, p.org_a, mine, "received", NEAR, folder="inbox")
    _mail(admin, p.org_b, theirs, "their mail", NEAR)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(p.app_url.render_as_string(hide_password=False)):
            yield {"p": p, "mine": mine, "second": second, "theirs": theirs}
    finally:
        release_tenant(token)
        _purge(admin, [mine, second, theirs])


async def _read(org: str, acct: str, **kw: Any) -> list[str]:
    bind_tenant(org)
    async with tenant_session() as db:
        out = await drafting._read_sent_fewshot(db, acct, QUERY, **kw)
    return out.split("\n\n---\n\n") if out else []


async def test_the_nearest_sent_mail_comes_first(world, path) -> None:
    got = await _read(world["p"].org_a, world["mine"])
    assert got == ["near", "middle", "far"], path
    assert await _read(world["p"].org_a, world["mine"], limit=1) == ["near"], path


async def test_the_thread_of_the_draft_stays_out(world, path) -> None:
    got = await _read(world["p"].org_a, world["mine"], exclude_thread_id="t-now")
    assert got == ["middle", "far"], path


async def test_a_nearer_second_mailbox_never_enters(world, path, monkeypatch) -> None:
    p = world["p"]
    monkeypatch.setattr(email_search, "VECTOR_CANDIDATES", 5)
    monkeypatch.setattr(email_search, "VECTOR_BITS_POOL", 5)
    monkeypatch.setattr(email_search, "VECTOR_BITS_WINDOW", 5)
    for _ in range(12):
        _mail(p.admin_engine, p.org_a, world["second"], "second", NEAR)
    assert await _read(p.org_a, world["mine"]) == ["near", "middle", "far"], path


async def test_another_tenant_reads_nothing(world, path) -> None:
    p = world["p"]
    assert await _read(p.org_a, world["theirs"]) == [], path
    assert await _read(p.org_b, world["theirs"]) == ["their mail"], path


async def test_a_mailbox_with_no_sent_vector_gives_nothing(world, path) -> None:
    assert await _read(world["p"].org_a, world["second"]) == [], path


@pytest.mark.parametrize(("limit", "indexed"), [(3, False), (2, True)])
async def test_the_path_follows_the_count_of_sent_vectors(
        world, monkeypatch, limit, indexed) -> None:
    """The mailbox holds 4 vectors, and 3 of them are Sent mail."""
    seen: list[bool] = []
    real = email_search.vector_read_sql

    def spy(where_sql: str, owned_sql: str, **kw: Any) -> str:
        seen.append(kw["indexed"])
        return real(where_sql, owned_sql, **kw)

    monkeypatch.setattr(email_search, "vector_read_sql", spy)
    monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", limit)
    assert await _read(world["p"].org_a, world["mine"]) == ["near", "middle", "far"]
    assert seen == [indexed]


_SETTINGS = ("SELECT current_setting('statement_timeout'), current_setting('enable_sort'),"
             " current_setting('jit')")


async def test_the_settings_end_with_the_read(world, path) -> None:
    """The draft reads and writes more in the same transaction."""
    bind_tenant(world["p"].org_a)
    async with tenant_session() as db:
        before = tuple((await db.execute(text(_SETTINGS))).one())
        assert await drafting._read_sent_fewshot(db, world["mine"], QUERY)
        assert tuple((await db.execute(text(_SETTINGS))).one()) == before, path
        # The tenant of the transaction is still bound.
        assert (await db.execute(text(
            "SELECT count(*) FROM email_messages WHERE account_id = CAST(:a AS uuid)"),
            {"a": world["mine"]})).scalar() == 5


async def test_a_slow_read_gives_nothing_and_the_draft_goes_on(
        world, path, monkeypatch) -> None:
    name = "vector_bits_sql" if path == "bits" else "vector_read_sql"
    real = getattr(email_search, name)

    def slow(where_sql: str, owned_sql: str, **kw: Any) -> str:
        return (f"SELECT * FROM ({real(where_sql, owned_sql, **kw)}) AS slow"
                " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

    monkeypatch.setattr(email_search, name, slow)
    monkeypatch.setattr(email_search, "VECTOR_STATEMENT_MS", 300)
    bind_tenant(world["p"].org_a)
    async with tenant_session() as db:
        began = time.monotonic()
        assert await drafting._read_sent_fewshot(db, world["mine"], QUERY) == "", path
        assert time.monotonic() - began < 3.0
        assert (await db.execute(text("SELECT 1"))).scalar() == 1


@pytest.mark.parametrize("slow", [False, True], ids=["answers", "times-out"])
async def test_a_write_before_the_read_commits(world, path, monkeypatch, slow) -> None:
    """A reply stores the fetched body, or a rotated token, in the same
    transaction before this read."""
    if slow:
        real = email_search.vector_count_sql

        def held(owned_sql: str, where_sql: str | None = None) -> str:
            return (f"SELECT * FROM ({real(owned_sql, where_sql)}) AS slow"
                    " WHERE (SELECT count(*) FROM pg_sleep(5)) = 1")

        monkeypatch.setattr(email_search, "vector_count_sql", held)
        monkeypatch.setattr(email_search, "SENT_COUNT_MS", 300)
    bind_tenant(world["p"].org_a)
    async with tenant_session() as db:
        await db.execute(text("UPDATE email_messages SET snippet = 'stored' "
                              "WHERE account_id = CAST(:a AS uuid)"), {"a": world["mine"]})
        got = await drafting._read_sent_fewshot(db, world["mine"], QUERY)
        assert bool(got) is not slow, path
    async with tenant_session() as db:
        assert (await db.execute(text(
            "SELECT count(*) FROM email_messages WHERE snippet = 'stored' "
            "AND account_id = CAST(:a AS uuid)"), {"a": world["mine"]})).scalar() == 5, path


@pytest.mark.parametrize(("near_sent", "want"), [(0, []), (1, ["found"])])
async def test_a_short_index_scan_gives_what_it_found(
        world, monkeypatch, near_sent, want) -> None:
    """A scan that ends early gives only the Sent mail that it reached. The test
    leaves the far Sent mail out of the candidates to stand for that end."""
    p = world["p"]
    for _ in range(12):
        _mail(p.admin_engine, p.org_a, world["second"], "received", NEAR, folder="inbox")
    _mail(p.admin_engine, p.org_a, world["second"], "far away", _vec(-1.0, -1.0, 1.0))
    if near_sent:
        _mail(p.admin_engine, p.org_a, world["second"], "found", NEAR)
    monkeypatch.setattr(email_search, "VECTOR_EXACT_MAX", 0)
    seen: list[int] = []
    real = email_search._nearest_sent_rows

    async def counted(*a: Any) -> list[Any]:
        try:
            rows = await real(*a)
        except email_search.VectorScanShort:
            seen.append(0)
            raise
        seen.append(len(rows))
        return rows

    def cut(where_sql: str, owned_sql: str, *, indexed: bool, columns: str) -> str:
        return read_sql(where_sql + " AND em.body_text <> 'far away'", owned_sql,
                        indexed=indexed, columns=columns)

    read_sql = email_search.vector_read_sql
    monkeypatch.setattr(email_search, "vector_read_sql", cut)
    monkeypatch.setattr(email_search, "_nearest_sent_rows", counted)
    assert await _read(p.org_a, world["second"]) == want
    assert seen == [near_sent]


async def test_with_the_flag_off_the_read_of_before_runs(world, monkeypatch) -> None:
    """The flag of company search is on, as on production. It moves no draft."""
    monkeypatch.setattr(get_settings(), "mail_sent_vector_orgs", "", raising=False)
    monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", "*", raising=False)

    async def never(*_a: Any, **_k: Any) -> list[Any]:
        raise AssertionError("the new read ran with the flag off")

    monkeypatch.setattr(email_search, "nearest_sent", never)
    assert await _read(world["p"].org_a, world["mine"], limit=1) == ["near"]


async def test_the_index_path_reads_the_quantized_index(world) -> None:
    bind_tenant(world["p"].org_a)
    async with tenant_session() as db:
        await email_search.vector_settings(db, indexed=True)
        sql = email_search.vector_read_sql(
            email_search._SENT_SCOPE, "CAST(:aid AS uuid)", indexed=True,
            columns="em.body_text, em.snippet")
        raw = (await db.execute(text("EXPLAIN (FORMAT JSON) " + sql), {
            "aid": world["mine"], "extid": "", "qvec": _vec(1.0, 1.0), "limit": 3,
            "pool": email_search.VECTOR_CANDIDATES})).scalar()
    data = json.loads(raw) if isinstance(raw, str) else raw
    names = {n.get("Index Name") for n in _nodes(data[0]["Plan"])}
    assert INDEX in names and IVFFLAT not in names, names
