"""PAR-10b-2b (task 4835), R8: the card row is the row that the route writes.

The four queue writes of ``acb_skills/agent_registry_tools.py`` run here
against the REAL route functions of ``gateway.routes.agent``, on a real
Postgres with FORCE ROW LEVEL SECURITY and two orgs. The transport of the
tools calls each route as the member of org B, with the tenant bound as
``get_db()`` binds it.

Org A holds a row with the SAME commit SHA, and an event of the SAME run id.
Each test proves three facts (spec ``chat_parity.md`` §6.4, "PAR-10b-2b", M9):

* the card names the row of org B, and its id is the id that changed,
* the row of org A stays as it was,
* the audit line of the write lands in org B.

Run (real Postgres, through the lane lock)::

    ~/lanes/r8run timeout 540 uv run pytest tests/unit/test_agent_registry_mutation_tools_r8.py -q -rs
"""
from __future__ import annotations

import json
import subprocess
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_audit import log as audit
from acb_common import get_settings
from acb_skills import agent_registry_tools as ar
from acb_skills import ask_tools, egress
from fastapi import HTTPException
from gateway.routes import agent as agent_routes
from sqlalchemy import text

from tests.unit import test_agent_registry_write_tools as wt
from tests.unit.test_agent_registry_read_tools import MEMBER, TOKEN, _async, _run

# ``promoted`` and ``graph_on_promoted`` are used by name for fixture injection.
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_mutation_queue_audit_org_r8 import (  # noqa: F401
    _as_tenant,
    graph_on_promoted,
)


def _user(org: str):
    from acb_auth import UserContext
    from acb_auth.roles import UserRole

    return UserContext(email=MEMBER, role=UserRole.EXECUTIVE, organization_id=org)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                          text=True).stdout.strip()


def _clone(tmp: Path) -> Path:
    """A local repo whose HEAD is not the row's SHA, so the routes reset nothing."""
    tmp.mkdir(parents=True)
    _git(tmp, "init", "-q", "-b", "main")
    _git(tmp, "config", "user.email", "t@par10b2b.test")
    _git(tmp, "config", "user.name", "par10b2b")
    (tmp / "f.txt").write_text("x\n", encoding="utf-8")
    _git(tmp, "add", "f.txt")
    _git(tmp, "commit", "-q", "-m", "base")
    return tmp


def _sha() -> str:
    return (uuid.uuid4().hex + uuid.uuid4().hex)[:40]


def _seed_commit(p, org: str, agent: str, sha: str, status: str, clone: Path,
                 at: str = "2026-12-03 10:00:00") -> str:
    cid = str(uuid.uuid4())
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO pending_commit (id, agent_name, run_id, local_clone_dir, commit_sha, "
            "commit_message, test_summary, status, organization_id, created_at) VALUES "
            "(CAST(:i AS uuid), :a, :r, :d, :s, 'Fix the retry loop', '3 passed', :st, "
            "CAST(:o AS uuid), CAST(:at AS timestamptz))"),
            {"i": cid, "a": agent, "r": f"run-{cid[:8]}", "d": str(clone), "s": sha,
             "st": status, "o": org, "at": at})
    return cid


def _seed_event(p, org: str, agent: str, run: str, sha: str, action: str) -> None:
    with p.admin_engine.begin() as c:
        c.execute(text(
            "INSERT INTO audit_event (actor, action, target, payload, organization_id) "
            "VALUES ('system:mutation', :act, :t, CAST(:p AS jsonb), CAST(:o AS uuid))"),
            {"act": action, "t": f"agent:{agent}", "o": org,
             "p": json.dumps({"run_id": run, "commit_sha": sha, "test_summary": "1 failed"})})


def _commit_row(p, cid: str) -> dict[str, Any] | None:
    with p.admin_engine.connect() as c:
        row = c.execute(text(
            "SELECT status, reviewed_by, organization_id::text AS org FROM pending_commit "
            "WHERE id = CAST(:i AS uuid)"), {"i": cid}).mappings().first()
    return dict(row) if row else None


def _events(p, org: str, run: str) -> int:
    with p.admin_engine.connect() as c:
        return c.execute(text(
            "SELECT count(*) FROM audit_event WHERE actor = 'system:mutation' "
            "AND payload->>'run_id' = :r AND organization_id = CAST(:o AS uuid)"),
            {"r": run, "o": org}).scalar_one()


def _audit_lines(p, target: str) -> list[tuple[str, str]]:
    """The audit lines of a person on *target*: ``agent:<name>`` for the reject
    and the re-mutate, ``pending_commit:<id>`` for the delete, ``run:<id>`` for
    the dismiss."""
    with p.admin_engine.connect() as c:
        return sorted((r[0], r[1]) for r in c.execute(text(
            "SELECT action, organization_id::text FROM audit_event "
            "WHERE target = :t AND actor <> 'system:mutation'"), {"t": target}))


def _cleanup(p, agents: list[str], targets: tuple[str, ...] = ()) -> None:
    with p.admin_engine.begin() as c:
        for target in targets:
            c.execute(text("DELETE FROM audit_event WHERE target = :t"), {"t": target})
        for agent in agents:
            c.execute(text("DELETE FROM audit_event WHERE target = :t"), {"t": f"agent:{agent}"})
            c.execute(text("DELETE FROM pending_commit WHERE agent_name = :a"), {"a": agent})


class RealRoutes:
    """The transport of the tools: each request runs the REAL route function as
    the member of *org*, with the tenant bound."""

    def __init__(self, org: str, agents: list[str]) -> None:
        self.org = org
        self.agents = agents
        self.sent: list[tuple[str, str]] = []

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path, request.method
        self.sent.append((method, path))
        if path == "/auth/me":
            return httpx.Response(200, json={"email": MEMBER, "features": ["agents"],
                                             "features_denied": [],
                                             "capabilities": ["agents:manage"]})
        if path == "/agent":
            return httpx.Response(200, json=[{"name": a, "display_name": ""}
                                             for a in self.agents])
        segs = path.strip("/").split("/")
        user = _user(self.org)
        try:
            with _as_tenant(self.org):
                if path == "/agent/mutations":
                    out: Any = await agent_routes.list_mutations(
                        limit=int(request.url.params.get("limit", "50")), user=user)
                elif segs[-1] == "reject":
                    out = await agent_routes.reject_pending_commit(segs[-2], user=user)
                elif segs[-1] == "remutate":
                    out = await agent_routes.remutate_pending_commit(segs[-2], user=user)
                elif method == "DELETE" and segs[2] == "pending":
                    out = await agent_routes.delete_pending_commit(segs[-1], user=user)
                elif method == "DELETE" and segs[2] == "audit":
                    out = await agent_routes.dismiss_mutation_event(segs[-1], user=user)
                else:
                    raise AssertionError(f"no route for {method} {path}")
                await audit.drain()
        except HTTPException as exc:
            return httpx.Response(exc.status_code, json={"detail": exc.detail})
        return httpx.Response(200, json=json.loads(json.dumps(out, default=str)))


@pytest.fixture
def wired(graph_on_promoted, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "gateway_internal_token", TOKEN, raising=False)
    monkeypatch.setattr(egress, "write_must_show_card", _async(False))
    card = wt.Card()
    monkeypatch.setattr(ask_tools, "request_confirmation", card)

    def install(routes: RealRoutes) -> None:
        monkeypatch.setattr(ar, "_transport", lambda: httpx.MockTransport(routes))

    return graph_on_promoted, card, install


def _row_of_card(card: wt.Card) -> str:
    rows = [line.partition(": ")[2] for line in card.cards[-1]["context"].splitlines()
            if line.startswith("Row: ")]
    assert len(rows) == 1, card.cards
    return rows[0]


@_DB_GATE
class TestTheQueueWritesUnderRls:
    @pytest.mark.parametrize(("tool", "status", "reviewer", "action"), [
        ("agent_registry_reject_mutation", "pending", MEMBER, "mutation_commit_rejected"),
        ("agent_registry_remutate", "eval_failed", ar.REMUTATE_REVIEWER,
         "mutation_commit_remutate_requested"),
    ])
    async def test_the_reject_and_the_remutate_write_the_card_row(
            self, wired, tmp_path, tool: str, status: str, reviewer: str, action: str):
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        sha = _sha()
        try:
            clone = _clone(tmp_path / "clone")
            mine = _seed_commit(p, p.org_b, agent, sha, status, clone)
            theirs = _seed_commit(p, p.org_a, agent, sha, status, clone)
            install(RealRoutes(p.org_b, [agent]))
            with _run():
                out = await getattr(ar, tool)(commit=sha[:8])
            assert out["ok"] is True, out
            assert _row_of_card(card) == mine
            assert _commit_row(p, mine) == {"status": "rejected", "reviewed_by": reviewer,
                                            "org": p.org_b}
            assert _commit_row(p, theirs) == {"status": status, "reviewed_by": None,
                                              "org": p.org_a}
            assert _audit_lines(p, f"agent:{agent}") == [(action, p.org_b)]
        finally:
            _cleanup(p, [agent])

    async def test_the_delete_removes_the_card_row_only(self, wired, tmp_path):
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        sha = _sha()
        mine = ""
        try:
            clone = _clone(tmp_path / "clone")
            mine = _seed_commit(p, p.org_b, agent, sha, "rejected", clone)
            theirs = _seed_commit(p, p.org_a, agent, sha, "rejected", clone)
            install(RealRoutes(p.org_b, [agent]))
            with _run():
                out = await ar.agent_registry_delete_mutation(agent=agent)
            assert out["ok"] is True and out["rows_deleted"] == 1, out
            assert _row_of_card(card) == mine
            assert _commit_row(p, mine) is None
            assert _commit_row(p, theirs) == {"status": "rejected", "reviewed_by": None,
                                              "org": p.org_a}
            assert _audit_lines(p, f"pending_commit:{mine}") == [
                ("mutation_commit_deleted", p.org_b)]
        finally:
            _cleanup(p, [agent], (f"pending_commit:{mine}",))

    async def test_the_delete_refuses_a_commit_that_waits(self, wired, tmp_path):
        """The route deletes any status. The tool follows the page."""
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        sha = _sha()
        try:
            mine = _seed_commit(p, p.org_b, agent, sha, "pending", _clone(tmp_path / "c"))
            install(RealRoutes(p.org_b, [agent]))
            with _run():
                out = await ar.agent_registry_delete_mutation(commit=sha)
            assert out["ok"] is False and card.cards == []
            assert _commit_row(p, mine)["status"] == "pending"
        finally:
            _cleanup(p, [agent])

    async def test_the_dismiss_deletes_the_counted_rows_of_its_org_only(self, wired):
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        run = f"run-{uuid.uuid4().hex[:12]}"
        sha = _sha()
        try:
            _seed_event(p, p.org_b, agent, run, sha, "mutation_eval_failed")
            _seed_event(p, p.org_b, agent, run, "", "mutation_start")
            _seed_event(p, p.org_a, agent, run, sha, "mutation_eval_failed")
            routes = RealRoutes(p.org_b, [agent])
            install(routes)
            with _run():
                out = await ar.agent_registry_dismiss_mutation(commit=sha[:8])
            assert out["ok"] is True and out["rows_deleted"] == 2, out
            context = card.cards[-1]["context"]
            assert f"Run: {run}" in context and "Rows: 2" in context
            assert ("DELETE", f"/agent/mutations/audit/{run}") in routes.sent
            assert _events(p, p.org_b, run) == 0
            assert _events(p, p.org_a, run) == 1
            assert _audit_lines(p, f"run:{run}") == [("mutation_audit_dismissed", p.org_b)]
        finally:
            _cleanup(p, [agent], (f"run:{run}",))

    async def test_a_commit_with_a_newer_commit_on_top_gets_no_card(self, wired, tmp_path):
        """Round 2, finding 2. With a newer pending commit of the agent on top,
        the route resets nothing, so the tool refuses before the card."""
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        old, new = _sha(), _sha()
        try:
            clone = _clone(tmp_path / "c")
            failed = _seed_commit(p, p.org_b, agent, old, "eval_failed", clone,
                                  at="2026-12-03 09:00:00")
            _seed_commit(p, p.org_b, agent, new, "pending", clone, at="2026-12-03 10:00:00")
            install(RealRoutes(p.org_b, [agent]))
            for tool in (ar.agent_registry_remutate, ar.agent_registry_reject_mutation):
                with _run():
                    out = await tool(commit=old)
                assert out == {"ok": False, "error": ar._NOT_NEWEST}, out
            assert card.cards == []
            assert _commit_row(p, failed)["status"] == "eval_failed"
        finally:
            _cleanup(p, [agent])

    async def test_a_sha_of_another_org_gets_no_card(self, wired, tmp_path):
        """Org B cannot see the row of org A, so the tool finds no row."""
        p, card, install = wired
        agent = f"p10b2b-{uuid.uuid4().hex[:8]}"
        sha = _sha()
        try:
            theirs = _seed_commit(p, p.org_a, agent, sha, "pending", _clone(tmp_path / "c"))
            install(RealRoutes(p.org_b, [agent]))
            with _run():
                out = await ar.agent_registry_reject_mutation(commit=sha)
            assert out == {"ok": False, "error": ar._NO_COMMIT} and card.cards == []
            assert _commit_row(p, theirs)["status"] == "pending"
        finally:
            _cleanup(p, [agent])
