"""DIG-3b (Metorite task 5268, epic 5250), R8: the newest-first run reads of
CRM and Projects say NULLS LAST and still read their top rows from an index.

DIG-3 (task 5254) added a fence: a ``DESC`` sort on a nullable time column
must say ``NULLS LAST``. DIG-3b moved the CRM and Projects reads off its
baseline. Postgres does not use NOT NULL to match a sort order, so a
``started_at DESC NULLS LAST`` read cannot take its top rows from an index on
``started_at DESC`` (that is ``DESC NULLS FIRST``). Migration 635 adds an
index in the new order for the two reads that read the top N:

* ``crm_sync_runs_org_started_nl_idx`` serves the newest runs of one org
  (``crm_sync/runs.py`` and ``routes/crm/cutover.py``).
* ``idx_agent_run_agent_started_nl`` serves the newest chat runs of one agent
  (``routes/projects/agent_summary.py`` ``_CHAT_RUNS_SQL``).

Each plan runs the module's own SQL as the NOSUPERUSER NOBYPASSRLS app role
of the promoted catalog (``test_h3_rls_promotion_rehearsal``), with org B
bound and ``enable_seqscan`` off.

R7: drop either index of migration 635 and its plan test fails (the read
falls back to the old index plus a Sort). Take ``NULLS LAST`` out of a read
and ``test_order_nulls_last.py`` fails.

⚠️ It SKIPS without ``TENANT_LADDER_DATABASE_URL``, and a skip is not a pass::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_nulls_last_run_indexes_r8.py -v -rs
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

pytest.importorskip("sqlalchemy")

from gateway.crm_sync import runs as crm_runs
from gateway.routes.crm import cutover
from gateway.routes.projects import agent_summary
from sqlalchemy import text

# Fixtures are used by name, so the import is load-bearing.
from tests.unit.test_email_keep_separate import _assert_non_priv
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

TAG = uuid.uuid4().hex[:8]
AGENT = f"dig3b-agent-{TAG}"
_CRM_INDEX = "crm_sync_runs_org_started_nl_idx"
_AGENT_INDEX = "idx_agent_run_agent_started_nl"
_ROWS = 2000


@pytest.fixture(scope="module")
def seeded(promoted):  # noqa: F811
    p = promoted
    now = datetime.now(UTC)
    # Enough rows that a top-N read beats a Sort, as in production, then
    # fresh statistics. With three rows the planner sorts, whatever the index.
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO crm_sync_runs (organization_id, kind, status, "
            "started_at, finished_at) SELECT CAST(:o AS uuid), 'import', 'ok', "
            ":now - g * interval '10 minutes', :now - g * interval '10 minutes' "
            "FROM generate_series(1, :n) g"),
            {"o": p.org_b, "now": now, "n": _ROWS})
        c.execute(text(
            "INSERT INTO agent_run (run_id, agent_name, status, started_at, "
            "organization_id, user_id) SELECT :r || g, :a, 'completed', "
            ":now - g * interval '10 minutes', CAST(:o AS uuid), "
            "'dig3b@dig3b.test' FROM generate_series(1, :n) g"),
            {"r": f"dig3b-{TAG}-", "a": AGENT, "o": p.org_b, "now": now,
             "n": _ROWS})
    with p.admin_engine.connect() as c:
        c = c.execution_options(isolation_level="AUTOCOMMIT")
        c.execute(text("ANALYZE crm_sync_runs"))
        c.execute(text("ANALYZE agent_run"))
    yield
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM crm_sync_runs WHERE organization_id = "
                       "CAST(:o AS uuid)"), {"o": p.org_b})
        c.execute(text("DELETE FROM agent_run WHERE agent_name = :a"), {"a": AGENT})


def _plan(p, app_engine, sql: str, params: dict) -> str:  # noqa: F811
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                  {"o": p.org_b})
        c.execute(text("SET LOCAL enable_seqscan = off"))
        return "\n".join(r[0] for r in c.execute(text("EXPLAIN " + sql), params))


class TestTheIndexesExist:
    def test_both_indexes_are_valid(self, promoted):  # noqa: F811
        with promoted.admin_engine.connect() as c:
            rows = dict(c.execute(text(
                "SELECT c.relname, i.indisvalid FROM pg_index i "
                "JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE c.relname IN (:a, :b)"),
                {"a": _CRM_INDEX, "b": _AGENT_INDEX}).all())
        assert rows == {_CRM_INDEX: True, _AGENT_INDEX: True}


class TestTheCrmRunReads:
    @pytest.mark.parametrize("name, sql, extra", [
        ("_LATEST_SQL", crm_runs._LATEST_SQL, {}),
        ("_RECENT_SQL", crm_runs._RECENT_SQL, {"n": 20}),
        ("_NEWEST_OK_SQL", cutover._NEWEST_OK_SQL, {}),
        ("_FINAL_RUN_SQL", cutover._FINAL_RUN_SQL.replace(":o", ":org"),
         {"m": 30}),
    ])
    def test_the_read_scans_the_nulls_last_index(
        self, promoted, app_engine, seeded, name, sql, extra,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        plan = _plan(promoted, app_engine, sql, {"org": promoted.org_b, **extra})
        assert _CRM_INDEX in plan, (name, plan)
        assert "Sort" not in plan, (name, plan)

    def test_the_newest_run_comes_first(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"),
                      {"o": promoted.org_b})
            rows = c.execute(text(crm_runs._RECENT_SQL),
                             {"org": promoted.org_b, "n": 20}).mappings().all()
        starts = [r["started_at"] for r in rows]
        assert len(starts) == 20
        assert starts == sorted(starts, reverse=True)


class TestTheChatRunsRead:
    def test_the_read_scans_the_nulls_last_index(
        self, promoted, app_engine, seeded,  # noqa: F811
    ):
        _assert_non_priv(app_engine)
        sql = agent_summary._CHAT_RUNS_SQL.format(
            reach=agent_summary._reach_sql(True, runner="ar.user_id", task=None))
        plan = _plan(promoted, app_engine, sql,
                     {"vis_org": promoted.org_b, "name": AGENT, "cap": 40})
        assert _AGENT_INDEX in plan, plan
        assert "Sort" not in plan, plan
