"""WS-STU I10b-1 — the pause of a live trigger, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/I10b.md``. Code: ``publish.pause_facts``,
``publish.trigger_pause`` and the shared core ``publish._first_unmet_trigger``,
and the six doors that start a run: ``scheduler._scan_org`` (schedule),
``triggers.dispatch_event`` (event), ``hooks.workflow_hook`` (hook),
``runs.run_workflow`` (manual), ``service.run_published_workflow`` (agent)
and ``scheduler.scan_due_timers`` (timer). The R8 half is
``test_workflows_trigger_pause_r8.py``.

**Acceptance.**

a. With the org off ``STUDIO_CONNECTION_GATE_ORGS``, each of the six doors
   sends no new SQL, opens no session for the check and makes no member read.
b. A paused schedule claims its tick and writes no run row. A fault of the
   check writes one ``cancelled`` row with the fixed reason.
c. A paused event starts nothing and raises nothing. A fault skips it.
d. A paused hook answers 409 with no provider name, after the signature
   check. It does not start a run.
e. A paused manual run answers 409 with the pause sentence and " Nothing
   ran.". A Test of the draft is not paused.
f. A paused agent run returns the error.
g. A paused timer is disarmed, and it is not armed again while it is paused.
h. A publisher who left pauses the trigger.
i. One shared core: the refusal of an enable and the pause both call
   ``_first_unmet_trigger``.
j. An org need gives the same sentence with and without a connected org row.

**The mutations (R7).** Each ran on 2026-12-05, and each named test went red.

* M1: drop the ``connection_gate_on`` return of ``trigger_pause``. Red:
  ``test_the_gate_off_check_reads_nothing``.
* M2: the schedule door skips the check. Red:
  ``test_a_paused_schedule_claims_its_tick_and_writes_no_row``.
* M3: the shared core ignores an ``org_approval`` reason. Red:
  ``test_an_org_need_pauses_with_one_sentence`` here, and
  ``test_the_org_account_is_not_approved`` of
  ``test_workflows_connections.py``.
* M5: ``trigger_pause`` calls ``is_active_member`` without ``strict=True``.
  Red: the four ``test_a_read_error_of_the_real_reader_*`` tests, and
  ``test_a_paused_schedule_claims_its_tick_and_writes_no_row``.
* M4: the timer scan skips ``_timer_paused``. Red:
  ``test_a_paused_timer_is_disarmed_and_not_armed_again``, the fault test of
  the timer, and the timer test of the R8 half.
"""

from __future__ import annotations

import asyncio
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth.access import IdentityUnavailable
from acb_common import get_settings
from acb_common.db import bind_tenant, release_tenant
from fastapi import HTTPException
from gateway.connections.labels import provider_label
from gateway.package_host import resolve as package_resolve
from gateway.package_host.resolve import Met
from gateway.routes.workflows import (
    hooks,
    publish,
    runs,
    scheduler,
    service,
    triggers,
    unattended,
)
from starlette.requests import Request

ORG = str(uuid.uuid4())
PUB = "pub@example.test"
MEMBER_NEED = {"name": "mcp:tally", "as": "member"}
ORG_NEED = "mcp:ledger"
ROW = (frozenset(),)
SERIALIZED = {"entry": "start", "blocks": []}
PAUSED = publish.PAUSED_TEXT.format(label=provider_label("mcp:tally"))


def _graph(connections: Any) -> dict[str, Any]:
    return {"nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                       "data": {"label": "start", "config": {"connections": connections}}}],
            "edges": []}


class _Db:
    """A session that answers each statement by its text, and records it."""

    def __init__(self, world: _World) -> None:
        self.w = world

    async def execute(self, clause: Any, params: dict | None = None) -> Any:
        sql = str(clause)
        self.w.statements.append(sql)
        value: Any = None
        count = 1
        if "published_by FROM workflow_versions" in sql:
            value = self.w.version
        elif "FROM workflow_triggers t" in sql and "kind = 'schedule'" in sql:
            value = [self.w.schedule_row]
        elif "FROM workflow_triggers t" in sql and "kind = 'event'" in sql:
            value = [self.w.event_row]
        elif "WHERE hook_token" in sql:
            value = self.w.hook_row
        elif "kind = 'webhook'" in sql:
            value = SimpleNamespace(config={})
        elif "FROM workflows" in sql and "lower(name)" in sql:
            value = [self.w.agent_row]

        class _Result:
            rowcount = count

            def fetchone(self) -> Any:
                return value

            def fetchall(self) -> list:
                return value or []

            def first(self) -> Any:
                return value

        return _Result()


class _World:
    """The fakes of one case: the version, the met set and the member read."""

    def __init__(self) -> None:
        self.statements: list[str] = []
        self.sessions: list[str] = []
        self.version: Any = SimpleNamespace(graph=_graph([MEMBER_NEED]), published_by=PUB)
        self.met_org: dict[str, Any] = {}
        self.met_member: dict[str, Any] = {}
        self.inactive = False
        self.member_fault: Exception | None = None
        self.member_asks: list[tuple[str, str]] = []
        self.strict: list[bool] = []
        self.met_asks: list[str] = []
        self.started: list[dict[str, Any]] = []
        self.skipped: list[dict[str, Any]] = []
        now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
        self.now = now
        self.schedule_row = SimpleNamespace(
            trigger_id="t1", config={"cron": "* * * * *"},
            last_fired_at=datetime(2026, 12, 5, 11, 58, tzinfo=UTC), workflow_id="w1",
            name="Nightly", latest_version=3, variables={}, organization_id=ORG)
        self.event_row = SimpleNamespace(
            config={"source": "r8x", "event_type": "lead.created"}, workflow_id="w1",
            name="On lead", owner_email=PUB, latest_version=3, variables={})
        self.hook_row = SimpleNamespace(
            id="w1", name="Hooked", status="published", latest_version=3, variables={},
            organization_id=ORG)
        self.agent_row = SimpleNamespace(id="w1", name="Agent wf", latest_version=3,
                                         variables={})

    def db(self) -> _Db:
        return _Db(self)

    def session(self, where: str) -> Any:
        @asynccontextmanager
        async def fake(org: str | None = None) -> Any:
            self.sessions.append(where)
            yield self.db()

        return fake

    def pause_sql(self) -> list[str]:
        return [s for s in self.statements if "published_by FROM workflow_versions" in s]


@pytest.fixture
def w(monkeypatch: pytest.MonkeyPatch) -> _World:
    world = _World()
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", ORG)
    monkeypatch.setattr(unattended, "get_settings",
                        lambda: SimpleNamespace(workflow_unattended_orgs=ORG))

    async def active(member: str, org: str, *, strict: bool = False) -> bool:
        world.strict.append(strict)
        world.member_asks.append((member, org))
        if world.member_fault is not None:
            raise world.member_fault
        return not world.inactive

    async def met(db: Any, *, viewer: str) -> Met:
        world.met_asks.append(viewer)
        return Met(org=world.met_org,
                   member=world.met_member if viewer == PUB else {})

    async def version(*_a: Any) -> dict[str, Any]:
        return dict(SERIALIZED)

    async def start(**kw: Any) -> str:
        world.started.append(kw)
        return "run-1"

    async def skipped(**kw: Any) -> str:
        world.skipped.append(kw)
        return "run-x"

    async def orgs() -> list[str]:
        return [ORG]

    monkeypatch.setattr(publish, "is_active_member", active)
    monkeypatch.setattr(package_resolve, "met_connections", met)
    monkeypatch.setattr(publish, "_tenant_session", world.session("check"))
    for mod in (scheduler, triggers, hooks, runs, service):
        monkeypatch.setattr(mod, "_tenant_session", world.session("door"))
        monkeypatch.setattr(mod, "load_version_serialized", version)
        monkeypatch.setattr(mod, "start_run", start)
    monkeypatch.setattr(scheduler, "record_skipped_run", skipped)
    monkeypatch.setattr(scheduler, "_organization_ids", orgs)
    monkeypatch.setattr(hooks, "_organization_ids", orgs)
    scheduler._timer_warned.clear()
    hooks._RATE.clear()
    return world


def _gate_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_connection_gate_orgs", "")


def _no_check(w: _World) -> bool:
    """True when the check sent no SQL, opened no session and read no member."""
    return (w.pause_sql() == [] and "check" not in w.sessions
            and w.member_asks == [] and w.met_asks == [])


# ── The six doors ───────────────────────────────────────────────────────────


def _schedule(w: _World) -> int:
    return asyncio.run(scheduler._scan_org(ORG, w.now))


def _event(w: _World) -> list[dict[str, str]]:
    async def go() -> list[dict[str, str]]:
        token = bind_tenant(ORG)
        try:
            return await triggers.dispatch_event("r8x", "lead.created", {"lead": 1})
        finally:
            release_tenant(token)

    return asyncio.run(go())


def _request(body: bytes = b"{}") -> Request:
    sent = False

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if sent:
            return {"type": "http.disconnect"}
        sent = True
        return {"type": "http.request", "body": body, "more_body": False}

    return Request({"type": "http", "method": "POST", "path": "/workflows/hooks/x",
                    "query_string": b"", "http_version": "1.1", "headers": []}, receive)


def _hook(w: _World) -> Any:
    try:
        return asyncio.run(hooks.workflow_hook("tok", _request()))
    except HTTPException as exc:
        return exc


def _manual_row(draft_graph: Any = None) -> SimpleNamespace:
    graph = draft_graph or {
        "nodes": [{"id": "start", "type": "trigger", "position": {"x": 0, "y": 0},
                   "data": {"label": "start", "config": {"kind": "manual",
                                                         "connections": [MEMBER_NEED]}}},
                  {"id": "done", "type": "output", "position": {"x": 0, "y": 0},
                   "data": {"label": "done", "config": {"value": "end"}}}],
        "edges": [{"id": "start->done", "source": "start", "target": "done"}]}
    return SimpleNamespace(id="w1", name="Manual", status="published", latest_version=3,
                           variables={}, organization_id=ORG, graph=graph)


def _manual(w: _World, monkeypatch: pytest.MonkeyPatch, *, draft: bool = False) -> Any:
    async def load(_db: Any, _wid: str) -> Any:
        return _manual_row()

    async def no_check(_user: Any) -> None:
        return None

    monkeypatch.setattr(runs, "load_workflow_or_404", load)
    monkeypatch.setattr(runs, "check_author", no_check)
    monkeypatch.setattr("gateway.routes.workflows.catalog.known_agent_names", lambda: set())
    monkeypatch.setattr("gateway.routes.workflows.catalog.retired_agent_names", lambda: set())

    async def go() -> Any:
        token = bind_tenant(ORG)
        try:
            return await runs.run_workflow("w1", runs.RunRequest(draft=draft),
                                           user=SimpleNamespace(email=PUB))
        except HTTPException as exc:
            return exc
        finally:
            release_tenant(token)

    return asyncio.run(go())


def _agent(w: _World) -> dict[str, Any]:
    return asyncio.run(service.run_published_workflow(
        "Agent wf", {}, started_by="agent:x", organization_id=ORG))


def _timer_setup(w: _World, monkeypatch: pytest.MonkeyPatch, last: Any) -> list[str]:
    """One live timer trigger. Returns the list that records each call of
    ``_timer_breaches``."""
    row = SimpleNamespace(trigger_id="t9", config={}, last_fired_at=last, enabled=True,
                          workflow_id="w1", name="Timer", owner_email=PUB, latest_version=3,
                          variables={}, status="published", organization_id=ORG)
    breaches: list[str] = []

    async def rows(_org: str) -> list[Any]:
        return [(row, ("pkg", "claim", "sla"))]

    async def breach(_org: str, r: Any, *_a: Any) -> None:
        breaches.append(str(r.trigger_id))
        return None

    async def state(_members: Any, _org: str) -> dict[str, bool]:
        return {PUB: True}

    monkeypatch.setattr(scheduler, "_timer_rows", rows)
    monkeypatch.setattr(scheduler, "_timer_breaches", breach)
    monkeypatch.setattr("gateway.studio.access.members_studio_state", state)
    return breaches


def _timer(w: _World) -> int:
    return asyncio.run(scheduler.scan_due_timers(ORG))


# ── a. With the gate off, nothing new happens ───────────────────────────────


def test_the_gate_off_check_reads_nothing(w, monkeypatch) -> None:
    _gate_off(monkeypatch)
    facts = publish.PauseFacts([("start", {"connections": [MEMBER_NEED]})], PUB)
    assert asyncio.run(publish.trigger_pause(ORG, facts)) is None
    assert asyncio.run(publish.pause_facts(w.db(), ORG, "w1", 3)) is None
    assert _no_check(w)


def test_with_the_gate_off_each_door_sends_no_new_sql(w, monkeypatch) -> None:
    _gate_off(monkeypatch)
    assert _schedule(w) == 1
    assert len(_event(w)) == 1
    assert _hook(w)["status"] == "queued"
    assert _manual(w, monkeypatch)["status"] == "running"
    assert _agent(w)["run_id"] == "run-1"
    breaches = _timer_setup(w, monkeypatch, last=w.now)
    _timer(w)
    assert breaches == ["t9"]
    assert len(w.started) == 5
    assert _no_check(w)


def test_a_version_that_names_no_connection_reads_no_member(w) -> None:
    w.version = SimpleNamespace(graph=_graph([]), published_by=PUB)
    assert _schedule(w) == 1
    assert w.member_asks == [] and w.met_asks == [] and "check" not in w.sessions


# ── b. The schedule ─────────────────────────────────────────────────────────


def test_a_paused_schedule_claims_its_tick_and_writes_no_row(w) -> None:
    assert _schedule(w) == 0
    assert any("SET last_fired_at = :due" in s for s in w.statements)  # claimed
    assert w.started == [] and w.skipped == []
    assert w.member_asks == [(PUB, ORG)] and w.met_asks == [PUB]
    assert w.strict == [True], "the pause check must ask the strict reader"


def test_a_met_schedule_runs(w) -> None:
    w.met_member = {"mcp:tally": ROW}
    assert _schedule(w) == 1 and len(w.started) == 1


@pytest.mark.parametrize("fault", [IdentityUnavailable("member_of_org"), RuntimeError("db")])
def test_a_fault_of_the_schedule_check_writes_one_cancelled_row(w, fault) -> None:
    w.member_fault = fault
    assert _schedule(w) == 0
    assert w.started == []
    [row] = w.skipped
    assert row["reason"] == publish.PAUSE_CHECK_SKIPPED
    assert row["reason"] == "tick skipped — the connections of this workflow could not be checked"


# ── c. The event ────────────────────────────────────────────────────────────


def test_a_paused_event_starts_nothing(w) -> None:
    assert _event(w) == [] and w.started == []


def test_a_fault_of_the_event_check_skips_and_never_raises(w) -> None:
    w.member_fault = RuntimeError("db")
    assert _event(w) == [] and w.started == []


# ── d. The hook ─────────────────────────────────────────────────────────────


def test_a_paused_hook_answers_409_with_no_provider(w) -> None:
    out = _hook(w)
    assert isinstance(out, HTTPException) and out.status_code == 409
    assert out.detail == publish.HOOK_PAUSED_TEXT
    assert "tally" not in str(out.detail)
    assert w.started == []


def test_the_hook_checks_the_signature_before_the_pause(w, monkeypatch) -> None:
    async def read(_org: str, _tok: str) -> Any:
        return (w.hook_row, SimpleNamespace(config={"secret": "s3cret"}), dict(SERIALIZED),
                publish.PauseFacts([("start", {"connections": [MEMBER_NEED]})], PUB))

    monkeypatch.setattr(hooks, "_read_hook", read)
    out = _hook(w)
    assert isinstance(out, HTTPException) and out.status_code == 401
    assert w.member_asks == [] and w.met_asks == []


def test_a_fault_of_the_hook_check_answers_503(w) -> None:
    w.member_fault = IdentityUnavailable("member_of_org")
    out = _hook(w)
    assert isinstance(out, HTTPException) and out.status_code == 503
    assert "tally" not in str(out.detail) and w.started == []


# ── e. The manual door ──────────────────────────────────────────────────────


def test_a_paused_manual_run_answers_409(w, monkeypatch) -> None:
    out = _manual(w, monkeypatch)
    assert isinstance(out, HTTPException) and out.status_code == 409
    assert out.detail == PAUSED + " Nothing ran."
    assert out.detail == "Paused: tally is not connected. Nothing ran."
    assert w.started == []


def test_a_test_of_the_draft_is_not_paused(w, monkeypatch) -> None:
    out = _manual(w, monkeypatch, draft=True)
    assert out["status"] == "running" and len(w.started) == 1
    assert _no_check(w)


# ── f. The agent door ───────────────────────────────────────────────────────


def test_a_paused_agent_run_returns_the_error(w) -> None:
    assert _agent(w) == {"error": PAUSED + " Nothing ran."}
    assert w.started == []


# ── g. The timer ────────────────────────────────────────────────────────────


def test_a_paused_timer_is_disarmed_and_not_armed_again(w, monkeypatch) -> None:
    breaches = _timer_setup(w, monkeypatch, last=w.now)
    assert _timer(w) == 0
    assert breaches == []
    assert any("SET last_fired_at = NULL" in s for s in w.statements)
    w.statements.clear()
    breaches = _timer_setup(w, monkeypatch, last=None)  # the scan disarmed it
    assert _timer(w) == 0
    assert breaches == []  # never reaches the arm of _timer_breaches
    assert not any("last_fired_at" in s and "UPDATE" in s for s in w.statements)


def test_a_met_timer_goes_on_to_its_breaches(w, monkeypatch) -> None:
    w.met_member = {"mcp:tally": ROW}
    breaches = _timer_setup(w, monkeypatch, last=w.now)
    _timer(w)
    assert breaches == ["t9"]


def test_a_fault_of_the_timer_check_keeps_the_arm(w, monkeypatch) -> None:
    w.member_fault = RuntimeError("db")
    breaches = _timer_setup(w, monkeypatch, last=w.now)
    assert _timer(w) == 0 and breaches == []
    assert not any("SET last_fired_at = NULL" in s for s in w.statements)


# ── g2. A read error of the REAL member reader is a fault, not a "left" ────


class _BrokenSession:
    """Stands in for ``acb_auth.access.tenant_session``: each read fails with
    a plain error, which is no pool timeout."""

    def __call__(self, organization_id: str | None = None) -> _BrokenSession:
        return self

    async def __aenter__(self) -> _BrokenSession:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def execute(self, *_a: Any, **_k: Any) -> Any:
        raise RuntimeError("relation does not exist")


@pytest.fixture
def real_reader(w, monkeypatch: pytest.MonkeyPatch) -> None:
    """The REAL ``is_active_member``, whose session read fails."""
    import acb_auth.access as access_mod

    monkeypatch.setattr(publish, "is_active_member", access_mod.is_active_member)
    monkeypatch.setattr(access_mod, "tenant_session", _BrokenSession())
    monkeypatch.setattr(access_mod.db_busy, "is_db_timeout", lambda exc: False)


def test_a_read_error_of_the_real_reader_is_a_fault(w, real_reader) -> None:
    facts = publish.PauseFacts([("start", {"connections": [MEMBER_NEED]})], PUB)
    with pytest.raises(publish.PauseUnchecked):
        asyncio.run(publish.trigger_pause(ORG, facts))
    assert w.met_asks == []


def test_a_read_error_of_the_real_reader_writes_one_cancelled_row(w, real_reader) -> None:
    assert _schedule(w) == 0 and w.started == []
    [row] = w.skipped
    assert row["reason"] == publish.PAUSE_CHECK_SKIPPED


def test_a_read_error_of_the_real_reader_keeps_the_timer_arm(w, real_reader,
                                                              monkeypatch) -> None:
    breaches = _timer_setup(w, monkeypatch, last=w.now)
    assert _timer(w) == 0 and breaches == []
    assert not any("SET last_fired_at = NULL" in s for s in w.statements)


def test_a_read_error_of_the_real_reader_answers_503_at_the_manual_door(
        w, real_reader, monkeypatch) -> None:
    out = _manual(w, monkeypatch)
    assert isinstance(out, HTTPException) and out.status_code == 503
    assert out.detail == publish.PAUSE_CHECK_UNAVAILABLE and w.started == []


# ── h. A publisher who left ─────────────────────────────────────────────────


def test_a_publisher_who_left_pauses_the_trigger(w, monkeypatch) -> None:
    w.met_member = {"mcp:tally": ROW}
    w.inactive = True
    out = _manual(w, monkeypatch)
    assert isinstance(out, HTTPException) and out.status_code == 409
    assert out.detail == publish.PAUSED_PUBLISHER_TEXT + " Nothing ran."
    assert w.met_asks == []  # no registry read for a member who left
    assert _schedule(w) == 0 and w.started == []


# ── i. One shared core ──────────────────────────────────────────────────────


def test_the_refusal_and_the_pause_share_one_core(w, monkeypatch) -> None:
    calls: list[tuple[str, bool]] = []
    real = publish._first_unmet_trigger

    async def spy(db: Any, triggers_: Any, viewer: str, *, active: bool) -> Any:
        calls.append((viewer, active))
        return await real(db, triggers_, viewer, active=active)

    monkeypatch.setattr(publish, "_first_unmet_trigger", spy)
    facts = publish.PauseFacts([("start", {"connections": [MEMBER_NEED]})], PUB)
    assert asyncio.run(publish.trigger_pause(ORG, facts)) == PAUSED

    async def enable() -> None:
        token = bind_tenant(ORG)
        try:
            await publish.refuse_unmet_connection(w.db(), _graph([MEMBER_NEED]), PUB,
                                                  route="enable")
        finally:
            release_tenant(token)

    with pytest.raises(HTTPException):
        asyncio.run(enable())
    assert calls == [(PUB, True), (PUB, True)]


# ── j. The org need and its privacy ─────────────────────────────────────────


def test_an_org_need_pauses_with_one_sentence(w) -> None:
    """An org need is not approved (``WORKFLOW_ORG_APPROVED``), so the answer
    is the same with and without a connected org row (I9b-1)."""
    facts = publish.PauseFacts([("start", {"connections": [ORG_NEED]})], PUB)
    without = asyncio.run(publish.trigger_pause(ORG, facts))
    w.met_org = {ORG_NEED: ROW}
    with_row = asyncio.run(publish.trigger_pause(ORG, facts))
    assert without == with_row == publish.PAUSED_TEXT.format(label=provider_label(ORG_NEED))


def test_a_reconnect_need_pauses_with_the_same_sentence(w) -> None:
    need = {"name": "mcp:tally", "as": "member", "scopes": ["read"]}
    w.met_member = {"mcp:tally": (frozenset({"write"}),)}
    facts = publish.PauseFacts([("start", {"connections": [need]})], PUB)
    assert asyncio.run(publish.trigger_pause(ORG, facts)) == PAUSED


def test_each_sentence_names_no_member() -> None:
    for sentence in (publish.PAUSED_TEXT, publish.PAUSED_PUBLISHER_TEXT,
                     publish.HOOK_PAUSED_TEXT, publish.PAUSE_CHECK_UNAVAILABLE,
                     publish.PAUSED_INVALID_TEXT, hooks.HOOK_PAUSE_UNCHECKED):
        assert "@" not in sentence and "{name}" not in sentence
