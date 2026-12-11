"""Task 6027 — the SQL of the vector read, with no database.

The R8 file ``test_company_search_vector_read_r8.py`` proves the plan and the
answers on Postgres. This file pins the text that the plan depends on:

* (a) The INDEX path orders by the same expression as the index of migration
  733. A different expression gets no index, and the read sorts the whole
  scope.
* (b) Both paths keep the mailbox scope inside the CTE, and the full scope
  of the search outside it.
* (c) The EXACT path has no ORDER BY inside the CTE, so no index can serve it.
* (d) The settings of the read are LOCAL (``set_config(..., true)``).
"""

from __future__ import annotations

import pathlib
import re

from gateway.routes.email.transport import search as email_search

ROOT = pathlib.Path(__file__).resolve().parents[2]
INDEX = "idx_email_embeddings_quantized_hnsw"


def _migration() -> str:
    """The migration that builds the index, found by its content."""
    found = [p for p in sorted((ROOT / "infra" / "postgres").glob("[0-9]*_*.sql"))
             if f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {INDEX}"
             in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0].read_text(encoding="utf-8")


def _cte(sql: str) -> str:
    return sql[sql.index("WITH near AS MATERIALIZED (") : sql.index(") SELECT ")]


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


def test_both_paths_keep_the_mailbox_scope_inside_and_the_full_scope_outside() -> None:
    for indexed in (True, False):
        sql = email_search.vector_read_sql("em.full_scope = 1", "SELECT owned", indexed=indexed)
        cte = _cte(sql)
        assert "WHERE ee.account_id IN (SELECT owned)" in cte
        assert "em.full_scope = 1" not in cte
        assert "WHERE em.full_scope = 1 ORDER BY near.dist LIMIT :limit" in sql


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
