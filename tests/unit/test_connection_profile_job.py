"""The trigger of the profiler of a connection (WS-SEM SEM-13e-3, task 4509).

Spec: ``project-docs/specs/semantic_model.md`` §10.10, checks B8 to B15.
Code: ``gateway/connections/profile_job.py`` and the producers in
``routes/integrations.py``, ``routes/integrations_mcp_oauth.py`` and
``routes/studio/actions.py``. The R8 half (B9, B11 and the dedupe key on a
real table) is ``test_connection_profile_job_r8.py``.

The queue, the store, the approvals and the profiler are fakes here. The
fake queue keeps one live job for each kind and key, as the partial unique
index of the ``jobs`` table does. The R8 suite proves that index.

**Mutations (R7), each red here.**

* B8: drop the flag check of ``seed_week``.
* B8b: drop the flag check of ``_settle``.
* B9: retry at once after ``refused:model:*``. Queue an ``admin``
  follow-up with another reason.
* B10: drop the dedupe key of ``after_save``. Drop the guard of
  ``profile_trigger.queue_profile``, and each route raises (a 500) on a
  fault and on a failed import of ``profile_job``. Import ``profile_job`` at
  the top of ``profile_trigger.py``, and its fresh load fails (B10b).
* B11b: drop the slot check of ``seed_week``. Use ``%Y-W%W`` in
  ``week_label``.
* B12: compare the approvals of every server. B12b: keep the reason
  ``admin`` in the approval follow-up.
* B13: register the kind with ``idempotent=True``. Set
  ``decide_features.ON_BOUND_S`` to 20.
* B14: add ``organization_id`` to the payload of ``_enqueue``.
* B15: queue the follow-up before ``hold``.
* SEM-18b-1 (task 6384): drop the guard of ``queue_api_profile``, or drop
  its call from one of the three API connect paths. Each turns its case red.
"""

from __future__ import annotations

import ast
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")

from acb_common import get_settings
from gateway.connections import mcp_tools, profile_job, profiler, store
from gateway.jobs import queue, worker

ORG = "11111111-1111-1111-1111-111111111111"
CID = "00000000-0000-0000-0000-0000000000aa"
OTHER_CID = "00000000-0000-0000-0000-0000000000bb"
SERVER = "notion"
#: A fixed clock: Sunday 3 January 2027, 23:50 UTC. Each slot of the ISO
#: week 2026-W53 is at or before it.
NOW = datetime(2027, 1, 3, 23, 50, tzinfo=UTC)
#: The payload keys of every job of the kind (§10.10 decision 4).
PAYLOAD_KEYS = {"connection_id", "reason", "try"}

_ROOT = Path(__file__).resolve().parents[2]
_MODULE = _ROOT / "apps/services/gateway/gateway/connections/profile_job.py"


# ── The fakes ───────────────────────────────────────────────────────────────


@dataclass
class FakeQueue:
    """The calls of the queue that the module makes. One live job for each
    kind and key, as the partial unique index of ``jobs``."""

    jobs: list[dict[str, Any]] = field(default_factory=list)
    order: list[str] = field(default_factory=list)
    hold_ok: bool = True
    complete_rows: int = 1
    #: The dedupe key of the claimed job, as ``get_job`` reads it.
    claim_key: str | None = None
    seen: list[str] = field(default_factory=list)

    async def enqueue(self, db: Any, kind: str, payload: dict[str, Any] | None = None, *,
                      run_at: datetime | None = None, dedupe_key: str | None = None,
                      max_attempts: int = 5, now: datetime | None = None) -> queue.Enqueued:
        self.order.append("enqueue")
        for job in self.jobs:
            if (dedupe_key is not None and job["kind"] == kind and job["key"] == dedupe_key
                    and job["state"] in ("queued", "running")):
                return queue.Enqueued(job["id"], False)
        job = {"id": f"job-{len(self.jobs)}", "kind": kind, "payload": dict(payload or {}),
               "run_at": run_at, "key": dedupe_key, "max_attempts": max_attempts,
               "now": now, "state": "queued"}
        self.jobs.append(job)
        return queue.Enqueued(job["id"], True)

    async def seen_key(self, db: Any, kind: str, dedupe_key: str) -> bool:
        self.seen.append(dedupe_key)
        return any(j["kind"] == kind and j["key"] == dedupe_key for j in self.jobs)

    async def hold(self, db: Any, job: Any) -> bool:
        self.order.append("hold")
        return self.hold_ok

    async def complete(self, db: Any, job: Any, *, now: datetime) -> int:
        self.order.append("complete")
        return self.complete_rows

    async def get_job(self, db: Any, job_id: str) -> Any:
        return SimpleNamespace(dedupe_key=self.claim_key)


def _row(cid: str = CID, *, status: str = "connected", name: str = SERVER) -> Any:
    return store.Connection(
        id=cid, organization_id=ORG, provider=f"mcp:{name}", owning_app="integrations",
        scope_kind="org", member_email=None, status=status,
        provider_meta={"transport": "http"}, scopes=(), connected_by="admin@a.test",
        last_sync_at=None, last_error=None, created_at=None, updated_at=None)


@dataclass
class World:
    q: FakeQueue
    sessions: list[str] = field(default_factory=list)
    rows: list[Any] = field(default_factory=lambda: [_row()])
    approvals: dict[tuple[str, str], str] = field(default_factory=dict)
    profiles: list[dict[str, Any]] = field(default_factory=list)
    result: profiler.Profile = field(default_factory=lambda: profiler.Profile(profiler.SAVED))
    during: Any = None


@pytest.fixture
def w(monkeypatch) -> World:
    """The flag and the worker on, the clock fixed, and every outside call
    a fake."""
    world = World(q=FakeQueue())
    settings = get_settings()
    monkeypatch.setattr(settings, "connection_model_orgs", "*", raising=False)
    monkeypatch.setattr(settings, "job_queue", True, raising=False)
    monkeypatch.setattr(profile_job, "_now", lambda: NOW)
    monkeypatch.setattr(profile_job, "_WEEK_SEEDED", {})

    @asynccontextmanager
    async def session(org: str):
        world.sessions.append(org)
        yield object()

    monkeypatch.setattr(profile_job, "tenant_session", session)
    for name in ("enqueue", "seen_key", "hold", "complete", "get_job"):
        monkeypatch.setattr(queue, name, getattr(world.q, name))

    async def get(db: Any, org: str, provider: str, owning_app: str, **kw: Any) -> Any:
        return next((r for r in world.rows if r.provider == provider), None)

    async def get_by_id(db: Any, org: str, cid: str) -> Any:
        return next((r for r in world.rows if r.id == cid), None)

    async def list_by_prefix(db: Any, org: str, prefix: str, owning_app: str,
                             **kw: Any) -> list[Any]:
        return [r for r in world.rows if r.provider.startswith(prefix)]

    monkeypatch.setattr(store, "get", get)
    monkeypatch.setattr(store, "get_by_id", get_by_id)
    monkeypatch.setattr(store, "list_by_prefix", list_by_prefix)

    async def approved(db: Any) -> dict[tuple[str, str], str]:
        return dict(world.approvals)

    monkeypatch.setattr(profile_job.mcp_approvals, "approved_hashes", approved)

    async def profile(org: str, cid: Any, *, again: bool = False, **kw: Any) -> Any:
        world.profiles.append({"org": org, "cid": cid, "again": again})
        if world.during is not None:
            world.during()
        return world.result

    monkeypatch.setattr(profiler, "profile", profile)
    return world


def _claim(payload: dict[str, Any]) -> queue.Claim:
    return queue.Claim(id="claimed", organization_id=ORG, kind=profile_job.KIND,
                       payload=payload, attempts=1, max_attempts=1, token="t")


async def _run(w: World, reason: str = "connect", tries: int = 1,
               key: str | None = None) -> None:
    w.q.claim_key = key if key is not None else f"profile:{CID}"
    payload = {"connection_id": CID, "reason": reason, "try": tries}
    await profile_job.run_job(ORG, payload, _claim(payload))


# ── B8 and B8b: the flag gates each step ────────────────────────────────────


@pytest.mark.parametrize("off", ["connection_model_orgs", "job_queue"])
async def test_b8_off_the_seed_and_the_producers_queue_nothing(w, monkeypatch, off) -> None:
    """Mutation: drop the flag check of ``seed_week``, and the seed queues."""
    monkeypatch.setattr(get_settings(), off, "" if off == "connection_model_orgs" else False,
                        raising=False)
    await profile_job.seed_week(ORG, NOW)
    assert await profile_job.after_save(ORG, SERVER, profile_job.CONNECT) is False
    assert await profile_job.after_save(ORG, SERVER, profile_job.APPROVE) is False
    assert await profile_job.request(ORG, CID, profile_job.ADMIN) is None
    assert w.q.jobs == [] and w.sessions == []


async def test_b8_the_control_case_on_queues_from_each_start(w) -> None:
    """The control of B8: with both on, each start queues."""
    await profile_job.seed_week(ORG, NOW)
    assert await profile_job.after_save(ORG, SERVER, profile_job.CONNECT) is True
    assert (await profile_job.request(ORG, CID, profile_job.ADMIN)).created
    assert [j["payload"]["reason"] for j in w.q.jobs] == ["week", "connect", "admin"]


async def test_b8_a_job_of_an_org_that_went_off_ends_with_no_list_and_no_decide(
        w, monkeypatch) -> None:
    monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)
    w.result = profiler.Profile("stopped:limited")
    await _run(w)
    # No profile run: no list call and no decide call. No row read.
    assert w.profiles == []
    assert w.q.order == ["hold", "complete"] and w.q.jobs == []
    assert w.sessions == [ORG]


async def test_b8b_a_stop_after_the_flag_went_off_queues_no_follow_up(w, monkeypatch) -> None:
    """Mutation: drop the flag check of ``_settle``, and try 2 is queued."""
    def flag_off() -> None:
        monkeypatch.setattr(get_settings(), "connection_model_orgs", "", raising=False)

    w.result = profiler.Profile("stopped:limited")
    w.during = flag_off
    await _run(w)
    assert len(w.profiles) == 1
    assert w.q.order == ["hold", "complete"] and w.q.jobs == []


# ── B9: the spend table ─────────────────────────────────────────────────────


@pytest.mark.parametrize(("outcome", "tries", "want"), [
    ("stopped:limited", 1, (2, 90)), ("stopped:limited", 2, (3, 300)),
    ("stopped:limited", 3, (4, 900)), ("stopped:limited", 4, None),
    ("stopped:cache", 1, (2, 90)), ("stopped:cache", 4, None),
    ("failed:timeout", 1, (2, 900)), ("failed:cache_unavailable", 2, None),
    ("refused:model:shape:key", 1, None), ("refused:model:too_big", 1, None),
    ("refused:connection", 1, None), ("refused:no_approval", 1, None),
    ("stopped:time", 1, None), ("stopped:changed", 1, None), ("stopped:calls", 1, None),
    ("off", 1, None), ("empty", 1, None), ("same", 1, None), ("saved", 1, None),
])
def test_b9_the_spend_table(outcome: str, tries: int, want: Any) -> None:
    got = profile_job.follow_up(outcome, tries)
    assert (None if got is None else (got[0], got[1].total_seconds())) == want


@pytest.mark.parametrize(("reason", "key"), [
    ("admin", f"profile:{CID}:admin"), ("week", f"profile:{CID}:2026-W53"),
    ("connect", f"profile:{CID}")])
async def test_b9_a_stop_queues_the_next_try_with_the_reason_and_the_key_of_its_job(
        w, reason: str, key: str) -> None:
    """Mutation: queue an ``admin`` follow-up with another reason."""
    w.result = profiler.Profile("stopped:limited")
    await _run(w, reason, 2, key)
    assert w.q.order == ["hold", "complete", "enqueue"]
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": reason, "try": 3}
    assert job["key"] == key and job["max_attempts"] == 1
    assert job["run_at"] == NOW + timedelta(seconds=300)
    assert w.profiles[0]["again"] is (reason == "admin")


@pytest.mark.parametrize("outcome", ["refused:model:shape:key", "refused:model:too_big"])
@pytest.mark.parametrize("requests", [0, 3])
async def test_b9_a_refused_model_queues_nothing(w, outcome: str, requests: int) -> None:
    """Mutation: retry at once after ``refused:model:*``."""
    w.result = profiler.Profile(outcome, requests=requests)
    await _run(w)
    assert w.q.jobs == [] and w.q.order == ["hold", "complete"]


async def test_b9_try_4_queues_none(w) -> None:
    w.result = profiler.Profile("stopped:cache")
    await _run(w, "week", 4, f"profile:{CID}:2026-W53")
    assert w.q.jobs == []


async def test_a_handler_that_raises_queues_nothing_and_the_job_fails(w, monkeypatch) -> None:
    """The last row of the spend table: the worker fails the job."""
    async def boom(*a: Any, **kw: Any) -> Any:
        raise RuntimeError("down")

    monkeypatch.setattr(profiler, "profile", boom)
    with pytest.raises(RuntimeError):
        await _run(w)
    assert w.q.jobs == [] and "complete" not in w.q.order


@pytest.mark.parametrize("payload", [
    {"connection_id": CID, "reason": "other", "try": 1},
    {"connection_id": CID, "reason": "connect", "try": 5},
    {"connection_id": CID, "reason": "connect", "try": True},
    {"connection_id": "not-an-id", "reason": "connect", "try": 1},
])
async def test_a_bad_payload_raises_before_any_read(w, payload: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        await profile_job.run_job(ORG, payload, _claim(payload))
    assert w.sessions == [] and w.profiles == []


# ── B10: the producers ──────────────────────────────────────────────────────


async def test_b10_a_second_start_adds_no_job(w) -> None:
    """Mutation: drop the dedupe key, and a second job shows."""
    assert await profile_job.after_save(ORG, SERVER, profile_job.CONNECT) is True
    assert await profile_job.after_save(ORG, SERVER, profile_job.APPROVE) is False
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "connect", "try": 1}
    assert job["key"] == f"profile:{CID}" and job["run_at"] == NOW + timedelta(seconds=90)
    assert job["max_attempts"] == 1


async def test_b10_a_server_that_the_org_does_not_hold_queues_nothing(w) -> None:
    assert await profile_job.after_save(ORG, "other", profile_job.CONNECT) is False
    assert w.q.jobs == []


def _register_user() -> Any:
    from acb_auth import UserContext, UserRole

    return UserContext(email="admin@a.test", role=UserRole.EXECUTIVE, organization_id=ORG)


@pytest.fixture
def register(w, monkeypatch):
    """The register route with its save, its URL check and its audit faked.
    The tenant is bound, as the session binds it."""
    from acb_common.db import bind_tenant, clear_tenant, release_tenant
    from gateway import outbound_guard
    from gateway.connections import mcp as mcp_registry
    from gateway.routes import integrations

    saved: list[str] = []

    async def check(url: str) -> None:
        return None

    async def save(org: str, **kw: Any) -> Any:
        saved.append(kw["name"])
        return SimpleNamespace(created_at=1, updated_at=1, always_confirm=False)

    monkeypatch.setattr(outbound_guard, "check_mcp_url", check)
    monkeypatch.setattr(mcp_registry, "save", save)
    monkeypatch.setattr(integrations, "audit_integration", lambda *a, **kw: None)

    async def call(**body: Any) -> Any:
        req = integrations.McpServerRequest(**{
            "name": SERVER, "transport": "http-sse", "url": "https://mcp.example.com/mcp",
            "agent_scope": ["*"], **body})
        clear_tenant()
        token = bind_tenant(ORG)
        try:
            return await integrations.register_mcp_server(req, user=_register_user())
        finally:
            release_tenant(token)
            clear_tenant()

    return SimpleNamespace(call=call, saved=saved, save=save, mcp=mcp_registry)


async def test_b10_register_queues_one_job_due_90_s_later(w, register) -> None:
    assert await register.call() == {"ok": True, "name": SERVER}
    assert await register.call() == {"ok": True, "name": SERVER}
    assert register.saved == [SERVER, SERVER]
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "connect", "try": 1}
    assert job["run_at"] == NOW + timedelta(seconds=90)


@pytest.mark.parametrize("refusal", ["stdio", "conflict"])
async def test_b10_a_refused_register_queues_nothing(w, register, monkeypatch,
                                                     refusal: str) -> None:
    from fastapi import HTTPException

    async def conflict(org: str, **kw: Any) -> Any:
        raise register.mcp.LinkRowConflict()

    if refusal == "conflict":
        monkeypatch.setattr(register.mcp, "save", conflict)
    with pytest.raises(HTTPException) as caught:
        await register.call(**({"transport": "stdio", "url": None}
                                if refusal == "stdio" else {}))
    assert caught.value.status_code == (422 if refusal == "stdio" else 409)
    assert w.q.jobs == [] and w.sessions == []


async def _fault(*a: Any, **kw: Any) -> Any:
    raise RuntimeError("the store is down")


async def test_b10_a_producer_fault_keeps_the_register_answer(w, register,
                                                              monkeypatch) -> None:
    """Mutation: drop the guard of ``profile_trigger.queue_profile``, and
    the route raises (a 500)."""
    monkeypatch.setattr(store, "get", _fault)
    assert await register.call() == {"ok": True, "name": SERVER}
    assert w.q.jobs == []


@pytest.fixture
def approve(w, monkeypatch):
    """The approve route with the approval and the audit faked."""
    from gateway.routes import integrations
    from gateway.routes.studio import actions, flags

    monkeypatch.setattr(flags, "studio_allowed", lambda org: True)
    monkeypatch.setattr(integrations, "audit_integration", lambda *a, **kw: None)

    async def expected(request: Any) -> str:
        return "a" * 64

    monkeypatch.setattr(actions, "_expected_hash", expected)

    async def approve_tool(org: str, server: str, tool: str, **kw: Any) -> Any:
        if server != SERVER:
            raise mcp_tools.ServerNotFound(server)
        return mcp_tools.Approved(server=server, tool=tool, cls="A", text_hash="a" * 64)

    monkeypatch.setattr(mcp_tools, "approve_tool", approve_tool)
    user = SimpleNamespace(organization_id=ORG, email="admin@a.test",
                           has_permission=lambda p: True)

    async def call(server: str = SERVER) -> Any:
        return await actions.approve_mcp_tool(server, "get_page", object(), user=user)

    return call


async def test_b10_approve_queues_one_job_due_90_s_later(w, approve) -> None:
    assert (await approve())["tool"] == "get_page"
    assert (await approve())["tool"] == "get_page"
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "approve", "try": 1}
    assert job["key"] == f"profile:{CID}" and job["run_at"] == NOW + timedelta(seconds=90)


async def test_b10_a_refused_approve_queues_nothing(w, approve) -> None:
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as caught:
        await approve("other")
    assert caught.value.status_code == 404 and w.q.jobs == []


async def test_b10_a_producer_fault_keeps_the_approve_answer(w, approve, monkeypatch) -> None:
    monkeypatch.setattr(store, "get", _fault)
    assert (await approve())["class"] == "A"
    assert w.q.jobs == []


@pytest.fixture
def oauth(w, monkeypatch):
    """The OAuth flow of ``test_mcp_oauth_flow.py``, with its fakes. The
    audit is faked too, so the flow opens no database connection."""
    from gateway.routes import integrations

    from tests.unit import _mcp_oauth_fakes as f

    monkeypatch.setattr(integrations, "audit_integration", lambda *a, **kw: None)
    f.configure(monkeypatch)
    world = f.install(monkeypatch, f.World())
    reg = f.fake_registry(monkeypatch, ORG)
    who = f.user("admin@a.test", ORG)

    async def call() -> Any:
        _url, code, state = await f.start_and_consent(who, world)
        return await f.finish(who, code, state, iss=f.ISSUER)

    return SimpleNamespace(call=call, reg=reg)


async def test_b10_the_oauth_callback_queues_one_job_due_90_s_later(w, oauth) -> None:
    res = await oauth.call()
    assert res.status_code == 302, res.text
    assert res.headers["location"] == f"/integrations?mcp_connected={SERVER}"
    assert len(oauth.reg.attached) == 1
    assert (await oauth.call()).status_code == 302
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "connect", "try": 1}
    assert job["run_at"] == NOW + timedelta(seconds=90)


async def test_b10_a_producer_fault_keeps_the_oauth_answer(w, oauth, monkeypatch) -> None:
    monkeypatch.setattr(store, "get", _fault)
    res = await oauth.call()
    assert res.status_code == 302 and w.q.jobs == []


# ── H9: a failed import of profile_job keeps each answer ────────────────────


@pytest.fixture
def broken_import(monkeypatch) -> None:
    """``profile_job`` cannot import: ``None`` in ``sys.modules`` makes
    ``importlib.import_module`` raise, as a broken import chain does. The
    attribute of the package goes too, so ``from gateway.connections import
    profile_job`` raises as well."""
    import sys

    from gateway import connections

    monkeypatch.setitem(sys.modules, "gateway.connections.profile_job", None)
    monkeypatch.delattr(connections, "profile_job", raising=False)


def _http_user() -> Any:
    from tests.unit import _mcp_oauth_fakes as f

    return f.user("admin@a.test", ORG, ["feature:integrations", "integrations:manage",
                                        "feature:studio"])


async def test_h9_a_failed_import_keeps_the_register_answer(w, register, broken_import) -> None:
    """Mutation: drop the guard of ``queue_profile``, and the route answers 500."""
    import json

    from gateway.routes import integrations

    from tests.unit import _mcp_oauth_fakes as f

    body = {"name": SERVER, "transport": "http-sse", "url": "https://mcp.example.com/mcp",
            "agent_scope": ["*"]}
    res = await f.call(_http_user(), "POST", "/integrations/mcp",
                       routers=(integrations.router,), content=json.dumps(body).encode())
    assert res.status_code == 201, res.text
    assert res.json() == {"ok": True, "name": SERVER}
    assert register.saved == [SERVER] and w.q.jobs == []


async def test_h9_a_failed_import_keeps_the_oauth_answer(w, oauth, broken_import) -> None:
    res = await oauth.call()
    assert res.status_code == 302, res.text
    assert len(oauth.reg.attached) == 1 and w.q.jobs == []


async def test_h9_a_failed_import_keeps_the_approve_answer(w, approve, broken_import) -> None:
    from gateway.routes.studio import actions

    from tests.unit import _mcp_oauth_fakes as f

    res = await f.call(_http_user(), "POST", f"/studio/mcp/{SERVER}/tools/get_page/approve",
                       routers=(actions.router,), content=b"{}")
    assert res.status_code == 200, res.text
    assert res.json()["class"] == "A" and w.q.jobs == []


def test_the_trigger_words_match_the_job_words() -> None:
    from gateway.connections import profile_trigger

    assert profile_trigger.CONNECT == profile_job.CONNECT
    assert profile_trigger.APPROVE == profile_job.APPROVE


def test_no_route_imports_profile_job() -> None:
    """A route reaches ``profile_job`` only through the guarded trigger."""
    import re

    named = re.compile(r"connections(?:\.|\s+import\s+(?:\([^)]*|[^\n]*)\b)profile_job\b")
    routes = _ROOT / "apps/services/gateway/gateway/routes"
    hits = [p.name for p in routes.rglob("*.py") if named.search(p.read_text(encoding="utf-8"))]
    assert hits == []
    assert named.search("from gateway.connections import mcp, profile_job")
    assert named.search("from gateway.connections import (\n    mcp,\n    profile_job,\n)")
    assert named.search("import gateway.connections.profile_job")
    assert not named.search("from gateway.connections import profile_trigger")


def test_the_trigger_imports_when_profile_job_cannot(broken_import) -> None:
    """The guard module cannot fail on the fault that it guards. A fresh
    copy of ``profile_trigger.py`` loads while ``profile_job`` cannot import.

    Mutation: import ``profile_job`` at the top of ``profile_trigger.py``,
    and the load raises ``ImportError``."""
    import importlib.util

    path = _ROOT / "apps/services/gateway/gateway/connections/profile_trigger.py"
    spec = importlib.util.spec_from_file_location("_profile_trigger_probe", path)
    assert spec is not None and spec.loader is not None
    probe = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(probe)
    assert probe.CONNECT == profile_job.CONNECT


def test_the_trigger_imports_nothing_that_can_fail_with_the_job() -> None:
    """The one fence of the import rule of the guard module. At its top
    level, ``profile_trigger.py`` imports four modules only. A gateway
    import there could fail with ``profile_job``, and then each route that
    imports the trigger fails too.

    Mutation: import ``gateway.connections.profiler`` at the top of
    ``profile_trigger.py``, and this fails."""
    path = _ROOT / "apps/services/gateway/gateway/connections/profile_trigger.py"
    names: set[str] = set()
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module or ".")
        elif not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # An import in an ``if`` or a ``try`` runs at import too.
            hidden = [n for n in ast.walk(node) if isinstance(n, (ast.Import, ast.ImportFrom))]
            assert not hidden, ast.dump(node)[:80]
    assert names == {"__future__", "importlib", "typing", "acb_common"}


async def test_the_trigger_logs_the_class_of_a_failed_import_only(broken_import,
                                                                  monkeypatch) -> None:
    from gateway.connections import profile_trigger

    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(profile_trigger._log, "warning",
                        lambda event, **kw: seen.append((event, kw)))
    assert await profile_trigger.queue_profile(ORG, SERVER, profile_trigger.CONNECT) is False
    assert seen == [("connections.profile_job.queue_failed",
                     {"reason": "connect", "error": "ModuleNotFoundError"})]


# ── B11b: the week ──────────────────────────────────────────────────────────


def test_b11b_the_week_key_uses_the_iso_year_and_week() -> None:
    """Mutation: ``%Y-W%W`` gives ``2027-W00``."""
    assert profile_job.week_label(datetime(2027, 1, 1, 12, tzinfo=UTC)) == "2026-W53"
    assert profile_job.week_label(datetime(2024, 12, 30, tzinfo=UTC)) == "2025-W01"
    assert profile_job.week_label(datetime(2026, 12, 1, tzinfo=UTC)) == "2026-W49"


def test_b11b_the_slot_is_in_the_iso_week_and_on_a_quarter() -> None:
    at = profile_job.slot_at(CID, NOW)
    monday = datetime(2026, 12, 28, tzinfo=UTC)
    assert monday <= at < monday + timedelta(days=7)
    assert (at - monday) % timedelta(minutes=15) == timedelta(0)
    assert profile_job.slot_at(CID, at) == at


async def test_b11b_a_slot_after_now_queues_nothing(w) -> None:
    """Mutation: drop the slot check, and the job is queued before its slot."""
    slot = profile_job.slot_at(CID, NOW)
    await profile_job.seed_week(ORG, slot - timedelta(seconds=1))
    assert w.q.jobs == []
    await profile_job.seed_week(ORG, slot)
    [job] = w.q.jobs
    assert job["key"] == f"profile:{CID}:2026-W53" and job["run_at"] == slot
    assert job["payload"] == {"connection_id": CID, "reason": "week", "try": 1}


async def test_b11_the_seed_skips_a_row_that_is_not_connected_and_caches_the_week(w) -> None:
    w.rows = [_row(), _row(OTHER_CID, status="needs_reconnect", name="linear")]
    await profile_job.seed_week(ORG, NOW)
    assert [j["payload"]["connection_id"] for j in w.q.jobs] == [CID]
    w.q.seen.clear()
    await profile_job.seed_week(ORG, NOW + timedelta(minutes=5))
    assert w.q.seen == [] and len(w.q.jobs) == 1


# ── B12: an approval during a run ───────────────────────────────────────────


async def test_b12_an_approval_on_this_server_during_a_run_queues_one_follow_up(w) -> None:
    w.approvals = {(SERVER, "get_page"): "h1", ("linear", "x"): "h9"}
    w.during = lambda: w.approvals.update({(SERVER, "list_pages"): "h2"})
    await _run(w)
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "approve", "try": 1}
    assert job["key"] == f"profile:{CID}" and job["run_at"] == NOW + timedelta(seconds=90)


async def test_b12_an_approval_on_another_server_queues_none(w) -> None:
    """Mutation: compare the approvals of every server."""
    w.approvals = {(SERVER, "get_page"): "h1"}
    w.during = lambda: w.approvals.update({("linear", "list_issues"): "h3"})
    await _run(w)
    assert w.q.jobs == []


async def test_b12b_the_approval_follow_up_of_an_admin_job_does_not_ask_again(w) -> None:
    """Mutation: keep ``admin`` in the approval follow-up, and its run asks
    again. ``again`` False on a same hash sends 0 requests (B1,
    ``test_connection_profiler.py``)."""
    w.during = lambda: w.approvals.update({(SERVER, "get_page"): "h1"})
    await _run(w, "admin", 1, f"profile:{CID}:admin")
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "approve", "try": 1}
    assert job["key"] == f"profile:{CID}"
    assert w.profiles[0]["again"] is True
    w.during = None
    await _run(w, job["payload"]["reason"], job["payload"]["try"], job["key"])
    assert w.profiles[1]["again"] is False


async def test_b12_a_spend_follow_up_comes_first_and_the_settle_queues_one_job(w) -> None:
    w.result = profiler.Profile("stopped:limited")
    w.during = lambda: w.approvals.update({(SERVER, "get_page"): "h1"})
    await _run(w, "admin", 1, f"profile:{CID}:admin")
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "admin", "try": 2}
    assert job["key"] == f"profile:{CID}:admin"


# ── B13: the kind and the time budget ───────────────────────────────────────


def test_b13_the_kind_is_detached_not_idempotent_and_own_rows() -> None:
    """Mutation: register the kind with ``idempotent=True``."""
    saved = dict(worker._HANDLERS)
    try:
        worker._HANDLERS.clear()
        profile_job.register_jobs()
        entry = worker._HANDLERS[profile_job.KIND]
        assert entry.mode == "detached" and entry.idempotent is False
        assert entry.effect == "own_rows" and entry.policy is None
        assert profile_job.seed_week in worker.seed_hooks
        profile_job.register_jobs(replace=True)
        assert worker.seed_hooks.count(profile_job.seed_week) == 1
    finally:
        worker._HANDLERS.clear()
        worker._HANDLERS.update(saved)


def test_b13_one_run_fits_in_the_handler_timeout() -> None:
    """The list read starts before the checks of ``RUN_S``, so its two
    timeouts count too: 30 + 30 + 12 * 10 = 180 < 240. Mutation: set
    ``ON_BOUND_S`` to 20, and 300 is over 240."""
    from gateway import decide_features
    from gateway.connections import profiler_decide

    total = (profiler.RUN_S + mcp_tools.READ_TIMEOUT_S + mcp_tools.HANDSHAKE_TIMEOUT_S
             + profiler_decide.REQUESTS_CAP * decide_features.ON_BOUND_S)
    assert profiler_decide.REQUESTS_CAP == 12
    assert total < worker.HANDLER_TIMEOUT


# ── B14: the payload ────────────────────────────────────────────────────────


async def test_b14_each_enqueue_holds_exactly_the_three_keys(w) -> None:
    """Mutation: add ``organization_id`` to the payload of ``_enqueue``."""
    await profile_job.seed_week(ORG, NOW)
    await profile_job.after_save(ORG, SERVER, profile_job.CONNECT)
    w.q.jobs.clear()
    await profile_job.request(ORG, CID, profile_job.ADMIN)
    await profile_job.request(ORG, OTHER_CID, profile_job.ADMIN)  # no such row
    w.result = profiler.Profile("stopped:limited")
    await _run(w, "week", 1, f"profile:{CID}:2026-W53")
    w.result = profiler.Profile(profiler.SAVED)
    w.during = lambda: w.approvals.update({(SERVER, "t"): "h"})
    await _run(w, "connect", 1)
    assert [j["payload"]["reason"] for j in w.q.jobs] == ["admin", "week", "approve"]
    for job in w.q.jobs:
        assert set(job["payload"]) == PAYLOAD_KEYS
        assert job["max_attempts"] == 1


def test_b14_the_module_has_one_enqueue() -> None:
    """H8: every job of the kind goes through ``_enqueue``."""
    tree = ast.parse(_MODULE.read_text(encoding="utf-8"))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and n.func.attr == "enqueue"]
    assert len(calls) == 1
    owner = next(f for f in ast.walk(tree) if isinstance(f, ast.AsyncFunctionDef)
                 and any(c is n for n in ast.walk(f) for c in calls))
    assert owner.name == "_enqueue"


# ── B15: the hold ───────────────────────────────────────────────────────────


async def test_b15_a_lost_hold_writes_nothing_and_queues_no_follow_up(w) -> None:
    """Mutation: queue the follow-up before ``hold``."""
    w.q.hold_ok = False
    w.result = profiler.Profile("stopped:limited")
    w.during = lambda: w.approvals.update({(SERVER, "t"): "h"})
    await _run(w)
    assert w.q.order == ["hold"] and w.q.jobs == []


async def test_b15_a_complete_that_changed_no_row_queues_no_follow_up(w) -> None:
    w.q.complete_rows = 0
    w.result = profiler.Profile("stopped:limited")
    await _run(w)
    assert w.q.order == ["hold", "complete"] and w.q.jobs == []


# ── The request of "Read it again" ──────────────────────────────────────────


async def test_request_admin_is_due_now_and_a_second_press_adds_no_job(w) -> None:
    first = await profile_job.request(ORG, CID, profile_job.ADMIN)
    second = await profile_job.request(ORG, CID, profile_job.ADMIN)
    assert first.created and not second.created
    [job] = w.q.jobs
    assert job["key"] == f"profile:{CID}:admin" and job["run_at"] == NOW


async def test_request_refuses_a_week_reason(w) -> None:
    with pytest.raises(ValueError):
        await profile_job.request(ORG, CID, profile_job.WEEK)
    assert w.q.jobs == []


# ── SEM-16a: the door of "Read it again" (task 3746, §10.14) ────────────────


async def test_the_door_queues_one_admin_job_and_a_second_press_adds_none(w) -> None:
    """Mutation: call ``request`` with another reason, or drop the guard's
    reading of ``created``, and this fails."""
    from gateway.connections import profile_trigger

    assert await profile_trigger.request_profile(ORG, CID) == profile_trigger.QUEUED
    assert await profile_trigger.request_profile(ORG, CID) == profile_trigger.LIVE
    [job] = w.q.jobs
    assert job["key"] == f"profile:{CID}:admin" and job["run_at"] == NOW
    assert job["payload"] == {"connection_id": CID, "reason": "admin", "try": 1}


@pytest.mark.parametrize("off", ["connection_model_orgs", "job_queue"])
async def test_the_door_answers_off_and_queues_nothing_when_off(w, monkeypatch, off) -> None:
    from gateway.connections import profile_trigger

    monkeypatch.setattr(get_settings(), off, "" if off == "connection_model_orgs" else False,
                        raising=False)
    assert await profile_trigger.request_profile(ORG, CID) == profile_trigger.OFF
    assert w.q.jobs == []


async def test_the_door_answers_off_for_a_connection_that_the_org_does_not_hold(w) -> None:
    from gateway.connections import profile_trigger

    assert await profile_trigger.request_profile(ORG, OTHER_CID) == profile_trigger.OFF
    assert w.q.jobs == []


async def test_the_door_answers_failed_on_a_fault_and_logs_the_class_only(w, monkeypatch) -> None:
    """Mutation: drop the guard of ``request_profile``, and this raises."""
    from gateway.connections import profile_trigger

    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(profile_trigger._log, "warning",
                        lambda event, **kw: seen.append((event, kw)))
    monkeypatch.setattr(queue, "enqueue", _fault)
    assert await profile_trigger.request_profile(ORG, CID) == profile_trigger.FAILED
    assert seen == [("connections.profile_job.request_failed", {"error": "RuntimeError"})]


async def test_the_door_answers_failed_when_profile_job_cannot_import(broken_import) -> None:
    from gateway.connections import profile_trigger

    assert await profile_trigger.request_profile(ORG, CID) == profile_trigger.FAILED


# ── SEM-18b-1: the API door and the job of an ``api:`` row (§10.15) ─────────


def _api_row(cid: str = CID) -> Any:
    from gateway.connections.api import connect
    from gateway.connections.api.zoho_books import ZOHO_BOOKS

    return store.Connection(
        id=cid, organization_id=ORG, provider="api:zoho_books", owning_app="integrations",
        scope_kind="org", member_email=None, status="connected",
        provider_meta={connect.META_OPS_HASH: connect.ops_hash(ZOHO_BOOKS)}, scopes=(),
        connected_by="admin@a.test", last_sync_at=None, last_error=None, created_at=None,
        updated_at=None)


async def test_api_door_queues_one_connect_job_due_90_s_later(w) -> None:
    """D-18b-6. The door queues reason ``connect`` with the key
    ``profile:<id>``. A second connect while the job is live adds none."""
    from gateway.connections import profile_trigger

    w.rows = [_api_row()]
    assert await profile_trigger.queue_api_profile(ORG, CID) is True
    assert await profile_trigger.queue_api_profile(ORG, CID) is False
    [job] = w.q.jobs
    assert job["payload"] == {"connection_id": CID, "reason": "connect", "try": 1}
    assert job["key"] == f"profile:{CID}" and job["run_at"] == NOW + timedelta(seconds=90)


@pytest.mark.parametrize("off", ["connection_model_orgs", "job_queue"])
async def test_api_door_queues_nothing_when_off_or_for_another_org(w, monkeypatch, off) -> None:
    from gateway.connections import profile_trigger

    w.rows = [_api_row()]
    assert await profile_trigger.queue_api_profile(ORG, OTHER_CID) is False
    monkeypatch.setattr(get_settings(), off, "" if off == "connection_model_orgs" else False,
                        raising=False)
    assert await profile_trigger.queue_api_profile(ORG, CID) is False
    assert w.q.jobs == []


async def test_api_door_never_raises_and_logs_the_class_only(w, monkeypatch) -> None:
    """Mutation: drop the guard of ``queue_api_profile``, and this raises."""
    from gateway.connections import profile_trigger

    seen: list[tuple[str, dict[str, Any]]] = []
    monkeypatch.setattr(profile_trigger._log, "warning",
                        lambda event, **kw: seen.append((event, kw)))
    w.rows = [_api_row()]
    monkeypatch.setattr(queue, "enqueue", _fault)
    assert await profile_trigger.queue_api_profile(ORG, CID) is False
    assert await profile_trigger.queue_api_profile(ORG, "not-a-uuid") is False
    assert seen == [("connections.profile_job.queue_failed",
                     {"reason": "connect", "error": "RuntimeError"}),
                    ("connections.profile_job.queue_failed",
                     {"reason": "connect", "error": "ValueError"})]


async def test_api_door_answers_false_when_profile_job_cannot_import(broken_import) -> None:
    from gateway.connections import profile_trigger

    assert await profile_trigger.queue_api_profile(ORG, CID) is False


async def test_the_job_of_an_api_row_runs_the_profile_with_no_server(w) -> None:
    """The job runs an ``api:`` row with no change: ``_server_of`` gives
    None, so no approval hash is read, and ``profiler.profile`` runs."""
    w.rows = [_api_row()]
    w.approvals = {("zoho_books", "x"): "a" * 64}
    await _run(w)
    assert w.profiles == [{"org": ORG, "cid": CID, "again": False}]
    assert w.q.order == ["hold", "complete"] and w.q.jobs == []


def test_the_three_api_connect_paths_call_the_door_with_the_saved_row() -> None:
    """D-18b-6. ``_finish``, ``connect_salesforce`` and
    ``connect_org_template`` each call ``profile_trigger.queue_api_profile``
    once, with the org and the id of the saved row, never a body value.
    Mutation: drop one call -> red."""
    path = _ROOT / "apps/services/gateway/gateway/routes/integrations_api_connect.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls: dict[str, list[str]] = {}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                    and sub.func.attr == "queue_api_profile"):
                calls.setdefault(node.name, []).append(
                    ", ".join(ast.unparse(a) for a in sub.args))
    assert calls == {"_finish": ["org, row.id"], "connect_salesforce": ["org, row.id"],
                     "connect_org_template": ["org, row.id"]}
