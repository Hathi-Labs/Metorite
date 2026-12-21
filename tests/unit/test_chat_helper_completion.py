"""``POST /chat/helper-completion``: the chat helpers call as the member (task 6408).

The web app's suggestions and compaction called the gateway's ``/v1`` with the
LLM bearer and no member. A box with the per-box deployment key refuses that
call (``console_resolve._require_proven_member_on_deployment``). This door
makes the one model call as the SESSION's member instead.

What must hold:

* No session member: 401, and no model call.
* An org or member field in the body changes nothing. The member is the
  session's, and the call binds it as verified (``job_member_scope``).
* ``kind`` outside the list: 422. ``max_tokens`` and ``temperature`` are
  clamped. Only a listed tier passes as the model.
* A 402 of the Router answers 402. Each other fault answers 502 with one
  fixed detail, and no exception or model text.
* End to end on a deployment-key box, with a stubbed Console: the call carries
  ``X-CC-Member`` of the session and ``X-CC-Member-Proven: 1``.

No case makes a real model call.
"""
from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, console_resolve, get_current_user
from acb_auth.permissions import NO_ACCESS
from acb_common._log import bind_run_context
from acb_common.settings import get_settings
from acb_llm import context
from acb_llm.routed import RoutedRefusal, run_attribution
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes import chat_helper as ch

ORG = "11111111-1111-1111-1111-111111111111"
OTHER_ORG = "22222222-2222-2222-2222-222222222222"
ME = "ana@acme.test"
BYSTANDER = "eve@other.test"
SECRET_TEXT = "sk-live-vendor-secret-in-the-error"


@pytest.fixture(autouse=True)
def _clean_context():
    import structlog

    structlog.contextvars.clear_contextvars()
    yield
    structlog.contextvars.clear_contextvars()


def _user(email: str | None = ME) -> UserContext:
    if email is None:
        return UserContext(email=None, role=UserRole.EMPLOYEE, access=NO_ACCESS)
    return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:chat"], roles=["member"]))


def _client(user: UserContext, *, bind: str | None = None) -> TestClient:
    """The route behind a session of ``user``. ``bind`` names a member that the
    session binds in the run context, as branch 1a of ``get_current_user``."""

    async def _session() -> UserContext:
        if bind:
            bind_run_context(user=bind, member_verified=True)
        return user

    app = FastAPI()
    app.include_router(ch.router)
    app.dependency_overrides[get_current_user] = _session
    return TestClient(app)


def _answer(content: str | None) -> Any:
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


class FakeCall:
    """A stand-in for ``acompletion_with_fallback``. It records each call and
    the attribution that the Router would read at that moment."""

    def __init__(self, content: str | None = "ok", error: BaseException | None = None) -> None:
        self.content = content
        self.error = error
        self.calls: list[dict[str, Any]] = []
        self.seen: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> tuple[Any, str]:
        self.calls.append(kwargs)
        self.seen.append(run_attribution())
        if self.error is not None:
            raise self.error
        return _answer(self.content), "used-model"


@pytest.fixture
def fake(monkeypatch) -> FakeCall:
    call = FakeCall()
    monkeypatch.setattr(context, "acompletion_with_fallback", call)
    return call


def _body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "kind": "suggestions",
        "model": "tier-fast",
        "max_tokens": 150,
        "temperature": 0.7,
        "messages": [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}],
    }
    body.update(over)
    return body


# ── Who is asking ───────────────────────────────────────────────────────────


def test_no_session_member_is_401_and_no_call(fake) -> None:
    """Mutation: drop the router gate and the member check -> a call runs -> red."""
    res = _client(_user(None)).post("/chat/helper-completion", json=_body())
    assert res.status_code == 401
    assert fake.calls == []


def test_the_call_runs_as_the_session_member_even_with_nothing_bound(fake) -> None:
    """The route binds the member itself (``job_member_scope``), as verified.

    Mutation: drop ``job_member_scope`` -> member None -> red.
    """
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 200, res.text
    assert res.json() == {"content": "ok"}
    assert fake.seen[0]["member"] == ME
    assert fake.seen[0]["member_proven"] is True
    assert fake.seen[0]["module_slug"] == "chat"


def test_a_body_org_or_member_is_ignored(fake) -> None:
    """A body that names another org or member changes nothing.

    The session bound a bystander too, and the route still bills the
    session's user (``job_member_scope`` drops an inherited member).
    """
    body = _body(organization_id=OTHER_ORG, org=OTHER_ORG, member=BYSTANDER,
                 email=BYSTANDER, user=BYSTANDER)
    res = _client(_user(), bind=BYSTANDER).post("/chat/helper-completion", json=body)
    assert res.status_code == 200, res.text
    assert fake.seen[0]["member"] == ME
    call = fake.calls[0]
    assert BYSTANDER not in json.dumps(call)
    assert OTHER_ORG not in json.dumps(call)


# ── The body ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["chat", "agent", "", "SUGGESTIONS", None])
def test_a_kind_off_the_list_is_422(fake, kind) -> None:
    res = _client(_user()).post("/chat/helper-completion", json=_body(kind=kind))
    assert res.status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize("body", [
    _body(messages=[]),
    _body(messages=[{"role": "tool", "content": "x"}]),
    _body(messages=[{"role": "user", "content": "x"}] * (ch.MAX_MESSAGES + 1)),
    _body(messages=[{"role": "user", "content": "x" * (ch.MAX_CONTENT_CHARS + 1)}]),
])
def test_messages_are_bounded(fake, body) -> None:
    res = _client(_user()).post("/chat/helper-completion", json=body)
    assert res.status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize(("kind", "asked", "sent"), [
    ("suggestions", 150, 150),
    ("suggestions", 100_000, 150),
    ("suggestions", 0, 150),
    ("suggestions", -5, 150),
    ("suggestions", None, 150),
    ("suggestions", 40, 40),
    ("compact", 1_200, 1_200),
    ("compact", 50_000, 1_200),
])
def test_max_tokens_is_clamped_to_the_cap_of_the_kind(fake, kind, asked, sent) -> None:
    """Mutation: send the asked value -> 100000 reaches the model -> red."""
    res = _client(_user()).post("/chat/helper-completion",
                                json=_body(kind=kind, max_tokens=asked))
    assert res.status_code == 200, res.text
    assert fake.calls[0]["max_tokens"] == sent


@pytest.mark.parametrize(("kind", "asked", "sent"), [
    ("suggestions", 0.7, 0.7),
    ("suggestions", 5.0, 1.0),
    ("suggestions", -1.0, 0.0),
    ("suggestions", None, 0.7),
    ("compact", None, 0.2),
])
def test_temperature_is_clamped(fake, kind, asked, sent) -> None:
    res = _client(_user()).post("/chat/helper-completion",
                                json=_body(kind=kind, temperature=asked))
    assert res.status_code == 200, res.text
    assert fake.calls[0]["temperature"] == sent


@pytest.mark.parametrize(("asked", "sent"), [
    ("tier-fast", "tier-fast"),
    ("tier-balanced", "tier-balanced"),
    ("tier-powerful", "tier-fast"),
    ("openai/gpt-4o", "tier-fast"),
    (None, "tier-fast"),
])
def test_only_a_listed_tier_passes_as_the_model(fake, asked, sent) -> None:
    res = _client(_user()).post("/chat/helper-completion", json=_body(model=asked))
    assert res.status_code == 200, res.text
    assert fake.calls[0]["model"] == sent


@pytest.mark.parametrize(("kind", "feature"), [
    ("suggestions", "chat.suggestions"), ("compact", "chat.compact"),
])
def test_the_call_names_its_feature_and_turns_thinking_off(fake, kind, feature) -> None:
    _client(_user()).post("/chat/helper-completion", json=_body(kind=kind))
    call = fake.calls[0]
    assert call["feature"] == feature
    assert call["source"] == "chat"
    assert call["thinking"] == {"type": "disabled"}
    assert call["messages"] == [{"role": "system", "content": "s"},
                                {"role": "user", "content": "u"}]


def test_a_blank_answer_is_blank_content(fake) -> None:
    fake.content = None
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 200
    assert res.json() == {"content": ""}


# ── The faults ──────────────────────────────────────────────────────────────


def test_a_402_of_the_router_is_402(fake) -> None:
    """Mutation: map every refusal to 502 -> red."""
    fake.error = RoutedRefusal(402, SECRET_TEXT)
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 402
    assert SECRET_TEXT not in res.text
    assert res.json()["detail"]["code"] == "no_credits"


@pytest.mark.parametrize("error", [
    RoutedRefusal(400, SECRET_TEXT),
    RoutedRefusal(403, SECRET_TEXT),
    RuntimeError(SECRET_TEXT),
    TimeoutError(SECRET_TEXT),
    ValueError(SECRET_TEXT),
])
def test_any_other_fault_is_a_fixed_502(fake, error) -> None:
    """Mutation: put ``str(exc)`` in the detail -> the secret text shows -> red."""
    fake.error = error
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 502
    assert res.json() == {"detail": ch.FAILED_DETAIL}
    assert SECRET_TEXT not in res.text


# ── End to end on a deployment-key box ──────────────────────────────────────

CONSOLE_URL = "https://console.metorite.test"
DEPLOYMENT_KEY = "cc_depl_" + "f" * 24


class FakeConsole:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.status = 200
        self.body: Any = {
            "id": "c1", "object": "chat.completion", "model": "tier-fast",
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": '["a", "b", "c"]'}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 3, "total_tokens": 6},
        }

    def _handle(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.requests.append(request)
        return httpx.Response(self.status, json=self.body)

    def client(self, timeout: Any = None):
        return httpx.AsyncClient(transport=httpx.MockTransport(self._handle), timeout=5.0)


@pytest.fixture
def depl_box(monkeypatch) -> FakeConsole:
    """A box that bills through the per-box deployment key, as Aroh does."""
    console = FakeConsole()
    monkeypatch.setenv("CUSTOMER_CONSOLE_URL", CONSOLE_URL)
    monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "")
    monkeypatch.setenv("CUSTOMER_CONSOLE_DEPLOYMENT_KEY", DEPLOYMENT_KEY)
    monkeypatch.setenv("CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY", "true")
    monkeypatch.setenv("ROUTER_SERVING_ENABLED", "true")
    get_settings.cache_clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", console.client)
    try:
        yield console
    finally:
        get_settings.cache_clear()


def test_a_deployment_key_box_gets_the_proven_session_member(depl_box) -> None:
    """The defect of task 6408, end to end: the Console sees the member, proven.

    Mutation: drop ``job_member_scope`` (and no session bind) -> the local
    refusal names "needs the acting member" -> 502 -> red.
    """
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 200, res.text
    assert res.json() == {"content": '["a", "b", "c"]'}
    [req] = depl_box.requests
    assert req.headers["Authorization"] == f"Bearer {DEPLOYMENT_KEY}"
    assert req.headers["X-CC-Member"] == ME
    assert req.headers["X-CC-Member-Proven"] == "1"
    sent = json.loads(req.content)
    assert sent["model"] == "tier-fast"
    assert sent["max_tokens"] == 150


def test_a_402_of_the_console_reaches_the_web_as_402(depl_box) -> None:
    depl_box.status = 402
    depl_box.body = {"detail": SECRET_TEXT}
    res = _client(_user()).post("/chat/helper-completion", json=_body())
    assert res.status_code == 402
    assert SECRET_TEXT not in res.text
