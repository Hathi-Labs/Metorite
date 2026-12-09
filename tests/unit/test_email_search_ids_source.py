"""FS-5b (Metorite task 5873, D264): the source fence of the ONE SECURITY
DEFINER function that applies the tenant predicate itself, and of its callers.

``docs/rls_and_indexes.md`` forbids a SECURITY DEFINER function that applies
the tenant predicate itself, because that is a second tenant seam (D15, R5).
The owner allowed one, ``email_search_ids``, for the keyword search of mail
only (task 5832 Q1). This file holds its limits in the migration text:

* the signature names no org and no tenant;
* the tenant comes from ``app.tenant_id`` only, in the NULLIF form;
* SECURITY DEFINER with a fixed ``search_path``, and each table qualified;
* ``REVOKE ... FROM PUBLIC``, and EXECUTE to ``acb_app`` only;
* the clamp of ``p_limit`` is ``fts_index.INDEX_CAP``;
* the NULL-vector branch uses ``search._FTS_VECTOR``, byte for byte;
* it is the ONLY SECURITY DEFINER function in ``infra/postgres`` whose body
  reads ``email_messages`` (every file, numbered or not);
* the index file: no BEGIN, CONCURRENTLY, the ``rls-index-ok`` note, the
  drop of an INVALID leftover, and a number after the function file.

And the callers, with a recording double of the session:

* flag off: no statement of the index path runs, and ``candidate_ids`` is
  never called;
* flag on: the page SQL ends with ``em.id = ANY(:fts_ids)``, and a chat read
  runs no FS-2 window;
* flag on with a cut list: the statements of the flag off, plus the two
  statements of the index path.

Hermetic: it reads files and calls the routes with a double. The R8 half is
``tests/unit/test_email_search_ids_r8.py``.

⚠️ **Advisory, not fenced (R7):** a function that ``EXECUTE format(...)``
builds from pieces is out of reach of a text scan.
"""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from gateway.routes import email as m
from gateway.routes.email.core import _owned_accounts_sql
from gateway.routes.email.transport import fts_index
from gateway.routes.email.transport import search as search_mod

from tests.unit._email_fakes import bind_db

_ROOT = Path(__file__).resolve().parents[2]
_PG = _ROOT / "infra" / "postgres"

_INDEX_GLOB = "[0-9]*_email_messages_account_fts_gin.sql"

#: One function definition: name, arguments, text before the body, the
#: dollar-quoted body, and the text after it up to the semicolon. The form of
#: ``test_definer_lookups.py``.
_FUNCTION = re.compile(
    r"CREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\s+(?:public\.)?([a-z_][a-z0-9_]*)\s*"
    r"\((.*?)\)(.*?)\$([a-z_]*)\$(.*?)\$\4\$(.*?);",
    re.IGNORECASE | re.DOTALL,
)
_DEFINER = re.compile(r"\bSECURITY\s+DEFINER\b", re.I)
_TENANT_WORDS = re.compile(r"org|tenant", re.I)

ACCOUNT = "a0000000-0000-4000-8000-000000000001"
ORG = "0b000000-0000-4000-8000-0000000000aa"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def _strip_comments(sql: str) -> str:
    sql = re.sub(r"/\*.*?\*/", " ", sql, flags=re.S)
    return re.sub(r"--[^\n]*", " ", sql)


def _numbered() -> list[Path]:
    return sorted(_PG.glob("[0-9]*_*.sql"), key=lambda p: int(p.name.split("_")[0]))


def _function_file() -> Path:
    hits = [p for p in _numbered() if "FUNCTION public.email_search_ids" in _read(p)]
    assert len(hits) == 1, f"want one migration that defines email_search_ids: {hits}"
    return hits[0]


def _index_file() -> Path:
    hits = sorted(_PG.glob(_INDEX_GLOB))
    assert len(hits) == 1, f"want one {_INDEX_GLOB}: {hits}"
    return hits[0]


def _definition() -> re.Match[str]:
    defs = [d for d in _FUNCTION.finditer(_strip_comments(_read(_function_file())))
            if d.group(1).lower() == "email_search_ids"]
    assert len(defs) == 1, "want one CREATE FUNCTION email_search_ids"
    return defs[0]


def _flat(sql: str) -> str:
    return " ".join(sql.split())


def definers_that_read_email_messages(sql: str) -> set[str]:
    """The name of each SECURITY DEFINER function in *sql* whose body names
    ``email_messages``."""
    return {d.group(1).lower() for d in _FUNCTION.finditer(_strip_comments(sql))
            if _DEFINER.search(d.group(3) + " " + d.group(6))
            and re.search(r"\bemail_messages\b", d.group(5))}


# ── The scanner itself ──────────────────────────────────────────────────────


@pytest.mark.parametrize(("sql", "want"), [
    ("CREATE FUNCTION public.f() RETURNS int LANGUAGE sql SECURITY DEFINER "
     "AS $$ SELECT count(*) FROM public.email_messages $$;", {"f"}),
    ("CREATE OR REPLACE FUNCTION g(p uuid) RETURNS int LANGUAGE plpgsql "
     "AS $b$ BEGIN RETURN (SELECT 1 FROM email_messages); END $b$ "
     "SECURITY DEFINER;", {"g"}),
    ("CREATE FUNCTION h() RETURNS int LANGUAGE sql STABLE "
     "AS $$ SELECT count(*) FROM email_messages $$;", set()),
    ("CREATE FUNCTION i() RETURNS int LANGUAGE sql SECURITY DEFINER "
     "AS $$ SELECT count(*) FROM email_messages_archive $$;", set()),
    ("-- CREATE FUNCTION j() RETURNS int SECURITY DEFINER AS $$ "
     "SELECT 1 FROM email_messages $$;\nSELECT 1;", set()),
])
def test_the_scanner_finds_a_definer_that_reads_email_messages(sql: str, want: set) -> None:
    assert definers_that_read_email_messages(sql) == want


def test_it_is_the_only_definer_that_reads_email_messages() -> None:
    """Every ``.sql`` file under ``infra/postgres``, numbered or not."""
    found: dict[str, set[str]] = {}
    for path in sorted(_PG.rglob("*.sql")):
        for name in definers_that_read_email_messages(_read(path)):
            found.setdefault(name, set()).add(path.name)
    assert set(found) == {"email_search_ids"}, (
        "D264 allows ONE SECURITY DEFINER function that reads email_messages. "
        "Another one needs a new owner decision (docs/rls_and_indexes.md): "
        + str(found))


# ── The function ────────────────────────────────────────────────────────────


def test_the_signature_names_no_org_and_no_tenant() -> None:
    args = _definition().group(2)
    names = [a.strip().split()[0] for a in args.split(",") if a.strip()]
    assert names == ["p_account_ids", "p_query", "p_limit",
                     "p_received_after", "p_received_before"], names
    assert not [n for n in names if _TENANT_WORDS.search(n)], names
    assert "p_query           tsquery" in args or re.search(r"p_query\s+tsquery", args)


def test_the_tenant_comes_from_the_guc_only() -> None:
    body = _flat(_definition().group(5))
    assert ("v_tenant uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;"
            in body), body
    # Both branches bind the row and its mailbox to the tenant.
    assert body.count("em.organization_id = v_tenant") == 2
    assert body.count("ea.organization_id = v_tenant") == 2
    assert "IF v_tenant IS NULL" in body
    # No other source of a tenant.
    assert body.count("current_setting(") == 1


def test_it_is_a_definer_with_a_fixed_search_path() -> None:
    d = _definition()
    attrs = _flat(d.group(3) + " " + d.group(6))
    assert _DEFINER.search(attrs)
    assert "SET search_path = pg_catalog, pg_temp" in attrs
    assert "LANGUAGE plpgsql" in attrs and "STABLE" in attrs
    body = d.group(5)
    # Each table is qualified: the search path holds no `public`.
    bare = re.findall(r"\b(?:FROM|JOIN)\s+(?!public\.)([a-z_]+)\b", body, re.I)
    assert bare == [], bare


def test_public_has_no_execute() -> None:
    sql = _flat(_strip_comments(_read(_function_file())))
    sig = "public.email_search_ids( uuid[], tsquery, integer, timestamptz, timestamptz)"
    assert f"REVOKE ALL ON FUNCTION {sig} FROM PUBLIC;" in sql, sql
    assert f"GRANT EXECUTE ON FUNCTION {sig} TO acb_app;" in sql
    grants = re.findall(r"GRANT\s+EXECUTE\s+ON\s+FUNCTION[^;]*TO\s+(\w+)", sql, re.I)
    assert grants == ["acb_app"], grants
    for role in ("anon", "authenticated", "service_role"):
        assert f"'{role}'" in sql


def test_the_clamp_is_the_cap_of_the_caller() -> None:
    body = _flat(_definition().group(5))
    assert (f"LEAST(GREATEST(COALESCE(p_limit, 1), 1), {fts_index.INDEX_CAP})"
            in body), body
    assert "LIMIT v_limit" in body


def test_the_null_vector_branch_uses_the_expression_of_the_trigger() -> None:
    body = _definition().group(5)
    assert body.count(search_mod._FTS_VECTOR) == 1, (
        "the second branch must match a row with a NULL fts by "
        "transport/search.py::_FTS_VECTOR, byte for byte")
    assert "em.fts IS NULL" in body


def test_the_function_returns_ids_with_no_order_and_no_rank() -> None:
    """Fix round 1 of PR 4186. The one caller reads the ids only, and drops a
    list that reaches the cap. A sort or a rank before the LIMIT would read
    every match of a common word, so the LIMIT must stop the scan."""
    d = _definition()
    assert re.search(r"RETURNS\s+TABLE\s*\(\s*id\s+uuid\s*\)", d.group(3), re.I), d.group(3)
    body = _flat(d.group(5))
    assert "ORDER BY" not in body.upper(), body
    assert "ts_rank" not in body, body
    assert body.rstrip().endswith(") hit LIMIT v_limit; END"), body
    # The caller reads the id column only.
    assert fts_index._CALL_SQL.startswith("SELECT id FROM email_search_ids(")


def test_the_function_file_is_one_transaction() -> None:
    sql = _strip_comments(_read(_function_file()))
    statements = [_flat(s) for s in sql.split(";") if s.strip()]
    assert statements[0] == "BEGIN"
    assert statements[1] == "CREATE EXTENSION IF NOT EXISTS btree_gin"
    # The first version returned (id, rank, received_at). CREATE OR REPLACE
    # cannot change the result type, so the file drops that signature first,
    # inside the same transaction as the CREATE and the grants.
    assert statements[2] == ("DROP FUNCTION IF EXISTS public.email_search_ids( "
                             "uuid[], tsquery, integer, timestamptz, timestamptz)")
    assert statements[3].startswith("CREATE OR REPLACE FUNCTION public.email_search_ids(")
    assert statements[-1] == "COMMIT"
    assert "CONCURRENTLY" not in sql


# ── The index file ──────────────────────────────────────────────────────────


def test_the_index_file_builds_two_indexes_concurrently() -> None:
    raw = _read(_index_file())
    sql = _strip_comments(raw)
    # CONCURRENTLY cannot run inside a transaction block. The BEGIN of the
    # plpgsql body of the DO block opens none, so the scan skips that body.
    outside = re.sub(r"\$(\w*)\$.*?\$\1\$", " ", sql, flags=re.S)
    assert not re.search(r"\b(BEGIN|COMMIT|START\s+TRANSACTION)\b", outside, re.I)
    flat = _flat(sql)
    assert ("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_messages_account_fts "
            "ON email_messages USING gin (account_id, fts);") in flat
    assert ("CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_email_messages_fts_todo "
            "ON email_messages (account_id) WHERE fts IS NULL;") in flat
    assert flat.index("SET lock_timeout = '10min';") < flat.index("CREATE INDEX")
    assert flat.rstrip().endswith("RESET lock_timeout;")
    # A failed CONCURRENTLY build leaves an INVALID index. The DO block drops it.
    assert "NOT i.indisvalid" in flat and "'idx_email_messages_account_fts'" in flat
    assert re.search(r"^--\s*rls-index-ok:\s*\S+(\s+\S+){3,}", raw, re.M)


def test_the_index_file_runs_after_the_function_file() -> None:
    n_index = int(_index_file().name.split("_")[0])
    n_fn = int(_function_file().name.split("_")[0])
    fts_col = next(_PG.glob("[0-9]*_email_messages_fts_column.sql"))
    dropped = next(_PG.glob("[0-9]*_email_messages_drop_fts_gin.sql"))
    assert n_index > n_fn > max(int(fts_col.name.split("_")[0]),
                                int(dropped.name.split("_")[0]))


# ── The flag ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "org", "want"), [
    ("", ORG, False),
    ("*", ORG, True),
    (f"x, {ORG.upper()}", ORG, True),
    ("other", ORG, False),
    ("*", None, False),
    ("*", "", False),
])
def test_index_allowed(monkeypatch, raw: str, org: str | None, want: bool) -> None:
    monkeypatch.setattr(fts_index.get_settings(), "mail_search_index_orgs", raw,
                        raising=False)
    assert fts_index.index_allowed(org) is want


def test_the_flag_is_registered() -> None:
    from acb_common.env_guard import PLATFORM_ENV_NAMES
    from acb_common.flag_registry import FlagRegistry

    assert FlagRegistry.model_fields["mail_search_index_orgs"].default == ""
    assert "MAIL_SEARCH_INDEX_ORGS" in PLATFORM_ENV_NAMES


# ── One caller, one reader ──────────────────────────────────────────────────

#: The code trees that run in production. Tests are out of scope.
_CODE_ROOTS = ("apps", "packages", "scripts")
_FTS_INDEX = "apps/services/gateway/gateway/routes/email/transport/fts_index.py"
_FLAG_REGISTRY = "packages/acb_common/acb_common/flag_registry.py"


def _code_files_that_name(needle: str) -> set[str]:
    """The code files whose text matches the regex *needle*."""
    pattern = re.compile(needle)
    found: set[str] = set()
    for root in _CODE_ROOTS:
        for path in (_ROOT / root).rglob("*.py"):
            if ".venv" in path.parts or "node_modules" in path.parts:
                continue
            try:
                body = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            if pattern.search(body):
                found.add(path.relative_to(_ROOT).as_posix())
    return found


def test_fts_index_is_the_one_caller_of_the_function() -> None:
    """The member check of a keyword read lives in the caller: the mailboxes
    come from the mailbox seam. A second caller could give the function a
    mailbox id from a request, so it needs a review of its own."""
    assert _code_files_that_name(r"\bemail_search_ids\s*\(") == {_FTS_INDEX}


def test_index_allowed_is_the_one_reader_of_the_flag() -> None:
    # The settings attribute: the name that a reader must write.
    assert _code_files_that_name(r"\bmail_search_index_orgs\b") == {
        _FTS_INDEX, _FLAG_REGISTRY}


# ── The callers, with a recording double ────────────────────────────────────


class _Savepoint:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Db:
    """Records each statement. The index call gives *ids*, the mailbox read
    gives one mailbox, and every other read gives no row."""

    def __init__(self, ids: list[str] | None = None) -> None:
        self.ids = ids or []
        self.captured: list[tuple[str, dict[str, Any]]] = []

    def begin_nested(self):
        return _Savepoint()

    async def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        self.captured.append((sql, dict(params or {})))
        r = MagicMock()
        r.scalar.return_value = 0 if "COUNT" in sql else "0"
        r.fetchone.return_value = None
        r.first.return_value = None
        if "FROM email_search_ids(" in sql:
            r.fetchall.return_value = [(i,) for i in self.ids]
        elif sql.startswith("SELECT id FROM email_accounts"):
            r.fetchall.return_value = [(ACCOUNT,)]
        else:
            r.fetchall.return_value = []
        return r


_USER = SimpleNamespace(email="u@example.com", organization_id=ORG)
_LIST = dict(
    account_id=ACCOUNT, folder="all", label=None, uncategorized=False,
    query="injector blades", thread_id=None, received_after=None,
    received_before=None, is_read=None, is_starred=None, has_attachments=None,
    importance=None, from_email=None, to_addr=None, attachment_name=None,
    sender_category=None, sort="newest", collapse=False, unanswered=False,
    page=1, page_size=15, newest_first_budget_ms=12000,
)
_SEARCH = dict(
    q="aroh invoice", account_id=None, folder="all", label=None, labels=None,
    uncategorized=False, from_addr=None, to_addr=None, received_after=None,
    received_before=None, is_read=None, is_starred=None, has_attachments=None,
    sender_category=None, attachment_name=None, importance=None, hybrid=False,
    light=True, page=1, page_size=10, broaden=True, with_total=True,
    newest_first_budget_ms=12000,
)


def _flags(monkeypatch, index: str) -> None:
    s = fts_index.get_settings()
    monkeypatch.setattr(s, "mail_search_index_orgs", index, raising=False)
    monkeypatch.setattr(s, "mail_search_windows_orgs", "*", raising=False)


async def _list(db: _Db, **kw) -> dict[str, Any]:
    with patch.object(m.transport.messages, "_tenant_session", bind_db(db)):
        return await m.list_messages(**{**_LIST, **kw, "user": _USER})


async def _search(db: _Db, **kw) -> dict[str, Any]:
    with patch.object(search_mod, "_tenant_session", bind_db(db)):
        return await search_mod.search_messages(**{**_SEARCH, **kw, "user": _USER})


def _index_statements(captured, uid: str = "u@example.com") -> list[str]:
    scope: dict[str, Any] = {"uid": uid}
    owned = {" ".join(_owned_accounts_sql(a, scope, pooled_only=p, level="read").split())
             for a in (ACCOUNT, None) for p in (True, False)}
    return [s for s, _ in captured if "email_search_ids(" in s or s in owned]


@pytest.mark.parametrize("call", [_list, _search])
async def test_the_flag_off_runs_no_statement_of_the_index_path(monkeypatch, call) -> None:
    _flags(monkeypatch, "")

    async def refuse(*a, **k):
        raise AssertionError("the flag is off: no index call")

    monkeypatch.setattr(fts_index, "candidate_ids", refuse)
    db = _Db()
    await call(db)
    assert db.captured
    assert not any("email_search_ids" in s or "fts_ids" in s or "fts_ids" in p
                   for s, p in db.captured)


async def test_the_list_with_ids_adds_one_clause_and_runs_no_window(monkeypatch) -> None:
    _flags(monkeypatch, "*")
    db = _Db(ids=["e0000000-0000-4000-8000-000000000001"])
    resp = await _list(db)
    pages = [s for s, _ in db.captured if "LIMIT :limit OFFSET :offset" in s]
    assert len(pages) == 1, "one page, no window"
    assert f"AND {fts_index.IDS_CLAUSE} ORDER BY" in pages[0], pages[0]
    assert not any("statement_timeout" in s for s, _ in db.captured)
    assert "total_exact" not in resp
    call = [p for s, p in db.captured if "email_search_ids(" in s]
    assert len(call) == 1 and call[0]["fts_accounts"] == [ACCOUNT]
    assert call[0]["fts_cap"] == fts_index.INDEX_CAP
    assert "websearch_to_tsquery('english', :query)" in _index_statements(db.captured)[-1]


async def test_the_search_with_ids_gives_its_own_match_to_the_function(monkeypatch) -> None:
    _flags(monkeypatch, "*")
    db = _Db(ids=[])
    resp = await _search(db)
    calls = [s for s in _index_statements(db.captured) if "email_search_ids(" in s]
    # Attempt 0 gives the websearch OR the prefix form; the broadened retry
    # gives the OR of prefixes.
    assert len(calls) == 2, calls
    assert "(websearch_to_tsquery('english', :q) || to_tsquery('english', :pand))" in calls[0]
    assert "to_tsquery('english', :por)" in calls[1]
    assert resp["broadened"] is True
    assert "total_exact" not in resp


@pytest.mark.parametrize("call", [_list, _search])
async def test_a_cut_list_runs_the_statements_of_the_flag_off(monkeypatch, call) -> None:
    _flags(monkeypatch, "")
    off = _Db()
    await call(off)
    _flags(monkeypatch, "*")
    cut = _Db(ids=[f"e0000000-0000-4000-8000-{i:012d}" for i in range(fts_index.INDEX_CAP)])
    await call(cut)
    index = _index_statements(cut.captured)
    assert index, "the flag on runs the index path"
    rest = [(s, p) for s, p in cut.captured if s not in index]
    clock = {"w_lo", "w_hi", "ms"}

    def norm(rows):
        return [(s, {k: v for k, v in p.items() if k not in clock}) for s, p in rows]

    assert norm(rest) == norm(off.captured)


async def test_a_hybrid_search_never_takes_the_index_path(monkeypatch) -> None:
    _flags(monkeypatch, "*")

    async def no_embed(_q):
        return None

    db = _Db(ids=["e0000000-0000-4000-8000-000000000001"])
    with patch("email_ingestion.email_embeddings.embed_query", no_embed):
        await _search(db, hybrid=True)
    assert _index_statements(db.captured) == []


# ── The failure log names the SQLSTATE (fix round 1 of PR 4186) ─────────────


class _Orig(Exception):
    """A driver error with a SQLSTATE, as psycopg and the asyncpg adapter
    give it."""

    def __init__(self, code: str) -> None:
        super().__init__(f"driver error {code}")
        self.sqlstate = code


class _FailingDb(_Db):
    """The mailbox read works. The call of the function raises *exc*."""

    def __init__(self, exc: BaseException) -> None:
        super().__init__()
        self.exc = exc

    async def execute(self, stmt, params=None):
        if "email_search_ids(" in str(stmt):
            raise self.exc
        return await super().execute(stmt, params)


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, str, dict[str, Any]]] = []

    def warning(self, event: str, **kw: Any) -> None:
        self.lines.append(("warning", event, kw))

    def info(self, event: str, **kw: Any) -> None:
        self.lines.append(("info", event, kw))


@pytest.mark.parametrize(("code", "meaning"), [
    ("42501", "no EXECUTE on the function"),
    ("42883", "no such function: 670 not applied"),
    ("57014", "a time limit cancelled the call"),
])
async def test_a_failed_call_logs_its_sqlstate(monkeypatch, code: str, meaning: str) -> None:
    from sqlalchemy.exc import ProgrammingError

    from gateway.routes.email import core

    log = _Log()
    monkeypatch.setattr(core, "_log", log)
    db = _FailingDb(ProgrammingError("SELECT id FROM email_search_ids(...)", {}, _Orig(code)))
    got = await fts_index.candidate_ids(
        db, uid="u@example.com", account_id=None, pooled_only=True,
        tsquery_sql="websearch_to_tsquery('english', :query)", params={"query": "x"})
    assert got is None, "a failed call takes the old read"
    assert log.lines == [("warning", "email.fts_index_failed",
                          {"error": "ProgrammingError", "sqlstate": code})], meaning


def test_sqlstate_of_reads_the_driver_error_only() -> None:
    from sqlalchemy.exc import DBAPIError

    class _Pg(Exception):
        pgcode = "42501"

    assert fts_index.sqlstate_of(DBAPIError("s", {}, _Orig("42883"))) == "42883"
    assert fts_index.sqlstate_of(DBAPIError("s", {}, _Pg())) == "42501"
    assert fts_index.sqlstate_of(RuntimeError("no orig")) is None
    assert fts_index.sqlstate_of(DBAPIError("s", {}, Exception("no code"))) is None
