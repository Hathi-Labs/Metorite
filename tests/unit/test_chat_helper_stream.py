"""``POST /chat/helper-stream``: the direct chat mode calls as the member. PLN-6b.

Spec: ``seat_plans.md`` §11.1, Metorite task 6800.

The direct mode of the web chat called the gateway's ``/v1`` with the LLM bearer
and no member. This door makes the same streamed call as the SESSION's member.

What must hold:

* The member is the session's. A body field and a header change nothing.
* No session: 401, and no model call.
* Each piece leaves when it comes. ``[DONE]`` ends a whole answer only.
* A refusal before the first piece keeps its status and names its cause.
* A client that leaves stops the call, and the stream to the Console closes.

The end-to-end cases run the real path to the Console on a deployment-key box.
Only the network is a stub. No case makes a real model call.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest

pytest.importorskip("sqlalchemy")

from acb_auth import UserContext, UserRole, build_access, console_resolve, get_current_user
from acb_auth.permissions import NO_ACCESS
from acb_common._log import bind_run_context
from acb_common.settings import get_settings
from acb_llm import context
from acb_llm.context import StreamFirstChunkTimeout
from acb_llm.routed import RoutedRefusal, run_attribution
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from gateway.routes import chat_helper as ch

DOOR = "/chat/helper-stream"
ORG = "11111111-1111-1111-1111-111111111111"
ME = "ana@acme.test"
BYSTANDER = "eve@other.test"
SECRET_TEXT = "sk-live-vendor-secret-in-the-error"
DEPLOYMENT_KEY = "cc_depl_" + "f" * 24


@pytest.fixture(autouse=True)
def _clean_context():
    import structlog

    structlog.contextvars.clear_contextvars()
    yield
    structlog.contextvars.clear_contextvars()


def _app(email: str | None = ME, *, bind: str | None = None) -> FastAPI:
    async def _session() -> UserContext:
        if bind:
            bind_run_context(user=bind, member_verified=True)
        if email is None:
            return UserContext(email=None, role=UserRole.EMPLOYEE, access=NO_ACCESS)
        return UserContext(email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
                           access=build_access(["feature:chat"], roles=["member"]))

    app = FastAPI()
    app.include_router(ch.router)
    app.dependency_overrides[get_current_user] = _session
    return app


def _body(**over: Any) -> dict[str, Any]:
    return {"model": "tier2-sonnet", "messages": [{"role": "user", "content": "hi"}], **over}


def _frames(text: str) -> list[Any]:
    out = [part.removeprefix("data: ") for part in text.split("\n\n") if part]
    return [p if p == "[DONE]" else json.loads(p) for p in out]


class FakeCall:
    """A stand-in for ``acompletion_stream_text``. It sends *pieces*, and then
    it raises *error* or ends."""

    def __init__(self) -> None:
        self.pieces: list[tuple[str, str]] = [("content", "ok")]
        self.error: Exception | None = None
        self.calls: list[dict[str, Any]] = []
        self.seen: list[dict[str, Any]] = []

    async def __call__(self, *, on_delta: Any, **kwargs: Any) -> tuple[str, str]:
        self.calls.append(kwargs)
        self.seen.append(run_attribution())
        for kind, text in self.pieces:
            await on_delta(kind, text)
        if self.error is not None:
            raise self.error
        return "", "used-model"


@pytest.fixture
def fake(monkeypatch) -> FakeCall:
    call = FakeCall()
    monkeypatch.setattr(context, "acompletion_stream_text", call)
    return call


# ── Who is asking ───────────────────────────────────────────────────────────


def test_no_session_member_is_401_and_no_call(fake) -> None:
    assert TestClient(_app(None)).post(DOOR, json=_body()).status_code == 401
    assert fake.calls == []


@pytest.mark.parametrize("email", [None, "", "  ", "service"])
def test_the_door_itself_refuses_a_session_with_no_member(email) -> None:
    """The router gate answers first today. This is the second check, alone."""
    session = UserContext(email=email, role=UserRole.EMPLOYEE, access=NO_ACCESS)
    with pytest.raises(HTTPException) as refused:
        ch._member_of(session)
    assert refused.value.status_code == 401


def test_only_the_session_names_the_member(fake) -> None:
    """A body field, a header and an inherited member change nothing.

    Mutation: bind ``X-User-Email`` or a body field -> red.
    """
    body = _body(member=BYSTANDER, user=BYSTANDER, email=BYSTANDER, organization_id="other")
    headers = {"X-CC-Member": BYSTANDER, "X-CC-Member-Proof": "forged",
               "X-User-Email": BYSTANDER, "X-CC-Module": "other", "X-CC-Run": "r1"}
    res = TestClient(_app(bind=BYSTANDER)).post(DOOR, json=body, headers=headers)
    assert res.status_code == 200, res.text
    assert fake.seen[0]["member"] == ME
    assert fake.seen[0]["member_proven"] is True
    assert fake.seen[0]["module_slug"] == "chat"
    assert BYSTANDER not in json.dumps([fake.calls, fake.seen])


# ── The body ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("asked", "sent"), [
    ("tier2-sonnet", "tier-balanced"),
    ("tier3-opus", "tier-powerful"),
    ("tier-fast", "tier-fast"),
    ("tier-image", "tier-balanced"),
    ("gemini/gemini-2.5-pro", "tier-balanced"),
    (None, "tier-balanced"),
])
def test_only_a_tier_of_the_picker_passes(fake, asked, sent) -> None:
    assert TestClient(_app()).post(DOOR, json=_body(model=asked)).status_code == 200
    assert fake.calls[0]["model"] == sent


@pytest.mark.parametrize(("asked", "sent"), [
    (None, ch.STREAM_MAX_TOKENS), (0, ch.STREAM_MAX_TOKENS), (40, 40),
    (10_000_000, ch.STREAM_MAX_TOKENS),
])
def test_the_size_is_clamped(fake, asked, sent) -> None:
    assert TestClient(_app()).post(DOOR, json=_body(max_tokens=asked)).status_code == 200
    call = fake.calls[0]
    assert call["max_tokens"] == sent
    assert (call["source"], call["feature"]) == ("chat", "chat.direct")
    # A field that the body may not name reaches no call.
    assert set(call) == {"model", "messages", "max_tokens", "temperature", "source", "feature", "job",
                         "first_chunk_s", "idle_s", "total_s"}


@pytest.mark.parametrize("messages", [
    [],
    [{"role": "tool", "content": "x"}],
    [{"role": "user", "content": "x"}] * (ch.STREAM_MAX_MESSAGES + 1),
    [{"role": "user", "content": "x" * ch.MAX_CONTENT_CHARS}] * 5,
])
def test_the_messages_are_bounded(fake, messages) -> None:
    assert TestClient(_app()).post(DOOR, json=_body(messages=messages)).status_code == 422
    assert fake.calls == []


# ── The frames and the faults ───────────────────────────────────────────────


def test_the_frames_have_the_shape_that_the_web_route_reads(fake) -> None:
    fake.pieces = [("reasoning", "hm"), ("content", "a\nb"), ("content", "é")]
    res = TestClient(_app()).post(DOOR, json=_body())
    assert res.headers["content-type"].startswith("text/event-stream")
    assert res.headers["x-accel-buffering"] == "no"
    assert _frames(res.text) == [
        {"choices": [{"index": 0, "delta": {"reasoning_content": "hm"}}]},
        {"choices": [{"index": 0, "delta": {"content": "a\nb"}}]},
        {"choices": [{"index": 0, "delta": {"content": "é"}}]},
        "[DONE]",
    ]


@pytest.mark.parametrize(("error", "status", "code"), [
    (RoutedRefusal(402, SECRET_TEXT), 402, "credits"),
    (RoutedRefusal(400, SECRET_TEXT), 400, "model_refused"),
    (RoutedRefusal(403, SECRET_TEXT), 403, "permission"),
    (RoutedRefusal(403, "x", {"detail": {"reason": "run_ceiling_exceeded"}}), 403, "answer_cap"),
    (RoutedRefusal(403, "x", {"detail": "this member holds no core seat"}), 403, "no_seat"),
    (RoutedRefusal(501, SECRET_TEXT), 502, "ai_unavailable"),
    (console_resolve.ConsoleRouterUnavailable(SECRET_TEXT), 502, "ai_unavailable"),
    (StreamFirstChunkTimeout(90), 504, "timeout"),
    (ValueError(SECRET_TEXT), 502, "ai_unavailable"),
])
def test_a_refusal_keeps_its_meaning(fake, error, status, code) -> None:
    """Mutation: map every fault to 502, or put ``str(exc)`` in the text -> red."""
    fake.pieces, fake.error = [], error
    res = TestClient(_app()).post(DOOR, json=_body())
    assert (res.status_code, res.json()["detail"]["code"]) == (status, code)
    assert SECRET_TEXT not in res.text


def test_a_fault_after_the_first_piece_is_no_whole_answer(fake) -> None:
    fake.error = console_resolve.ConsoleRouterUnavailable(SECRET_TEXT)
    frames = _frames(TestClient(_app()).post(DOOR, json=_body()).text)
    assert frames[0]["choices"][0]["delta"] == {"content": "ok"}
    assert frames[1]["error"]["code"] == "ai_unavailable"
    assert len(frames) == 2 and SECRET_TEXT not in json.dumps(frames)


# ── End to end on a deployment-key box ──────────────────────────────────────


def _chunk(text: str) -> bytes:
    return b"data: " + json.dumps(
        {"model": "m", "choices": [{"index": 0, "delta": {"content": text}}]}).encode() + b"\n\n"


class _Upstream(httpx.AsyncByteStream):
    """The Console's answer. The test feeds it, and it records its close."""

    def __init__(self) -> None:
        self.feed: asyncio.Queue[bytes | None] = asyncio.Queue()
        self.closed = asyncio.Event()

    async def __aiter__(self) -> AsyncIterator[bytes]:
        while (part := await self.feed.get()) is not None:
            yield part

    async def aclose(self) -> None:
        self.closed.set()


class FakeConsole:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.answer: Any = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answer()

    def client(self, timeout: Any = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self.handle), timeout=5.0)


@pytest.fixture
def depl_box(monkeypatch) -> Any:
    console = FakeConsole()
    for name, value in {
        "CUSTOMER_CONSOLE_URL": "https://console.metorite.test",
        "CUSTOMER_CONSOLE_ORG_KEY": "",
        "CUSTOMER_CONSOLE_DEPLOYMENT_KEY": DEPLOYMENT_KEY,
        "CUSTOMER_CONSOLE_ROUTER_USES_DEPLOYMENT_KEY": "true",
        "ROUTER_SERVING_ENABLED": "true",
    }.items():
        monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    monkeypatch.setattr(console_resolve, "_new_http_client", console.client)
    yield console
    get_settings.cache_clear()


def test_a_402_of_the_console_is_a_402(depl_box) -> None:
    depl_box.answer = lambda: httpx.Response(402, json={"detail": SECRET_TEXT})
    res = TestClient(_app()).post(DOOR, json=_body())
    assert res.status_code == 402
    assert res.json()["detail"]["code"] == "credits"
    assert SECRET_TEXT not in res.text


class _Asgi:
    """One request on the app, as a server runs it. The test ends the client."""

    def __init__(self, app: FastAPI) -> None:
        self.sent: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        self.gone = asyncio.Event()
        #: Set it to hold the server in ``send``, as a full socket does.
        self.stuck = asyncio.Event()
        self._body: bytes | None = json.dumps(_body()).encode()
        scope = {
            "type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1", "method": "POST", "path": DOOR, "raw_path": DOOR.encode(),
            "query_string": b"", "scheme": "http", "root_path": "", "client": ("t", 1),
            "server": ("t", 80), "headers": [(b"content-type", b"application/json")],
        }
        self.task = asyncio.create_task(app(scope, self._receive, self._send))

    async def _receive(self) -> dict[str, Any]:
        if self._body is not None:
            body, self._body = self._body, None
            return {"type": "http.request", "body": body, "more_body": False}
        await self.gone.wait()
        return {"type": "http.disconnect"}

    async def _send(self, message: dict[str, Any]) -> None:
        await self.sent.put(message)
        if self.stuck.is_set():
            await asyncio.Event().wait()

    async def next(self) -> dict[str, Any]:
        return await asyncio.wait_for(self.sent.get(), 5)


async def test_each_piece_leaves_before_the_next_one_comes(depl_box) -> None:
    """The first piece is read while the Console still holds the second one.

    Mutation: gather the answer before the reply -> ``next`` times out -> red.
    """
    up = _Upstream()
    depl_box.answer = lambda: httpx.Response(200, stream=up)
    client = _Asgi(_app())
    up.feed.put_nowait(_chunk("one"))
    assert (await client.next())["status"] == 200
    assert b"one" in (await client.next())["body"]
    assert client.sent.empty()
    up.feed.put_nowait(_chunk("two"))
    assert b"two" in (await client.next())["body"]
    up.feed.put_nowait(b"data: [DONE]\n\n")
    assert (await client.next())["body"] == b"data: [DONE]\n\n"
    await asyncio.wait_for(client.task, 5)
    assert up.closed.is_set()

    [req] = depl_box.requests
    assert req.headers["Authorization"] == f"Bearer {DEPLOYMENT_KEY}"
    assert (req.headers["X-CC-Member"], req.headers["X-CC-Member-Proven"]) == (ME, "1")
    assert (req.headers["X-CC-Module"], req.headers["X-CC-Agent"]) == ("chat", "chat.direct")
    sent = json.loads(req.content)
    assert (sent["model"], sent["stream"], sent["max_tokens"]) == (
        "tier-balanced", True, ch.STREAM_MAX_TOKENS)


@pytest.mark.parametrize("when", ["before the first piece", "between pieces", "in a send"])
async def test_a_client_that_leaves_closes_the_console_stream(
        depl_box, monkeypatch, when) -> None:
    """Mutation: drop the cancel of ``_MemberStream`` -> the last case is red.
    Drop the check in ``_first_piece`` -> the first case is red."""
    monkeypatch.setattr(ch, "STREAM_LEFT_CHECK_S", 0.05)
    up = _Upstream()
    depl_box.answer = lambda: httpx.Response(200, stream=up)
    client = _Asgi(_app())
    if when != "before the first piece":
        up.feed.put_nowait(_chunk("one"))
        await client.next()
        if when == "in a send":
            client.stuck.set()
            up.feed.put_nowait(_chunk("two"))
            await client.next()
        await client.next()
    async with asyncio.timeout(5):
        while not depl_box.requests:
            await asyncio.sleep(0.01)
    assert not up.closed.is_set()
    client.gone.set()
    await asyncio.wait_for(up.closed.wait(), 5)
    await asyncio.wait_for(asyncio.gather(client.task, return_exceptions=True), 5)
    await asyncio.sleep(0.01)  # the done callback runs on the next turn of the loop
    assert not ch._CALLS
