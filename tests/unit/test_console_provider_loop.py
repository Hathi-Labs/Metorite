"""Task 5675 — the Console's buffered provider calls run on ONE serving loop.

**The defect.** Each buffered route of the Console (chat, embeddings, images,
speech, transcribe, decide and the operator tries) is a ``def`` route. It ran
the chain walk with ``asyncio.run``, so each call made a new event loop.
litellm keys its process-wide state by the loop:

- ``GLOBAL_LOGGING_WORKER`` queued the success-log coroutine of each call. Its
  worker task lived on the private loop, and the loop closed first. So each
  call left one coroutine in the queue, and that coroutine holds the whole
  request and answer. On production the unit grew from 335 MB to 5.8 GB in
  2 h 50 min, at about 2 GB an hour under the embed load.
- ``in_memory_llm_clients_cache`` keys each client by loop id. So each call
  made a new client and a new connection, up to the 200-entry cap.

**The fix.** ``main._call_chain`` runs the walk on the serving loop through
``anyio.from_thread.run``, as ``_open_stream_chain`` already does for a stream.

These tests drive the real ``_call_chain``, the real ``router.call_chain`` and
the real litellm, from anyio worker threads, as Starlette runs a ``def``
route. The vendor is a stub HTTP server on 127.0.0.1, so no call leaves the
machine. The tests count objects. They read no byte figure and no time.

Mutation (task 5675): put ``asyncio.run(router_mod.call_chain(...))`` back in
``_call_chain``. Then the queue holds one item per call, the client cache
fills to its cap, and both tests fail.
"""
from __future__ import annotations

import ast
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import anyio
import anyio.to_thread
import pytest

pytest.importorskip("fastapi")
litellm = pytest.importorskip("litellm")

from customer_console import main as cc_main  # noqa: E402
from customer_console import router as router_mod  # noqa: E402
from litellm.litellm_core_utils.logging_worker import GLOBAL_LOGGING_WORKER  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
MAIN = ROOT / "apps" / "services" / "customer_console" / "customer_console" / "main.py"

#: The first batch and the second. The second is twice the first, so a
#: per-call leak shows as growth between the two counts.
FIRST, SECOND = 500, 1000
#: The concurrent worker threads, as the anyio threadpool would run them.
WORKERS = 8
#: The bound on the logging work that waits. A drained queue holds at most
#: the calls in flight. With ``asyncio.run`` it holds about one per call.
LOG_BACKLOG_MAX = 2 * WORKERS
#: The bound on cached clients. One loop and one vendor need two (the chat
#: client and the embedding client). With ``asyncio.run`` it fills to 200.
CLIENT_CACHE_MAX = 10


class _Vendor(BaseHTTPRequestHandler):
    """An OpenAI-shaped vendor that answers each call at once."""

    protocol_version = "HTTP/1.1"

    def log_message(self, *_: object) -> None:  # quiet
        return

    def do_POST(self) -> None:
        size = int(self.headers.get("content-length", "0"))
        body = json.loads(self.rfile.read(size) or b"{}")
        if self.path.endswith("/embeddings"):
            texts = body.get("input")
            texts = texts if isinstance(texts, list) else [texts]
            out = {
                "object": "list",
                "model": body.get("model"),
                "data": [
                    {"object": "embedding", "index": i, "embedding": [0.5] * 64}
                    for i in range(len(texts))
                ],
                "usage": {"prompt_tokens": 3, "total_tokens": 3},
            }
        else:
            out = {
                "id": "chatcmpl-stub",
                "object": "chat.completion",
                "created": 1,
                "model": body.get("model"),
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": "ok"},
                    "finish_reason": "stop",
                }],
                "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4},
            }
        raw = json.dumps(out).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


@pytest.fixture(scope="module")
def vendor() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Vendor)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()


@pytest.fixture(autouse=True)
def _real_provider_call() -> Iterator[None]:
    """The real litellm call, whatever a sibling suite left installed."""
    before = router_mod._PROVIDER_CALL[0]
    router_mod.set_provider_call(router_mod._default_provider_call)
    try:
        yield
    finally:
        router_mod.set_provider_call(before)


def _route(i: int, base: str) -> None:
    """The body of a buffered ``def`` route: one chain walk, chat or embed."""
    embed = i % 2 == 1
    step = router_mod.ResolvedTier(
        tier="tier-embed" if embed else "tier-chat",
        model="openai/text-embedding-3-small" if embed else "openai/gpt-4o-mini",
        task="embed" if embed else "chat",
    )

    def kwargs_for(s: router_mod.ResolvedTier) -> dict:
        out: dict = {
            "model": s.model,
            "api_key": "sk-stub-not-a-key",
            "api_base": base,
            "num_retries": 1,
            "timeout": 30,
        }
        if embed:
            out.update(invocation="aembedding", input=[f"text {i} a", f"text {i} b"])
        else:
            out.update(invocation="acompletion", max_tokens=4,
                       messages=[{"role": "user", "content": f"q{i}"}])
        return out

    # The hooks are required (task 5675, review P1). No credential here, so
    # the watch counts nothing.
    response, resolved = cc_main._call_chain(
        [step], kwargs_for, None, *cc_main._chain_watch({})
    )
    assert resolved is step
    assert response is not None


def _backlog() -> int:
    """Logging work that waits: queued, or taken and not yet started."""
    queue = GLOBAL_LOGGING_WORKER._queue
    return (queue.qsize() if queue is not None else 0) + len(GLOBAL_LOGGING_WORKER._dequeued_tasks)


def _clients() -> int:
    return len(litellm.in_memory_llm_clients_cache.cache_dict)


def _drive(base: str, counts: tuple[int, ...]) -> list[tuple[int, int]]:
    """Run each batch from anyio worker threads, and count after each one."""
    seen: list[tuple[int, int]] = []

    async def _in_worker(i: int, limiter: anyio.CapacityLimiter) -> None:
        await anyio.to_thread.run_sync(_route, i, base, limiter=limiter)

    async def _main() -> None:
        limiter = anyio.CapacityLimiter(WORKERS)
        start = 0
        for n in counts:
            async with anyio.create_task_group() as tg:
                for i in range(start, start + n):
                    tg.start_soon(_in_worker, i, limiter)
            start += n
            # The gap between requests, when the serving loop runs the worker.
            await anyio.sleep(0.2)
            seen.append((_backlog(), _clients()))

    anyio.run(_main)
    return seen


def test_the_buffered_walk_leaves_no_logging_backlog_and_one_client_set(vendor: str) -> None:
    """Acceptance 2. 500 calls, then 1000 more: the litellm logging queue and
    the client cache stay flat. Each count is a structure size, not bytes."""
    litellm.in_memory_llm_clients_cache.flush_cache()
    seen = _drive(vendor, (FIRST, SECOND))
    (backlog_1, clients_1), (backlog_2, clients_2) = seen
    # One message with every count, so a failure shows the whole shape.
    # Measured on 2026-12-10: (0, 6) and (0, 6) with the fix. With
    # asyncio.run: clients 200 and 200, and a backlog from 30 to 492.
    shape = f"(backlog, clients) after {FIRST} and {FIRST + SECOND} calls: {seen}"
    assert clients_1 <= CLIENT_CACHE_MAX, shape
    assert clients_2 <= clients_1, shape
    assert backlog_1 <= LOG_BACKLOG_MAX, shape
    assert backlog_2 <= LOG_BACKLOG_MAX, shape


def test_no_console_route_makes_its_own_event_loop() -> None:
    """R7 fence. A ``def`` route that calls ``asyncio.run``, ``anyio.run`` or
    ``asyncio.Runner`` (or makes a loop by hand) brings the defect back. So
    main.py holds no such call. The one way into the chain from a route is
    ``_call_chain``."""
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    # Each way to start a private loop: asyncio.run, asyncio.Runner,
    # anyio.run, a new loop, and run_until_complete on any loop.
    banned = {"asyncio.run", "asyncio.Runner", "asyncio.new_event_loop", "anyio.run"}
    found = [
        f"line {node.lineno}: {ast.unparse(node.func)}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and (ast.unparse(node.func) in banned
             or (isinstance(node.func, ast.Attribute)
                 and node.func.attr == "run_until_complete"))
    ]
    # A bare name imported from asyncio or anyio is the same call.
    found += [
        f"line {node.lineno}: from {node.module} import {a.name}"
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module in {"asyncio", "anyio"}
        for a in node.names if a.name in {"run", "Runner", "new_event_loop"}
    ]
    assert not found, found
    callers = [
        node.lineno for node in ast.walk(tree)
        if isinstance(node, ast.Attribute) and node.attr == "call_chain"
        and ast.unparse(node.value) == "router_mod"
    ]
    helper = next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_call_chain"
    )
    assert callers and all(helper.lineno <= ln <= helper.end_lineno for ln in callers), callers
