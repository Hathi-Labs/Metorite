"""WS-MCP SW-125 — ``get_agent_run`` reads the newest activities first (R8).

Spec: ``project-docs/specs/agent_coordination.md`` §5.13, failure mode 11 and
slice SW-125. Metorite task 4828, FMEA task 4823.

The failure. With no ``after``, ``GET /agent-runs/{id}`` returns the OLDEST
200 activities. A reader that reads one page of a long run misses the newest
answer.

The fix. The route takes ``order=newest``. It then returns the newest 200
activities after the cursor, newest first, and ``cursor`` is the highest seq
of the page. Without ``order``, or with ``order=oldest``, the output is
unchanged. The edge tool ``get_agent_run`` passes ``order``.

This file runs on a REAL Postgres, through the real ``/projects`` router,
under the non-privileged role of the phase-4 rehearsal (R8)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_newest_r8.py -v -rs

Mutations (R7). ``G`` is ``gateway/routes/projects/agent_runs.py``.

* N1. ``G`` ``_read_run``: ignore ``order``.
  ``test_newest_gives_the_newest_page_newest_first``.
* N2. ``G`` ``get_agent_run``: the cursor is the seq of the LAST row.
  ``test_newest_gives_the_newest_page_newest_first``.
* N3. ``G`` ``_read_run``: newest drops ``seq > :after``.
  ``test_newest_after_a_cursor_reads_only_newer_rows``.
* N4. ``G`` ``get_agent_run``: the default order reads ``DESC``.
  ``test_no_order_reads_the_oldest_page_as_before``.
"""

from __future__ import annotations

import secrets
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("gateway.routes.projects", reason="gateway not installed")

from acb_common import get_settings
from sqlalchemy import text

from tests.unit.test_agent_run_exclusive import (
    _agent,
    _connection,
    _in_session,
    _member_row,
    _person,
    _seed_task,
)
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _rows, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "sw125-alice@newest.test"
#: More than one page of the route (``MAX_ACTIVITIES`` is 200).
SEEDED = 250


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Newest")
    ns.conn = _connection(promoted, org, ALICE, CLIENT_ID, "Claude Code")
    ns.agent = _agent(ALICE, org, ns.conn, R8_VIA)
    ns.person = _person(ALICE, org)
    return ns


@pytest.fixture
def w(world, monkeypatch):
    monkeypatch.setattr(get_settings(), "agent_runs_enabled", True)
    with world.p.admin_engine.begin() as c:
        c.execute(text("DELETE FROM pm_agent_runs"))
    return world


_numbers = iter(range(160_000, 170_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


async def _long_run(w: Any, call: Any) -> tuple[str, str]:
    """A run with :data:`SEEDED` responses and then one person prompt, the
    newest row. Returns the run id and the id of that prompt."""
    task = _seed_task(w.p, w.org, ALICE, n=next(_numbers))
    claimed = await call(_in_session(w.agent, _key()), "POST",
                         f"/projects/tasks/{task}/claim", None)
    assert claimed.status_code == 200, claimed.text
    run_id = claimed.json()["agent_run_id"]
    # A response is not ephemeral, so the cap of 20 deletes none of them.
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_agent_run_activities"
            " (organization_id, run_id, task_id, type, content, ephemeral, actor, actor_via)"
            " SELECT CAST(:o AS uuid), CAST(:r AS uuid), CAST(:t AS uuid), 'response',"
            "        jsonb_build_object('body', 'line ' || g), false, :a, :v"
            "   FROM generate_series(1, :n) AS g"),
            {"o": w.org, "r": run_id, "t": task, "a": ALICE, "v": R8_VIA, "n": SEEDED})
    prompt = await call(w.person, "POST", f"/projects/agent-runs/{run_id}/activities",
                        {"type": "prompt", "body": "The newest answer.",
                         "idempotency_key": _key()})
    assert prompt.status_code == 201, prompt.text
    return run_id, prompt.json()["activity"]["id"]


def _all_seqs(w: Any, run_id: str) -> list[int]:
    return [r.seq for r in _rows(
        w.p, "SELECT seq FROM pm_agent_run_activities WHERE run_id = CAST(:r AS uuid)"
             " ORDER BY seq", r=run_id)]


@_DB_GATE
class TestTheNewestPage:

    async def test_no_order_reads_the_oldest_page_as_before(self, w):
        """Without ``order`` the output is unchanged: the oldest 200, oldest
        first, and the cursor is the seq of the last row."""
        async with _session(w.p) as call:
            run_id, prompt = await _long_run(w, call)
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
            named = await call(w.person, "GET",
                               f"/projects/agent-runs/{run_id}?order=oldest", None)
        seqs = _all_seqs(w, run_id)
        assert len(seqs) > 200
        for res in (got, named):
            assert res.status_code == 200, res.text
            body = res.json()
            page = [a["seq"] for a in body["activities"]]
            assert page == seqs[:200]
            assert body["cursor"] == seqs[199]
            assert prompt not in {a["id"] for a in body["activities"]}

    async def test_newest_gives_the_newest_page_newest_first(self, w):
        """FM 11. One read with ``order=newest`` holds the newest answer."""
        async with _session(w.p) as call:
            run_id, prompt = await _long_run(w, call)
            got = await call(w.person, "GET",
                             f"/projects/agent-runs/{run_id}?order=newest", None)
        assert got.status_code == 200, got.text
        body = got.json()
        seqs = _all_seqs(w, run_id)
        page = [a["seq"] for a in body["activities"]]
        assert page == list(reversed(seqs))[:200]
        assert body["activities"][0]["id"] == prompt
        assert body["cursor"] == seqs[-1]

    async def test_newest_after_a_cursor_reads_only_newer_rows(self, w):
        async with _session(w.p) as call:
            run_id, prompt = await _long_run(w, call)
            seqs = _all_seqs(w, run_id)
            cut = seqs[-4]
            got = await call(w.person, "GET",
                             f"/projects/agent-runs/{run_id}?order=newest&after={cut}", None)
            none = await call(w.person, "GET",
                              f"/projects/agent-runs/{run_id}?order=newest&after={seqs[-1]}",
                              None)
        assert got.status_code == 200, got.text
        assert [a["seq"] for a in got.json()["activities"]] == list(reversed(seqs[-3:]))
        assert got.json()["activities"][0]["id"] == prompt
        assert got.json()["cursor"] == seqs[-1]
        # No newer row: an empty page, and the cursor stays where it was.
        assert none.json()["activities"] == []
        assert none.json()["cursor"] == seqs[-1]

    async def test_the_agent_reads_the_newest_page_too(self, w):
        """The run's own agent reads the same page. The run has no open
        question, so this read stamps nothing."""
        async with _session(w.p) as call:
            run_id, prompt = await _long_run(w, call)
            got = await call(w.agent, "GET",
                             f"/projects/agent-runs/{run_id}?order=newest", None)
        assert got.status_code == 200, got.text
        assert got.json()["activities"][0]["id"] == prompt

    async def test_an_unknown_order_is_422(self, w):
        async with _session(w.p) as call:
            run_id, _ = await _long_run(w, call)
            got = await call(w.person, "GET",
                             f"/projects/agent-runs/{run_id}?order=sideways", None)
        assert got.status_code == 422, got.text
