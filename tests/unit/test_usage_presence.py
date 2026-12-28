"""USG-2 (task 7035): ``POST /usage/presence``, with no database.

Spec: ``project-docs/specs/operator_usage_analytics.md`` §5.1. The org and the
person come from the session, and a failure is quiet. The rows and the tenant
rule are in ``test_usage_rls_r8.py``.
"""
from __future__ import annotations

import asyncio
import contextlib
import uuid

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from acb_auth import build_access, get_current_user
from acb_auth.roles import AgentScope, SandboxScope, UserContext, UserRole
from acb_common.settings import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import usage_presence

ORG = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
APP = "33333333-3333-4333-8333-333333333333"


def _user(**extra) -> UserContext:
    return UserContext(email="Ana@Example.com", role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:crm"], roles=["member"]), **extra)


class _Seam:
    """The tenant session of the route: it keeps each org and each statement."""

    def __init__(self) -> None:
        self.orgs: list[str] = []
        self.ran: list[tuple[str, dict]] = []
        self.fault: Exception | None = None

    @contextlib.asynccontextmanager
    async def session(self, org):
        self.orgs.append(org)
        yield self

    async def execute(self, statement, params=None):
        if self.fault is not None:
            raise self.fault
        self.ran.append((str(statement), params or {}))


class _Log:
    def __init__(self) -> None:
        self.lines: list[tuple[str, dict]] = []

    def __getattr__(self, _level):
        return lambda event, **kw: self.lines.append((event, kw))


@pytest.fixture
def seam(monkeypatch):
    s = _Seam()
    s.log = _Log()
    monkeypatch.setattr(usage_presence, "tenant_session", s.session)
    monkeypatch.setattr(usage_presence, "_log", s.log)
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", ORG)
    monkeypatch.setenv("JOB_QUEUE", "1")
    get_settings.cache_clear()
    yield s
    get_settings.cache_clear()


def _post(body: dict, user: UserContext | None = None):
    app = FastAPI()
    app.include_router(usage_presence.router)
    app.dependency_overrides[get_current_user] = lambda: user or _user()
    return TestClient(app).post("/usage/presence?org=" + OTHER, json=body,
                                headers={"X-Organization-Id": OTHER})


# ── The flag ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("raw", "org", "on"), [
    ("", ORG, False), ("*", ORG, True), (f" {ORG.upper()} , x", ORG, True),
    (OTHER, ORG, False), ("*", "", False), ("*", None, False)])
def test_the_flag_reads_a_comma_list(monkeypatch, raw, org, on) -> None:
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", raw)
    get_settings.cache_clear()
    try:
        assert usage_presence.presence_allowed(org) is on
    finally:
        get_settings.cache_clear()


def test_a_flag_that_cannot_be_read_is_off(monkeypatch) -> None:
    def broken():
        raise RuntimeError("no settings")

    monkeypatch.setattr(usage_presence, "get_settings", broken)
    assert usage_presence.presence_allowed(ORG) is False


@pytest.mark.parametrize("raw", ["", OTHER])
def test_off_runs_no_statement_and_says_off(seam, monkeypatch, raw) -> None:
    monkeypatch.setenv("USAGE_PRESENCE_ORGS", raw)
    get_settings.cache_clear()
    res = _post({"module": "crm"})
    assert (res.status_code, res.json()) == (200, {"on": False})
    assert seam.orgs == [] and seam.ran == []


def test_with_the_job_queue_off_the_answer_is_off(seam, monkeypatch) -> None:
    """No prune runs then, so no row may start its life."""
    monkeypatch.setenv("JOB_QUEUE", "0")
    get_settings.cache_clear()
    assert _post({"module": "crm"}).json() == {"on": False}
    assert seam.orgs == [] and seam.ran == []


# ── What the server decides ─────────────────────────────────────────────────


def test_the_org_and_the_person_are_the_ones_of_the_session(seam) -> None:
    res = _post({"module": "crm"})
    assert (res.status_code, res.json()) == (200, {"on": True})
    assert seam.orgs == [ORG]
    limit, record = seam.ran
    assert "statement_timeout" in limit[0] and limit[1] == {"ms": "1000"}
    assert record[1] == {"org": ORG, "email": "Ana@Example.com", "module": "crm", "app": None}
    assert seam.log.lines == []


@pytest.mark.parametrize("extra", [
    {"organization_id": OTHER}, {"org": OTHER}, {"org_slug": "other"}, {"user_id": OTHER},
    {"email": "bo@example.com"}, {"member": "bo@example.com"}, {"minute": "2026-12-28T10:00:00Z"},
    {"at": "2026-12-28T10:00:00Z"}, {"path": "/crm"}, {"title": "Acme"},
])
def test_an_org_a_person_or_any_other_field_in_the_body_gets_422(seam, extra) -> None:
    assert _post({"module": "crm", **extra}).status_code == 422
    assert seam.orgs == [] and seam.ran == []


@pytest.mark.parametrize("body", [
    {}, {"module": None}, {"module": "app:acme-payroll"}, {"module": ["crm"]},
    {"module": "custom-app", "app_id": "acme-payroll"},
])
def test_a_bad_value_gets_422(seam, body) -> None:
    assert _post(body).status_code == 422
    assert seam.ran == []


def test_an_app_id_goes_with_a_custom_app_only(seam) -> None:
    _post({"module": "custom-app", "app_id": APP})
    _post({"module": "crm", "app_id": APP})
    assert [p["app"] for _s, p in seam.ran if "app" in p] == [APP, None]


# ── Who is not a person ─────────────────────────────────────────────────────


@pytest.mark.parametrize("who", [
    {"agent": AgentScope(connection_id=str(uuid.uuid4()))},
    {"sandbox": SandboxScope(run_id="r", thread_id="t", phase="run")},
    {"run_agent": "builder"},
])
def test_an_agent_a_sandbox_and_a_dispatched_run_write_nothing(seam, who) -> None:
    res = _post({"module": "crm"}, _user(**who))
    assert (res.status_code, res.json()) == (200, {"on": True})
    assert seam.orgs == [] and seam.ran == []


def test_an_actor_with_no_address_or_no_access_writes_nothing(seam) -> None:
    from dataclasses import replace

    suspended = replace(_user(), access=build_access([], roles=[], is_active=False))
    for user in (replace(_user(), email="system:internal"), replace(_user(), email=None), suspended):
        assert _post({"module": "crm"}, user).json() == {"on": True}
    assert seam.orgs == []


# ── A failure is quiet ──────────────────────────────────────────────────────


def test_a_failure_answers_on_and_logs_the_class_only(seam) -> None:
    seam.fault = RuntimeError("zz-secret Ana@Example.com crm")
    res = _post({"module": "crm"})
    assert (res.status_code, res.json()) == (200, {"on": True})
    assert seam.log.lines == [("usage_presence.write_failed", {"error": "RuntimeError"})]


def test_the_line_of_a_failure_holds_no_address_of_the_run_context(seam, monkeypatch) -> None:
    """The auth layer binds the address to each log line of the request."""
    from acb_common import bind_run_context, get_run_context, run_context_scope

    held: list[dict] = []
    monkeypatch.setattr(usage_presence, "_log", type("L", (), {
        "warning": lambda _s, _event, **_kw: held.append(dict(get_run_context()))})())
    seam.fault = RuntimeError("x")

    async def go() -> dict:
        with run_context_scope():
            bind_run_context(user="ana@example.com", app="crm", member_verified=True)
            await usage_presence.record_presence(
                usage_presence.PresenceBody(module="crm"), _user())
            return dict(get_run_context())

    after = asyncio.run(go())
    assert held == [{}]
    assert after["user"] == "ana@example.com", "the request keeps its context"


# ── No echo ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", [
    '{"module":"zz-surr-\\ud800-secret"}', '{"module":"zz-secret"}', '{"module":["zz-secret"]}',
    '{"module":"crm","zz-secret":1}', '{"module":"crm","zz-secret-\\ud800":"zz-secret"}',
    '{"module":"custom-app","app_id":"zz-secret-\\ud800"}', '{"module":"crm","app_id":"zz-secret"}',
    '"zz-secret"', '["zz-secret"]', 'zz-secret', '{"zz-secret":', b'{"module":"zz-secret-\xff"}',
])
def test_a_refused_body_comes_back_in_no_answer_and_no_log_line(
    seam, caplog, capfd, raw,
) -> None:
    caplog.set_level(0)
    app = FastAPI()
    app.include_router(usage_presence.router)
    app.dependency_overrides[get_current_user] = _user
    with TestClient(app, raise_server_exceptions=False) as client:
        res = client.post("/usage/presence", content=raw,
                          headers={"content-type": "application/json"})
    assert res.status_code == 422
    out = capfd.readouterr()
    for text in (res.text, caplog.text, out.out, out.err, str(seam.log.lines)):
        assert "zz-" not in text and "ud800" not in text
    assert seam.ran == []


# ── The app ─────────────────────────────────────────────────────────────────


def test_the_route_is_on_the_app_and_is_not_public() -> None:
    from gateway.main import PUBLIC_ROUTES, app

    assert set(app.openapi()["paths"]["/usage/presence"]) == {"post"}
    assert not [p for p in PUBLIC_ROUTES if "usage" in str(p)]
