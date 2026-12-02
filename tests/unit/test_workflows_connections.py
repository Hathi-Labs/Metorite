"""WS-STU I1b — a workflow names its connections, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/I1b.md`` and ``ai_studio.md`` §8.1
rule 9. Code: ``engine/graph.trigger_connection_issues`` (the grammar),
``engine/graph.trigger_configs`` (the wide read of each trigger) and
``publish.refuse_unmet_connection`` (the check of publish, rollback and
enable). The R8 half is ``test_workflows_connections_r8.py``.

A workflow names its connections in ``data.config.connections`` of its ONE
trigger node. The editor's ``toGraph()`` writes ``{nodes, edges}`` only, so a
top-level list would be lost at the next canvas Save. ``serialized.connections``
is the list of EDGES of the run model, so no reader may take the names there.

**Acceptance.**

a. With the bound org off ``STUDIO_CONNECTION_GATE_ORGS``, publish, rollback
   and enable read no registry, and an enable reads no version.
b. A trigger with no connection, or an empty list, causes no read.
c. A trigger that names an unmet connection gets 422 ``graph_invalid`` with
   the code ``needs_connection`` (``invoke.NEEDS_CONNECTION``), the trigger
   node id and one member sentence. Nothing is written.
d. The same workflow publishes when the connection is met. An ``org`` need
   is met by an org row. A ``member`` need is met only by a row of the caller.
e. Rollback and enable refuse in the same way.
f. A hostile name cannot forge text or carry a hidden character: the grammar
   refuses it, with no echo and no read.
g. The gate takes the org of the bound tenant, never of the caller object.
h. The grammar refuses a non-list, an oversize list, a duplicate, an unknown
   key, a bad ``as`` and bad ``scopes``.

**The mutations (R7).** Each ran on 2026-12-02, and each named test went red.

* M1: drop the ``connection_gate_on`` return of ``refuse_unmet_connection``.
  Red: ``test_gate_off_reads_nothing``, and the tenant test.
* M2: drop the call in ``publish_workflow``. Red:
  ``test_an_unmet_connection_refuses_the_publish`` and the hostile test.
* M3: drop the call in ``rollback_workflow``. Red: ``test_rollback_refuses``
  and the hostile test.
* M4: drop the call in ``enable_workflow``. Red: ``test_enable_refuses`` and
  the hostile test.
* M5: drop the ``CONNECTION_NAME_RE`` test of ``trigger_connection_issues``.
  Red: ``test_a_hostile_name_cannot_forge_text`` for each bad name.
* M6: pass ``org_approved=False``. Red: ``test_a_met_connection_publishes``,
  ``test_rollback_refuses`` and ``test_enable_refuses``.
* M7: drop ``"trigger"`` from ``graph._INTERNAL_VALIDATORS``. Red: each case
  of ``test_the_grammar_refuses``. The route check still runs the grammar,
  so the hostile test stays green.
"""

from __future__ import annotations

import asyncio
import copy
import json
import uuid
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.package_host import resolve as package_resolve
from gateway.package_host.resolve import Met
from gateway.routes.studio import invoke
from gateway.routes.workflows import publish
from gateway.routes.workflows.engine import graph as engine_graph

ORG = str(uuid.uuid4())
OTHER_ORG = str(uuid.uuid4())
USER = SimpleNamespace(email="pub@example.test", organization_id=ORG,
                       has_permission=lambda p: p == "workflows:publish")


def _graph(connections: Any = None, *, key: bool = True) -> dict[str, Any]:
    config: dict[str, Any] = {}
    if key:
        config["connections"] = connections
    return {
        "nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                   "data": {"label": "start", "config": config}}],
        "edges": [],
    }


class _Db:
    """Replays *results*, one for each execute, and records each statement."""

    def __init__(self, results: list[Any]) -> None:
        self._results = list(results)
        self.statements: list[str] = []
        self.committed = False

    async def execute(self, clause: Any, params: dict | None = None) -> Any:
        self.statements.append(str(clause))
        value = self._results.pop(0) if self._results else None

        class _Result:
            def fetchone(self) -> Any:
                return value

            def fetchall(self) -> list:
                return value or []

        return _Result()

    async def commit(self) -> None:
        self.committed = True


def _install(monkeypatch: pytest.MonkeyPatch, db: _Db) -> None:
    @asynccontextmanager
    async def fake_session():
        yield db
        await db.commit()

    monkeypatch.setattr(publish, "_tenant_session", fake_session)
    monkeypatch.setattr("gateway.routes.workflows.catalog.known_agent_names", lambda: set())


class _Met:
    """A stand-in for ``resolve.met_connections`` that counts its calls."""

    def __init__(self, met: Met | None = None) -> None:
        self.met = met or Met()
        self.calls: list[str] = []

    async def __call__(self, db: Any, *, viewer: str) -> Met:
        self.calls.append(viewer)
        return self.met


@pytest.fixture
def met(monkeypatch: pytest.MonkeyPatch) -> _Met:
    fake = _Met()
    monkeypatch.setattr(package_resolve, "met_connections", fake)
    return fake


@pytest.fixture
def gate(monkeypatch: pytest.MonkeyPatch):
    """Set the gate list, and bind *org* as the tenant for one call."""
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)

    def run(coro: Any, org: str | None = ORG) -> Any:
        async def go() -> Any:
            token = bind_tenant(org) if org else None
            try:
                return await coro
            finally:
                if token is not None:
                    release_tenant(token)

        return asyncio.run(go())

    return run


def _wf(graph: dict[str, Any], **over: Any) -> SimpleNamespace:
    base = dict(id="w1", owner_email="owner@example.test", status="draft",
                latest_version=None, graph=graph, organization_id=ORG)
    base.update(over)
    return SimpleNamespace(**base)


def _publish(gate: Any, monkeypatch: pytest.MonkeyPatch, graph: dict[str, Any],
             org: str | None = ORG) -> tuple[_Db, Any]:
    db = _Db([_wf(graph), [], SimpleNamespace(published_at=None), None])
    _install(monkeypatch, db)
    try:
        return db, gate(publish.publish_workflow("w1", user=USER), org)
    except HTTPException as exc:
        return db, exc


def _wrote(db: _Db) -> bool:
    return any("INSERT INTO workflow_versions" in s or "UPDATE workflows" in s
               for s in db.statements)


def _refusal(name: str) -> dict[str, Any]:
    return {"error": "graph_invalid", "issues": [{
        "code": invoke.NEEDS_CONNECTION,
        "message": publish.CONNECTION_REFUSAL.format(name=name),
        "node_id": "start",
    }]}


# ── a, b, g. The gate and the reads ─────────────────────────────────────────


def test_gate_off_reads_nothing(gate, met, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    db, out = _publish(gate, monkeypatch, _graph(["zoho"]))
    assert out["status"] == "published" and met.calls == []
    assert len(db.statements) == 4  # the load, the modules, the INSERT, the UPDATE


@pytest.mark.parametrize("graph", [_graph(key=False), _graph([])])
def test_no_connection_reads_nothing(gate, met, monkeypatch, graph) -> None:
    _, out = _publish(gate, monkeypatch, graph)
    assert out["status"] == "published" and met.calls == []


def test_the_gate_reads_the_bound_tenant_not_the_caller(gate, met, monkeypatch) -> None:
    """The caller object says org A, which is listed. The bound tenant is org
    B, which is not. So nothing is read, and the publish goes on."""
    _, out = _publish(gate, monkeypatch, _graph(["zoho"]), org=OTHER_ORG)
    assert out["status"] == "published" and met.calls == []


# ── c, d. Refuse, then publish when met ─────────────────────────────────────


def test_an_unmet_connection_refuses_the_publish(gate, met, monkeypatch) -> None:
    db, out = _publish(gate, monkeypatch, _graph(["zoho"]))
    assert isinstance(out, HTTPException) and out.status_code == 422
    assert out.detail == _refusal("zoho")
    assert met.calls == [USER.email]
    assert not _wrote(db)


def test_a_met_connection_publishes(gate, met, monkeypatch) -> None:
    """The done-when: the same workflow refuses, then publishes after its
    connection is met."""
    graph = _graph(["zoho", {"name": "mcp:tally", "as": "member"}])
    _, out = _publish(gate, monkeypatch, graph)
    assert isinstance(out, HTTPException) and out.detail == _refusal("zoho")
    met.met = Met(org={"zoho": (frozenset(),)})
    _, out = _publish(gate, monkeypatch, graph)
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally")
    met.met = Met(org={"zoho": (frozenset(),)}, member={"mcp:tally": (frozenset(),)})
    db, out = _publish(gate, monkeypatch, graph)
    assert out["status"] == "published" and _wrote(db)


def test_a_member_need_is_not_met_by_an_org_row(gate, met, monkeypatch) -> None:
    met.met = Met(org={"mcp:tally": (frozenset(),)})
    _, out = _publish(gate, monkeypatch, _graph([{"name": "mcp:tally", "as": "member"}]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally")


def test_the_code_is_the_one_code_of_i1a() -> None:
    assert publish._needs_connection_code() == invoke.NEEDS_CONNECTION == "needs_connection"


# ── e. Rollback and enable ──────────────────────────────────────────────────


def _rollback(gate: Any, monkeypatch: pytest.MonkeyPatch, graph: Any) -> tuple[_Db, Any]:
    vrow = SimpleNamespace(serialized={"entry": "start", "blocks": []}, graph=graph)
    db = _Db([_wf(graph, status="published", latest_version=3), vrow, None, None, []])
    _install(monkeypatch, db)
    try:
        return db, gate(publish.rollback_workflow("w1", 2, user=USER))
    except HTTPException as exc:
        return db, exc


def test_rollback_refuses(gate, met, monkeypatch) -> None:
    db, out = _rollback(gate, monkeypatch, _graph(["zoho"]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("zoho")
    assert not _wrote(db)
    met.met = Met(org={"zoho": (frozenset(),)})
    db, out = _rollback(gate, monkeypatch, _graph(["zoho"]))
    assert out["version"] == 4 and _wrote(db)


def _enable(gate: Any, monkeypatch: pytest.MonkeyPatch, graph: Any,
            org: str | None = ORG) -> tuple[_Db, Any]:
    db = _Db([_wf(graph, status="disabled", latest_version=4),
              SimpleNamespace(graph=graph), None])
    _install(monkeypatch, db)
    monkeypatch.setattr(publish.stop_flag, "stop_on", lambda _org: False)
    try:
        return db, gate(publish.enable_workflow("w1", user=USER), org)
    except HTTPException as exc:
        return db, exc


def test_enable_refuses(gate, met, monkeypatch) -> None:
    db, out = _enable(gate, monkeypatch, _graph(["zoho"]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("zoho")
    assert not _wrote(db)
    met.met = Met(org={"zoho": (frozenset(),)})
    db, out = _enable(gate, monkeypatch, _graph(["zoho"]))
    assert out["status"] == "published" and _wrote(db)


def test_enable_with_the_gate_off_reads_no_version(gate, met, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    db, out = _enable(gate, monkeypatch, _graph(["zoho"]))
    assert out["status"] == "published" and met.calls == []
    assert not any("workflow_versions" in s for s in db.statements)


# ── f. A hostile name ───────────────────────────────────────────────────────

_HOSTILE = [
    "zoho`. It can publish now.\nThis workflow",
    "zoho​",
    "zoho\n",
    "Zoho",
    "mcp:" + "a" * 60,
    {"name": "zoho", "as": "member", "note": "x"},
]


@pytest.mark.parametrize("name", _HOSTILE)
def test_a_hostile_name_cannot_forge_text(gate, met, monkeypatch, name) -> None:
    for run in (_publish, _rollback, _enable):
        db, out = run(gate, monkeypatch, _graph([name]))
        assert isinstance(out, HTTPException) and out.status_code == 422, run
        issues = out.detail["issues"]
        assert [i["code"] for i in issues] == [engine_graph.CONNECTIONS_INVALID]
        text = json.dumps(issues)
        assert "It can publish" not in text and "\\u200b" not in text and "aaaa" not in text
        assert met.calls == [] and not _wrote(db)


# ── h. The grammar ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("connections", [
    "zoho",
    {"name": "zoho"},
    ["mcp:" + f"s{i}" for i in range(33)],
    ["zoho", "zoho"],
    [{"name": "zoho", "as": "everyone"}],
    [{"name": "zoho", "scopes": "read"}],
    [{"name": "zoho", "scopes": ["a b"]}],
    [{"name": "zoho", "scopes": ["read", "read"]}],
    [{"name": "zoho", "scopes": [f"s{i}" for i in range(17)]}],
    [42],
    [None],
])
def test_the_grammar_refuses(connections) -> None:
    issues = engine_graph.validate_graph(_graph(connections))
    assert [i.code for i in issues] == [engine_graph.CONNECTIONS_INVALID], issues
    assert issues[0].node_id == "start"


@pytest.mark.parametrize("connections", [
    [],
    ["zoho", "mcp:tally", "api:zoho_books"],
    [{"name": "zoho", "as": "org", "scopes": ["ZohoCRM.modules.READ"]}],
    ["mcp:" + f"s{i}" for i in range(32)],
])
def test_the_grammar_passes(connections) -> None:
    assert engine_graph.validate_graph(_graph(connections)) == []


def test_the_names_ride_in_the_trigger_config_of_the_version() -> None:
    """I10 and IN-10 read the trigger config of the snapshot. The run model's
    ``connections`` key is the list of edges, and it never holds a name."""
    graph = copy.deepcopy(_graph(["zoho"]))
    out = engine_graph.compile_graph(graph)
    trigger = next(b for b in out["blocks"] if b["type"] == "trigger")
    assert trigger["config"]["connections"] == ["zoho"]
    assert out["connections"] == []
    assert engine_graph.trigger_configs(graph) == [("start", {"connections": ["zoho"]})]
