"""ORG-USAGE-2a on a real database (R8): the index of the usage report.

Spec: ``project-docs/specs/launch_surface.md`` §12.8, ORG-USAGE-2 item 3, and
done-when items (d) and (e). D273. Metorite task 6260.

The migration ``infra/postgres/<n>_chat_message_org_created_idx.sql`` adds
``idx_chat_message_org_created_user`` on ``chat_message (organization_id,
created_at) WHERE role = 'user'``. The report reads ``chat_message`` in two
statements of ``gateway/routes/admin/usage.py``: ``QUESTIONS_SQL`` (the
window) and the first half of ``LAST_ACTIVE_SQL`` (the last 90 days).

This file runs on a phase-4 promoted scratch database, and it reads each plan
as the non-privileged app role with the tenant bound, so FORCE RLS binds. It
seeds some thousands of turns over three years in two orgs, then ANALYZE, so the
planner makes a real choice. It never forces the plan with
``enable_seqscan = off``.

Run it on a private database, one R8 suite at a time, because the
``promoted`` fixture drops ``<db>_h3rls``::

    eval "$(METORITE_SCRATCH_SLOT=18 bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_org_usage_index_r8.py -v -rs

Without the database every test here SKIPS, and the run reads green. A skip
is not a pass.

**Mutations (R7).** ``M`` is the migration. Each row was run on 2026-12-21,
and the named tests went red.

| # | Mutation | Tests that fail |
|---|---|---|
| X1 | ``M`` loses its ``CREATE INDEX`` | ``test_the_index_is_a_valid_partial_index``, ``test_the_window_read_uses_the_index[a-week]`` and ``[a-month]``, ``test_the_last_active_read_uses_the_index``, ``test_the_file_runs_twice`` |
| X2 | ``M`` indexes ``(organization_id)`` only | ``test_the_index_is_a_valid_partial_index`` (the plan tests stay green, because the index keeps its name) |
| X3 | ``M`` loses ``IF NOT EXISTS`` | ``test_the_file_runs_twice`` |

A drop of the index on the base database proves nothing: the ``promoted``
fixture builds its template from the files, keyed on their hash.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.admin", reason="gateway not installed")

from sqlalchemy import text

from tests.unit._tenant_ladder import _exec_file
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    _ROOT,
    app_engine,
    promoted,
)

pytestmark = _DB_GATE

INDEX = "idx_chat_message_org_created_user"
TAG = uuid.uuid4().hex[:8]
IST = ZoneInfo("Asia/Kolkata")
#: Turns for each org, spread over the last three years: half member turns.
#: A year window then holds a third of the rows of the org, as a company that
#: has used chat for some years holds.
TURNS_PER_ORG = 9000
SEED_SECONDS = 3 * 365 * 86400
#: Members of each org that write the turns.
MEMBERS = 20


def _migration() -> Any:
    """The ORG-USAGE-2a file, found by CONTENT, never by number (R1)."""
    found = [p for p in (_ROOT / "infra" / "postgres").glob("[0-9]*_*.sql")
             if f"INDEX CONCURRENTLY IF NOT EXISTS {INDEX}" in p.read_text(encoding="utf-8")]
    assert len(found) == 1, found
    return found[0]


def _nodes(plan: dict) -> list[dict]:
    """Each node of an ``EXPLAIN (FORMAT JSON)`` plan, depth first."""
    out = [plan]
    for child in plan.get("Plans", []):
        out += _nodes(child)
    return out


def _seed(c: Any, org: str) -> None:
    sid = f"idx-{TAG}-{org[:8]}"
    c.execute(text("INSERT INTO chat_session (id, user_id, organization_id) "
                   "VALUES (:i, :u, CAST(:o AS uuid))"),
              {"i": sid, "u": f"m0.{TAG}@idx.test", "o": org})
    # One turn each ~175 minutes over three years. Odd rows are the member
    # turn, even rows the answer, as a chat writes them.
    c.execute(text(
        "INSERT INTO chat_message (id, session_id, role, content, timestamp_ms, "
        " created_at, author_email, author_kind, member_typed, organization_id) "
        "SELECT md5(:s || g), :s, CASE WHEN g % 2 = 1 THEN 'user' ELSE 'assistant' END, "
        "       'never read', (extract(epoch FROM t) * 1000)::bigint, t, "
        "       CASE WHEN g % 2 = 1 THEN 'm' || (g % :k) || '.' || :tag || '@idx.test' END, "
        "       CASE WHEN g % 2 = 1 THEN 'human' END, "
        "       CASE WHEN g % 2 = 1 THEN true END, CAST(:o AS uuid) "
        "  FROM generate_series(1, :n) AS g, "
        "       LATERAL (SELECT now() - make_interval(secs => g * CAST(:span AS float8) / :n)) AS x(t)"),
        {"s": sid, "n": TURNS_PER_ORG, "k": MEMBERS, "tag": TAG, "o": org,
         "span": SEED_SECONDS})


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    p = promoted
    with p.admin_engine.begin() as c:
        for org in (p.org_a, p.org_b):
            _seed(c, org)
    with p.admin_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
        c.execute(text("ANALYZE chat_message"))
    yield SimpleNamespace(p=p, org=p.org_a, org_b=p.org_b)
    with p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM chat_message WHERE session_id LIKE :t"),
                  {"t": f"idx-{TAG}-%"})
        c.execute(text("DELETE FROM chat_session WHERE id LIKE :t"), {"t": f"idx-{TAG}-%"})


def _window(days_back: int, days: int) -> tuple[datetime, datetime]:
    """``days`` India days that end ``days_back`` days before today."""
    today = datetime.now(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    hi = today + timedelta(days=1) - timedelta(days=days_back)
    return hi - timedelta(days=days), hi


def _plan(app_engine: Any, org: str, sql: str, params: dict) -> list[tuple[str, Any]]:  # noqa: F811
    """The plan of ``sql`` as the app role, the tenant bound."""
    with app_engine.begin() as c:
        c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": org})
        [[plan]] = c.execute(text(f"EXPLAIN (FORMAT JSON) {sql}"), params).all()
    nodes = _nodes(plan[0]["Plan"])
    return [(n["Node Type"], n.get("Index Name"), n.get("Relation Name")) for n in nodes]


def _params(org: str, **more: Any) -> dict[str, Any]:
    from gateway.routes.admin.usage import REPORT_TZ

    return {"org": org, "member": None, "tz": REPORT_TZ, **more}


class TestTheIndex:

    def test_the_index_is_a_valid_partial_index(self, world) -> None:
        with world.p.admin_engine.connect() as c:
            row = c.execute(text(
                "SELECT i.indisvalid, i.indisready, i.indisunique,"
                " pg_get_expr(i.indpred, i.indrelid) AS predicate,"
                " pg_get_indexdef(i.indexrelid) AS definition"
                " FROM pg_index i WHERE i.indexrelid = to_regclass(:n)"), {"n": INDEX}).one()
        assert (row.indisvalid, row.indisready, row.indisunique) == (True, True, False)
        assert row.predicate == "(role = 'user'::text)"
        assert row.definition == (
            f"CREATE INDEX {INDEX} ON public.chat_message USING btree"
            " (organization_id, created_at) WHERE (role = 'user'::text)")

    @pytest.mark.parametrize("days_back,days", [(0, 7), (20, 30)],
                             ids=["a-week", "a-month"])
    def test_the_window_read_uses_the_index(self, world, app_engine, days_back,  # noqa: F811
                                            days) -> None:
        """(d) ``QUESTIONS_SQL`` as the app role, under FORCE RLS: the plan
        reads ``chat_message`` through the new index and never scans it."""
        from gateway.routes.admin.usage import QUESTIONS_SQL

        lo, hi = _window(days_back, days)
        kinds = _plan(app_engine, world.org, QUESTIONS_SQL, _params(world.org, lo=lo, hi=hi))
        on_chat = [k for k in kinds if k[2] == "chat_message" or k[1] == INDEX]
        assert not [k for k in on_chat if k[0] == "Seq Scan"], kinds
        assert [k for k in kinds if k[1] == INDEX], kinds

    def test_a_year_window_scans_no_table(self, world, app_engine) -> None:  # noqa: F811
        """The widest range (``USAGE_MAX_DAYS``, 365 days) holds a third of
        the rows of the org here. The planner may then read the org index
        ``chat_message_org_idx`` and filter the window, which is a fair
        choice. It must never scan the table."""
        from gateway.routes.admin.usage import QUESTIONS_SQL

        lo, hi = _window(0, 365)
        kinds = _plan(app_engine, world.org, QUESTIONS_SQL, _params(world.org, lo=lo, hi=hi))
        assert not [k for k in kinds if k[0] == "Seq Scan" and k[2] == "chat_message"], kinds
        assert [k for k in kinds if k[1] in (INDEX, "chat_message_org_idx")], kinds

    def test_the_last_active_read_uses_the_index(self, world, app_engine) -> None:  # noqa: F811
        """(d) The ``chat_message`` half of ``LAST_ACTIVE_SQL``, 90 days."""
        from gateway.routes.admin.usage import LAST_ACTIVE_SQL, last_active_since

        kinds = _plan(app_engine, world.org, LAST_ACTIVE_SQL,
                      _params(world.org, since=last_active_since()))
        assert not [k for k in kinds if k[0] == "Seq Scan" and k[2] == "chat_message"], kinds
        assert [k for k in kinds if k[1] == INDEX], kinds

    def test_the_read_counts_the_same_rows_of_one_org(self, world, app_engine) -> None:  # noqa: F811
        """The index changes the path, not the answer: the counts of org A as
        the app role equal a count as the admin, and hold no turn of org B."""
        from gateway.routes.admin.usage import QUESTIONS_SQL

        lo, hi = _window(0, 30)
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.tenant_id', :o, true)"), {"o": world.org})
            rows = c.execute(text(QUESTIONS_SQL), _params(world.org, lo=lo, hi=hi)).all()
        with world.p.admin_engine.connect() as c:
            want = c.execute(text(
                "SELECT count(*) FROM chat_message WHERE organization_id = CAST(:o AS uuid)"
                " AND role = 'user' AND created_at >= :lo AND created_at < :hi"
                " AND session_id LIKE :t"),
                {"o": world.org, "lo": lo, "hi": hi, "t": f"idx-{TAG}-%"}).scalar()
        got = sum(r.questions for r in rows if r.email_key.endswith(f".{TAG}@idx.test"))
        assert got == want and want > 0

    def test_the_file_runs_twice(self, world) -> None:
        """(e) Idempotent (R6): two more runs, no error, one index, the same
        definition."""
        def _def() -> Any:
            with world.p.admin_engine.connect() as c:
                return c.execute(text("SELECT pg_get_indexdef(to_regclass(:n))"),
                                 {"n": INDEX}).scalar()

        before = _def()
        for _ in range(2):
            with world.p.admin_engine.begin() as c:
                _exec_file(c, str(_migration()))
        assert _def() == before and before
        with world.p.admin_engine.connect() as c:
            assert c.execute(text("SELECT count(*) FROM pg_indexes WHERE indexname = :n"),
                             {"n": INDEX}).scalar() == 1
