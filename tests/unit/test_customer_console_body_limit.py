"""Tasks 7061, 7065 and 7068: each request body of the Console has its limits.

FastAPI reads the body before the sign-in check of the route, so the limit is a
layer around the app. ``TestEachRoute`` walks the route table of the running
app. A new route that reads more than its limit makes it fail.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from typing import Any

import pytest

pytest.importorskip("fastapi")
from customer_console import body_limit
from customer_console import main as console
from customer_console.body_limit import DEFAULT_BYTES, LARGER, BodyLimit, limit_for
from fastapi.params import File
from fastapi.routing import APIRoute

CHUNK = 64 * 1024
TOKEN = "test-operator-token"

ROUTES = sorted(
    (path, method)
    for path, method in {
        (route.path, method)
        for route in console.app.routes
        if isinstance(route, APIRoute)
        for method in route.methods
    }
)


@pytest.fixture(autouse=True)
def _staff_key(monkeypatch):
    monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", TOKEN)
    monkeypatch.delenv("CUSTOMER_CONSOLE_DATABASE_URL", raising=False)


class _Call:
    """One ASGI call with a body of *size* bytes. It counts what the app takes."""

    def __init__(self, path: str, size: int, *, method="POST", declared: int | None = None,
                 kind: bytes = b"application/json"):
        headers = [(b"content-type", kind), (b"host", b"console")]
        headers.append((b"content-length", str(declared).encode()) if declared is not None
                       else (b"transfer-encoding", b"chunked"))
        self.scope = {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": method, "path": path, "raw_path": path.encode(), "root_path": "",
            "scheme": "http", "query_string": b"", "headers": headers,
            "client": ("127.0.0.1", 1), "server": ("console", 80), "state": {},
        }
        self.left = size
        self.taken = 0
        self.sent: list[dict[str, Any]] = []

    async def receive(self):
        if self.left <= 0:
            return {"type": "http.disconnect"}
        part = min(CHUNK, self.left)
        self.left -= part
        self.taken += part
        return {"type": "http.request", "body": b"x" * part, "more_body": self.left > 0}

    async def send(self, message):
        if not self.sent:
            self.read = self.taken  # What came after the answer began is dropped.
        self.sent.append(message)

    def run(self, app=console.app) -> _Call:
        asyncio.run(asyncio.wait_for(app(self.scope, self.receive, self.send), 60))
        return self

    @property
    def status(self) -> int:
        starts = [m["status"] for m in self.sent if m["type"] == "http.response.start"]
        assert len(starts) == 1, f"one answer, and not {starts}"
        return starts[0]

    @property
    def body(self) -> bytes:
        return b"".join(m.get("body", b"") for m in self.sent if m["type"] == "http.response.body")


async def _reads_all(scope, receive, send):
    size = 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            raise RuntimeError("the caller went away")
        size += len(message["body"])
        if not message["more_body"]:
            break
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": str(size).encode()})


class TestTheLayer:
    def test_a_body_of_exactly_the_limit_passes(self):
        call = _Call("/x", DEFAULT_BYTES).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (200, str(DEFAULT_BYTES).encode())

    def test_one_byte_more_gets_the_fixed_answer(self):
        call = _Call("/x", DEFAULT_BYTES + 1).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (413, body_limit.REFUSAL)
        assert (b"connection", b"close") in call.sent[0]["headers"]

    @pytest.mark.parametrize("declared", [DEFAULT_BYTES + 1, int("9" * 30)])
    def test_a_declared_length_over_the_limit_is_refused_unread(self, declared):
        call = _Call("/x", 10, declared=declared).run(BodyLimit(_reads_all))
        assert (call.status, call.read) == (413, 0)

    @pytest.mark.parametrize("declared", [0, 5])
    def test_a_false_small_length_meets_the_count(self, declared):
        call = _Call("/x", 50 * DEFAULT_BYTES, declared=declared).run(BodyLimit(_reads_all))
        assert call.status == 413
        assert call.read <= DEFAULT_BYTES + CHUNK

    def test_a_refusal_drops_a_fixed_number_of_bytes(self):
        call = _Call("/x", 4 * body_limit.DRAIN_BYTES).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (413, body_limit.REFUSAL)
        assert call.taken - call.read <= body_limit.DRAIN_BYTES + CHUNK

    def test_a_refusal_does_not_wait_for_a_silent_caller(self, monkeypatch):
        monkeypatch.setattr(body_limit, "DRAIN_SECONDS", 0.2)

        class _Silent(_Call):
            async def receive(self):
                await asyncio.sleep(3600)

        call = _Silent("/x", 1, declared=2 * DEFAULT_BYTES)
        start = time.monotonic()
        assert call.run(BodyLimit(_reads_all)).body == body_limit.REFUSAL
        assert time.monotonic() - start < 5

    def test_an_early_answer_drops_at_most_the_limit_of_its_route(self):
        async def early(scope, receive, send):
            await send({"type": "http.response.start", "status": 401, "headers": []})
            await send({"type": "http.response.body", "body": b"no"})

        call = _Call("/x", 20 * DEFAULT_BYTES).run(BodyLimit(early))
        assert (call.status, call.body, call.read) == (401, b"no", 0)
        assert CHUNK < call.taken <= DEFAULT_BYTES + CHUNK

    @pytest.mark.parametrize("declared", [None, 2 * DEFAULT_BYTES])
    def test_a_refusal_leaves_one_line_with_the_path(self, caplog, declared):
        _Call("/x\ny", 2 * DEFAULT_BYTES, declared=declared).run(BodyLimit(_reads_all))
        lines = [r.getMessage() for r in caplog.records if r.name == "platform.body_limit"]
        assert lines == ["body.refused status=413 path='/x\\ny'"]

    def test_an_app_that_answers_a_cut_off_body_is_replaced(self):
        async def app(scope, receive, send):
            while (await receive())["type"] != "http.disconnect":
                pass
            await send({"type": "http.response.start", "status": 400, "headers": []})
            await send({"type": "http.response.body", "body": b"parse error"})

        call = _Call("/x", 2 * DEFAULT_BYTES).run(BodyLimit(app))
        assert (call.status, call.body) == (413, body_limit.REFUSAL)

    def test_an_answer_that_began_is_not_changed(self):
        async def app(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            while (await receive())["type"] != "http.disconnect":
                pass
            await send({"type": "http.response.body", "body": b"done"})

        call = _Call("/x", 2 * DEFAULT_BYTES).run(BodyLimit(app))
        assert (call.status, call.body) == (200, b"done")

    def test_a_fault_of_the_app_itself_still_shows(self):
        async def app(scope, receive, send):
            raise RuntimeError("a real fault")

        with pytest.raises(RuntimeError, match="a real fault"):
            _Call("/x", 10).run(BodyLimit(app))


class TestTheValues:
    """The number of JSON values has a limit, because each one costs memory."""

    class _Marks(_Call):
        filler = b","

        async def receive(self):
            message = await super().receive()
            if "body" in message:
                message["body"] = self.filler * len(message["body"])
            return message

    @pytest.mark.parametrize(("mark", "cost"), [(b",", 1), (b"[", 1), (b"&", 1), (b"{", 5)])
    def test_one_value_more_is_refused(self, mark, cost, monkeypatch):
        monkeypatch.setattr(self._Marks, "filler", mark)
        path, most = "/v1/chat/completions", body_limit.MARKS // cost
        assert self._Marks(path, most).run(BodyLimit(_reads_all)).status == 200
        call = self._Marks(path, most + 1).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (413, body_limit.REFUSAL)

    @pytest.mark.parametrize("size", [1, 4, 5, 6, 7, 100])
    def test_the_long_form_of_a_mark_counts_once(self, size):
        body = json.dumps({"a": [0, "caf\u00e9 \u003c"]}).encode() + rb"\u002c\u002C\u005b\u007B" * 9
        parts = [body[at:at + size] for at in range(0, len(body), size)]

        async def receive():
            return {"type": "http.request", "body": parts.pop(0), "more_body": bool(parts)}

        async def go():
            counted = body_limit.Counted(receive, len(body))
            while not counted.whole:
                await counted()
            return counted._values

        assert asyncio.run(go()) == 7 + 9 * 8 == body_limit.values_in(body)

    def test_a_clip_is_not_json(self):
        """A sound can hold each byte in any number."""
        call = self._Marks("/v1/audio/transcriptions", 2 * body_limit.MARKS,
                           kind=b"multipart/form-data; boundary=b").run(BodyLimit(_reads_all))
        assert call.status == 200


def _real_bodies() -> dict[str, tuple[str, dict[str, Any]]]:
    """The largest calls of today. A text is a table with a comma in each 5 characters."""
    from acb_llm import routed
    from gateway.routes.email.automation import draft_files

    def table(characters: int) -> str:
        return "1234," * (characters // 5)

    picture = "A" * (draft_files.MAX_IMAGE_BYTES * 4 // 3)
    tool = {"type": "function", "function": {"name": "t", "parameters": {
        "type": "object", "properties": {f"p{i}": {"type": "string"} for i in range(20)}}}}
    return {
        # 4 million characters fill a model window of 1 million tokens.
        "chat": ("/v1/chat/completions", {
            "tools": [tool] * 200,
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": table(4_000_000)},
                *[{"type": "image_url", "image_url": {"url": picture}}] * draft_files.MAX_IMAGES,
            ]}]}),
        # The same size as the result of a tool: JSON rows inside the text.
        "chat with JSON rows": ("/v1/chat/completions", {"messages": [{
            "role": "tool", "content": '{"id":1234,"name":"abcde"},' * (4_000_000 // 27)}]}),
        "embed": ("/v1/embeddings", {
            "input": [table(routed.EMBED_MAX_CHARS)] * routed.EMBED_BATCH}),
        "embed, the most that the route takes": ("/v1/embeddings", {
            "input": [table(console._MAX_EMBED_CHARACTERS)] * console._MAX_EMBED_INPUTS}),
        # One row for each call. The price list is not a body: the Console fetches it.
        "usage report": ("/usage/record", {
            name: "x" * 200 for name in console.UsageRequest.model_fields}),
    }


class TestRealBodies:
    @pytest.mark.parametrize("name", list(_real_bodies()))
    def test_a_large_real_body_has_room(self, name):
        path, payload = _real_bodies()[name]
        body = json.dumps(payload).encode()

        class _This(_Call):
            async def receive(self):
                start = self.taken
                message = await super().receive()
                if "body" in message:
                    message["body"] = body[start:self.taken]
                return message

        assert _This(path, len(body)).run(BodyLimit(_reads_all)).status == 200
        used = body_limit.values_in(body)
        assert used <= 0.6 * body_limit.MARKS


class _Slow(_Call):
    """Sends one byte, then waits *gap* seconds before each other byte."""

    gap = 0.05

    async def receive(self):
        if self.taken:
            await asyncio.sleep(self.gap)
        self.taken += 1
        self.left -= 1
        return {"type": "http.request", "body": b"x", "more_body": self.left > 0}


@pytest.fixture
def short(monkeypatch):
    """The default time is 0.3 seconds, and a refusal reads on for 0.3 more."""
    monkeypatch.setattr(body_limit, "BASE_SECONDS", 0.3)
    monkeypatch.setattr(body_limit, "DRAIN_SECONDS", 0.3)


class TestTheTime:
    def test_a_body_that_does_not_arrive_gets_the_fixed_answer(self, short):
        call = _Slow("/x", 10_000).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (408, body_limit.LATE)
        assert (b"connection", b"close") in call.sent[0]["headers"]

    def test_the_time_is_for_the_whole_body(self, short):
        """Each byte comes well inside the time, and that does not help."""
        assert _Slow.gap < body_limit.BASE_SECONDS / 3
        assert _Slow("/x", 200).run(BodyLimit(_reads_all)).read < 20

    def test_a_silent_caller_is_refused_too(self, short, monkeypatch):
        monkeypatch.setattr(_Slow, "gap", 30)
        assert _Slow("/x", 5).run(BodyLimit(_reads_all)).status == 408

    def test_a_slow_body_that_ends_in_time_passes(self, short):
        call = _Slow("/x", 4).run(BodyLimit(_reads_all))
        assert (call.status, call.body) == (200, b"4")

    def test_the_work_and_the_stream_of_a_route_have_no_clock(self, short):
        """A streamed answer waits for the caller to leave, with one more read."""
        left = asyncio.Event()

        async def app(scope, receive, send):
            await receive()
            leaves = asyncio.create_task(receive())
            await send({"type": "http.response.start", "status": 200, "headers": []})
            for _ in range(8):
                await asyncio.sleep(0.1)
                assert not leaves.done(), "the clock ended a stream"
                await send({"type": "http.response.body", "body": b".", "more_body": True})
            left.set()
            assert (await leaves)["type"] == "http.disconnect"
            await send({"type": "http.response.body", "body": b"end"})

        class _Stays(_Call):
            async def receive(self):
                if self.left > 0:
                    return await super().receive()
                await left.wait()
                return {"type": "http.disconnect"}

        call = _Stays("/x", 10).run(BodyLimit(app))
        assert (call.status, call.body) == (200, b"........end")

    def test_a_larger_limit_has_more_time(self):
        assert body_limit.seconds_for("/any") == body_limit.BASE_SECONDS == 30
        assert body_limit.seconds_for("/v1/audio/transcriptions") == 130
        assert body_limit.seconds_for("/v1/chat/completions") == 154


class TestEachRoute:
    @pytest.mark.parametrize(("path", "method"), ROUTES)
    def test_no_route_reads_past_its_limit(self, path, method):
        """The fence. It needs no list of the routes, so a new route is in it."""
        limit = limit_for(path)
        call = _Call(path, limit + 20 * CHUNK, method=method)
        with contextlib.suppress(RuntimeError):  # A route with no body meets no database.
            call.run()
        assert call.read <= limit + CHUNK, f"{method} {path} read {call.read} bytes"
        # A route with no body reads nothing. A door with a smaller limit says 422.
        assert call.status in (413, 422) or call.read == 0

    @pytest.mark.parametrize(("path", "method"), ROUTES)
    def test_a_declared_length_over_the_limit_never_reaches_a_route(self, path, method):
        call = _Call(path, CHUNK, method=method, declared=limit_for(path) + 1).run()
        assert (call.status, call.read) == (413, 0)

    def test_the_list_names_only_routes_that_exist(self):
        assert set(LARGER) <= {path for path, _ in ROUTES}

    def test_a_route_that_takes_a_file_is_in_the_list(self):
        """A file is the one body that the default does not fit."""
        files = {
            route.path
            for route in console.app.routes
            if isinstance(route, APIRoute)
            and any(isinstance(f.field_info, File) for f in route.dependant.body_params)
        }
        assert files and files <= set(LARGER)

    def test_the_default_and_the_drain_stay_small(self):
        """A stranger can use each of them on every route."""
        assert DEFAULT_BYTES == 1024 * 1024
        assert body_limit.DRAIN_SECONDS <= 5

    def test_the_largest_correct_bodies_fit(self):
        envelope = 64 * 1024
        base64 = 4 / 3
        assert LARGER["/v1/audio/transcriptions"] >= console._MAX_AUDIO_BYTES + envelope
        assert LARGER["/catalog/transcribe/try"] >= console._TRY_AUDIO_BYTES + envelope
        assert LARGER["/catalog/vision/try"] >= console._TRY_IMAGE_BYTES + envelope
        assert LARGER["/v1/embeddings"] >= (
            6 * console._MAX_EMBED_INPUTS * console._MAX_EMBED_CHARACTERS)
        from customer_console import decide

        question = 6 * 4 * decide.MAX_STATE_TOKENS
        for path in ("/v1/decide", "/catalog/decide/try"):
            assert LARGER[path] >= question * (decide.MAX_QUESTIONS + 1)
        from gateway.routes.email.automation import draft_files

        pictures = draft_files.MAX_IMAGES * draft_files.MAX_IMAGE_BYTES * base64
        assert LARGER["/v1/chat/completions"] >= 1.5 * pictures


@pytest.fixture(scope="module")
def port():
    """The real app on a real server. No database: each call here is refused."""
    import uvicorn

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(console.app, lifespan="off", log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        end = time.monotonic() + 20
        while not server.started:
            assert time.monotonic() < end, "the server did not start"
            time.sleep(0.02)
        yield sock.getsockname()[1]
        server.should_exit = True
        thread.join(20)


def _post(port: int, path: str, size: int, *, chunked=False, head=b"", tail=b"",
          kind="application/json") -> tuple[int, int, bytes]:
    """Send *size* bytes of filler. Answers the status, the bytes sent and the body."""
    lines = [f"POST {path} HTTP/1.1", "Host: console", f"Content-Type: {kind}",
             "Authorization: Bearer wrong"]
    total = len(head) + size + len(tail)
    lines.append("Transfer-Encoding: chunked" if chunked else f"Content-Length: {total}")
    sent = 0
    with socket.create_connection(("127.0.0.1", port), timeout=30) as sock:
        sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        try:
            for part in (head, *([b"x" * CHUNK] * (size // CHUNK)), b"x" * (size % CHUNK), tail):
                if part:
                    sock.sendall(b"%x\r\n%b\r\n" % (len(part), part) if chunked else part)
                    sent += len(part)
            if chunked:
                sock.sendall(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):
            pass  # The server stopped reading.
        answer = b""
        try:
            while b"\r\n\r\n" not in answer or not answer.rstrip().endswith(b"}"):
                part = sock.recv(65536)
                if not part:
                    break
                answer += part
        except ConnectionResetError:
            pass  # A reset after the answer can drop it. The bytes sent still count.
    top, _, body = answer.partition(b"\r\n\r\n")
    return (int(top.split()[1]) if top else 0), sent, body


#: One route with no sign-in, one of the staff and one of a customer.
DOORS = ["/operators/session", "/operators/elevate", "/v1/images/generations"]
MUCH = 192 * 1024 * 1024
#: What the sockets of both sides can hold on top of the limits.
IN_FLIGHT = 16 * 1024 * 1024


class TestARealServer:
    @pytest.mark.parametrize("chunked", [False, True])
    @pytest.mark.parametrize("path", [*DOORS, "/v1/chat/completions"])
    def test_the_server_stops_reading(self, port, path, chunked):
        status, sent, body = _post(port, path, MUCH, chunked=chunked)
        # The caller has no key. A declared length is refused by the layer, and a
        # chunked body by the check of the route, before it is read.
        assert status in ((413, 401, 503, 0) if chunked else (413, 0))
        if status == 413:
            assert json.loads(body) == json.loads(body_limit.REFUSAL)
        assert sent <= limit_for(path) + body_limit.DRAIN_BYTES + IN_FLIGHT

    @pytest.mark.parametrize("path", DOORS)
    def test_a_body_a_little_over_gets_the_answer(self, port, path):
        status, _, body = _post(port, path, limit_for(path) + 1)
        assert (status, body) == (413, body_limit.REFUSAL)

    async def test_the_gateway_gets_the_413_and_not_an_outage(self, port, monkeypatch):
        """It sends the whole body, then reads. A reset looks like a dead Router."""
        from acb_auth import console_resolve
        from acb_common import get_settings

        monkeypatch.setenv("CUSTOMER_CONSOLE_URL", f"http://127.0.0.1:{port}")
        monkeypatch.setenv("CUSTOMER_CONSOLE_ORG_KEY", "wrong")
        get_settings.cache_clear()
        try:
            chat = {"messages": [{"role": "user", "content": "x" * (33 * 1024 * 1024)}]}
            picture = {"prompt": "x" * (2 * DEFAULT_BYTES)}
            for _ in range(3):
                status, body = await console_resolve.chat_completion_on_console(chat)
                assert (status, body) == (413, json.loads(body_limit.REFUSAL))
                status, _ = await console_resolve.images_on_console(picture)
                assert status == 413
            with pytest.raises(console_resolve.ConsoleRouterVerdict) as verdict:
                async for _ in console_resolve.stream_completion_on_console(chat):
                    pass
            assert verdict.value.status == 413
        finally:
            get_settings.cache_clear()

    @pytest.mark.parametrize("path", [*DOORS, "/v1/chat/completions", "/v1/embeddings"])
    def test_a_body_of_the_largest_size_reaches_the_route(self, port, path):
        head, tail = b'{"filler":"', b'"}'
        status, sent, _ = _post(
            port, path, limit_for(path) - len(head) - len(tail), head=head, tail=tail)
        assert sent == limit_for(path)
        assert status not in (0, 413)

    def test_the_largest_clip_reaches_the_route(self, port):
        head = (b'--b\r\nContent-Disposition: form-data; name="model"\r\n\r\ntier-stt\r\n'
                b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                b"Content-Type: audio/wav\r\n\r\n")
        status, _, _ = _post(port, "/v1/audio/transcriptions", console._MAX_AUDIO_BYTES,
                             head=head, tail=b"\r\n--b--\r\n",
                             kind="multipart/form-data; boundary=b")
        assert status not in (0, 413)

    @pytest.mark.parametrize(("path", "status"), [
        ("/nope", 404), ("/health", 405), ("/v1/audio/transcriptions", 401)])
    def test_an_answer_before_the_body_closes_too(self, port, short, path, status):
        """The route reads no body, so its clock never starts."""
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(f"POST {path} HTTP/1.1\r\nHost: c\r\nAuthorization: Bearer x\r\n"
                         "Content-Type: application/json\r\n"
                         "Content-Length: 1000\r\n\r\n{".encode())
            start = time.monotonic()
            answer = b""
            while part := sock.recv(65536):  # it ends when the server closes
                answer += part
            assert time.monotonic() - start < 5
        assert answer.startswith(f"HTTP/1.1 {status}".encode())
        assert b"connection: close" in answer.lower()

    def test_an_early_answer_reaches_a_caller_with_a_large_body(self, port):
        """The body is still on its way when the 401 is ready."""
        status, _, _ = _post(port, "/v1/audio/transcriptions", 25 * 1024 * 1024)
        assert status == 401

    def test_a_correct_call_keeps_its_connection(self, port, monkeypatch):
        monkeypatch.setenv("CUSTOMER_CONSOLE_OPERATOR_TOKEN", "right")
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            for _ in range(2):
                sock.sendall(b"POST /operators/elevate HTTP/1.1\r\nHost: c\r\n"
                             b"Authorization: Bearer right\r\n"
                             b"Content-Type: application/json\r\nContent-Length: 2\r\n\r\n{}")
                answer = sock.recv(65536).lower()
                assert b" 401 " not in answer
                assert b"connection: close" not in answer

    def test_a_slow_caller_is_answered_and_closed(self, port, short):
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(b"POST /operators/session HTTP/1.1\r\nHost: c\r\n"
                         b"Content-Type: application/json\r\nContent-Length: 1000\r\n\r\n{")
            start = time.monotonic()
            answer = b""
            while part := sock.recv(65536):  # it ends when the server closes
                answer += part
            assert time.monotonic() - start < 5
        assert answer.startswith(b"HTTP/1.1 408")
        assert answer.endswith(body_limit.LATE)

    def test_the_server_still_answers_after_all_that(self, port):
        with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
            sock.sendall(b"GET /health HTTP/1.1\r\nHost: c\r\nConnection: close\r\n\r\n")
            assert sock.recv(100).startswith(b"HTTP/1.1 200")


REPO = pathlib.Path(__file__).resolve().parents[2]
#: `TimeoutStopSec` of the unit. A candidate of a release has systemd's default, the same.
KILLED_AFTER = 90


class TestAStop:
    """A slow caller must not hold a restart until systemd kills the process."""

    @pytest.mark.parametrize("path", [
        "deploy/hostinger/acb-customer-console.service", "deploy/gcp/release.sh"])
    def test_each_start_of_the_console_bounds_the_stop(self, path):
        text = (REPO / path).read_text(encoding="utf-8")
        starts = [line for line in text.splitlines()
                  if "customer_console.main:app" in line and not line.startswith("#")]
        assert starts
        if path.endswith(".service"):
            assert f"TimeoutStopSec={KILLED_AFTER}" in text.splitlines()
        for line in starts:
            bound = re.search(r"--timeout-graceful-shutdown (\d+)", line)
            assert bound, line
            assert 60 <= int(bound[1]) <= KILLED_AFTER - 10, line

    @pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGTERM to catch")
    def test_the_process_ends_with_slow_callers_open(self):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "customer_console.main:app", "--host", "127.0.0.1",
             "--port", str(port), "--lifespan", "off", "--log-level", "critical",
             "--timeout-graceful-shutdown", "1"],
            cwd=REPO, env={**os.environ, "CUSTOMER_CONSOLE_OPERATOR_TOKEN": TOKEN})
        callers = []
        try:
            end = time.monotonic() + 40
            while len(callers) < 5:
                try:
                    callers.append(socket.create_connection(("127.0.0.1", port), timeout=5))
                except OSError:
                    assert time.monotonic() < end, "the server did not start"
                    time.sleep(0.1)
            for sock in callers:
                sock.sendall(b"POST /operators/session HTTP/1.1\r\nHost: c\r\n"
                             b"Content-Type: application/json\r\nContent-Length: 9\r\n\r\n{")
            time.sleep(0.5)
            process.send_signal(signal.SIGTERM)
            process.wait(10)  # The time of a body is 30 s, so only the setting ends it.
        finally:
            for sock in callers:
                sock.close()
            process.kill()
            process.wait(10)
