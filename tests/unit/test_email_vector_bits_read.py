"""Task 6214 — the BITS read of a large mailbox, with no database.

The R8 file ``test_email_embedding_bits_r8.py`` proves the answers on Postgres.
This file pins the text and the choices of the read:

* (a) ``MAIL_SEARCH_BITS_ORGS`` is off by default. Off, the read of a large
  scope sends the SQL of the INDEX path. On, it changes nothing with
  ``MAIL_SEARCH_VECTOR_ORGS`` off, and nothing for a small scope.
* (b) The window holds the mailboxes only. The full scope filters before the
  cut to the pool, and the outer query applies it again.
* (c) A full window with fewer mails of the scope than the pool reads again
  with no window. A window that held each vector does not.
* (d) The bits of the SQL and of the backfill are the expression of the
  trigger.
"""

from __future__ import annotations

import importlib.util
import pathlib
from types import SimpleNamespace
from typing import Any

import pytest
from gateway.routes.email.transport import search as email_search

from tests.unit.test_company_search_vector_read import ORG, _Db, _read

ROOT = pathlib.Path(__file__).resolve().parents[2]


#: The count of a scope that takes the BITS read. The zeros after it answer the
#: double: it takes each read with a ``count(*)`` for a count.
_BIG = email_search.VECTOR_EXACT_MAX + 1


def _hit(cand: int, win: int) -> Any:
    return SimpleNamespace(sim=0.1, cand_rows=cand, win_rows=win)


@pytest.fixture
def bits_on(monkeypatch) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_bits_orgs", "*", raising=False)


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", ORG, False), ("*", ORG, True), (f"other, {ORG.upper()}", ORG, True),
    ("other", ORG, False), ("*", None, False)])
def test_the_flag_names_the_org(monkeypatch, raw, org, on) -> None:
    from acb_common import get_settings

    monkeypatch.setattr(get_settings(), "mail_search_bits_orgs", raw, raising=False)
    assert email_search.bits_read_allowed(org) is on


def test_the_flag_is_off_by_default_and_only_the_operator_writes_it() -> None:
    from acb_common.env_guard import PLATFORM_ENV_NAMES
    from acb_common.settings import Settings

    assert Settings.model_fields["mail_search_bits_orgs"].default == ""
    assert "MAIL_SEARCH_BITS_ORGS" in PLATFORM_ENV_NAMES


async def test_with_the_flag_off_the_index_path_does_not_change(monkeypatch) -> None:
    db = _Db([_BIG], [_hit(0, 0)])
    await _read(monkeypatch, db, flag="*")
    assert "email_embedding_bits" not in " ".join(db.sql)
    assert db.sql[-2] == email_search._VECTOR_INDEX_SQL
    assert db.params[-1]["pool"] == email_search.VECTOR_CANDIDATES
    owned = db.sql[1].split("ee.account_id IN (", 1)[1].rsplit(") LIMIT :cap", 1)[0]
    where = db.sql[-1].split(" AS top JOIN email_messages em ON em.id = top.message_id WHERE ", 1)[
        1].rsplit(" ORDER BY top.dist", 1)[0]
    assert db.sql[-1] == email_search.vector_read_sql(where, owned, indexed=True)


@pytest.mark.parametrize(("flag", "count"), [("", 0), ("*", 3)], ids=["read-off", "small"])
async def test_the_flag_turns_on_no_read_by_itself(
        monkeypatch, bits_on, flag, count) -> None:
    db = _Db([count], [_hit(0, 0)])
    await _read(monkeypatch, db, flag=flag)
    joined = " ".join(db.sql)
    assert "email_embedding_bits" not in joined and "<~>" not in joined


def test_the_whole_scope_filters_before_the_cut_to_the_pool() -> None:
    for windowed in (True, False):
        sql = email_search.vector_bits_sql("em.full = 1", "SELECT owned", windowed=windowed)
        win, rest = sql.split("), cand AS MATERIALIZED (", 1)
        cand, rest = rest.split("), near AS MATERIALIZED (", 1)
        assert "WHERE b.account_id IN (SELECT owned)" in win and "em.full" not in win
        assert win.endswith(" ORDER BY ham LIMIT :window") is windowed
        assert cand.endswith(" WHERE em.full = 1 ORDER BY win.ham LIMIT :pool")
        assert rest.endswith("WHERE em.full = 1 ORDER BY top.dist")
        assert ("cand_rows" in rest) is windowed


async def test_a_pool_that_is_full_reads_once(monkeypatch, bits_on) -> None:
    pool, window = email_search.VECTOR_BITS_POOL, email_search.VECTOR_BITS_WINDOW
    db = _Db([_BIG, 0, 0], [_hit(pool, window)])
    await _read(monkeypatch, db, flag="*")
    reads = [s for s in db.sql if "email_embedding_bits" in s]
    assert len(reads) == 1 and ":window" in reads[0]
    assert db.params[-1]["pool"] == pool and db.params[-1]["window"] == window
    joined = " ".join(db.sql)
    assert "enable_sort" not in joined and "hnsw" not in joined


async def test_a_window_that_held_each_vector_reads_once(monkeypatch, bits_on) -> None:
    window = email_search.VECTOR_BITS_WINDOW
    db = _Db([_BIG, 0, 0], [_hit(1, window - 1)])
    await _read(monkeypatch, db, flag="*")
    assert len([s for s in db.sql if "email_embedding_bits" in s]) == 1


@pytest.mark.parametrize("empty", [False, True])
async def test_a_short_pool_of_a_full_window_reads_again_with_no_window(
        monkeypatch, bits_on, empty) -> None:
    pool, window = email_search.VECTOR_BITS_POOL, email_search.VECTOR_BITS_WINDOW
    db = _Db([_BIG, 0, 0], [] if empty else [_hit(pool - 1, window)])
    if empty:
        # Both reads gave no row of a scope that holds vectors.
        with pytest.raises(email_search.VectorScanShort):
            await _read(monkeypatch, db, flag="*")
    else:
        await _read(monkeypatch, db, flag="*")
    first, second = (s for s in db.sql if "email_embedding_bits" in s)
    assert ":window" in first and ":window" not in second
    # The second read gets what the first left of the one limit.
    limits = [int(p["ms"]) for s, p in zip(db.sql, db.params, strict=True)
              if s == email_search._VECTOR_BITS_SQL]
    assert limits[0] == email_search.VECTOR_STATEMENT_MS and 0 < limits[1] <= limits[0]


def test_the_trigger_and_the_backfill_quantize_as_the_read_does() -> None:
    migrations = [p.read_text(encoding="utf-8")
                  for p in (ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")]
    found = [s for s in migrations if "CREATE TABLE IF NOT EXISTS email_embedding_bits" in s]
    assert len(found) == 1
    assert email_search._QUANTIZED.format(vector="NEW.embedding") in found[0]
    # A fill inside the migration would hold its locks for minutes.
    assert found[0].count("INSERT INTO email_embedding_bits") == 1
    script = ROOT / "scripts" / "backfill_email_embedding_bits.py"
    spec = importlib.util.spec_from_file_location("backfill_email_embedding_bits", script)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert email_search._QUANTIZED.format(vector="t.embedding") in mod._FILL_SQL
    assert mod.main([]) == 2 and mod.main(["--org", "x", "--batch", "0"]) == 2
