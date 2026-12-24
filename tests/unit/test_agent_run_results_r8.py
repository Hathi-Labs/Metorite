"""FORGE-W5 — ``GET /projects/agent-runs/{id}`` carries ``results`` (R8).

Spec: ``project-docs/specs/metorite_forge.md`` §11.6. Metorite task 5994.

A result is a file or a link that was added to the task while the run lived.
The read gives ``results: {files, links}``: the files in the shape of
``attachments.descriptor``, and the links with ``state`` and ``checks_state``.

Runs on a REAL Postgres, through the real ``/projects`` router (R8)::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_agent_run_results_r8.py -v -rs

Mutations (R7). ``R`` is ``gateway/routes/projects/agent_results.py``.

* M1. ``R`` ``_FILES_SQL``: drop the ``since`` clause.
  ``test_a_file_added_before_the_run_is_no_result``.
* M2. ``R`` ``_LINKS_SQL``: drop the ``until`` clause.
  ``test_a_link_added_long_after_the_run_ended_is_no_result``.
* M3. ``R`` ``results_of``: drop ``state`` from ``link_out``.
  ``test_a_file_and_a_pull_request_show_with_their_facts``.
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
from tests.unit.test_agent_runs_r8 import CLIENT_ID, _session
from tests.unit.test_agent_runs_r8 import VIA as R8_VIA
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    app_engine,
    promoted,
)

ALICE = "forgew5-alice@results.test"


@pytest.fixture(scope="module")
def world(promoted):  # noqa: F811
    org = promoted.org_a
    ns = SimpleNamespace(p=promoted, org=org)
    with promoted.admin_engine.begin() as c:
        _member_row(c, org, ALICE, "Alice Results")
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


_numbers = iter(range(171_000, 172_000))


def _key() -> str:
    return secrets.token_urlsafe(16)


def _file(w: Any, task: str, name: str, at: str, by: str = ALICE) -> str:
    """One attachment row and its join, the join stamped at the SQL time *at*."""
    with w.p.admin_engine.begin() as c:
        aid = str(c.execute(text(
            "INSERT INTO attachments (user_id, name, mime, size_bytes, path,"
            " organization_id) VALUES (:u, :n, 'application/pdf', 10, :p,"
            " CAST(:o AS uuid)) RETURNING id"),
            {"u": by, "n": name, "p": f"/nowhere/{name}", "o": w.org}).scalar_one())
        c.execute(text(
            "INSERT INTO pm_task_attachments (task_id, attachment_id, added_by,"
            " organization_id, created_at) VALUES (CAST(:t AS uuid),"
            " CAST(:a AS uuid), :b, CAST(:o AS uuid), " + at + ")"),
            {"t": task, "a": aid, "b": by, "o": w.org})
    return aid


def _pr(w: Any, task: str, number: int, at: str, state: str = "open",
        checks: str = "passing", by: str = "system:github", via: str = "github") -> None:
    with w.p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pm_task_refs (organization_id, task_id, kind, provider, ref,"
            " url, title, state, checks_state, via, created_by, created_at)"
            " VALUES (CAST(:o AS uuid), CAST(:t AS uuid), 'pull_request', 'github',"
            " :r, :u, 'Demo form', :s, :c, :via, :by, " + at + ")"),
            {"o": w.org, "t": task, "r": f"acme/widgets#{number}",
             "u": f"https://github.com/acme/widgets/pull/{number}", "s": state,
             "c": checks, "by": by, "via": via})


async def _run(w: Any, call: Any) -> tuple[str, str]:
    task = _seed_task(w.p, w.org, ALICE, n=next(_numbers))
    claimed = await call(_in_session(w.agent, _key()), "POST",
                         f"/projects/tasks/{task}/claim", None)
    assert claimed.status_code == 200, claimed.text
    return task, claimed.json()["agent_run_id"]


@_DB_GATE
class TestResults:

    async def test_a_file_and_a_pull_request_show_with_their_facts(self, w):
        async with _session(w.p) as call:
            task, run_id = await _run(w, call)
            aid = _file(w, task, "Form demo.pdf", "now()")
            _pr(w, task, 4310, "now()", by=ALICE, via="ui")
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
        assert got.status_code == 200, got.text
        results = got.json()["run"]["results"]
        assert [f["attachment_id"] for f in results["files"]] == [aid]
        assert results["files"][0]["name"] == "Form demo.pdf"
        assert results["files"][0]["url"].endswith("/Form demo.pdf")
        link = results["links"][0]
        assert (link["number"], link["repo"]) == (4310, "acme/widgets")
        assert (link["state"], link["checks_state"]) == ("open", "passing")
        assert link["url"].startswith("https://github.com/")

    async def test_a_file_added_before_the_run_is_no_result(self, w):
        async with _session(w.p) as call:
            task, run_id = await _run(w, call)
            _file(w, task, "old.pdf", "now() - interval '2 days'")
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
        assert got.json()["run"]["results"]["files"] == []

    async def test_a_link_added_long_after_the_run_ended_is_no_result(self, w):
        async with _session(w.p) as call:
            task, run_id = await _run(w, call)
            with w.p.admin_engine.begin() as c:
                c.execute(text(
                    "UPDATE pm_agent_runs SET status = 'completed',"
                    " ended_at = now() - interval '1 hour' WHERE id = CAST(:r AS uuid)"),
                    {"r": run_id})
            _pr(w, task, 4311, "now()")
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
        assert got.status_code == 200, got.text
        assert got.json()["run"]["results"]["links"] == []

    async def test_another_members_file_and_link_are_no_result(self, w):
        """D2. Only what the member of the run added shows. A link that the
        agent's own stamp made shows too, whoever the row names."""
        async with _session(w.p) as call:
            task, run_id = await _run(w, call)
            _file(w, task, "mine.pdf", "now()")
            _file(w, task, "bobs.pdf", "now()", by="bob@results.test")
            _pr(w, task, 4320, "now()", by="bob@results.test", via="ui")
            _pr(w, task, 4321, "now()", by="system:github", via=R8_VIA)
            _pr(w, task, 4322, "now()", by=ALICE, via="ui")
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
        results = got.json()["run"]["results"]
        assert [f["name"] for f in results["files"]] == ["mine.pdf"]
        assert sorted(link["number"] for link in results["links"]) == [4321, 4322]

    async def test_the_newest_rows_stay_and_read_oldest_first(self, w):
        """D1. More rows than the bound keep the NEWEST, oldest first."""
        async with _session(w.p) as call:
            task, run_id = await _run(w, call)
            for n in range(23):
                _file(w, task, f"f{n:02d}.pdf", f"now() + interval '{n} seconds'")
            got = await call(w.person, "GET", f"/projects/agent-runs/{run_id}", None)
        names = [f["name"] for f in got.json()["run"]["results"]["files"]]
        assert names == [f"f{n:02d}.pdf" for n in range(3, 23)]
