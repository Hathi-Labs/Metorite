"""Task 3638: the caller who stops a stream before the provider sent its usage.

Spec: ``project-docs/specs/credit_pricing.md`` §3.2a, ``customer_console.md``
CP-4b done-when 3, and ``ai_metering_and_analytics.md`` §8.6.

The rule of the owner: a call with no usage bills zero, we never estimate, and
the fault is recorded so that it is countable. So each stream that the provider
started leaves exactly one row and no open hold, whoever ended it. The row
says ``client_left`` only when the caller ended it.

The socket tests run the real app under a real uvicorn server, because only a
server decides what a gone client looks like. uvicorn reports ASGI spec 2.3
for HTTP. :class:`_Shim` turns the same server into a 2.4 one: it changes the
version, and ``send`` raises ``OSError`` for a gone client, as spec 2.4 asks.
"""
from __future__ import annotations

import asyncio
import gc
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from decimal import Decimal

import anyio
import pytest

pytest.importorskip("fastapi")
from customer_console import cut_answer, store
from customer_console import router as router_mod
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.unit._customer_console_ladder import (
    DEFAULT_DEPLOYMENT_LABEL,
    apply_ladder,
    ensure_deployment,
)

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

#: The classes that need a real Postgres (R8). The relay tests need none.
r8 = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

TOKEN = "test-operator-token"
OP = {"Authorization": f"Bearer {TOKEN}"}
ENC_KEY = "test-encryption-key-not-a-real-one"

TEXT_1 = (b'data: {"id":"s1","object":"chat.completion.chunk","choices":'
          b'[{"index":0,"delta":{"role":"assistant","content":"Sixteen"}}]}\n\n')
TEXT_2 = (b'data: {"id":"s1","object":"chat.completion.chunk","choices":'
          b'[{"index":0,"delta":{"content":" pumps"}}]}\n\n')
USAGE = (b'data: {"id":"s1","object":"chat.completion.chunk","choices":'
         b'[{"index":0,"delta":{},"finish_reason":"stop"}],'
         b'"usage":{"prompt_tokens":1200,"completion_tokens":40}}\n\n')
DONE = b"data: [DONE]\n\n"

#: 1200 input at 2 and 40 output at 6 credits per 1000.
USAGE_CREDITS = Decimal("2.64")


# ── The relay says WHY it ended ─────────────────────────────────────────────


async def _forever():
    await asyncio.sleep(3600)


def _relay(source, finished):
    return router_mod.relay_stream(
        source, on_finish=lambda u, started, left: finished.append((u, started, left)))


class TestTheRelayKnowsWhyItEnded:
    """No server and no database: each way that one relay can end."""

    @staticmethod
    def _run(coro):
        return asyncio.run(asyncio.wait_for(coro, 20))

    def _close_after(self, frames, count):
        """Read *count* frames, then leave."""
        finished: list[tuple] = []

        async def _src():
            for f in frames:
                yield f

        async def _go():
            relay = _relay(_src(), finished)
            for _ in range(count):
                await anext(relay)
            await relay.aclose()

        self._run(_go())
        assert len(finished) == 1, "one finish, whatever the exit"
        return finished[0]

    def test_a_caller_who_leaves_between_two_frames(self):
        usage, started, left = self._close_after([TEXT_1, TEXT_2, USAGE, DONE], 1)
        assert (usage.prompt_tokens, started, left) == (0, True, True)

    def test_a_caller_who_leaves_while_the_provider_thinks(self):
        """The common one. The server cancels the wait for the next frame."""
        finished: list[tuple] = []

        async def _src():
            yield TEXT_1
            await _forever()

        async def _go():
            async def _read():
                async for _ in _relay(_src(), finished):
                    pass

            task = asyncio.create_task(_read())
            await asyncio.sleep(0.05)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

        self._run(_go())
        assert [f[1:] for f in finished] == [(True, True)]

    def test_a_clean_end_with_no_usage_is_not_the_callers_doing(self):
        finished: list[tuple] = []

        async def _src():
            yield TEXT_1

        async def _go():
            async for _ in _relay(_src(), finished):
                pass

        self._run(_go())
        assert [f[1:] for f in finished] == [(True, False)]

    @pytest.mark.parametrize("error", [
        RuntimeError("provider dropped it"),
        # A provider library that leaks its own cancel. Nobody cancelled us.
        asyncio.CancelledError(),
    ])
    def test_a_provider_that_breaks_is_not_a_caller_who_left(self, error):
        finished: list[tuple] = []

        async def _src():
            yield TEXT_1
            raise error

        async def _go():
            with pytest.raises(type(error)):
                async for _ in _relay(_src(), finished):
                    pass

        self._run(_go())
        assert [f[1:] for f in finished] == [(True, False)]

    @pytest.mark.parametrize(("frames", "count"), [
        # The provider's own sentinel. A client stops reading there.
        ([TEXT_1, DONE], 2),
        # A provider that sends no sentinel. Ours is the second frame.
        ([TEXT_1], 2),
    ])
    def test_a_caller_who_stops_at_the_end_hides_no_broken_answer(self, frames, count):
        """🔴 The provider ended with no usage. That stays our ERROR."""
        _, started, left = self._close_after(frames, count)
        assert (started, left) == (True, False)

    def test_usage_that_arrived_survives_the_caller_who_left(self):
        usage, started, _ = self._close_after([TEXT_1, USAGE, DONE], 2)
        assert started is True
        assert (usage.prompt_tokens, usage.completion_tokens) == (1200, 40)


# ── The real Console, a real server and a real database ─────────────────────


class _Source:
    """A provider stream in the shape of litellm's wrapper.

    It is not an async generator, because the event loop closes a forgotten
    generator. This one closes only when somebody calls ``aclose``.
    ``None`` in *frames* waits until the test opens :attr:`gate`.
    """

    def __init__(self, frames, *, slow_close=False):
        self._frames = list(frames)
        self.gate = threading.Event()
        self.waiting = threading.Event()
        self.closed = 0
        self._slow_close = slow_close

    def __aiter__(self):
        return self

    async def __anext__(self):
        while self._frames and self._frames[0] is None:
            self.waiting.set()
            while not self.gate.is_set():
                await asyncio.sleep(0.01)
            self._frames.pop(0)
        if not self._frames:
            raise StopAsyncIteration
        frame = self._frames.pop(0)
        if isinstance(frame, BaseException):
            raise frame
        return frame

    async def aclose(self):
        if self._slow_close:
            # A real close waits for the socket. An unshielded cancel ends it.
            await asyncio.sleep(0.05)
        self.closed += 1


class _Shim:
    """Make one uvicorn server behave as each ASGI spec version."""

    def __init__(self, app, spec: str):
        self.app = app
        self.spec = spec
        #: Hold ``http.response.start`` for ever, as a full socket buffer does.
        self.hold_start = False
        self.gone = threading.Event()
        #: One entry for each response, set when its ``__call__`` returned.
        self.ended = threading.Event()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        scope["asgi"] = {**scope["asgi"], "spec_version": self.spec}
        cycle = send.__self__  # uvicorn's own request, so its own word for "gone"

        async def _watch():
            while not cycle.disconnected:
                await asyncio.sleep(0.005)
            self.gone.set()

        async def _send(message):
            if self.hold_start and message["type"] == "http.response.start":
                await _forever()
            if self.spec == "2.4" and cycle.disconnected:
                raise OSError("the client is gone")
            await send(message)

        watch = asyncio.create_task(_watch())
        try:
            await self.app(scope, receive, _send)
        finally:
            watch.cancel()
            self.ended.set()


@pytest.fixture(scope="module")
def _schema():
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
        ensure_deployment(conn)
    eng.dispose()


@pytest.fixture
def db(_schema):
    eng = create_engine(_URL, future=True)
    yield eng
    eng.dispose()


@pytest.fixture
def org(db, monkeypatch):
    """An org with credits, a key, a priced tier and the spend gate ON."""
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.setenv("CUSTOMER_CONSOLE_INTERNAL_TOKEN", "internal")
    monkeypatch.setenv("CUSTOMER_CONSOLE_ENCRYPTION_KEY", ENC_KEY)
    monkeypatch.setenv("CUSTOMER_CONSOLE_SPEND_GATE", "1")
    from customer_console.main import app

    client = TestClient(app)
    slug = f"left-{uuid.uuid4().hex[:8]}"
    client.post("/orgs/provision", headers=OP, json={
        "slug": slug, "name": "N", "owner_email": f"o@{slug}.com",
        "deployment_label": DEFAULT_DEPLOYMENT_LABEL}).raise_for_status()
    token = client.post("/keys", headers=OP, json={"org_slug": slug}).json()["token"]
    with db.begin() as c:
        c.execute(text("DELETE FROM provider_credential "
                       "WHERE provider = 'deepseek' AND label = 'platform'"))
        c.execute(text("INSERT INTO provider_credential (provider, secret_enc, label) "
                       "VALUES ('deepseek', :s, 'platform') ON CONFLICT DO NOTHING"),
                  {"s": router_mod.encrypt_secret("sk-provider-secret")})
        c.execute(text(
            "INSERT INTO tier_rate_card (tier, task, input_credits_per_1m, "
            " output_credits_per_1m, cached_input_credits_per_1m, "
            " pricing_mode, effective_from) "
            "VALUES ('tier-balanced', 'chat', 2000, 6000, 500, 'priced', now()) "
            "ON CONFLICT DO NOTHING"))
        org_id = str(c.execute(text("SELECT id FROM organization WHERE slug = :s"),
                               {"s": slug}).scalar_one())
        store.add_credit(c, org_id=org_id, delta=Decimal(1000), reason="grant",
                         ref=f"t-{slug}")
    yield {"id": org_id, "slug": slug, "token": token, "client": client}
    with db.begin() as c:
        c.execute(text("DELETE FROM tier_rate_card WHERE tier = 'tier-balanced' "
                       "AND (input_credits_per_1m <> 0 OR output_credits_per_1m <> 0)"))


@pytest.fixture
def serve(org):
    """Start the real app on a real socket. Returns its shim and its port."""
    import uvicorn
    from customer_console.main import app

    running: list[tuple] = []

    def _start(spec: str, lifespan: str = "off") -> tuple[_Shim, int]:
        shim = _Shim(app, spec)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(
            shim, log_level="error", lifespan=lifespan, timeout_graceful_shutdown=2))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        _until(lambda: server.started, "the server to start")
        running.append((server, thread))
        return shim, sock.getsockname()[1]

    _start.running = running
    yield _start
    for server, thread in running:
        server.should_exit = True
        thread.join(10)


def _until(check, what: str, seconds: float = 15.0) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, f"waited {seconds} s for {what}"
        time.sleep(0.01)


def _provide(source, *, opening=None):
    """Make *source* the provider's stream. *opening* holds the open itself."""
    async def _stub(**kwargs):
        if opening is not None:
            opening["asked"].set()
            while not opening["go"].is_set():
                await asyncio.sleep(0.01)
        return source

    router_mod.set_provider_call(_stub)


def _ask(port: int, token: str) -> socket.socket:
    """Send one streamed request on a plain socket, so WE decide when it ends."""
    body = json.dumps({
        "model": "tier-balanced", "stream": True, "max_tokens": 100,
        "messages": [{"role": "user", "content": "x"}]}).encode()
    sock = socket.create_connection(("127.0.0.1", port), timeout=15)
    sock.sendall(
        b"POST /v1/chat/completions HTTP/1.1\r\nHost: t\r\n"
        b"Content-Type: application/json\r\n"
        + f"Authorization: Bearer {token}\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        + body)
    return sock


def _read_until(sock: socket.socket, needle: bytes) -> bytes:
    got = b""
    while needle not in got:
        part = sock.recv(65536)
        assert part, f"the server closed before {needle!r}: {got!r}"
        got += part
    return got


def _rows(db, org) -> list:
    with db.begin() as c:
        return c.execute(text(
            "SELECT request_id, metering_fault, refusal_reason, billed_credits, "
            "       provider_cost_usd, prompt_tokens, tier, task, served_rank "
            "FROM usage_event WHERE organization_id = CAST(:o AS uuid)"),
            {"o": org["id"]}).all()


def _ledger(db, org) -> dict[str, list[Decimal]]:
    out: dict[str, list[Decimal]] = {}
    with db.begin() as c:
        for reason, delta in c.execute(text(
                "SELECT reason, delta FROM credit_ledger "
                "WHERE organization_id = CAST(:o AS uuid)"), {"o": org["id"]}):
            out.setdefault(reason, []).append(Decimal(delta))
    return out


def _assert_settled(db, org, source, *, fault, billed=Decimal(0), rows=1) -> None:
    """One row, one hold, ONE release and one close. The shape of each exit."""
    ledger = _ledger(db, org)
    found = _rows(db, org)
    assert len(found) == rows, found
    assert len(ledger.get("hold", [])) == 1, "the call reserved no credits"
    assert ledger.get("release") == [-ledger["hold"][0]], ledger
    assert source.closed == 1, "the provider stream stayed open"
    if rows:
        row = found[0]
        assert row.metering_fault == fault
        assert row.refusal_reason is None, "the call served, so it is no refusal"
        assert Decimal(row.billed_credits) == billed
        assert (row.tier, row.task, row.served_rank) == ("tier-balanced", "chat", 1)
        if fault:
            assert row.provider_cost_usd is None, "unknown, and never zero"
    assert sum(ledger.get("usage", []), Decimal(0)) == -billed


@pytest.fixture
def settles(monkeypatch):
    """Each release and each unstarted settle, so a test can count them."""
    from customer_console import main

    seen: dict[str, int] = {"unstarted": 0, "meter": 0}
    real_settle, real_meter = main._settle_unstarted_stream, main._meter_stream

    async def _settle(*a, **k):
        seen["unstarted"] += 1
        await real_settle(*a, **k)

    def _meter(*a, **k):
        seen["meter"] += 1
        real_meter(*a, **k)

    monkeypatch.setattr(main, "_settle_unstarted_stream", _settle)
    monkeypatch.setattr(main, "_meter_stream", _meter)
    return seen


@r8
class TestACallerWhoLeavesOnARealSocket:

    @pytest.mark.parametrize("spec", ["2.3", "2.4"])
    def test_between_two_frames(self, serve, org, db, settles, spec):
        """The caller reads one frame and closes the socket."""
        source = _Source([TEXT_1, None, TEXT_2, USAGE, DONE], slow_close=True)
        _provide(source)
        shim, port = serve(spec)

        sock = _ask(port, org["token"])
        _read_until(sock, b"Sixteen")
        assert source.waiting.wait(15)
        sock.close()
        assert shim.gone.wait(15), "uvicorn did not see the caller leave"
        if spec == "2.4":
            # A 2.4 server says it at the next send, so the provider goes on.
            source.gate.set()
        assert shim.ended.wait(15)

        _assert_settled(db, org, source, fault="client_left")
        assert settles == {"unstarted": 0, "meter": 1}

    @pytest.mark.parametrize("spec", ["2.3", "2.4"])
    def test_before_the_route_returns(self, serve, org, db, settles, spec):
        """🔴 Point 4. The route is ``def``, so the walk does not see the caller
        leave. It still returns a response, and that response settles the call.

        In 2.4 the start message raises, so the body never starts. In 2.3
        uvicorn's ``send`` stays quiet, so the body starts and is cancelled in
        the wait for the second frame."""
        source = _Source([TEXT_1, None, TEXT_2, USAGE, DONE], slow_close=True)
        opening = {"asked": threading.Event(), "go": threading.Event()}
        _provide(source, opening=opening)
        shim, port = serve(spec)

        sock = _ask(port, org["token"])
        assert opening["asked"].wait(15)
        sock.close()
        assert shim.gone.wait(15)
        opening["go"].set()
        assert shim.ended.wait(15)

        _assert_settled(db, org, source, fault="client_left")
        assert settles == {"unstarted": int(spec == "2.4"), "meter": 1}

    def test_while_the_start_message_waits(self, serve, org, db, settles):
        """Spec 2.3 with a full socket buffer. The body never starts either."""
        source = _Source([TEXT_1, TEXT_2, USAGE, DONE], slow_close=True)
        _provide(source)
        shim, port = serve("2.3")
        shim.hold_start = True

        sock = _ask(port, org["token"])
        _until(lambda: _ledger(db, org).get("hold"), "the hold")
        time.sleep(0.2)
        sock.close()
        assert shim.ended.wait(15)

        _assert_settled(db, org, source, fault="client_left")
        assert settles == {"unstarted": 1, "meter": 1}

    def test_after_the_usage_frame_the_call_bills(self, serve, org, db, settles):
        """The counts arrived, so the call bills as today, whoever left."""
        source = _Source([TEXT_1, USAGE, None, DONE])
        _provide(source)
        shim, port = serve("2.3")

        sock = _ask(port, org["token"])
        _read_until(sock, b"prompt_tokens")
        assert source.waiting.wait(15)
        sock.close()
        assert shim.ended.wait(15)

        _assert_settled(db, org, source, fault=None, billed=USAGE_CREDITS)
        assert _rows(db, org)[0].prompt_tokens == 1200

    def test_a_caller_who_reads_to_the_end_settles_once(self, serve, org, db, settles):
        """The ordinary call through the new response class."""
        source = _Source([TEXT_1, TEXT_2, USAGE, DONE])
        _provide(source)
        shim, port = serve("2.3")

        sock = _ask(port, org["token"])
        _read_until(sock, b"[DONE]")
        assert shim.ended.wait(15)
        sock.close()

        _assert_settled(db, org, source, fault=None, billed=USAGE_CREDITS)
        assert settles == {"unstarted": 0, "meter": 1}

    def test_a_provider_that_breaks_stays_a_broken_answer(
            self, serve, org, db, caplog):
        source = _Source([TEXT_1, RuntimeError("provider dropped it")])
        _provide(source)
        shim, port = serve("2.3")
        with caplog.at_level(logging.INFO, logger="platform.router"):
            sock = _ask(port, org["token"])
            assert shim.ended.wait(15)
            sock.close()

        _assert_settled(db, org, source, fault="usage_unreadable")
        assert [r.levelno for r in caplog.records
                if r.message == "router.usage_unreadable"] == [logging.ERROR]


@r8
class TestABodyThatNeverStarted:
    """The settle itself, on a response that nobody pulled one item from."""

    @staticmethod
    def _drive(org, head, source, db, *, cancelled=False):
        """Reserve credits, then send the response to a caller who is gone.

        *cancelled* ends it from the outside, in a scope around the response, as
        a middleware with a task group does."""
        from customer_console import main
        from customer_console.auth import Caller

        request_id = f"rtr-{uuid.uuid4().hex}"
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=request_id,
                             credits=Decimal(5))

        async def _gone(message):
            if cancelled:
                await _forever()
            raise OSError("the client is gone")

        async def _run():
            response = main._stream_response(
                head, source, org_id=org["id"],
                caller=Caller(organization_id=org["id"], key_prefix="cc_live_t"),
                resolved=router_mod.ResolvedTier(
                    tier="tier-balanced", model="deepseek/x", task="chat"),
                client_ref=None, request_id=request_id,
                dsml_policy=main.DsmlPolicy(), headers={})
            scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
            if cancelled:
                with anyio.move_on_after(0.1):
                    await response(scope, None, _gone)
                return
            with pytest.raises(Exception):  # noqa: B017 - Starlette's ClientDisconnect
                await response(scope, None, _gone)

        asyncio.run(asyncio.wait_for(_run(), 30))

    def test_a_head_that_holds_the_counts_bills_them(self, org, db):
        source = _Source([])
        self._drive(org, [USAGE], source, db)
        _assert_settled(db, org, source, fault=None, billed=USAGE_CREDITS)

    def test_a_cancel_around_the_response_does_not_stop_the_settle(self, org, db):
        source = _Source([], slow_close=True)
        self._drive(org, [TEXT_1], source, db, cancelled=True)
        _assert_settled(db, org, source, fault="client_left")

    def test_a_head_we_cannot_read_still_gives_the_hold_back(self, org, db):
        class _Broken:
            def model_dump_json(self, **_):
                raise ValueError("no JSON in here")

        source = _Source([])
        self._drive(org, [_Broken()], source, db)
        _assert_settled(db, org, source, fault=None, rows=0)

    def test_a_head_that_is_the_sentinel_is_a_broken_answer(self, org, db):
        source = _Source([])
        self._drive(org, [DONE], source, db)
        _assert_settled(db, org, source, fault="usage_unreadable")

    def test_a_provider_that_sent_nothing_writes_no_row(self, org, db):
        source = _Source([])
        self._drive(org, [], source, db)
        _assert_settled(db, org, source, fault=None, rows=0)

    def test_the_new_code_is_no_error_in_the_log(self, org, db, caplog):
        source = _Source([])
        with caplog.at_level(logging.DEBUG, logger="platform.router"):
            self._drive(org, [TEXT_1], source, db)
        _assert_settled(db, org, source, fault="client_left")
        assert [r.levelno for r in caplog.records
                if r.message == "router.client_left"] == [logging.INFO]
        assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


class _Hangs(_Source):
    """A close that never ends, SHIELDED as ``CustomStreamWrapper.aclose`` is.

    🔴 Without the shield this fake proved nothing: an outer cancel scope could
    end it, and it cannot end litellm's."""

    async def aclose(self):
        self.closed += 1
        with anyio.CancelScope(shield=True):
            await _forever()


class _SlowInner:
    """The provider's own stream, under litellm's wrapper. It waits, and its
    close takes *seconds*."""

    def __init__(self, seconds):
        self.seconds = seconds
        self.closed = 0

    def __aiter__(self):
        return self

    async def __anext__(self):
        await _forever()

    async def aclose(self):
        await asyncio.sleep(self.seconds)
        self.closed += 1


def _litellm_stream(inner):
    """The REAL class that a provider call returns."""
    from litellm.litellm_core_utils.litellm_logging import Logging
    from litellm.litellm_core_utils.streaming_handler import CustomStreamWrapper

    log = Logging(
        model="deepseek/x", messages=[], stream=True, call_type="acompletion",
        start_time=None, litellm_call_id="t", function_id="t")
    return CustomStreamWrapper(
        completion_stream=inner, model="deepseek/x", logging_obj=log,
        custom_llm_provider="deepseek")


@r8
class TestTheCleanupSurvivesTheCancel:
    """🔴 anyio sends a cancel again at each ``await``, so the cleanup is
    shielded. A shield needs a bound, and litellm's own shield defeats a bound
    that is a cancel scope."""

    @staticmethod
    def _leave(db, org, source, *, after=None):
        """Reserve, start the body and leave in the wait for the first chunk.

        The head is empty, so no row settles the hold. Only the release can.
        Returns how long the caller waited. *after* runs on the same loop."""
        from customer_console import main
        from customer_console.auth import Caller

        request_id = f"rtr-{uuid.uuid4().hex}"
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=request_id,
                             credits=Decimal(5))

        async def _go():
            body = main._streamed_completion(
                [], source, org_id=org["id"], request_id=request_id,
                caller=Caller(organization_id=org["id"], key_prefix="cc_live_t"),
                resolved=router_mod.ResolvedTier(
                    tier="tier-balanced", model="deepseek/x", task="chat"),
                client_ref=None)
            began = time.monotonic()
            with anyio.move_on_after(0.1):
                async for _ in body:
                    pass
            took = time.monotonic() - began
            if after is not None:
                await after()
            return took

        return asyncio.run(asyncio.wait_for(_go(), 8))

    def test_a_close_that_hangs_keeps_neither_the_hold_nor_the_server(
            self, org, db, monkeypatch):
        """``asyncio.run`` cancels what is left, as a server shutdown does. It
        returns here, so a hung close does not hold the process."""
        from customer_console import main

        monkeypatch.setattr(main, "STREAM_CLOSE_SECONDS", 0.2)
        source = _Hangs([None])
        assert self._leave(db, org, source) < 3
        _assert_settled(db, org, source, fault=None, rows=0)
        assert not main._STREAM_CLOSES, "a finished close stays in the set"

    def test_the_real_litellm_stream_closes_late_and_the_hold_does_not_wait(
            self, org, db, monkeypatch):
        from customer_console import main

        monkeypatch.setattr(main, "STREAM_CLOSE_SECONDS", 0.2)
        inner = _SlowInner(2.0)

        async def _after():
            # The wait ended, and the close still runs with an owner.
            assert (inner.closed, len(main._STREAM_CLOSES)) == (0, 1)
            assert len(_ledger(db, org).get("release", [])) == 1
            await asyncio.wait(set(main._STREAM_CLOSES), timeout=5)

        took = self._leave(db, org, _litellm_stream(inner), after=_after)
        assert took < 1.5, f"the response waited {took:.2f} s for the close"
        _assert_settled(db, org, inner, fault=None, rows=0)
        assert not main._STREAM_CLOSES

    def test_the_hold_comes_back_before_the_close_starts(self, org, db):
        """A provider that is slow to close never keeps a customer's credits."""
        seen: list[dict] = []

        class _Looks(_Source):
            async def aclose(self):
                seen.append(_ledger(db, org))
                self.closed += 1

        source = _Looks([None])
        self._leave(db, org, source)
        _assert_settled(db, org, source, fault=None, rows=0)
        assert len(seen[0].get("release", [])) == 1, "the close came first"


class _OddError(BaseException):
    """No ``Exception``, so ``aclose_quietly`` lets it through."""


@r8
class TestTheOrderIsRowThenReleaseThenClose:
    """A call that HAS a row. The provider's close sees the row and the release,
    and the release sees the row, whichever of the two settles runs."""

    @pytest.fixture
    def seen(self, db, org, monkeypatch):
        """What the database held at the release and at the close."""
        from customer_console import main

        steps: list[tuple] = []

        def _look(step):
            steps.append((step, len(_rows(db, org)),
                          len(_ledger(db, org).get("release", []))))

        real = main._release_call_hold

        def _release(*a, **k):
            _look("release")
            real(*a, **k)

        monkeypatch.setattr(main, "_release_call_hold", _release)

        class _Looks(_Source):
            async def aclose(self):
                _look("close")
                self.closed += 1

        return steps, _Looks

    #: The settle writes the row and the ledger release in one transaction. So
    #: both exist before the route's own release, which is then a no-op.
    ORDER = (("release", 1, 1), ("close", 1, 1))

    def test_a_body_that_started(self, db, org, seen):
        from customer_console import main
        from customer_console.auth import Caller

        steps, looks = seen
        source = looks([None])
        request_id = f"rtr-{uuid.uuid4().hex}"
        with db.begin() as c:
            store.place_hold(c, org_id=org["id"], request_id=request_id,
                             credits=Decimal(5))

        async def _go():
            body = main._streamed_completion(
                [TEXT_1], source, org_id=org["id"], request_id=request_id,
                caller=Caller(organization_id=org["id"], key_prefix="cc_live_t"),
                resolved=router_mod.ResolvedTier(
                    tier="tier-balanced", model="deepseek/x", task="chat"),
                client_ref=None)
            assert await anext(body) == TEXT_1
            await body.aclose()

        asyncio.run(asyncio.wait_for(_go(), 20))
        assert tuple(steps) == self.ORDER
        _assert_settled(db, org, source, fault="client_left")

    def test_a_body_that_never_started(self, db, org, seen):
        steps, looks = seen
        source = looks([])
        TestABodyThatNeverStarted._drive(org, [TEXT_1], source, db)
        assert tuple(steps) == self.ORDER
        _assert_settled(db, org, source, fault="client_left")


def test_the_error_of_a_late_close_is_read(monkeypatch):
    """A close can fail after its wait ended, when nobody awaits it. asyncio
    then reports "Task exception was never retrieved", unless we read it.

    ``aclose_quietly`` stops each ``Exception``. Only a bare ``BaseException``
    of a provider library gets here, and litellm's own class stops that too."""
    from customer_console import main

    monkeypatch.setattr(main, "STREAM_CLOSE_SECONDS", 0.01)
    reported: list[dict] = []
    failed = []

    class _Fails:
        async def aclose(self):
            await asyncio.sleep(0.1)
            failed.append(True)
            raise _OddError("the socket broke")

    async def _go():
        asyncio.get_running_loop().set_exception_handler(
            lambda _loop, context: reported.append(context))
        await main._release_and_close(_Fails(), org_id="o", request_id=None)
        assert main._STREAM_CLOSES and not failed, "the close ended in its wait"
        _end = time.monotonic() + 5
        while main._STREAM_CLOSES and time.monotonic() < _end:
            await asyncio.sleep(0.01)
        # asyncio reports an unread error when the task is collected.
        gc.collect()
        await asyncio.sleep(0)

    asyncio.run(asyncio.wait_for(_go(), 20))
    assert failed and not main._STREAM_CLOSES
    assert reported == []


# ── The closed vocabulary and the operator's report ─────────────────────────


@r8
class TestTheVocabulary:

    @staticmethod
    def _write(conn, org, fault, tokens=0):
        store.record_usage(
            conn, org_id=org["id"], request_id=f"rtr-{uuid.uuid4().hex}",
            billed_credits=Decimal(0), model="deepseek/x", tier="tier-balanced",
            task="chat", metering_fault=fault, prompt_tokens=tokens)

    def test_the_check_and_the_code_name_the_same_codes(self, db):
        with db.begin() as c:
            shape = c.execute(text(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conname = 'usage_event_metering_fault_known'")).scalar_one()
        assert set(re.findall(r"'([a-z_]+)'", shape)) == store.METERING_FAULTS

    def test_the_database_takes_each_code_and_no_other(self, db, org):
        with db.begin() as c:
            for fault in sorted(store.METERING_FAULTS):
                self._write(c, org, fault)
        assert {r.metering_fault for r in _rows(db, org)} == store.METERING_FAULTS
        with pytest.raises(IntegrityError), db.begin() as c:
            self._write(c, org, "caller_left")

    def test_the_ladder_replays_over_a_row_with_the_new_code(self, db, org):
        """🔴 The ladder has no ledger. It replays each file on each deploy, and
        an older file that adds its own shorter list would stop that deploy."""
        with db.begin() as c:
            self._write(c, org, store.FAULT_CLIENT_LEFT)
        with db.begin() as c:
            apply_ladder(c)
        self.test_the_check_and_the_code_name_the_same_codes(db)

    def test_the_report_counts_a_caller_who_left_apart(self, db, org):
        with db.begin() as c:
            before = store.unbilled_fleet_total(c)
            self._write(c, org, store.FAULT_CLIENT_LEFT, tokens=7)
            self._write(c, org, store.FAULT_CLIENT_LEFT)
            self._write(c, org, "usage_partition", tokens=100)
            self._write(c, org, None)
            after = store.unbilled_fleet_total(c)
            page = store.usage_by_org(c, slug=org["slug"])["rows"][0]
        assert {k: after[k] - before[k] for k in after} == {
            "orgs": 1, "calls": 1, "tokens": 100, "client_left_calls": 2}
        assert page["calls"] == 4, "each of them served"
        assert (page["unbilled_calls"], page["unbilled_tokens"]) == (1, 100)
        assert page["client_left_calls"] == 2

    def test_the_operator_door_sends_the_count(self, db, org):
        with db.begin() as c:
            self._write(c, org, store.FAULT_CLIENT_LEFT)
            want = store.unbilled_fleet_total(c)
        body = org["client"].get("/admin/usage/orgs", headers=OP).json()
        assert body["clientLeftCallsTotal"] == want["client_left_calls"] >= 1
        assert body["unbilledCallsTotal"] == want["calls"]
        row = next((r for r in body["rows"] if r["slug"] == org["slug"]), None)
        if row is not None:  # the page is capped, and this org spent nothing
            assert (row["clientLeftCalls"], row["unbilledCalls"]) == (1, 0)


# ── Task 7139: a stopped answer takes an estimate ───────────────────────────

#: One prompt token at 2 and two answer tokens ("Sixteen") at 6 for each 1000.
CUT_CREDITS = Decimal("0.0140")


@r8
class TestAStoppedAnswerIsNotFree:
    """``CUSTOMER_CONSOLE_BILL_CUT_ANSWERS`` on. The other classes hold it off."""

    @pytest.fixture(autouse=True)
    def _on(self, monkeypatch):
        monkeypatch.setenv("CUSTOMER_CONSOLE_BILL_CUT_ANSWERS", "1")
        monkeypatch.setattr(cut_answer, "_restart_until", 0.0)

    def _stop_after_one_frame(self, serve, org, frames):
        source = _Source(frames)
        _provide(source)
        shim, port = serve("2.3")
        sock = _ask(port, org["token"])
        _read_until(sock, b"Sixteen")
        assert source.waiting.wait(15)
        sock.close()
        assert shim.ended.wait(15)

    def test_it_bills_the_prompt_and_the_text_that_came(self, serve, org, db):
        self._stop_after_one_frame(serve, org, [TEXT_1, None, TEXT_2, USAGE, DONE])
        row = _rows(db, org)[0]
        assert row.metering_fault == "client_left"
        assert Decimal(row.billed_credits) == CUT_CREDITS
        ledger = _ledger(db, org)
        assert ledger["usage"] == [-CUT_CREDITS]
        assert ledger["release"] == [-ledger["hold"][0]]

    def test_our_restart_costs_the_customer_nothing(self, serve, org, db, caplog):
        """7069: the gateway says that it stops, and its cut answers are free."""
        from customer_console import auth, main

        door = "/registry/serving/stops"
        arm = auth._serve_read_dependency
        # The door takes the key of a box only.
        for key in ({}, {"Authorization": f"Bearer {org['token']}"}):
            assert org["client"].post(door, headers=key).status_code in (401, 403)
        assert not cut_answer.restarting()
        main.app.dependency_overrides[arm] = lambda: object()
        try:
            assert org["client"].post(door).status_code == 204
        finally:
            main.app.dependency_overrides.pop(arm)
        self._stop_after_one_frame(serve, org, [TEXT_1, None, TEXT_2, USAGE, DONE])
        row = _rows(db, org)[0]
        assert (row.metering_fault, Decimal(row.billed_credits)) == ("client_left", 0)
        ledger = _ledger(db, org)
        assert not any(ledger.get("usage", [])) and ledger["release"] == [-ledger["hold"][0]]
        assert "router.restart_cut" in caplog.text

    @pytest.mark.parametrize("held", [59, 80, 162])
    def test_a_cut_in_the_last_second_of_a_wait_is_free(
            self, serve, org, db, monkeypatch, held):
        """The app waits 60 s, the Console 80 s, and front ends plus drain 162 s."""
        real = time.monotonic
        cut_answer.note_restart()
        monkeypatch.setattr(
            cut_answer, "time", type("T", (), {"monotonic": lambda: real() + held}))
        self._stop_after_one_frame(serve, org, [TEXT_1, None, TEXT_2, USAGE, DONE])
        assert Decimal(_rows(db, org)[0].billed_credits) == 0

    def test_the_free_time_ends_and_a_second_notice_starts_it_again(self, monkeypatch):
        """A release that goes back sends no other word, so the time must end."""
        now = [1000.0]
        monkeypatch.setattr(
            cut_answer, "time", type("T", (), {"monotonic": lambda: now[0]}))
        cut_answer.note_restart()
        now[0] += cut_answer.RESTART_SECONDS - 1
        assert cut_answer.restarting()
        cut_answer.note_restart()
        now[0] += cut_answer.RESTART_SECONDS - 1
        assert cut_answer.restarting()
        now[0] += 2
        assert not cut_answer.restarting()

    def test_a_restart_that_is_over_changes_nothing(self, serve, org, db):
        cut_answer.note_restart(0)
        self._stop_after_one_frame(serve, org, [TEXT_1, None, TEXT_2, USAGE, DONE])
        assert Decimal(_rows(db, org)[0].billed_credits) == CUT_CREDITS

    def test_an_answer_with_counts_bills_also_in_a_restart(self, serve, org, db):
        cut_answer.note_restart()
        self._stop_after_one_frame(serve, org, [TEXT_1, USAGE, None, DONE])
        assert Decimal(_rows(db, org)[0].billed_credits) == USAGE_CREDITS

    def test_the_counts_win_when_they_came(self, serve, org, db):
        self._stop_after_one_frame(serve, org, [TEXT_1, USAGE, None, DONE])
        row = _rows(db, org)[0]
        assert (row.metering_fault, Decimal(row.billed_credits)) == (None, USAGE_CREDITS)

    def test_a_provider_that_broke_stays_free(self, serve, org, db):
        source = _Source([TEXT_1, RuntimeError("the provider broke")])
        _provide(source)
        shim, port = serve("2.3")
        sock = _ask(port, org["token"])
        assert shim.ended.wait(15)
        sock.close()
        row = _rows(db, org)[0]
        assert (row.metering_fault, row.billed_credits) == ("usage_unreadable", 0)

    def test_a_provider_that_said_nothing_is_free(self, serve, org, db):
        role = (b'data: {"choices":[{"index":0,"delta":{"role":"assistant"}}]}\n\n')
        source = _Source([role, None, TEXT_1, USAGE, DONE])
        _provide(source)
        shim, port = serve("2.3")
        sock = _ask(port, org["token"])
        assert source.waiting.wait(15)
        sock.close()
        assert shim.ended.wait(15)
        row = _rows(db, org)[0]
        assert (row.metering_fault, row.billed_credits) == ("client_left", 0)

    def test_the_prompt_takes_the_usual_cached_share(self, org, db):
        from customer_console.cut_answer import cached_share

        with db.begin() as c:
            assert cached_share(c, org_id=org["id"], tier="tier-balanced") == 0
            store.record_usage(
                c, org_id=org["id"], request_id="seed-1", billed_credits=Decimal(0),
                tier="tier-balanced", prompt_tokens=1000, cached_tokens=900)
            assert cached_share(
                c, org_id=org["id"], tier="tier-balanced") == Decimal("0.9")
            assert cached_share(c, org_id=org["id"], tier="tier-fast") == 0

    def test_a_stop_of_the_server_waits_for_the_row(self, serve, org, db, monkeypatch):
        """7069: the caller does not read, and the server stops."""
        from customer_console import main

        real = main._settle_unstarted_stream

        async def _slow(*a, **k):
            await asyncio.sleep(1)
            await real(*a, **k)

        monkeypatch.setattr(main, "_settle_unstarted_stream", _slow)
        _provide(_Source([TEXT_1, None]))
        shim, port = serve("2.3", lifespan="on")
        shim.hold_start = True
        sock = _ask(port, org["token"])
        _until(lambda: main._OPEN_STREAMS, "the open stream")
        server, thread = serve.running[0]
        server.should_exit = True
        thread.join(15)
        sock.close()
        assert not thread.is_alive()
        row = _rows(db, org)[0]
        # The body never started, so the customer got no text and pays nothing.
        assert (row.metering_fault, Decimal(row.billed_credits)) == ("client_left", 0)
        assert _ledger(db, org).get("release"), "the hold stayed open"


def test_the_stop_signal_of_a_real_server_is_seen(tmp_path):
    """7069: the real start-up of the Console puts its handler before uvicorn's.

    The sweepers read a database, so they sleep here."""
    app = tmp_path / "stop_app.py"
    app.write_text(
        "import asyncio, contextlib, os, signal, threading\n"
        "import uvicorn\n"
        "from fastapi import FastAPI\n"
        "from customer_console import cut_answer as c, main\n"
        "async def nap(*_):\n"
        "    await asyncio.sleep(60)\n"
        "for name in ('_hold_sweeper', '_tier_change_sweeper', '_usage_days_sweeper',\n"
        "             '_provider_watch', '_unrouted_sweeper', '_feed_autosync'):\n"
        "    assert hasattr(main, name)\n"
        "    setattr(main, name, nap)\n"
        "@contextlib.asynccontextmanager\n"
        "async def life(app):\n"
        "    async with main._lifespan(app):\n"
        "        print('before', c.restarting(), flush=True)\n"
        "        threading.Timer(0.5, os.kill, (os.getpid(), signal.SIGTERM)).start()\n"
        "        yield\n"
        "        print('at the end', c.restarting(), flush=True)\n"
        "uvicorn.run(FastAPI(lifespan=life), port=0, log_level='error')\n",
        encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(app)], capture_output=True, text=True, timeout=60,
        env={**os.environ, "PYTHONPATH": os.pathsep.join(p for p in sys.path if p)})
    assert [x for x in out.stdout.split("\n") if x.startswith(("before", "at the end"))] == [
        "before False", "at the end True"], out.stderr


class TestTheTally:
    def test_it_counts_text_reasoning_and_tool_calls(self):
        from customer_console.cut_answer import AnswerTally

        tally = AnswerTally()
        tally.add({"choices": [{"delta": {
            "content": "abcd", "reasoning_content": "efgh",
            "tool_calls": [{"function": {"name": "f", "arguments": "{}x"}}]}}]})
        assert (tally.chars, tally.tokens) == (12, 3)
        tally.add(TEXT_1 + TEXT_2)
        assert tally.chars == 12 + len("Sixteen pumps")

    def test_one_hindi_letter_counts_as_the_prompt_counts_it(self):
        from customer_console.cut_answer import AnswerTally

        tally = AnswerTally()
        tally.add({"choices": [{"delta": {"content": "नमस्ते"}}]})
        assert tally.tokens == 5  # 18 bytes

    def test_a_provider_that_hangs_in_the_middle_is_free(self, monkeypatch):
        from customer_console import cut_answer, main

        now = [100.0]
        monkeypatch.setattr(cut_answer.time, "monotonic", lambda: now[0])
        rows = []
        monkeypatch.setattr(main, "_record_completion", lambda usage, **kw: rows.append(kw["cut"]))
        tally = cut_answer.AnswerTally()
        tally.add(TEXT_1)
        for wait in (10, 31):
            now[0] = 100.0 + wait
            main._meter_stream(
                main.ExtractedUsage(), True, True, org_id="o", caller=None, resolved=None,
                client_ref=None, prompt_estimate=50, tally=tally)
        assert rows[0].prompt_tokens == 50
        assert rows[1] is None

    @pytest.mark.parametrize("odd", [b"data: {", b"", DONE, None, 7, {}, {"choices": [None]}])
    def test_an_odd_chunk_never_raises(self, odd):
        from customer_console.cut_answer import AnswerTally

        tally = AnswerTally()
        tally.add(odd)
        assert tally.tokens == 0
