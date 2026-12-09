"""R8 — FS-5a (task 5851): the iterative scan on a REAL Postgres with pgvector 0.8.

Under FORCE RLS the tenant policy runs AFTER the ivfflat scan, and the
account scope runs after it too. With ``ivfflat.probes = 1`` one list of the
index holds about 51 of these 5,100 rows, so a scope of 50 rows finds about 1
of its own rows there. ``acb_common.vector_scan.set_iterative_scan`` makes the
scan read on until the LIMIT is met.

**The corpus.** Each vector lies on one arc: ``cos(a) * e1 + sin(a) * e2``.
The query is ``e1``, so the distance grows with the angle ``a``. Every list
of an ivfflat index over the arc is then one stretch of it, and the index
reads the lists in the order of the angle. So the answer of the index is
exact, and the test measures the filters and not the approximation. Org A
holds 5,000 rows of the account X over 180 degrees, and 50 rows of the
account Y (``0.9 + 3.6 * g`` degrees, in the folder Sent). Org B holds the 50
rows of the account Z (``1.8 + 3.6 * g`` degrees). The index is built again
on the corpus with ``lists = 100``, as production has it.

**The plan.** At 5,100 rows the planner sorts all the scope rows exactly. At
production's 151,376 rows it takes the ivfflat index. So this module turns
``enable_sort`` off for the app role in its own clone database. The control
test (no helper, a short answer) proves that the read uses the index.

* (a) The plan reads ``idx_email_embeddings_vec``, and the filter runs after it.
* (b) The org filter (RLS): Z's top 10 equals the brute-force top 10 of Z.
* (c) The account filter inside one org: Y's top 10 equals the brute force.
* (d) The control: with no helper, each of the two answers is short.
* (e) The drafting few-shot (account and Sent filters) gets its 3 nearest.
* (f) The settings hold on a new connection, on a warm one, and next to a
  name that pgvector does not define. They end with the transaction.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass.
"""

# ruff: noqa: F811 - the fixtures come in by import and are used as arguments
from __future__ import annotations

import uuid
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access
from acb_common import vector_scan
from acb_common.db import bind_tenant, clear_tenant, release_tenant, tenant_session
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import search as email_search
from sqlalchemy import create_engine, text

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.r8_roles import alter_role
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _APP_ROLE,
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:6]
OWNER_X = f"x-{TAG}@fs5a.test"
OWNER_Y = f"y-{TAG}@fs5a.test"
OWNER_Z = f"z-{TAG}@fs5a.test"
DIM = 1536
K = 10
QUERY = [1.0] + [0.0] * (DIM - 1)
QUERY_TEXT = "[" + ",".join(str(x) for x in QUERY) + "]"

#: One account of the corpus: the owner, the org key, the label of each
#: subject and body, the folder, the count, and the angle of row ``g``.
_ACCOUNTS = (
    (OWNER_X, "a", "x", "inbox", 5000, "180.0 * (g + 0.5) / 5000"),
    (OWNER_Y, "a", "y", "sent", 50, "0.9 + 3.6 * g"),
    (OWNER_Z, "b", "z", "inbox", 50, "1.8 + 3.6 * g"),
)

_SEED_SQL = """
WITH m AS (
    INSERT INTO email_messages (account_id, provider_message_id, folder, from_address,
                                to_addresses, subject, body_text, received_at, organization_id)
    SELECT CAST(:a AS uuid), :tag || '#' || g, :folder,
           '{{"name": "S", "email": "s@x.test"}}'::jsonb, '[]'::jsonb,
           :label || '-' || g, :label || '-' || g, now(), CAST(:o AS uuid)
      FROM generate_series(0, :n - 1) g
    RETURNING id, provider_message_id)
INSERT INTO email_embeddings (message_id, account_id, embedding, model, content_hash,
                              organization_id)
SELECT m.id, CAST(:a AS uuid),
       CAST((SELECT array_agg(CASE WHEN d = 1 THEN cos(radians({angle}))
                                   WHEN d = 2 THEN sin(radians({angle})) ELSE 0 END
                              ORDER BY d)
               FROM generate_series(1, {dim}) d) AS vector),
       'm', 'h', CAST(:o AS uuid)
  FROM m, LATERAL (SELECT split_part(m.provider_message_id, '#', 2)::int AS g) gg
"""


def _user(email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org,
                       access=build_access(["feature:email"]))


def _bind(c: Any, org: str) -> None:
    c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})


def _role_setting(p: Any, sql: str) -> None:
    eng = create_engine(p.admin_engine.url, isolation_level="AUTOCOMMIT")
    try:
        with eng.connect() as c:
            alter_role(c, sql)
    finally:
        eng.dispose()


@pytest.fixture(scope="module")
def corpus(promoted):
    p = promoted
    orgs = {"a": p.org_a, "b": p.org_b}
    accounts: dict[str, str] = {}
    for owner, key, label, folder, n, angle in _ACCOUNTS:
        with p.admin_engine.begin() as c:
            _bind(c, orgs[key])
            acct = str(c.execute(text(
                "INSERT INTO email_accounts (user_id, provider, email_address, "
                "credentials_encrypted, organization_id) VALUES (:u, 'microsoft', :m, 'x', "
                "CAST(:o AS uuid)) RETURNING id"),
                {"u": owner, "m": owner, "o": orgs[key]}).scalar_one())
            c.execute(text(_SEED_SQL.format(angle=angle, dim=DIM)), {
                "a": acct, "tag": f"{TAG}-{label}", "folder": folder, "label": label,
                "n": n, "o": orgs[key]})
        accounts[label] = acct
    with p.admin_engine.begin() as c:
        # The ladder built the index on an empty table. Build it on the corpus.
        c.execute(text("REINDEX INDEX idx_email_embeddings_vec"))
        c.execute(text("ANALYZE email_embeddings"))
        c.execute(text("ANALYZE email_messages"))
    database = p.app_url.database
    _role_setting(p, f'ALTER ROLE {_APP_ROLE} IN DATABASE "{database}" SET enable_sort = off')
    try:
        yield {"p": p, "orgs": orgs, "accounts": accounts}
    finally:
        _role_setting(p, f'ALTER ROLE {_APP_ROLE} IN DATABASE "{database}" RESET enable_sort')
        for label, acct in accounts.items():
            org = orgs["b" if label == "z" else "a"]
            with p.admin_engine.begin() as c:
                _bind(c, org)
                for t in ("email_embeddings", "email_messages"):
                    c.execute(text(f"DELETE FROM {t} WHERE account_id = CAST(:a AS uuid)"),
                              {"a": acct})
                c.execute(text("DELETE FROM email_accounts WHERE id = CAST(:a AS uuid)"),
                          {"a": acct})


@pytest.fixture
async def world(corpus, app_engine):
    _assert_non_priv(app_engine)
    token = clear_tenant()
    try:
        async with tenant_engine_scope(
                corpus["p"].app_url.render_as_string(hide_password=False)):
            yield corpus
    finally:
        release_tenant(token)


def _brute_force(corpus: dict, label: str, k: int = K) -> list[str]:
    """The exact nearest rows of one account: a sort with no index."""
    org = corpus["orgs"]["b" if label == "z" else "a"]
    with corpus["p"].admin_engine.begin() as c:
        _bind(c, org)
        return [r[0] for r in c.execute(text(
            "SELECT em.subject FROM email_embeddings ee "
            "JOIN email_messages em ON em.id = ee.message_id "
            "WHERE ee.account_id = CAST(:a AS uuid) "
            "ORDER BY (ee.embedding <=> CAST(:q AS vector)) + 0, em.subject LIMIT :k"),
            {"a": corpus["accounts"][label], "q": QUERY_TEXT, "k": k})]


async def _semantic(owner: str, org: str) -> list[str]:
    async def embed(_words: str) -> list[float]:
        return QUERY

    bind_tenant(org)
    rows = await email_search.semantic_messages(
        user=_user(owner, org), words="the arc", k=K, received_after=None, embed=embed)
    return [r["subject"] for r in rows]


async def _no_helper(_db: Any, **_kw: Any) -> None:
    return None


# ── (a) the plan ────────────────────────────────────────────────────────────


def test_the_plan_reads_the_ivfflat_index_and_filters_after_it(corpus, app_engine) -> None:
    with app_engine.begin() as c:
        _bind(c, corpus["orgs"]["b"])
        plan = "\n".join(r[0] for r in c.execute(text(
            "EXPLAIN SELECT em.id FROM email_messages em "
            "JOIN email_embeddings ee ON ee.message_id = em.id "
            "ORDER BY ee.embedding <=> CAST(:q AS vector) LIMIT 10"), {"q": QUERY_TEXT}))
    assert "idx_email_embeddings_vec" in plan, plan
    assert "Filter" in plan and "organization_id" in plan, plan


# ── (b), (c), (d) the email semantic read ───────────────────────────────────


async def test_the_org_filter_keeps_ten_of_its_own_nearest(world) -> None:
    truth = _brute_force(world, "z")
    assert truth == [f"z-{g}" for g in range(K)]
    assert await _semantic(OWNER_Z, world["orgs"]["b"]) == truth


async def test_the_account_filter_keeps_ten_of_its_own_nearest(world) -> None:
    truth = _brute_force(world, "y")
    assert truth == [f"y-{g}" for g in range(K)]
    assert await _semantic(OWNER_Y, world["orgs"]["a"]) == truth


async def test_with_no_helper_each_answer_is_short(world, monkeypatch) -> None:
    """The control: the defect is real on this plan, so (b) and (c) test it."""
    monkeypatch.setattr(email_search, "set_iterative_scan", _no_helper)
    assert len(await _semantic(OWNER_Z, world["orgs"]["b"])) < K
    assert len(await _semantic(OWNER_Y, world["orgs"]["a"])) < K


# ── (e) the drafting few-shot ───────────────────────────────────────────────


async def _few_shot(world: dict) -> str:
    async with tenant_session(world["orgs"]["a"]) as db:
        return await drafting._read_sent_fewshot(db, world["accounts"]["y"], QUERY, limit=3)


async def test_the_drafting_few_shot_gets_its_three_nearest_in_order(world, monkeypatch) -> None:
    assert await _few_shot(world) == "\n\n---\n\n".join(["y-0", "y-1", "y-2"])
    monkeypatch.setattr(drafting, "set_iterative_scan", _no_helper)
    assert (await _few_shot(world)).count("y-") < 3


# ── (f) the settings themselves ─────────────────────────────────────────────

_ANN_Z = ("SELECT ee.message_id FROM email_embeddings ee "
          "ORDER BY ee.embedding <=> CAST(:q AS vector) LIMIT 10")


async def _settings(db: Any) -> dict[str, str | None]:
    return {name: (await db.execute(text("SELECT current_setting(:n, true)"), {"n": name})
                   ).scalar() for name, _ in vector_scan.SETTINGS}


async def test_the_settings_hold_new_warm_and_next_to_an_unknown_name(world) -> None:
    org_b = world["orgs"]["b"]
    expected = dict(vector_scan.SETTINGS)
    # A new connection: pgvector is not loaded, so each set makes a placeholder
    # and pgvector takes its value when the ANN statement loads it.
    async with tenant_session(org_b) as db:
        # The pgvector image of the ladder and of pr-check preloads nothing.
        assert (await db.execute(text("SELECT current_setting('ivfflat.probes', true)"))
                ).scalar() is None, "pgvector is loaded already, so the connection is not new"
        await vector_scan.set_iterative_scan(db)
        assert len((await db.execute(text(_ANN_Z), {"q": QUERY_TEXT})).all()) == K
        assert await _settings(db) == expected
    # A warm connection, and a name that pgvector does not define: the block
    # goes on, the transaction stays usable, and the statement limit holds.
    async with tenant_session(org_b) as db:
        await db.execute(text("SELECT CAST('[1]' AS vector)"))  # pgvector is loaded
        await db.execute(text(vector_scan.scan_sql((
            ("ivfflat.no_such_setting", "1"), *vector_scan.SETTINGS,
            ("statement_timeout", "1500")))))
        assert (await db.execute(text("SELECT 1"))).scalar() == 1
        assert await _settings(db) == expected
        assert (await db.execute(text("SHOW statement_timeout"))).scalar() == "1500ms"
    # LOCAL: the next transaction has pgvector's defaults again.
    async with tenant_session(org_b) as db:
        assert (await db.execute(text("SHOW ivfflat.iterative_scan"))).scalar() == "off"
        assert (await db.execute(text("SHOW ivfflat.probes"))).scalar() == "1"
        assert (await db.execute(text("SHOW statement_timeout"))).scalar() != "1500ms"
