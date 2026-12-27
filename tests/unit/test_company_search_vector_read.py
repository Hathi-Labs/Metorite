"""Task 6027 — the vector read of company search, with no database.

The R8 file ``test_company_search_vector_read_r8.py`` proves the plan and the
answers on Postgres. This file pins the text and the choices that the plan
depends on:

* (a) The INDEX path orders by the same expression as the index of migration
  733. A different expression gets no index, and the read sorts the whole
  scope.
* (b) Both paths keep the mailbox scope AND the full scope of the search
  (folders, date) inside the CTE, and the outer query applies it again.
* (c) The EXACT path has no ORDER BY inside the CTE, so no index can serve it.
* (d) The settings of the read are LOCAL (``set_config(..., true)``).
* (e) ``MAIL_SEARCH_VECTOR_ORGS`` off: the read sends the SQL of before, and
  no setting.
* (f) A dated search on a large mailbox counts its full scope, so a narrow
  range takes the EXACT path.
* (g) An INDEX scan that gives no row raises ``VectorScanShort``.
* (h) The search tool says which source's read by meaning did not answer
  (``meaning_why``), from a closed list, and only with the mark of FIND-4.
* (i) Each count keeps the mailbox scope, and the session of the counts sets a
  LOCAL statement limit. A statement that Postgres cancels at its limit ends
  as ``TimeoutError``, so company search reads it as ``timed_out``.
"""

from __future__ import annotations

import pathlib
import re
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from gateway.routes.email.transport import search as email_search

from tests.unit._email_fakes import bind_db

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX = "idx_email_embeddings_quantized_hnsw"
ORG = "00000000-0000-4000-8000-000000006027"


def _migration() -> str:
    """The migration that builds the index, found by its content."""
    found = [p for p in sorted((ROOT / "infra" / "postgres").glob("[0-9]*_*.sql"))
             if f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {INDEX}"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def _cte(sql: str) -> str:
    return sql[sql.index("WITH near AS MATERIALIZED (") : sql.index(") SELECT em.id")]


def test_the_index_path_orders_by_the_expression_of_the_index() -> None:
    sql = _migration()
    built = re.search(r"USING hnsw \(\((.+?)\) bit_hamming_ops\)", sql)
    assert built, "the index is an HNSW index over bit_hamming_ops"
    expression = built.group(1)
    assert expression == email_search._QUANTIZED.format(vector="embedding")
    assert f"::bit({email_search.VECTOR_DIM})" in expression
    read = email_search.vector_read_sql("em.x = 1", "SELECT 1", indexed=True)
    assert ("ORDER BY " + email_search._QUANTIZED.format(vector="ee.embedding")
            + " <~> ") in _cte(read)


def test_both_paths_keep_the_whole_scope_inside_the_cte() -> None:
    for indexed in (True, False):
        sql = email_search.vector_read_sql("em.full_scope = 1", "SELECT owned", indexed=indexed)
        cte = _cte(sql)
        assert "JOIN email_messages em ON em.id = ee.message_id" in cte
        assert "WHERE ee.account_id IN (SELECT owned) AND em.full_scope = 1" in cte
        # The outer query reads the mail of the :limit nearest only, and
        # applies the scope again.
        assert "ORDER BY near.dist LIMIT :limit) AS top" in sql
        assert sql.endswith("WHERE em.full_scope = 1 ORDER BY top.dist")


def test_the_exact_path_has_no_order_inside_its_cte() -> None:
    cte = _cte(email_search.vector_read_sql("true", "SELECT 1", indexed=False))
    assert "ORDER BY" not in cte
    assert "LIMIT" not in cte


def test_the_settings_of_the_read_are_local() -> None:
    for sql in (email_search._VECTOR_INDEX_SQL, email_search._VECTOR_LIMIT_SQL):
        calls = re.findall(r"set_config\('([a-z_.]+)', [^)]+\)", sql)
        assert calls and "statement_timeout" in calls
        assert sql.count(", true)") == len(calls)
    assert email_search.VECTOR_EF_SEARCH >= email_search.VECTOR_CANDIDATES


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", ORG, False), ("*", ORG, True), (f"other, {ORG.upper()}", ORG, True),
    ("other", ORG, False), ("*", None, False)])
def test_the_flag_names_the_org(monkeypatch, raw, org, on) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", raw, raising=False)
    assert email_search.vector_read_allowed(org) is on


def test_the_flag_is_off_by_default() -> None:
    from acb_common.settings import Settings

    assert Settings.model_fields["mail_search_vector_orgs"].default == ""


class _Db:
    """A session double: each count gives the next of *counts*, and the read
    gives *rows*. It keeps the text of each statement."""

    def __init__(self, counts: list[int], rows: list[Any],
                 raise_on_count: BaseException | None = None) -> None:
        self.counts, self.rows, self.sql, self.params = list(counts), rows, [], []
        self.embeds = 0
        self.raise_on_count = raise_on_count
        self.execute = AsyncMock(side_effect=self._execute)

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def _execute(self, stmt: Any, params: dict | None = None) -> Any:
        self.sql.append(str(stmt))
        self.params.append(dict(params or {}))
        if self.raise_on_count is not None and "count(*)" in str(stmt):
            raise self.raise_on_count
        result = MagicMock()
        result.scalar.return_value = self.counts.pop(0) if "count(*)" in str(stmt) else None
        result.first.return_value = (1,)  # the read of before: a vector is present
        result.fetchall.return_value = self.rows
        return result


async def _read(monkeypatch, db: _Db, *, flag: str, after: str | None = None) -> list[dict]:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_vector_orgs", flag, raising=False)

    async def embed(_words: str) -> list[float]:
        db.embeds += 1
        return [1.0] + [0.0] * (email_search.VECTOR_DIM - 1)

    user = SimpleNamespace(email="member@vr6027.test", organization_id=ORG)
    with patch.object(email_search, "_tenant_session", bind_db(db)):
        return await email_search.semantic_messages(
            user=user, words="the bill", k=5, received_after=after, embed=embed)


async def test_with_the_flag_off_the_read_sends_the_sql_of_before(monkeypatch) -> None:
    db = _Db([], [])
    await _read(monkeypatch, db, flag="")
    assert len(db.sql) == 2, db.sql
    assert db.sql[0].startswith("SELECT 1 FROM email_messages em JOIN email_embeddings ee")
    assert db.sql[0].endswith(" LIMIT 1")
    assert "ORDER BY ee.embedding <=> CAST(:qvec AS vector)\n                 LIMIT :limit" in db.sql[1]
    joined = " ".join(db.sql)
    assert "set_config" not in joined and "MATERIALIZED" not in joined


async def test_a_dated_search_on_a_large_mailbox_counts_its_full_scope(monkeypatch) -> None:
    big = email_search.VECTOR_EXACT_MAX + 1
    db = _Db([big, 3], [])
    await _read(monkeypatch, db, flag="*", after="2026-12-01T00:00:00+00:00")
    counts = [s for s in db.sql if "count(*)" in s]
    assert len(counts) == 2
    assert "JOIN email_messages em" not in counts[0]
    assert "JOIN email_messages em" in counts[1] and "em.received_at >= :received_after" in counts[1]
    read = db.sql[-1]
    assert "<~>" not in read, "a scope of 3 takes the EXACT path"
    assert "em.received_at >= :received_after" in _cte(read)


async def test_an_undated_search_on_a_large_mailbox_takes_the_index(monkeypatch) -> None:
    db = _Db([email_search.VECTOR_EXACT_MAX + 1], [SimpleNamespace(sim=0.1)])
    await _read(monkeypatch, db, flag="*")
    assert len([s for s in db.sql if "count(*)" in s]) == 1
    assert any("hnsw.iterative_scan" in s for s in db.sql)
    assert "<~>" in db.sql[-1]


async def test_an_index_scan_with_no_row_raises_scan_short(monkeypatch) -> None:
    db = _Db([email_search.VECTOR_EXACT_MAX + 1], [])
    with pytest.raises(email_search.VectorScanShort):
        await _read(monkeypatch, db, flag="*")


async def test_a_scope_with_no_vector_calls_no_embed_and_reads_nothing(monkeypatch) -> None:
    db = _Db([email_search.VECTOR_EXACT_MAX + 1, 0], [])
    assert await _read(monkeypatch, db, flag="*", after="2026-12-01T00:00:00+00:00") == []
    assert not any("MATERIALIZED" in s for s in db.sql)
    assert db.embeds == 0


def test_the_tool_words_copy_the_reasons_of_the_route() -> None:
    from acb_skills import company_search_tools as cst
    from gateway.retrieval import turn_vector

    assert set(cst.MEANING_WHY_WORDS) == {turn_vector.MEANING_TIMED_OUT,
                                          turn_vector.MEANING_FAILED}


@pytest.mark.parametrize(("body", "said"), [
    ({"meaning": "ran", "meaning_why": {"email": "failed"}},
     "The meaning search of email failed."),
    ({"meaning": "ran", "meaning_why": {"email": "timed_out"}},
     "The meaning search of email did not finish in time."),
    # `failed` says it already, and a value off the list prints nothing.
    ({"meaning": "failed", "meaning_why": {"email": "failed"}}, ""),
    ({"meaning": "ran", "meaning_why": {"email": "lost"}}, ""),
    ({"meaning": "ran", "meaning_why": {"<b>": "failed"}}, ""),
    ({"meaning": "ran"}, ""),
])
def test_the_tool_names_the_source_whose_read_did_not_answer(body, said) -> None:
    """With the mark of FIND-4 the sentence follows the meaning sentence.
    With no mark, the text is the text of KR-ZERO, byte for byte."""
    from acb_skills import company_search_tools as cst

    assert cst._meaning_why_sentence(body) == said
    full = {"query": "the bill", **body}
    bare = {key: value for key, value in full.items() if key != "meaning_why"}
    _tried, meaning, _step = cst._tried_parts(full, marked=True)
    _tried, before, _step = cst._tried_parts(bare, marked=True)
    assert meaning == f"{before} {said}".strip()
    assert cst._tried_parts(full) == cst._tried_parts(bare)


def test_each_count_keeps_the_mailbox_scope() -> None:
    """Review of 2026-12-12: a count with no mailbox scope (``WHERE true``)
    must fail here, not only in R8."""
    assert email_search.vector_count_sql("SELECT owned").endswith(
        "WHERE ee.account_id IN (SELECT owned) LIMIT :cap) AS s")
    dated = email_search.vector_count_sql("SELECT owned", "em.full_scope = 1")
    assert "JOIN email_messages em ON em.id = ee.message_id" in dated
    assert dated.endswith(
        "WHERE ee.account_id IN (SELECT owned) AND em.full_scope = 1 LIMIT :cap) AS s")


async def test_the_counts_take_the_mailboxes_of_the_member_and_a_local_limit(
        monkeypatch) -> None:
    big = email_search.VECTOR_EXACT_MAX + 1
    db = _Db([big, 3], [])
    await _read(monkeypatch, db, flag="*", after="2026-12-01T00:00:00+00:00")
    assert db.sql[0] == email_search._VECTOR_LIMIT_SQL
    assert db.params[0] == {"ms": str(email_search.VECTOR_COUNT_MS)}
    counts = [(sql, params) for sql, params in zip(db.sql, db.params, strict=True)
              if "count(*)" in sql]
    assert len(counts) == 2
    for sql, params in counts:
        assert "WHERE ee.account_id IN (SELECT id FROM email_accounts WHERE " in sql
        assert params["uid"] == "member@vr6027.test"


class QueryCanceledError(Exception):
    """The class name and the SQLSTATE of asyncpg's error for a cancelled
    statement."""

    sqlstate = "57014"


async def test_a_count_past_its_limit_ends_as_a_timeout(monkeypatch) -> None:
    db = _Db([], [], raise_on_count=QueryCanceledError("canceling statement"))
    with pytest.raises(TimeoutError):
        await _read(monkeypatch, db, flag="*")
    assert db.embeds == 0


async def test_another_database_error_keeps_its_class(monkeypatch) -> None:
    db = _Db([], [], raise_on_count=RuntimeError("the database says no"))
    with pytest.raises(RuntimeError, match="the database says no"):
        await _read(monkeypatch, db, flag="*")
