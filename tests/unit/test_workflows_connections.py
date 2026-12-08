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
c. A trigger that names an unmet ``member`` connection gets 422
   ``graph_invalid`` with the code ``needs_connection``
   (``invoke.NEEDS_CONNECTION``), the trigger node id and one member
   sentence. Nothing is written.
d. The same workflow publishes when the connection of the member is met. A
   ``member`` need is never met by an org row.
e. An ``org`` need fails closed (``WORKFLOW_ORG_APPROVED`` is False, owner
   decision of 2026-11-14 in ``I9.md``). It refuses with the I9b-1 sentence
   even with a connected org row, and the answer is the same whatever the
   scopes of the org row (no probe).
f. Rollback checks the snapshot it makes live, never the draft. Enable
   checks the LATEST version, never the draft and never an older version,
   for the member who published it (``published_by``). A missing version
   row refuses.
g. A hostile name cannot forge text or carry a hidden character: the grammar
   refuses it, with no echo and no read.
h. The gate takes the org of the bound tenant, never of the caller object.
j. Each route has its own sentence. An enable gives one sentence for
   ``missing`` and ``reconnect``, and refuses a publisher who left.
k. Each trigger of an old snapshot with two triggers is checked.
i. The grammar refuses a non-list, an oversize list, a duplicate, an unknown
   key, a bad ``as`` and bad ``scopes``, each with its own sentence.

**The mutations (R7).** Each ran on 2026-12-02, and each named test went red.

* M1: drop the ``connection_gate_on`` return of ``refuse_unmet_connection``.
  Red: ``test_gate_off_reads_nothing``, and the tenant test.
* M2: drop the call in ``publish_workflow``. Red: the refuse tests of
  publish.
* M3: drop the call in ``rollback_workflow``. Red: ``test_rollback_refuses``,
  the snapshot test and the hostile test.
* M4: drop the call in ``enable_workflow``. Red: ``test_enable_refuses``, the
  snapshot tests and the hostile test.
* M5: drop the ``CONNECTION_NAME_RE`` test of ``_item_problem``. Red:
  ``test_a_hostile_name_cannot_forge_text`` for each bad name.
* M6: set ``WORKFLOW_ORG_APPROVED = True``. Red:
  ``test_the_org_account_is_not_approved`` and the probe test.
* M7: drop ``"trigger"`` from ``graph._INTERNAL_VALIDATORS``. Red: each case
  of ``test_the_grammar_refuses``.
* V7: enable reads ``latest_version - 1``. Red:
  ``test_enable_reads_the_latest_version``.
* V8: enable checks ``row.graph`` (the draft). Red: both enable snapshot
  tests.
* V9: rollback checks ``row.graph`` in place of ``vrow.graph``. Red: both
  rollback snapshot tests.
* V10: enable checks the caller in place of ``published_by``. Red:
  ``test_enable_checks_the_publisher_of_the_version``.
* V11: enable checks ``{}`` when the version row is missing. Red:
  ``test_enable_refuses_a_missing_version``.
* R1: check only the first trigger of a snapshot. Red:
  ``test_each_trigger_of_an_old_snapshot_is_checked``.
* A1: drop the active-member check of an enable. Red:
  ``test_enable_refuses_a_publisher_who_left``.
* T1: an enable takes the sentences of a publish. Red: the enable tests.
* L1: check only ``triggers[:1]`` in the loop of unmet needs. Red:
  ``test_both_triggers_of_an_old_snapshot_are_checked``.
* O1: ``_member_active`` answers True on a read error. Red:
  ``test_a_failed_member_read_fails_closed``.
* P1: ``_member_active`` treats ``IdentityUnavailable`` as any error. Red:
  ``test_a_pool_timeout_asks_for_a_retry``.
* T2: ``reconnect`` takes the sentence of ``missing``. Red: the two
  ``reconnect`` cases of ``test_the_sentence_of_each_route_and_reason``.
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
AUTHOR = "author@example.test"

#: A member need and an org need (``zoho`` is an org connector).
TALLY = {"name": "mcp:tally", "as": "member"}
ZOHO = "zoho"
NONE: dict[str, Any] = {"nodes": [], "edges": []}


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
        self.params: list[dict] = []
        self.committed = False

    async def execute(self, clause: Any, params: dict | None = None) -> Any:
        self.statements.append(str(clause))
        self.params.append(params or {})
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
    """A stand-in for ``resolve.met_connections``. ``org`` is the org rows,
    and ``members`` maps a viewer to the rows of that viewer."""

    def __init__(self) -> None:
        self.org: dict[str, Any] = {}
        self.members: dict[str, dict[str, Any]] = {}
        self.calls: list[str] = []

    async def __call__(self, db: Any, *, viewer: str) -> Met:
        self.calls.append(viewer)
        return Met(org=self.org, member=self.members.get(viewer, {}))


ROW = (frozenset(),)


@pytest.fixture
def met(monkeypatch: pytest.MonkeyPatch) -> _Met:
    fake = _Met()
    monkeypatch.setattr(package_resolve, "met_connections", fake)
    return fake


#: The members that the stand-in of ``is_active_member`` says are NOT active.
INACTIVE: set[str] = set()


@pytest.fixture(autouse=True)
def active(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    """A stand-in for ``acb_auth.access.is_active_member``. It records each
    ask, and answers False for a member in :data:`INACTIVE`."""
    asks: list[tuple[str, Any]] = []
    INACTIVE.clear()

    async def fake(member: str, org: Any) -> bool:
        asks.append((member, org))
        return member not in INACTIVE

    monkeypatch.setattr(publish, "is_active_member", fake)
    return asks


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
    db = _Db([_wf(graph), [], SimpleNamespace(published_by=None, published_at=None), None])
    _install(monkeypatch, db)
    try:
        return db, gate(publish.publish_workflow("w1", user=USER), org)
    except HTTPException as exc:
        return db, exc


def _wrote(db: _Db) -> bool:
    return any("INSERT INTO workflow_versions" in s or "UPDATE workflows" in s
               for s in db.statements)


#: The sentence of each route for ``missing`` and for ``reconnect``.
_TEXT = {
    "publish": (publish.CONNECTION_REFUSAL, publish.PUBLISH_RECONNECT),
    "rollback": (publish.ROLLBACK_REFUSAL, publish.ROLLBACK_RECONNECT),
    "enable": (publish.ENABLE_REFUSAL, publish.ENABLE_REFUSAL),
}


def _issue(message: str, node: str = "start") -> dict[str, Any]:
    return {"error": "graph_invalid", "issues": [{
        "code": invoke.NEEDS_CONNECTION, "message": message, "node_id": node}]}


def _refusal(name: str, route: str = "publish", reason: str = "missing") -> dict[str, Any]:
    text = _TEXT[route][1 if reason == "reconnect" else 0]
    return _issue(text.format(name=name))


def _org_refusal() -> dict[str, Any]:
    return {"error": "graph_invalid", "issues": [{
        "code": invoke.NEEDS_CONNECTION, "message": invoke.ORG_APPROVAL_TEXT,
        "node_id": "start",
    }]}


# ── a, b, h. The gate and the reads ─────────────────────────────────────────


def test_gate_off_reads_nothing(gate, met, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    db, out = _publish(gate, monkeypatch, _graph([ZOHO, TALLY]))
    assert out["status"] == "published" and met.calls == []
    assert len(db.statements) == 4  # the load, the modules, the INSERT, the UPDATE


@pytest.mark.parametrize("graph", [_graph(key=False), _graph([])])
def test_no_connection_reads_nothing(gate, met, monkeypatch, graph) -> None:
    _, out = _publish(gate, monkeypatch, graph)
    assert out["status"] == "published" and met.calls == []


def test_the_gate_reads_the_bound_tenant_not_the_caller(gate, met, monkeypatch) -> None:
    """The caller object says org A, which is listed. The bound tenant is org
    B, which is not. So nothing is read, and the publish goes on."""
    _, out = _publish(gate, monkeypatch, _graph([TALLY]), org=OTHER_ORG)
    assert out["status"] == "published" and met.calls == []


# ── c, d. Refuse, then publish when met ─────────────────────────────────────


def test_an_unmet_connection_refuses_the_publish(gate, met, monkeypatch) -> None:
    db, out = _publish(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.status_code == 422
    assert out.detail == _refusal("mcp:tally")
    assert met.calls == [USER.email]
    assert not _wrote(db)


def test_a_met_connection_publishes(gate, met, monkeypatch) -> None:
    """The done-when: the same workflow refuses, then publishes after the
    connection of the publisher is met."""
    graph = _graph([TALLY])
    _, out = _publish(gate, monkeypatch, graph)
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally")
    met.members[USER.email] = {"mcp:tally": ROW}
    db, out = _publish(gate, monkeypatch, graph)
    assert out["status"] == "published" and _wrote(db)


def test_a_member_need_is_not_met_by_an_org_row_or_another_member(gate, met,
                                                                  monkeypatch) -> None:
    met.org = {"mcp:tally": ROW}
    met.members["mate@example.test"] = {"mcp:tally": ROW}
    _, out = _publish(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally")


def test_the_code_is_the_one_code_of_i1a() -> None:
    assert publish._needs_connection_code() == invoke.NEEDS_CONNECTION == "needs_connection"


# ── e. The org account fails closed ─────────────────────────────────────────


def test_the_org_account_is_not_approved(gate, met, monkeypatch) -> None:
    """The one switch is False (owner decision of 2026-11-14, ``I9.md``). An
    ``org`` need refuses at publish, rollback and enable, even with a
    connected org row."""
    assert publish.WORKFLOW_ORG_APPROVED is False
    met.org = {ZOHO: ROW}
    for run in (_publish, _rollback, _enable):
        db, out = run(gate, monkeypatch, _graph([ZOHO]))
        assert isinstance(out, HTTPException) and out.detail == _org_refusal(), run
        assert not _wrote(db)


def test_an_org_need_gives_no_probe_of_the_scopes(gate, met, monkeypatch) -> None:
    """I9b-1: the approval test comes first. A need for a scope that the org
    row holds and a need for one that it does not hold get the SAME answer."""
    met.org = {ZOHO: (frozenset({"ZohoCRM.modules.READ"}),)}
    answers = []
    for scope in ("ZohoCRM.settings.ALL", "ZohoCRM.modules.READ"):
        _, out = _publish(gate, monkeypatch, _graph([{"name": ZOHO, "scopes": [scope]}]))
        assert isinstance(out, HTTPException)
        answers.append(out.detail)
    assert answers[0] == answers[1] == _org_refusal()


# ── f. Rollback and enable check the version they make live ────────────────


def _rollback(gate: Any, monkeypatch: pytest.MonkeyPatch, snapshot: Any,
              draft: Any = None) -> tuple[_Db, Any]:
    vrow = SimpleNamespace(serialized={"entry": "start", "blocks": []}, graph=snapshot)
    draft = snapshot if draft is None else draft
    db = _Db([_wf(draft, status="published", latest_version=3), vrow, None, None, []])
    _install(monkeypatch, db)
    try:
        return db, gate(publish.rollback_workflow("w1", 2, user=USER))
    except HTTPException as exc:
        return db, exc


def test_rollback_refuses(gate, met, monkeypatch) -> None:
    db, out = _rollback(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", "rollback")
    assert not _wrote(db) and met.calls == [USER.email]
    met.members[USER.email] = {"mcp:tally": ROW}
    db, out = _rollback(gate, monkeypatch, _graph([TALLY]))
    assert out["version"] == 4 and _wrote(db)


def test_rollback_checks_the_snapshot_not_the_draft(gate, met, monkeypatch) -> None:
    _, out = _rollback(gate, monkeypatch, _graph([TALLY]), draft=NONE)
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", "rollback")
    db, out = _rollback(gate, monkeypatch, NONE, draft=_graph([TALLY]))
    assert out["version"] == 4 and _wrote(db)


def _enable(gate: Any, monkeypatch: pytest.MonkeyPatch, snapshot: Any, draft: Any = None,
            org: str | None = ORG, missing: bool = False) -> tuple[_Db, Any]:
    draft = snapshot if draft is None else draft
    snap = None if missing else SimpleNamespace(graph=snapshot, published_by=AUTHOR)
    db = _Db([_wf(draft, status="disabled", latest_version=4), snap, None])
    _install(monkeypatch, db)
    monkeypatch.setattr(publish.stop_flag, "stop_on", lambda _org: False)
    try:
        return db, gate(publish.enable_workflow("w1", user=USER), org)
    except HTTPException as exc:
        return db, exc


def test_enable_refuses(gate, met, monkeypatch) -> None:
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", "enable")
    assert not _wrote(db)
    met.members[AUTHOR] = {"mcp:tally": ROW}
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert out["status"] == "published" and _wrote(db)


def test_enable_checks_the_publisher_of_the_version(gate, met, monkeypatch) -> None:
    """The caller has the row, and the publisher of the version does not.
    The enable refuses, because the version runs for its publisher."""
    met.members[USER.email] = {"mcp:tally": ROW}
    _, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", "enable")
    assert met.calls == [AUTHOR]


def test_enable_checks_the_snapshot_not_the_draft(gate, met, monkeypatch) -> None:
    _, out = _enable(gate, monkeypatch, _graph([TALLY]), draft=NONE)
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", "enable")
    db, out = _enable(gate, monkeypatch, NONE, draft=_graph([TALLY]))
    assert out["status"] == "published" and _wrote(db)


def test_enable_reads_the_latest_version(gate, met, monkeypatch) -> None:
    db, _ = _enable(gate, monkeypatch, NONE)
    [params] = [p for s, p in zip(db.statements, db.params, strict=True)
                if "FROM workflow_versions" in s]
    assert params == {"wid": "w1", "v": 4}


def test_enable_refuses_a_missing_version(gate, met, monkeypatch) -> None:
    db, out = _enable(gate, monkeypatch, NONE, missing=True)
    assert isinstance(out, HTTPException) and out.status_code == 409
    assert out.detail == publish.MISSING_VERSION and not _wrote(db)


def test_enable_with_the_gate_off_reads_no_version(gate, met, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert out["status"] == "published" and met.calls == []
    assert not any("workflow_versions" in s for s in db.statements)


# ── j. The sentence of each route, and the publisher who left ─────────────


@pytest.mark.parametrize(("route", "reason"), [
    ("publish", "missing"), ("publish", "reconnect"),
    ("rollback", "missing"), ("rollback", "reconnect"),
    ("enable", "missing"), ("enable", "reconnect"),
])
def test_the_sentence_of_each_route_and_reason(gate, met, monkeypatch, route, reason) -> None:
    """A ``reconnect`` (a row that lacks a scope) gets its own sentence on a
    publish and a rollback. An enable gives one sentence for both, because
    the rows are of the publisher and not of the caller."""
    need = {"name": "mcp:tally", "as": "member", "scopes": ["read"]}
    if reason == "reconnect":
        rows = {"mcp:tally": (frozenset({"write"}),)}
        met.members[USER.email] = rows
        met.members[AUTHOR] = rows
    run = {"publish": _publish, "rollback": _rollback, "enable": _enable}[route]
    _, out = run(gate, monkeypatch, _graph([need]))
    assert isinstance(out, HTTPException) and out.detail == _refusal("mcp:tally", route, reason)
    message = out.detail["issues"][0]["message"]
    assert ("cannot publish" in message or "publish again" in message) == (route == "publish")
    assert ("go back" in message) == (route == "rollback")
    assert ("member who published" in message) == (route == "enable")
    assert AUTHOR not in message and USER.email not in message


def test_the_enable_sentence_hides_whether_the_publisher_has_a_row(gate, met,
                                                                   monkeypatch) -> None:
    need = {"name": "mcp:tally", "as": "member", "scopes": ["read"]}
    _, none = _enable(gate, monkeypatch, _graph([need]))
    met.members[AUTHOR] = {"mcp:tally": (frozenset({"write"}),)}
    _, fewer = _enable(gate, monkeypatch, _graph([need]))
    assert isinstance(none, HTTPException) and isinstance(fewer, HTTPException)
    assert none.detail == fewer.detail


def test_enable_refuses_a_publisher_who_left(gate, met, monkeypatch, active) -> None:
    """The rows of a removed member can stay connected. The enable asks the
    one reader of an active member first, in the bound org, and reads no row."""
    met.members[AUTHOR] = {"mcp:tally": ROW}
    INACTIVE.add(AUTHOR)
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _issue(publish.ENABLE_INACTIVE)
    assert active == [(AUTHOR, ORG)] and met.calls == [] and not _wrote(db)
    INACTIVE.clear()
    _, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert out["status"] == "published"


def test_publish_and_rollback_ask_no_member_reader(gate, met, monkeypatch, active) -> None:
    met.members[USER.email] = {"mcp:tally": ROW}
    for run in (_publish, _rollback):
        _, out = run(gate, monkeypatch, _graph([TALLY]))
        assert not isinstance(out, HTTPException)
    assert active == []


def test_each_trigger_of_an_old_snapshot_is_checked(gate, met, monkeypatch) -> None:
    """An old snapshot can hold two trigger nodes. A rollback and an enable
    check each one, so a need in the second trigger refuses too."""
    two = {"nodes": [
        {"id": "first", "type": "trigger", "data": {"config": {}}},
        {"id": "second", "type": "trigger", "data": {"config": {"connections": [TALLY]}}},
    ], "edges": []}
    for route, run in (("rollback", _rollback), ("enable", _enable)):
        _, out = run(gate, monkeypatch, two)
        assert isinstance(out, HTTPException), route
        assert out.detail == _issue(_TEXT[route][0].format(name="mcp:tally"), "second")


def test_both_triggers_of_an_old_snapshot_are_checked(gate, met, monkeypatch) -> None:
    """Both triggers name a connection. The first is met and the second is
    not, so the rollback and the enable refuse on the second trigger."""
    other = {"name": "mcp:other", "as": "member"}
    two = {"nodes": [
        {"id": "first", "type": "trigger", "data": {"config": {"connections": [other]}}},
        {"id": "second", "type": "trigger", "data": {"config": {"connections": [TALLY]}}},
    ], "edges": []}
    met.members[USER.email] = {"mcp:other": ROW}
    met.members[AUTHOR] = {"mcp:other": ROW}
    for route, run in (("rollback", _rollback), ("enable", _enable)):
        _, out = run(gate, monkeypatch, two)
        assert isinstance(out, HTTPException), route
        assert out.detail == _issue(_TEXT[route][0].format(name="mcp:tally"), "second")


def test_a_failed_member_read_fails_closed(gate, met, monkeypatch) -> None:
    """A read error of ``is_active_member`` answers False, so the enable
    refuses as for a publisher who left. It never passes."""
    async def broken(member: str, org: Any) -> bool:
        raise RuntimeError("the read broke")

    monkeypatch.setattr(publish, "is_active_member", broken)
    met.members[AUTHOR] = {"mcp:tally": ROW}
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.detail == _issue(publish.ENABLE_INACTIVE)
    assert met.calls == [] and not _wrote(db)


def test_a_pool_timeout_asks_for_a_retry(gate, met, monkeypatch) -> None:
    """``IdentityUnavailable`` is a fault on our side. The enable answers 503
    with a retry sentence and ``Retry-After``, and never says that the
    publisher left."""
    from acb_auth.access import IdentityUnavailable

    async def timeout(member: str, org: Any) -> bool:
        raise IdentityUnavailable("pool timeout")

    monkeypatch.setattr(publish, "is_active_member", timeout)
    db, out = _enable(gate, monkeypatch, _graph([TALLY]))
    assert isinstance(out, HTTPException) and out.status_code == 503
    assert out.detail == publish.PUBLISHER_CHECK_UNAVAILABLE
    assert out.headers == {"Retry-After": "2"}
    assert "no longer" not in out.detail and met.calls == [] and not _wrote(db)


# ── g. A hostile name ───────────────────────────────────────────────────────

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


# ── i. The grammar ──────────────────────────────────────────────────────────

_NAME = "connection 1 of the trigger is not mcp:<server> or a provider id, such as zoho"
_KEY = "connection 1 of the trigger has a key that is not name, as or scopes"
_AS = "the as of connection 1 of the trigger must be org or member"
_SCOPES = ("the scopes of connection 1 of the trigger must be a list of at most 16 words "
           "with no space, each once")


@pytest.mark.parametrize(("connections", "message"), [
    ("zoho", "the connections of a trigger must be a list of names"),
    ({"name": "zoho"}, "the connections of a trigger must be a list of names"),
    (["mcp:" + f"s{i}" for i in range(33)],
     "a trigger names at most 32 connections — remove the extra ones"),
    (["zoho", "zoho"], "the trigger names a connection twice — remove the copy"),
    ([{"name": "zoho", "as": "everyone"}], _AS),
    ([{"name": "zoho", "x": 1}], _KEY),
    ([{"name": "zoho", "scopes": "read"}], _SCOPES),
    ([{"name": "zoho", "scopes": ["a b"]}], _SCOPES),
    ([{"name": "zoho", "scopes": ["read", "read"]}], _SCOPES),
    ([{"name": "zoho", "scopes": [f"s{i}" for i in range(17)]}], _SCOPES),
    ([{"name": "Zoho"}], _NAME),
    ([42], _NAME),
    ([None], _NAME),
])
def test_the_grammar_refuses(connections, message) -> None:
    issues = engine_graph.validate_graph(_graph(connections))
    assert [(i.code, i.message) for i in issues] == [
        (engine_graph.CONNECTIONS_INVALID, message)], issues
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
