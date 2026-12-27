"""OB-16b (task 1357): each failed connect of a calendar or of Drive leaves one log
line with its cause. Hermetic: the real routes, the real signer, no database.

Mutations that turn a test red: drop a ``_refused`` or a ``started`` call, log the
state or the address, or write the ``expired`` line for a forged state.
"""

from __future__ import annotations

import re
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway import connect_cause as cc
from gateway.calendar_sync.provider import ProviderError
from gateway.crm_sources.base import SourceCredential
from gateway.kb_sources.base import SourceError
from gateway.routes.email.transport import oauth
from gateway.routes.email.transport.signing import OAUTH_STATE_TTL_SECONDS, sign_state
from gateway.routes.knowledge import sources
from gateway.routes.tasks import calendar_connections as cal
from structlog.testing import capture_logs

ORG = "11111111-1111-4111-8111-111111111111"
ME = "ana@cause.test"
DRIVE = "/knowledge/sources/google_drive"


class Provider:
    """A calendar and a Drive. ``fails`` is what the code exchange raises."""

    provider = "google_calendar"
    fails: Exception | None = None
    scopes: tuple[str, ...] = ()

    def consent_url(self, *, state: str, **_kw: Any) -> str:
        return f"https://consent.test/?state={state}"

    async def exchange_code(self, code: str) -> Any:
        if self.fails:
            raise self.fails
        later = datetime.now(UTC) + timedelta(hours=1)
        return SourceCredential("at", "rt", later, scopes=self.scopes)

    async def account_identity(self, _cred: Any) -> Any:
        return SimpleNamespace(email="ana@cause.test", account_id="1")


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> Any:
    settings = get_settings()
    for name, value in (("gateway_session_secret", "ob16b-hermetic-secret-of-32-characters"),
                        ("knowledge_enabled", True), ("knowledge_orgs", "*"),
                        ("knowledge_sources", "*"), ("knowledge_source_google", "*"),
                        ("calendar_sync_read", "*"), ("calendar_sync_members", "")):
        monkeypatch.setattr(settings, name, value, raising=False)
    prov = Provider()
    for row in ("google_calendar", "outlook_calendar"):
        monkeypatch.setitem(cal.PROVIDERS, row, lambda: prov)
    monkeypatch.setattr(cal.flags, "multi_account_allowed", lambda *_a: False)
    monkeypatch.setattr(sources, "google_client", lambda: None)
    monkeypatch.setattr(sources, "make_source", lambda _client: prov)
    from gateway.routes import knowledge
    from gateway.routes.tasks import router as tasks_router

    app = FastAPI()
    for router in (oauth.router, tasks_router, knowledge.router):
        app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: UserContext(
        email="Ana@Cause.test", role=UserRole.EMPLOYEE, organization_id=ORG,
        access=build_access(["feature:tasks", "feature:email", "feature:knowledge"]))
    return SimpleNamespace(prov=prov, http=TestClient(app, follow_redirects=False))


def _state(purpose: str, *, age: float = 0, member: str = ME) -> str:
    return sign_state(purpose=purpose, org=ORG, member=member, now=time.time() - age)


def _lines(logs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The lines of the connect, and the proof that the module adds no name.

    ``capture_logs`` skips the request context, which names the signed-in member."""
    found = [e for e in logs if str(e.get("event", "")).startswith("connect.")]
    for line in found:
        assert set(line) <= {"event", "log_level", "surface", "provider", "attempt", "cause", "reason"}
        assert re.fullmatch(r"[0-9a-f]{12}", line["attempt"])
        assert "@" not in str(line)
    return found


# The surface and provider of the log, the callback path, and the purpose of its state.
FLOWS = {
    "google": ("calendar", "/email/oauth/gmail/callback", cal.STATE_PURPOSE["google"]),
    "outlook": ("calendar", "/email/oauth/microsoft/callback", cal.STATE_PURPOSE["outlook"]),
    "google_drive": ("documents", f"{DRIVE}/callback", sources.STATE_PURPOSE),
}


@pytest.mark.parametrize(("flow", "query", "cause", "reason"), [
    ("google", {"error": "access_denied"}, "declined", "consent_declined"),
    ("google", {"error": "admin_policy_enforced"}, "admin_blocked", "admin_policy_enforced"),
    ("google", {}, "failed", "no_code"),
    ("outlook", {"error": "access_denied"}, "declined", "consent_declined"),
    ("outlook", {"error": "access_denied", "error_description": "AADSTS90094: ann@x.test"},
     "admin_blocked", "admin_consent"),
    ("outlook", {"error": "ann@x.test <b>"}, "failed", "not_a_code"),
    ("google_drive", {"error": "access_denied"}, "declined", "access_denied"),
    ("google_drive", {"error": "admin_policy_enforced"}, "admin_blocked", "admin_policy_enforced"),
    ("google_drive", {}, "failed", "no_code"),
])
def test_a_refusal_of_the_provider_is_logged_by_cause(world, flow, query, cause, reason) -> None:
    surface, path, purpose = FLOWS[flow]
    with capture_logs() as logs:
        answer = world.http.get(path, params={"state": _state(purpose), **query})
    assert answer.status_code == 302
    [line] = _lines(logs)
    assert (line["event"], line["surface"], line["provider"]) == ("connect.failed", surface, flow)
    assert (line["cause"], line["reason"]) == (cause, reason)


@pytest.mark.parametrize(("flow", "fails", "cause", "reason"), [
    ("google", ProviderError("scope_missing"), "declined", "scope_missing"),
    ("outlook", RuntimeError("ann@x.test"), "failed", "exchange_failed"),
    ("google_drive", SourceError("invalid_grant"), "failed", "exchange_failed"),
    ("google_drive", None, "declined", "scope_missing"),
])
def test_a_grant_that_does_not_serve_is_logged_by_cause(world, flow, fails, cause, reason) -> None:
    world.prov.fails = fails
    _surface, path, purpose = FLOWS[flow]
    with capture_logs() as logs:
        world.http.get(path, params={"state": _state(purpose), "code": "c"})
    [line] = _lines(logs)
    assert (line["event"], line["cause"], line["reason"]) == ("connect.failed", cause, reason)


@pytest.mark.parametrize("flow", FLOWS)
def test_an_expired_state_is_logged_and_the_caller_learns_nothing(world, flow) -> None:
    """The answer of an expired state stays the answer of a forged one."""
    surface, path, purpose = FLOWS[flow]
    old = _state(purpose, age=OAUTH_STATE_TTL_SECONDS + 5)
    forged = old[:-3] + ("AAA" if old[-3:] != "AAA" else "BBB")
    other = _state(purpose, age=OAUTH_STATE_TTL_SECONDS + 5, member="bob@cause.test")
    answers = []
    for state, causes in ((old, ["expired"]), (forged, []), (other, [])):
        with capture_logs() as logs:
            got = world.http.get(path, params={"state": state, "code": "c"})
        assert [e["cause"] for e in _lines(logs)] == causes
        answers.append((got.status_code, got.headers.get("location"), got.text))
    assert answers[0] == answers[1] == answers[2]
    assert cc.note_expired(surface, flow, _state(purpose), purpose=purpose, org=ORG, member=ME) is False


@pytest.mark.parametrize("flow", FLOWS)
def test_an_abandoned_connect_is_a_start_with_no_other_line(world, flow) -> None:
    """The start and the end of one try share ``attempt``. Another try has its own."""
    surface, path, _purpose = FLOWS[flow]
    url = f"{DRIVE}/connect" if surface == "documents" else f"/tasks/calendar/connections/{flow}/connect"
    with capture_logs() as logs:
        states = [world.http.post(url).json()["url"].split("state=")[1] for _ in range(2)]
        world.http.get(path, params={"state": states[1], "error": "access_denied"})
    gone, back, end = _lines(logs)
    assert [e["event"] for e in (gone, back, end)] == ["connect.started"] * 2 + ["connect.failed"]
    assert back["attempt"] == end["attempt"] != gone["attempt"]
    assert not any(s in str(_lines(logs)) for s in states)


def _down() -> Any:
    raise RuntimeError("the database is down: ann@x.test")


@pytest.mark.parametrize("flow", FLOWS)
def test_a_fault_of_our_own_is_a_failed_line_and_never_an_abandoned_try(world, monkeypatch, flow) -> None:
    """The save fails after the consent. The member still gets the 500 of before."""
    surface, path, purpose = FLOWS[flow]
    monkeypatch.setattr(cal, "_tenant_session", _down)
    monkeypatch.setattr(sources.core, "_tenant_session", _down)
    monkeypatch.setattr(sources, "drive_grant_refusal", lambda _cred: None)
    http = TestClient(world.http.app, follow_redirects=False, raise_server_exceptions=False)
    with capture_logs() as logs:
        answer = http.get(path, params={"state": _state(purpose), "code": "c"})
    assert answer.status_code == 500
    [line] = _lines(logs)
    assert (line["event"], line["surface"], line["provider"]) == ("connect.failed", surface, flow)
    assert (line["cause"], line["reason"]) == ("failed", cc.INTERNAL_ERROR)


def test_a_finished_connect_shares_the_attempt_of_its_start() -> None:
    with capture_logs() as logs:
        cc.started("calendar", "google", "s1")
        cc.finished("calendar", "google", "s1")
    start, end = _lines(logs)
    assert (end["event"], end["attempt"]) == ("connect.finished", start["attempt"])
