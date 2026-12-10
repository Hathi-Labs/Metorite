"""FS-5b (Metorite task 5873, D264), R8: the one fenced SECURITY DEFINER
function ``email_search_ids`` and the keyword index path, on a REAL Postgres.

The owner allowed ONE SECURITY DEFINER function that applies the tenant
predicate itself, for the keyword search of mail only (task 5832 Q1). This
suite proves its limits on the phase-4-promoted two-org catalog, as the
NOSUPERUSER NOBYPASSRLS app role of the rehearsal:

* the tenant: org B, with org A's mailbox ids, gets no row; a session with no
  tenant (NULL, or ``''``) gets no row;
* the grant: migration 670 leaves no EXECUTE to PUBLIC, and a new role gets
  none;
* the member: with the flag on, member 2 of org A never reads the private
  mail of member 1, also when the request names member 1's mailbox, and the
  function never gets that mailbox id;
* the answers: with ``MAIL_SEARCH_INDEX_ORGS`` on, ``list_messages`` and
  ``search_messages`` return the ids, the order and the total of the old
  scan. The seed holds a row with a NULL ``fts``, a prefix-only hit, a
  broadened hit and a Junk row;
* the fallbacks: a list that reaches the cap, and a call that fails (no
  EXECUTE), both give the answer of the old read;
* the plan: the function, run as its owner, reads
  ``idx_email_messages_account_fts`` with ``account_id`` and ``@@`` in the
  Index Cond, in the custom plan and in the generic plan (auto_explain of the
  nested statement). The app role reads the page by its primary key;
* the flag off: the routes never call the index path.

R7 (each mutation was run, 2026-12-10): take the tenant predicates
(``em.organization_id = v_tenant`` and the EXISTS on ``email_accounts``) out
of the function and the tenant test fails. Drop the second branch and the
NULL ``fts`` row leaves the answer. Drop the GIN index and the plan test fails.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_email_search_ids_r8.py -v -rs
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_auth.roles import UserContext, UserRole
from acb_common import get_settings
from gateway.routes.email.transport import fts_index
from gateway.routes.email.transport import messages as messages_mod
from gateway.routes.email.transport import search as search_mod
from sqlalchemy import text

# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import (  # noqa: F401
    _DB_GATE,
    _account,
    _as_member,
    _assert_non_priv,
    _purge,
    app_engine,
    promoted,
)
from tests.unit.test_h3_rls_promotion_rehearsal import _APP_ROLE

pytestmark = _DB_GATE

#: A digit in each word keeps it one ``numword`` token: no stemming.
TAG = "7" + uuid.uuid4().hex[:7]
OWNER_1 = f"fs5b-one-{TAG}@fs5b.test"
OWNER_2 = f"fs5b-two-{TAG}@fs5b.test"
OWNER_B = f"fs5b-orgb-{TAG}@fs5b.test"
WORD = f"zorbq{TAG}"
#: A prefix-only hit of /email/search: the mail holds ``<PFX>corp`` and INV.
PFX, INV = f"quax{TAG}", f"invo{TAG}"
#: A broadened hit: no mail holds both, one mail holds BR1.
BR1, BR2 = f"brone{TAG}", f"brtwo{TAG}"

_SIG = "public.email_search_ids(uuid[], tsquery, integer, timestamptz, timestamptz)"
_LADDER = Path(__file__).resolve().parents[2] / "infra" / "postgres"

_LIST: dict[str, Any] = {
    "account_id": None, "folder": "all", "label": None, "uncategorized": False,
    "query": WORD, "thread_id": None, "received_after": None,
    "received_before": None, "is_read": None, "is_starred": None,
    "has_attachments": None, "importance": None, "from_email": None,
    "to_addr": None, "attachment_name": None, "sender_category": None,
    "sort": "newest", "collapse": False, "unanswered": False, "page": 1,
    "page_size": 50,
}
_SEARCH: dict[str, Any] = {
    "q": WORD, "account_id": None, "folder": "all", "label": None,
    "labels": None, "uncategorized": False, "from_addr": None, "to_addr": None,
    "received_after": None, "received_before": None, "is_read": None,
    "is_starred": None, "has_attachments": None, "sender_category": None,
    "attachment_name": None, "importance": None, "hybrid": False,
    "light": True, "page": 1, "page_size": 50, "broaden": True,
    "with_total": True,
}


def _insert(admin, *, org: str, account_id: str, subject: str, days: int,
            folder: str = "inbox") -> str:
    with admin.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        return str(c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, "
            "thread_id, folder, from_address, to_addresses, subject, body_text, "
            "received_at, is_read, organization_id) VALUES (CAST(:a AS uuid), "
            ":p, :t, :f, CAST(:frm AS jsonb), '[]'::jsonb, :s, 'body', :r, "
            "false, CAST(:o AS uuid)) RETURNING id"),
            {"a": account_id, "p": f"pm-{uuid.uuid4().hex[:10]}",
             "t": f"t-{uuid.uuid4().hex[:8]}", "f": folder,
             "frm": json.dumps({"name": "N", "email": "sender@fs5b.test"}),
             "s": subject, "r": datetime.now(UTC) - timedelta(days=days),
             "o": org}).scalar_one())


def _migration_670() -> str:
    [hit] = [p for p in _LADDER.glob("[0-9]*_*.sql")
             if "FUNCTION public.email_search_ids" in p.read_text(encoding="utf-8")]
    return hit.read_text(encoding="utf-8")


def apply_prod_grants(admin) -> None:
    """Run migration 670 again with the rehearsal role in place of ``acb_app``.

    Production made ``acb_app`` before this migration, so the file's GRANT
    reaches it. The ``promoted`` fixture makes its role after the ladder. A
    second run of the file, which is idempotent, gives the role the grant of
    production and nothing more."""
    body = _migration_670().replace("acb_app", _APP_ROLE)
    with admin.connect() as c:
        c = c.execution_options(isolation_level="AUTOCOMMIT")
        with c.connection.dbapi_connection.cursor() as cur:
            cur.execute(body)


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    p = promoted
    apply_prod_grants(p.admin_engine)
    box1 = _account(p.admin_engine, org=p.org_a, owner=OWNER_1)
    box2 = _account(p.admin_engine, org=p.org_a, owner=OWNER_2)
    box_b = _account(p.admin_engine, org=p.org_b, owner=OWNER_B)
    ids: dict[str, str] = {"box1": box1, "box2": box2, "box_b": box_b}
    for i, days in enumerate((1, 5, 40, 400)):
        ids[f"one_{i}"] = _insert(p.admin_engine, org=p.org_a, account_id=box1,
                                  subject=f"{WORD} one {i}", days=days)
    ids["one_null"] = _insert(p.admin_engine, org=p.org_a, account_id=box1,
                              subject=f"{WORD} null vector", days=3)
    ids["one_junk"] = _insert(p.admin_engine, org=p.org_a, account_id=box1,
                              subject=f"{WORD} junk", days=2, folder="junk")
    ids["one_prefix"] = _insert(p.admin_engine, org=p.org_a, account_id=box1,
                                subject=f"{PFX}corp {INV}", days=6)
    ids["one_broad"] = _insert(p.admin_engine, org=p.org_a, account_id=box1,
                               subject=f"{BR1} only", days=7)
    for i in range(2):
        ids[f"two_{i}"] = _insert(p.admin_engine, org=p.org_a, account_id=box2,
                                  subject=f"{WORD} two {i}", days=i + 1)
    ids["b_0"] = _insert(p.admin_engine, org=p.org_b, account_id=box_b,
                         subject=f"{WORD} org b", days=1)
    with p.admin_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
        # The trigger of 314 fires on a change of the subject, the body or the
        # sender only, so this row keeps a NULL vector: the backfill's case.
        c.execute(text("UPDATE email_messages SET fts = NULL WHERE id = CAST(:i AS uuid)"),
                  {"i": ids["one_null"]})
        # Filler with no match, so the planner meets a mailbox of some size.
        c.execute(text(
            "INSERT INTO email_messages (account_id, provider_message_id, thread_id, "
            "folder, from_address, to_addresses, subject, body_text, received_at, "
            "is_read, organization_id) SELECT CAST(:a AS uuid), 'fill-' || g || :t, "
            "'tf-' || g, 'inbox', '{\"email\": \"f@fs5b.test\"}'::jsonb, '[]'::jsonb, "
            "'filler ' || g, 'nothing to see', now() - make_interval(hours => g), "
            "false, CAST(:o AS uuid) FROM generate_series(1, 3000) g"),
            {"a": box1, "t": TAG, "o": p.org_a})
    with p.admin_engine.connect() as c:
        c.execution_options(isolation_level="AUTOCOMMIT").execute(
            text("ANALYZE email_messages"))
    yield ids
    _purge(p.admin_engine, f"fs5b-%-{TAG}@fs5b.test")


def _user(p, email: str, org: str) -> UserContext:
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=org)


def _flag(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setattr(get_settings(), "mail_search_index_orgs", value, raising=False)


def _order(out: dict[str, Any]) -> list[str]:
    return [str(e["id"]) for e in out["emails"]]


def _call(c, accounts: list[str], words: str, limit: int = 100) -> list[str]:
    return [str(r[0]) for r in c.execute(text(
        "SELECT id FROM email_search_ids(CAST(:a AS uuid[]), "
        "websearch_to_tsquery('english', :q), :n)"),
        {"a": accounts, "q": words, "n": limit})]


# ── The tenant and the grant ─────────────────────────────────────────────────


class TestTheTenant:
    def test_org_b_gets_no_row_of_org_a(self, promoted, app_engine, world):  # noqa: F811
        _assert_non_priv(app_engine)
        p, w = promoted, world
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_b})
            assert _call(c, [w["box1"], w["box2"]], WORD) == []
            # Its own mailbox still answers, so the call itself works.
            assert _call(c, [w["box_b"]], WORD) == [w["b_0"]]
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            got = set(_call(c, [w["box1"], w["box2"], w["box_b"]], WORD))
        assert w["b_0"] not in got
        assert {w["one_0"], w["two_0"], w["one_null"]} <= got

    def test_no_tenant_gets_no_row(self, promoted, app_engine, world):  # noqa: F811
        w = world
        accounts = [w["box1"], w["box2"], w["box_b"]]
        with app_engine.begin() as c:
            assert _call(c, accounts, WORD) == [], "NULL tenant"
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', '', true)"))
            assert _call(c, accounts, WORD) == [], "empty tenant"

    def test_public_and_a_new_role_have_no_execute(self, promoted, world):  # noqa: F811
        p = promoted
        probe = f"fs5b_probe_{TAG}"
        with p.admin_engine.connect() as c:
            c = c.execution_options(isolation_level="AUTOCOMMIT")
            acl = c.execute(text(
                "SELECT COALESCE(proacl::text[], '{}') FROM pg_proc "
                "WHERE oid = CAST(:s AS regprocedure)"), {"s": _SIG}).scalar_one()
            assert acl and not any(a.startswith("=") for a in acl), acl
            assert any(a.startswith(f"{_APP_ROLE}=X/") for a in acl), acl
            c.execute(text(f"CREATE ROLE {probe} NOLOGIN"))
            try:
                assert c.execute(text(
                    "SELECT has_function_privilege(:r, :s, 'EXECUTE')"),
                    {"r": probe, "s": _SIG}).scalar_one() is False
            finally:
                c.execute(text(f"DROP ROLE {probe}"))

    def test_the_call_clamps_the_limit(self, promoted, app_engine, world):  # noqa: F811
        p, w = promoted, world
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            assert len(_call(c, [w["box1"]], WORD, limit=1)) == 1
            assert len(_call(c, [w["box1"]], WORD, limit=0)) == 1, "clamped up to 1"
            assert len(_call(c, [w["box1"]], WORD, limit=10**6)) == 6, "clamped to 1000"


# ── The member ───────────────────────────────────────────────────────────────


class _Spy:
    """A session that records each statement and passes it on."""

    def __init__(self, db: Any) -> None:
        self.db, self.calls = db, []

    def __getattr__(self, name: str) -> Any:
        return getattr(self.db, name)

    async def execute(self, stmt, params=None):
        self.calls.append((str(stmt), dict(params or {})))
        return await self.db.execute(stmt, params)


class TestTheMember:
    async def test_member_two_never_reads_member_ones_mail(
        self, promoted, app_engine, world, monkeypatch,  # noqa: F811
    ):
        p, w = promoted, world
        _flag(monkeypatch, "*")
        me = _user(p, OWNER_2, p.org_a)
        async with _as_member(p, p.org_a):
            mine = await messages_mod.list_messages(user=me, **_LIST)
            named = await messages_mod.list_messages(
                user=me, **{**_LIST, "account_id": w["box1"]})
            found = await search_mod.search_messages(user=me, **_SEARCH)
        assert set(_order(mine)) == {w["two_0"], w["two_1"]}
        assert named["emails"] == [] and named["total"] == 0
        assert set(_order(found)) == {w["two_0"], w["two_1"]}

    async def test_the_function_never_gets_member_ones_mailbox(
        self, promoted, app_engine, world, monkeypatch,  # noqa: F811
    ):
        p, w = promoted, world
        async with _as_member(p, p.org_a), messages_mod._tenant_session() as db:
            spy = _Spy(db)
            got = await fts_index.candidate_ids(
                spy, uid=OWNER_2, account_id=w["box1"], pooled_only=True,
                tsquery_sql="websearch_to_tsquery('english', :query)",
                params={"query": WORD})
            every = await fts_index.candidate_ids(
                spy, uid=OWNER_2, account_id=None, pooled_only=True,
                tsquery_sql="websearch_to_tsquery('english', :query)",
                params={"query": WORD})
        assert got == []
        assert set(every) == {w["two_0"], w["two_1"]}
        sent = [prm.get("fts_accounts") for sql, prm in spy.calls
                if "email_search_ids" in sql]
        assert sent == [[w["box2"]]], sent


# ── The answers ──────────────────────────────────────────────────────────────


async def _both(p, monkeypatch, read):
    _flag(monkeypatch, "")
    async with _as_member(p, p.org_a):
        old = await read()
    _flag(monkeypatch, "*")
    async with _as_member(p, p.org_a):
        new = await read()
    return old, new


class TestTheAnswers:
    async def test_the_function_equals_the_old_scan(
        self, promoted, app_engine, world,  # noqa: F811
    ):
        p, w = promoted, world
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            for words in (WORD, f"{WORD} one", f"{WORD} -junk", f'"{WORD} null"'):
                old = {str(r[0]) for r in c.execute(text(
                    "SELECT em.id FROM email_messages em "
                    "WHERE em.account_id = ANY(CAST(:a AS uuid[])) "
                    f"AND {search_mod._FTS_MATCH} @@ websearch_to_tsquery('english', :q)"),
                    {"a": [w["box1"], w["box2"]], "q": words})}
                new = set(_call(c, [w["box1"], w["box2"]], words))
                assert old and new == old, words
        assert w["one_null"] in new, "the NULL vector row matches through the second branch"

    @pytest.mark.parametrize("kw", [
        {},
        {"account_id": "box1"},
        {"folder": "INBOX"},
        {"page_size": 2, "page": 2},
        {"received_after": "days:10"},
        {"query": f"{WORD} null"},
        {"newest_first_budget_ms": 12000},
        {"from_email": "sender@fs5b", "near_sender": True},
        {"collapse": True},
        {"sort": "importance"},
        {"thread_id": "thread:one_1"},
    ])
    async def test_the_list_gives_the_old_answer(
        self, promoted, app_engine, world, monkeypatch, kw,  # noqa: F811
    ):
        p, w = promoted, world
        monkeypatch.setattr(get_settings(), "mail_search_windows_orgs", "*", raising=False)
        args = {**_LIST, **kw}
        if args["account_id"] == "box1":
            args["account_id"] = w["box1"]
        if str(args["received_after"]).startswith("days:"):
            args["received_after"] = (datetime.now(UTC) - timedelta(days=10)).isoformat()
        if str(args["thread_id"]).startswith("thread:"):
            # A thread load with no mailbox keeps the owner scope only.
            with p.admin_engine.connect() as c:
                args["thread_id"] = c.execute(text(
                    "SELECT thread_id FROM email_messages WHERE id = CAST(:i AS uuid)"),
                    {"i": w[args["thread_id"].split(":", 1)[1]]}).scalar_one()
        me = _user(p, OWNER_1, p.org_a)

        async def read():
            return await messages_mod.list_messages(user=me, **args)

        old, new = await _both(p, monkeypatch, read)
        assert _order(new) == _order(old), kw
        assert new["total"] == old["total"], kw
        assert "total_exact" not in new, "the index path is exact, with no windows"
        assert w["one_junk"] not in _order(new)

    @pytest.mark.parametrize("kw", [
        {},
        {"q": f"{PFX} {INV}"},
        {"q": f"{BR1} {BR2}"},
        {"account_id": "box1", "with_total": False, "broaden": False},
        {"page_size": 2, "page": 2},
        {"received_before": "days:4"},
        {"newest_first_budget_ms": 12000},
    ])
    async def test_the_search_gives_the_old_answer(
        self, promoted, app_engine, world, monkeypatch, kw,  # noqa: F811
    ):
        p, w = promoted, world
        monkeypatch.setattr(get_settings(), "mail_search_windows_orgs", "*", raising=False)
        args = {**_SEARCH, **kw}
        if args["account_id"] == "box1":
            args["account_id"] = w["box1"]
        if str(args["received_before"]).startswith("days:"):
            args["received_before"] = (datetime.now(UTC) - timedelta(days=4)).isoformat()
        me = _user(p, OWNER_1, p.org_a)

        async def read():
            return await search_mod.search_messages(user=me, **args)

        old, new = await _both(p, monkeypatch, read)
        assert _order(new) == _order(old), kw
        assert new["total"] == old["total"] and new["broadened"] == old["broadened"], kw
        assert [e["rank"] for e in new["emails"]] == [e["rank"] for e in old["emails"]]
        if kw.get("q") == f"{PFX} {INV}":
            assert _order(new) == [w["one_prefix"]]
        if kw.get("q") == f"{BR1} {BR2}":
            assert _order(new) == [w["one_broad"]] and new["broadened"] is True

    async def test_a_list_that_reaches_the_cap_takes_the_old_read(
        self, promoted, app_engine, world, monkeypatch,  # noqa: F811
    ):
        p = promoted
        monkeypatch.setattr(fts_index, "INDEX_CAP", 2)
        me = _user(p, OWNER_1, p.org_a)

        async def read():
            return await messages_mod.list_messages(user=me, **_LIST)

        old, new = await _both(p, monkeypatch, read)
        assert len(_order(old)) > 2
        assert _order(new) == _order(old) and new["total"] == old["total"]

    async def test_a_call_that_fails_takes_the_old_read(
        self, promoted, app_engine, world, monkeypatch,  # noqa: F811
    ):
        from gateway.routes.email import core

        p = promoted
        me = _user(p, OWNER_1, p.org_a)
        failed: list[dict[str, Any]] = []

        class _Log:
            def warning(self, event: str, **kw: Any) -> None:
                if event == "email.fts_index_failed":
                    failed.append(kw)

            def __getattr__(self, name: str) -> Any:
                return lambda *a, **k: None

        with p.admin_engine.begin() as c:
            c.execute(text(f"REVOKE EXECUTE ON FUNCTION {_SIG} FROM {_APP_ROLE}"))
        try:
            async def read():
                return await search_mod.search_messages(user=me, **_SEARCH)

            monkeypatch.setattr(core, "_log", _Log())
            old, new = await _both(p, monkeypatch, read)
        finally:
            with p.admin_engine.begin() as c:
                c.execute(text(f"GRANT EXECUTE ON FUNCTION {_SIG} TO {_APP_ROLE}"))
        assert _order(new) == _order(old) and new["total"] == old["total"]
        # The real driver path names the SQLSTATE: 42501 is "no EXECUTE".
        assert failed and {f["sqlstate"] for f in failed} == {"42501"}, failed

    async def test_the_flag_off_never_calls_the_index_path(
        self, promoted, app_engine, world, monkeypatch,  # noqa: F811
    ):
        p = promoted
        _flag(monkeypatch, "")

        async def refuse(*a, **k):
            raise AssertionError("the flag is off: no index call")

        monkeypatch.setattr(fts_index, "candidate_ids", refuse)
        me = _user(p, OWNER_1, p.org_a)
        async with _as_member(p, p.org_a):
            got = await messages_mod.list_messages(user=me, **_LIST)
            found = await search_mod.search_messages(user=me, **_SEARCH)
        assert got["emails"] and found["emails"]


# ── The plan ─────────────────────────────────────────────────────────────────


def _nested_plans(admin, org: str, accounts: list[str], words: str, *, generic: bool) -> str:
    """The plan of the function's own statement, from auto_explain."""
    notices: list[str] = []
    with admin.connect() as c:
        raw = c.connection.dbapi_connection
        raw.add_notice_handler(lambda d: notices.append(d.message_primary or ""))
        for stmt in ("LOAD 'auto_explain'",
                     "SET auto_explain.log_min_duration = 0",
                     "SET auto_explain.log_nested_statements = on",
                     "SET auto_explain.log_level = 'notice'"):
            c.execute(text(stmt))
        if generic:
            c.execute(text("SET plan_cache_mode = force_generic_plan"))
        c.execute(text("SELECT set_config('app.tenant_id', :o, false)"), {"o": org})
        c.execute(text(
            "SELECT * FROM email_search_ids(CAST(:a AS uuid[]), "
            "websearch_to_tsquery('english', :q), 100)"), {"a": accounts, "q": words})
        c.rollback()
    return "\n".join(n for n in notices if "email_messages" in n)


class TestThePlan:
    @pytest.mark.parametrize("generic", [False, True])
    def test_the_function_reads_the_gin_index(self, promoted, world, generic):  # noqa: F811
        p, w = promoted, world
        with p.admin_engine.connect() as c:
            su, free = c.execute(text(
                "SELECT r.rolsuper, r.rolsuper OR r.rolbypassrls FROM pg_proc f "
                "JOIN pg_roles r ON r.oid = f.proowner "
                "WHERE f.oid = CAST(:s AS regprocedure)"), {"s": _SIG}).one()
        if not free:
            pytest.skip("RLS binds the owner of the function (the Cloud SQL case): "
                        "the rows stay correct and no index serves @@ (D264)")
        if not su:
            pytest.skip("auto_explain needs a superuser to LOAD it")
        plan = _nested_plans(p.admin_engine, p.org_a, [w["box1"], w["box2"]], WORD,
                             generic=generic)
        lines = plan.splitlines()
        at = [i for i, ln in enumerate(lines) if "on idx_email_messages_account_fts" in ln]
        assert at, plan
        # The GIN index takes the keyword AND the mailbox: `account_id = ANY
        # (...)`, or `account_id = ea.id` when the planner drives the scan
        # from the tenant's mailboxes. Both are index conditions.
        cond = lines[at[0] + 1]
        assert "Index Cond" in cond and "@@" in cond and "account_id =" in cond, plan
        # The NULL-vector branch reads the small partial index, not the mailbox.
        assert "idx_email_messages_fts_todo" in plan, plan
        if generic:
            assert re.search(r"\$\d", plan), "the generic plan holds parameters: " + plan

    def test_the_app_role_reads_the_page_by_its_key(self, promoted, app_engine, world):  # noqa: F811
        p, w = promoted, world
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": p.org_a})
            c.execute(text("SET LOCAL enable_seqscan = off"))
            plan = "\n".join(r[0] for r in c.execute(text(
                "EXPLAIN SELECT em.id FROM email_messages em "
                "JOIN email_accounts ea ON em.account_id = ea.id "
                "WHERE ea.user_id = :u "
                f"AND {search_mod._FTS_MATCH} @@ websearch_to_tsquery('english', :q) "
                f"AND {fts_index.IDS_CLAUSE} "
                "ORDER BY em.received_at DESC NULLS LAST, em.id DESC LIMIT 50"),
                {"u": OWNER_1, "q": WORD, "fts_ids": [w["one_0"], w["one_1"]]}))
        assert "email_messages_pkey" in plan, plan
        cond = [ln for ln in plan.splitlines() if "Index Cond" in ln]
        assert any("id = ANY" in ln for ln in cond), plan
        assert not any("@@" in ln for ln in cond), "@@ is not leakproof: " + plan
